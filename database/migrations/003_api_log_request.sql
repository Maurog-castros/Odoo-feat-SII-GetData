-- Registro de solicitudes para rutas distintas de la consulta de prueba.
-- Aplicar con un usuario administrador. Luego otorgar EXECUTE sobre api_log_request
-- al usuario web, igual que api_log_mock. Las rutas permitidas están acotadas aquí.
DELIMITER //
CREATE PROCEDURE api_log_request(IN k BIGINT UNSIGNED, IN route VARCHAR(100),
                                 IN code SMALLINT UNSIGNED, IN elapsed INT UNSIGNED,
                                 IN started DATETIME(6))
SQL SECURITY DEFINER
BEGIN
    IF route NOT IN ('/api/v1/contribuyentes') THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Ruta no registrable';
    END IF;
    INSERT INTO api_request_logs(client_id,api_key_id,endpoint,http_status,duration_ms,created_at)
    VALUES ((SELECT client_id FROM api_keys WHERE id=k), k, route, code, elapsed, started);
    IF code IN (200,400,404,429) THEN
        UPDATE api_keys SET last_used_at=UTC_TIMESTAMP() WHERE id=k;
    END IF;
END//
DELIMITER ;
