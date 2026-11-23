#!/data/data/com.termux/files/usr/bin/bash
# screenctl.sh — control de pantalla del BLU G60 (Termux + WebView Kiosk)
#
#   screenctl.sh wake     enciende de verdad (MQTT wakeScreen, no necesita root/admin)
#   screenctl.sh off      baja el brillo al mínimo + intenta lock_device
#   screenctl.sh bright N brillo 0-255 (requiere WRITE_SETTINGS)
#   screenctl.sh status   qué está disponible y qué falta
#
# El apagón negro de 22:00 a 06:30 NO depende de este script: lo hace la web
# sola (index.html compara la hora). Esto es para control manual / forzado.

set -u
BROKER="${MQTT_HOST:-127.0.0.1}"
PORT="${MQTT_PORT:-1883}"
TOPIC="${MQTT_TOPIC:-wk/command}"
STATE="${HOME}/dashboard/t/screenctl.state"
mkdir -p "${HOME}/dashboard/t"

say() { printf '%s\n' "$*"; }
mqtt_up() { mosquitto_pub -h "$BROKER" -p "$PORT" -t "$TOPIC" -m "$1" 2>&1; }
NOPERM="${HOME}/dashboard/t/screenctl.nowrite"
# No hay sonda read-only posible (cmd appops y settings estan bloqueados en este
# Termux), asi que la capacidad se aprende del primer intento real y se cachea.
set_bright() { # $1 = 0..255 ; devuelve 0 si aplico
  local out; out="$(termux-brightness "$1" 2>&1)"
  case "$out" in
    *WRITE_SETTINGS*) touch "$NOPERM"; return 1 ;;
    "") : > /dev/null; return 0 ;;
    *) printf '  brillo: %s\n' "$out"; return 1 ;;
  esac
}

publish() { # $1=json $2=descripcion
  local out; out="$(mqtt_up "$1")"
  if [ -z "$out" ]; then say "  mqtt ok  -> $2"; return 0; fi
  say "  mqtt FALLO -> $out"; return 1
}

cmd_wake() {
  say "encendiendo pantalla..."
  # wakeScreen es una propiedad de cualquier comando: toast es el dummy recomendado
  publish '{"command":"toast","message":"","wakeScreen":true}' "wakeScreen=true"
  if set_bright 140; then say "  brillo -> 140"
  else say "  brillo sin permiso WRITE_SETTINGS (ver status)"; fi
  echo on > "$STATE"
}

cmd_off() {
  say "apagando (lo máximo posible sin device owner)..."
  if set_bright 0; then
    say "  brillo -> 0 (backlight al mínimo)"
  else
    say "  brillo al mínimo: BLOQUEADO por WRITE_SETTINGS"
  fi
  # lock_device apaga la pantalla de verdad pero exige device owner / Dhizuku
  local out; out="$(mqtt_up '{"command":"lock_device"}')"
  if [ -z "$out" ]; then say "  lock_device aceptado por el broker (el kiosco lo ignorará sin device owner)"; else say "  lock_device: $out"; fi
  echo off > "$STATE"
}

cmd_bright() {
  local n="${1:-}"
  case "$n" in ''|*[!0-9]*) say "uso: screenctl.sh bright 0..255"; return 2;; esac
  [ "$n" -le 255 ] || { say "máximo 255"; return 2; }
  if set_bright "$n"; then say "brillo -> $n"; else say "FALLO: falta WRITE_SETTINGS"; return 1; fi
}

cmd_status() {
  say "== pantalla =="
  [ -f "$STATE" ] && say "  último comando: $(cat "$STATE")" || say "  último comando: (ninguno)"
  if [ -f "$NOPERM" ]; then
    say "  WRITE_SETTINGS: FALTA -> Ajustes > Apps > Termux > Permisos especiales > Modificar ajustes del sistema > Permitir"
    say "  (después borrá t/screenctl.nowrite para reintentar)"
  else
    say "  WRITE_SETTINGS: sin marca de fallo (no probado, o ya anda)"
  fi
  say "== mqtt =="
  if pgrep -f 'runsv mosquitto' >/dev/null; then say "  broker: corriendo (runsv)"; else say "  broker: NO corre"; fi
  local out; out="$(mosquitto_sub -h "$BROKER" -p "$PORT" -t "$TOPIC" -C 1 -W 1 2>&1)"
  case "$out" in *"Connection refused"*|*"Error"*) say "  $BROKER:$PORT: inalcanzable -> $out";;
    *) say "  $BROKER:$PORT: acepta conexión anónima";; esac
  say "  topic: $TOPIC"
  say "== kiosco =="
  if pgrep -f webviewkiosk >/dev/null; then say "  WebView Kiosk: corriendo"; else say "  WebView Kiosk: no visible (hidepid) — normal"; fi
  say "  apagón nocturno: lo maneja index.html por reloj (22:00-06:30)"
}

case "${1:-status}" in
  wake|on)   cmd_wake ;;
  off)       cmd_off ;;
  bright)    shift; cmd_bright "${1:-}" ;;
  status)    cmd_status ;;
  *)         say "uso: screenctl.sh {wake|off|bright N|status}"; exit 2 ;;
esac
