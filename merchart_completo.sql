-- ============================================================================
-- MERCHART — SCRIPT SQL UNIFICADO DE BASE DE DATOS (PostgreSQL 15+)
-- ============================================================================
-- Proyecto:     MerchArt (Merchandising Personalizado, Briefs Técnicos y
--               Módulo de Optimización Logística — Método Húngaro A12)
-- Universidad:  Universidad NUR — Carrera de Ingeniería de Sistemas
-- Asignatura:   Base de Datos II / Investigación Operativa
-- Autor:        Jared David Zanabria Cisneros
-- Base de Datos: merchart_db
--
-- CONTENIDO DEL SCRIPT:
--   1. Extensiones (pgcrypto)
--   2. Esquema Relacional Normalizado en 3FN (11 tablas + restricciones CHECK/XOR)
--   3. Índices de rendimiento
--   4. Vistas de consulta (3 vistas)
--   5. Disparador (Trigger) de auditoría financiera inmutable
--   6. Funciones de seguridad y encriptado (pgcrypto Blowfish/bcrypt)
--   7. Procedimientos Almacenados transaccionales con bloques EXCEPTION (8 SPs)
--   8. Seguridad RBAC (roles y usuario dedicado usr_admin_merchart)
--   9. Datos semilla verificados (Santa Cruz de la Sierra, Bolivia)
--
-- INSTRUCCIONES DE EJECUCIÓN:
--   1. Crear la base de datos vacía: CREATE DATABASE merchart_db;
--   2. Conectarse a merchart_db con el superusuario postgres.
--   3. Ejecutar este script completo de principio a fin.
-- ============================================================================

-- ============================================================================
-- 1. EXTENSIONES
-- ============================================================================
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- ============================================================================
-- 2. ESTRUCTURA RELACIONAL (11 TABLAS EN 3FN)
-- ============================================================================

