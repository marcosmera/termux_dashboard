#!/data/data/com.termux/files/usr/bin/bash
# simclock.sh — simula el ciclo completo de pantalla sin esperar a las 22:00.
#
#   simclock.sh            fases plan + noche  (rápido, sin tocar el panel)
#   simclock.sh plan       qué dispararía el scheduler a distintas horas
#   simclock.sh noche      la ventana negra de index.html probada con la hora falsa
#   simclock.sh live       ciclo REAL comprimido: ON en ~1 min, OFF 2 min después
#   simclock.sh all        las tres
#
# Todo se prueba sobre el código real que está corriendo (screenclock.sh e
# index.html), no sobre una copia: si el test pasa, lo que corre es lo que pasó.

set -u
export TZ="${TZ:-ART3}"
HERE="${HOME}/dashboard"
T="${HERE}/t"
mkdir -p "$T"
PASS=0; FAIL=0

ok()   { PASS=$((PASS+1)); printf '  \033[32mPASS\033[0m  %-12s %-8s %s\n' "$1" "$2" "$3"; }
bad()  { FAIL=$((FAIL+1)); printf '  \033[31mFAIL\033[0m  %-12s %-8s %s\n' "$1" "$2" "$3"; }
hdr()  { printf '\n== %s ==\n' "$*"; }

# ------------------------------------------------------------------ fase plan
phase_plan() {
  hdr "scheduler (screenclock.sh) — hora falsa, modo ONCE"
  printf '  %-6s %-6s %-22s %s\n' AHORA NEXT CUÁNDO ESPERA
  local t e out next at wait expect
  for t in 00:00 05:00 06:29 06:30 06:31 12:00 17:38 21:59 22:00 22:01 23:59; do
    e="$(date -d "today $t" +%s)"
    out="$(SCREENCLOCK_NOW="$e" SCREENCLOCK_ONCE=1 SCREENCLOCK_LOG="$T/simplan.log" "$HERE/screenclock.sh" 2>&1)"
    next="$(printf '%s' "$out" | sed -n 's/^next=\([a-z]*\).*/\1/p')"
    at="$(printf '%s' "$out" | sed -n 's/.*at=\([^ ]*\).*/\1/p' | cut -c12-16)"
    wait="$(printf '%s' "$out" | sed -n 's/.*wait=\([0-9]*\).*/\1/p')"
    case "$t" in
      00:00|05:00|06:29) expect=wake ;;
      06:30|06:31|12:00|17:38|21:59) expect=off ;;
      *) expect=wake ;;
    esac
    printf '  %-6s %-6s %-22s %sh%02dm\n' "$t" "$next" "$at" $((wait/3600)) $((wait%3600/60))
    if [ "$next" = "$expect" ]; then ok "$t" "$next" "esperado $expect"
    else bad "$t" "$next" "esperaba $expect"; fi
  done
}

# --------------------------------------------------------------- fase noche
phase_noche() {
  hdr "apagón negro (index.html) — inNight() real con reloj falseado"
  local js="$T/simnoche.js" src
  # extrae minutesOf + inNight del index.html que se está sirviendo
  src="$(python3 - "$HERE/index.html" <<'PY'
import re, sys
s = open(sys.argv[1], encoding='utf-8').read()
a = s.index('function minutesOf')
b = s.index('function applyNight')
sys.stdout.write(s[a:b])
PY
)"
  {
    printf 'const RealDate = Date;\nlet FH=0, FM=0;\nvar UI = {screen_on:"06:30", screen_off:"22:00"};\nglobalThis.Date = function(){ return new RealDate(2026,10,11,FH,FM,0); };\n'
    printf '%s\n' "$src"
    cat <<'JS'
let CASES = [
  /* on, off, h, m, esperado */
  ["06:30","22:00", 0, 0, 1], ["06:30","22:00", 5,59, 1], ["06:30","22:00", 6,29, 1],
  ["06:30","22:00", 6,30, 0], ["06:30","22:00", 6,31, 0], ["06:30","22:00",12, 0, 0],
  ["06:30","22:00",17,38, 0], ["06:30","22:00",21,59, 0], ["06:30","22:00",22, 0, 1],
  ["06:30","22:00",22, 1, 1], ["06:30","22:00",23,59, 1],
  ["22:00","06:30", 6,30, 1], ["22:00","06:30",12, 0, 1], ["22:00","06:30",21,59, 1],
  ["22:00","06:30",22, 0, 0], ["22:00","06:30", 0, 0, 0],
  ["07:15","23:45", 7,14, 1], ["07:15","23:45", 7,15, 0], ["07:15","23:45",23,44, 0],
  ["07:15","23:45",23,45, 1], ["07:15","23:45", 3, 0, 1]
];
for (const [on, off, h, m, exp] of CASES) {
  UI.screen_on = on; UI.screen_off = off; FH = h; FM = m;
  const got = inNight() ? 1 : 0;
  const hh = String(h).padStart(2,"0") + ":" + String(m).padStart(2,"0");
  console.log((got === exp ? "ok " : "BAD") + on + "-" + off + " " + hh + " exp=" + exp + " got=" + got);
}
JS
  } > "$js"

  local out l name exp got
  out="$(qjs "$js" 2>&1)"
  if [ -z "$out" ]; then bad "qjs" "-" "no produjo salida"; return; fi
  while IFS= read -r l; do
    name="$(printf '%s' "$l" | awk '{print $2}')"
    exp="$(printf '%s' "$l" | sed -n 's/.*exp=\([0-9]\).*/\1/p')"
    got="$(printf '%s' "$l" | sed -n 's/.*got=\([0-9]\).*/\1/p')"
    case "$l" in
      ok*) ok "$name" "$(printf '%s' "$l" | awk '{print $3}')" "negro=$got";;
      *)   bad "$name" "$(printf '%s' "$l" | awk '{print $3}')" "esperaba $exp";;
    esac
  done <<< "$out"
}

