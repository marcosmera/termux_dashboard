#!/usr/bin/env python3
"""Casos borde de cams.py: URL RTSP, config, MJPEG y estado. Sin red.

El supervisor se prueba con FFMPEG apuntando a `false`: el worker arranca y muere
al instante, asi que no hay ni una conexion al DVR ni dependencia de ffmpeg real.

Correr: python3 ~/dashboard/t/test_cams.py
"""
import os
import shutil
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
import cams  # noqa: E402

PASS = FAIL = 0
FALSE = shutil.which("false") or "/system/bin/false"
cams.FFMPEG = FALSE                      # ningun test toca la red

CAM = {
    "enabled": True,
    "dvr": {"host": "192.168.1.230", "rtsp_port": 554, "user": "admin",
            "password": "", "channels": [1], "stream": "sub"},
    "preview": {"fps": 1, "width": 352, "quality": 7},
}


def check(name, got, want):
    global PASS, FAIL
    if got == want:
        PASS += 1
        print("PASS  %-46s -> %r" % (name, got))
    else:
        FAIL += 1
        print("FAIL  %-46s -> %r (esperaba %r)" % (name, got, want))


def check_in(name, needle, haystack):
    global PASS, FAIL
    if needle in haystack:
        PASS += 1
        print("PASS  %-46s -> contiene %r" % (name, needle))
    else:
        FAIL += 1
        print("FAIL  %-46s -> falta %r" % (name, needle))


# ---------------------------------------------------------------- URL RTSP
check("URL substream (stream=1)",
      cams.rtsp_url(CAM, 1),
      "rtsp://192.168.1.230:554/user=admin&password=&channel=1&stream=1.sdp?real_stream")

main = dict(CAM, dvr=dict(CAM["dvr"], stream="main"))
check("URL principal (stream=0)",
      cams.rtsp_url(main, 3),
      "rtsp://192.168.1.230:554/user=admin&password=&channel=3&stream=0.sdp?real_stream")

nostream = dict(CAM, dvr={k: v for k, v in CAM["dvr"].items() if k != "stream"})
check("Sin 'stream' cae en substream",
      cams.rtsp_url(nostream, 2).split("stream=")[1][:2], "1.")

noport = dict(CAM, dvr=dict(CAM["dvr"], rtsp_port=None))
check("Sin puerto usa 554",
      cams.rtsp_url(noport, 1).split("/")[2], "192.168.1.230:554")

withpass = dict(CAM, dvr=dict(CAM["dvr"], password="s3cr3t&x"))
check_in("Password con caracteres raros va tal cual",
         "password=s3cr3t&x&", cams.rtsp_url(withpass, 1))

# ---------------------------------------------------------------- config
check("channels(): lista de ints", cams.channels(CAM), [1])
check("channels(): strings -> int",
      cams.channels(dict(CAM, dvr=dict(CAM["dvr"], channels=["2", "5"]))), [2, 5])
check("channels(): vacio -> [1]",
      cams.channels(dict(CAM, dvr=dict(CAM["dvr"], channels=[]))), [1])


def write_cfg(obj):
    fd, path = tempfile.mkstemp(suffix=".json")
    with os.fdopen(fd, "w") as fh:
        fh.write(obj)
    return path


p = write_cfg('{"camera": {"enabled": true, "dvr": {"host": "1.2.3.4"}}}')
check("load_config: enabled -> dict", (cams.load_config(p) or {}).get("dvr", {}).get("host"),
      "1.2.3.4")
os.unlink(p)

p = write_cfg('{"camera": {"enabled": false}}')
check("load_config: disabled -> None", cams.load_config(p), None)
os.unlink(p)

p = write_cfg('{"location": {}}')
check("load_config: sin bloque camera -> None", cams.load_config(p), None)
os.unlink(p)

p = write_cfg('{no es json')
check("load_config: json roto -> None", cams.load_config(p), None)
os.unlink(p)

# ---------------------------------------------------------------- ffmpeg
cmd = cams.ffmpeg_cmd(CAM, 1)
check_in("cmd: transporte tcp", "-rtsp_transport", cmd)
check_in("cmd: fps y ancho del config", "fps=1,scale=352:-2", cmd)
check_in("cmd: calidad del config", "7", cmd)
check_in("cmd: salida MJPEG por stdout", "image2pipe", cmd)
check("cmd: sin escritura a disco (termina en pipe:1)", cmd[-1], "pipe:1")
check("cmd: un solo -i", cmd.count("-i"), 1)

# ---------------------------------------------------------------- MJPEG
f1 = b"\xff\xd8AAA\xff\xd9"
f2 = b"\xff\xd8BBB\xff\xd9"
got, rest = cams.split_jpeg(b"basura" + f1 + f2)
check("split: dos frames completos", got, [f1, f2])
check("split: sin resto", rest, b"")

