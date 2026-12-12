import hashlib
import hmac
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import SecretStr

from app.services import mercadopago_service as modulo
from app.services.mercadopago_errores import (
    MercadoPagoApiError,
    MercadoPagoConfirmacionInvalida,
    MercadoPagoFirmaInvalida,
)


class FakeCipher:
    def cifrar(self, texto: str) -> str:
        return f"cifrado:{texto}"

    def descifrar(self, valor: str) -> str:
        return valor.removeprefix("cifrado:")


class FakeClient:
    def __init__(
        self,
        pago: dict[str, Any] | None = None,
        pagos: list[dict[str, Any]] | None = None,
    ) -> None:
        self.pago = pago or _pago()
        self.pagos = pagos
        self.preferencias: list[dict[str, Any]] = []
        self.consultas: list[str] = []

    def url_autorizacion(self, state: str) -> str:
        return f"https://auth.mercadopago.com.ar/authorization?state={state}"

    def intercambiar_codigo(self, code: str, state: str) -> dict[str, Any]:
        return {
            "access_token": "APP_USR-access",
            "refresh_token": "TG-refresh",
            "user_id": 999,
            "expires_in": 3600,
            "live_mode": False,
        }

    def renovar_token(self, refresh_token: str) -> dict[str, Any]:
        return {
            "access_token": "APP_USR-nuevo",
            "refresh_token": refresh_token,
            "expires_in": 3600,
        }

    def crear_preferencia(
        self, access_token: str, preferencia: dict[str, Any]
    ) -> dict[str, Any]:
        assert access_token == "APP_USR-access"
        self.preferencias.append(preferencia)
        return {
            "id": "PREF-123",
            "sandbox_init_point": "https://sandbox.mercadopago.com.ar/checkout/123",
        }

    def obtener_pago(self, access_token: str, id_pago: str) -> dict[str, Any]:
        self.consultas.append(id_pago)
        return self.pago

    def buscar_pagos(
        self, access_token: str, external_reference: str
    ) -> list[dict[str, Any]]:
        if self.pagos is not None:
            return self.pagos
        return [self.pago]


