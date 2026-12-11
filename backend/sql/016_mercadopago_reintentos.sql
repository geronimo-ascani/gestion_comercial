BEGIN;

-- Un comprobante puede tener a lo sumo un checkout activo. Los checkouts
-- rechazados o fallidos se reutilizan para reintentar el cobro (o se anulan si
-- el saldo cambió), de modo que nunca existan dos preferencias pagables para el
-- mismo comprobante: eso podría cobrar dos veces al cliente.
ALTER TABLE mp_checkout
    ADD COLUMN IF NOT EXISTS ultimo_intento_en TIMESTAMPTZ;

UPDATE mp_checkout
SET ultimo_intento_en = COALESCE(actualizado_en, creado_en)
WHERE ultimo_intento_en IS NULL;

-- Antes de crear el índice único parcial se resuelven posibles duplicados
-- históricos: se conserva el checkout activo más reciente de cada comprobante.
WITH duplicados AS (
    SELECT id_checkout,
           row_number() OVER (
               PARTITION BY id_empresa, id_comprobante_venta
               ORDER BY creado_en DESC, id_checkout DESC
           ) AS orden
    FROM mp_checkout
    WHERE estado IN ('pendiente', 'rechazado', 'fallido')
)
UPDATE mp_checkout mc
SET estado = 'anulado',
    error = COALESCE(
        mc.error,
        'Checkout reemplazado por otro más reciente'
    ),
    actualizado_en = now()
FROM duplicados d
WHERE mc.id_checkout = d.id_checkout
  AND d.orden > 1;

ALTER TABLE mp_checkout
    DROP CONSTRAINT IF EXISTS mp_checkout_estado_check;

ALTER TABLE mp_checkout
    ADD CONSTRAINT mp_checkout_estado_check
    CHECK (
        estado IN (
            'pendiente', 'conciliado', 'rechazado', 'fallido', 'anulado'
        )
    );

CREATE UNIQUE INDEX IF NOT EXISTS ux_mp_checkout_activo
    ON mp_checkout (id_empresa, id_comprobante_venta)
    WHERE estado IN ('pendiente', 'rechazado', 'fallido');

-- Las notificaciones pendientes con reintento programado usan `reclamado_en`
-- como marca de próximo intento; el índice ya existente sigue sirviendo.
COMMIT;
