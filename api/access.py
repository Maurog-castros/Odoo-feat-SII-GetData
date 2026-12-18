"""Control de acceso para la ruta de demostración. Nunca autoriza datos reales."""

import hashlib
import json
import re
import time


def identify(cursor, header):
    match = re.fullmatch(r"Bearer ([A-Za-z0-9_-]{40,100})", header, re.I)
    if not match:
        return None
    digest = hashlib.sha256(match[1].encode("ascii")).digest()
    cursor.execute("""
        SELECT k.id, k.client_id, k.scopes, c.enabled, c.environment,
               c.daily_limit, c.monthly_limit,
               (k.revoked_at IS NULL AND k.expires_at > UTC_TIMESTAMP()) AS valid
        FROM api_keys k JOIN api_clients c ON c.id=k.client_id
        WHERE k.key_hash=%s""", (digest,))
    return cursor.fetchone()


def allowed(key):
    return (key["enabled"] and key["environment"] in ("DEV", "TEST")
            and "mock:read" in json.loads(key["scopes"]))


def exhausted(cursor, key, now):
    day = now.date()
    cursor.execute("""
        SELECT COUNT(*) AS monthly, COUNT(CASE WHEN created_at >= %s THEN 1 END) AS daily
        FROM api_request_logs
        WHERE client_id=%s AND created_at >= %s AND http_status IN (200,404)
    """, (day, key["client_id"], day.replace(day=1)))
    counts = cursor.fetchone()
    return counts["daily"] >= key["daily_limit"] or counts["monthly"] >= key["monthly_limit"]


def serve(cursor, env, headers, handler):
    """Usar una conexión exclusiva en autocommit. Serializar por cliente hasta registrar."""
    start = time.monotonic()
    auth = env.get("HTTP_AUTHORIZATION", "")
    key = identify(cursor, auth)
    lock = None
    if key and key["valid"] and allowed(key):
        lock = f"sii_mock_v1_{key['client_id']}"
        cursor.execute("SELECT GET_LOCK(%s, 4) AS acquired", (lock,))
        if cursor.fetchone()["acquired"] != 1:
            return "503 Service Unavailable", {"error": "Reintentar más tarde"}
    try:
        if lock:
            key = identify(cursor, auth)
            if key and lock != f"sii_mock_v1_{key['client_id']}":
                key = None
        cursor.execute("SELECT UTC_TIMESTAMP(6) AS stamp")
        stamp = cursor.fetchone()["stamp"]
        if not key or not key["valid"]:
            headers.append(("WWW-Authenticate", "Bearer"))
            result = "401 Unauthorized", {"error": "Acceso denegado"}
        elif not lock or not allowed(key):
            result = "403 Forbidden", {"error": "Permiso insuficiente"}
        elif exhausted(cursor, key, stamp):
            result = "429 Too Many Requests", {"error": "Cuota de consultas agotada"}
        else:
            result = handler()
        duration = int((time.monotonic() - start) * 1000)
        cursor.execute("CALL api_log_mock(%s,%s,%s,%s)",
                       (key["id"] if key else None, int(result[0][:3]), duration, stamp))
        return result
    finally:
        if lock:
            cursor.execute("SELECT RELEASE_LOCK(%s)", (lock,))
