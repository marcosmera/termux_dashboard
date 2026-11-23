# Panel BLU G60 — reloj, clima y cámaras

Convertí un **BLU G60** (Android 9, sin root) en un panel de pared permanente: reloj, clima y
las 8 cámaras del DVR, servido por el propio teléfono en `http://127.0.0.1:8099` y abierto a
pantalla completa con **WebView Kiosk**.

Sin frameworks, sin build y **sin dependencias de pip**: el backend es Python stdlib, el
frontend es HTML/CSS/JS plano, y las cámaras salen del RTSP del DVR con `ffmpeg`.

Repositorio: <https://github.com/marcosmera/termux_dashboard>

## Qué hace

- **Panel Reloj**: hora gigante, fecha es-AR, batería, temperatura, uptime, RAM, disco y
  estado de servicios. Se refresca cada 5 s.
- **Panel Clima**: ahora (temperatura, sensación, viento, humedad), hoy, mañana y próximas
  6 h. Barra de alerta arriba si hay lluvia, tormenta, calor o frío. Se refresca cada 30 s.
- Los dos paneles **rotan solos cada 20 s** (`rotate_secs` en el config).
- **📹 Cámaras**: botón fijo que abre la vista de las 8 cámaras del DVR en un overlay
  (iframe de `/cams`), sin salir del kiosco. Grilla auto-ajustada y modo foco por cámara.
- **22:00 → 06:30 la pantalla queda negra** (CSS + backlight a 0). Vuelve sola a las 06:30.

## Arquitectura

```mermaid
flowchart LR
  K["WebView Kiosk<br/>index.html"] -->|"/api/stats 5s"| S["server.py :8099"]
  K -->|"/api/weather 30s"| S
  K -->|"iframe /cams<br/>/api/cam/N.jpg 1s"| S
  S --> W["weather.py"] --> OM["Open-Meteo<br/>(sin key)"]
  S --> C["cams.py<br/>1 ffmpeg por canal"] -->|"RTSP sub 1 fps"| D["DVR XMEYE :554"]
  SC["screenclock.sh<br/>(runit)"] -->|"MQTT wk/command"| K
  SC -->|"termux-brightness"| A["Android"]
```

## Estructura del repositorio

| Archivo | Qué hace |
|---|---|
| `server.py` | HTTP server stdlib. Rutas `/`, `/cams`, `/api/*` y `/healthz`. Hilo de clima cada `refresh_secs`; supervisa las cámaras vía `cams.py`. |
| `index.html` | Los dos paneles, la rotación, la barra de alerta, el apagón por reloj y el botón **📹 Cámaras** con su overlay. |
| `cams.html` | Vista de cámaras: grilla N tiles, 1 fps por cámara, badge de frescura y modo foco. |
| `cams.py` | Supervisor de cámaras: un `ffmpeg` por canal, arranque escalonado, backoff, último frame en RAM. También CLI (`url`, `state`, `probe`). |
| `cam.sh` | Captura manual de un canal a JPEG en `state/` (diagnóstico). |
| `weather.py` | Fuente única **Open-Meteo**: arma `weather.json` y calcula las alertas. |
| `screenclock.sh` | Scheduler del encendido/apagado: loop supervisado por runit, sobrevive reboots. |
| `screenctl.sh` | Control manual de pantalla: `wake`, `off`, `bright N`, `status`. |
| `simclock.sh` | Simula el ciclo completo sin esperar a las 22:00 (`plan`, `noche`, `live`, `all`). |
| `config.example.json` | Plantilla de configuración. Se copia a `config.json` (ignorado por git). |
| `t/test_alerts.py` | 22 casos borde de `build_alerts` sin red. |
| `t/test_cams.py` | 94 casos de la vista de cámaras y del server sin red. |
| `service/dashboard/run` | Servicio runit del server. |
| `service/screenclock/run` | Servicio runit del scheduler. |
| `boot/start-services` | Arranque tras reboot (Termux:Boot): wake-lock, sshd, runsvdir. |

## Requisitos

- Android con **Termux** (probado en BLU G60, Android 9, sin root).
- Paquetes de Termux:

