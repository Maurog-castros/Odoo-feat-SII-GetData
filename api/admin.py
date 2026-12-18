"""Panel privado de consulta. La única escritura es el estado de sesión local."""
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
import time
from contextlib import closing
from html import escape
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


if __package__:
    from . import site_audit
else:
    import site_audit


ROOT = Path(__file__).resolve().parent
PRIVATE = ROOT.parent / ".sii-private"
TTL = 1800


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def usage(cursor):
    cursor.execute("""
        SELECT c.id, c.name, c.environment, c.enabled, c.daily_limit, c.monthly_limit,
               COALESCE(u.today,0) today, COALESCE(u.monthly,0) monthly,
               COALESCE(k.active,0) active, k.next_expiry
        FROM api_clients c
        LEFT JOIN (
            SELECT client_id, SUM(created_at >= UTC_DATE()) today, COUNT(*) monthly
            FROM api_request_logs WHERE http_status IN (200,404)
              AND created_at >= DATE_FORMAT(UTC_DATE(), '%Y-%m-01')
            GROUP BY client_id
        ) u ON u.client_id=c.id
        LEFT JOIN (
            SELECT client_id, COUNT(*) active, MIN(expires_at) next_expiry
            FROM api_keys WHERE revoked_at IS NULL AND expires_at > UTC_TIMESTAMP()
            GROUP BY client_id
        ) k ON k.client_id=c.id
        ORDER BY c.enabled DESC, c.name, c.environment
    """)
    return cursor.fetchall()


def hosted_usage(selection=None):
    import pymysql
    cfg = json.loads((PRIVATE / ".siimock.json").read_text(encoding="utf8"))
    with pymysql.connect(host="127.0.0.1", user=cfg["user"], password=cfg["password"],
                         database=cfg["database"], connect_timeout=4, read_timeout=6,
                         cursorclass=pymysql.cursors.DictCursor) as db, db.cursor() as cur:
        clients = usage(cur)
        if selection is None:
            return clients
        sources = True
        try:
            summary, events = site_audit.report(cur, selection)
        except pymysql.MySQLError as exc:
            if exc.args[0] not in (1054, 1142, 1146, 1143):
                raise
            sources = False
            summary, events = site_audit.report(cur, selection, False)
        return clients, site_audit.render(clients, selection, summary, events, cfg.get("sites", {}), sources)


def meter(value, limit):
    return (f'<span>{int(value):,} <small>/ {int(limit):,}</small></span>'.replace(",", ".")
            + f'<progress value="{int(value)}" max="{max(1, int(limit))}"></progress>')


def dashboard(rows, csrf, audit=""):
    def row(c):
        state = '<b>Activa</b>' if c['enabled'] else '<b class="off">Suspendida</b>'
        expiry = c["next_expiry"]
        date = expiry.strftime("%d/%m/%Y") if expiry else "Sin claves vigentes"
        return f"""<tr><td><strong>{escape(c['name'])}</strong>
            <small>{escape(c['environment'])}</small></td><td>{state}</td>
            <td data-label="Hoy">{meter(c['today'], c['daily_limit'])}</td>
            <td data-label="Mes">{meter(c['monthly'], c['monthly_limit'])}</td>
            <td data-label="Claves vigentes">{int(c['active'])}</td>
            <td data-label="Próximo vencimiento">{date}</td></tr>"""

    stats = [("Aplicaciones activas", "enabled"), ("Consultas de hoy", "today"),
             ("Consultas del mes", "monthly"), ("Claves vigentes", "active")]
    cards = "".join(f'<div>{label}<strong>{sum(int(c[key]) for c in rows)}</strong></div>'
                    for label, key in stats)
    return f"""<form method="post" action="/admin/logout" class="exit">
        <input type="hidden" name="csrf" value="{csrf}"><button>Cerrar sesión</button></form>
        {audit}<main><h1>Consumo de la API</h1>
        <p>Cuotas por aplicación · Periodos completos en UTC, independientes de los filtros</p>
        <section>{cards}</section>
        <article><h2>Aplicaciones</h2>
        <table><thead><tr><th>Aplicación</th><th>Estado</th><th>Hoy</th><th>Mes</th>
        <th>Claves vigentes</th><th>Próximo vencimiento</th></tr></thead>
        <tbody>{''.join(row(c) for c in rows)}</tbody></table>
        <footer>Las consultas con ficha y sin coincidencia consumen cuota. Las solicitudes rechazadas quedan fuera del cómputo.</footer></article></main>"""