got, rest = cams.split_jpeg(f1 + b"\xff\xd8CCC")
check("split: frame + cola incompleta", (got, rest), ([f1], b"\xff\xd8CCC"))

got, rest = cams.split_jpeg(b"nada de jpeg aca")
check("split: sin SOI no inventa frames", (got, rest), ([], b""))

got, rest = cams.split_jpeg(b"")
check("split: buffer vacio", (got, rest), ([], b""))

# ---------------------------------------------------------------- estado
one = cams.Camera(CAM, 1)
try:
    st = one.state()
    check("state: canal", st["channel"], 1)
    check("state: sin frames es age None", st["age_s"], None)
    check("state: sin frames bytes 0", st["bytes"], 0)
    check("state: recien arrancado no esta alive (ffmpeg=false)", st["alive"], False)
    one.last = (f1, time.time())
    st = one.state()
    check("state: bytes del frame", st["bytes"], len(f1))
    check("state: age_s >= 0 con frame", st["age_s"] is not None, True)
    check("snapshot devuelve el ultimo frame", one.snapshot()[0], f1)
finally:
    one.stop()

sup = cams.Supervisor(dict(CAM, dvr=dict(CAM["dvr"], channels=[1, 2])))
try:
    check("supervisor: una camara por canal", [c.channel for c in sup.cams], [1, 2])
    check("supervisor: canales unicos",
          len(set(c.channel for c in sup.cams)), 2)
    check("supervisor: escalona arranques", sup.cams[1].delay, cams.STAGGER)
    st = sup.state()
    check("state global: ok", st["ok"], True)
    check("state global: dvr", st["dvr"], "192.168.1.230")
    check("state global: stream", st["stream"], "sub")
    check("state global: una entrada por camara", len(st["cams"]), 2)
    check("frame() de canal inexistente -> (None, 0)",
          sup.frame(9), (None, 0.0))
finally:
    sup.stop()

check("Supervisor sin config no arranca nada", cams.Supervisor(cam=None).cams, [])

# ---------------------------------------------------------------- server
src = open(os.path.join(HERE, "server.py"), encoding="utf-8").read()
check_in("server: ruta /api/cam/state", '"/api/cam/state"', src)
check_in("server: ruta /api/cam/*.jpg", '"/api/cam/"', src)
check_in("server: ruta /cams", '"/cams"', src)
check_in("server: content-type jpeg", '"image/jpeg"', src)
check_in("server: 404 sin senal", "sin señal", src)
check_in("server: supervisa al arrancar", "cams.Supervisor()", src)

html = open(os.path.join(HERE, "index.html"), encoding="utf-8").read()
check_in("index: boton Camaras", ">📹 Cámaras<", html)
check_in("index: overlay de camaras", 'id="camoverlay"', html)
check_in("index: iframe a /cams", '"/cams?t="', html)
check("index: la rotacion sigue con 2 paneles", "panel-cams" in html, False)

camshtml = open(os.path.join(HERE, "cams.html"), encoding="utf-8").read()
check_in("cams.html: consume /api/cam/", '"/api/cam/" + ch + ".jpg', camshtml)
check_in("cams.html: pide el estado", "/api/cam/state", camshtml)
check_in("cams.html: refresca cada 1 s", "const REFRESH = 1000", camshtml)

# ---------------------------------------------------------------- 8 canales
EIGHT = [1, 2, 3, 4, 5, 6, 7, 8]
check("channels(): los 8 canales del DVR",
      cams.channels(dict(CAM, dvr=dict(CAM["dvr"], channels=EIGHT))), EIGHT)

live = cams.load_config()
check("config.json vivo: 8 canales", cams.channels(live) if live else None, EIGHT)
if live:
    check("config.json vivo: URL del canal 8 apunta a channel=8",
          cams.rtsp_url(live, 8).split("&channel=")[1][:2], "8&")

sup8 = cams.Supervisor(dict(CAM, dvr=dict(CAM["dvr"], channels=EIGHT)))
try:
    check("supervisor 8: una camara por canal",
          [c.channel for c in sup8.cams], EIGHT)
    check("supervisor 8: arranques escalonados 0,3,6...21",
          [c.delay for c in sup8.cams], [i * cams.STAGGER for i in range(8)])
    check("supervisor 8: el ultimo arranca 21 s despues del primero",
          sup8.cams[-1].delay, 21)
    st = sup8.state()
    check("supervisor 8: estado con 8 entradas", len(st["cams"]), 8)
    check("supervisor 8: canales unicos",
          len(set(c["channel"] for c in st["cams"])), 8)
    for i, c in enumerate(sup8.cams):           # un frame distinto por canal
        c.last = (b"\xff\xd8ch%d\xff\xd9" % c.channel, time.time())
    check("supervisor 8: frame() devuelve el de cada canal",
          [sup8.frame(ch)[0] for ch in EIGHT],
          [b"\xff\xd8ch%d\xff\xd9" % ch for ch in EIGHT])
    check("supervisor 8: cada canal reporta sus bytes",
          [c.state()["bytes"] for c in sup8.cams], [len(b"\xff\xd8ch%d\xff\xd9" % ch)
                                                    for ch in EIGHT])
