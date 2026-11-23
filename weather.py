#!/usr/bin/env python3
"""Panel de clima: Open-Meteo (libre, sin key) y alertas propias.

Fuente unica. El servicio meteorologico oficial se probo y se descarto: su boletin vive
detras de Cloudflare (403 por fingerprint TLS) y el token anonimo vence cada
hora, asi que nunca fue confiable. Open-Meteo no necesita nada y siempre
responde; con sus datos alcanza para lluvia, tormenta fuerte, calor y frio.
"""
import json
import os
import subprocess
import sys
import time
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(HERE, "config.json")
OUT_PATH = os.path.join(HERE, "weather.json")
UA = "blu-g60-dashboard/1.0 (termux)"

# WMO -> (texto, familia). Las familias son las que disparan alertas.
WMO = {
    0: ("Despejado", "clear"), 1: ("Mayormente despejado", "clear"),
    2: ("Parcialmente nublado", "cloud"), 3: ("Nublado", "cloud"),
    45: ("Niebla", "fog"), 48: ("Niebla con escarcha", "fog"),
    51: ("Llovizna leve", "drizzle"), 53: ("Llovizna", "drizzle"),
    55: ("Llovizna fuerte", "drizzle"), 56: ("Llovizna helada", "drizzle"),
    57: ("Llovizna helada fuerte", "drizzle"),
    61: ("Lluvia leve", "rain"), 63: ("Lluvia", "rain"), 65: ("Lluvia fuerte", "rain"),
    66: ("Lluvia helada", "rain"), 67: ("Lluvia helada fuerte", "rain"),
    71: ("Nieve leve", "snow"), 73: ("Nieve", "snow"), 75: ("Nieve fuerte", "snow"),
    77: ("Granos de nieve", "snow"),
    80: ("Chaparrones leves", "showers"), 81: ("Chaparrones", "showers"),
    82: ("Chaparrones fuertes", "showers"),
    85: ("Chaparrones de nieve", "snow"), 86: ("Chaparrones de nieve fuertes", "snow"),
    95: ("Tormenta", "storm"), 96: ("Tormenta con granizo", "storm"),
    99: ("Tormenta fuerte con granizo", "storm"),
}
STORM_CODES = (95, 96, 99)
HAIL_CODES = (96, 99)          # granizo: tormenta fuerte por definicion
LEVEL_ORDER = {"rojo": 0, "naranja": 1, "amarillo": 2, "info": 3}


