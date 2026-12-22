# Android Dashboard para Termux

Panel web ligero para reutilizar un teléfono Android como pantalla de estado: reloj, clima,
batería, memoria, almacenamiento y servicios. Opcionalmente muestra cámaras de red RTSP.
El servidor está escrito en Python estándar y el frontend en HTML/CSS/JS; no requiere pip ni
frameworks de frontend.

El proyecto se desarrolló y se probó en un **BLU G60 con Android 9, sin root**. Está pensado
para otros teléfonos Android que puedan ejecutar Termux, pero no todos los modelos, versiones,
permisos o aplicaciones de kiosk han sido verificados. BLU G60 es el equipo de referencia,
no un requisito ni una identificación fija del runtime.

## Funciones

- **Estado del dispositivo**: batería y temperatura (si `termux-api` funciona), uptime, RAM,
  espacio disponible en el almacenamiento indicado, IP local y procesos detectados.
- **Clima**: datos de Open-Meteo y alertas configurables, sin API key. Coordenadas y zona horaria
  configurables por ubicación.
- **Rotación automática** entre el reloj y el clima.
- **Cámaras opcionales**: supervisión de flujos RTSP compatibles con ffmpeg, con imagen JPEG
  para cada canal configurado.
- **Kiosk opcional**: la página se adapta a pantallas angostas y se puede abrir desde cualquier
  navegador WebView; WebView Kiosk es sólo una opción usada en el dispositivo de referencia.

## Requisitos

### Base

- Android con Termux instalado desde una fuente compatible (F-Droid o GitHub; no mezclar fuentes
  de APKs de Termux y sus complementos).
- Python 3 disponible en Termux (`pkg install python`).
- Conexión a Internet para consultar Open-Meteo.

### Opcionales

- `termux-api` en Termux **y la app Termux:API instalada/abierta desde la misma fuente** para
  mostrar batería/temperatura. Si no está disponible, el panel sigue funcionando y muestra
  `--` para esas lecturas.
- `ffmpeg` (`pkg install ffmpeg`) sólo si se habilitan cámaras RTSP.
- `termux-services` sólo si se quiere mantener los procesos como servicios runit.
- Termux:Boot sólo para iniciar servicios tras reiniciar Android.
- Una app de kiosk/WebView si se quiere dedicar el teléfono al panel. No hace falta para usarlo
  desde el navegador.
- DVR/cámaras con RTSP accesible desde el teléfono para la vista de cámaras.

MQTT, `mosquitto`, `qjs` y el control de brillo **no son requisitos del servidor base**. El
apagado físico de pantalla también depende de permisos y de las funciones de la app kiosk; el
panel por sí solo no puede garantizarlo en todos los fabricantes Android.

## Instalación rápida

```sh
pkg update
pkg install python
# Opcional: pkg install termux-api ffmpeg termux-services

git clone https://github.com/marcosmera/termux_dashboard.git ~/dashboard
cd ~/dashboard
cp config.example.json config.json
chmod 600 config.json
```

Editá `config.json`: definí el nombre, latitud, longitud y zona horaria de tu ubicación, y elegí
si habilitás cámaras. Después iniciá el servidor en Termux:

```sh
cd ~/dashboard
python server.py
```

Abrí `http://127.0.0.1:8099/` en el navegador del teléfono o en una WebView local. Por defecto
el servidor escucha sólo en loopback, no en la LAN. Para detenerlo, `Ctrl-C`.

Para consultar el estado desde la misma terminal:

```sh
curl -s http://127.0.0.1:8099/api/stats | python -m json.tool
curl -s http://127.0.0.1:8099/api/weather | python -m json.tool
curl -s http://127.0.0.1:8099/api/cam/state | python -m json.tool
```

### Opcional: iniciar automáticamente

Termux:Boot y `termux-services` permiten instalar servicios persistentes, pero este repositorio
no incluye definiciones runit ni scripts de boot. La configuración exacta depende de cómo
instales Termux, de la ruta `$PREFIX` del dispositivo y de tus necesidades; no copies servicios
de otra instalación sin revisar esas rutas.

## Configuración

`config.example.json` es una plantilla; copiá y editá `config.json` (ignorado por git). No
commitees ese archivo: puede contener la contraseña del DVR.

- `location.name`, `lat`, `lon`, `province`: nombre y coordenadas para Open-Meteo. Reemplazá
  los valores de ejemplo antes de usar el pronóstico; `0, 0` es sólo un valor neutro y no tu ciudad.
- `location.timezone`: zona IANA (por ejemplo `America/Argentina/Buenos_Aires`) o `auto` para que
  Open-Meteo la derive de las coordenadas.