finally:
    sup8.stop()

# grilla de cams.html: 8 tiles tienen que entrar sin scroll ni recorte
check_in("cams.html: grilla por columnas calculadas", "repeat(var(--cols", camshtml)
check_in("cams.html: tile con tope de ancho", "var(--tile", camshtml)
check_in("cams.html: layout() existe", "function layout(n)", camshtml)
check_in("cams.html: recalcula al girar/redimensionar", 'addEventListener("resize"',
         camshtml)
check_in("cams.html: prefiere grillas sin huecos", "hole", camshtml)
check("cams.html: la grilla no recorta (overflow auto, no hidden)",
      "overflow:hidden;\n    display:grid" in camshtml, False)
check_in("cams.html: la grilla scrollea antes que perder una camara",
         "overflow:auto", camshtml)

# ---------------------------------------------------------------- modo foco
# Tap en una camara = esa sola, maximizada. Sale con otro tap, "Todas", Esc o ↩.
check_in("foco: focusTile existe", "function focusTile(t)", camshtml)
check_in("foco: unfocus existe", "function unfocus()", camshtml)
check_in("foco: marca el body", 'document.body.classList.add("focus")', camshtml)
check_in("foco: oculta las demas tiles en CSS",
         "body.focus .tile{display:none}", camshtml)
check_in("foco: muestra solo la elegida",
         "body.focus .tile.focused{display:block", camshtml)
check_in("foco: boton Todas en el header", 'id="all" class="ghost" hidden', camshtml)
check_in("foco: tap delega en #grid", '$("grid").addEventListener("click"', camshtml)
check_in("foco: tambien responde al teclado", 'e.key !== "Enter"', camshtml)
check_in("foco: Esc vuelve a la grilla", 'e.key === "Escape"', camshtml)
check_in("foco: ↩ primero desmaximiza",
         "if (isFocus()){ unfocus(); return; }", camshtml)
check_in("foco: maximiza reusando layout(1)", "  layout(1);", camshtml)
check_in("foco: solo refresca la camara elegida",
         '? allTiles().filter(t => t.classList.contains("focused"))', camshtml)
check_in("foco: no marca sin-senal a las ocultas",
         'if (isFocus() && !t.classList.contains("focused")) return;', camshtml)
check_in("foco: resize respeta el modo", "layout(isFocus() ? 1 : allTiles().length)",
         camshtml)
check_in("foco: tile enfocable por teclado", "d.tabIndex = 0;", camshtml)

# Geometria real de layout(): se ejecuta el layout() del HTML en qjs con un DOM
# falso, en vez de reimplementar la cuenta en Python (un espejo se desincroniza).
layout_src = camshtml[camshtml.index("function layout(n)"):]
layout_src = layout_src[:layout_src.index("\nfunction refresh(t)")]


def qjs_layout(w, h, n, pad=8, gap=6):
    """-> (cols, tile_px | '1fr') que el layout() real elige para un viewport."""
    qjs = shutil.which("qjs")
    if not qjs:
        return None
    src = (
        "var store={};\n"
        "var main={clientWidth:%d, clientHeight:%d,"
        " style:{setProperty:function(k,v){store[k]=v;}}};\n"
        "function getComputedStyle(){return {rowGap:'%dpx', paddingLeft:'%dpx',"
        " paddingRight:'%dpx', paddingTop:'%dpx', paddingBottom:'%dpx'};}\n"
        "function $(id){return main;}\n" % (w, h, gap, pad, pad, pad, pad)
    ) + layout_src
    src += ("\nlayout(%d);\n"
            "print(store['--cols']+','+(store['--tile']||'1fr'));\n" % n)
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
        fh.write(src)
        path = fh.name
    try:
        import subprocess
        out = subprocess.run([qjs, path], capture_output=True, text=True, timeout=20)
        if out.returncode != 0:
            return "error: " + (out.stderr or out.stdout).strip()[:80]
        cols, tile = out.stdout.strip().split(",")
        return int(cols), tile
    finally:
        os.unlink(path)


# BLU/Coolpad: 360x678 CSS px es lo que reporta el kiosco. Header ~46 px.
# footer oculto en foco -> la grilla gana esos ~32 px de alto.
HEADER, FOOTER = 46, 32
FOCUS_H = 678 - HEADER
GRID_H = FOCUS_H - FOOTER

