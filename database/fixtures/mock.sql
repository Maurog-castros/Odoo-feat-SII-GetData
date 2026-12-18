-- Solo para desarrollo. Ejecutar en una transacción, detener ante cualquier conflicto.
-- Los RUT tienen DV válido pero no representan identidades verificadas.
INSERT INTO data_providers (code,name,enabled) VALUES ('SII_MOCK_V1','Pruebas locales sin acceso al SII',0);
SET @mock_provider = LAST_INSERT_ID();
INSERT INTO taxpayers (rut,business_name,business_activity,dte_email,provider_id,status,last_sync_at) VALUES
('99000001-8','Demo Cordillera SpA','Desarrollo de software','dte.cordillera@example.invalid',@mock_provider,'MOCK',UTC_TIMESTAMP()),
('99000005-0','Demo Pacífico Ltda.', 'Diseño gráfico',NULL,@mock_provider,'MOCK',UTC_TIMESTAMP()),
('99000014-K','Demo Austral SpA',NULL,'dte.austral@example.invalid',@mock_provider,'MOCK',UTC_TIMESTAMP());
INSERT INTO taxpayer_addresses (rut,full_address,commune,region,country_code,is_primary) VALUES
('99000001-8','Avenida de Prueba 101','Providencia','Metropolitana','CL',1),
('99000005-0','Pasaje de Prueba 205','Valparaíso','Valparaíso','CL',1),
('99000014-K','Calle Demo Norte 14','Temuco','La Araucanía','CL',0),
('99000014-K','Calle Demo Sur 15','Valdivia','Los Ríos','CL',0);
INSERT INTO economic_activities (code,description) VALUES
('MOCK01','Programación de aplicaciones de prueba'),
('MOCK02','Diseño gráfico de demostración');
INSERT INTO taxpayer_activities (rut,activity_code,is_primary) VALUES
('99000001-8','MOCK01',1),('99000005-0','MOCK02',1),
('99000014-K','MOCK01',0),('99000014-K','MOCK02',0);
