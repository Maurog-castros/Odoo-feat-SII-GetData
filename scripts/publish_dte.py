"""Publicar el índice autorizado en la ruta privada configurada en el hosting."""
from contextlib import closing
from datetime import date, timedelta
from ftplib import FTP_TLS
import io
import json
import sqlite3
import ssl
from uuid import uuid4


def publish(folder, company, env):
    from dte_service.rut import normalize
    owner = normalize(company)
    if not owner or owner != normalize(env["SII_RUTIR"]):
        raise ValueError("Empresa del índice no autorizada")
    path = folder / "index" / (owner + ".dte.sqlite")
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        [(registered, stamp)] = db.execute("SELECT company, cutoff FROM metadata")
        if registered != owner or not db.execute("SELECT 1 FROM contacts LIMIT 1").fetchone():
            raise ValueError("Índice incompleto o de otra empresa")
    # El certificado FTPS está emitido para el nombre del servidor.
    with FTP_TLS(context=ssl.create_default_context(), timeout=60) as ftp:
        ftp.connect("powercp4.zglobalhost.com")
        ftp.login(env["FTPUSER"], env["FTPPASS"])
        ftp.prot_p()
        config = io.BytesIO()
        ftp.retrbinary("RETR .sii-private/.siidte.json", config.write)
        settings = json.loads(config.getvalue())
        target = "sii-private/index/" + path.name
        if settings["index"] != "/home/petrinov/" + target:
            raise ValueError("Ruta DTE distinta de la configurada")
        age = date.today() - date.fromisoformat(stamp)
        if not timedelta() <= age <= timedelta(days=int(settings.get("max_age_days", 3))):
            raise ValueError("Padrón fuera de vigencia")
        temp = target + "." + uuid4().hex + ".part"
        with path.open("rb") as src:
            ftp.storbinary("STOR " + temp, src, blocksize=262144)
            ftp.sendcmd("SITE CHMOD 600 " + temp)
            if ftp.size(temp) != src.tell():
                raise IOError("Transferencia DTE incompleta")
        ftp.rename(temp, target)
        print("Índice DTE publicado, fecha de corte", stamp)