cols1, tile1 = qjs_layout(360, FOCUS_H, 1)
check("foco: una camara = una columna", cols1, 1)
check("foco: tile de 4:3 entra a lo ancho", int(tile1.rstrip("px")) <= 360, True)
check("foco: tile de 4:3 entra a lo alto",
      round(int(tile1.rstrip("px")) * 3 / 4) <= FOCUS_H, True)
check("foco: la camara maximizada es mas grande que en grilla",
      int(tile1.rstrip("px")) > 171, True)          # 171 px = tile de 2x4 medido

cols8, tile8 = qjs_layout(360, GRID_H, 8)
check("grilla: 8 canales siguen en 2 columnas", cols8, 2)
tw8 = int(tile8.rstrip("px"))
check("grilla: 2x4 entra a lo ancho", 2 * tw8 + 6 <= 360, True)
check("grilla: 2x4 entra a lo alto", 4 * round(tw8 * 3 / 4) + 3 * 6 <= GRID_H, True)


# Comportamiento real de focusTile()/unfocus(): se extraen del HTML y se ejecutan
# en qjs con un DOM falso. Una grepeada de strings dice que la funcion esta
# escrita; esto dice que hace lo que promete.
def qjs_focus_behaviour():
    qjs = shutil.which("qjs")
    if not qjs:
        return None
    src = camshtml[camshtml.index("const allTiles"):]
    src = src[:src.index("\nfunction layout(n)")]
    stub = (
        "var bodySet=new Set(), lastLayout=null, refreshed=[], allHidden=true;\n"
        "function mkTile(ch){var s=new Set(['tile']);"
        " return {dataset:{ch:String(ch),ts:'1700000000000'},set:s,"
        " classList:{add:x=>s.add(x),remove:x=>s.delete(x),"
        " contains:x=>s.has(x),toggle:(x,on)=>on?s.add(x):s.delete(x)}};}\n"
        "var tiles=[1,2,3].map(mkTile);\n"
        "var gridEl={clientWidth:360,clientHeight:600,style:{setProperty:function(k,v){}}};\n"
        "var subEl={textContent:''}, allEl={hidden:true};\n"
        "function $(id){return id==='grid'?gridEl:id==='sub'?subEl:id==='all'?allEl:null;}\n"
        "var document={body:{classList:{add:x=>bodySet.add(x),remove:x=>bodySet.delete(x),"
        "contains:x=>bodySet.has(x)}},querySelectorAll:sel=>sel==='.tile'?tiles:[]};\n"
        "function layout(n){lastLayout=n;}\n"
        "function refresh(t){refreshed.push(t.dataset.ch);}\n"
        "function tick(){}\n"
        "function ok(n,g,w){print((g===w?'PASS ':'FAIL ')+n+' -> '+JSON.stringify(g));}\n"
    )
    drv = (
        "focusTile(tiles[1]);\n"
        "ok('body.focus', bodySet.has('focus'), true);\n"
        "ok('boton Todas visible', allEl.hidden, false);\n"
        "ok('layout(1)', lastLayout, 1);\n"
        "ok('refresca solo la elegida', refreshed.join(','), '2');\n"
        "ok('elegida lleva .focused', tiles[1].classList.contains('focused'), true);\n"
        "ok('otras sin .focused', tiles[0].classList.contains('focused')"
        "||tiles[2].classList.contains('focused'), false);\n"
        "ok('subtitulo', subEl.textContent, 'cámara 2 · tap para volver');\n"
        "focusTile(tiles[2]);\n"
        "ok('segundo tap no roba el foco', tiles[1].classList.contains('focused'), true);\n"
        "unfocus();\n"
        "ok('sale: body sin focus', bodySet.has('focus'), false);\n"
        "ok('sale: Todas oculto', allEl.hidden, true);\n"
        "ok('sale: layout(3)', lastLayout, 3);\n"
        "ok('sale: ninguna .focused', tiles.some(t=>t.classList.contains('focused')), false);\n"
        "ok('sale: subtitulo', subEl.textContent, '3 canales · ?');\n"
    )
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as fh:
        fh.write(stub + src + "\n" + drv)
        path = fh.name
    try:
        import subprocess
        out = subprocess.run([qjs, path], capture_output=True, text=True, timeout=20)
    finally:
        os.unlink(path)
    return out


beh = qjs_focus_behaviour()
if beh is None:
    print("SKIP  qjs no disponible: se saltea el comportamiento del modo foco")
else:
    lines = [ln for ln in beh.stdout.splitlines() if ln.strip()]
    bad = [ln for ln in lines if ln.startswith("FAIL")]
    check("foco: focusTile/unfocus corren sin explotar", beh.returncode, 0)
    check("foco: comportamiento (13 casos)", len(lines), 13)
    check("foco: ningun FAIL de comportamiento", bad, [])
    if bad:
        print(beh.stderr.strip()[:400])

print("\n%d PASS, %d FAIL" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
