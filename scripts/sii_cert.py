"""Sesión autenticada con certificado digital ante el SII y descarga del padrón de intercambio DTE.

Uso:
  python scripts/sii_cert.py download DIRECTORIO_PRIVADO
  python scripts/sii_cert.py sync DIRECTORIO_PRIVADO --company RUT_EMPRESA
  python scripts/sii_cert.py lookup RUT [RUT ...]

Lee SII_CERT_PATH y SII_CERT_PASS desde el entorno o desde .env. El titular del certificado
debe ser usuario autorizado de una empresa emisora de DTE. El PEM temporal se crea con la
clave privada cifrada y se elimina al terminar. No se imprime ningún correo completo.
"""
import argparse
import contextlib
import html
import json
import os
import re
import ssl
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

import requests
from requests.adapters import HTTPAdapter

ROOT = Path(__file__).resolve().parents[1]
if not __package__:
    sys.path.insert(0, str(ROOT))
from dte_service.rut import normalize

AUTH_URL = "https://herculesr.sii.cl/cgi_AUT2000/CAutInicio.cgi"
LOGOUT_URL = "https://zeusr.sii.cl/cgi_AUT2000/autTermino.cgi"
PALENA = "https://palena.sii.cl/cvc_cgi/dte/"
DOWNLOAD_URL = PALENA + "ce_empresas_dwnld"
LOOKUP_URL = PALENA + "ce_consulta_e"
TIMEOUT = 300
ATTEMPTS = 3
RETRY_SECONDS = 15


class SiiError(RuntimeError):
    pass


def load_env(path=ROOT / ".env"):
    values = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip("\"'")
    values.update({k: v for k, v in os.environ.items() if k.startswith("SII_CERT_")})
    return values


class _CertAdapter(HTTPAdapter):
    def __init__(self, context):
        self._context = context
        super().__init__()

    def init_poolmanager(self, *args, **kwargs):
        kwargs["ssl_context"] = self._context
        return super().init_poolmanager(*args, **kwargs)


@contextlib.contextmanager
def session(cert_path, password):
    """Abre una sesión SII autenticada con el certificado .pfx/.p12."""
    from cryptography.hazmat.primitives.serialization import (
        BestAvailableEncryption, Encoding, PrivateFormat, pkcs12)

    secret = password.encode()
    key, cert, chain = pkcs12.load_key_and_certificates(Path(cert_path).read_bytes(), secret)
    if key is None or cert is None:
        raise SiiError("El certificado no contiene clave privada")
    context = ssl.create_default_context()
    with tempfile.TemporaryDirectory() as work:
        cert_pem, key_pem = Path(work, "cert.pem"), Path(work, "key.pem")
        cert_pem.write_bytes(b"".join(c.public_bytes(Encoding.PEM) for c in [cert, *chain]))
        key_pem.write_bytes(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8,
                                              BestAvailableEncryption(secret)))
        context.load_cert_chain(cert_pem, key_pem, password=password)
    with requests.Session() as http:
        http.mount("https://", _CertAdapter(context))
        http.headers["User-Agent"] = "Mozilla/5.0 (odoo-sii-padron)"
        reference = PALENA + "ce_consulta_rut"
        response = http.post(AUTH_URL + "?" + reference, data={"referencia": reference},
                             timeout=60)
        response.raise_for_status()
        if "TOKEN" not in http.cookies:
            raise SiiError("El SII no inició sesión: " + _sii_alert(response))
        try:
            yield http
        finally:
            # El SII limita las sesiones abiertas por titular (código 01.01.215.500.720.27).
            with contextlib.suppress(requests.RequestException):
                http.get(LOGOUT_URL, timeout=30)


def _sii_alert(response):
    match = re.search(r"alert\('(.*?)'\)", response.text, re.S)
    text = match[1] if match else _page_text(response)
    return re.sub(r"\s+", " ", text.replace("\\n", " "))[:300].strip() or "sin detalle"


def _page_text(response):
    text = re.sub(r"<[^>]+>", " ", response.text)
    return re.sub(r"\s+", " ", html.unescape(text))


def _ensure_authorized(response):
    if "no est" in _page_text(response).lower() and "autoriza" in _page_text(response).lower():
        raise SiiError("El titular no es usuario autorizado de una empresa emisora de DTE")


