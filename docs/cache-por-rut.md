# Lectura y vigencia por RUT

SII-13a y SII-13c. Contrato local para evaluar antes de integrar SII-13d.
La ruta HTTP actual sigue igual. El módulo no escribe datos ni llama a S3.

## Lectura

Pasar a read_taxpayer una fábrica de conexiones nuevas PyMySQL con DictCursor,
autocommit=False, límites de espera y fechas UTC. Usar el RUT ya validado y
normalizado y el código de proveedor configurado por el servidor. Nunca pasar
la conexión que mantiene el bloqueo de cuotas o la transacción de auditoría.

- La lectura usa una transacción de solo lectura con instantánea consistente
  (InnoDB, REPEATABLE READ). Al salir se cierran cursor y conexión.
- Devuelve una ficha interna con direcciones, actividades, fechas y origen.
  No serializarla directamente al cliente. Aplicar los permisos de cada campo.
- None indica ausencia de ficha elegible en esa fuente, incluso si está deshabilitada.
  Un error del controlador debe tratarse como indisponibilidad, nunca como ausencia.
- Solo el modo explícito mock=True admite SII_MOCK_V1 y exige estado MOCK.
  La clave primaria de taxpayers es el RUT. Antes de escribir en SII-13b hay
  que resolver colisiones entre datos simulados y reales.

## Propuesta de vigencia

Evaluar is_fresh con la hora UTC sin zona. La primera fecha límite alcanzada
invalida la ficha, incluida la igualdad. Se consideran expires_at y la fecha
last_sync_at más cache_ttl_hours del proveedor. Si el plazo es NULL se usa
default_hours del servicio. Cero deshabilita la reutilización por tiempo.

Sin expiración explícita se exige un plazo configurado. Sin ninguno de los dos
límites la ficha se considera vencida. Una sincronización ausente o futura
también invalida la ficha. Las lecturas y los refrescos fallidos no renuevan
las fechas. Ante fallo y ficha vencida, mantenerla almacenada y comunicar
indisponibilidad sin aplicarla automáticamente al contacto.

Para nóminas, guardar la versión en extra_data.data_version y pasar como
expected_version la versión publicada verificada. Una discrepancia o versión
ausente obliga a refrescar. La edad del corte se valida aparte con la fecha
de publicación de la fuente. Los 600 segundos del manifiesto solo regulan
su recarga. Quedan por acordar el plazo por fuente y la edad máxima del corte.

## Comprobación

Ejecutar python -B -m unittest discover -s tests desde la raíz.
Para repetir la validación con MariaDB usar la migración 001 y las fichas
de database/fixtures/mock.sql en una base de ensayo. Leer cada RUT dos veces
en modo simulado y comparar la ficha completa incluidas sus fechas. La misma
clave bajo una fuente real no debe devolver el registro de prueba.
