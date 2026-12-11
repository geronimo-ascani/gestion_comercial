"""Regresiones del repositorio de MercadoPago con cursores `dict_row`."""

from contextlib import nullcontext
from datetime import datetime, timezone
from typing import Any

from app.repositories.mercadopago_repository import MercadoPagoRepository


class FakeCursor:
    def __init__(self, conn: "FakeConn") -> None:
        self._conn = conn
        self._resultado: Any = []

    def __enter__(self) -> "FakeCursor":
        return self

    def __exit__(self, *args: Any) -> None:
        return None

    def execute(self, sql: str, params: Any = None) -> None:
        self._conn.ejecutadas.append((sql, params))
        self._resultado = (
            self._conn.resultados.pop(0) if self._conn.resultados else []
        )

    def fetchone(self) -> dict[str, Any] | None:
        if isinstance(self._resultado, list):
            return self._resultado[0] if self._resultado else None
        return self._resultado

    def fetchall(self) -> list[dict[str, Any]]:
        if isinstance(self._resultado, list):
            return list(self._resultado)
        return [self._resultado] if self._resultado else []


class FakeConn:
    """Conexión con el mismo `row_factory=dict_row` del pool real."""

    row_factory = "dict_row"

    def __init__(self, resultados: list[Any] | None = None) -> None:
        self.resultados = list(resultados or [])
        self.ejecutadas: list[tuple[str, Any]] = []

    def cursor(self, *args: Any, **kwargs: Any) -> FakeCursor:
        return FakeCursor(self)

    def transaction(self) -> Any:
        return nullcontext()


def _repo(resultados: list[Any] | None = None) -> tuple[MercadoPagoRepository, FakeConn]:
    conn = FakeConn(resultados)
    return MercadoPagoRepository(conn), conn


def test_medio_pago_id_lee_la_columna_y_no_el_indice() -> None:
    repo, _ = _repo([{"id_medio_pago": "MPG-0001"}])

    assert repo.medio_pago_id("EMP-0001") == "MPG-0001"


def test_medio_pago_id_sin_fila_devuelve_none() -> None:
    repo, _ = _repo([[]])

    assert repo.medio_pago_id("EMP-0001") is None


def test_registrar_notificacion_lee_la_columna_del_returning() -> None:
    repo, conn = _repo([{"id_notificacion": 12}])

    id_notificacion = repo.registrar_notificacion(
        {
            "topic": "payment",
            "payment_id": "123456",
            "request_id": "req-1",
            "firma_valida": True,
            "payload": "{}",
        }
    )

    assert id_notificacion == 12
    sql, _ = conn.ejecutadas[0]
    assert "RETURNING id_notificacion" in sql


def test_registrar_notificacion_duplicada_devuelve_none() -> None:
    repo, _ = _repo([[]])

    assert (
        repo.registrar_notificacion(
            {
                "topic": "payment",
                "payment_id": "123456",
                "request_id": "req-1",
                "firma_valida": True,
                "payload": "{}",
            }
        )
        is None
    )


def test_external_reference_se_inserta_sin_update_posterior() -> None:
    repo, conn = _repo([{"id_checkout": 3}])

    repo.crear_checkout(
        {
            "id_checkout": 3,
            "id_empresa": "EMP-0001",
            "id_comprobante_venta": "FV-0001",
            "id_medio_pago": "MPG-0001",
            "monto": 100,
            "moneda": "ARS",
            "external_reference": "GC-EMP-0001-FV-0001-3",
        }
    )

    sql, params = conn.ejecutadas[0]
    assert "id_checkout" in sql
    assert params["external_reference"] == "GC-EMP-0001-FV-0001-3"
    assert params["id_checkout"] == 3


def test_proximo_id_checkout_reserva_la_secuencia() -> None:
    repo, conn = _repo([{"id_checkout": 42}])

    assert repo.proximo_id_checkout() == 42
    sql, _ = conn.ejecutadas[0]
    assert "nextval" in sql
    assert "pg_get_serial_sequence('mp_checkout', 'id_checkout')" in sql


def test_actualizar_checkout_acepta_referencia_y_ultimo_intento() -> None:
    repo, conn = _repo([[]])

    repo.actualizar_checkout(
        7,
        "EMP-0001",
        {
            "external_reference": "GC-EMP-0001-FV-0001-7",
            "ultimo_intento_en": datetime.now(timezone.utc),
            "monto": 80,
            "desconocido": "ignorado",
        },
    )

    sql, params = conn.ejecutadas[0]
    assert "external_reference = %s" in sql
    assert "ultimo_intento_en = %s" in sql
    assert "monto = %s" in sql
    assert "desconocido" not in sql
    assert len(params) == 5  # tres campos, id_checkout e id_empresa


def test_listar_checkouts_a_conciliar_incluye_reintento_y_cooldown() -> None:
    repo, conn = _repo([[]])

    repo.listar_checkouts_a_conciliar(7, 10, minutos_reintento=5)

    sql, params = conn.ejecutadas[0]
    assert "estado IN ('pendiente', 'rechazado', 'fallido')" in sql
    assert "ultimo_intento_en" in sql
    assert params[1] == 5
    assert params[4] == 10


def test_reclamar_notificaciones_reintenta_pendientes_con_backoff() -> None:
    repo, conn = _repo([[]])

    repo.reclamar_notificaciones(25, 10, 1)

    sql, params = conn.ejecutadas[0]
    assert "estado = 'pendiente'" in sql
    assert "reclamado_en" in sql
    assert params == (1, 10, 25)


def test_reprogramar_notificacion_vuelve_a_pendiente() -> None:
    repo, conn = _repo([[]])

    repo.reprogramar_notificacion(9, "timeout")

    sql, params = conn.ejecutadas[0]
    assert "estado = 'pendiente'" in sql
    assert "procesado_en = NULL" in sql
    assert params == ("timeout", 9)
