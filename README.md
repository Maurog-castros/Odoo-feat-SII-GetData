# Odoo – Integración SII Chile

> Odoo 19 DEV permite consultar nóminas reales del SII desde Contactos. La instalación importable está limitada a administradores. Falta desplegar el addon Python en Odoo.sh para extender el acceso a otros usuarios.

## Actualizar desde SII

En Contactos, escribir el RUT y pulsar **Actualizar desde SII**. Revisar las diferencias, elegir el giro si hay varias actividades, pulsar **Aplicar a la ficha** y guardar. Cancelar conserva la ficha. [Instalación y recuperación en DEV](scripts/odoo_dev/README.md).

El correo de intercambio DTE puede ser compartido por muchos RUT. En la revisión del padrón del 17/12/2026, 47 de los 133 RUT encontrados de Contactos usaban la misma casilla del SII. Para evitar copiarla al correo principal, desmarcar la casilla correspondiente. Verificar el destinatario antes de enviar comunicaciones comerciales.

## Consulta de prueba

En Odoo de desarrollo, entrar como administrador en **Contactos → Probar consulta por RUT**. Elegir un caso y pulsar **Consultar API**. El módulo importable `addons/sii_mock_preview` muestra una vista previa sin escribir en Contactos.

| RUT de prueba | Resultado |
| --- | --- |
| 99.000.001-8 | Ficha completa |
| 99.000.005-0 | Correo DTE ausente |
| 99.000.014-K | Dos domicilios y dos actividades |
| 99.000.002-6 | Sin ficha, HTTP 404 |

El navegador llama a `POST /api/v1/mock/contribuyentes` con JSON `{"rut":"99000001-8"}`. Solo se consultan los tres RUT permitidos, con estado MOCK y proveedor SII_MOCK_V1. Los identificadores son sintéticos y no se ha comprobado si están asignados. No enviarlos a servicios reales.

La clave de demostración se obtiene del parámetro de Odoo `sii_mock_preview.token` y llega al navegador del administrador. Sirve únicamente para estas fichas. Antes de trabajar con datos reales, mover la llamada al servidor de Odoo y sustituir la clave.

## Acceso a la API de prueba

1. Aplicar las migraciones 001 y 002 en orden con un usuario de instalación. La segunda requiere soporte para DELIMITER y creación de procedimientos. Cargar `database/fixtures/mock.sql` una sola vez en una transacción.
2. Instalar PyMySQL 1.2.4 en Python 3.11 o colocar su wheel en la raíz de la app. Configurar `~/.sii-private/.siimock.json` fuera del directorio público con `user`, `password`, `database` y el `origin` exacto de Odoo. La cuenta web necesita SELECT y ejecución de `api_log_mock`. Mantener privado el directorio de configuración.
3. Registrar en `api_clients` un cliente DEV o TEST habilitado. Generar una clave aleatoria con 32 bytes de entropía codificados en base64url sin relleno. En `api_keys` guardar únicamente su prefijo, el resumen SHA-256 binario de la cadena completa, nombre, cliente, permisos `["mock:read"]` y vencimiento UTC.
4. Configurar la clave en Odoo, importar el ZIP de la carpeta `sii_mock_preview` y recargar Contactos. El cliente envía `Authorization: Bearer <clave>`. Para rotarla, probar la nueva antes de completar `revoked_at` de la anterior. El flujo de GitHub solo despliega la API.

Las respuestas 200 y 404 de consultas autorizadas consumen cuota por cliente, compartida por todas sus claves. Los periodos empiezan a medianoche UTC del día y del primer día del mes. Cero bloquea las consultas. No eliminar registros del mes en curso porque se usan para calcular consumo. Un bloqueo de MariaDB por cliente serializa la comprobación y el registro.

Los estados 401, 403 y 429 indican credencial inválida, permiso insuficiente o cuota agotada. Se auditan las solicitudes de consulta que llegan al control de acceso. Quedan fuera las comprobaciones de salud, las solicitudes previas CORS, los rechazos anteriores a la autenticación y las interrupciones de la base. El registro de acceso omite RUT, claves completas y cuerpos de solicitud y respuesta.

## Panel privado

