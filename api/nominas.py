"""Consulta el ZIP privado del hosting. S3 solo se usa con configuración explícita para comparar lotes."""

import datetime
import gzip
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections import OrderedDict
from pathlib import Path

try:
    from . import dte_index
except ImportError:
    import dte_index

ARCHIVE = Path(__file__).resolve().parent.parent / ".sii-private" / "nominas.zip"
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
MANIFEST_TTL = 600
SHARD_CACHE = 4

_manifest = {"at": 0.0, "data": None}
_shards = OrderedDict()


def load_config(path=None):
    if path is None:
        return {"archive": ARCHIVE, "prefix": "nominas/"}
    config = json.loads(Path(path).read_text(encoding="utf-8"))
    missing = {"bucket", "region", "prefix", "access_key_id", "secret_access_key"} - config.keys()
    if missing:
        raise ValueError("Configuración S3 incompleta: " + ", ".join(sorted(missing)))
    return config


def _hmac(key, text):
    return hmac.new(key, text.encode("utf-8"), hashlib.sha256).digest()


def signed_request(config, key, now=None):
    """Arma un GET firmado con AWS Signature V4 para un objeto de S3."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    amz_date, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    region = config["region"]
    host = f"{config['bucket']}.s3.{region}.amazonaws.com"
    path = "/" + urllib.parse.quote(key, safe="/-_.~")
    headers = {"host": host, "x-amz-content-sha256": EMPTY_SHA256, "x-amz-date": amz_date}
    if config.get("session_token"):
        headers["x-amz-security-token"] = config["session_token"]
    signed = ";".join(sorted(headers))
    canonical = "\n".join(["GET", path, ""] + [f"{h}:{headers[h]}" for h in sorted(headers)]
                          + ["", signed, EMPTY_SHA256])
    scope = f"{day}/{region}/s3/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope,
                         hashlib.sha256(canonical.encode("utf-8")).hexdigest()])
    signing_key = _hmac(_hmac(_hmac(_hmac(("AWS4" + config["secret_access_key"]).encode("utf-8"),
                                          day), region), "s3"), "aws4_request")
    signature = hmac.new(signing_key, to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    headers["authorization"] = (f"AWS4-HMAC-SHA256 Credential={config['access_key_id']}/{scope}, "
                                f"SignedHeaders={signed}, Signature={signature}")
    return urllib.request.Request(f"https://{host}{path}", headers=headers, method="GET")


def fetch(config, key, timeout=6):
    try:
        with urllib.request.urlopen(signed_request(config, key), timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        exc.close()  # libera la conexión también en errores
        if exc.code == 404:
            return None
        raise


def manifest(config):
    if _manifest["data"] is None or time.monotonic() - _manifest["at"] > MANIFEST_TTL:
        data = fetch(config, config["prefix"] + "manifest.json")
        if data is None:
            raise LookupError("Falta manifest.json en S3")
        _manifest.update(at=time.monotonic(), data=json.loads(data))
    return _manifest["data"]


def shard(config, version, number):
    cache_key = (config.get("generation"), version, number)
    if cache_key in _shards:
        _shards.move_to_end(cache_key)
        return _shards[cache_key]
    key = f"{config['prefix']}{version}/{number:03d}.jsonl.gz"
    data = config["zip"].read(key) if "zip" in config else fetch(config, key)
    if data is None:
        raise LookupError(f"Falta el shard {number:03d} de la versión {version}")
    records, repeated = {}, set()
    for line in gzip.decompress(data).decode("utf-8").splitlines():
        item = json.loads(line) if line else None
        rut = item.get("rut") if isinstance(item, dict) else None
        if not isinstance(rut, str):
            continue
        if rut in records or rut in repeated:
            # Ficha ambigua: no se entrega ninguna de las versiones (SII-05c).
            repeated.add(rut)
            records.pop(rut, None)
            continue
        records[rut] = item
    _shards[cache_key] = records
    while len(_shards) > SHARD_CACHE:
        _shards.popitem(last=False)
    return records


def to_response(item, info):
    # La nómina no identifica el giro principal (SII-06f): solo se informa giro cuando hay
    # una única actividad. Con varias, Odoo debe pedir la elección al usuario.
    activities = [{k: v for k, v in a.items() if k != "is_primary"}
                  for a in sorted(item["activities"], key=lambda a: a["code"])]
    return {
        "mock": False,
        "source": info["source"],
        "data_version": info["version"],
        "rut": item["rut"],
        "business_name": item["business_name"],
        "business_activity": activities[0]["description"] if len(activities) == 1 else None,
        "activity_choice_required": len(activities) > 1,
        "dte_email": None,
        "legal_subtype": item["legal_subtype"],
        "start_date": item["start_date"],
        "ended_date": item["ended_date"],
        "addresses": item["addresses"],
        "activities": activities,
    }


def find_record(rut, config, info):
    number = int(rut.split("-")[0]) % info["shards"]
    return shard(config, info["version"], number).get(rut)


def lookup(rut, config=None):
    """rut normalizado (12345678-K). Devuelve la ficha o None si no está en la nómina."""
    config = config or load_config()
    if "archive" in config:
        # Un solo descriptor conserva la misma generación incluso durante un reemplazo.
        with Path(config["archive"]).open("rb") as stream, zipfile.ZipFile(stream) as archive:
            info = json.loads(archive.read("nominas/manifest.json"))
            if info["source"] != "SII_NOMINAS_PJ" or not 1 <= info["shards"] <= 10000:
                raise ValueError("Manifiesto inválido")
            stat = os.fstat(stream.fileno())
            local = dict(config, zip=archive, generation=(stat.st_dev, stat.st_ino, stat.st_mtime_ns))
            item = find_record(rut, local, info)
    else:
        info = manifest(config)
        item = find_record(rut, config, info)
    if not item or item.get("rut") != rut:
        return None
    response = to_response(item, info)
    response["dte_email"] = dte_index.lookup(rut)
    return response