_CAMPOS_CHECKOUT = {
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


class FakeRepo:
    def __init__(self) -> None:
        self.checkout: dict[str, Any] | None = None
        self.notificaciones: list[dict[str, Any]] = []
        self.notificaciones_registradas: list[dict[str, Any]] = []
        self.finalizadas: list[tuple[int, str, str | None]] = []
        self.reprogramadas: list[tuple[int, str | None]] = []
        self.actualizaciones: list[dict[str, Any]] = []
        self.intentos: list[tuple[int, str]] = []
        self.consultas_conciliacion: list[dict[str, Any]] = []
        self.proximo_id = 7
        self.conexion = {
            "id_empresa": "EMP-0001",
            "access_token": "cifrado:APP_USR-access",
            "refresh_token": "cifrado:TG-refresh",
            "user_id": "999",
            "expira_en": datetime.now(timezone.utc) + timedelta(days=30),
            "live_mode": False,
        }

    @property
    def conn(self) -> object:
        return object()

    def transaction(self) -> Any:
        return nullcontext()

    def obtener_conexion(self, id_empresa: str | None = None) -> dict[str, Any]:
        return self.conexion

    def listar_conexiones(self) -> list[dict[str, Any]]:
        return [self.conexion]

    def listar_conexiones_por_vencer(self, dias: int) -> list[dict[str, Any]]:
        return []

    def guardar_conexion(self, datos: dict[str, Any]) -> dict[str, Any]:
        self.conexion = {**self.conexion, **datos}
        return self.conexion

    def actualizar_token(
        self, id_empresa: str, **cambios: Any
    ) -> None:
        self.conexion.update(cambios)

    def medio_pago_id(self, id_empresa: str) -> str:
        return "MPG-0001"

    def proximo_id_checkout(self) -> int:
        return self.proximo_id

    def crear_checkout(self, datos: dict[str, Any]) -> dict[str, Any]:
        self.checkout = {
            "estado": "pendiente",
            "ultimo_estado_mp": None,
            "id_mp_pago": None,
            "preference_id": None,
            "checkout_url": "",
            "error": None,
            "creado_en": datetime.now(timezone.utc),
            **datos,
        }
        return dict(self.checkout)

    def obtener_checkout_activo(
        self, id_comprobante_venta: str, id_empresa: str
    ) -> dict[str, Any] | None:
        if self.checkout and self.checkout.get("estado") not in (
            "conciliado",
            "anulado",
        ):
            return dict(self.checkout)
        return None

    def obtener_checkout(
        self, id_checkout: int, id_empresa: str | None = None
    ) -> dict[str, Any] | None:
        return dict(self.checkout) if self.checkout else None

    def obtener_checkout_por_referencia(
        self, external_reference: str, id_empresa: str
    ) -> dict[str, Any] | None:
        if (
            self.checkout
            and self.checkout.get("external_reference") == external_reference
        ):
            return dict(self.checkout)
        return None

    def listar_checkouts_a_conciliar(
        self,
        dias: int,
        limite: int = 50,
        *,
        minutos_reintento: float = 0,
        id_empresa: str | None = None,
    ) -> list[dict[str, Any]]:
        self.consultas_conciliacion.append(
            {
                "dias": dias,
                "limite": limite,
                "minutos_reintento": minutos_reintento,
                "id_empresa": id_empresa,
            }
        )
        return [dict(self.checkout)] if self.checkout else []

    def marcar_intento(self, id_checkout: int, id_empresa: str) -> None:
        self.intentos.append((id_checkout, id_empresa))

    def actualizar_checkout(
        self, id_checkout: int, id_empresa: str, cambios: dict[str, Any]
    ) -> None:
        aceptados = {
            clave: valor
            for clave, valor in cambios.items()
            if clave in _CAMPOS_CHECKOUT
        }
        self.actualizaciones.append(dict(aceptados))
        if self.checkout:
            self.checkout.update(aceptados)

    def registrar_notificacion(self, datos: dict[str, Any]) -> int:
        self.notificaciones_registradas.append(dict(datos))
        return 1

    def reclamar_notificaciones(
        self, limite: int, stale_minutes: float, retry_minutes: float
    ) -> list[dict[str, Any]]:
        self.reclamo = (limite, stale_minutes, retry_minutes)
        return self.notificaciones

    def reprogramar_notificacion(
        self, id_notificacion: int, error: str | None = None
    ) -> None:
        self.reprogramadas.append((id_notificacion, error))
        for notificacion in self.notificaciones:
            if notificacion["id_notificacion"] == id_notificacion:
                notificacion["estado"] = "pendiente"

    def finalizar_notificacion(
        self, id_notificacion: int, estado: str, error: str | None = None
    ) -> None:
        self.finalizadas.append((id_notificacion, estado, error))


class FakeComprobantes:
    saldo = Decimal("100.00")

    def obtener(self, id_comprobante: str, bloquear: bool = False) -> dict[str, Any]:
        return {
            "id_comprobante_venta": id_comprobante,
            "numero_comprobante": "00000001",
            "cliente_email": "cliente@example.com",
            "cliente_nombre": "Cliente",
            "cliente_apellido": "Prueba",
            "estado_pago": "emitida",
            "saldo_pendiente": type(self).saldo,
            "monto": type(self).saldo,
            "id_pedido_cliente": "PV-0001",
        }

    def obtener_pedido(self, id_pedido: str) -> dict[str, Any]:
        return {"estado_envio": "enviado"}


class FakePagos:
    def __init__(self) -> None:
        self.existentes: set[str] = set()

    def existe_mp_pago(self, id_mp_pago: str) -> bool:
        return id_mp_pago in self.existentes


class FakePagoService:
    def __init__(self) -> None:
        self.registros: list[dict[str, Any]] = []

    def registrar(
        self, id_comprobante: str, datos: Any, **cambios: Any
    ) -> dict[str, Any]:
        registro = {
            "id_comprobante": id_comprobante,
            "id_medio_pago": datos.id_medio_pago,
            "monto": datos.monto,
            "referencia": datos.referencia,
            **cambios,
        }
        self.registros.append(registro)
        return registro


def _settings(webhook_secret: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        mp_client_id="APP_ID",
        mp_client_secret=SecretStr("APP_SECRET"),
        mp_webhook_secret=(
            SecretStr(webhook_secret) if webhook_secret is not None else None
        ),
        mp_token_encryption_key=None,
        mp_redirect_uri="https://app.example.com/api/v1/auth/mercadopago/callback",
        mp_notification_url="https://app.example.com/api/v1/webhooks/mercadopago",
        mp_back_url="https://app.example.com/payments/mercadopago/resultado",
        mp_env="test",
        mp_site_id="MLA",
        mp_moneda="ARS",
        mp_reconciliar_dias=7,
        mp_reintento_minutos=5,
        mp_notificacion_stale_minutes=10,
        mp_notificacion_reintento_minutos=1,
        mp_notificacion_max_intentos=5,
        mp_worker_interval_seconds=30,
        jwt_secret_key=SecretStr("secreto-de-prueba-jwt-0123456789abcdef"),
    )


def _pago() -> dict[str, Any]:
    return {
        "id": 123456,
        "external_reference": "GC-EMP-0001-FV-0001-7",
        "transaction_amount": 100,
        "currency_id": "ARS",
        "collector_id": 999,
        "live_mode": False,
        "status": "approved",
    }


def _checkout() -> dict[str, Any]:
    return {
        "id_checkout": 7,
        "id_empresa": "EMP-0001",
        "id_comprobante_venta": "FV-0001",
        "id_medio_pago": "MPG-0001",
        "external_reference": "GC-EMP-0001-FV-0001-7",
        "monto": Decimal("100.00"),
        "moneda": "ARS",
        "estado": "pendiente",
        "checkout_url": "https://sandbox.mercadopago.com.ar/checkout/123",
        "ultimo_estado_mp": None,
    }


def _servicio(
    monkeypatch: pytest.MonkeyPatch,
    repo: FakeRepo,
    client: FakeClient,
    settings: SimpleNamespace | None = None,
) -> tuple[modulo.MercadoPagoService, FakePagoService]:
    pagos = FakePagos()
    pago_service = FakePagoService()
    monkeypatch.setattr(
        modulo,
        "ComprobanteRepository",
        lambda conn, empresa: FakeComprobantes(),
    )
    monkeypatch.setattr(modulo, "PagoRepository", lambda conn, empresa: pagos)
    monkeypatch.setattr(
        modulo, "PagoService", lambda comprobantes, pagos: pago_service
    )
    servicio = modulo.MercadoPagoService(
        repo, client=client, cipher=FakeCipher(), settings=settings or _settings()
    )
    return servicio, pago_service


def test_crear_checkout_es_idempotente_y_cobra_al_vendedor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = FakeRepo()
    client = FakeClient()
    servicio, _ = _servicio(monkeypatch, repo, client)

    checkout = servicio.crear_checkout("FV-0001", "EMP-0001")
    repetido = servicio.crear_checkout("FV-0001", "EMP-0001")

    assert checkout["id_checkout"] == 7
    assert checkout["external_reference"] == "GC-EMP-0001-FV-0001-7"
    assert checkout["checkout_url"].startswith("https://sandbox.")
    assert repetido["id_checkout"] == 7
    assert len(client.preferencias) == 1
    preferencia = client.preferencias[0]
    assert preferencia["marketplace_fee"] == 0
    assert preferencia["external_reference"] == checkout["external_reference"]
    assert preferencia["items"][0]["unit_price"] == 100.0


def test_conciliacion_registra_un_solo_cobro(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = FakeRepo()
    repo.checkout = _checkout()
    servicio, pago_service = _servicio(monkeypatch, repo, FakeClient())

    primero = servicio.conciliar(7, "EMP-0001")
    segundo = servicio.conciliar(7, "EMP-0001")

    assert primero["estado"] == "conciliado"
    assert segundo["estado"] == "conciliado"
    assert repo.checkout["id_mp_pago"] == "123456"
    assert len(pago_service.registros) == 1
    registro = pago_service.registros[0]
    assert registro["id_comprobante"] == "FV-0001"
    assert registro["id_medio_pago"] == "MPG-0001"
    assert registro["monto"] == Decimal("100.00")
    assert registro["id_mp_pago"] == "123456"
    assert registro["origen"] == "mercadopago"


def test_pago_que_no_coincide_no_se_acredita(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = FakeRepo()
    repo.checkout = _checkout()
    client = FakeClient({**_pago(), "transaction_amount": 50})
    servicio, pago_service = _servicio(monkeypatch, repo, client)

    with pytest.raises(MercadoPagoConfirmacionInvalida):
        servicio._aplicar_pago(repo.checkout, client.pago, repo.conexion)

    assert pago_service.registros == []
    assert repo.checkout["estado"] == "pendiente"


def test_webhook_valida_firma_y_procesa_notificacion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secreto = "secreto-webhook"
    repo = FakeRepo()
    repo.checkout = _checkout()
    servicio, _ = _servicio(
        monkeypatch, repo, FakeClient(), _settings(secreto)
    )

    request_id = "req-123"
    payment_id = "123456"
    ts = "1700000000"
    canonico = f"id:{payment_id};request-id:{request_id};ts:{ts};"
    firma = hmac.new(secreto.encode(), canonico.encode(), hashlib.sha256).hexdigest()

    id_notificacion = servicio.registrar_notificacion(
        {"type": "payment", "data": {"id": payment_id}},
        x_signature=f"ts={ts},v1={firma}",
        x_request_id=request_id,
    )
    assert id_notificacion == 1
    assert repo.notificaciones_registradas[0]["firma_valida"] is True

    with pytest.raises(MercadoPagoFirmaInvalida):
        servicio.registrar_notificacion(
            {"type": "payment", "data": {"id": payment_id}},
            x_signature=f"ts={ts},v1={'0' * 64}",
            x_request_id=request_id,
        )

    aplicados: list[tuple[dict, dict, dict]] = []
    monkeypatch.setattr(
        servicio,
        "_aplicar_pago",
        lambda checkout, pago, conexion: aplicados.append(
            (checkout, pago, conexion)
        ),
    )
    repo.notificaciones = [
        {
            "id_notificacion": 1,
            "payment_id": payment_id,
            "estado": "procesando",
        }
    ]

    assert servicio.procesar_notificaciones() == 1
    assert len(aplicados) == 1
    assert aplicados[0][0]["external_reference"] == _checkout()[
        "external_reference"
    ]
    assert repo.finalizadas == [(1, "procesado", None)]


def _notificacion(intentos: int = 1) -> dict[str, Any]:
    return {
        "id_notificacion": 9,
        "payment_id": "123456",
        "estado": "procesando",
        "intentos": intentos,
    }


def test_conciliar_sin_pago_devuelve_pendiente(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = FakeRepo()
    repo.checkout = _checkout()
    servicio, pago_service = _servicio(monkeypatch, repo, FakeClient(pagos=[]))

    resultado = servicio.conciliar(7, "EMP-0001")

    assert resultado["estado"] == "pendiente"
    assert pago_service.registros == []


def test_conciliar_prioriza_un_pago_aprobado(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = FakeRepo()
    repo.checkout = _checkout()
    rechazado = {**_pago(), "id": 222, "status": "rejected"}
    aprobado = {**_pago(), "id": 333, "status": "approved"}
    cliente = FakeClient(pagos=[rechazado, aprobado])
    servicio, pago_service = _servicio(monkeypatch, repo, cliente)

    resultado = servicio.conciliar(7, "EMP-0001")

    assert resultado["estado"] == "conciliado"
    assert repo.checkout["id_mp_pago"] == "333"
    assert len(pago_service.registros) == 1


def test_reintento_de_checkouts_usa_cooldown_y_rechazados(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = FakeRepo()
    repo.checkout = {**_checkout(), "estado": "rechazado"}
    servicio, _ = _servicio(monkeypatch, repo, FakeClient())

    conciliados = servicio.procesar_checkouts_pendientes()

    assert conciliados == 1
    assert repo.consultas_conciliacion[0]["minutos_reintento"] == 5
    assert repo.intentos == [(7, "EMP-0001")]
    assert repo.checkout["estado"] == "conciliado"


def test_checkout_con_saldo_distinto_se_anula_y_se_reemplaza(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = FakeRepo()
    repo.checkout = _checkout()
    cliente = FakeClient()
    monkeypatch.setattr(FakeComprobantes, "saldo", Decimal("80.00"))
    servicio, _ = _servicio(monkeypatch, repo, cliente)

    checkout = servicio.crear_checkout("FV-0001", "EMP-0001")

    assert repo.actualizaciones[0]["estado"] == "anulado"
    assert checkout["estado"] == "pendiente"
    assert checkout["monto"] == Decimal("80.00")
    assert checkout["external_reference"] == "GC-EMP-0001-FV-0001-7"
    assert cliente.preferencias[0]["items"][0]["unit_price"] == 80.0


def test_notificacion_transitoria_se_reprograma(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = FakeRepo()
    repo.notificaciones = [_notificacion()]
    cliente = FakeClient()

    def falla(access_token: str, id_pago: str) -> dict[str, Any]:
        raise MercadoPagoApiError("timeout")

    monkeypatch.setattr(cliente, "obtener_pago", falla)
    servicio, _ = _servicio(monkeypatch, repo, cliente)

    servicio.procesar_notificaciones()

    assert repo.reprogramadas == [(9, "timeout")]
    assert repo.finalizadas == []


def test_notificacion_transitoria_agota_los_intentos(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = FakeRepo()
    repo.notificaciones = [_notificacion(intentos=5)]
    cliente = FakeClient()

    def falla(access_token: str, id_pago: str) -> dict[str, Any]:
        raise MercadoPagoApiError("timeout")

    monkeypatch.setattr(cliente, "obtener_pago", falla)
    servicio, _ = _servicio(monkeypatch, repo, cliente)

    servicio.procesar_notificaciones()

    assert repo.reprogramadas == []
    assert repo.finalizadas == [(9, "fallido", "timeout")]


def test_notificacion_sin_checkout_es_terminal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = FakeRepo()
    repo.checkout = _checkout()
    repo.notificaciones = [_notificacion()]
    cliente = FakeClient({**_pago(), "external_reference": "GC-OTRA"})
    servicio, _ = _servicio(monkeypatch, repo, cliente)

    servicio.procesar_notificaciones()

    assert repo.finalizadas == [
        (9, "fallido", "El pago no corresponde a un checkout local")
    ]


def test_callback_guarda_la_conexion_con_user_id_numerico(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """MercadoPago devuelve user_id numerico; la conexion debe guardarse."""
    repo = FakeRepo()
    repo.conexion = {}
    servicio, _ = _servicio(monkeypatch, repo, FakeClient())
    state = servicio.conectar("EMP-0001", "EMP-0001").split("state=")[-1]

    conectado, motivo = servicio.callback("TG-code", state)

    assert (conectado, motivo) == (True, "conectado")
    assert repo.conexion["user_id"] == "999"
    assert isinstance(repo.conexion["user_id"], str)
    assert repo.conexion["live_mode"] is False
    assert repo.conexion["access_token"] == "cifrado:APP_USR-access"


def test_callback_rechaza_respuesta_sin_access_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class ClienteSinAccessToken(FakeClient):
        def intercambiar_codigo(self, code: str, state: str) -> dict[str, Any]:
            return {"refresh_token": "TG-refresh", "user_id": 999}

    repo = FakeRepo()
    repo.conexion = {}
    servicio, _ = _servicio(monkeypatch, repo, ClienteSinAccessToken())
    state = servicio.conectar("EMP-0001", "EMP-0001").split("state=")[-1]

    assert servicio.callback("TG-code", state) == (False, "respuesta_invalida")
    assert repo.conexion == {}


def test_callback_tolera_respuesta_sin_refresh_token(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class ClienteSinRefresh(FakeClient):
        def intercambiar_codigo(self, code: str, state: str) -> dict[str, Any]:
            return {
                "access_token": "APP_USR-access",
                "user_id": 999,
                "live_mode": False,
            }

    repo = FakeRepo()
    repo.conexion = {}
    servicio, _ = _servicio(monkeypatch, repo, ClienteSinRefresh())
    state = servicio.conectar("EMP-0001", "EMP-0001").split("state=")[-1]

    assert servicio.callback("TG-code", state) == (True, "conectado")
    assert repo.conexion["refresh_token"] == "cifrado:"