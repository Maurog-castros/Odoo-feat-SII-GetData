"""Sube a S3 los shards generados por build_nominas.py y activa la versión.

Uso: python scripts/upload_nominas.py <carpeta_salida> --bucket <bucket> [--profile devops-challenge]

Primero sube <version>/*.jsonl.gz y después manifest.json: la API sigue leyendo la versión
anterior hasta que el manifiesto cambia. Requiere AWS CLI con un perfil con s3:PutObject.

Reversión: aws s3 cp s3://<bucket>/nominas/<version_anterior>/manifest.json s3://<bucket>/nominas/manifest.json
La API toma el cambio en hasta 10 minutos (MANIFEST_TTL) o al reiniciar Passenger.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

if __package__:
    from .verify_nominas import validate_local
else:
    from verify_nominas import validate_local


def aws(profile, *args):
    command = ["aws", *args] + (["--profile", profile] if profile else [])
    subprocess.run(command, check=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("out")
    parser.add_argument("--bucket", required=True)
    parser.add_argument("--prefix", default="nominas/")
    parser.add_argument("--profile")
    args = parser.parse_args(argv)
    manifest = json.loads(Path(args.out, "manifest.json").read_text(encoding="utf-8"))
    version = manifest["version"]
    validate_local(args.out, manifest)
    files = sorted(Path(args.out, version).glob("*.jsonl.gz"))
    if len(files) != manifest["shards"]:
        raise SystemExit(f"Se esperaban {manifest['shards']} shards y hay {len(files)}")
    base = f"s3://{args.bucket}/{args.prefix}"
    aws(args.profile, "s3", "cp", str(Path(args.out, version)), base + version + "/",
        "--recursive", "--only-show-errors", "--content-type", "application/gzip")
    manifest_file = str(Path(args.out, "manifest.json"))
    # Copia dentro de la versión: permite revertir copiándola sobre nominas/manifest.json.
    aws(args.profile, "s3", "cp", manifest_file, base + version + "/manifest.json",
        "--only-show-errors", "--content-type", "application/json")
    aws(args.profile, "s3", "cp", manifest_file, base + "manifest.json",
        "--only-show-errors", "--content-type", "application/json", "--cache-control", "no-cache")
    print(f"Versión {version} activa: {len(files)} shards, {manifest['taxpayers']} contribuyentes")


if __name__ == "__main__":
    sys.exit(main())