Abrir [Auditoría de consultas](https://cimientodigital.cl/sii-api/admin) con la clave administrativa de hosting. La copia local se identifica como `SII_ADMIN_HOSTING_KEY`. La clave del panel local y las credenciales de consumo de la API no sirven para acceder al hosting.

El historial y los filtros usan la hora de Santiago de Chile (`America/Santiago`), con ajuste estacional. El periodo inicial es el mes local en curso. Las cuotas mantienen sus cortes en UTC. Se puede filtrar por sitio, resultado y fechas inclusivas de hasta 93 días. El resumen incluye todas las solicitudes registradas del periodo y el historial muestra las 100 más recientes con ruta, estado y duración. Las cuotas diarias y mensuales se muestran aparte. Los registros sin origen tributario vinculado no suman en las columnas API y caché. El panel omite RUT, correos y credenciales.

Para distinguir sitios, registrar una aplicación en `api_clients` por sitio y entorno, con sus propias claves. En el archivo privado `.siimock.json`, el objeto opcional `"sites": {"1": "odoo.ejemplo.cl"}` vincula el ID del cliente con su dominio visible. El nombre de la aplicación identifica a los clientes sin dominio configurado. No reutilizar un ID entre sitios. El panel atribuye el consumo al cliente de la clave y no puede separar retrospectivamente el tráfico de una credencial compartida. La etiqueta de dominio no concede permisos CORS. El acceso directo desde navegador sigue limitado al origen autorizado para DEV.

Con Python, python-dotenv y mysql-connector-python instalados, ejecutar `python -m scripts.admin_local` desde la raíz en Windows. Abrir [el panel local](http://127.0.0.1:8787/admin). El primer arranque genera `SII_ADMIN_KEY` en el archivo local `.env`. No compartir ese archivo. El panel lee métricas en una transacción de solo lectura y guarda las sesiones en el perfil local. Expiran a los 30 minutos.

El acceso de hosting permanece deshabilitado sin el archivo privado `~/.sii-private/admin.sha256`. Usar una clave aleatoria independiente en el servidor y verificar HTTPS, SQLite y el cierre de sesión antes de habilitar la administración. La vista actual permite consultar aplicaciones y cuotas. La edición y la emisión de claves quedan pendientes.

## Despliegue de la API

Solo los cambios de `api/` enviados a `main` activan `.github/workflows/deploy.yml`. También se puede ejecutar manualmente desde Actions en esa rama. El proceso prueba la aplicación con Python 3.11, publica por FTPS los archivos versionados de `api/` admitidos por `scripts/deploy.py` y actualiza `tmp/restart.txt` para reiniciar Passenger.

Desde el 2026-12-18 la API se publica en el hosting `petrinov`, app CloudLinux `sii_api_app`, URL [https://cimientodigital.cl/sii-api](https://cimientodigital.cl/sii-api/api/v1/health), y usa la base `petrinov_sii_odoo`.
Se usa el host TLS `powercp4.zglobalhost.com`. Antes de escribir, se compara la revisión remota con Git y se detiene el proceso ante diferencias no integradas. Solo se transfieren archivos modificados y la revisión. El destino es `/home/petrinov/sii_api_app`. Si la sesión abre el directorio de la cuenta, el script entra en `sii_api_app` y verifica el destino. Los secretos de GitHub Actions son `SII_API_FTPS_HOST`, `SII_API_FTPS_USER` y `SII_API_FTPS_PASSWORD`. Sin ellos, el flujo se detiene antes de publicar.
Los secretos `FTPS_*` corresponden al hosting anterior (`getcontribuyentes.maurocastro.cl`). Eliminarlos cuando se retire esa API. El flujo verifica que la ruta de estado devuelva la revisión publicada. Esta prueba comprueba el proceso web y no consulta MariaDB.

Las migraciones SQL, los secretos y el addon se gestionan aparte. El despliegue conserva los archivos remotos que desaparezcan de Git. Revisar las bajas manualmente. Para revertir una actualización, revertir el commit en Git y publicar la reversión en `main`.

## Objetivo

Extender el módulo Contactos de Odoo con un botón **Update from SII** (Actualizar desde SII) para consultar información tributaria de contribuyentes chilenos y completar automáticamente los campos compatibles del formulario, cuando exista una coincidencia inequívoca por RUT.

## Alcance del MVP

- Odoo 19 como versión objetivo propuesta; validar edición y localización instalada.
- Extensión de `res.partner` mediante un addon independiente, sin modificar el núcleo de Odoo.
- Botón en la cabecera del formulario de contacto, según las referencias visuales del proyecto.
- Normalización y validación del RUT mediante módulo 11.
- Consulta prioritaria a una base MySQL de contribuyentes (caché persistente por RUT).
- Consulta a una fuente autorizada de datos tributarios únicamente ante ausencia de datos reutilizables, expiración o refresco explícito autorizado.
- Actualización de campos disponibles, preservando los datos existentes cuando la fuente no entregue valores.
- Notificación de éxito, coincidencia parcial, ausencia de resultados o error.

## Mapeo de datos

| Dato tributario | Campo Odoo propuesto |
| --- | --- |
| RUT | `vat` |
| Razón social | `name` |
| Dirección | `street`, `street2` |
| Comuna | `city` o campo de localización correspondiente |
| Región | `state_id` |
| País | `country_id` (Chile) |
| Código postal, si existe | `zip` |
| Tipo de contribuyente | Campo de localización chilena |
| Descripción de actividad económica / giro | Campo de localización chilena |
| Correo DTE | Campo de facturación electrónica chilena |

Los nombres técnicos de los campos de localización deben verificarse en la instalación objetivo. No confundir correo DTE con correo comercial ni inferir información ausente.

## Flujo funcional

1. El usuario abre un contacto e ingresa su RUT.
2. Pulsa **Update from SII**.
3. El backend valida y normaliza el RUT y busca el registro en MySQL.
4. Si existe un registro reutilizable, utiliza sus datos sin consultar los orígenes.
5. Si no existe o requiere actualización, consulta el proveedor configurado y verifica la coincidencia exacta del RUT.
6. Normaliza y persiste la respuesta válida en MySQL mediante upsert por RUT; conserva valores previos cuando la respuesta no los incluya.
7. Compara los campos compatibles con los actuales y completa los vacíos automáticamente; los conflictos requieren confirmación.
8. Informa qué campos se actualizaron y si la fuente fue MySQL o el proveedor externo.

Si no existe coincidencia inequívoca o falla la consulta, no se modifica el contacto.

## Arquitectura propuesta

```mermaid
flowchart TD
    A[Formulario Contactos] --> B[Update from SII]
    B --> C[Validación RUT]
    C --> D[Repositorio MySQL]
    D --> E{Registro reutilizable?}
    E -->|Sí| F[Datos almacenados]
    E -->|No| G[Adaptador de proveedor]
    G --> H[Fuente tributaria autorizada]
    H --> I[Validación y normalización]
    I --> J[Upsert MySQL]
    J --> F
    F --> K[Comparación y actualización res.partner]
    K --> L[Notificación]
```

Separar interfaz, lógica de negocio y adaptador de datos para permitir cambios de proveedor sin modificar la vista.

## Persistencia MySQL y estrategia cache-aside

MySQL será una base externa e independiente de PostgreSQL, que sigue siendo la base nativa de Odoo. El backend consultará primero MySQL y solo recurrirá al origen cuando corresponda. El acceso se encapsulará detrás de un repositorio de contribuyentes; no se expondrán credenciales al navegador.

### Modelo lógico propuesto

| Tabla | Campos principales |
| --- | --- |
| `taxpayers` | RUT canónico (clave primaria), razón social, tipo contribuyente, giro, dirección, comuna, región, país, código postal, correo DTE, proveedor, fecha de obtención, fecha de actualización, expiración opcional |
| `taxpayer_queries` | ID, RUT, fecha, origen (cache/proveedor), resultado, duración, código de error no sensible |

- Cada consulta válida registra un evento de auditoría, incluso cuando se resuelve desde caché. No guardar respuestas completas ni duplicar datos tributarios en el historial.
- Un registro único por RUT normalizado; usar upsert atómico y control de concurrencia para evitar consultas externas simultáneas innecesarias.
- Política propuesta: reutilización inmediata y TTL configurable (valor por definir); permitir refresco explícito autorizado. No renovar la vigencia solo por leer desde MySQL.
- No almacenar fallos transitorios como datos válidos. Ante indisponibilidad del origen, informar si se dispone de datos históricos; no utilizarlos silenciosamente como vigentes.
- Si MySQL falla, informar el error y evitar consultas externas automáticas que no puedan persistirse, como política inicial.
- Aplicar permisos, TLS cuando corresponda, backups, retención configurable y minimización de datos. Verificar que las condiciones del proveedor permitan almacenamiento y reutilización.
- Configuración prevista: MYSQL_HOST, MYSQL_PORT, MYSQL_DATABASE, MYSQL_USER, MYSQL_PASSWORD; secretos fuera de Git. Driver Python y mecanismo de migraciones por definir.

## Estructura prevista

```text
Odoo-feat-SII-GetData/
├── README.md
├── addons/
│   └── l10n_cl_sii_partner_sync/
│       ├── __init__.py
│       ├── __manifest__.py
│       ├── models/
│       ├── services/
│       ├── repositories/
│       ├── views/
│       ├── security/
│       ├── wizards/
│       └── tests/
├── database/
│   └── migrations/
└── docs/
```

Dependencias candidatas: Contacts, localización chilena y facturación electrónica chilena cuando corresponda. Confirmar dependencias exactas y compatibilidad antes de desarrollar.

## Fuente de datos: nóminas públicas del SII

No existe una API pública oficial del SII con todos los campos. La fuente base son las [nóminas de personas jurídicas](https://www.sii.cl/sobre_el_sii/nominapersonasjuridicas.html) que el SII publica en descarga libre: razón social, tipo de sociedad, inicio y término de giro, domicilios y sucursales vigentes, y actividades económicas. No incluyen personas naturales ni correo DTE. Se descartó la consulta de situación tributaria de terceros porque usa CAPTCHA.

Flujo de actualización, fuera del servidor:

```powershell
python scripts/build_nominas.py <carpeta_zips> <salida> --version AAAAMMDD
python scripts/upload_nominas.py <salida> --bucket <bucket> --profile <perfil_aws>
```

`build_nominas.py` genera 1.000 archivos `jsonl.gz` repartidos por `RUT % 1000`. `upload_nominas.py` los sube a S3 privado, guarda una copia del manifiesto en la carpeta de la versión y publica `manifest.json` al final, que activa la versión. Para revertir, se copia el manifiesto de la versión anterior sobre `nominas/manifest.json`; la API lo toma en hasta 10 minutos.

`POST /api/v1/contribuyentes` con `{"rut": "..."}` lee el manifiesto y un solo archivo desde S3 (`api/nominas.py`, firma SigV4 sin dependencias). Exige el permiso `sii:read`, independiente de `mock:read`.

Reglas de la respuesta:

- Solo se entrega la ficha cuyo RUT y dígito verificador coinciden exactamente con el pedido. El generador descarta RUT con DV inválido, RUT repetidos con datos distintos y direcciones o actividades con otro DV; los conteos quedan en `rejected` del manifiesto.
- La nómina no identifica el giro principal. `business_activity` solo se completa cuando hay una única actividad; con varias queda en `null` y `activity_choice_required` es `true`, y Odoo debe pedir la elección al usuario. Los códigos de `activities` corresponden al catálogo `l10n_cl.company.activities` de Odoo.

Requiere:

- `.sii-private/.siis3.json` en el servidor, fuera de la carpeta pública y con permisos 0600. La clave es de un usuario IAM que solo puede leer `nominas/`:

  ```json
  {"bucket": "<bucket>", "region": "<region>", "prefix": "nominas/",
   "access_key_id": "<clave_del_lector>", "secret_access_key": "<secreto_del_lector>"}
  ```

  Si S3 falla, la API responde 503 y el registro del servidor muestra solo el tipo de error, sin URL firmada ni clave.
- La migración `003_api_log_request.sql` y `EXECUTE` sobre `api_log_request` para el usuario web.

### Correo DTE · piloto de importación privada

Con una empresa autorizada, abrir [Consulta entre Contribuyentes Autorizados](https://palena.sii.cl/autorizados.html).
Confirmar que la sesión permite descargar el padrón y que las condiciones de uso permiten procesarlo.
La descarga (`ce_empresas_dwnld`) exige autenticación con certificado digital de una persona registrada como usuario autorizado de una empresa emisora de DTE.
Mantener el archivo fuera del repositorio. Las carpetas `cert/` y `private/` están en `.gitignore`.

Formato verificado con el archivo del 2026-12-17 (154 MB, ~1,78 millones de filas, ISO-8859-1): `RUT;RAZON SOCIAL;NUMERO RESOLUCION;FECHA RESOLUCION;MAIL INTERCAMBIO;URL`.
El SII no pone comillas a la razón social. Por eso puede traer `;` y saltos de línea. El lector toma el RUT de la primera columna, las demás desde la derecha, y une los registros partidos.
Cerca del 91 % de las casillas corresponden a `FacturacionMIPYME@sii.cl`, la casilla del sistema gratuito del SII.

0. Requiere `requests` y `cryptography`. Definir `SII_CERT_PATH` y `SII_CERT_PASS` en `.env`. El certificado debe estar habilitado para Mi SII y su titular debe ser usuario autorizado de la empresa. Ejecutar `python scripts/sii_cert.py download DIRECTORIO_PRIVADO`. La descarga demora unos 3 segundos y reintenta dos veces porque el SII responde a veces 500 o sin CSV. Para cotejar casillas, ejecutar `python scripts/sii_cert.py lookup RUT ...`, que muestra el correo enmascarado. En la prueba del 2026-12-18 coincidieron 20 de 20 RUT al azar.
1. Ejecutar `python scripts/padron_dte.py ARCHIVO.csv --encoding cp1252`. Solo imprime conteos y no guarda contactos.
2. Revisar los conteos y cotejar algunas casillas con la consulta individual autorizada. Un mismo RUT con dos direcciones distintas queda excluido.
3. Para indexar, agregar `--folder DIRECTORIO_PRIVADO --company RUT_EMPRESA --cutoff AAAA-MM-DD`. Usar la fecha del padrón y una carpeta con acceso restringido. SQLite guarda los correos sin cifrado propio. Una fecha igual o anterior se rechaza.

**Actualización diaria** (uso del padrón aprobado el 2026-12-18): `python scripts/sii_cert.py sync DIRECTORIO_PRIVADO --company RUT_EMPRESA` descarga el padrón y crea el índice en `DIRECTORIO_PRIVADO/index`.
Si ya está indexada esa fecha, termina sin cambios con código 0. Solo conserva el CSV más reciente.
Desde el 22-12-2026 el hosting es el �nico encargado de la actualizaci�n diaria.
El proceso de `~/sii_dte_app` usa Python 3.13 y el certificado privado del servidor.
Revisar `~/sii-private/sync.log` despu�s de las 07:00 de Chile y comparar la fecha del CSV
con `cutoff` en la consulta autenticada a `/sii-dte/`. Verificar que `/sii-api/api/v1/contribuyentes`
devuelve el mismo correo para una empresa de prueba autorizada. No registrar correos ni claves.

La tarea de Windows �SII Padron DTE diario� est� deshabilitada. El 22-12 el servidor proces�
el corte del 21 a las 07:00 y la tarea local lo reemplaz� por el del 19. Se restaur� el del 21.
Para volver temporalmente a Windows, pausar primero el cron en cPanel, comprobar que la descarga
local sea vigente y que su corte no sea anterior al publicado. Solo entonces ejecutar
`Enable-ScheduledTask -TaskName 'SII Padron DTE diario'` y comprobar
`C:\DEV\sii-private\sync.log` y ambas API. Evitar dos publicadores simult�neos.

Con `SII_PUBLISH_DTE=1` en el entorno local del sincronizador, el comando sync también
publica el índice de la empresa configurada por FTPS en el directorio privado de la API.
Requiere FTPUSER, FTPPASS y SII_RUTIR. La ruta debe coincidir con .sii-private/.siidte.json.
El índice se reemplaza tras comprobar el tamaño. La consulta real devuelve el correo de
intercambio en dte_email. Odoo lo propone en Facturación Electrónica. Si el correo
principal está vacío, una casilla independiente permite copiar allí el correo DTE.
La casilla viene marcada y se puede desmarcar antes de aplicar los cambios.

### Verificación del lote privado

Ejecutar `python scripts/verify_nominas.py --profile PERFIL --bucket BUCKET` con boto3 y permisos de lectura y listado.
La revisión descarga cada partición en memoria y comprueba gzip, RUT, DV, duplicados, ubicación, estructura básica, totales y copia del manifiesto.
El código de salida es 1 si el lote falla o si falta la copia de la versión. No modifica S3.
El cargador comprueba los archivos locales antes de iniciar la transferencia. Usar una versión nueva para cada reconstrucción.

### Auditoría de consultas por RUT

En TEST, aplicar una vez `database/migrations/004_query_audit.sql` después de 003.
Conceder al usuario web `EXECUTE` sobre `api_log_lookup` y conservar el permiso de
`api_log_request`. Usar la conexión exclusiva en autocommit que abre la API.
Activar con `"query_audit": true` en el archivo privado `.siimock.json`.
Para volver al registro de accesos simple, retirar esa opción. Los eventos históricos se conservan.

Cada consulta autorizada con RUT válido genera un acceso y un evento tributario
unidos por `taxpayer_queries.request_id`. El procedimiento confirma ambos o revierte
ambos. La escritura de la caché es independiente. Si falla la auditoría, la API
devuelve 503. Los rechazos por autenticación, permisos, formato o cuota se registran
solo como accesos. El RUT queda en la tabla tributaria, que requiere acceso restringido.
No se almacenan respuestas completas ni claves en los eventos.

Para probar con caché, consultar dos veces un RUT nuevo con y sin puntos y revisar
los registros recientes de la aplicación TEST. Se esperan dos accesos 200, primero
`API` y después `CACHE`. Un 404 indica ausencia de ficha y un 503 indica error.

```sql
SELECT l.id, l.client_id, l.http_status, q.source, q.result, q.error_code
FROM api_request_logs l
LEFT JOIN taxpayer_queries q ON q.request_id = l.id
WHERE l.endpoint = '/api/v1/contribuyentes'
ORDER BY l.id DESC LIMIT 20;
```

## Seguridad y operación

- Credenciales únicamente en configuración protegida del servidor; nunca en Git, logs ni JavaScript del navegador.
- HTTPS, timeout, manejo de errores y reintentos limitados ante fallas transitorias.
- Respetar permisos de escritura de Odoo y aislamiento multiempresa.
- Registrar fecha, resultado y proveedor de la consulta sin almacenar innecesariamente datos personales o respuestas completas.
- No sobrescribir información válida con valores nulos ni seleccionar arbitrariamente una actividad o dirección ante ambigüedad.

## Criterios de aceptación

- Primera consulta exitosa: obtiene datos del origen y persiste un registro MySQL.
- Segunda consulta del mismo RUT con registro reutilizable: cero llamadas externas y mismos datos disponibles.
- Variantes de formato del mismo RUT: una sola clave de caché.
- Refresco: actualiza el registro existente sin duplicarlo ni borrar campos ausentes.
- Fallos del proveedor no crean registros tributarios válidos; cada consulta se audita cuando MySQL está disponible.

- RUT válido y coincidencia exacta: se completan los campos disponibles y vacíos.
- RUT inválido, inexistente o distinto: no se modifica el contacto.
- Respuesta parcial: se conservan los campos sin información nueva.
- Conflicto con dato existente: requiere confirmación.
- Error de autenticación, timeout o indisponibilidad: mensaje controlado, sin cambios parciales involuntarios.
- Usuario sin permisos: no puede ejecutar una actualización no autorizada.
- Pruebas unitarias con proveedor simulado y pruebas de integración en ambiente de desarrollo.

## Seguimiento del proyecto

Tablero oficial: [Kanban del proyecto](https://kanban.maurocastro.cl/boards/325aea8e271dc9ecde530e1426).

Las tareas, cambios de estado, bloqueos y referencias a commits/PR deberán sincronizarse mediante la API del tablero. Verificar previamente su contrato y autenticación. No almacenar claves del tablero en este repositorio.

El tablero mantiene los criterios y evidencias por tarjeta. El mapeo, la comparación y la confirmación se probaron en DEV. Quedan pendientes las pruebas con usuarios sin privilegios, el aislamiento por empresa y la instalación del addon Python en TEST. La caché y la auditoría dependen de la configuración de cada instalación.

## Desarrollo

Se propone trabajar con ramas `feat/*`, commits descriptivos y pull requests hacia `main`. Cada cambio debe incluir pruebas cuando corresponda y referencia a su tarea Kanban.

## Licencia

Pendiente de definición por el propietario del repositorio.
