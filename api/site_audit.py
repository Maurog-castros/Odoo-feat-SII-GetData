"""Read-only reporting on API requests. Santiago calendar dates, UTC database timestamps."""
from datetime import date, datetime, timedelta, timezone
from html import escape
from urllib.parse import parse_qs
from zoneinfo import ZoneInfo

SANTIAGO = ZoneInfo("America/Santiago")


def utc_start(day):
    midnight = datetime.combine(day, datetime.min.time(), tzinfo=SANTIAGO)
    return midnight.astimezone(timezone.utc).replace(tzinfo=None)


def local_time(stamp):
    return stamp.replace(tzinfo=timezone.utc).astimezone(SANTIAGO)


RESULTS = {"": "Todos", "200": "Con ficha", "404": "Sin ficha", "429": "Cuota agotada",
           "denied": "Acceso denegado", "400": "Solicitud inválida", "5xx": "Error del servicio"}


def filters(query, today=None):
    today = today or datetime.now(SANTIAGO).date()
    args = {k: v[0] for k, v in parse_qs(query).items()}
    start = date.fromisoformat(args.get("from", today.replace(day=1).isoformat()))
    end = date.fromisoformat(args.get("to", today.isoformat()))
    site = args.get("site", "")
    result = args.get("result", "")
    if not 0 <= (end - start).days <= 92 or end > today or result not in RESULTS:
        raise ValueError
    if site and (not site.isascii() or not site.isdigit() or len(site) > 10):
        raise ValueError
    return start, end, site, result


def report(cur, selection, sources=True):
    start, end, site, result = selection
    where = "l.created_at >= %s AND l.created_at < %s"
    params = [utc_start(start), utc_start(end + timedelta(days=1))]
    if site:
        where += " AND l.client_id=%s" if site != "0" else " AND l.client_id IS NULL"
        if site != "0":
            params.append(int(site))
    if result == "denied":
        where += " AND l.http_status IN (401,403)"
    elif result == "5xx":
        where += " AND l.http_status >= 500"
    elif result:
        where += " AND l.http_status=%s"
        params.append(int(result))
    join = "LEFT JOIN taxpayer_queries q ON q.request_id=l.id" if sources else ""
    source = "q.source" if sources else "NULL"
    clause = f"FROM api_request_logs l {join} WHERE {where}"
    cur.execute(f"""SELECT l.client_id, COUNT(*) total,
        SUM(l.http_status=200) hits, SUM(l.http_status=404) misses,
        SUM(l.http_status=429) limited, SUM(l.http_status>=500) errors,
        SUM(l.http_status IN (400,401,403)) rejected,
        SUM(CASE WHEN {source}='CACHE' THEN 1 ELSE 0 END) cached,
        SUM(CASE WHEN {source}='API' THEN 1 ELSE 0 END) external,
        AVG(l.duration_ms) latency, MAX(l.created_at) latest
        {clause} GROUP BY l.client_id ORDER BY total DESC""", params)
    summary = cur.fetchall()
    cur.execute(f"""SELECT l.client_id, l.created_at, l.endpoint, l.http_status,
        l.duration_ms, {source} AS origin {clause}
        ORDER BY l.created_at DESC, l.id DESC LIMIT 100""", params)
    return summary, cur.fetchall()


def render(clients, selection, summary, events, sites, sources=True):
    start, end, site, result = selection
    names = {str(c["id"]): f'{c["name"]} · {c["environment"]} · #{c["id"]}' for c in clients}
    names["0"] = "Sin identificar"

    def title(row):
        key = str(row["client_id"] or 0)
        name = escape(names.get(key, "Aplicación #" + key))
        return f'<strong>{name}</strong><small>{escape(sites.get(key, ""))}</small>'

    def options(values, active):
        return "".join(f'<option value="{i}" {"selected" if i == active else ""}>{escape(label)}</option>'
                       for i, label in values.items())

    def table(headings, rows):
        head = "".join(f"<th>{h}</th>" for h in headings)
        body = "".join("<tr>" + "".join(f'<td data-label="{h}">{v}</td>'
                       for h, v in zip(headings, row)) + "</tr>" for row in rows)
        if not body:
            return "<footer>No hay solicitudes para estos filtros.</footer>"
        return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"

    totals = [("Solicitudes", "total"), ("Con ficha", "hits"), ("Sin ficha", "misses"), ("Errores 5xx", "errors")]
    cards = "".join(f'<div>{label}<strong>{sum(int(r[k]) for r in summary)}</strong></div>'
                    for label, k in totals)
    by_site = table(["Sitio y aplicación", "Total", "Con ficha", "Sin ficha", "Rechazos", "Cuota 429",
                     "Errores", "Caché", "API", "Promedio"],
                    ([title(r), r["total"], r["hits"], r["misses"], r["rejected"], r["limited"],
                      r["errors"], r["cached"] if sources else "—", r["external"] if sources else "—",
                      f'{r["latency"]:.0f} ms'] for r in summary))
    def origin(r):
        if "/mock/" in r["endpoint"]:
            return "Prueba"
        return {"CACHE": "Caché", "API": "API"}.get(r["origin"], "Sin dato")

    history = table(["Sitio y aplicación", "Fecha y hora de Santiago", "Ruta", "Origen", "Estado", "Duración"],
                    ([title(r), local_time(r["created_at"]).strftime("%d/%m/%Y %H:%M:%S"), escape(r["endpoint"]),
                      origin(r), f'<b class="{"off" if r["http_status"] >= 400 else ""}">{r["http_status"]}</b>',
                      f'{r["duration_ms"]} ms'] for r in events))
    return f"""<main><h1>Auditoría de consultas</h1>
    <p>Uso por sitio según la aplicación autenticada · Hora de Santiago de Chile · Hasta 93 días</p>
    <form class="filters" method="get">
    <label>Desde<input required type="date" name="from" value="{start}"></label>
    <label>Hasta<input required type="date" name="to" value="{end}"></label>
    <label>Sitio<select name="site"><option value="">Todos los sitios</option>{options(names, site)}</select></label>
    <label>Resultado<select name="result">{options(RESULTS, result)}</select></label>
    <button>Filtrar</button><a href="?">Restablecer</a></form>
    <section>{cards}</section>
    <article><h2>Consumo por sitio</h2>{by_site}
    <footer>Rechazos incluye 400, 401 y 403. El origen solo se contabiliza cuando consta en la auditoría tributaria.</footer></article>
    <article><h2>Últimas solicitudes</h2>{history}<footer>Hasta 100 solicitudes del periodo. Los totales incluyen todas las coincidencias.</footer></article></main>"""