```bash
pkg install python ffmpeg termux-api termux-services mosquitto qjs
```

  - `mosquitto` sólo hace falta para el `wakeScreen` por MQTT.
  - `qjs` sólo lo usa `simclock.sh noche` (tests del apagón); el panel no lo necesita.
- App **WebView Kiosk** (`uk.nktnet.webviewkiosk`) como frontend.
- Un DVR XMEYE/NETSurveillance con RTSP abierto (puerto 554).
- **Cero dependencias de pip.**

## Instalación

```bash
git clone https://github.com/marcosmera/termux_dashboard.git ~/dashboard
cd ~/dashboard

# 1. Configuracion (credenciales del DVR)
cp config.example.json config.json
chmod 600 config.json
$EDITOR config.json          # ciudad, horarios, host/usuario/password del DVR

mkdir -p ~/logs

# 2. Servicios runit
mkdir -p "$PREFIX/var/service/dashboard" "$PREFIX/var/service/screenclock"
cp service/dashboard/run   "$PREFIX/var/service/dashboard/run"
cp service/screenclock/run "$PREFIX/var/service/screenclock/run"
chmod +x "$PREFIX/var/service/dashboard/run" "$PREFIX/var/service/screenclock/run"

sv up dashboard
sv up screenclock

# 3. Arranque tras reboot (Termux:Boot instalado y abierto una vez)
mkdir -p ~/.termux/boot
cp boot/start-services ~/.termux/boot/start-services
chmod +x ~/.termux/boot/start-services
```

Abrir el kiosco:

```bash
am start -n uk.nktnet.webviewkiosk/.MainActivity \
         -a android.intent.action.VIEW -d "http://127.0.0.1:8099/"
```

En WebView Kiosk conviene dejar: barra oculta, *keep screen on*, y MQTT a
`127.0.0.1:1883` con topic `wk/command` (para el `wakeScreen` de las 06:30).

> **Zona horaria**: los servicios exportan `TZ=ART3` (UTC-3 fijo, sin DST), porque Termux no
> trae `tzdata` en este equipo. Si no estás en Argentina, ajustá esa línea en
> `service/*/run` y `screenclock.sh`.

## Configuración

Todo vive en `config.json` (copiado de `config.example.json`). El server relee los umbrales
de clima en cada refresco; los cambios de `camera` requieren `sv restart dashboard`.

| Clave | Para qué |
|---|---|
| `location.name/lat/lon/province` | Ciudad que se muestra y coordenadas para Open-Meteo. |
| `schedule.screen_on` / `screen_off` | Ventana de pantalla encendida (default `06:30`–`22:00`). |
| `rotate_secs` | Segundos por panel antes de rotar (default 20). |
| `refresh_secs` | Cada cuánto se consulta Open-Meteo (default 600). |
| `alerts.*` | Umbrales de lluvia, tormenta, frío y calor (ver tabla de alertas). |
| `camera.enabled` | Prende o apaga todo el subsistema de cámaras. |
| `camera.dvr.host/rtsp_port` | DVR y puerto RTSP. |
| `camera.dvr.user/password` | Credenciales del DVR. |
| `camera.dvr.channels` | Canales reales con cámara (no los 8 a ciegas). |
| `camera.dvr.stream` | `"sub"` = 352×288, `"main"` = 1280×720. |
| `camera.preview.fps/width/quality` | Remuestreo del frame que se sirve al panel. |

### Credenciales del DVR — manejo

- La contraseña vive **sólo** en `config.json`, con `chmod 600`, y ese archivo está en
  `.gitignore`. El repo sólo versiona `config.example.json`.
- El HTML servido **nunca** contiene credenciales: `/api/cam/N.jpg` devuelve un JPEG y nada más.
- La URL RTSP (que incluye usuario y contraseña) se pasa a `ffmpeg` como argumento; en Android
  con `hidepid`, otros UIDs no pueden leerla. No se escribe en logs.
- Si el DVR permite *live view* sin contraseña, dejá `password` vacío. Si no, usá un usuario
  dedicado con permiso sólo de visualización, no el `admin` del equipo.