- `device.model` y `device.android`: opcionales. Vacíos, se detecta el modelo y la versión Android
  mediante `getprop`; en otros entornos se usan valores neutrales (`Android device` y `null`).
- `server.host` / `server.port`: dirección y puerto. Dejá `127.0.0.1` para acceso sólo local.
  `0.0.0.0` expone el servicio en las interfaces de red; hacelo sólo en una red confiable y con
  controles de acceso externos, porque el servidor no implementa autenticación.
- `server.disk_path`: directorio cuyo sistema de archivos se reporta. Vacío, usa `$HOME` de
  Termux, que es más portable entre dispositivos que una ruta Android fija.
- `schedule.screen_on` / `screen_off`: horario de pantalla usado por integraciones externas; el
  servidor HTTP no controla por sí mismo el backlight ni el bloqueo de Android.
- `rotate_secs`: segundos por panel. `refresh_secs`: intervalo de consulta meteorológica.
- `alerts.*`: umbrales para lluvia, tormenta y temperaturas.
- `camera.enabled`: `false` para deshabilitar cámaras (recomendado hasta configurar un DVR).
- `camera.dvr.host`, `rtsp_port`, `user`, `password`, `channels`, `stream`: conexión RTSP.
- `camera.preview.fps`, `width`, `quality`: tamaño y cadencia de las imágenes.

Las credenciales RTSP quedan en `config.json`, con permisos `600`; no las pongas en HTML ni en
el repositorio. Las URLs RTSP pueden verse en la lista de procesos del mismo usuario mientras
ffmpeg esté activo. Preferí una cuenta DVR de sólo lectura.

## API

| Ruta | Descripción |
|---|---|
| `GET /` | Panel reloj/clima. |
| `GET /cams` | Vista de cámaras, si está habilitada. |
| `GET /api/stats` | Batería, RAM, almacenamiento, uptime, IP, procesos y dispositivo. |
| `GET /api/weather` | Pronóstico cacheado y alertas. |
| `GET /api/cam/state` | Estado de canales RTSP configurados. |
| `GET /api/cam/<N>.jpg` | Último JPEG del canal `N`. |
| `GET /healthz` | Respuesta `ok` para health checks. |

## Cámaras RTSP

La vista de cámaras es opcional y depende del DVR: el formato RTSP y la ruta de URL pueden variar
entre fabricantes. La implementación actual construye URLs compatibles con DVR XMEye/
NETSurveillance; puede requerir adaptación para otros equipos. El ejemplo deja las cámaras
apagadas y el host/usuario vacíos. Activá `camera.enabled` sólo tras configurar el host,
credenciales, canales reales y stream. ffmpeg crea un proceso por canal.

La vista de diagnóstico `cams.py` incluye `url`, `state` y `probe`; por ejemplo, `python cams.py
url 1` imprime la URL del primer canal. Evitá compartir esa salida si la URL contiene credenciales.

Las mediciones de consumo y compatibilidad que siguen son **del DVR XMEye y BLU G60 usados al
desarrollar**, no una promesa para cualquier Android o cámara:

- Substream medido: 352×288 a 25 fps, ~167 kbps; el panel lo remuestrea a 1 fps.
- En el ensayo de referencia, ocho canales se abrieron de forma escalonada y dieron frames sin
  reinicios durante unos minutos. La carga y memoria variarán con el SoC y la resolución.
- El DVR probado se degradaba con conexiones simultáneas; por eso el supervisor escalona el
  inicio de canales y aplica backoff.

## Desarrollo y pruebas

No se necesita red ni un DVR para ejecutar la suite:

```sh
python -m unittest discover -s t -v
python -m py_compile server.py weather.py cams.py device.py
python -m json.tool config.example.json >/dev/null
git diff --check
```

`python cams.py state` y `python cams.py probe 1 5` sí acceden al DVR configurado; usalos sólo
cuando corresponda. `cam.sh` es una herramienta de diagnóstico manual y requiere ffmpeg.

## Notas de compatibilidad

- Termux usa Android como entorno de ejecución, pero los permisos y valores disponibles varían por
  dispositivo. Si `getprop` no existe, se usa identidad neutral; batería puede no estar disponible
  sin Termux:API.
- El servidor usa `CLOCK_BOOTTIME` cuando está disponible y consulta `/proc` con tolerancia a
  permisos restringidos; algunas métricas pueden aparecer vacías en otros Android.
- Mantener procesos en segundo plano depende de las restricciones de batería del fabricante.
  Excluí Termux de la optimización de batería si Android lo suspende.
- Se verificó la instalación en BLU G60 / Android 9; otros dispositivos Termux son compatibles
  como objetivo, pero requieren validación propia de sus apps, permisos y hardware.
