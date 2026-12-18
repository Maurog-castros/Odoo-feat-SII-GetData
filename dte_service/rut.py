"""Normalización de RUT sin dependencias, para el servicio DTE desplegado aparte de la API.

Debe coincidir con api.passenger_wsgi.normalize (lo comprueba tests/test_dte_service.py).
"""
import re


def normalize(value):
    if not isinstance(value, str):
        return None
    text = value.strip().upper().removeprefix("CL").replace(" ", "")
    if not re.fullmatch(r"(?:[0-9]{1,8}|[0-9]{1,2}(?:\.[0-9]{3}){1,2})-?[0-9K]", text):
        return None
    digits = text.replace(".", "").replace("-", "")
    total = sum(int(n) * (2 + i % 6) for i, n in enumerate(digits[:-1][::-1]))
    if "0K987654321"[total % 11] != digits[-1]:
        return None
    return digits[:-1] + "-" + digits[-1]
