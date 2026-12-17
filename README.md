# Odoo – Integración SII Chile

> Estado: planificación inicial. Módulo aún no implementado.

## Objetivo

Extender el módulo Contactos de Odoo con un botón **Update from SII** (Actualizar desde SII) para consultar información tributaria de contribuyentes chilenos y completar automáticamente los campos compatibles del formulario, cuando exista una coincidencia inequívoca por RUT.

## Alcance del MVP

- Odoo 19 como versión objetivo propuesta; validar edición y localización instalada.
- Extensión de `res.partner` mediante un addon independiente, sin modificar el núcleo de Odoo.
- Botón en la cabecera del formulario de contacto, según las referencias visuales del proyecto.
- Normalización y validación del RUT mediante módulo 11.
- Consulta a una fuente autorizada de datos tributarios.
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
3. El backend valida el RUT y consulta el proveedor configurado.
4. Verifica que el RUT devuelto coincida exactamente con el solicitado.
5. Normaliza los datos y compara los campos compatibles con los actuales.
6. Completa campos vacíos automáticamente. Como política inicial de seguridad, los valores existentes que difieran se presentan para confirmación antes de sobrescribirlos.
7. Informa qué campos se actualizaron, cuáles quedaron intactos y por qué.

Si no existe coincidencia inequívoca o falla la consulta, no se modifica el contacto.

## Arquitectura propuesta

```mermaid
flowchart TD
    A[Formulario Contactos] --> B[Botón Update from SII]
    B --> C[Servicio Odoo: validación RUT]
    C --> D[Adaptador de proveedor]
    D --> E[Fuente tributaria autorizada]
    E --> D
    D --> F[Normalización y comparación]
    F --> G[Actualización segura de res.partner]
    G --> H[Notificación al usuario]
```

Separar interfaz, lógica de negocio y adaptador de datos para permitir cambios de proveedor sin modificar la vista.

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
│       ├── views/
│       ├── security/
│       ├── wizards/
│       └── tests/
└── docs/
```

Dependencias candidatas: Contacts, localización chilena y facturación electrónica chilena cuando corresponda. Confirmar dependencias exactas y compatibilidad antes de desarrollar.

## Fuente de datos: decisión pendiente

No se presupone que exista una API pública oficial del SII que entregue todos los campos requeridos. La fase de descubrimiento debe validar mecanismos oficiales o proveedores autorizados, cobertura, condiciones de uso, autenticación, costos y límites. No se implementará evasión de CAPTCHA ni acceso no autorizado. El módulo deberá funcionar con respuestas parciales.

## Seguridad y operación

- Credenciales únicamente en configuración protegida del servidor; nunca en Git, logs ni JavaScript del navegador.
- HTTPS, timeout, manejo de errores y reintentos limitados ante fallas transitorias.
- Respetar permisos de escritura de Odoo y aislamiento multiempresa.
- Registrar fecha, resultado y proveedor de la consulta sin almacenar innecesariamente datos personales o respuestas completas.
- No sobrescribir información válida con valores nulos ni seleccionar arbitrariamente una actividad o dirección ante ambigüedad.

## Criterios de aceptación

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

| ID lógico | Tarea | Estado inicial propuesto |
| --- | --- | --- |
| SII-01 | Inicializar repositorio y README | Documentado |
| SII-02 | Investigar fuentes tributarias y cobertura de datos | Pendiente |
| SII-03 | Validar versión Odoo, campos y dependencias | Pendiente |
| SII-04 | Crear estructura del addon | Pendiente |
| SII-05 | Implementar validación y normalización de RUT | Pendiente |
| SII-06 | Implementar adaptador de consulta y mapeo | Pendiente |
| SII-07 | Agregar botón, comparación y actualización segura | Pendiente |
| SII-08 | Implementar configuración, permisos y observabilidad | Pendiente |
| SII-09 | Ejecutar pruebas unitarias e integración | Pendiente |
| SII-10 | Documentar instalación y preparar release | Pendiente |
| SII-11 | Validar API del tablero y sincronizar seguimiento | Bloqueado: contrato y credenciales pendientes de verificar |

Estos IDs son referencias propuestas, no identificadores de tarjetas creadas en el tablero.

## Desarrollo

Se propone trabajar con ramas `feat/*`, commits descriptivos y pull requests hacia `main`. Cada cambio debe incluir pruebas cuando corresponda y referencia a su tarea Kanban.

## Licencia

Pendiente de definición por el propietario del repositorio.