def load_config():
    with open(CONFIG_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def _get_json(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA,
                                               "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "replace"))
    except Exception:
        # fallback: curl, que en este telefono es mas confiable que urllib
        try:
            out = subprocess.run(["curl", "-sS", "--max-time", str(timeout),
                                  "-A", UA, url],
                                 capture_output=True, text=True,
                                 timeout=timeout + 5).stdout
            return json.loads(out)
        except Exception:
            return None


def open_meteo(loc):
    q = {
        "latitude": loc["lat"], "longitude": loc["lon"],
        "current": ("temperature_2m,apparent_temperature,relative_humidity_2m,"
                    "precipitation,weather_code,wind_speed_10m,"
                    "wind_gusts_10m,wind_direction_10m,is_day"),
        "hourly": ("temperature_2m,precipitation_probability,precipitation,"
                   "weather_code,wind_gusts_10m,cape"),
        "daily": ("weather_code,temperature_2m_max,temperature_2m_min,"
                  "precipitation_probability_max,precipitation_sum,sunrise,sunset"),
        "timezone": "America/Argentina/Buenos_Aires",
        "forecast_days": 3,
    }
    url = "https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode(q)
    return _get_json(url)


def _hour_slice(om, count=12):
    """Las proximas `count` horas desde la hora actual."""
    h = om.get("hourly") or {}
    times = h.get("time") or []
    now = om.get("current", {}).get("time", "")[:13]
    start = 0
    for i, t in enumerate(times):
        if t[:13] >= now:
            start = i
            break
    out = []
    for i in range(start, min(start + count, len(times))):
        code = (h.get("weather_code") or [None])[i]
        out.append({
            "t": times[i][11:16],
            "temp": (h.get("temperature_2m") or [None])[i],
            "prob": (h.get("precipitation_probability") or [None])[i],
            "mm": (h.get("precipitation") or [None])[i],
            "gust": (h.get("wind_gusts_10m") or [None])[i],
            "cape": (h.get("cape") or [None])[i],
            "code": code,
            "desc": WMO.get(code, ("—", "?"))[0],
        })
    return out


def _day(om, idx):
    d = om.get("daily") or {}
    def pick(key):
        arr = d.get(key) or []
        return arr[idx] if idx < len(arr) else None
    code = pick("weather_code")
    return {
        "date": pick("time"),
        "min": pick("temperature_2m_min"),
        "max": pick("temperature_2m_max"),
        "rain_prob": pick("precipitation_probability_max"),
        "rain_mm": pick("precipitation_sum"),
        "sunrise": (pick("sunrise") or "")[11:16],
        "sunset": (pick("sunset") or "")[11:16],
        "code": code,
        "desc": WMO.get(code, ("—", "?"))[0],
    }


def _nums(seq):
    return [v for v in seq if isinstance(v, (int, float))]


def build_alerts(hours, today, cfg_alerts):
    """Alertas del dia. Ojo: mirar SOLO las proximas 12 h es un error que ya
    nos mordio — la lluvia de la tarde no aparece en esa ventana a la madrugada.
    Por eso se evalua ventana corta (12 h) Y el dia completo."""
    a = cfg_alerts
    alerts = []
    probs = _nums(h.get("prob") for h in hours)
    mms = _nums(h.get("mm") for h in hours)
    gusts = _nums(h.get("gust") for h in hours)
    capes = _nums(h.get("cape") for h in hours)
    codes12 = [h.get("code") for h in hours if h.get("code") is not None]
    max_prob12 = max(probs) if probs else 0
    mm12 = sum(mms)
    gust12 = max(gusts) if gusts else 0
    cape12 = max(capes) if capes else 0
    fams = {WMO.get(c, ("", "?"))[1] for c in codes12}

    d_prob = today.get("rain_prob") or 0
    d_mm = today.get("rain_mm") or 0
    max_prob = max(max_prob12, d_prob)
    mm = max(mm12, d_mm)
    ventana = "en las próximas 12 h" if mm12 >= d_mm else "en el día"
    storm_codes = [c for c in codes12 if c in STORM_CODES]
    if not storm_codes and today.get("code") in STORM_CODES:
        storm_codes = [today["code"]]

    # --- tormenta: el codigo WMO manda; "fuerte" necesita un segundo dato
    if storm_codes:
        hail = any(c in HAIL_CODES for c in storm_codes)
        # rafagas fuertes, mucha agua o energia convectiva alta = tormenta fuerte
        gust_hit = gust12 >= a.get("storm_gust_kmh", 70)
        mm_hit = mm >= a.get("storm_mm", 20)
        cape_hit = cape12 >= a.get("storm_cape", 2000)
        heavy = hail or gust_hit or mm_hit or cape_hit
        why = []
        if hail:
            why.append("granizo")
        if gust_hit:
            why.append("ráfagas %d km/h" % round(gust12))
        if mm_hit:
            why.append("%.1f mm" % mm)
        if cape_hit:
            why.append("CAPE %d J/kg" % round(cape12))
        alerts.append({
            "level": "rojo" if heavy else "naranja",
            "icon": "⛈",
            "title": "Tormenta fuerte" if heavy else "Tormenta",
            "detail": f"Tormenta prevista {ventana} · {mm:.1f} mm · "
                      f"prob. máx {max_prob}%"
                      + (" · " + " · ".join(why) if why else ""),
            "source": "Open-Meteo",
        })
    elif "showers" in fams and max_prob >= a.get("storm_prob", 40):
        alerts.append({
            "level": "naranja" if max_prob >= 70 and mm >= 5 else "amarillo",
            "icon": "🌦",
            "title": "Chaparrones",
            "detail": f"Chaparrones {ventana} · prob. {max_prob}% · {mm:.1f} mm",
            "source": "Open-Meteo",
        })

    # --- lluvia (si no hubo tormenta/chaparrones, para no duplicar)
    if not alerts:
        rainy = (max_prob >= a.get("rain_prob", 60)
                 or mm >= a.get("rain_mm", 1.0))
        if rainy:
            if mm >= 25:
                level = "rojo"
            elif mm >= 7:
                level = "naranja"
            else:
                level = "amarillo"
            alerts.append({
                "level": level, "icon": "🌧", "title": "Lluvia",
                "detail": f"Lluvia {ventana} · probabilidad {max_prob}% · "
                          f"{mm:.1f} mm acumulados",
                "source": "Open-Meteo",
            })

    # --- temperatura extrema: frio < 10 C, calor >= 30 C
    cold_c = a.get("cold_c", 10.0)
    if today.get("min") is not None and today["min"] < cold_c:
        alerts.append({
            "level": "amarillo", "icon": "🥶", "title": "Frío extremo",
            "detail": f"Mínima {today['min']:.1f} °C (umbral {cold_c:.0f} °C)",
            "source": "Open-Meteo",
        })
    heat_c = a.get("heat_c", 30.0)
    if today.get("max") is not None and today["max"] >= heat_c:
        # 30-34,9 = calor; 35+ = extremo. Si ya esta arriba del umbral ahora,
        # se dice, porque cambia la decision de salir a la calle.
        extreme = today["max"] >= a.get("heat_extreme_c", 35.0)
        now_hot = (today.get("temp_now") is not None
                   and today["temp_now"] >= heat_c)
        alerts.append({
            "level": "naranja" if extreme else "amarillo",
            "icon": "🥵",
            "title": "Calor extremo" if extreme else "Calor",
            "detail": f"Máxima {today['max']:.1f} °C (umbral {heat_c:.0f} °C)"
                      + (" · ahora mismo ya está en %.1f °C" % today["temp_now"]
                         if now_hot else ""),
            "source": "Open-Meteo",
        })

    alerts.sort(key=lambda x: LEVEL_ORDER.get(x["level"], 9))
    return alerts


def build():
    cfg = load_config()
    loc = cfg["location"]
    om = open_meteo(loc)
    if not om:
        return {"ok": False, "error": "Open-Meteo sin respuesta",
                "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    cur = om.get("current") or {}
    code = cur.get("weather_code")
    hours = _hour_slice(om, 12)
    today = _day(om, 0)
    tomorrow = _day(om, 1)
    today["temp_now"] = cur.get("temperature_2m")
    alerts = build_alerts(hours, today, cfg.get("alerts", {}))
    return {
        "ok": True,
        "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "source": "Open-Meteo",
        "location": {"name": loc.get("name"), "lat": loc.get("lat"),
                     "lon": loc.get("lon"), "province": loc.get("province")},
        "current": {
            "temp": cur.get("temperature_2m"),
            "feels": cur.get("apparent_temperature"),
            "humidity": cur.get("relative_humidity_2m"),
            "precip": cur.get("precipitation"),
            "wind": cur.get("wind_speed_10m"),
            "gust": cur.get("wind_gusts_10m"),
            "wind_dir": cur.get("wind_direction_10m"),
            "is_day": cur.get("is_day"),
            "code": code,
            "desc": WMO.get(code, ("—", "?"))[0],
            "time": cur.get("time"),
        },
        "today": today,
        "tomorrow": tomorrow,
        "hours": hours,
        "alerts": alerts,
    }


def write_atomic(data, path=OUT_PATH):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    os.replace(tmp, path)
    return path


def refresh():
    """Ejecuta build() y persiste. Devuelve el dict (o el de error)."""
    data = build()
    try:
        write_atomic(data)
    except Exception:
        pass
    return data


if __name__ == "__main__":
    d = refresh()
    print(json.dumps(d, ensure_ascii=False, indent=2)[:2500])
    sys.exit(0 if d.get("ok") else 1)
