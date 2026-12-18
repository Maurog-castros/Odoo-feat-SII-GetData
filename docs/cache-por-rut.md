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

## Coordinación del refresco

api/cache_flow.py recibe una versión verificada disponible localmente. Una
ficha vigente se devuelve sin consultar el manifiesto remoto. Si falta o venció,
se pide un bloqueo MariaDB por RUT con espera máxima de cuatro segundos y se
repite la lectura en una nueva instantánea. Todos los procesos deben usar la
misma instancia de MariaDB. No reutilizar conexiones del pool con bloqueos activos.

El proveedor recibe el RUT canónico. Una respuesta ausente devuelve None.
Una respuesta simulada, de otra fuente, versión o RUT se rechaza. La función
persist(provider, data) debe validar el contenido y confirmar la transacción
antes de devolver True. Después se vuelve a leer la ficha persistida. La función
no modifica contactos ni devuelve directamente el objeto recibido del proveedor.

- CacheUnavailable indica un fallo de lectura, bloqueo o persistencia. Detener
  el flujo y no reintentar automáticamente contra el proveedor.
- SourceUnavailable.has_history indica si había una ficha anterior. Mostrar
  el aviso sin aplicar sus datos. Un manifiesto vencido no sirve como respaldo.

La integración HTTP queda pendiente del escritor SII-13b, la versión autorizada
y la política de expiración. En el manejo de errores, exponer solo mensajes
controlados, nunca las excepciones internas ni la ficha histórica.

## Escritura transaccional SII-13b

Pasar functools.partial(save_taxpayer, connect) como persist a resolve.
Usar una conexión dedicada de escritura y una fuente SII_NOMINAS_PJ habilitada.
La cuenta web de lectura no necesita permisos adicionales para las pruebas.
La activación requiere una política de TTL configurada y una versión verificada.

El escritor bloquea la ficha por RUT y rechaza colisiones con MOCK u otro
proveedor. Una respuesta parcial conserva los escalares vacíos o ausentes y las
colecciones vacías. Una colección no vacía se considera la lista completa del
corte. El catálogo existente conserva sus descripciones. Con varias actividades
se limpia el giro anterior y el lector devuelve activity_choice_required.
Al refrescar, la nueva fecha UTC de sincronización inicia el TTL de la fuente
sin arrastrar la expiración de la copia anterior.

La prueba exercise_mariadb en tests/test_cache_writer.py recibe una conexión
PyMySQL DictCursor exclusiva de ensayo, con el esquema 001 disponible. Crea
copias temporales vacías de las cinco tablas con nombres aleatorios. No replica
claves foráneas. Cerrar la conexión al terminar. Prueba escrituras repetidas,
refresco parcial, cambio de versión, fallo previo al commit, protección de MOCK
y reutilización de una ficha sin llamar nuevamente al proveedor simulado.

## Integración opcional de la API

La ruta POST /api/v1/contribuyentes conserva la consulta directa si falta
taxpayer_cache en el archivo privado .siimock.json. Para un ensayo aislado,
agregar un objeto taxpayer_cache con las siguientes propiedades.

- version debe ser la cadena exacta de una nómina publicada y verificada.
- ttl_hours debe ser un entero positivo acordado para el entorno. El valor
  específico del proveedor tiene prioridad. Un cero en la fuente bloquea el uso.
- user y password corresponden a una cuenta dedicada de caché sobre la misma
  base. Mantener la cuenta de cuotas y auditoría separada. No incluir secretos
  en el repositorio ni entregar estos parámetros al navegador.

Verificar primero las migraciones, la fuente habilitada y los permisos de
lectura y escritura de la cuenta de caché. El proceso necesita conexiones
simultáneas para cuotas, bloqueo y operaciones de datos. Los fallos de conexión
no autorizan una consulta directa de respaldo. Para volver al modo directo,
retirar el objeto de configuración. No se eliminan las fichas existentes.

Cada solicitud sigue pasando por autenticación, cuota y api_log_request.
Los errores del proveedor pueden incluir has_history sin devolver datos
históricos. Las fechas de domicilio y atributos tributarios adicionales se
conservan en extra_data.source_meta. La respuesta pública no expone esos
campos internos ni el correo almacenado en la base.

Las pruebas WSGI simulan el controlador y verifican las llamadas de auditoría.
El ensayo exercise_mariadb comprueba por separado el recorrido de datos
con tablas temporales y una nómina simulada. Antes de activar la configuración
validar el procedimiento de auditoría y las claves foráneas en TEST.
