"""Empaqueta una nueva versión validada para el hosting, sin extraer datos en producción."""
import argparse
import json
from pathlib import Path
import zipfile

from scripts.verify_nominas import validate_local


def package(folder, target):
    manifest = (folder / "manifest.json").read_bytes()
    info = json.loads(manifest)
    validate_local(folder, info)
    version = info["version"]
    with zipfile.ZipFile(target, "x", compression=zipfile.ZIP_STORED) as archive:
        for i in range(info["shards"]):
            name = f"{version}/{i:03d}.jsonl.gz"
            archive.write(folder / name, "nominas/" + name)
        archive.writestr("nominas/manifest.json", manifest)
    with zipfile.ZipFile(target) as archive:
        if archive.testzip() is not None:
            raise ValueError("Error de integridad del ZIP")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    package(args.folder, args.target)