-- 2.1 Tabla de Usuarios (clientes, administradores y taller)
CREATE TABLE IF NOT EXISTS usuarios (
    id_usuario      SERIAL PRIMARY KEY,
    nombre_completo VARCHAR(120) NOT NULL,
    email           VARCHAR(120) NOT NULL UNIQUE,
    telefono        VARCHAR(30),
    password_hash   TEXT NOT NULL,
    rol             VARCHAR(20) NOT NULL DEFAULT 'CLIENTE'
                    CONSTRAINT chk_usuarios_rol CHECK (rol IN ('CLIENTE', 'ADMINISTRADOR', 'TALLER')),
    fecha_creacion  TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 2.2 Tabla de Artistas / Géneros (estéticas de referencia)
CREATE TABLE IF NOT EXISTS artistas_generos (
    id_artista       SERIAL PRIMARY KEY,
    nombre_artista   VARCHAR(100) NOT NULL UNIQUE,
    genero_categoria VARCHAR(100) NOT NULL,
    descripcion      TEXT,
    activo           BOOLEAN NOT NULL DEFAULT TRUE
);

-- 2.3 Tabla de Briefs Solicitados (Modelo de Negocio 1 — Diseño Digital)
CREATE TABLE IF NOT EXISTS briefs_solicitados (
    id_brief              SERIAL PRIMARY KEY,
    id_usuario            INT NOT NULL REFERENCES usuarios(id_usuario) ON DELETE RESTRICT,
    id_artista            INT NOT NULL REFERENCES artistas_generos(id_artista) ON DELETE RESTRICT,
    descripcion_cliente   TEXT NOT NULL,
    especificaciones_json JSONB,
    estado_brief          VARCHAR(20) NOT NULL DEFAULT 'PENDIENTE_PAGO'
                          CONSTRAINT chk_briefs_estado CHECK (
                              estado_brief IN ('PENDIENTE_PAGO', 'EN_PROCESO', 'COMPLETADO', 'CANCELADO')
                          ),
    fecha_solicitud       TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 2.4 Tabla de Prendas (Modelo de Negocio 2 — Catálogo Físico Bajo Demanda)
CREATE TABLE IF NOT EXISTS prendas (
    id_prenda            SERIAL PRIMARY KEY,
    id_artista           INT NOT NULL REFERENCES artistas_generos(id_artista) ON DELETE RESTRICT,
    id_brief_origen      INT REFERENCES briefs_solicitados(id_brief) ON DELETE SET NULL,
    nombre_prenda        VARCHAR(120) NOT NULL,
    tipo_prenda          VARCHAR(40) NOT NULL,
    precio_base          NUMERIC(10,2) NOT NULL CONSTRAINT chk_prendas_precio CHECK (precio_base >= 0),
    tiempo_estimado_dias INT NOT NULL DEFAULT 7 CONSTRAINT chk_prendas_dias CHECK (tiempo_estimado_dias > 0),
    disponible           BOOLEAN NOT NULL DEFAULT TRUE,
    imagen_url           VARCHAR(255)
);

-- 2.5 Tabla de Técnicas de Confección (serigrafía, bordado, DTF, etc.)
CREATE TABLE IF NOT EXISTS tecnicas_confeccion (
    id_tecnica          SERIAL PRIMARY KEY,
    nombre_tecnica      VARCHAR(100) NOT NULL UNIQUE,
    costo_adicional     NUMERIC(10,2) NOT NULL DEFAULT 0.00 CONSTRAINT chk_tecnicas_costo CHECK (costo_adicional >= 0),
    descripcion_tecnica TEXT
);

-- 2.6 Tabla puente N:M entre Prendas y Técnicas de Confección
CREATE TABLE IF NOT EXISTS prenda_tecnicas (
    id_prenda     INT NOT NULL REFERENCES prendas(id_prenda) ON DELETE RESTRICT,
    id_tecnica    INT NOT NULL REFERENCES tecnicas_confeccion(id_tecnica) ON DELETE RESTRICT,
    observaciones TEXT,
    PRIMARY KEY (id_prenda, id_tecnica)
);

-- 2.7 Tabla de Pedidos (cabecera transaccional + coordenadas logísticas)
CREATE TABLE IF NOT EXISTS pedidos (
    id_pedido              SERIAL PRIMARY KEY,
    id_usuario             INT NOT NULL REFERENCES usuarios(id_usuario) ON DELETE RESTRICT,
    fecha_pedido           TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    total                  NUMERIC(10,2) NOT NULL CONSTRAINT chk_pedidos_total CHECK (total >= 0),
    estado_pago            VARCHAR(20) NOT NULL DEFAULT 'PENDIENTE'
                           CONSTRAINT chk_pedidos_pago CHECK (estado_pago IN ('PENDIENTE', 'VERIFICADO', 'RECHAZADO')),
    estado_produccion      VARCHAR(20) NOT NULL DEFAULT 'EN_COLA'
                           CONSTRAINT chk_pedidos_prod CHECK (
                               estado_produccion IN ('EN_COLA', 'EN_TALLER', 'LISTO_ENTREGA', 'ENTREGADO')
                           ),
    comprobante_referencia VARCHAR(120),
    direccion_entrega      VARCHAR(255),
    latitud                NUMERIC(9,6) CONSTRAINT chk_pedidos_lat CHECK (latitud IS NULL OR (latitud BETWEEN -90 AND 90)),
    longitud               NUMERIC(9,6) CONSTRAINT chk_pedidos_lon CHECK (longitud IS NULL OR (longitud BETWEEN -180 AND 180))
);

-- 2.8 Tabla de Detalle de Pedidos (restricción XOR: prenda física O brief digital)
CREATE TABLE IF NOT EXISTS detalle_pedidos (
    id_detalle      SERIAL PRIMARY KEY,
    id_pedido       INT NOT NULL REFERENCES pedidos(id_pedido) ON DELETE RESTRICT,
    id_prenda       INT REFERENCES prendas(id_prenda) ON DELETE RESTRICT,
    id_brief        INT REFERENCES briefs_solicitados(id_brief) ON DELETE RESTRICT,
    talla           VARCHAR(20),
    cantidad        INT NOT NULL CONSTRAINT chk_detalle_cantidad CHECK (cantidad > 0),
    precio_unitario NUMERIC(10,2) NOT NULL CONSTRAINT chk_detalle_precio CHECK (precio_unitario >= 0),
    subtotal        NUMERIC(10,2) NOT NULL CONSTRAINT chk_detalle_subtotal CHECK (subtotal >= 0),
    CONSTRAINT chk_detalle_xor_item CHECK (
        (id_prenda IS NOT NULL AND id_brief IS NULL)
        OR (id_prenda IS NULL AND id_brief IS NOT NULL)
    )
);

-- 2.9 Tabla de Auditoría de Pedidos (bitácora inmutable alimentada por Trigger)
CREATE TABLE IF NOT EXISTS auditoria_pedidos (
    id_auditoria         SERIAL PRIMARY KEY,
    id_pedido            INT NOT NULL REFERENCES pedidos(id_pedido) ON DELETE RESTRICT,
    estado_pago_anterior VARCHAR(20),
    estado_pago_nuevo    VARCHAR(20) NOT NULL,
    usuario_modificacion VARCHAR(100) NOT NULL DEFAULT SESSION_USER,
    fecha_modificacion   TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- 2.10 Tabla de Repartidores (Módulo Logístico IO — A12)
CREATE TABLE IF NOT EXISTS repartidores (
    id_repartidor   SERIAL PRIMARY KEY,
    nombre_completo VARCHAR(120) NOT NULL,
    telefono        VARCHAR(30),
    vehiculo        VARCHAR(20) NOT NULL DEFAULT 'MOTO'
                    CONSTRAINT chk_repartidores_vehiculo CHECK (vehiculo IN ('MOTO', 'BICICLETA', 'AUTO')),
    costo_por_km    NUMERIC(10,2) NOT NULL CONSTRAINT chk_repartidores_km CHECK (costo_por_km >= 0),
    tarifa_base_bob NUMERIC(10,2) NOT NULL DEFAULT 0.00 CONSTRAINT chk_repartidores_base CHECK (tarifa_base_bob >= 0),
    latitud_actual  NUMERIC(9,6) NOT NULL CONSTRAINT chk_repartidores_lat CHECK (latitud_actual BETWEEN -90 AND 90),
    longitud_actual NUMERIC(9,6) NOT NULL CONSTRAINT chk_repartidores_lon CHECK (longitud_actual BETWEEN -180 AND 180),
    disponible      BOOLEAN NOT NULL DEFAULT TRUE
);

-- 2.11 Tabla de Asignaciones de Entrega (Módulo Logístico IO — A12)
CREATE TABLE IF NOT EXISTS asignaciones_entrega (
    id_asignacion       SERIAL PRIMARY KEY,
    id_pedido           INT NOT NULL UNIQUE REFERENCES pedidos(id_pedido) ON DELETE RESTRICT,
    id_repartidor       INT NOT NULL REFERENCES repartidores(id_repartidor) ON DELETE RESTRICT,
    distancia_km        NUMERIC(10,2) NOT NULL CONSTRAINT chk_asig_dist CHECK (distancia_km >= 0),
    tiempo_estimado_min NUMERIC(10,2) NOT NULL CONSTRAINT chk_asig_tiempo CHECK (tiempo_estimado_min >= 0),
    costo_estimado_bob  NUMERIC(10,2) NOT NULL CONSTRAINT chk_asig_costo CHECK (costo_estimado_bob >= 0),
    metodo_calculo      VARCHAR(30) NOT NULL DEFAULT 'HUNGARO_OSRM'
                        CONSTRAINT chk_asig_metodo CHECK (metodo_calculo IN ('HUNGARO_OSRM', 'HUNGARO_OFFLINE')),
    fecha_asignacion    TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- ============================================================================
-- 3. ÍNDICES DE RENDIMIENTO
-- ============================================================================
CREATE INDEX IF NOT EXISTS idx_pedidos_usuario ON pedidos(id_usuario);
CREATE INDEX IF NOT EXISTS idx_pedidos_estados ON pedidos(estado_pago, estado_produccion);
CREATE INDEX IF NOT EXISTS idx_detalle_pedido ON detalle_pedidos(id_pedido);
CREATE INDEX IF NOT EXISTS idx_auditoria_pedido ON auditoria_pedidos(id_pedido, fecha_modificacion DESC);
CREATE INDEX IF NOT EXISTS idx_prendas_disponible ON prendas(disponible);
CREATE INDEX IF NOT EXISTS idx_repartidores_disponible ON repartidores(disponible);

-- ============================================================================
-- 4. VISTAS DE CONSULTA
-- ============================================================================

-- 4.1 Catálogo público de prendas disponibles (incluye imagen_url)
DROP VIEW IF EXISTS vista_catalogo_publico;
CREATE VIEW vista_catalogo_publico AS
SELECT
    p.id_prenda,
    a.nombre_artista,
    p.nombre_prenda,
    p.tipo_prenda,
    p.precio_base,
    p.tiempo_estimado_dias,
    p.imagen_url
FROM prendas p
JOIN artistas_generos a ON p.id_artista = a.id_artista
WHERE p.disponible = TRUE
ORDER BY p.id_prenda DESC;

-- 4.2 Reporte consolidado de pedidos para el panel administrativo
DROP VIEW IF EXISTS vista_reporte_pedidos;
CREATE VIEW vista_reporte_pedidos AS
SELECT
    p.id_pedido,
    u.nombre_completo AS cliente,
    COALESCE(pr.nombre_prenda, 'Servicio Brief IA') AS item_solicitado,
    dp.talla,
    dp.cantidad,
    p.total,
    p.estado_pago,
    p.estado_produccion,
    p.comprobante_referencia,
    p.fecha_pedido
FROM pedidos p
JOIN usuarios u ON p.id_usuario = u.id_usuario
JOIN detalle_pedidos dp ON p.id_pedido = dp.id_pedido
LEFT JOIN prendas pr ON dp.id_prenda = pr.id_prenda
ORDER BY p.id_pedido DESC;

-- 4.3 Pedidos verificados y listos para entrar al motor del Método Húngaro (A12)
DROP VIEW IF EXISTS vista_pedidos_para_reparto;
CREATE VIEW vista_pedidos_para_reparto AS
SELECT
    p.id_pedido,
    p.id_usuario,
    u.nombre_completo AS cliente,
    p.direccion_entrega,
    p.latitud,
    p.longitud,
    p.total,
    p.fecha_pedido
FROM pedidos p
JOIN usuarios u ON p.id_usuario = u.id_usuario
WHERE p.estado_pago = 'VERIFICADO'
  AND p.estado_produccion = 'LISTO_ENTREGA'
  AND p.latitud IS NOT NULL
  AND p.longitud IS NOT NULL
  AND NOT EXISTS (
      SELECT 1
      FROM asignaciones_entrega ae
      WHERE ae.id_pedido = p.id_pedido
  )
ORDER BY p.id_pedido ASC;

-- ============================================================================
-- 5. TRIGGER DE AUDITORÍA FINANCIERA AUTOMÁTICA
-- ============================================================================

CREATE OR REPLACE FUNCTION fn_auditar_cambio_pago()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    IF OLD.estado_pago IS DISTINCT FROM NEW.estado_pago THEN
        INSERT INTO auditoria_pedidos (
            id_pedido,
            estado_pago_anterior,
            estado_pago_nuevo,
            usuario_modificacion,
            fecha_modificacion
        )
        VALUES (
            NEW.id_pedido,
            OLD.estado_pago,
            NEW.estado_pago,
            SESSION_USER,
            CURRENT_TIMESTAMP
        );
    END IF;
    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_auditoria_pedidos_pago ON pedidos;
CREATE TRIGGER trg_auditoria_pedidos_pago
AFTER UPDATE OF estado_pago ON pedidos
FOR EACH ROW
EXECUTE FUNCTION fn_auditar_cambio_pago();

-- ============================================================================
-- 6. FUNCIONES DE SEGURIDAD Y ENCRIPTADO (pgcrypto — Blowfish/bcrypt)
-- ============================================================================

CREATE OR REPLACE FUNCTION fn_registrar_usuario(
    p_nombre VARCHAR,
    p_email VARCHAR,
    p_telefono VARCHAR,
    p_password_plana TEXT,
    p_rol VARCHAR DEFAULT 'CLIENTE'
)
RETURNS INT
LANGUAGE plpgsql
AS $$
DECLARE
    v_id INT;
BEGIN
    IF LENGTH(TRIM(COALESCE(p_nombre, ''))) < 2 THEN
        RAISE EXCEPTION 'Ingresa un nombre válido.';
    END IF;

    IF p_email !~* '^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$' THEN
        RAISE EXCEPTION 'El formato del correo electrónico no es válido.';
    END IF;

    IF LENGTH(TRIM(COALESCE(p_password_plana, ''))) < 6 THEN
        RAISE EXCEPTION 'La contraseña debe tener al menos 6 caracteres.';
    END IF;

    INSERT INTO usuarios (nombre_completo, email, telefono, password_hash, rol)
    VALUES (
        TRIM(p_nombre),
        LOWER(TRIM(p_email)),
        TRIM(p_telefono),
        crypt(p_password_plana, gen_salt('bf', 8)),
        UPPER(TRIM(p_rol))
    )
    RETURNING id_usuario INTO v_id;

    RETURN v_id;

EXCEPTION
    WHEN unique_violation THEN
        RAISE EXCEPTION 'Este correo electrónico ya está registrado. Intenta iniciar sesión.';
    WHEN check_violation THEN
        RAISE EXCEPTION 'El rol o alguno de los datos ingresados no es válido.';
    WHEN OTHERS THEN
        RAISE EXCEPTION 'No se pudo completar el registro. Verifica tus datos.';
END;
$$;

CREATE OR REPLACE FUNCTION fn_autenticar_usuario(
    p_email VARCHAR,
    p_password_plana TEXT
)
RETURNS TABLE(
    id_usuario INT,
    nombre_completo VARCHAR,
    rol VARCHAR
)
LANGUAGE plpgsql
AS $$
BEGIN
    RETURN QUERY
    SELECT u.id_usuario, u.nombre_completo, u.rol
    FROM usuarios u
    WHERE u.email = LOWER(TRIM(p_email))
      AND u.password_hash = crypt(p_password_plana, u.password_hash);
END;
$$;

-- ============================================================================
-- 7. PROCEDIMIENTOS ALMACENADOS CON BLOQUES EXCEPTION (8 SPs)
-- ============================================================================

-- 7.1 Crear pedido de prenda física (precio leído y bloqueado desde BD)
CREATE OR REPLACE PROCEDURE sp_crear_pedido_prenda(
    p_id_usuario INT,
    p_id_prenda INT,
    p_talla VARCHAR,
    p_cantidad INT,
    p_comprobante_referencia VARCHAR DEFAULT NULL
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_precio_base NUMERIC(10,2);
    v_disponible  BOOLEAN;
    v_subtotal    NUMERIC(10,2);
    v_id_pedido   INT;
BEGIN
    IF p_cantidad IS NULL OR p_cantidad <= 0 THEN
        RAISE EXCEPTION 'La cantidad solicitada debe ser mayor a 0.';
    END IF;

    SELECT precio_base, disponible
    INTO v_precio_base, v_disponible
    FROM prendas
    WHERE id_prenda = p_id_prenda
    FOR SHARE;

    IF NOT FOUND OR NOT v_disponible THEN
        RAISE EXCEPTION 'La prenda seleccionada (%) no existe o no está disponible.', p_id_prenda;
    END IF;

    v_subtotal := ROUND(v_precio_base * p_cantidad, 2);

    INSERT INTO pedidos (
        id_usuario, total, estado_pago, estado_produccion, comprobante_referencia
    )
    VALUES (
        p_id_usuario, v_subtotal, 'PENDIENTE', 'EN_COLA', p_comprobante_referencia
    )
    RETURNING id_pedido INTO v_id_pedido;

    INSERT INTO detalle_pedidos (
        id_pedido, id_prenda, id_brief, talla, cantidad, precio_unitario, subtotal
    )
    VALUES (
        v_id_pedido, p_id_prenda, NULL, UPPER(TRIM(COALESCE(p_talla, 'L'))),
        p_cantidad, v_precio_base, v_subtotal
    );

EXCEPTION
    WHEN foreign_key_violation THEN
        RAISE EXCEPTION 'Error de integridad referencial: el usuario (%) o la prenda (%) no existe.', p_id_usuario, p_id_prenda;
    WHEN check_violation THEN
        RAISE EXCEPTION 'Error de validación: la cantidad o el monto calculado violan las reglas de negocio.';
    WHEN not_null_violation THEN
        RAISE EXCEPTION 'Faltan datos obligatorios para registrar el pedido.';
    WHEN OTHERS THEN
        RAISE EXCEPTION 'Error controlado en sp_crear_pedido_prenda: %', SQLERRM;
END;
$$;

-- 7.2 Solicitar Brief Técnico de Diseño (Negocio 1)
CREATE OR REPLACE PROCEDURE sp_solicitar_brief(
    p_id_usuario INT,
    p_id_artista INT,
    p_descripcion_cliente TEXT,
    p_precio_servicio NUMERIC(10,2),
    INOUT p_id_brief_creado INT DEFAULT NULL,
    INOUT p_id_pedido_creado INT DEFAULT NULL
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_artista_activo BOOLEAN;
BEGIN
    IF LENGTH(TRIM(COALESCE(p_descripcion_cliente, ''))) < 15 THEN
        RAISE EXCEPTION 'La descripción del concepto debe tener al menos 15 caracteres.';
    END IF;

    SELECT activo INTO v_artista_activo
    FROM artistas_generos
    WHERE id_artista = p_id_artista;

    IF NOT FOUND OR NOT v_artista_activo THEN
        RAISE EXCEPTION 'El artista o concepto seleccionado (%) no está disponible.', p_id_artista;
    END IF;

    INSERT INTO briefs_solicitados (
        id_usuario, id_artista, descripcion_cliente, especificaciones_json, estado_brief
    )
    VALUES (
        p_id_usuario, p_id_artista, TRIM(p_descripcion_cliente), NULL, 'PENDIENTE_PAGO'
    )
    RETURNING id_brief INTO p_id_brief_creado;

    INSERT INTO pedidos (id_usuario, total, estado_pago, estado_produccion)
    VALUES (p_id_usuario, p_precio_servicio, 'PENDIENTE', 'EN_COLA')
    RETURNING id_pedido INTO p_id_pedido_creado;

    INSERT INTO detalle_pedidos (
        id_pedido, id_prenda, id_brief, talla, cantidad, precio_unitario, subtotal
    )
    VALUES (
        p_id_pedido_creado, NULL, p_id_brief_creado, 'DIGITAL', 1, p_precio_servicio, p_precio_servicio
    );

EXCEPTION
    WHEN foreign_key_violation THEN
        RAISE EXCEPTION 'Error de integridad referencial: el usuario (%) o artista (%) no existe.', p_id_usuario, p_id_artista;
    WHEN check_violation THEN
        RAISE EXCEPTION 'Error de validación: el monto (%) o estado del brief viola las reglas de negocio.', p_precio_servicio;
    WHEN not_null_violation THEN
        RAISE EXCEPTION 'Error de datos obligatorios: faltan campos requeridos para registrar el brief.';
    WHEN OTHERS THEN
        RAISE EXCEPTION 'Error controlado en sp_solicitar_brief: %', SQLERRM;
END;
$$;

-- 7.3 Guardar y liberar Brief generado (Candado anti-fraude con FOR UPDATE)
CREATE OR REPLACE PROCEDURE sp_guardar_brief_generado(
    p_id_brief INT,
    p_especificaciones_json JSONB
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_id_pedido   INT;
    v_estado_pago VARCHAR(20);
BEGIN
    SELECT p.id_pedido, p.estado_pago
    INTO v_id_pedido, v_estado_pago
    FROM pedidos p
    JOIN detalle_pedidos dp ON p.id_pedido = dp.id_pedido
    WHERE dp.id_brief = p_id_brief
    FOR UPDATE OF p;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'No existe una orden comercial vinculada al brief %.', p_id_brief;
    END IF;

    IF v_estado_pago <> 'VERIFICADO' THEN
        RAISE EXCEPTION 'ACCESO DENEGADO: El pedido % aún tiene estado de pago %. No se puede liberar el brief.', v_id_pedido, v_estado_pago;
    END IF;

    UPDATE briefs_solicitados
    SET especificaciones_json = p_especificaciones_json,
        estado_brief = 'COMPLETADO'
    WHERE id_brief = p_id_brief;

    UPDATE pedidos
    SET estado_produccion = 'LISTO_ENTREGA'
    WHERE id_pedido = v_id_pedido;

EXCEPTION
    WHEN invalid_text_representation THEN
        RAISE EXCEPTION 'El formato JSONB proporcionado para el brief % es inválido.', p_id_brief;
    WHEN lock_not_available THEN
        RAISE EXCEPTION 'El pedido asociado al brief % está siendo procesado por otra transacción. Intente nuevamente.', p_id_brief;
    WHEN OTHERS THEN
        RAISE EXCEPTION 'Error controlado en sp_guardar_brief_generado: %', SQLERRM;
END;
$$;

-- 7.4 Confirmar asignación logística (Módulo IO A12 con bloqueo FOR UPDATE)
CREATE OR REPLACE PROCEDURE sp_confirmar_asignacion_reparto(
    p_id_pedido INT,
    p_id_repartidor INT,
    p_distancia_km NUMERIC(10,2),
    p_tiempo_min NUMERIC(10,2),
    p_costo_bob NUMERIC(10,2),
    p_metodo VARCHAR DEFAULT 'HUNGARO_OSRM'
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_disponible  BOOLEAN;
    v_estado_pago VARCHAR(20);
    v_estado_prod VARCHAR(20);
BEGIN
    SELECT disponible INTO v_disponible
    FROM repartidores
    WHERE id_repartidor = p_id_repartidor
    FOR UPDATE;

    IF NOT FOUND OR NOT v_disponible THEN
        RAISE EXCEPTION 'El repartidor % no existe o ya no está disponible.', p_id_repartidor;
    END IF;

    SELECT estado_pago, estado_produccion INTO v_estado_pago, v_estado_prod
    FROM pedidos
    WHERE id_pedido = p_id_pedido
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'El pedido % no existe.', p_id_pedido;
    END IF;

    IF v_estado_pago <> 'VERIFICADO' OR v_estado_prod <> 'LISTO_ENTREGA' THEN
        RAISE EXCEPTION 'El pedido % debe estar VERIFICADO y LISTO_ENTREGA antes de despacharlo.', p_id_pedido;
    END IF;

    INSERT INTO asignaciones_entrega (
        id_pedido, id_repartidor, distancia_km,
        tiempo_estimado_min, costo_estimado_bob, metodo_calculo
    )
    VALUES (
        p_id_pedido, p_id_repartidor, p_distancia_km,
        p_tiempo_min, p_costo_bob, p_metodo
    );

    UPDATE repartidores SET disponible = FALSE WHERE id_repartidor = p_id_repartidor;
    UPDATE pedidos SET estado_produccion = 'ENTREGADO' WHERE id_pedido = p_id_pedido;

EXCEPTION
    WHEN unique_violation THEN
        RAISE EXCEPTION 'El pedido % ya cuenta con una asignación de reparto registrada.', p_id_pedido;
    WHEN check_violation THEN
        RAISE EXCEPTION 'Los valores de distancia, tiempo o costo no pueden ser negativos.';
    WHEN OTHERS THEN
        RAISE EXCEPTION 'Error controlado en sp_confirmar_asignacion_reparto: %', SQLERRM;
END;
$$;

-- 7.5 Actualizar estado de pago (dispara automáticamente trg_auditoria_pedidos_pago)
CREATE OR REPLACE PROCEDURE sp_actualizar_estado_pago(
    p_id_pedido INT,
    p_nuevo_estado VARCHAR(20)
)
LANGUAGE plpgsql
AS $$
BEGIN
    UPDATE pedidos
    SET estado_pago = UPPER(TRIM(p_nuevo_estado))
    WHERE id_pedido = p_id_pedido;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'No se encontró ningún pedido con ID %.', p_id_pedido;
    END IF;

EXCEPTION
    WHEN check_violation THEN
        RAISE EXCEPTION 'Estado de pago inválido ("%"). Solo se permiten: PENDIENTE, VERIFICADO o RECHAZADO.', p_nuevo_estado;
    WHEN OTHERS THEN
        RAISE EXCEPTION 'Error controlado al actualizar estado de pago: %', SQLERRM;
END;
$$;

-- 7.6 Crear nueva prenda en el catálogo (CREATE del Catálogo)
CREATE OR REPLACE PROCEDURE sp_crear_prenda(
    p_id_artista INT,
    p_nombre_prenda VARCHAR,
    p_tipo_prenda VARCHAR,
    p_precio_base NUMERIC(10,2),
    p_tiempo_estimado_dias INT,
    p_imagen_url VARCHAR DEFAULT NULL,
    INOUT p_id_prenda_creada INT DEFAULT NULL
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_artista_activo BOOLEAN;
BEGIN
    IF LENGTH(TRIM(COALESCE(p_nombre_prenda, ''))) < 3 THEN
        RAISE EXCEPTION 'El nombre de la prenda debe tener al menos 3 caracteres.';
    END IF;

    IF p_precio_base IS NULL OR p_precio_base <= 0 THEN
        RAISE EXCEPTION 'El precio base debe ser mayor a 0 Bs.';
    END IF;

    IF p_tiempo_estimado_dias IS NULL OR p_tiempo_estimado_dias <= 0 THEN
        RAISE EXCEPTION 'El tiempo estimado de confección debe ser mayor a 0 días.';
    END IF;

    SELECT activo INTO v_artista_activo
    FROM artistas_generos
    WHERE id_artista = p_id_artista;

    IF NOT FOUND OR NOT v_artista_activo THEN
        RAISE EXCEPTION 'El artista seleccionado no existe o no está activo.';
    END IF;

    INSERT INTO prendas (
        id_artista, nombre_prenda, tipo_prenda,
        precio_base, tiempo_estimado_dias, disponible, imagen_url
    )
    VALUES (
        p_id_artista, TRIM(p_nombre_prenda), UPPER(TRIM(p_tipo_prenda)),
        p_precio_base, p_tiempo_estimado_dias, TRUE, p_imagen_url
    )
    RETURNING id_prenda INTO p_id_prenda_creada;

EXCEPTION
    WHEN foreign_key_violation THEN
        RAISE EXCEPTION 'El artista seleccionado no es válido.';
    WHEN check_violation THEN
        RAISE EXCEPTION 'Alguno de los valores de la prenda no cumple las reglas del catálogo.';
    WHEN not_null_violation THEN
        RAISE EXCEPTION 'Faltan campos obligatorios para registrar la prenda.';
    WHEN OTHERS THEN
        RAISE EXCEPTION 'No se pudo registrar la prenda: %', SQLERRM;
END;
$$;

-- 7.7 Actualizar o asignar imagen a una prenda existente
CREATE OR REPLACE PROCEDURE sp_actualizar_imagen_prenda(
    p_id_prenda INT,
    p_imagen_url VARCHAR
)
LANGUAGE plpgsql
AS $$
BEGIN
    UPDATE prendas
    SET imagen_url = p_imagen_url
    WHERE id_prenda = p_id_prenda;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'No se encontró la prenda #% en el catálogo.', p_id_prenda;
    END IF;

EXCEPTION
    WHEN OTHERS THEN
        RAISE EXCEPTION 'No se pudo actualizar la imagen: %', SQLERRM;
END;
$$;

-- 7.8 Eliminar prenda (eliminación física o baja lógica automática por excepción FK)
CREATE OR REPLACE PROCEDURE sp_eliminar_prenda(
    p_id_prenda INT,
    INOUT p_mensaje_resultado TEXT DEFAULT NULL
)
LANGUAGE plpgsql
AS $$
DECLARE
    v_nombre VARCHAR(100);
BEGIN
    SELECT nombre_prenda INTO v_nombre
    FROM prendas
    WHERE id_prenda = p_id_prenda
    FOR UPDATE;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'La prenda con ID % no existe en el catálogo.', p_id_prenda;
    END IF;

    BEGIN
        DELETE FROM prenda_tecnicas WHERE id_prenda = p_id_prenda;
        DELETE FROM prendas WHERE id_prenda = p_id_prenda;
        p_mensaje_resultado := FORMAT('Prenda "%s" (#%s) eliminada físicamente del catálogo.', v_nombre, p_id_prenda);
    EXCEPTION
        WHEN foreign_key_violation THEN
            UPDATE prendas SET disponible = FALSE WHERE id_prenda = p_id_prenda;
            p_mensaje_resultado := FORMAT(
                'La prenda "%s" (#%s) tiene pedidos históricos: se aplicó baja lógica (disponible = FALSE) mediante manejo de excepción FK.',
                v_nombre, p_id_prenda
            );
    END;

EXCEPTION
    WHEN OTHERS THEN
        RAISE EXCEPTION 'Error controlado al eliminar prenda: %', SQLERRM;
END;
$$;

-- ============================================================================
-- 8. SEGURIDAD RBAC Y USUARIO DEDICADO DE CONEXIÓN
-- ============================================================================

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rol_consulta') THEN
        CREATE ROLE rol_consulta NOLOGIN;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'rol_administrativo') THEN
        CREATE ROLE rol_administrativo NOLOGIN;
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'usr_admin_merchart') THEN
        -- Cambiar la contraseña en producción antes de desplegar
        CREATE USER usr_admin_merchart WITH PASSWORD 'CAMBIAR_CLAVE_SEGURA_2026'
            NOSUPERUSER NOCREATEDB NOCREATEROLE;
    END IF;
END;
$$;

GRANT rol_administrativo TO usr_admin_merchart;
GRANT USAGE ON SCHEMA public TO rol_consulta, rol_administrativo;

-- Permisos de solo lectura para rol_consulta
GRANT SELECT ON vista_catalogo_publico, vista_pedidos_para_reparto TO rol_consulta;

-- Permisos operativos estrictos para rol_administrativo (principio de mínimo privilegio)
GRANT SELECT, INSERT, UPDATE ON
    usuarios,
    artistas_generos,
    briefs_solicitados,
    prendas,
    tecnicas_confeccion,
    prenda_tecnicas,
    pedidos,
    detalle_pedidos,
    repartidores
TO rol_administrativo;

-- Bitácora y asignaciones: inmutables (sin UPDATE ni DELETE)
GRANT SELECT, INSERT ON auditoria_pedidos, asignaciones_entrega TO rol_administrativo;
REVOKE DELETE, UPDATE ON auditoria_pedidos FROM rol_administrativo;
REVOKE DELETE ON pedidos, detalle_pedidos FROM rol_administrativo;

-- DELETE permitido únicamente en prendas y prenda_tecnicas (para sp_eliminar_prenda)
GRANT DELETE ON prendas, prenda_tecnicas TO rol_administrativo;

-- Permisos sobre vistas, secuencias, funciones y procedimientos
GRANT SELECT ON vista_catalogo_publico, vista_reporte_pedidos, vista_pedidos_para_reparto TO rol_administrativo;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO rol_administrativo;

GRANT EXECUTE ON FUNCTION fn_registrar_usuario(VARCHAR, VARCHAR, VARCHAR, TEXT, VARCHAR) TO rol_administrativo;
GRANT EXECUTE ON FUNCTION fn_autenticar_usuario(VARCHAR, TEXT) TO rol_administrativo;
GRANT EXECUTE ON PROCEDURE sp_crear_pedido_prenda(INT, INT, VARCHAR, INT, VARCHAR) TO rol_administrativo;
GRANT EXECUTE ON PROCEDURE sp_solicitar_brief(INT, INT, TEXT, NUMERIC, INT, INT) TO rol_administrativo;
GRANT EXECUTE ON PROCEDURE sp_guardar_brief_generado(INT, JSONB) TO rol_administrativo;
GRANT EXECUTE ON PROCEDURE sp_confirmar_asignacion_reparto(INT, INT, NUMERIC, NUMERIC, NUMERIC, VARCHAR) TO rol_administrativo;
GRANT EXECUTE ON PROCEDURE sp_actualizar_estado_pago(INT, VARCHAR) TO rol_administrativo;
GRANT EXECUTE ON PROCEDURE sp_crear_prenda(INT, VARCHAR, VARCHAR, NUMERIC, INT, VARCHAR, INT) TO rol_administrativo;
GRANT EXECUTE ON PROCEDURE sp_actualizar_imagen_prenda(INT, VARCHAR) TO rol_administrativo;
GRANT EXECUTE ON PROCEDURE sp_eliminar_prenda(INT, TEXT) TO rol_administrativo;

-- ============================================================================
-- 9. DATOS SEMILLA (ENTORNO DE DEMOSTRACIÓN — SANTA CRUZ DE LA SIERRA)
-- ============================================================================

-- 9.1 Usuarios iniciales (claves encriptadas automáticamente vía pgcrypto)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM usuarios WHERE email = 'admin@merchart.bo') THEN
        PERFORM fn_registrar_usuario('Jared Admin', 'admin@merchart.bo', '73633488', 'AdminMerch2026!', 'ADMINISTRADOR');
    END IF;

    IF NOT EXISTS (SELECT 1 FROM usuarios WHERE email = 'carlos@cliente.bo') THEN
        PERFORM fn_registrar_usuario('Carlos Mendoza', 'carlos@cliente.bo', '75012345', 'Cliente2026!', 'CLIENTE');
    END IF;
END;
$$;

-- 9.2 Artistas / Estéticas
INSERT INTO artistas_generos (nombre_artista, genero_categoria, descripcion, activo)
VALUES
    ('Álvaro Díaz', 'Urbano / Alternativo', 'Estética Sayonara y Omakase con tipografía japonesa y streetwear oversized.', TRUE),
    ('Bad Bunny', 'Urbano / Trap Latino', 'Gráficos conceptuales vibrantes y siluetas streetwear.', TRUE),
    ('Cultura Anime / Cyberpunk', 'Anime & Streetwear', 'Estampados de alto contraste inspirados en estética cyberpunk y manga.', TRUE)
ON CONFLICT (nombre_artista) DO NOTHING;

-- 9.3 Técnicas de confección
INSERT INTO tecnicas_confeccion (nombre_tecnica, costo_adicional, descripcion_tecnica)
VALUES
    ('Serigrafía Alta Densidad', 25.00, 'Tinta plastisol de relieve con acabado duradero.'),
    ('Bordado Computarizado', 30.00, 'Bordado de precisión en pecho o mangas.'),
    ('DTF Textil Premium', 20.00, 'Transferencia digital full color de alta fidelidad.')
ON CONFLICT (nombre_tecnica) DO NOTHING;

-- 9.4 Catálogo inicial de prendas (solo si la tabla está vacía)
DO $$
DECLARE
    v_id_alvaro INT;
    v_id_prenda INT;
BEGIN
    SELECT id_artista INTO v_id_alvaro FROM artistas_generos WHERE nombre_artista = 'Álvaro Díaz';

    IF NOT EXISTS (SELECT 1 FROM prendas) AND v_id_alvaro IS NOT NULL THEN
        INSERT INTO prendas (id_artista, nombre_prenda, tipo_prenda, precio_base, tiempo_estimado_dias, disponible, imagen_url)
        VALUES
            (v_id_alvaro, 'Hoodie Oversized Sayonara', 'HOODIE', 220.00, 7, TRUE, NULL),
            (v_id_alvaro, 'Chaqueta Bomber Omakase', 'CHAQUETA', 200.00, 5, TRUE, NULL),
            (v_id_alvaro, 'Filipina Omakase', 'CONFECCION_ESPECIAL', 250.00, 7, TRUE, NULL),
            (v_id_alvaro, 'Omakase Gorra', 'GORRA', 50.00, 2, TRUE, NULL);

        SELECT id_prenda INTO v_id_prenda FROM prendas WHERE nombre_prenda = 'Hoodie Oversized Sayonara' LIMIT 1;
        IF v_id_prenda IS NOT NULL THEN
            INSERT INTO prenda_tecnicas (id_prenda, id_tecnica, observaciones)
            SELECT v_id_prenda, id_tecnica, 'Aplicar tinta blanca de alta densidad en espalda.'
            FROM tecnicas_confeccion
            WHERE nombre_tecnica = 'Serigrafía Alta Densidad'
            ON CONFLICT DO NOTHING;
        END IF;
    END IF;
END;
$$;

-- 9.5 Flota de repartidores en Santa Cruz de la Sierra (Módulo IO A12)
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM repartidores) THEN
        INSERT INTO repartidores (nombre_completo, telefono, vehiculo, costo_por_km, tarifa_base_bob, latitud_actual, longitud_actual, disponible)
        VALUES
            ('Mateo Rojas (Moto Norte)', '70111111', 'MOTO', 2.50, 8.00, -17.752000, -63.178000, TRUE),
            ('Lucas Paredes (Moto Centro)', '70222222', 'MOTO', 2.20, 7.00, -17.783300, -63.182100, TRUE),
            ('Sofía Justiniano (Moto Oeste)', '70333333', 'MOTO', 2.40, 8.00, -17.768500, -63.204000, TRUE),
            ('Diego Vaca (Moto Sur-Este)', '70444444', 'MOTO', 2.30, 7.50, -17.798000, -63.165000, TRUE);
    END IF;
END;
$$;

-- 9.6 Pedidos semilla verificados y listos para reparto (escenario 4x4 Santa Cruz)
DO $$
DECLARE
    v_id_cliente INT;
    v_id_prenda  INT;
    v_pid        INT;
BEGIN
    SELECT id_usuario INTO v_id_cliente FROM usuarios WHERE email = 'carlos@cliente.bo';
    SELECT id_prenda  INTO v_id_prenda  FROM prendas  WHERE nombre_prenda = 'Hoodie Oversized Sayonara' LIMIT 1;

    IF NOT EXISTS (SELECT 1 FROM pedidos) AND v_id_cliente IS NOT NULL AND v_id_prenda IS NOT NULL THEN
        -- Pedido 1: Zona Universidad NUR
        INSERT INTO pedidos (id_usuario, total, estado_pago, estado_produccion, comprobante_referencia, direccion_entrega, latitud, longitud)
        VALUES (v_id_cliente, 220.00, 'VERIFICADO', 'LISTO_ENTREGA', 'QR-SEED-01', 'Zona Universidad NUR - Av. Cristo Redentor', -17.767500, -63.178800)
        RETURNING id_pedido INTO v_pid;
        INSERT INTO detalle_pedidos (id_pedido, id_prenda, id_brief, talla, cantidad, precio_unitario, subtotal)
        VALUES (v_pid, v_id_prenda, NULL, 'L', 1, 220.00, 220.00);

        -- Pedido 2: Zona Ventura Mall
        INSERT INTO pedidos (id_usuario, total, estado_pago, estado_produccion, comprobante_referencia, direccion_entrega, latitud, longitud)
        VALUES (v_id_cliente, 220.00, 'VERIFICADO', 'LISTO_ENTREGA', 'QR-SEED-02', 'Zona Ventura Mall Norte - Equipetrol', -17.755600, -63.198400)
        RETURNING id_pedido INTO v_pid;
        INSERT INTO detalle_pedidos (id_pedido, id_prenda, id_brief, talla, cantidad, precio_unitario, subtotal)
        VALUES (v_pid, v_id_prenda, NULL, 'M', 1, 220.00, 220.00);

        -- Pedido 3: Zona Plaza 24 de Septiembre
        INSERT INTO pedidos (id_usuario, total, estado_pago, estado_produccion, comprobante_referencia, direccion_entrega, latitud, longitud)
        VALUES (v_id_cliente, 440.00, 'VERIFICADO', 'LISTO_ENTREGA', 'QR-SEED-03', 'Zona Plaza 24 de Septiembre - Centro', -17.783400, -63.182100)
        RETURNING id_pedido INTO v_pid;
        INSERT INTO detalle_pedidos (id_pedido, id_prenda, id_brief, talla, cantidad, precio_unitario, subtotal)
        VALUES (v_pid, v_id_prenda, NULL, 'XL', 2, 220.00, 440.00);

        -- Pedido 4: Zona Parque Urbano Central
        INSERT INTO pedidos (id_usuario, total, estado_pago, estado_produccion, comprobante_referencia, direccion_entrega, latitud, longitud)
        VALUES (v_id_cliente, 220.00, 'VERIFICADO', 'LISTO_ENTREGA', 'QR-SEED-04', 'Zona Parque Urbano Central - 2do Anillo', -17.791200, -63.173200)
        RETURNING id_pedido INTO v_pid;
        INSERT INTO detalle_pedidos (id_pedido, id_prenda, id_brief, talla, cantidad, precio_unitario, subtotal)
        VALUES (v_pid, v_id_prenda, NULL, 'S', 1, 220.00, 220.00);
    END IF;
END;
$$;

-- ============================================================================
-- FIN DEL SCRIPT UNIFICADO MERCHART
-- ============================================================================