- Nunca hagas commit de `config.json`. Si ya se filtró, cambiá la clave del DVR.

## API

| Ruta | Devuelve |
|---|---|
| `GET /` | Panel principal (reloj/clima). |
| `GET /cams` | Vista de cámaras. |
| `GET /api/stats` | Batería, RAM, disco, uptime, IP, servicios, configuración de UI. |
| `GET /api/weather` | Último clima conocido (no bloquea; sirve el cache). |
| `GET /api/cam/state` | Salud por canal: `pid`, `frames`, `restarts`, `age_s`, `error`. |
| `GET /api/cam/<N>.jpg` | Último frame del canal `N` (200 JPEG) o `404` si no hay señal. |
| `GET /healthz` | `ok`. |

El server escucha **sólo en 127.0.0.1:8099**: no queda expuesto a la LAN.

```bash
curl -s localhost:8099/api/stats | python3 -m json.tool
curl -s localhost:8099/api/weather | python3 -m json.tool
curl -s localhost:8099/api/cam/state | python3 -m json.tool
curl -s -o /dev/null -w '%{http_code}\n' localhost:8099/api/cam/1.jpg
```

## Cámaras del DVR (XMEYE / RTSP)

El DVR es un **Xiongmai / NETSurveillance**: web con ActiveX (`m.jsp`, muerta en cualquier
navegador moderno), protocolo propietario en el 34567 para la app XMEye y **RTSP abierto en el
554**, que es lo que usa este panel.

| Dato | Valor medido |
|---|---|
| Stream principal | 1280×720 @ 25 fps, ~1.07 Mbps |
| **Substream (el que usa el panel)** | **352×288 @ 25 fps, ~167 kbps** |
| Snapshot por HTTP | **no existe** en este firmware |
| ONVIF | no |
| CPU del panel | **4.4 % de un core** por cámara a 1 fps |
| **8 cámaras juntas** | **43.5 % de un core = 5.4 % del SoC de 8 núcleos**, 8 ffmpeg, ~407 MB RSS |
| Estabilidad (8 canales, 3 min+) | 1439 frames, **0 restarts**, `age_s` < 2 s |
| Latencia | ~1 s (1 frame por segundo, el precio de no transcodificar) |

Ojo con el firmware: `/webcapture.jpg` **no da 404** — contesta **HTTP 200** con un cuerpo de
120 B que dice `404 File Not Found`, y una ruta inventada devuelve el mismo cuerpo con el mismo
md5. **Miente con el status code.** Validar sólo `http_code` guarda HTML creyendo que es una
foto. `/snap.jpg` sí es una imagen real, pero un asset de 36×25 idéntico en todos los canales.

### Cómo funciona

```
DVR :554 (RTSP substream)  →  ffmpeg (1 por canal, -rtsp_transport tcp)
                           →  MJPEG por stdout → cams.py parte por SOI/EOI
                           →  último frame completo en RAM
                           →  GET /api/cam/N.jpg (cams.html lo pinta cada 1 s)
```

- **`cams.py`** es el supervisor: un `ffmpeg` por canal, arranque **escalonado 3 s**, backoff
  5 s → 60 s si el proceso muere, y `state()` con `pid`, `frames`, `restarts`, `age_s`.
- **El frame no toca el disco.** 60 KB/s por cámara a 1 fps sobre la eMMC serían ~5 GB/día de
  desgaste gratis; en RAM no cuesta nada y evita servir un JPEG a medio escribir.

### El límite que condiciona el diseño

El DVR **castiga las conexiones RTSP en paralelo**: 16 `DESCRIBE` simultáneos lo dejaron
respondiendo con stalls de 30 s durante varios minutos (se recuperó solo). De ahí las reglas:
**una conexión por cámara, aperturas en serie, cero reintentos en paralelo, ningún
"reconectar al refrescar"**.

Además, `DESCRIBE` **no valida el número de canal**: los 8 canales contestan 200 aunque no haya
cámara conectada. El número real de cámaras hay que ponerlo a mano en `channels`.

