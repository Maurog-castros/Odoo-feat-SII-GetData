# Odoo DEV · campos de contacto para la sincronización SII

Inspección de solo lectura por JSON-RPC (`fields_get`, `get_views`, `ir.model.access`, `ir.rule`, `ir.model.constraint`) sobre Odoo DEV 19.0+e (build dev de Odoo.sh, base neutralizada) el 18/12/2026.

## Campos y restricciones

| Campo | Tipo | Módulo | Obligatorio | Restricción en la vista de formulario |
|---|---|---|---|---|
| `name` | char | base | Restricción SQL `res_partner_check_name`: obligatorio si `type = 'contact'` | `required="type == 'contact'"` |
| `vat` | char | base / base_vat | No | Etiqueta "RUT"; `base_vat` valida el formato al guardar |
| `l10n_latam_identification_type_id` | many2one | l10n_latam_base | No en el modelo | `required="True"`, `readonly="parent_id"`. Tipos CL: RUT (id 4, `is_vat`), RUN, ID CARD |
| `street`, `street2`, `zip` | char | base | No | Sin restricción |
| `city` | char | base | No | Se usa como comuna (placeholder "Commune") |
| `city_id` | many2one `res.city` | base_address_extended | No | Filtrado por país. Hay 346 comunas CL cargadas y `enforce_cities` es falso para Chile |
| `state_id` | many2one `res.country.state` | base | No | 16 regiones CL con códigos `CL-XX` |
| `country_id` | many2one | base | No | Sin restricción |
| `l10n_cl_sii_taxpayer_type` | selection 1–4 | l10n_cl | No | `readonly="parent_id"`; visible solo con país fiscal CL |
| `l10n_cl_activity_description` | char | l10n_cl | No | Visible solo con país fiscal CL. No hay campo de código de actividad en el contacto |
| `l10n_cl_dte_email` | char | l10n_cl_edi | No | Widget email |
| `company_id` | many2one | base | No | Invisible |
| `email`, `phone` | char | base | No | `email` obligatorio solo si el contacto tiene usuario |

Ningún campo es `company_dependent`: un contacto compartido tiene los mismos valores en todas las empresas.

## Permisos de escritura

- Escritura en `res.partner`: grupos Contactos / Creación (incluye borrar), Ventas / Administrador, Compras / Administrador e Inventario / Administrador. Usuario interno, Ventas / Usuario, Contabilidad / Administrador, Compras / Usuario, portal y público: solo lectura.
- Usuarios internos en DEV: `admin`, y dos usuarios de GDG con Contactos / Creación.
- Regla multiempresa `res.partner company`: visible y editable si el contacto no es compartido, si `company_id` es una empresa del usuario o sus padres, o si `company_id` está vacío. DEV tiene una sola empresa (Gdg Ingenieria Spa); 129 contactos tienen `company_id = 1` y 8 lo tienen vacío.

## Implicancias para el addon

1. El botón de consulta debe exigir permiso de escritura sobre el contacto (`check_access('write')`), no solo lectura.
2. En contactos hijos (`parent_id`) el tipo de contribuyente y el tipo de identificación son de solo lectura: actualizar la empresa padre.
3. Comuna: buscar `res.city` por nombre normalizado y país CL; si no hay coincidencia única, escribir solo `city` (texto).
4. Región: mapear la región de la nómina a `state_id` por tabla fija de códigos `CL-XX`, no por nombre.
5. Giro: escribir en `l10n_cl_activity_description` solo la actividad confirmada (ver SII-06f y SII-07c).
6. Datos actuales: de 5 empresas CL, 3 tienen giro y correo DTE, 1 `city_id` y 3 `state_id`. Al refrescar, mostrar las diferencias antes de sobrescribir.
