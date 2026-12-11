"""Acceso a las tablas de la integración con MercadoPago, por empresa."""

from datetime import datetime, timedelta, timezone
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row

MpRow = dict[str, Any]

_CAMPOS_CHECKOUT = frozenset(
    {
        "external_reference",
        "preference_id",
        "checkout_url",
        "estado",
        "ultimo_estado_mp",
        "id_mp_pago",
        "monto",
        "ultimo_intento_en",
        "error",
    }
)


class MercadoPagoRepository:
    def __init__(
        self,
        conn: Connection[dict[str, Any]],
        id_empresa: str | None = None,
    ) -> None:
        self._conn = conn
        self._id_empresa = id_empresa

    @property
    def conn(self) -> Connection[dict[str, Any]]:
        return self._conn

    def transaction(self) -> Any:
        return self._conn.transaction()

    def commit(self) -> None:
        self._conn.commit()

    def _empresa(self, id_empresa: str | None) -> str | None:
        return id_empresa if id_empresa is not None else self._id_empresa

    def obtener_conexion(self, id_empresa: str | None = None) -> MpRow | None:
        empresa = self._empresa(id_empresa)
        if empresa is None:
            return None
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                "SELECT * FROM mp_conexion WHERE id_empresa = %s", (empresa,)
            )
            return cur.fetchone()

    def listar_conexiones(self) -> list[MpRow]:
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute("SELECT * FROM mp_conexion")
            return cur.fetchall()

    def listar_conexiones_por_vencer(self, dias: int) -> list[MpRow]:
        limite = datetime.now(timezone.utc) + timedelta(days=dias)
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT * FROM mp_conexion
                WHERE expira_en IS NULL OR expira_en <= %s
                ORDER BY expira_en NULLS FIRST
                """,
                (limite,),
            )
            return cur.fetchall()

    def guardar_conexion(self, datos: dict[str, Any]) -> MpRow:
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                INSERT INTO mp_conexion (
                    id_empresa, access_token, refresh_token, user_id,
                    public_key, live_mode, scope, expira_en,
                    conectado_en, actualizado_en
                ) VALUES (
                    %(id_empresa)s, %(access_token)s, %(refresh_token)s,
                    %(user_id)s, %(public_key)s, %(live_mode)s, %(scope)s,
                    %(expira_en)s, now(), now()
                )
                ON CONFLICT (id_empresa) DO UPDATE SET
                    access_token = EXCLUDED.access_token,
                    refresh_token = EXCLUDED.refresh_token,
                    user_id = EXCLUDED.user_id,
                    public_key = EXCLUDED.public_key,
                    live_mode = EXCLUDED.live_mode,
                    scope = EXCLUDED.scope,
                    expira_en = EXCLUDED.expira_en,
                    actualizado_en = now()
                RETURNING *
                """,
                datos,
            )
            fila = cur.fetchone()
            assert fila is not None
            return fila

    def actualizar_token(
        self,
        id_empresa: str,
        *,
        access_token: str,
        refresh_token: str,
        expira_en: datetime | None,
        scope: str = "",
    ) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE mp_conexion
                SET access_token = %s, refresh_token = %s, expira_en = %s,
                    scope = CASE WHEN %s = '' THEN scope ELSE %s END,
                    actualizado_en = now()
                WHERE id_empresa = %s
                """,
                (
                    access_token,
                    refresh_token,
                    expira_en,
                    scope,
                    scope,
                    id_empresa,
                ),
            )

    def medio_pago_id(self, id_empresa: str) -> str | None:
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT id_medio_pago FROM medio_pago
                WHERE id_empresa = %s AND lower(medio_pago) = 'mercadopago'
                LIMIT 1
                """,
                (id_empresa,),
            )
            fila = cur.fetchone()
            return str(fila["id_medio_pago"]) if fila else None

    def crear_checkout(self, datos: dict[str, Any]) -> MpRow:
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                INSERT INTO mp_checkout (
                    id_checkout, id_empresa, id_comprobante_venta,
                    id_medio_pago, monto, moneda, external_reference,
                    checkout_url, ultimo_intento_en
                ) VALUES (
                    %(id_checkout)s, %(id_empresa)s, %(id_comprobante_venta)s,
                    %(id_medio_pago)s, %(monto)s, %(moneda)s,
                    %(external_reference)s, '', now()
                )
                RETURNING *
                """,
                datos,
            )
            fila = cur.fetchone()
            assert fila is not None
            return fila

    def proximo_id_checkout(self) -> int:
        """Reserva el id antes del INSERT para conocer la referencia externa."""
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT nextval(
                    pg_get_serial_sequence('mp_checkout', 'id_checkout')
                ) AS id_checkout
                """
            )
            fila = cur.fetchone()
            assert fila is not None
            return int(fila["id_checkout"])

    def obtener_checkout(
        self, id_checkout: int, id_empresa: str | None = None
    ) -> MpRow | None:
        empresa = self._empresa(id_empresa)
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT mc.*, cv.numero_comprobante, cv.punto_venta,
                       cv.cliente_nombre, cv.cliente_apellido
                FROM mp_checkout mc
                JOIN comprobante_venta cv
                  ON cv.id_comprobante_venta = mc.id_comprobante_venta
                WHERE mc.id_checkout = %s
                  AND (%s::text IS NULL OR mc.id_empresa = %s)
                """,
                (id_checkout, empresa, empresa),
            )
            return cur.fetchone()

    def obtener_checkout_por_referencia(
        self, external_reference: str, id_empresa: str
    ) -> MpRow | None:
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT * FROM mp_checkout
                WHERE external_reference = %s AND id_empresa = %s
                """,
                (external_reference, id_empresa),
            )
            return cur.fetchone()

    def obtener_checkout_activo(
        self, id_comprobante_venta: str, id_empresa: str
    ) -> MpRow | None:
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT * FROM mp_checkout
                WHERE id_comprobante_venta = %s
                  AND id_empresa = %s
                  AND estado IN ('pendiente', 'rechazado', 'fallido')
                ORDER BY creado_en DESC, id_checkout DESC
                LIMIT 1
                """,
                (id_comprobante_venta, id_empresa),
            )
            return cur.fetchone()

    def listar_checkouts_a_conciliar(
        self,
        dias: int,
        limite: int = 50,
        *,
        minutos_reintento: float = 0,
        id_empresa: str | None = None,
    ) -> list[MpRow]:
        desde = datetime.now(timezone.utc) - timedelta(days=dias)
        empresa = self._empresa(id_empresa)
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                SELECT mc.*, cv.numero_comprobante, cv.punto_venta,
                       cv.cliente_nombre, cv.cliente_apellido
                FROM mp_checkout mc
                JOIN comprobante_venta cv
                  ON cv.id_comprobante_venta = mc.id_comprobante_venta
                WHERE mc.estado IN ('pendiente', 'rechazado', 'fallido')
                  AND mc.creado_en >= %s
                  AND (
                      mc.ultimo_intento_en IS NULL
                      OR mc.ultimo_intento_en
                         < now() - (%s * interval '1 minute')
                  )
                  AND (%s::text IS NULL OR mc.id_empresa = %s)
                ORDER BY mc.creado_en
                LIMIT %s
                """,
                (desde, minutos_reintento, empresa, empresa, limite),
            )
            return cur.fetchall()

    def marcar_intento(self, id_checkout: int, id_empresa: str) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE mp_checkout
                SET ultimo_intento_en = now(), actualizado_en = now()
                WHERE id_checkout = %s AND id_empresa = %s
                """,
                (id_checkout, id_empresa),
            )

    def actualizar_checkout(
        self,
        id_checkout: int,
        id_empresa: str,
        cambios: dict[str, Any],
    ) -> None:
        claves = [clave for clave in cambios if clave in _CAMPOS_CHECKOUT]
        if not claves:
            return
        asignaciones = ", ".join(f"{clave} = %s" for clave in claves)
        valores = [cambios[clave] for clave in claves]
        with self._conn.cursor() as cur:
            cur.execute(
                f"""
                UPDATE mp_checkout
                SET {asignaciones}, actualizado_en = now()
                WHERE id_checkout = %s AND id_empresa = %s
                """,
                (*valores, id_checkout, id_empresa),
            )

    def registrar_notificacion(self, datos: dict[str, Any]) -> int | None:
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                INSERT INTO mp_notificacion (
                    topic, payment_id, request_id, firma_valida, payload
                ) VALUES (
                    %(topic)s, %(payment_id)s, %(request_id)s,
                    %(firma_valida)s, %(payload)s::jsonb
                )
                ON CONFLICT (topic, payment_id, request_id) DO NOTHING
                RETURNING id_notificacion
                """,
                datos,
            )
            fila = cur.fetchone()
            return int(fila["id_notificacion"]) if fila else None

    def reclamar_notificaciones(
        self,
        limite: int,
        stale_minutes: float,
        retry_minutes: float,
    ) -> list[MpRow]:
        with self._conn.cursor(row_factory=dict_row) as cur:
            cur.execute(
                """
                UPDATE mp_notificacion n
                SET estado = 'procesando', intentos = n.intentos + 1,
                    reclamado_en = now()
                WHERE n.id_notificacion IN (
                    SELECT id_notificacion FROM mp_notificacion
                    WHERE (estado = 'pendiente'
                           AND (reclamado_en IS NULL
                                OR reclamado_en
                                   < now() - (%s * interval '1 minute')))
                       OR (estado = 'procesando'
                           AND reclamado_en
                               < now() - (%s * interval '1 minute'))
                    ORDER BY creado_en
                    LIMIT %s
                    FOR UPDATE SKIP LOCKED
                )
                RETURNING *
                """,
                (retry_minutes, stale_minutes, limite),
            )
            return cur.fetchall()

    def reprogramar_notificacion(
        self, id_notificacion: int, error: str | None = None
    ) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE mp_notificacion
                SET estado = 'pendiente', error = %s, reclamado_en = now(),
                    procesado_en = NULL
                WHERE id_notificacion = %s AND estado = 'procesando'
                """,
                (error, id_notificacion),
            )

    def finalizar_notificacion(
        self, id_notificacion: int, estado: str, error: str | None = None
    ) -> None:
        with self._conn.cursor() as cur:
            cur.execute(
                """
                UPDATE mp_notificacion
                SET estado = %s, error = %s, procesado_en = now()
                WHERE id_notificacion = %s
                """,
                (estado, error, id_notificacion),
            )
