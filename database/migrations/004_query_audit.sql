-- Ejecutar después de 003. Otorgar al usuario web solo EXECUTE sobre el procedimiento.
ALTER TABLE taxpayer_queries
    ADD COLUMN request_id BIGINT UNSIGNED NULL,
    ADD UNIQUE KEY uq_query_request (request_id),
    ADD CONSTRAINT fk_query_request FOREIGN KEY (request_id) REFERENCES api_request_logs (id);

DELIMITER //
CREATE PROCEDURE api_log_lookup(IN k BIGINT UNSIGNED, IN code SMALLINT UNSIGNED,
    IN elapsed INT UNSIGNED, IN started DATETIME(6), IN canonical VARCHAR(10), IN origin VARCHAR(5))
SQL SECURITY DEFINER
BEGIN
    DECLARE rid BIGINT UNSIGNED;
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;
    START TRANSACTION;
    IF code NOT IN (200,404,503) OR origin NOT IN ('API','CACHE') OR
       canonical NOT REGEXP '^[0-9]{1,8}-[0-9K]$' OR k IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Evento de consulta inválido';
    END IF;
    CALL api_log_request(k, '/api/v1/contribuyentes', code, elapsed, started);
    SET rid = LAST_INSERT_ID();
    INSERT INTO taxpayer_queries
        (request_id, rut, provider_id, source, application, result, duration_ms, error_code, queried_at)
    SELECT rid, canonical, (SELECT p.id FROM data_providers p WHERE p.code='SII_NOMINAS_PJ'),
           origin, CONCAT('client:',client_id),
           CASE code WHEN 200 THEN 'SUCCESS' WHEN 404 THEN 'NOT_FOUND' ELSE 'ERROR' END,
           elapsed, IF(code=503, 'LOOKUP_UNAVAILABLE', NULL), started
    FROM api_request_logs WHERE id=rid AND api_key_id=k;
    IF ROW_COUNT() <> 1 THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Acceso sin correlación';
    END IF;
    COMMIT;
END//
DELIMITER ;
