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
    MercadoPagoConfirmacionInvalida,
    MercadoPagoFirmaInvalida,
)


class FakeCipher:
    def cifrar(self, texto: str) -> str:
        return f"cifrado:{texto}"

    def descifrar(self, valor: str) -> str:
        return valor.removeprefix("cifrado:")


class FakeClient:
    def __init__(self, pago: dict[str, Any] | None = None) -> None:
        self.pago = pago or _pago()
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
        return [self.pago]


class FakeRepo:
    def __init__(self) -> None:
        self.checkout: dict[str, Any] | None = None
        self.notificaciones: list[dict[str, Any]] = []
        self.notificaciones_registradas: list[dict[str, Any]] = []
        self.finalizadas: list[tuple[int, str, str | None]] = []
        self.actualizaciones: list[dict[str, Any]] = []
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

    def crear_checkout(self, datos: dict[str, Any]) -> dict[str, Any]:
        self.checkout = {
            "id_checkout": 7,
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
        if self.checkout and self.checkout.get("checkout_url"):
            return dict(self.checkout)
        return None

    def obtener_checkout(
        self, id_checkout: int, id_empresa: str | None = None
    ) -> dict[str, Any] | None:
        return dict(self.checkout) if self.checkout else None

    def obtener_checkout_por_referencia(
        self, external_reference: str, id_empresa: str
    ) -> dict[str, Any] | None:
        return dict(self.checkout) if self.checkout else None

    def listar_checkouts_pendientes(
        self, dias: int, limite: int = 50, id_empresa: str | None = None
    ) -> list[dict[str, Any]]:
        return [dict(self.checkout)] if self.checkout else []

    def actualizar_checkout(
        self, id_checkout: int, id_empresa: str, cambios: dict[str, Any]
    ) -> None:
        self.actualizaciones.append(dict(cambios))
        if self.checkout:
            self.checkout.update(cambios)

    def registrar_notificacion(self, datos: dict[str, Any]) -> int:
        self.notificaciones_registradas.append(dict(datos))
        return 1

    def reclamar_notificaciones(
        self, limite: int, stale_minutes: float
    ) -> list[dict[str, Any]]:
        return self.notificaciones

    def finalizar_notificacion(
        self, id_notificacion: int, estado: str, error: str | None = None
    ) -> None:
        self.finalizadas.append((id_notificacion, estado, error))


class FakeComprobantes:
    def obtener(self, id_comprobante: str, bloquear: bool = False) -> dict[str, Any]:
        return {
            "id_comprobante_venta": id_comprobante,
            "numero_comprobante": "00000001",
            "cliente_email": "cliente@example.com",
            "cliente_nombre": "Cliente",
            "cliente_apellido": "Prueba",
            "estado_pago": "emitida",
            "saldo_pendiente": Decimal("100.00"),
            "monto": Decimal("100.00"),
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
        mp_notificacion_stale_minutes=10,
        mp_worker_interval_seconds=30,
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
