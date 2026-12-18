"""Auditoría de solo lectura de la versión activa en S3. Requiere boto3."""
import argparse
import gzip
import json
import re
from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

if __package__:
    from .build_nominas import check_digit
else:
    from build_nominas import check_digit


def inspect_shard(raw, number, total):
    stats = Counter(shards=1, bytes=len(raw))
    seen = set()
    for line in gzip.decompress(raw).splitlines():
        item = json.loads(line)
        stats["taxpayers"] += 1
        rut = item.get("rut", "")
        if not re.fullmatch(r"[1-9][0-9]{0,7}-[0-9K]", rut) or check_digit(rut[:-2]) != rut[-1]:
            stats["invalid_rut"] += 1
            continue
        if int(rut[:-2]) % total != number:
            stats["misplaced"] += 1
        if rut in seen:
            stats["duplicates"] += 1
        seen.add(rut)
        if not isinstance(item.get("addresses"), list) or not isinstance(item.get("activities"), list):
            stats["invalid_schema"] += 1
    return stats


def validate_local(folder, manifest):
    version = manifest["version"]
    total = manifest["shards"]
    if (manifest["source"] != "SII_NOMINAS_PJ" or not re.fullmatch(r"[A-Za-z0-9_-]+", version)
            or not 1 <= total <= 10000 or manifest["taxpayers"] < 1):
        raise ValueError("Manifiesto inválido")
    root = Path(folder, version)
    if root.is_symlink() or {f.name for f in root.iterdir()} != {
            f"{i:03d}.jsonl.gz" for i in range(total)}:
        raise ValueError("Contenido inesperado en la versión")
    stats = Counter()
    for i in range(total):
        path = root / f"{i:03d}.jsonl.gz"
        if path.is_symlink() or not path.is_file():
            raise ValueError("Se requiere un archivo local regular")
        stats.update(inspect_shard(path.read_bytes(), i, total))
    if not matches(stats, manifest):
        raise ValueError(f"Lote inválido: {dict(stats)}")


def matches(stats, manifest):
    return (all(stats[k] == manifest[k] for k in ("taxpayers", "bytes", "shards"))
            and not any(stats[k] for k in ("invalid_rut", "misplaced", "duplicates", "invalid_schema")))


def verify(client, bucket):
    def read(key):
        response = client.get_object(Bucket=bucket, Key=key)
        with response["Body"] as body:
            return body.read()

    active = "nominas/manifest.json"
    manifest = json.loads(read(active))
    version = manifest["version"]
    total = manifest["shards"]
    if (manifest["source"] != "SII_NOMINAS_PJ" or not re.fullmatch(r"[A-Za-z0-9_-]+", version)
            or not 1 <= total <= 10000):
        raise ValueError("Manifiesto inválido")
    prefix = f"nominas/{version}/"
    pages = client.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix)
    keys = {obj["Key"] for page in pages for obj in page.get("Contents", [])}
    backup = prefix + "manifest.json"
    expected = {prefix + f"{i:03d}.jsonl.gz" for i in range(total)}
    if keys - {backup} != expected:
        raise ValueError(f"Faltan {len(expected-keys)} archivos y sobran {len(keys-expected-{backup})}")

    def inspect(number):
        return inspect_shard(read(prefix + f"{number:03d}.jsonl.gz"), number, total)

    stats = Counter()
    with ThreadPoolExecutor(max_workers=8) as pool:
        for result in pool.map(inspect, range(total)):
            stats.update(result)
            if stats["shards"] % 100 == 0:
                print(f'{stats["shards"]}/{total}', flush=True)
    if json.loads(read(active)) != manifest:
        raise RuntimeError("La versión cambió durante la revisión")
    return dict(version=version, **stats, valid=matches(stats, manifest),
                backup_matches=backup in keys and json.loads(read(backup)) == manifest,
                rejection_counts="rejected" in manifest)


if __name__ == "__main__":
    import boto3
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile")
    parser.add_argument("--bucket", required=True)
    args = parser.parse_args()
    s3 = boto3.Session(profile_name=args.profile).client("s3")
    report = verify(s3, args.bucket)
    print(json.dumps(report))
    raise SystemExit(0 if report["valid"] and report["backup_matches"] else 1)
