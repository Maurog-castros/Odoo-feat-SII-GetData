"""Validación e indexación privada del CSV de intercambio de una empresa autorizada."""
import argparse
import json
import os
import re
import sqlite3
import sys
import tempfile
from collections import Counter
from contextlib import closing
from datetime import date
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from api.passenger_wsgi import normalize


def rut(value):
    key = normalize(value)
    return key if key and not key.startswith("0") else None


def valid_email(value):
    local, _, host = value.partition("@")
    return (len(value) <= 254 and 0 < len(local) <= 64
            and not local.startswith(".") and not local.endswith(".") and ".." not in local
            and re.fullmatch(r"[A-Za-z0-9._%+'-]+", local)
            and re.fullmatch(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}", host))


EMAIL_HEADERS = {"mail de contacto", "correo de intercambio", "mail intercambio",
                 "correo dte", "mail de intercambio"}
RECORD_START = re.compile(r"[\d.]{1,12}-[\dkK];")


def records(stream, counts):
    """Separa registros de ce_empresas_dwnld (2026-12-17).

    El SII no entrecomilla la razón social, que puede contener ';' o saltos de línea.
    Las columnas se toman desde los extremos: RUT al inicio y, al final, resolución,
    fecha, correo y URL (opcional en el formato antiguo sin encabezado).
    """
    tail, buffer, first = 3, "", True
    for line in stream:
        line = line.rstrip("\r\n")
        if not line.strip():
            continue
        if first:
            first = False
            head = line.split(";")
            if head[0].strip().lower().replace(".", "") == "rut":
                head = [v.strip().casefold() for v in head]
                if head[-1] == "":
                    head.pop()
                if len(head) not in (5, 6) or head[4] not in EMAIL_HEADERS:
                    raise ValueError("Confirmar la columna de intercambio del CSV")
                tail = len(head) - 2
                continue
        if buffer and RECORD_START.match(line):
            counts["malformed"] += 1
            buffer = ""
        buffer = buffer + line if buffer else line
        fields = buffer.split(";")
        if tail == 3 and len(fields) > 4 and not fields[-1].strip():
            fields.pop()
        if len(fields) < tail + 2:
            continue
        buffer = ""
        yield [v.strip() for v in (fields[0], ";".join(fields[1:-tail]), *fields[-tail:])]
    if buffer:
        counts["malformed"] += 1


def process(stream, db):
    counts = Counter()
    db.execute("CREATE TABLE contacts (rut TEXT PRIMARY KEY, dte_email TEXT) WITHOUT ROWID")
    for row in records(stream, counts):
        counts["rows"] += 1
        key = rut(row[0])
        if not key:
            counts["invalid_rut"] += 1
            continue
        if not row[4]:
            counts["missing_email"] += 1
            continue
        local, _, domain = row[4].partition("@")
        email = local + "@" + domain.lower()
        if not valid_email(email):
            counts["invalid_email"] += 1
            continue
        db.execute("""INSERT INTO contacts VALUES (?, ?)
                      ON CONFLICT(rut) DO UPDATE SET dte_email=NULL
                      WHERE contacts.dte_email <> excluded.dte_email""", (key, email))
    counts["conflicts"] = db.execute("SELECT count(*) FROM contacts WHERE dte_email IS NULL").fetchone()[0]
    db.execute("DELETE FROM contacts WHERE dte_email IS NULL")
    counts["accepted"] = db.execute("SELECT count(*) FROM contacts").fetchone()[0]
    return dict(counts)


def build(csv_path, *, encoding="utf-8-sig", folder=None, company=None, cutoff=None):
    if folder is None:
        with closing(sqlite3.connect(":memory:")) as db, csv_path.open(encoding=encoding, newline="") as f:
            return process(f, db)
    owner = rut(company)
    if not owner or not cutoff or cutoff > date.today():
        raise ValueError("Indicar empresa autorizada y fecha de corte válida")
    folder = folder.resolve()
    if folder.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("Usar un directorio privado fuera del repositorio")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = folder / f"{owner}.dte.sqlite"
    if target.exists():
        with closing(sqlite3.connect(target.as_uri() + "?mode=ro", uri=True)) as old:
            if old.execute("SELECT cutoff FROM metadata").fetchone()[0] >= cutoff.isoformat():
                raise ValueError("Ya existe un padrón de fecha igual o posterior")
    fd, tmp = tempfile.mkstemp(dir=folder, suffix=".dte.sqlite")
    os.close(fd)
    try:
        with closing(sqlite3.connect(tmp)) as db, csv_path.open(encoding=encoding, newline="") as f:
            counts = process(f, db)
            if not counts["accepted"]:
                raise ValueError("El padrón no contiene correos utilizables")
            db.execute("CREATE TABLE metadata (company TEXT, cutoff TEXT)")
            db.execute("INSERT INTO metadata VALUES (?,?)", (owner, cutoff.isoformat()))
            db.commit()
        os.replace(tmp, target)
        return counts
    finally:
        Path(tmp).unlink(missing_ok=True)


def lookup(folder, company, taxpayer, *, min_date):
    owner, key = rut(company), rut(taxpayer)
    if not owner or not key:
        return None
    path = folder / f"{owner}.dte.sqlite"
    if not path.is_file():
        return None
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        row = db.execute("""SELECT dte_email FROM contacts, metadata
                            WHERE company=? AND rut=? AND cutoff>=?""",
                         (owner, key, min_date.isoformat())).fetchone()
        return row[0] if row else None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--encoding", choices=["utf-8-sig", "cp1252"], default="utf-8-sig")
    parser.add_argument("--folder", type=Path, help="Sin esta opción solo se valida en memoria")
    parser.add_argument("--company")
    parser.add_argument("--cutoff", type=date.fromisoformat)
    args = parser.parse_args()
    try:
        report = build(args.csv, encoding=args.encoding, folder=args.folder,
                       company=args.company, cutoff=args.cutoff)
    except UnicodeDecodeError:
        parser.error("Codificación incorrecta. Revisar --encoding")
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(report))
    sys.exit(0 if report["accepted"] else 1)
