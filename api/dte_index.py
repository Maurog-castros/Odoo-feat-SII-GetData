"""Correo de intercambio DTE desde el índice local del padrón del SII (SII-06g).

El índice lo genera a diario scripts/sii_cert.py sync con el certificado de una empresa
autorizada. Configuración opcional en ../.sii-private/.siidte.json (fuera del repositorio):
{"index": "/home/usuario/sii-private/index/77309198-6.dte.sqlite", "max_age_days": 3}

Sin configuración, con el índice ausente, vencido o ilegible, devuelve None: la consulta
tributaria sigue funcionando y Odoo conserva el correo DTE que ya tenga.
"""

import json
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / ".sii-private" / ".siidte.json"
MAX_AGE_DAYS = 3


def load_config(path=CONFIG):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def lookup(rut, config=None, today=date.today):
    """rut normalizado (12345678-K). Devuelve el correo DTE vigente o None."""
    config = load_config() if config is None else config
    if not config or not config.get("index"):
        return None
    index = Path(config["index"])
    if not index.is_file():
        return None
    min_date = today() - timedelta(days=int(config.get("max_age_days", MAX_AGE_DAYS)))
    try:
        db = sqlite3.connect(index.resolve().as_uri() + "?mode=ro", uri=True)
        try:
            row = db.execute("""SELECT c.dte_email FROM contacts c, metadata m
                                WHERE c.rut=? AND m.cutoff>=?""",
                             (rut, min_date.isoformat())).fetchone()
        finally:
            db.close()
    except sqlite3.Error as exc:
        print("DTE index: " + type(exc).__name__, file=sys.stderr)
        return None
    return row[0] if row else None