def login(message=""):
    return f"""<main class="login"><article><h1>Acceso privado</h1>
        <p>Administración de la API de contribuyentes</p>
        <form method="post" action="/admin/login">
        <label for="key">Clave de administración</label>
        <input type="password" id="key" name="key" autocomplete="current-password" required maxlength="128">
        <span role="alert">{message}</span><button>Ingresar al panel</button></form>
        <footer>Las claves de consulta de Odoo no permiten ingresar al panel.</footer></article></main>"""


def panel(env, start, *, directory=PRIVATE, reader=hosted_usage, local=False):
    origin = "http://127.0.0.1:8787" if local else "https://cimientodigital.cl"
    prefix = "" if local else "/sii-api"
    cookie = "sii_local" if local else "__Host-sii_admin"
    flags = "; HttpOnly; SameSite=Strict; Path=/" + ("" if local else "; Secure")
    headers = [("Content-Type", "text/html; charset=utf-8"), ("Cache-Control", "no-store"),
               ("Referrer-Policy", "same-origin"), ("X-Content-Type-Options", "nosniff"),
               ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; "
                "frame-ancestors 'none'; form-action 'self'; base-uri 'none'")]
    method = env["REQUEST_METHOD"]
    path = env["PATH_INFO"].rstrip("/")

    def respond(status, content=""):
        body = b""
        if content:
            template = (ROOT / "admin.html").read_text(encoding="utf8")
            body = template.replace("<!--panel-->", content.replace('action="/admin/', f'action="{prefix}/admin/')).encode()
        start(status, headers + [("Content-Length", str(len(body)))])
        return [] if method == "HEAD" else [body]

    def redirect(value):
        headers.append(("Set-Cookie", f"{cookie}={value}; Max-Age={TTL if value else 0}" + flags))
        headers.append(("Location", prefix + "/admin"))
        return respond("303 See Other")

    if env.get("HTTP_HOST") != urlsplit(origin).netloc:
        return respond("403 Forbidden")
    if not local and env.get("wsgi.url_scheme") != "https" and env.get("HTTPS") != "on":
        headers.append(("Location", origin + prefix + "/admin"))
        return respond("303 See Other")
    if not (directory / "admin.sha256").is_file():
        return respond("404 Not Found")
    if path not in ("/admin", "/admin/login", "/admin/logout"):
        return respond("404 Not Found")
    if method not in (("GET", "HEAD") if path == "/admin" else ("POST",)):
        return respond("405 Method Not Allowed")
    if method == "POST":
        if env.get("HTTP_ORIGIN") != origin:
            return respond("403 Forbidden")
        size = env.get("CONTENT_LENGTH") or "0"
        if not size.isdecimal() or len(size) > 4 or not 0 < int(size) <= 1024:
            return respond("400 Bad Request")
        form = parse_qs(env["wsgi.input"].read(int(size)).decode("utf8", "replace"))
    stored = (directory / "admin.sha256").read_text(encoding="ascii").strip()
    jar = SimpleCookie()
    jar.load(env.get("HTTP_COOKIE", ""))
    sid = digest(jar[cookie].value if cookie in jar else "")
    now = int(time.time())
    with closing(sqlite3.connect(directory / "admin.sqlite3", isolation_level=None)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, csrf TEXT, expires INTEGER, version TEXT)")
        db.execute("DELETE FROM sessions WHERE expires<=? OR version<>?", (now, digest(stored)))
        session = db.execute("SELECT csrf FROM sessions WHERE id=?", (sid,)).fetchone()
        if path == "/admin/login":
            key = form.get("key", [""])[0]
            if not re.fullmatch(r"admin_[A-Za-z0-9_-]{43}", key) or not hmac.compare_digest(digest(key), stored):
                return respond("401 Unauthorized", login("Clave de administración incorrecta."))
            token = secrets.token_urlsafe(32)
            db.execute("DELETE FROM sessions WHERE id=?", (sid,))
            db.execute("INSERT INTO sessions VALUES (?,?,?,?)",
                       (digest(token), secrets.token_hex(32), now + TTL, digest(stored)))
            return redirect(token)
        if path == "/admin/logout":
            if not session or not hmac.compare_digest(session[0].encode(), form.get("csrf", [""])[0].encode()):
                return respond("403 Forbidden")
            db.execute("DELETE FROM sessions WHERE id=?", (sid,))
            return redirect("")
    if not session:
        return respond("200 OK", login())
    if reader is hosted_usage:
        try:
            selection = site_audit.filters(env.get("QUERY_STRING", ""))
        except ValueError:
            return respond("400 Bad Request", '<main>Revisa los filtros y selecciona hasta 93 días. <a href="?">Volver</a></main>')
        clients, audit = reader(selection)
        return respond("200 OK", dashboard(clients, session[0], audit))
    return respond("200 OK", dashboard(reader(), session[0]))
