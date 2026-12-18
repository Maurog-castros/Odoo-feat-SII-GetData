# Actualizar desde SII en Odoo 19 DEV

El módulo importable `sii_dev_lookup` reutiliza el formulario de revisión de
`l10n_cl_sii_partner_sync`. Solo está destinado a administradores de una base
neutralizada. La consulta sale del navegador del administrador con una clave
DEV visible en la sesión. Nunca usar credenciales de producción ni ampliar
los permisos de lectura de los parámetros del sistema.

1. Ejecutar `python scripts/odoo_dev/build.py https://nombre.dev.odoo.com sii_dev_lookup.zip`
   con el origen exacto autorizado por la API. El ZIP no contiene claves.
2. En Aplicaciones, importar el ZIP con el módulo de importación de Odoo.
   Para actualizar una instalación existente, forzar la inicialización.
3. Configurar el parámetro de sistema `sii_dev_lookup.token` con la clave DEV
   autorizada para `sii:read`. Recargar Contactos.
4. En una compañía chilena sin empresa padre, escribir el RUT y pulsar
   **Actualizar desde SII**. Revisar las diferencias. La dirección se aplica
   en conjunto. Elegir el giro solo si corresponde. Pulsar **Aplicar a la ficha**
   y guardar en Odoo. Cancelar descarta las propuestas.

Para retirar la prueba, desinstalar `sii_dev_lookup`, eliminar su parámetro y
recargar el navegador. Antes de habilitar otros usuarios, sustituir esta prueba
por el addon Python desde Git en Odoo.sh, configurar `sii_partner_sync.api_key`
y asignar el grupo de consulta. Comprobar permisos por compañía.
