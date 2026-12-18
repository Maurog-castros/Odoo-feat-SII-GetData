"""Persistencia de respuestas validadas de la nómina, en una conexión propia."""


import json


def _text(value):
    return value.strip() or None if value is not None else None


def _replace_details(cur, rut, addresses, activities):
    if addresses:
        cur.execute("DELETE FROM taxpayer_addresses WHERE rut=%s", (rut,))
        for address in addresses:
            cur.execute("""
                INSERT INTO taxpayer_addresses
                  (rut, full_address, commune, city, region, address_type, is_primary)
                VALUES (%s,%s,%s,%s,%s,%s,%s)
            """, (rut, address["full_address"], address.get("commune"), address.get("city"),
                  address.get("region"), address.get("type"), bool(address.get("is_primary"))))
    if activities:
        codes = [item["code"] for item in activities]
        for item in sorted(activities, key=lambda a: a["code"]):
            cur.execute("""
                INSERT INTO economic_activities (code, description) VALUES (%s,%s)
                ON DUPLICATE KEY UPDATE code=code
            """, (item["code"], item["description"]))
            cur.execute("""
                INSERT INTO taxpayer_activities (rut, activity_code, start_date)
                VALUES (%s,%s,%s)
                ON DUPLICATE KEY UPDATE
                    start_date=COALESCE(VALUES(start_date),start_date), is_primary=0
            """, (rut, item["code"], item.get("since") or None))
        placeholders = ",".join(["%s"] * len(codes))
        cur.execute(f"DELETE FROM taxpayer_activities WHERE rut=%s "
                    f"AND activity_code NOT IN ({placeholders})", (rut, *codes))


def save_taxpayer(connect, provider, data):
    """Guardar únicamente fichas reales. El plazo lo define la política del lector."""
    if __package__:
        from .passenger_wsgi import normalize
    else:
        from passenger_wsgi import normalize

    rut = data.get("rut")
    version = _text(data.get("data_version"))
    if (not rut or normalize(rut) != rut or not version or data.get("mock") is not False
            or provider != "SII_NOMINAS_PJ" or data.get("source") != provider):
        raise ValueError("Identidad o fuente inválida")
    activities = data.get("activities") or []
    addresses = data.get("addresses") or []
    if any(not _text(a.get("code")) or not _text(a.get("description")) for a in activities):
        raise ValueError("Actividad incompleta")
    if len({a["code"].strip().upper() for a in activities}) != len(activities):
        raise ValueError("Actividad duplicada")
    if any(not _text(a.get("full_address")) for a in addresses):
        raise ValueError("Dirección incompleta")
    ambiguous = len(activities) > 1 or data.get("activity_choice_required") is True
    giro = activities[0]["description"] if len(activities) == 1 else None
    name = _text(data.get("business_name"))
    if not (name or addresses or activities):
        raise ValueError("Ficha vacía")

    with connect() as db, db.cursor() as cur:
        db.begin()
        try:
            cur.execute("SELECT id FROM data_providers WHERE BINARY code=%s AND enabled=1",
                        (provider,))
            source = cur.fetchone()
            if not source:
                raise ValueError("Fuente no habilitada")
            cur.execute("""
                INSERT INTO taxpayers (rut, provider_id, last_sync_at)
                VALUES (%s,%s,UTC_TIMESTAMP())
                ON DUPLICATE KEY UPDATE rut=rut
            """, (rut, source["id"]))
            cur.execute("""
                SELECT provider_id, status, JSON_EXTRACT(extra_data, '$.source_meta') AS meta
                FROM taxpayers WHERE rut=%s FOR UPDATE
            """, (rut,))
            row = cur.fetchone()
            if row["provider_id"] != source["id"] or (row["status"] or "").upper() == "MOCK":
                raise ValueError("El RUT pertenece a otra fuente o es simulado")
            meta = json.loads(row.get("meta") or "{}")
            if addresses:
                meta["address_dates"] = [a.get("since") for a in addresses]
            if activities:
                meta["activities"] = {
                    a["code"]: {key: a.get(key) for key in ("vat_affected", "tax_category")}
                    for a in activities
                }
            cur.execute("""
                UPDATE taxpayers SET business_name=COALESCE(%s,business_name),
                  business_activity=IF(%s,NULL,COALESCE(%s,business_activity)),
                  dte_email=COALESCE(%s,dte_email), start_date=COALESCE(%s,start_date),
                  termination_date=COALESCE(%s,termination_date),
                  taxpayer_type=COALESCE(%s,taxpayer_type),
                  extra_data=JSON_SET(COALESCE(extra_data,JSON_OBJECT()),'$.data_version',%s,
                                      '$.source_meta',JSON_EXTRACT(%s,'$')),
                  last_sync_at=UTC_TIMESTAMP(), expires_at=NULL WHERE rut=%s
            """, (name, ambiguous, giro, _text(data.get("dte_email")),
                  data.get("start_date") or None, data.get("ended_date") or None,
                  _text(data.get("legal_subtype")), version, json.dumps(meta), rut))
            _replace_details(cur, rut, addresses, activities)
            db.commit()
        except Exception:
            db.rollback()
            raise
    return True
