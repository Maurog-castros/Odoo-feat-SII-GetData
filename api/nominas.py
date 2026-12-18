"""Lectura por RUT de las nóminas del SII publicadas como shards gzip en S3 privado.

Configuración en ../.sii-private/.siis3.json (fuera del repositorio):
{"bucket": "...", "region": "us-east-1", "prefix": "nominas/",
 "access_key_id": "...", "secret_access_key": "..."}
session_token es opcional (credenciales temporales, solo para pruebas).
Las credenciales son de un usuario IAM con s3:GetObject sobre <prefix>* únicamente.
"""

import datetime
import gzip
import hashlib
import hmac
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from pathlib import Path

CONFIG = Path(__file__).resolve().parent.parent / ".sii-private" / ".siis3.json"
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()
MANIFEST_TTL = 600
SHARD_CACHE = 4

_manifest = {"at": 0.0, "data": None}
_shards = OrderedDict()


def load_config(path=CONFIG):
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
    cache_key = (version, number)
    if cache_key in _shards:
        _shards.move_to_end(cache_key)
        return _shards[cache_key]
    data = fetch(config, f"{config['prefix']}{version}/{number:03d}.jsonl.gz")
    if data is None:
        raise LookupError(f"Falta el shard {number:03d} de la versión {version}")
    records = {}
    for line in gzip.decompress(data).decode("utf-8").splitlines():
        if line:
            item = json.loads(line)
            records[item["rut"]] = item
    _shards[cache_key] = records
    while len(_shards) > SHARD_CACHE:
        _shards.popitem(last=False)
    return records


def to_response(item, info):
    activities = item["activities"]
    return {
        "mock": False,
        "source": info["source"],
        "data_version": info["version"],
        "rut": item["rut"],
        "business_name": item["business_name"],
        "business_activity": activities[0]["description"] if activities else None,
        "dte_email": None,
        "legal_subtype": item["legal_subtype"],
        "start_date": item["start_date"],
        "ended_date": item["ended_date"],
        "addresses": item["addresses"],
        "activities": activities,
    }


def lookup(rut, config=None):
    """rut normalizado (12345678-K). Devuelve la ficha o None si no está en la nómina."""
    config = config or load_config()
    info = manifest(config)
    item = shard(config, info["version"], int(rut.split("-")[0]) % info["shards"]).get(rut)
    return to_response(item, info) if item else None
