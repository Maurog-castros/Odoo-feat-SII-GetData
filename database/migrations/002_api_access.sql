-- MariaDB. Tiempos de aplicación y límites en UTC.
CREATE TABLE api_clients (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    description VARCHAR(255),
    environment ENUM('DEV','TEST','PROD') NOT NULL,
    enabled BOOLEAN NOT NULL DEFAULT FALSE,
    daily_limit INT UNSIGNED NOT NULL DEFAULT 100,
    monthly_limit INT UNSIGNED NOT NULL DEFAULT 1000,
    created_at DATETIME NOT NULL DEFAULT (UTC_TIMESTAMP()),
    UNIQUE KEY uq_client (name, environment)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE api_keys (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    client_id INT UNSIGNED NOT NULL,
    name VARCHAR(100) NOT NULL,
    key_prefix VARCHAR(16) CHARACTER SET ascii NOT NULL,
    key_hash BINARY(32) NOT NULL UNIQUE,
    scopes JSON NOT NULL CHECK (JSON_TYPE(scopes) = 'ARRAY'),
    expires_at DATETIME NOT NULL,
    last_used_at DATETIME,
    revoked_at DATETIME,
    created_at DATETIME NOT NULL DEFAULT (UTC_TIMESTAMP()),
    UNIQUE KEY uq_client_key (client_id,id),
    FOREIGN KEY (client_id) REFERENCES api_clients(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE api_request_logs (
    id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    client_id INT UNSIGNED,
    api_key_id BIGINT UNSIGNED,
    endpoint VARCHAR(100) NOT NULL,
    http_status SMALLINT UNSIGNED NOT NULL,
    duration_ms INT UNSIGNED NOT NULL,
    created_at DATETIME(6) NOT NULL DEFAULT (UTC_TIMESTAMP(6)),
    KEY ix_usage (client_id, created_at, http_status),
    KEY ix_time (created_at),
    FOREIGN KEY (client_id,api_key_id) REFERENCES api_keys(client_id,id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- El usuario web sólo recibe SELECT y EXECUTE. Sin escritura directa en las fichas.
DELIMITER //
CREATE PROCEDURE api_log_mock(IN k BIGINT UNSIGNED, IN code SMALLINT UNSIGNED,
                              IN elapsed INT UNSIGNED, IN started DATETIME(6))
SQL SECURITY DEFINER
BEGIN
    INSERT INTO api_request_logs(client_id,api_key_id,endpoint,http_status,duration_ms,created_at)
    VALUES ((SELECT client_id FROM api_keys WHERE id=k), k,
            '/api/v1/mock/contribuyentes',code,elapsed,started);
    IF code IN (200,400,404,429) THEN
        UPDATE api_keys SET last_used_at=UTC_TIMESTAMP() WHERE id=k;
    END IF;
END//
DELIMITER ;
