"""Endpoint privado de correo de intercambio DTE desde el índice diario de la empresa autorizada.

GET /?rut=76997485-7 con "Authorization: Bearer <token>".
Responde 200 {"rut", "dte_email", "cutoff"}, 404 si el RUT no está en el padrón vigente,
401 sin token válido y 503 si falta el índice o está desactualizado.

Configuración en .env junto a la aplicación:
  DTE_COMPANY=RUT de la empresa autorizada
  DTE_DATA_DIR=directorio privado de sii_cert.py sync (fuera de la aplicación)
  DTE_API_TOKEN_SHA256=sha256 hexadecimal del token de acceso
  DTE_MAX_AGE_DAYS=edad máxima del padrón en días (por defecto 3)
"""
import hashlib
import hmac
import json
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qs

from dte_service.rut import normalize


def load_config(path):
    values = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip("\"'")
    return values


def _reply(start_response, status, body):
    data = json.dumps(body).encode()
    start_response(status, [("Content-Type", "application/json"), ("Cache-Control", "no-store"),
                            ("Content-Length", str(len(data)))])
    return [data]


def make_app(config, today=date.today):
    company = normalize(config.get("DTE_COMPANY", ""))
    expected = config.get("DTE_API_TOKEN_SHA256", "").lower()
    index = Path(config.get("DTE_DATA_DIR", "")) / "index" / f"{company}.dte.sqlite"
    max_age = int(config.get("DTE_MAX_AGE_DAYS") or 3)

    def app(environ, start_response):
        if environ.get("REQUEST_METHOD") != "GET":
            return _reply(start_response, "405 Method Not Allowed", {"error": "method"})
        auth = environ.get("HTTP_AUTHORIZATION", "")
        token = auth[7:] if auth.startswith("Bearer ") else ""
        digest = hashlib.sha256(token.encode()).hexdigest()
        if len(expected) != 64 or not token or not hmac.compare_digest(digest, expected):
            return _reply(start_response, "401 Unauthorized", {"error": "unauthorized"})
        rut = normalize(parse_qs(environ.get("QUERY_STRING", "")).get("rut", [""])[0])
        if not rut:
            return _reply(start_response, "400 Bad Request", {"error": "rut"})
        if not company or not index.is_file():
            return _reply(start_response, "503 Service Unavailable", {"error": "index"})
        with closing(sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            cutoff = db.execute("SELECT cutoff FROM metadata WHERE company=?", (company,)).fetchone()
            if not cutoff or date.fromisoformat(cutoff[0]) < today() - timedelta(days=max_age):
                return _reply(start_response, "503 Service Unavailable", {"error": "stale"})
            row = db.execute("SELECT dte_email FROM contacts WHERE rut=?", (rut,)).fetchone()
        if not row:
            return _reply(start_response, "404 Not Found", {"rut": rut, "dte_email": None,
                                                            "cutoff": cutoff[0]})
        return _reply(start_response, "200 OK", {"rut": rut, "dte_email": row[0], "cutoff": cutoff[0]})

    return app
