"""Coordinación de caché para RUT canónicos ya validados por la aplicación."""

from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256

if __package__:
    from .taxpayer_cache import is_fresh, read_taxpayer
else:
    from taxpayer_cache import is_fresh, read_taxpayer


class CacheUnavailable(Exception):
    """No se pudo comprobar o confirmar el estado de la caché."""


class SourceUnavailable(Exception):
    def __init__(self, has_history):
        self.has_history = has_history
        super().__init__("Fuente no disponible. " + (
            "Existe una ficha histórica sin aplicar." if has_history
            else "No hay ficha histórica."
        ))


@contextmanager
def refresh_lock(connect, rut):
    # Misma clave entre clientes y procesos. La sesión no se comparte con cuotas.
    name = "sii:rut:" + sha256(rut.encode("ascii")).hexdigest()[:48]
    with connect() as db, db.cursor() as cur:
        cur.execute("SELECT GET_LOCK(%s, 4) AS acquired", (name,))
        if cur.fetchone()["acquired"] != 1:
            raise CacheUnavailable("Refresco ocupado o bloqueo no disponible")
        try:
            yield
        finally:
            cur.execute("SELECT RELEASE_LOCK(%s) AS released", (name,))
            if cur.fetchone()["released"] != 1:
                raise CacheUnavailable("Se perdió el bloqueo del refresco")


def resolve(connect, rut, provider, fetch, persist, *, expected_version, default_hours=None):
    """Devuelve una ficha interna confirmada o None si el proveedor no encontró el RUT.

    expected_version proviene de configuración local verificada. persist confirma
    su transacción antes de devolver True. No se entrega la respuesta cruda.
    """
    if not expected_version:
        raise ValueError("Se requiere una versión de nómina verificada")

    def fresh(row):
        return row is not None and is_fresh(
            row, datetime.now(timezone.utc).replace(tzinfo=None),
            expected_version=expected_version, default_hours=default_hours,
        )

    try:
        row = read_taxpayer(connect, rut, provider)
        if fresh(row):
            return row
        with refresh_lock(connect, rut):
            row = read_taxpayer(connect, rut, provider)
            if fresh(row):
                return row
            try:
                data = fetch(rut)
            except CacheUnavailable:
                raise
            except Exception:
                raise SourceUnavailable(row is not None) from None
            if data is None:
                return None
            if (not isinstance(data, dict) or data.get("mock") is not False
                    or data.get("rut") != rut or data.get("source") != provider
                    or data.get("data_version") != expected_version):
                raise SourceUnavailable(row is not None)
            if persist(provider, data) is not True:
                raise CacheUnavailable("Escritura sin confirmar")
            stored = read_taxpayer(connect, rut, provider)
            if not fresh(stored):
                raise CacheUnavailable("No se confirmó una ficha vigente")
            return stored
    except (SourceUnavailable, CacheUnavailable):
        raise
    except Exception:
        raise CacheUnavailable("No se pudo consultar o guardar la ficha") from None
