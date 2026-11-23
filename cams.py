#!/usr/bin/env python3
"""Supervisor de camaras del DVR (RTSP -> JPEG en RAM).

Un subproceso ffmpeg por canal, arranque en serie y backoff con techo de 60 s.
Nunca dos conexiones RTSP al DVR al mismo tiempo por canal; el arranque de los
canales se escalona 3 s para no repetir el burst que dejo el DVR colgado.

El frame no toca el disco: ffmpeg escribe MJPEG por stdout (image2pipe) y aca se
parte por marcadores SOI/EOI guardando solo el ultimo frame completo. 60 KB/s por
camara a 1 fps sobre la eMMC es desgaste gratis; en RAM no cuesta nada.

Uso como CLI (sin red):  python3 cams.py url 1        # imprime la URL RTSP
                         python3 cams.py state        # JSON del estado
                         python3 cams.py probe 1 5     # 5 s de frames, sin server
"""
import json
import os
import subprocess
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
FFMPEG = os.environ.get("CAM_FFMPEG", "ffmpeg")
SOI, EOI = b"\xff\xd8", b"\xff\xd9"
BACKOFF_MIN = 5
BACKOFF_MAX = 60
STAGGER = 3          # segundos entre arranques de canal (limite del DVR)


def load_config(path=None):
    """Bloque camera de config.json, o None si no esta habilitado."""
    path = path or os.path.join(HERE, "config.json")
    try:
        with open(path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except Exception:
        return None
    cam = cfg.get("camera")
    if not cam or not cam.get("enabled"):
        return None
    return cam


def rtsp_url(cam, channel):
    """URL RTSP del DVR. stream: 'sub'->1 (352x288), 'main'->0 (1280x720)."""
    dvr = cam["dvr"]
    sid = {"main": 0, "sub": 1}.get(str(dvr.get("stream", "sub")).lower(), 1)
    return ("rtsp://%s:%d/user=%s&password=%s&channel=%s&stream=%d.sdp?real_stream"
            % (dvr.get("host", ""), int(dvr.get("rtsp_port") or 554),
               dvr.get("user", "admin"), dvr.get("password", ""),
               channel, sid))


def channels(cam):
    chans = cam["dvr"].get("channels") or [1]
    return [int(c) for c in chans]


def ffmpeg_cmd(cam, channel):
    p = cam.get("preview") or {}
    return [
        FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error",
        "-rtsp_transport", "tcp",
        "-i", rtsp_url(cam, channel),
        "-an",
        "-vf", "fps=%d,scale=%d:-2" % (int(p.get("fps", 1)), int(p.get("width", 352))),
        "-q:v", str(int(p.get("quality", 7))),
        "-f", "image2pipe", "-vcodec", "mjpeg", "pipe:1",
    ]


def split_jpeg(buf):
    """Parte un buffer MJPEG en frames completos. Devuelve (frames, resto)."""
    frames = []
    while True:
        a = buf.find(SOI)
        if a < 0:
            return frames, b""
        b = buf.find(EOI, a + 2)
        if b < 0:
            return frames, buf[a:]
        frames.append(buf[a:b + 2])
        buf = buf[b + 2:]


class Camera:
    """Un canal: mantiene el ultimo frame completo y la salud del worker."""

    def __init__(self, cam, channel, delay=0.0):
        self.cam = cam
        self.channel = channel
        self.delay = delay
        self.last = (None, 0.0)      # (jpeg completo, ts): asignacion atomica
        self.frames = 0
        self.restarts = 0
        self.pid = None
        self.error = None
        self.started_ts = 0.0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="cam%d" % channel,
                                       daemon=True)
        self._thread.start()

    # ---------- worker ----------
    def _run(self):
        if self.delay:
            if self._stop.wait(self.delay):
                return
        backoff = BACKOFF_MIN
        while not self._stop.is_set():
            self.started_ts = time.time()
            try:
                proc = subprocess.Popen(ffmpeg_cmd(self.cam, self.channel),
                                        stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL,
                                        stdin=subprocess.DEVNULL)
            except Exception as exc:
                self.error = repr(exc)
                if self._stop.wait(backoff):
                    return
                backoff = min(BACKOFF_MAX, backoff * 2)
                continue
            self.pid = proc.pid
            got = self._pump(proc)
            self.pid = None
            try:
                proc.kill()
                proc.wait(timeout=5)
            except Exception:
                pass
            if self._stop.is_set():
                return
            # si venia entregando frames, reintenta rapido; si no, backoff doble
            if got:
                backoff = BACKOFF_MIN
                self.error = "ffmpeg termino (reintento en %ds)" % backoff
            else:
                self.restarts += 1
                self.error = "sin frames, reintento en %ds" % backoff
                backoff = min(BACKOFF_MAX, backoff * 2)
            if self._stop.wait(BACKOFF_MIN if got else backoff):
                return

    def _pump(self, proc):
        """Lee stdout hasta que el proceso muere. Devuelve cuantos frames salieron."""
        buf = b""
        got = 0
        while not self._stop.is_set():
            chunk = proc.stdout.read(8192)
            if not chunk:
                break
            buf += chunk
            frames, buf = split_jpeg(buf)
            if len(buf) > 4 << 20:      # basura sin EOI: no crecer sin limite
                buf = b""
            for jpg in frames:
                self.last = (jpg, time.time())
                got += 1
                self.frames += 1
                self.error = None
        return got

    # ---------- lectura ----------
    def snapshot(self):
        return self.last

    def state(self):
        jpg, ts = self.last
        age = round(time.time() - ts, 1) if ts else None
        return {
            "channel": self.channel,
            "pid": self.pid,
            "alive": bool(self.pid),
            "frames": self.frames,
            "restarts": self.restarts,
            "age_s": age,
            "bytes": len(jpg) if jpg else 0,
            "uptime_s": round(time.time() - self.started_ts, 1) if self.started_ts else 0,
            "error": self.error,
        }

    def stop(self):
        self._stop.set()


