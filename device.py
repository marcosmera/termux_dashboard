#!/usr/bin/env python3
"""Detección portable de identidad del dispositivo Android/Termux."""
import socket
import subprocess
from functools import lru_cache


@lru_cache(maxsize=1)
def read_android_properties():
    """Lee propiedades Android si getprop está disponible; devuelve valores vacíos si no."""
    properties = {}
    for key, prop in (("model", "ro.product.model"),
                      ("android", "ro.build.version.release")):
        try:
            result = subprocess.run(
                ["getprop", prop], capture_output=True, text=True,
                timeout=2, check=False,
            )
            properties[key] = result.stdout.strip() if result.returncode == 0 else ""
        except (OSError, subprocess.SubprocessError):
            properties[key] = ""
    return properties


def device_info(config=None, properties=None, host=None):
    """Combina valores configurados con Android getprop y fallbacks neutrales."""
    cfg = config or {}
    overrides = cfg.get("device") or {}
    detected = properties if properties is not None else read_android_properties()
    model = overrides.get("model") or detected.get("model") or "Android device"
    android = overrides.get("android") or detected.get("android") or None
    return {
        "model": str(model),
        "android": str(android) if android is not None else None,
        "host": host or socket.gethostname(),
    }
