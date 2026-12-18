-- MariaDB 11.4 | Esquema inicial de la integración SII con Contactos.
-- Ejecutar una vez sobre la base seleccionada. Las fechas se escriben en UTC.
-- RUT canónico sin puntos, con guion y DV en mayúscula. Validar módulo 11 en el servicio.
-- SII-12a: catálogo de fuentes y fichas tributarias. Las credenciales quedan fuera de la BD.

CREATE TABLE data_providers (
    id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    name VARCHAR(100) NOT NULL,
    code VARCHAR(50) NOT NULL,
    base_url VARCHAR(500),
    priority INT UNSIGNED NOT NULL DEFAULT 100,
    cache_ttl_hours INT UNSIGNED COMMENT 'NULL usa la política general del servicio',
    enabled BOOLEAN NOT NULL DEFAULT FALSE,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uq_provider_code (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE taxpayers (
    rut VARCHAR(10) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    business_name VARCHAR(255),
    trade_name VARCHAR(255),
    taxpayer_type VARCHAR(100),
    business_activity VARCHAR(500) COMMENT 'Giro declarado por el contribuyente',
    start_date DATE,
    termination_date DATE,
    dte_email VARCHAR(254) COMMENT 'Correo exclusivo para documentos tributarios electrónicos',
    status VARCHAR(30),
    provider_id INT UNSIGNED NOT NULL,
    extra_data JSON COMMENT 'Solo atributos adicionales autorizados',
    last_sync_at DATETIME NOT NULL COMMENT 'Última obtención válida desde el proveedor',
    expires_at DATETIME,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (rut),
    KEY ix_taxpayer_expiry (expires_at),
    CONSTRAINT chk_taxpayer_rut CHECK (rut REGEXP '^[0-9]{1,8}-[0-9K]$'),
    CONSTRAINT fk_taxpayer_provider FOREIGN KEY (provider_id) REFERENCES data_providers (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE taxpayer_addresses (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    rut VARCHAR(10) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    address_type VARCHAR(30),
    full_address TEXT COMMENT 'Dirección completa recibida del proveedor',
    street VARCHAR(255),
    street_number VARCHAR(30),
    complement VARCHAR(150),
    commune VARCHAR(100),
    city VARCHAR(100),
    region VARCHAR(100),
    postal_code VARCHAR(15),
    country_code CHAR(2),
    is_primary BOOLEAN NOT NULL DEFAULT FALSE COMMENT 'Solo si la fuente lo confirma',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY ix_address_rut_primary (rut, is_primary),
    CONSTRAINT fk_address_taxpayer FOREIGN KEY (rut) REFERENCES taxpayers (rut)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE economic_activities (
    code VARCHAR(10) NOT NULL,
    description VARCHAR(500) NOT NULL COMMENT 'Descripción oficial de la actividad económica',
    category VARCHAR(50),
    vat_status VARCHAR(30),
    active BOOLEAN DEFAULT NULL COMMENT 'NULL indica vigencia desconocida',
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE taxpayer_activities (
    rut VARCHAR(10) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    activity_code VARCHAR(10) NOT NULL,
    is_primary BOOLEAN NOT NULL DEFAULT FALSE COMMENT 'Solo si la fuente lo confirma',
    start_date DATE,
    end_date DATE,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (rut, activity_code),
    CONSTRAINT fk_activity_taxpayer FOREIGN KEY (rut) REFERENCES taxpayers (rut),
    CONSTRAINT fk_activity_catalog FOREIGN KEY (activity_code) REFERENCES economic_activities (code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- SII-12b: el RUT queda sin FK para registrar búsquedas sin coincidencia.
CREATE TABLE taxpayer_queries (
    id BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
    rut VARCHAR(10) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
    provider_id INT UNSIGNED,
    source ENUM('CACHE','API') NOT NULL,
    application VARCHAR(50) NOT NULL,
    result ENUM('SUCCESS','PARTIAL','ERROR','NOT_FOUND') NOT NULL,
    duration_ms INT UNSIGNED NOT NULL,
    error_code VARCHAR(50) COMMENT 'Código controlado, sin respuestas ni secretos',
    forced_refresh BOOLEAN NOT NULL DEFAULT FALSE,
    queried_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    KEY ix_queries_rut_time (rut, queried_at),
    KEY ix_queries_time (queried_at),
    CONSTRAINT chk_query_rut CHECK (rut REGEXP '^[0-9]{1,8}-[0-9K]$'),
    CONSTRAINT fk_query_provider FOREIGN KEY (provider_id) REFERENCES data_providers (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
