"""Adaptador entre el contrato público de nóminas y el repositorio privado."""

from functools import partial

if __package__:
    from . import nominas
    from .cache_flow import resolve, SourceUnavailable, CacheUnavailable
    from .cache_writer import save_taxpayer
else:
    import nominas
    from cache_flow import resolve, SourceUnavailable, CacheUnavailable
    from cache_writer import save_taxpayer

PROVIDER = "SII_NOMINAS_PJ"


def _iso(value):
    return value.isoformat() if value else None


def public_record(row):
    """Proyectar solo campos públicos. Nunca reenviar la fila SQL completa."""
    meta = row.get("source_meta") or {}
    dates = meta.get("address_dates", [])
    addresses = [
        dict(full_address=a["full_address"], commune=a["commune"], city=a["city"],
             region=a["region"], type=a["address_type"], is_primary=bool(a["is_primary"]),
             since=dates[i] if i < len(dates) else None)
        for i, a in enumerate(row["addresses"])
    ]
    activities = []
    for a in row["activities"]:
        details = meta.get("activities", {}).get(a["code"], {})
        activities.append(dict(code=a["code"], description=a["description"],
                               since=_iso(a["start_date"]), vat_affected=details.get("vat_affected"),
                               tax_category=details.get("tax_category")))
    item = dict(rut=row["rut"], business_name=row["business_name"],
                legal_subtype=row["taxpayer_type"], start_date=_iso(row["start_date"]),
                ended_date=_iso(row["termination_date"]), addresses=addresses, activities=activities)
    return nominas.to_response(item, {"source": PROVIDER, "version": row["data_version"]})


def lookup(rut, options, connect, audit=None):
    version = options.get("version")
    hours = options.get("ttl_hours")
    if not isinstance(version, str) or not version.strip() or type(hours) is not int or hours <= 0:
        raise CacheUnavailable("Configuración de caché incompleta")

    def fetch(key):
        try:
            with connect() as db, db.cursor() as cur:
                cur.execute("SELECT enabled, cache_ttl_hours FROM data_providers WHERE BINARY code=%s",
                            (PROVIDER,))
                source = cur.fetchone()
        except Exception:
            raise CacheUnavailable("No se pudo verificar la fuente") from None
        if not source or not source["enabled"] or source["cache_ttl_hours"] == 0:
            raise CacheUnavailable("Fuente de caché no habilitada")
        if audit is not None:
            audit["source"] = "API"
        return nominas.lookup(key)

    row = resolve(connect, rut, PROVIDER, fetch, partial(save_taxpayer, connect),
                  expected_version=version, default_hours=hours)
    return public_record(row) if row else None
