from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.deps import (
    get_mercadopago_service,
    get_mercadopago_service_public,
)
from app.api.v1.routers.auth import get_current_user
from app.api.v1.routers.mercadopago import router
from app.services.mercadopago_errores import (
    MercadoPagoApiError,
    MercadoPagoFirmaInvalida,
    MercadoPagoNoConectado,
    MercadoPagoNoEncontrado,
)


class FakeMercadoPagoService:
    def __init__(self, error: Exception | None = None) -> None:
        self.error: Exception | None = error
        self.conexion = {
            "id_empresa": "EMP-0001",
            "numero_comprobante": None,
            "cliente_nombre": None,
            "cliente_apellido": None,
        }
        self.checkout = {
            "id_checkout": 7,
            "id_comprobante_venta": "FV-0001",
            "numero_comprobante": "00000001",
            "external_reference": "GC-EMP-0001-FV-0001-7",
            "monto": Decimal("100.00"),
            "moneda": "ARS",
            "estado": "pendiente",
            "checkout_url": "https://sandbox.mercadopago.com.ar/checkout/123",
            "preference_id": "PREF-123",
            "ultimo_estado_mp": None,
            "creado_en": datetime(2026, 11, 28, tzinfo=timezone.utc),
        }
        self.notificaciones: list[dict[str, Any]] = []
        self.procesado = {"notificaciones": 1, "conciliadas": 1, "renovadas": 0}

    def estado(self, id_empresa: str) -> dict[str, Any]:
        return {
            "conectada": False,
            "estado": "sin_conectar",
            "user_id": None,
            "live_mode": None,
            "conectado_en": None,
            "expira_en": None,
            "mensaje": None,
        }

    def conectar(self, id_empresa: str, id_empleado: str) -> str:
        if self.error:
            raise self.error
        return "https://auth.mercadopago.com.ar/authorization?state=abc"

    def callback(self, code: str | None, state: str | None) -> tuple[bool, str]:
        return True, "conectado"

    def registrar_notificacion(
        self,
        cuerpo: dict[str, Any],
        *,
        x_signature: str | None,
        x_request_id: str | None,
    ) -> int | None:
        if self.error:
            raise self.error
        self.notificaciones.append(
            {
                "cuerpo": cuerpo,
                "x_signature": x_signature,
                "x_request_id": x_request_id,
            }
        )
        return 1

    def crear_checkout(self, id_comprobante: str, id_empresa: str) -> dict:
        if self.error:
            raise self.error
        return self.checkout

    def obtener_checkout(self, id_checkout: int, id_empresa: str) -> dict:
        if self.error:
            raise self.error
        return self.checkout

    def conciliar(self, id_checkout: int, id_empresa: str) -> dict:
        return {**self.checkout, "estado": "conciliado"}

    def listar_pendientes(self, id_empresa: str) -> list[dict[str, Any]]:
        return [
            {
                **self.conexion,
                "id_checkout": 7,
                "numero_comprobante": "00000001",
                "cliente_nombre": "Cliente",
                "cliente_apellido": "Prueba",
                "monto": Decimal("100.00"),
                "moneda": "ARS",
                "estado": "pendiente",
                "ultimo_estado_mp": None,
                "intentos": 0,
                "creado_en": datetime(2026, 11, 28, tzinfo=timezone.utc),
            }
        ]

    def procesar_notificaciones(self) -> int:
        return self.procesado["notificaciones"]

    def procesar_checkouts_pendientes(self) -> int:
        return self.procesado["conciliadas"]

    def renovar_tokens(self) -> int:
        return self.procesado["renovadas"]


def _client(
    rol: str,
    service: FakeMercadoPagoService | None = None,
    public_service: FakeMercadoPagoService | None = None,
) -> TestClient:
    app = FastAPI()
    app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[get_current_user] = lambda: {
        "id_empleado": "EMP-0001",
        "id_empresa": "EMP-0001",
        "rol": rol,
    }
    app.dependency_overrides[get_mercadopago_service] = (
        lambda: service or FakeMercadoPagoService()
    )
    app.dependency_overrides[get_mercadopago_service_public] = (
        lambda: public_service or FakeMercadoPagoService()
    )
    return TestClient(app)


def test_estado_esta_disponible_para_todos_los_roles() -> None:
    for rol in ("administrador", "ventas", "abastecimiento"):
        with _client(rol) as client:
            response = client.get("/api/v1/mercadopago/estado")
        assert response.status_code == 200
        assert response.json()["estado"] == "sin_conectar"


