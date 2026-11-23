#!/usr/bin/env python3
"""Casos borde de build_alerts. Sin red: datos sinteticos.

Correr: python3 ~/dashboard/t/test_alerts.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import weather as wx  # noqa: E402

CFG = {
    "cold_c": 10.0, "heat_c": 30.0, "heat_extreme_c": 35.0,
    "rain_prob": 60, "rain_mm": 1.0, "storm_prob": 40,
    "storm_mm": 20, "storm_gust_kmh": 70, "storm_cape": 2000,
}

PASS = FAIL = 0


def hour(code=0, prob=0, mm=0.0, gust=10, cape=0, temp=20):
    return {"t": "12:00", "temp": temp, "prob": prob, "mm": mm,
            "gust": gust, "cape": cape, "code": code,
            "desc": wx.WMO.get(code, ("—", "?"))[0]}


def day(code=0, tmin=15.0, tmax=25.0, prob=0, mm=0.0, temp_now=None):
    return {"date": "2026-11-11", "min": tmin, "max": tmax,
            "rain_prob": prob, "rain_mm": mm, "sunrise": "06:00",
            "sunset": "19:30", "code": code,
            "desc": wx.WMO.get(code, ("—", "?"))[0], "temp_now": temp_now}


def check(name, got, want_titles, want_level=None):
    global PASS, FAIL
    titles = [a["title"] for a in got]
    ok = titles == want_titles
    if ok and want_level is not None:
        ok = got[0]["level"] == want_level
    if ok:
        PASS += 1
        print("PASS  %-42s -> %s" % (name, titles or "[]"))
    else:
        FAIL += 1
        extra = "" if want_level is None else " nivel esp. %s" % want_level
        print("FAIL  %-42s -> %s (esperaba %s%s)"
              % (name, titles, want_titles or "[]", extra))


# --- calor: el limite exacto es el punto que importa
check("29.9 C: no alerta", wx.build_alerts([hour()], day(tmax=29.9), CFG), [])
check("30.0 C: Calor amarillo",
      wx.build_alerts([hour()], day(tmax=30.0), CFG), ["Calor"], "amarillo")
check("34.9 C: sigue siendo Calor",
      wx.build_alerts([hour()], day(tmax=34.9), CFG), ["Calor"], "amarillo")
check("35.0 C: Calor extremo naranja",
      wx.build_alerts([hour()], day(tmax=35.0), CFG), ["Calor extremo"], "naranja")
check("30 C + ahora 31 C: lo dice",
      wx.build_alerts([hour()], day(tmax=30.0, temp_now=31.0), CFG),
      ["Calor"], "amarillo")

# --- frio
check("9.9 C: Frio extremo", wx.build_alerts([hour()], day(tmin=9.9), CFG),
      ["Frío extremo"], "amarillo")
check("10.0 C: sin alerta", wx.build_alerts([hour()], day(tmin=10.0), CFG), [])

# --- tormenta: simple vs fuerte, por cada disparador
check("Tormenta 95 sin refuerzo: naranja",
      wx.build_alerts([hour(95, 80, 5, 30, 500)], day(code=95, tmax=20), CFG),
      ["Tormenta"], "naranja")
check("Tormenta 95 rafagas 70: fuerte",
      wx.build_alerts([hour(95, 80, 5, 70, 500)], day(code=95, tmax=20), CFG),
      ["Tormenta fuerte"], "rojo")
check("Tormenta 95 rafagas 69: NO fuerte",
      wx.build_alerts([hour(95, 80, 5, 69, 500)], day(code=95, tmax=20), CFG),
      ["Tormenta"], "naranja")
check("Tormenta 95 CAPE 2000: fuerte",
      wx.build_alerts([hour(95, 80, 5, 30, 2000)], day(code=95, tmax=20), CFG),
      ["Tormenta fuerte"], "rojo")
check("Tormenta 95 20 mm: fuerte",
      wx.build_alerts([hour(95, 80, 20, 30, 500)], day(code=95, tmax=20), CFG),
      ["Tormenta fuerte"], "rojo")
check("Codigo 96 (granizo): fuerte",
      wx.build_alerts([hour(96, 80, 5, 30, 0)], day(code=96, tmax=20), CFG),
      ["Tormenta fuerte"], "rojo")
check("Codigo 99 (granizo): fuerte",
      wx.build_alerts([hour(99, 80, 5, 30, 0)], day(code=99, tmax=20), CFG),
      ["Tormenta fuerte"], "rojo")
check("Tormenta solo en el dia, no en 12 h",
      wx.build_alerts([hour(1, 0, 0)], day(code=95, tmax=20), CFG),
      ["Tormenta"], "naranja")

# --- lluvia y no-duplicacion
check("Lluvia 70% 3 mm: amarillo",
      wx.build_alerts([hour(61, 70, 3)], day(tmax=20), CFG), ["Lluvia"], "amarillo")
check("Lluvia 8 mm: naranja",
      wx.build_alerts([hour(63, 90, 8)], day(tmax=20), CFG), ["Lluvia"], "naranja")
check("Lluvia 30 mm: rojo",
      wx.build_alerts([hour(65, 90, 30)], day(tmax=20), CFG), ["Lluvia"], "rojo")
check("Tormenta + lluvia: no duplica",
      wx.build_alerts([hour(95, 90, 10)], day(tmax=20), CFG), ["Tormenta"])
check("Chaparrones: familia showers",
      wx.build_alerts([hour(82, 50, 2)], day(tmax=20), CFG), ["Chaparrones"])

# --- orden por severidad
check("Tormenta fuerte + calor: rojo primero",
      wx.build_alerts([hour(95, 80, 5, 80)], day(code=95, tmax=36), CFG),
      ["Tormenta fuerte", "Calor extremo"], "rojo")

# --- sin datos (Open-Meteo devuelve nulls)
check("Todo nulo: no explota",
      wx.build_alerts([hour(code=None, prob=None, mm=None, gust=None, cape=None)],
                      day(code=None, tmin=None, tmax=None), CFG), [])

print("\n%d PASS, %d FAIL" % (PASS, FAIL))
sys.exit(1 if FAIL else 0)
