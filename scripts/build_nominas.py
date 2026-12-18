"""Genera shards gzip por RUT desde las nóminas públicas de personas jurídicas del SII.

Fuente: https://www.sii.cl/sobre_el_sii/nominapersonasjuridicas.html
Entradas (en la misma carpeta): PUB_NOMBRES_PJ.zip, PUB_NOM_DIRECCIONES.zip y PUB_NOM_ACTECOS.zip.

Uso: python scripts/build_nominas.py <carpeta_zips> <carpeta_salida> [--version AAAAMMDD]
    [--published AAAA-MM-DD]  (fecha Last-Modified de los ZIP en sii.cl)

Salida: <salida>/<version>/NNN.jsonl.gz (un contribuyente por línea) y <salida>/manifest.json.
Shard = int(cuerpo del RUT) % SHARDS. Se ejecuta fuera del servidor; solo se suben los archivos.
"""

import argparse
import datetime
import gzip
import io
import json
import os
import sys
import zipfile
from pathlib import Path

SHARDS = 1000
SOURCES = {
    "names": ("PUB_NOMBRES_PJ.zip", "PUB_NOMBRES_PJ.txt"),
    "domicile": ("PUB_NOM_DIRECCIONES.zip", "PUB_NOM_DOMICILIO.txt"),
    "branch": ("PUB_NOM_DIRECCIONES.zip", "PUB_NOM_SUCURSAL.txt"),
    "activities": ("PUB_NOM_ACTECOS.zip", "PUB_NOM_ACTECOS.txt"),
}


def rows(folder, source):
    zip_name, member = SOURCES[source]
    with zipfile.ZipFile(Path(folder, zip_name)).open(member) as raw:
        text = io.TextIOWrapper(raw, encoding="utf-8", errors="replace", newline="")
        header = [h.strip() for h in text.readline().lstrip("\ufeff").rstrip("\r\n").split("\t")]
        for line in text:
            cells = [c.strip() for c in line.rstrip("\r\n").split("\t")]
            if len(cells) >= len(header) and cells[0].isdigit():
                yield dict(zip(header, cells))


def iso(day_month_year):
    """dd-mm-aaaa → aaaa-mm-dd; vacío o inválido → None."""
    try:
        return datetime.datetime.strptime(day_month_year, "%d-%m-%Y").date().isoformat()
    except ValueError:
        return None


def address(row):
    street = " ".join(p for p in (row["CALLE"], row["NUMERO"]) if p)
    extra = " ".join(p for p in (row["BLOQUE"], row["DEPARTAMENTO"], row["VILLA_POBLACION"]) if p)
    return {
        "full_address": ", ".join(p for p in (street, extra) if p),
        "commune": row["COMUNA"].title(),
        "city": row["CIUDAD"].title() or None,
        "region": row["REGION"],
        "type": row["TIPO_DIRECCION"],
        "since": row["FECHA"] or None,
    }


def build(folder):
    taxpayers = {}
    for row in rows(folder, "names"):
        taxpayers[row["RUT"]] = {
            "rut": f"{row['RUT']}-{row['DV'].upper()}",
            "business_name": row["RAZON_SOCIAL"],
            "legal_subtype": row["COD_SUBTIPO"],
            "start_date": iso(row["FECHA_INICIO_VIG"]),
            "ended_date": iso(row["FECHA_TG_VIG"]),
            "addresses": [],
            "activities": [],
        }
    for source in ("domicile", "branch"):
        for row in rows(folder, source):
            item = taxpayers.get(row["RUT"])
            if item is not None and row["VIGENCIA"] == "S":
                entry = address(row)
                if entry not in item["addresses"]:
                    item["addresses"].append(entry)
    for row in rows(folder, "activities"):
        item = taxpayers.get(row["RUT"])
        if item is not None:
            item["activities"].append({
                "code": row["CODIGO ACTIVIDAD"],
                "description": row["DESC. ACTIVIDAD ECONOMICA"],
                "since": iso(row["FECHA"]),
                "vat_affected": row["AFECTA A IVA"] == "S",
                "tax_category": row["CATEGORIA TRIBUTARIA"],
            })
    for item in taxpayers.values():
        # Domicilio primero; dentro de cada tipo, el registro más reciente primero.
        item["addresses"].sort(key=lambda a: a["since"] or "", reverse=True)
        item["addresses"].sort(key=lambda a: a["type"] != "DOMICILIO")
        for i, entry in enumerate(item["addresses"]):
            entry["is_primary"] = i == 0 and entry["type"] == "DOMICILIO"
        # La nómina no marca actividad principal: se toma la más antigua como aproximación.
        item["activities"].sort(key=lambda a: (a["since"] or "9999", a["code"]))
        for i, entry in enumerate(item["activities"]):
            entry["is_primary"] = i == 0
    return taxpayers


def write(taxpayers, out, version, source_dates, published=None):
    target = Path(out, version)
    target.mkdir(parents=True, exist_ok=False)
    shards = [[] for _ in range(SHARDS)]
    for body, item in taxpayers.items():
        shards[int(body) % SHARDS].append(json.dumps(item, ensure_ascii=False, separators=(",", ":")))
    sizes = []
    for n, lines in enumerate(shards):
        data = gzip.compress("\n".join(lines).encode("utf-8"), 9, mtime=0)
        Path(target, f"{n:03d}.jsonl.gz").write_bytes(data)
        sizes.append(len(data))
    manifest = {
        "source": "SII_NOMINAS_PJ",
        "version": version,
        "published": published,
        "shards": SHARDS,
        "taxpayers": len(taxpayers),
        "bytes": sum(sizes),
        "downloaded": source_dates,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
    }
    Path(out, "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return manifest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("zips")
    parser.add_argument("out")
    parser.add_argument("--version", default=datetime.date.today().strftime("%Y%m%d"))
    parser.add_argument("--published", type=datetime.date.fromisoformat)
    args = parser.parse_args(argv)
    source_dates = {}
    for zip_name, _ in SOURCES.values():
        stamp = os.path.getmtime(Path(args.zips, zip_name))
        source_dates[zip_name] = datetime.datetime.fromtimestamp(stamp, datetime.timezone.utc).date().isoformat()
    published = args.published.isoformat() if args.published else None
    manifest = write(build(args.zips), args.out, args.version, source_dates, published)
    print(json.dumps(manifest, indent=1))


if __name__ == "__main__":
    sys.exit(main())