_UNSET = object()          # distingue "cargá del disco" de "no hay config"


class Supervisor:
    def __init__(self, cam=_UNSET):
        self.cam = load_config() if cam is _UNSET else cam
        self.cams = []
        self.ts = time.time()
        if self.cam:
            for i, ch in enumerate(channels(self.cam)):
                self.cams.append(Camera(self.cam, ch, delay=i * STAGGER))

    def enabled(self):
        return bool(self.cams)

    def state(self):
        now = time.time()
        return {
            "ok": True,
            "now": now,
            "dvr": (self.cam or {}).get("dvr", {}).get("host"),
            "stream": (self.cam or {}).get("dvr", {}).get("stream", "sub"),
            "cams": [c.state() for c in self.cams],
        }

    def frame(self, channel):
        for c in self.cams:
            if c.channel == channel:
                return c.snapshot()
        return None, 0.0

    def stop(self):
        for c in self.cams:
            c.stop()


# --------------------------- CLI (sin server) ---------------------------
def _main(argv):
    cam = load_config()
    if not cam:
        print(json.dumps({"ok": False, "error": "camera deshabilitada o sin config"}))
        return 1
    cmd = argv[1] if len(argv) > 1 else "state"
    if cmd == "url":
        ch = int(argv[2]) if len(argv) > 2 else channels(cam)[0]
        print(rtsp_url(cam, ch))
        return 0
    if cmd == "state":
        sup = Supervisor(cam)
        time.sleep(6)                      # deja arrancar el primer ffmpeg
        print(json.dumps(sup.state(), indent=1))
        sup.stop()
        return 0
    if cmd == "probe":
        ch = int(argv[2]) if len(argv) > 2 else channels(cam)[0]
        secs = float(argv[3]) if len(argv) > 3 else 5.0
        one = Camera(cam, ch)
        deadline = time.time() + secs
        while time.time() < deadline and not one.last[0]:
            time.sleep(0.2)
        ok = bool(one.last[0])
        st = one.state()
        one.stop()
        print(json.dumps({"ok": ok, "w": None, "bytes": st["bytes"],
                          "age_s": st["age_s"]}, indent=1))
        return 0 if ok else 1
    print("uso: cams.py [url|state|probe] [canal] [segundos]", flush=True)
    return 2


if __name__ == "__main__":
    import sys
    sys.exit(_main(sys.argv))
