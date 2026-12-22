#!/usr/bin/env python3
"""Panel de estado Android/Termux para WebView Kiosk.
Sirve en localhost y expone /api/stats con datos vivos del dispositivo.
Solo stdlib: no hay pip ni deps que se rompan en el proximo update.
"""
import json
import os
import shutil
import signal
import socket
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import weather as wx
import cams
import device

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PORT = 8099

_cache = {"ts": 0.0, "battery": None, "retry_at": 0.0}
BAT_OK_TTL = 10       # segundos de cache cuando hay lectura buena
BAT_FAIL_TTL = 60     # si termux-api no responde, no reintentar antes de esto
BAT_CALL_TIMEOUT = 5  # termux-api no trae timeout propio: se lo ponemos nosotros
_lock = threading.Lock()
_batlock = threading.Lock()   # una sola llamada a termux-api en vuelo
# cache del clima: el hilo refrescador la llena cada config.refresh_secs
_wcache = {"data": None, "ts": 0.0, "err": None}
_clock = threading.Lock()
# supervisor de camaras (RTSP -> JPEG en RAM). None si el bloque camera no existe.
_cams = None



def weather_config():
    try:
        with open(os.path.join(HERE, "config.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def weather_now():
    """Devuelve el ultimo clima conocido, sin bloquear la request."""
    with _clock:
        if _wcache["data"]:
            return _wcache["data"]
    # todavia no hubo refresco: servimos lo persistido si existe
    try:
        with open(os.path.join(HERE, "weather.json"), encoding="utf-8") as fh:
            data = json.load(fh)
        with _clock:
            _wcache["data"] = data
        return data
    except Exception:
        return {"ok": False, "error": "clima aún no disponible"}


def weather_loop():
    """Refresca el clima en background. Nunca deja morir el hilo."""
    cfg = weather_config()
    every = int(cfg.get("refresh_secs", 600))
    time.sleep(3)                      # deja arrancar el server primero
    while True:
        t0 = time.time()
        try:
            data = wx.refresh()
            with _clock:
                _wcache["data"] = data
                _wcache["ts"] = time.time()
                _wcache["err"] = None
            n = len(data.get("alerts") or [])
            print("[clima] ok=%s alertas=%d (%.1fs)"
                  % (data.get("ok"), n, time.time() - t0), flush=True)
        except Exception as exc:       # jamas tumbar el refresco
            with _clock:
                _wcache["err"] = str(exc)
            print("[clima] error: %r" % (exc,), flush=True)
        time.sleep(max(60, every))


def uptime_secs():
    try:
        return time.clock_gettime(time.CLOCK_BOOTTIME)
    except Exception:
        return None


def _battery_call():
    """Una lectura de termux-api sin dejar procesos colgados.

    termux-api no tiene timeout propio: si la app com.termux.api no contesta,
    el binario espera para siempre. subprocess.run(timeout=) mata solo al `sh`
    intermedio, y el `libexec/termux-api` queda huérfano para siempre (asi se
    acumularon ~3.700 procesos y se comio la RAM del telefono). Aca abrimos
    sesion propia y matamos el GRUPO entero al vencer.
    """
    proc = None
    try:
        proc = subprocess.Popen(
            ["termux-battery-status"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            text=True, start_new_session=True,
        )
        out, _ = proc.communicate(timeout=BAT_CALL_TIMEOUT)
        if proc.returncode != 0:
            return None
        return json.loads(out)
    except Exception:
        return None
    finally:
        if proc is not None and proc.poll() is None:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except Exception:
                pass
            try:
                proc.communicate(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass


def battery():
    now = time.time()
    with _lock:
        if _cache["battery"] is not None and now - _cache["ts"] < BAT_OK_TTL:
            return _cache["battery"]
        if now < _cache["retry_at"]:
            return _cache["battery"]
    # serializa: dos requests concurrentes no deben lanzar dos termux-api
    with _batlock:
        data = _battery_call()
    with _lock:
        _cache["battery"] = data
        _cache["ts"] = now
        # fallo -> backoff para no lanzar un termux-api cada 10s
        _cache["retry_at"] = now if data is not None else now + BAT_FAIL_TTL
    return data


def meminfo():
    out = {}
    try:
        with open("/proc/meminfo") as fh:
            for line in fh:
                key, _, rest = line.partition(":")
                if key in ("MemTotal", "MemFree", "MemAvailable", "SwapTotal", "SwapFree"):
                    out[key] = int(rest.split()[0]) * 1024
    except Exception:
        pass
    total = out.get("MemTotal") or 0
    avail = out.get("MemAvailable") or out.get("MemFree") or 0
    return {"total": total, "avail": avail, "used": max(total - avail, 0)}


def disk(path=None):
    """Reporta el almacenamiento de Termux (o la ruta elegida en config)."""
    path = path or os.environ.get("HOME") or "."
    try:
        s = os.statvfs(path)
        total = s.f_blocks * s.f_frsize
        free = s.f_bavail * s.f_frsize
        return {"total": total, "free": free, "used": total - free,
                "path": path}
    except OSError:
        return {"total": 0, "free": 0, "used": 0, "path": path}


def procs():
    """Cuenta procesos propios por patron en /proc (hidepid: solo uid propio)."""
    found = {}
    try:
        for pid in os.listdir("/proc"):
            if not pid.isdigit():
                continue
            try:
                with open(f"/proc/{pid}/cmdline", "rb") as fh:
                    cmd = fh.read().replace(b"\0", b" ").decode("utf-8", "replace")
            except Exception:
                continue
            for name, needle in (
                ("koh", "koh serve"),
                ("sshd", "sshd"),
                ("syncthing", "syncthing serve"),
            ):
                if needle in cmd and name not in found:
                    found[name] = int(pid)
    except Exception:
        pass
    # Si esta respuesta existe, el panel esta vivo: nos auto-reportamos.
    found["dashboard"] = os.getpid()
    return found


def lan_ip():
    for target in ("192.168.1.1", "8.8.8.8"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.2)
            s.connect((target, 80))
            ip = s.getsockname()[0]
            s.close()
            if not ip.startswith("127."):
                return ip
        except Exception:
            pass
    return "sin red"


def stats():
    cfg = weather_config()
    server = cfg.get("server") or {}
    bat = battery() or {}
    mem = meminfo()
    d = disk(server.get("disk_path"))
    p = procs()
    up = uptime_secs()
    return {
        "now": time.time(),
        "now_iso": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "tz": time.strftime("%Z"),
        "uptime": up,
        "battery": {
            "level": bat.get("percentage"),
            "temp": bat.get("temperature"),
            "status": bat.get("status"),
            "plugged": bat.get("plugged"),
            "voltage": bat.get("voltage"),
            "current": bat.get("current"),
        },
        "mem": mem,
        "disk": d,
        "services": {k: (v is not None) for k, v in
                     (("koh", p.get("koh")), ("sshd", p.get("sshd")),
                      ("syncthing", p.get("syncthing")), ("dashboard", p.get("dashboard")))},
        "pids": p,
        "ip": lan_ip(),
        "cpu_count": os.cpu_count(),
        "load": list(os.getloadavg()) if hasattr(os, "getloadavg") else None,
        "device": device.device_info(cfg),
        "ui": {"rotate_secs": cfg.get("rotate_secs", 20)},
        "disk_path": d.get("path"),
    }


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        print("[%s] %s" % (time.strftime("%H:%M:%S"), fmt % args), flush=True)

    def _send(self, code, body, ctype):
        raw = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            # El kiosk recarga o suspende a mitad de respuesta: no es un error.
            pass

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ("/", "/index.html"):
            try:
                with open(os.path.join(HERE, "index.html"), encoding="utf-8") as fh:
                    self._send(200, fh.read(), "text/html; charset=utf-8")
            except Exception as exc:
                self._send(500, f"index.html: {exc}", "text/plain; charset=utf-8")
        elif path in ("/cams", "/cams.html"):
            try:
                with open(os.path.join(HERE, "cams.html"), encoding="utf-8") as fh:
                    self._send(200, fh.read(), "text/html; charset=utf-8")
            except Exception as exc:
                self._send(500, f"cams.html: {exc}", "text/plain; charset=utf-8")
        elif path == "/api/stats":
            self._send(200, json.dumps(stats()), "application/json")
        elif path == "/api/weather":
            self._send(200, json.dumps(weather_now()), "application/json")
        elif path == "/api/cam/state":
            if not _cams or not _cams.enabled():
                self._send(200, json.dumps(
                    {"ok": False, "error": "cámaras deshabilitadas"}), "application/json")
            else:
                self._send(200, json.dumps(_cams.state()), "application/json")
        elif path.startswith("/api/cam/") and path.endswith(".jpg"):
            ch = path[len("/api/cam/"):-4]
            if not ch.isdigit():
                self._send(404, "canal inválido", "text/plain; charset=utf-8")
                return
            jpg, ts = (_cams.frame(int(ch)) if _cams else (None, 0.0))
            if not jpg:
                self._send(404, "sin señal", "text/plain; charset=utf-8")
                return
            age = time.time() - ts
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(jpg)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Age", "%.1f" % age)
            self.end_headers()
            try:
                self.wfile.write(jpg)
            except (BrokenPipeError, ConnectionResetError):
                pass
        elif path == "/healthz":
            self._send(200, "ok", "text/plain; charset=utf-8")
        else:
            self._send(404, "not found", "text/plain; charset=utf-8")


def main():
    global _cams
    _cams = cams.Supervisor()
    if _cams.enabled():
        print("[cams] %d canal(es) %s -> JPEG 1 fps en RAM"
              % (len(_cams.cams), [c.channel for c in _cams.cams]), flush=True)
    else:
        print("[cams] deshabilitadas (falta config.json -> camera)", flush=True)
    cfg = weather_config()
    server = cfg.get("server") or {}
    host = os.environ.get("DASHBOARD_HOST", server.get("host", "127.0.0.1"))
    port = int(os.environ.get("DASHBOARD_PORT", server.get("port", DEFAULT_PORT)))
    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    threading.Thread(target=weather_loop, name="clima", daemon=True).start()
    print(f"dashboard en http://{host}:{port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()