def test_solo_administrador_puede_conectar() -> None:
    with _client("administrador") as client:
        response = client.post("/api/v1/mercadopago/conectar")
    assert response.status_code == 200
    assert response.json()["url"].startswith("https://auth.mercadopago.com.ar")

    with _client("ventas") as client:
        response = client.post("/api/v1/mercadopago/conectar")
    assert response.status_code == 403


def test_checkouts_estan_disponibles_para_administrador_y_ventas() -> None:
    for rol in ("administrador", "ventas"):
        with _client(rol) as client:
            creado = client.post(
                "/api/v1/mercadopago/checkouts",
                json={"id_comprobante_venta": "FV-0001"},
            )
            leido = client.get("/api/v1/mercadopago/checkouts/7")
            conciliado = client.post(
                "/api/v1/mercadopago/checkouts/7/conciliacion"
            )
        assert creado.status_code == 200
        assert leido.status_code == 200
        assert conciliado.status_code == 200
        assert conciliado.json()["estado"] == "conciliado"

    with _client("abastecimiento") as client:
        response = client.post(
            "/api/v1/mercadopago/checkouts",
            json={"id_comprobante_venta": "FV-0001"},
        )
    assert response.status_code == 403


def test_errores_de_dominio_se_mapean_a_http() -> None:
    service = FakeMercadoPagoService(MercadoPagoNoConectado("Sin conexión"))
    with _client("administrador", service) as client:
        response = client.post(
            "/api/v1/mercadopago/checkouts",
            json={"id_comprobante_venta": "FV-0001"},
        )
    assert response.status_code == 409

    service = FakeMercadoPagoService(MercadoPagoNoEncontrado("FV-0001"))
    with _client("administrador", service) as client:
        response = client.get("/api/v1/mercadopago/checkouts/7")
    assert response.status_code == 404

    service = FakeMercadoPagoService(
        MercadoPagoApiError("Rate limit", status_code=429)
    )
    with _client("administrador", service) as client:
        response = client.post(
            "/api/v1/mercadopago/checkouts",
            json={"id_comprobante_venta": "FV-0001"},
        )
    assert response.status_code == 429

    service = FakeMercadoPagoService(MercadoPagoApiError("Caído"))
    with _client("administrador", service) as client:
        response = client.post(
            "/api/v1/mercadopago/checkouts",
            json={"id_comprobante_venta": "FV-0001"},
        )
    assert response.status_code == 502


def test_webhook_responde_rapido_y_registra_la_notificacion() -> None:
    service = FakeMercadoPagoService()
    with _client("administrador", public_service=service) as client:
        response = client.post(
            "/api/v1/webhooks/mercadopago",
            json={"type": "payment", "data": {"id": "123456"}},
            headers={"x-signature": "ts=1,v1=abc", "x-request-id": "req-1"},
        )

    assert response.status_code == 200
    assert response.json() == {"recibido": True}
    assert service.notificaciones[0]["x_request_id"] == "req-1"
    assert service.notificaciones[0]["cuerpo"]["data"]["id"] == "123456"


def test_webhook_con_firma_invalida_no_revela_error_al_proveedor() -> None:
    service = FakeMercadoPagoService(MercadoPagoFirmaInvalida("Firma inválida"))
    with _client("administrador", public_service=service) as client:
        response = client.post(
            "/api/v1/webhooks/mercadopago",
            json={"type": "payment", "data": {"id": "123456"}},
        )
    assert response.status_code == 200
    assert response.json()["motivo"] == "firma_invalida"


def test_bandeja_y_procesamiento_son_admin_only() -> None:
    with _client("administrador") as client:
        pendientes = client.get("/api/v1/mercadopago/pendientes")
        procesar = client.post("/api/v1/mercadopago/procesar")
    assert pendientes.status_code == 200
    assert pendientes.json()[0]["id_checkout"] == 7
    assert procesar.status_code == 200
    assert procesar.json() == {
        "notificaciones": 1,
        "conciliadas": 1,
        "renovadas": 0,
    }

    with _client("ventas") as client:
        assert client.get("/api/v1/mercadopago/pendientes").status_code == 403
        assert client.post("/api/v1/mercadopago/procesar").status_code == 403


def test_callback_redirige_al_frontend() -> None:
    with _client("administrador") as client:
        response = client.get(
            "/api/v1/auth/mercadopago/callback?code=abc&state=xyz",
            follow_redirects=False,
        )
    assert response.status_code == 303
    assert "/company?mercadopago=conectado" in response.headers["location"]
