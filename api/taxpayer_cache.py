"""Lectura de fichas en MariaDB. Fechas DATETIME en UTC sin zona horaria."""

import json


def is_fresh(row, now, *, default_hours=None, expected_version=None):
    """Evalúa una ficha sin renovar fechas. No sustituye la validación del corte."""
    synced = row["last_sync_at"]
    if not synced or synced > now:
        return False
    if expected_version is not None and row["data_version"] != expected_version:
        return False
    expiry = row["expires_at"]
    if expiry is not None and now >= expiry:
        return False
    hours = row["cache_ttl_hours"]
    if hours is None:
        hours = default_hours
    if hours is None:
        return expiry is not None
    if type(hours) is not int or hours < 0:
        raise ValueError("El TTL debe ser un entero no negativo")
    return (now - synced).total_seconds() < hours * 3600


def read_taxpayer(connect, rut, provider, *, mock=False):
    """Recibe una fábrica de conexiones nuevas con DictCursor y autocommit=False.

    El llamador valida y normaliza el RUT. None indica ausencia para esa fuente.
    Las excepciones del controlador se propagan para distinguir fallos de lectura.
    """
    if not provider or mock != (provider.upper() == "SII_MOCK_V1"):
        raise ValueError("Fuente incompatible con el modo de lectura")
    with connect() as connection, connection.cursor() as cur:
        cur.execute("START TRANSACTION WITH CONSISTENT SNAPSHOT, READ ONLY")
        cur.execute("""
            SELECT t.rut, t.business_name, t.trade_name, t.taxpayer_type,
                   t.business_activity, t.start_date, t.termination_date, t.dte_email,
                   JSON_EXTRACT(t.extra_data, '$.source_meta') AS source_meta,
                   t.status, t.last_sync_at, t.expires_at, p.code AS source,
                   p.cache_ttl_hours,
                   JSON_UNQUOTE(JSON_EXTRACT(t.extra_data, '$.data_version')) AS data_version
            FROM taxpayers t JOIN data_providers p ON p.id=t.provider_id
            WHERE t.rut=%s AND BINARY p.code=%s AND
                ((%s=1 AND t.status='MOCK') OR
                 (%s=0 AND p.enabled=1 AND p.code<>'SII_MOCK_V1'
                  AND (t.status IS NULL OR t.status<>'MOCK')))
        """, (rut, provider, int(mock), int(mock)))
        row = cur.fetchone()
        if row is None:
            return None
        cur.execute("""
            SELECT address_type, full_address, commune, city, region, country_code, is_primary
            FROM taxpayer_addresses WHERE rut=%s ORDER BY id
        """, (rut,))
        row["addresses"] = list(cur.fetchall())
        cur.execute("""
            SELECT e.code, e.description, a.is_primary, a.start_date, a.end_date
            FROM taxpayer_activities a JOIN economic_activities e ON e.code=a.activity_code
            WHERE a.rut=%s ORDER BY a.is_primary DESC, e.code
        """, (rut,))
        row["activities"] = list(cur.fetchall())
        if isinstance(row.get("source_meta"), str):
            row["source_meta"] = json.loads(row["source_meta"])
        if not mock:
            row["activity_choice_required"] = len(row["activities"]) > 1
            if row["activity_choice_required"]:
                row["business_activity"] = None
        return row