Que los 8 sean cámaras reales se comprobó por software: frames con **md5 distinto**, brillo
medio entre 89 y 127 (ninguno negro ni quemado) y diferencia temporal de 2.2 a 4.2 sobre 255
(ninguno congelado). Un canal vacío da frame negro y diferencia 0.

### Grilla y modo foco

`cams.html` arma la grilla con N cámaras, no con un número fijo: prueba todas las cantidades
de columnas, descarta las que no entran en el alto disponible y elige el tile más grande
**prefiriendo grillas sin huecos** (8 = 2×4 o 4×2, nunca 3×3 con un casillero vacío). Los tiles
son 4:3 igual que el substream: sin recorte ni deformación.

| Pantalla (CSS px) | 8 cámaras quedan en | Tile |
|---|---|---|
| BLU G60 a dpr 2 (360×760) | 2 × 4 | 171×128 |
| BLU G60 a dpr 2.6 (360×660) | 2 × 4 | 171×128 |
| tablet 768×1024 | 2 × 4 | 308×231 |
| desktop 1280×800 | 4 × 2 | 312×234 |

Verificado sobre la geometría real (header + footer + padding): **0 casos de overflow** de
1/2/4/6/8 cámaras en 6 viewports. Si algo no entrara, `main` scrollea en vez de recortar: una
cámara fuera de pantalla es peor que un scroll.

Un tap (o Enter/Espacio) sobre un tile la deja sola a pantalla completa. Se sale con otro tap,
**↩ Todas**, **Esc** o **↩ Panel**. En foco sólo se refresca la cámara elegida; los 8 ffmpeg del
server siguen corriendo (el ahorro es del panel, no del DVR).

### Lo que NO se puede

- **Embeber la app XMEye** en el kiosco: es nativa y el kiosco muestra una sola página web.
- **RTSP directo** en un `<img>`/`<video>`: Chromium no lo reproduce.
- **Pedir snapshot por HTTP**: este firmware no lo tiene.

## Alertas de clima

Todo sale de **Open-Meteo**, sin key y sin token que venza. Los umbrales viven en
`config.json → alerts` y se pueden tocar sin reiniciar el server (el refresco los relee).

| Alerta | Dispara cuando | Nivel | Claves |
|---|---|---|---|
| **Tormenta fuerte** | WMO 96/99 (granizo), **o** ráfagas ≥ 70 km/h, **o** ≥ 20 mm, **o** CAPE ≥ 2000 J/kg | 🔴 rojo | `storm_gust_kmh`, `storm_mm`, `storm_cape` |
| **Tormenta** | WMO 95/96/99 sin los refuerzos de arriba | 🟠 naranja | — |
| **Chaparrones** | familia `showers` y prob. ≥ 40 % | 🟠/🟡 | `storm_prob` |
| **Lluvia** | prob. ≥ 60 % **o** ≥ 1 mm (rojo desde 25 mm) | 🟡/🟠/🔴 | `rain_prob`, `rain_mm` |
| **Calor extremo** | máxima ≥ 35 °C | 🟠 naranja | `heat_extreme_c` |
| **Calor** | máxima ≥ 30 °C | 🟡 amarillo | `heat_c` |
| **Frío** | mínima < 10 °C | 🟡 amarillo | `cold_c` |

Detalles que ya nos mordieron y quedaron resueltos:

- **Se mira la ventana de 12 h Y el día completo**, no sólo las próximas horas: si no, la
  lluvia de la tarde desaparecía cuando se consultaba a la madrugada.
- **"Fuerte" no es sólo el código WMO**: una tormenta 95 puede ser un chaparrón o un temporal.
- **No se duplica**: si hay tormenta, no se agrega además la alerta de lluvia.
- **Nulos no rompen nada**: un `null` de Open-Meteo se ignora.

## Pantalla: encendido y apagado

Pedido original: "se enciende 06:30 y se apaga 22:00". En Android sin root ni adb hay tres
niveles distintos, y conviene saber cuál es real:

