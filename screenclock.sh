#!/data/data/com.termux/files/usr/bin/bash
# screenclock.sh — dispara el encendido 06:30 y el apagado 22:00.
#
# Es un loop, no cron: runsvdir ya lo supervisa y lo reinicia si muere.
# Calcula la próxima marca, duerme hasta ahí, dispara una vez y vuelve a calcular.
# Sobrevive reboots (lo levanta ~/.termux/boot/start-services vía runsvdir).
#
# Variables de entorno (normalmente vacías; las usa simclock.sh para simular):
#   SCREENCLOCK_NOW   epoch fijo que reemplaza "ahora"
#   SCREENCLOCK_ONCE  =1 -> calcula la próxima marca, la imprime y sale
#   SCREENCLOCK_LOG   ruta alternativa del log

set -u
# Argentina no tiene DST: ART3 es exacto y no necesita zoneinfo (Termux no lo trae).
export TZ="${TZ:-ART3}"
HERE="${HOME}/dashboard"
WAKE_AT="${SCREEN_ON:-06:30}"
OFF_AT="${SCREEN_OFF:-22:00}"
LOG="${SCREENCLOCK_LOG:-${HOME}/logs/screenclock.log}"
ONCE="${SCREENCLOCK_ONCE:-0}"
FAKE_NOW="${SCREENCLOCK_NOW:-}"
mkdir -p "$(dirname "$LOG")"

say() { printf '%s %s\n' "$(date +%Y-%m-%dT%H:%M:%S%z)" "$*" >> "$LOG"; printf '%s\n' "$*"; }

now_epoch() { if [ -n "$FAKE_NOW" ]; then printf '%s' "$FAKE_NOW"; else date +%s; fi; }

ts_of() { # $1 = "H:M" de hoy; si ya pasó respecto de ahora, mañana
  local now day t
  now="$(now_epoch)"
  day="$(date -d "@$now" +%Y-%m-%d 2>/dev/null)" || return 1
  t="$(date -d "$day $1" +%s 2>/dev/null)" || return 1
  if [ "$t" -le "$now" ]; then
    day="$(date -d "@$((now + 86400))" +%Y-%m-%d 2>/dev/null)" || return 1
    t="$(date -d "$day $1" +%s 2>/dev/null)" || return 1
  fi
  printf '%s' "$t"
}

decide() { # deja NEXT_WHAT / NEXT_TS; 1 si no pudo parsear
  local tw to
  tw="$(ts_of "$WAKE_AT")" || return 1
  to="$(ts_of "$OFF_AT")"  || return 1
  if [ "$tw" -lt "$to" ]; then NEXT_WHAT=wake; NEXT_TS="$tw"
  else NEXT_WHAT=off; NEXT_TS="$to"; fi
}

if [ "$ONCE" = 1 ]; then
  if ! decide; then say "no pude parsear wake=$WAKE_AT off=$OFF_AT"; exit 1; fi
  wait_s=$(( NEXT_TS - $(now_epoch) )); [ "$wait_s" -lt 0 ] && wait_s=0
  printf 'next=%s epoch=%s at=%s wait=%s\n' \
    "$NEXT_WHAT" "$NEXT_TS" "$(date -d "@$NEXT_TS" '+%Y-%m-%dT%H:%M:%S%z')" "$wait_s"
  exit 0
fi

say "screenclock arranca (wake=$WAKE_AT off=$OFF_AT pid=$$)"

while :; do
  if ! decide; then say "no pude parsear $WAKE_AT / $OFF_AT; aborto"; exit 1; fi
  next="$NEXT_TS"; what="$NEXT_WHAT"

  wait_s=$(( next - $(date +%s) ))
  [ "$wait_s" -lt 0 ] && wait_s=0
  say "$(printf 'proximo: %s en %dh%02dm (%s)' "$what" $((wait_s/3600)) $((wait_s%3600/60)) "$(date -d "@$next" '+%Y-%m-%d %H:%M')")"

  # dormir en tramos para no acumular deriva si el equipo suspendio
  target="$next"
  while :; do
    now="$(date +%s)"
    left=$(( target - now ))
    [ "$left" -le 0 ] && break
    [ "$left" -gt 300 ] && left=300
    sleep "$left"
  done

  out="$("$HERE/screenctl.sh" "$what" 2>&1)"
  say "disparo $what -> $(printf '%s' "$out" | tr '\n' ' ')"

  # si el reloj salto (suspend), evitar disparar dos veces seguidas el mismo
  sleep 61
done
