import hashlib
import hmac
from decimal import Decimal

import pytest

from app.services.mercadopago_calculos import (
    construir_preferencia,
    pago_aprobado,
    pago_coincide,
    pago_rechazado,
    referencia_externa,
    validar_firma_mp,
)


def test_preferencia_cobra_el_total_y_no_cobra_comision() -> None:
    preferencia = construir_preferencia(
        titulo="Comprobante 0001-00000001",
        monto=Decimal("123.45"),
        moneda="ARS",
        external_reference="GC-EMP-0001-FV-0001-1",
        payer_email="cliente@example.com",
        back_url="https://app.example.com/pagos/mercadopago/resultado?checkout=1",
        notification_url="https://api.example.com/api/v1/webhooks/mercadopago",
    )

    item = preferencia["items"][0]
    assert item["unit_price"] == 123.45
    assert preferencia["marketplace_fee"] == 0
    assert preferencia["external_reference"] == "GC-EMP-0001-FV-0001-1"
    assert preferencia["binary_mode"] is True
    assert preferencia["payer"] == {"email": "cliente@example.com"}
    assert preferencia["back_urls"]["success"].startswith("https://app.example.com")
    assert preferencia["notification_url"].endswith("/webhooks/mercadopago")


def test_referencia_externa_es_determinista_y_identifica_el_checkout() -> None:
    primera = referencia_externa("EMP-0001", "FV-0001", 1)
    segunda = referencia_externa("EMP-0001", "FV-0001", 2)

    assert primera == "GC-EMP-0001-FV-0001-1"
    assert primera != segunda
    assert (
        referencia_externa("EMP/0001", "FV 0001", "1")
        == "GC-EMP0001-FV0001-1"
    )


def test_firma_hmac_valida_y_rechaza_cualquier_cambio() -> None:
    secreto = "secreto-webhook"
    request_id = "req-123"
    data_id = "123456"
    ts = "1700000000"
    canonico = f"id:{data_id};request-id:{request_id};ts:{ts};"
    firma = hmac.new(
        secreto.encode(), canonico.encode(), hashlib.sha256
    ).hexdigest()
    cabecera = f"ts={ts},v1={firma}"

    assert validar_firma_mp(
        secreto=secreto,
        cabecera=cabecera,
        request_id=request_id,
        data_id=data_id,
    )
    assert not validar_firma_mp(
        secreto=secreto,
        cabecera=cabecera,
        request_id="otro-request",
        data_id=data_id,
    )
    assert not validar_firma_mp(
        secreto=secreto, cabecera=None, request_id=request_id, data_id=data_id
    )
    # Sin secreto no se puede validar criptográficamente; el servicio debe
    # consultar el pago y comparar los datos antes de acreditarlo.
    assert validar_firma_mp(
        secreto=None, cabecera=None, request_id=None, data_id=data_id
    )


@pytest.mark.parametrize(
    ("estado", "aprobado", "rechazado"),
    [
        ("approved", True, False),
        ("pending", False, False),
        ("rejected", False, True),
        ("refunded", False, True),
    ],
)
def test_estados_de_pago(estado: str, aprobado: bool, rechazado: bool) -> None:
    pago = {"status": estado}
    assert pago_aprobado(pago) is aprobado
    assert pago_rechazado(pago) is rechazado


def _checkout() -> dict:
    return {
        "external_reference": "GC-EMP-0001-FV-0001-1",
        "monto": Decimal("100.00"),
    }


def _pago() -> dict:
    return {
        "external_reference": "GC-EMP-0001-FV-0001-1",
        "transaction_amount": 100,
        "currency_id": "ARS",
        "collector_id": 999,
        "live_mode": False,
        "status": "approved",
    }


def test_conciliacion_exacta_acepta_pago_coincidente() -> None:
    assert pago_coincide(
        pago=_pago(),
        checkout=_checkout(),
        collector_id="999",
        moneda="ARS",
        es_produccion=False,
    )


@pytest.mark.parametrize(
    ("cambio", "collector", "produccion"),
    [
        ({"external_reference": "otra"}, "999", False),
        ({"transaction_amount": 99.99}, "999", False),
        ({"currency_id": "USD"}, "999", False),
        ({"collector_id": 1000}, "999", False),
        ({"live_mode": True}, "999", False),
        ({}, "1000", False),
        ({}, "999", True),
    ],
)
def test_conciliacion_rechaza_pago_distinto(
    cambio: dict, collector: str, produccion: bool
) -> None:
    pago = {**_pago(), **cambio}
    assert not pago_coincide(
        pago=pago,
        checkout=_checkout(),
        collector_id=collector,
        moneda="ARS",
        es_produccion=produccion,
    )