| Vía | Enciende | Apaga | Permisos | Estado |
|---|---|---|---|---|
| **CSS** (negro por reloj) | sí, visual | no — el backlight sigue prendido | ninguno | ✅ 22:00–06:30 |
| **MQTT `wakeScreen`** del kiosco | **sí, de verdad** | no | ninguno | ✅ probado |
| **`termux-brightness 0`** | — | casi: backlight a 0 | `WRITE_SETTINGS` | ✅ probado |
| **MQTT `lock_device`** | — | **sí, apaga de verdad** | *device owner* / Dhizuku | ⛔ no aplicable sin adb |

En la práctica el apagón es **negro por CSS + backlight en 0**: sin luz emitida, el táctil sigue
vivo y el panel consume algo. `lock_device` ya está en `screenctl.sh off` y el broker lo acepta;
el kiosco lo ignora hasta que tenga device owner. Si algún día se flashea, funciona sin tocar
el script.

```bash
~/dashboard/screenctl.sh wake       # wakeScreen por MQTT (+ brillo si hay permiso)
~/dashboard/screenctl.sh off        # brillo 0 + intento de lock_device
~/dashboard/screenctl.sh bright 20  # brillo puntual 0-255
~/dashboard/screenctl.sh status     # broker, permiso, topic, estado del kiosco
```

El apagón nocturno **no depende de este script**: lo hace `index.html` comparando la hora, así
que funciona aunque el cron o el kiosco estén caídos.

## Tests

Todo corre sin red y sin tocar el DVR:

```bash
python3 t/test_alerts.py    # 22 PASS, 0 FAIL  (build_alerts)
python3 t/test_cams.py      # 94 PASS, 0 FAIL  (RTSP, MJPEG, estado, grilla, foco, rutas)

./simclock.sh plan          # 11 casos del scheduler con hora falseada
./simclock.sh noche         # 21 casos de inNight() extraída del index.html real
./simclock.sh live          # ciclo real comprimido (BAJA EL BRILLO 2 MIN)
```

`simclock.sh` prueba sobre el código que corre, no sobre una copia: `screenclock.sh` con hora
falseada e `inNight()` extraída del `index.html` servido. Los ganchos (`SCREENCLOCK_NOW`,
`SCREENCLOCK_ONCE`, `SCREENCLOCK_LOG`) están vacíos por defecto, así que el servicio real se
comporta igual.

## Operación

```bash
sv status  "$PREFIX/var/service/dashboard"
sv restart "$PREFIX/var/service/dashboard"   # aplica cambios de código
sv restart "$PREFIX/var/service/screenclock"
tail -f ~/logs/dashboard.log                 # requests, "[clima] ok=..." y errores
tail -f ~/logs/screenclock.log               # "proximo: wake en 4h11m" y cada disparo
```

`am start` devolviendo `Warning: Activity not started, intent has been delivered to
currently running top-most instance` **no es un error**: recibió la URL nueva. La prueba real
son los `GET /api/stats` cada 5 s en el log.

## Notas de Termux / Android

| Problema | Causa | Solución |
|---|---|---|
| `date` cree que es UTC | Termux no trae `tzdata`; `pkg install tzdata` no existe en este mirror | `export TZ=ART3` (UTC-3 fijo, sin DST) en los servicios |
| `/proc/uptime`, `/proc/stat`, `/proc/loadavg` | `hidepid` / permisos | `time.clock_gettime(CLOCK_BOOTTIME)`; `load` se omite |
| `ps -A` ve 18 procesos | `hidepid` | `pgrep -f` + `/proc/<pid>/cmdline` del propio UID |
| `settings`, `dumpsys`, `cmd appops`, `screencap` | Security exception / no-op silencioso | detección por intento real + caché |
| `termux-battery-status` colgado y `termux-wake-lock` rc=0 sin efecto | `com.termux.api` en *stopped state* (APK instalado pero nunca abierto) | abrir su activity y probar con `timeout 10 termux-battery-status` |
| Procesos `libexec/termux-api` huérfanos comiendo RAM | `subprocess.run(timeout=)` mata sólo el `sh` intermedio | `server.py` abre sesión propia y mata el grupo (`killpg`) |
