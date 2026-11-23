#!/data/data/com.termux/files/usr/bin/bash
# cam.sh - captura JPEG del DVR (una sola conexion RTSP).
#
# Uso:  ./cam.sh <canal> [segundos]
#   ./cam.sh 1 10   -> 10 s de frames (1 fps) en state/cam1.jpg
#   ./cam.sh 1      -> corre hasta Ctrl-C
#
# Diagnostico y prueba manual. Para produccion usa cams.py (supervisor):
# NO corras cam.sh sobre un canal que ya esta tomado por el supervisor.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
STATE="${CAM_STATE_DIR:-$HERE/state}"
CFG="$HERE/config.json"
mkdir -p "$STATE" || exit 1

CH="${1:-1}"
SECS="${2:-0}"

[ -f "$CFG" ] || { echo "falta $CFG" >&2; exit 1; }

read -r FPS W Q <<EOF
$(python3 -c '
import json,sys
p=json.load(open(sys.argv[1]))["camera"].get("preview") or {}
print(p.get("fps",1), p.get("width",352), p.get("quality",7))' "$CFG")
EOF

URL="$(python3 -c '
import json,sys
d=json.load(open(sys.argv[1]))["camera"]["dvr"]
sid={"main":0,"sub":1}.get(str(d.get("stream","sub")).lower(),1)
print("rtsp://%s:%d/user=%s&password=%s&channel=%s&stream=%d.sdp?real_stream"
      % (d["host"], int(d.get("rtsp_port",554)), d.get("user","admin"),
         d.get("password",""), sys.argv[2], sid))' "$CFG" "$CH")" || exit 1

OUT="$STATE/cam$CH.jpg"
ARGS=(-nostdin -hide_banner -loglevel warning
      -rtsp_transport tcp -i "$URL" -an
      -vf "fps=$FPS,scale=$W:-2" -q:v "$Q"
      -f image2 -update 1 -y)
[ "$SECS" -gt 0 ] 2>/dev/null && ARGS+=(-t "$SECS")

echo "canal $CH -> $OUT (${W}px, ${FPS} fps)" >&2
exec ffmpeg "${ARGS[@]}" "$OUT"
