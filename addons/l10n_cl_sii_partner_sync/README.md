# Actualizar desde SII en Contactos · Odoo 19

1. Instalar este directorio como addon en TEST con la localización chilena y Contactos.
2. Configurar en el servidor el parámetro de sistema `sii_partner_sync.api_key` con una clave de aplicación con permiso `sii:read`. Restringir el acceso administrativo a los parámetros. La clave se usa únicamente desde Python.
3. Dar al operador interno el grupo «Consultar contribuyentes SII» y los permisos de creación o edición correspondientes.
4. Abrir un contacto principal chileno, escribir o modificar su RUT y pulsar «Actualizar desde SII» antes de guardar. Verificar que se consulta el valor visible y que cancelar conserva la ficha. Aplicar los campos elegidos, guardar y reabrir. Repetir con RUT inválido, contacto sin permiso y ficha de varios giros.

El servicio debe exponer POST /api/v1/contribuyentes. Se exige una respuesta real con el mismo RUT. El botón no guarda automáticamente. Las direcciones se seleccionan juntas. La región se obtiene de una comuna única de Chile. Se omiten domicilios ambiguos y valores vacíos. El correo DTE requiere l10n_cl_edi, un campo presente en la vista y una fuente con datos. El subtipo legal no determina la clasificación tributaria de Odoo.

Si no hay catálogo de comunas, se usa la comuna en texto y el código regional de la nómina. La consulta espera los cambios pendientes del formulario sin guardarlo.

El tipo «IVA afecto 1ª categoría» se propone desmarcado cuando todas las actividades de la nómina PJ indican categoría 1 e IVA afecto y la ficha carece de fecha de término. Es una sugerencia que requiere confirmación. Con datos incompletos, mixtos o sin actividades se conserva el valor actual.

Desde la raíz, ejecutar `python -m unittest discover -s tests` y `node tests/partner_form.cjs` con jsdom 26 y @odoo/owl 2 disponibles. La prueba OWL simula ORM, diálogo y registro. Para las pruebas de servidor usar `--test-tags /l10n_cl_sii_partner_sync` en una base Odoo de pruebas.
