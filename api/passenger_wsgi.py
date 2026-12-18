"""Punto de entrada WSGI para la API de contribuyentes."""

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MOCKS = {"99000001-8", "99000005-0", "99000014-K"}
CONFIG = ROOT.parent / ".sii-private" / ".siimock.json"
sys.path.insert(0, str(ROOT / "pymysql-1.2.4-py3-none-any.whl"))
if __package__:
    from . import nominas, cache_api
    from .access import serve
else:
    sys.path.insert(0, str(ROOT))
    import nominas, cache_api
    from access import serve

REAL_ROUTE = "/api/v1/contribuyentes"


def normalize(value):
    if not isinstance(value, str):
        return None
    text = value.strip().upper().removeprefix("CL").replace(" ", "")
    if not re.fullmatch(r"(?:[0-9]{1,8}|[0-9]{1,2}(?:\.[0-9]{3}){1,2})-?[0-9K]", text):
        return None
    digits = text.replace(".", "").replace("-", "")
    total = sum(int(n) * (2 + i % 6) for i, n in enumerate(digits[:-1][::-1]))
    if "0K987654321"[total % 11] != digits[-1]:
        return None
    return digits[:-1] + "-" + digits[-1]


def lookup(cur, rut):
    cur.execute("""SELECT t.rut, t.business_name, t.business_activity, t.dte_email
                   FROM taxpayers t JOIN data_providers p ON t.provider_id=p.id
                   WHERE t.rut=%s AND t.status='MOCK' AND p.code='SII_MOCK_V1'""", (rut,))
    data = cur.fetchone()
    if not data:
        return None
    cur.execute("""SELECT full_address, commune, region, is_primary
                   FROM taxpayer_addresses WHERE rut=%s ORDER BY id""", (rut,))
    data["addresses"] = cur.fetchall()
    cur.execute("""SELECT e.code, e.description, a.is_primary FROM taxpayer_activities a
                   JOIN economic_activities e ON e.code=a.activity_code
                   WHERE a.rut=%s ORDER BY e.code""", (rut,))
    data["activities"] = cur.fetchall()
    return {"mock": True, **data}


def preview(env, headers, real=False):
    config = json.loads(CONFIG.read_text(encoding="utf8"))
    origin = env.get("HTTP_ORIGIN")
    if origin and origin != config["origin"]:
        return "403 Forbidden", {"error": "Origen no permitido"}
    if origin:
        headers.extend([("Access-Control-Allow-Origin", origin), ("Vary", "Origin"),
                        ("Access-Control-Allow-Methods", "POST, OPTIONS"),
                        ("Access-Control-Allow-Headers", "Content-Type, Authorization")])
    if env["REQUEST_METHOD"] == "OPTIONS":
        return "200 OK", {}
    if env["REQUEST_METHOD"] != "POST":
        headers.append(("Allow", "POST, OPTIONS"))
        return "405 Method Not Allowed", {"error": "Usa POST"}
    import pymysql
    with pymysql.connect(host="127.0.0.1", user=config["user"], autocommit=True,
                         password=config["password"], database=config["database"],
                         charset="utf8mb4", connect_timeout=4, read_timeout=6,
                         cursorclass=pymysql.cursors.DictCursor) as con, con.cursor() as cur:
        if real:
            audit = {} if config.get("query_audit") is True else None

            def handle():
                options = config.get("taxpayer_cache")
                if options is None:
                    return query(env, cur, True, audit=audit)

                def connect():
                    return pymysql.connect(
                        host="127.0.0.1", database=config["database"],
                        user=options["user"], password=options["password"],
                        charset="utf8mb4", connect_timeout=4, read_timeout=6, write_timeout=6,
                        autocommit=False, cursorclass=pymysql.cursors.DictCursor,
                    )

                return query(env, cur, True, (options, connect), audit)

            return serve(cur, env, headers, handle, "sii:read", REAL_ROUTE, audit)
        return serve(cur, env, headers, lambda: query(env, cur))


def query(env, cur, real=False, cache=None, audit=None):
    try:
        length = int(env.get("CONTENT_LENGTH") or 0)
        if not 0 < length <= 256:
            raise ValueError
        payload = json.loads(env["wsgi.input"].read(length))
        rut = normalize(payload.get("rut")) if isinstance(payload, dict) else None
    except ValueError:
        rut = None
    if not rut:
        return "400 Bad Request", {"error": "RUT inválido"}
    if real:
        if audit is not None:
            audit.update(rut=rut, source="CACHE" if cache else "API")
        try:
            data = cache_api.lookup(rut, *cache, audit=audit) if cache else nominas.lookup(rut)
        except cache_api.SourceUnavailable as exc:
            return "503 Service Unavailable", {"error": str(exc), "has_history": exc.has_history}
        except cache_api.CacheUnavailable:
            return "503 Service Unavailable", {"error": "Consulta no disponible"}
        except Exception as exc:
            print("Nominas lookup:", type(exc).__name__, file=sys.stderr)
            return "503 Service Unavailable", {"error": "Fuente tributaria no disponible"}
        if not data:
            return "404 Not Found", {"error": "Sin ficha en la nómina del SII"}
        return "200 OK", data
    data = lookup(cur, rut) if rut in MOCKS else None
    if not data:
        return "404 Not Found", {"error": "Sin ficha de prueba"}
    return "200 OK", data


_revision_file = Path(__file__).with_name("deploy-revision.txt")
REVISION = _revision_file.read_text(encoding="ascii").strip() if _revision_file.exists() else "local"


def application(environ, start_response):
    path = environ.get("PATH_INFO", "/")
    method = environ["REQUEST_METHOD"]
    if path == "/admin" or path.startswith("/admin/"):
        try:
            if __package__:
                from .admin import panel
            else:
                from admin import panel
            return panel(environ, start_response)
        except Exception as exc:
            print("Admin:", type(exc).__name__, file=sys.stderr)
            start_response("503 Service Unavailable", [("Cache-Control", "no-store"),
                                                       ("Content-Type", "text/plain")])
            return [b"Panel no disponible"]
    headers = [("Content-Type", "application/json; charset=utf-8"),
               ("Cache-Control", "no-store")]
    if path in ("/api/v1/mock/contribuyentes", REAL_ROUTE):
        real = path == REAL_ROUTE
        try:
            status, data = preview(environ, headers, real)
        except Exception as exc:
            print("Lookup:", type(exc).__name__, file=sys.stderr)
            status, data = "503 Service Unavailable", {
                "error": "Consulta no disponible" if real else "Consulta de prueba no disponible"}
    elif path not in ("/", "/api/v1/health"):
        status, data = "404 Not Found", {"error": "Ruta no encontrada"}
    elif method not in ("GET", "HEAD"):
        status, data = "405 Method Not Allowed", {"error": "Método no permitido"}
        headers.append(("Allow", "GET, HEAD"))
    elif path == "/":
        status, data = "200 OK", {"service": "getContribuyentes", "health": "/api/v1/health"}
    else:
        status, data = "200 OK", {"status": "ok", "service": "getContribuyentes",
                                  "revision": REVISION}
    body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    headers.append(("Content-Length", str(len(body))))
    start_response(status, headers)
    return [] if method == "HEAD" else [body]