def download(http, folder):
    """Descarga el padrón completo y lo guarda de forma atómica. Devuelve la ruta."""
    folder = Path(folder).resolve()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with http.get(DOWNLOAD_URL, timeout=TIMEOUT, stream=True) as response:
        response.raise_for_status()
        content_type = response.headers.get("content-type", "")
        match = re.search(r"filename=(ce_empresas_dwnld_(\d{8})\.csv)", content_type)
        if not match:
            _ensure_authorized(response)
            raise SiiError(f"El SII no entregó el CSV esperado ({response.status_code} {content_type[:60]})")
        date.fromisoformat("{}-{}-{}".format(match[2][:4], match[2][4:6], match[2][6:]))
        target = folder / match[1]
        fd, tmp = tempfile.mkstemp(dir=folder, suffix=".part")
        try:
            with os.fdopen(fd, "wb") as out:
                for chunk in response.iter_content(1 << 20):
                    out.write(chunk)
            if os.path.getsize(tmp) < 1 << 20:
                raise SiiError("El archivo descargado es demasiado pequeño")
            os.replace(tmp, target)
        finally:
            Path(tmp).unlink(missing_ok=True)
    return target


def lookup(http, taxpayer):
    """Consulta individual. Devuelve el correo de intercambio o None si no está autorizado."""
    key = normalize(taxpayer)
    if not key:
        raise ValueError("RUT inválido")
    body, dv = key.split("-")
    response = http.post(LOOKUP_URL, data={"RUT_EMP": body, "DV_EMP": dv, "ACEPTAR": "Consultar"},
                         timeout=60)
    response.raise_for_status()
    _ensure_authorized(response)
    emails = re.findall(r"[\w.%+'-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}", _page_text(response))
    emails = [e for e in emails if not e.lower().endswith("@sii.cl") or "facturacion" in e.lower()]
    return emails[0] if emails else None


def sync(csv_path, folder, company):
    """Indexa el CSV descargado para la empresa y conserva solo el CSV más reciente.

    Devuelve los conteos del padrón o None si el índice ya tiene esa fecha o una posterior.
    """
    from scripts.padron_dte import build

    stamp = re.search(r"_(\d{4})(\d{2})(\d{2})\.csv$", csv_path.name)
    cutoff = date(*map(int, stamp.groups()))
    try:
        counts = build(csv_path, encoding="cp1252", folder=Path(folder) / "index",
                       company=company, cutoff=cutoff)
    except ValueError as exc:
        if "fecha igual o posterior" not in str(exc):
            raise
        counts = None
    for old in csv_path.parent.glob("ce_empresas_dwnld_*.csv"):
        if old.name < csv_path.name:
            old.unlink()
    return counts


def mask(email):
    local, _, domain = (email or "").partition("@")
    return local[:2] + "***@" + domain if domain else "-"


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("download").add_argument("folder", type=Path)
    sub.add_parser("lookup").add_argument("ruts", nargs="+")
    sync_cmd = sub.add_parser("sync", help="Descarga e indexa el padrón. Pensado para una ejecución diaria")
    sync_cmd.add_argument("folder", type=Path)
    sync_cmd.add_argument("--company", required=True)
    args = parser.parse_args()
    env = load_env()
    if not env.get("SII_CERT_PATH") or not env.get("SII_CERT_PASS"):
        parser.error("Definir SII_CERT_PATH y SII_CERT_PASS")
    cert = Path(env["SII_CERT_PATH"])
    env["SII_CERT_PATH"] = str(cert if cert.is_absolute() else ROOT / cert)
    # El SII responde a veces 500 o una página sin CSV. Reintentar con pausa, sin insistir.
    for attempt in range(1, ATTEMPTS + 1):
        try:
            with session(env["SII_CERT_PATH"], env["SII_CERT_PASS"]) as http:
                if args.command == "download":
                    print(download(http, args.folder))
                elif args.command == "sync":
                    target = download(http, args.folder)
                    counts = sync(target, args.folder, args.company)
                    # Retry publication even if yesterday's upload failed after indexing.
                    if env.get("SII_PUBLISH_DTE") == "1":
                        from scripts.publish_dte import publish
                        publish(args.folder, args.company, env)
                    print(date.today().isoformat(), target.name,
                          json.dumps(counts) if counts else "sin cambios: índice al día")
                else:
                    for value in args.ruts:
                        print(normalize(value), mask(lookup(http, value)))
            return
        except (SiiError, requests.RequestException) as exc:
            if attempt == ATTEMPTS or "autorizado" in str(exc) or "no inició sesión" in str(exc):
                parser.exit(1, f"error: {exc}\n")
            print(f"intento {attempt} fallido: {exc}", file=sys.stderr)
            time.sleep(RETRY_SECONDS)
        except ValueError as exc:
            parser.exit(1, f"error: {exc}\n")


if __name__ == "__main__":
    main()
