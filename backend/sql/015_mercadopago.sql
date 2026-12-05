BEGIN;

-- Checkout Pro por empresa. Las credenciales de la aplicación son globales;
-- los tokens OAuth del vendedor se cifran en `mp_conexion` y nunca se exponen
-- por API. Un checkout no modifica el comprobante ni el saldo hasta que el
-- pago de MercadoPago se concilia exactamente con su referencia externa.

ALTER TABLE pago
    ADD COLUMN IF NOT EXISTS id_mp_pago VARCHAR(40),
    ADD COLUMN IF NOT EXISTS origen VARCHAR(16) NOT NULL DEFAULT 'manual';

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'ck_pago_origen'
    ) THEN
        ALTER TABLE pago
            ADD CONSTRAINT ck_pago_origen
            CHECK (origen IN ('manual', 'mercadopago'));
    END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS ux_pago_id_mp
    ON pago (id_mp_pago)
    WHERE id_mp_pago IS NOT NULL;

CREATE TABLE IF NOT EXISTS mp_conexion (
    id_empresa VARCHAR(20) PRIMARY KEY
        REFERENCES empresa (id_empresa) ON DELETE CASCADE,
    access_token TEXT NOT NULL,
    refresh_token TEXT NOT NULL,
    user_id VARCHAR(40) NOT NULL,
    public_key TEXT NOT NULL DEFAULT '',
    live_mode BOOLEAN NOT NULL DEFAULT FALSE,
    scope TEXT NOT NULL DEFAULT '',
    expira_en TIMESTAMPTZ,
    conectado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS mp_checkout (
    id_checkout BIGSERIAL PRIMARY KEY,
    id_empresa VARCHAR(20) NOT NULL
        REFERENCES empresa (id_empresa) ON DELETE RESTRICT,
    id_comprobante_venta VARCHAR(20) NOT NULL
        REFERENCES comprobante_venta (id_comprobante_venta) ON DELETE RESTRICT,
    id_medio_pago VARCHAR(20) NOT NULL
        REFERENCES medio_pago (id_medio_pago) ON DELETE RESTRICT,
    monto NUMERIC(14, 2) NOT NULL CHECK (monto > 0),
    moneda VARCHAR(3) NOT NULL,
    external_reference VARCHAR(80) NOT NULL UNIQUE,
    preference_id VARCHAR(80),
    checkout_url TEXT NOT NULL DEFAULT '',
    estado VARCHAR(20) NOT NULL DEFAULT 'pendiente'
        CHECK (estado IN ('pendiente', 'conciliado', 'rechazado', 'fallido')),
    ultimo_estado_mp VARCHAR(30),
    id_mp_pago VARCHAR(40),
    error TEXT,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    actualizado_en TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_mp_checkout_empresa_estado
    ON mp_checkout (id_empresa, estado, creado_en DESC);

CREATE TABLE IF NOT EXISTS mp_notificacion (
    id_notificacion BIGSERIAL PRIMARY KEY,
    topic VARCHAR(30) NOT NULL,
    payment_id VARCHAR(40) NOT NULL,
    request_id VARCHAR(80) NOT NULL DEFAULT '',
    firma_valida BOOLEAN NOT NULL DEFAULT FALSE,
    estado VARCHAR(20) NOT NULL DEFAULT 'pendiente'
        CHECK (estado IN ('pendiente', 'procesando', 'procesado', 'fallido')),
    intentos INTEGER NOT NULL DEFAULT 0,
    error TEXT,
    payload JSONB NOT NULL DEFAULT '{}'::jsonb,
    creado_en TIMESTAMPTZ NOT NULL DEFAULT now(),
    reclamado_en TIMESTAMPTZ,
    procesado_en TIMESTAMPTZ,
    CONSTRAINT uq_mp_notificacion UNIQUE (topic, payment_id, request_id)
);

CREATE INDEX IF NOT EXISTS ix_mp_notificacion_pendiente
    ON mp_notificacion (estado, creado_en)
    WHERE estado IN ('pendiente', 'procesando');

-- Las empresas creadas antes de la migración 006 pueden no tener el medio.
INSERT INTO medio_pago (id_empresa, medio_pago, tipo_cobro)
SELECT e.id_empresa, 'MercadoPago', 'billetera'
FROM empresa e
ON CONFLICT DO NOTHING;

COMMIT;