# ---------------------------------------------------------------- fase live
phase_live() {
  hdr "ciclo real comprimido (ON ~1 min, OFF 2 min después)"
  local on_e off_e ON OFF log pid waited=0 started
  on_e=$(( $(date +%s) / 60 * 60 + 60 ))
  off_e=$(( on_e + 120 ))
  ON="$(date -d "@$on_e" +%H:%M)"; OFF="$(date -d "@$off_e" +%H:%M)"
  log="$T/simlive.log"; : > "$log"
  printf '  ON=%s (en %ss)   OFF=%s (en %ss)\n' \
    "$ON" $((on_e - $(date +%s))) "$OFF" $((off_e - $(date +%s)))

  # el ciclo real deja el brillo en 0; al salir lo devolvemos a 140 (día)
  trap '[ -n "${pid:-}" ] && kill "$pid" 2>/dev/null; "$HERE/screenctl.sh" bright 140 >/dev/null 2>&1; echo on > "$T/screenctl.state"; echo "  [brillo restaurado a 140]"' EXIT INT TERM

  started=$(date +%s)
  SCREEN_ON="$ON" SCREEN_OFF="$OFF" SCREENCLOCK_LOG="$log" "$HERE/screenclock.sh" >/dev/null 2>&1 &
  pid=$!

  while [ "$waited" -lt 300 ]; do
    grep -q 'disparo off' "$log" 2>/dev/null && break
    sleep 5; waited=$((waited + 5)); printf '.'
  done; printf ' (%.0fs)\n' "$(($(date +%s) - started))"

  printf '  --- log del ciclo ---\n'
  sed 's/^/    /' "$log"

  local n1 n2
  n1="$(grep -n 'disparo wake' "$log" | head -1 | cut -d: -f1)"
  n2="$(grep -n 'disparo off'  "$log" | head -1 | cut -d: -f1)"
  [ -n "$n1" ] && ok "wake" "disparó" "$(grep 'disparo wake' "$log" | head -1 | sed 's/.*-> //' | cut -c1-60)" || bad "wake" "no" "no apareció en el log"
  [ -n "$n2" ] && ok "off"  "disparó" "$(grep 'disparo off' "$log" | head -1 | sed 's/.*-> //' | cut -c1-60)" || bad "off" "no" "no apareció en el log"
  if [ -n "$n1" ] && [ -n "$n2" ] && [ "$n1" -lt "$n2" ]; then ok "orden" "wake→off" "correcto"
  else bad "orden" "-" "wake debe ir antes que off"; fi
  grep -q 'mqtt ok' "$log" && ok "mqtt" "ok" "broker aceptó el wakeScreen" || bad "mqtt" "no" "sin 'mqtt ok'"
  grep -q 'brillo -> 0' "$log" && ok "brillo" "0" "backlight a 0 (WRITE_SETTINGS anda)" || bad "brillo" "no" "no llegó a 0"
  [ "$(cat "$T/../t/screenctl.state" 2>/dev/null)" = off ] && ok "estado" "off" "t/screenctl.state = off" || true
}

case "${1:-default}" in
  plan)   phase_plan ;;
  noche)  phase_noche ;;
  live)   phase_live ;;
  all)    phase_plan; phase_noche; phase_live ;;
  default) phase_plan; phase_noche ;;
  *) printf 'uso: simclock.sh {plan|noche|live|all}\n'; exit 2 ;;
esac

printf '\n== resultado: %d PASS, %d FAIL ==\n' "$PASS" "$FAIL"
[ "$FAIL" -eq 0 ]
