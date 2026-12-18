"""Ejecutar desde la raíz con python -m scripts.admin_local."""
import os
import secrets
from functools import partial
from pathlib import Path
from wsgiref.simple_server import make_server

import mysql.connector
from dotenv import dotenv_values

from api.admin import digest, panel, usage


def read_metrics():
    settings = dotenv_values(".env", interpolate=False)
    host, _, port = settings["DBIP"].partition(":")
    database = "maurocastro_SII_Odoo"
    if settings["DBNAME"].lower() != database.lower():
        raise ValueError("Revisar la base de datos seleccionada")
    with mysql.connector.connect(host=host, port=int(port or 3306), database=database,
                                 user=settings["DBUSER"], password=settings["DBUSERPASS"],
                                 connection_timeout=5, use_pure=True) as connection:
        with connection.cursor(dictionary=True) as cursor:
            cursor.execute("SHOW SESSION STATUS LIKE 'Ssl_cipher'")
            if not cursor.fetchone()["Value"]:
                raise RuntimeError("Conexión sin TLS")
            connection.start_transaction(readonly=True)
            return usage(cursor)


def main():
    directory = Path(os.environ["LOCALAPPDATA"]) / "getcontribuyentes" / "admin"
    directory.mkdir(parents=True, exist_ok=True)
    key = dotenv_values(".env", interpolate=False).get("SII_ADMIN_KEY")
    if not key:
        key = "admin_" + secrets.token_urlsafe(32)
        with open(".env", "a", encoding="utf8") as env:
            env.write(f"\nSII_ADMIN_KEY={key}\n")
    (directory / "admin.sha256").write_text(digest(key), encoding="ascii")
    app = partial(panel, directory=directory, reader=read_metrics, local=True)
    with make_server("127.0.0.1", 8787, app) as server:
        print("http://127.0.0.1:8787/admin · Clave local en SII_ADMIN_KEY", flush=True)
        server.serve_forever()


if __name__ == "__main__":
    main()
