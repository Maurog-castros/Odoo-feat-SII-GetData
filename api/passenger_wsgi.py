"""Punto de entrada WSGI para la API de contribuyentes."""

import json
from pathlib import Path

_revision_file = Path(__file__).with_name("deploy-revision.txt")
REVISION = _revision_file.read_text(encoding="ascii").strip() if _revision_file.exists() else "local"


def application(environ, start_response):
    path = environ.get("PATH_INFO", "/")
    method = environ["REQUEST_METHOD"]
    headers = [("Content-Type", "application/json; charset=utf-8"),
               ("Cache-Control", "no-store")]
    if path not in ("/", "/api/v1/health"):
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
