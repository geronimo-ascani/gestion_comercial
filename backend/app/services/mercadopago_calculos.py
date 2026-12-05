"""Cálculos puros de MercadoPago: sin base de datos ni peticiones HTTP."""

import hashlib
import hmac
import re
from collections.abc import Mapping
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any
from urllib.parse import urlencode

CENTAVOS = Decimal("0.01")
ESTADOS_APROBADOS = frozenset({"approved"})
ESTADOS_RECHAZADOS = frozenset(
    {"rejected", "cancelled", "refunded", "charged_back"}
)

_SITIOS = {
    "MLA": "https://auth.mercadopago.com.ar",
    "MLB": "https://auth.mercadopago.com.br",
    "MLC": "https://auth.mercadopago.cl",
    "MLU": "https://auth.mercadopago.com.uy",
}


def dos_decimales(valor: Any) -> Decimal:
    try:
        return Decimal(str(valor)).quantize(CENTAVOS, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"Monto inválido: {valor!r}") from exc


def referencia_externa(
    id_empresa: str, id_comprobante_venta: str, id_checkout: int | str
) -> str:
    segmentos = [
        re.sub(r"[^A-Za-z0-9_-]", "", str(parte))[:24]
        for parte in (id_empresa, id_comprobante_venta, id_checkout)
    ]
    return "GC-" + "-".join(segmentos)


def url_autorizacion(
    *, client_id: str, site_id: str, redirect_uri: str, state: str
) -> str:
    base = _SITIOS.get(site_id.upper(), _SITIOS["MLA"])
    consulta = urlencode(
        {
            "client_id": client_id,
            "response_type": "code",
            "platform_id": "mp",
            "state": state,
            "redirect_uri": redirect_uri,
        }
    )
    return f"{base}/authorization?{consulta}"


def construir_preferencia(
    *,
    titulo: str,
    monto: Decimal | str,
    moneda: str,
    external_reference: str,
    payer_email: str = "",
    payer_nombre: str = "",
    back_url: str = "",
    notification_url: str = "",
) -> dict[str, Any]:
    """Preferencia de Checkout Pro. El cobro va íntegro al vendedor OAuth."""
    payer: dict[str, Any] = {}
    if payer_email:
        payer["email"] = payer_email
    if payer_nombre:
        payer["name"] = payer_nombre

    preferencia: dict[str, Any] = {
        "items": [
            {
                "id": external_reference,
                "title": titulo,
                "quantity": 1,
                "currency_id": moneda,
                "unit_price": float(dos_decimales(monto)),
            }
        ],
        "external_reference": external_reference,
        "marketplace_fee": 0,
        "binary_mode": True,
    }
    if payer:
        preferencia["payer"] = payer
    if back_url:
        preferencia["back_urls"] = {
            "success": back_url,
            "pending": back_url,
            "failure": back_url,
        }
        preferencia["auto_return"] = "approved"
    if notification_url:
        preferencia["notification_url"] = notification_url
    return preferencia


def validar_firma_mp(
    *,
    secreto: str | None,
    cabecera: str | None,
    request_id: str | None,
    data_id: str,
) -> bool:
    """Valida la firma HMAC-SHA256 del webhook de MercadoPago.

    Sin secreto configurado devuelve True: no se puede validar criptográficamente,
    pero el servicio igual consulta el pago a MP y exige coincidencia exacta.
    """
    if not secreto:
        return True
    if not cabecera or not request_id:
        return False

    partes = dict(
        parte.split("=", 1)
        for parte in cabecera.split(",")
        if "=" in parte
    )
    ts = partes.get("ts", "").strip()
    firma = partes.get("v1", "").strip()
    if not ts or not firma:
        return False
    canonico = f"id:{data_id};request-id:{request_id};ts:{ts};"
    esperada = hmac.new(
        secreto.encode("utf-8"), canonico.encode("utf-8"), hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(esperada, firma)


def pago_aprobado(pago: Mapping[str, Any]) -> bool:
    return str(pago.get("status", "")).lower() in ESTADOS_APROBADOS


def pago_rechazado(pago: Mapping[str, Any]) -> bool:
    return str(pago.get("status", "")).lower() in ESTADOS_RECHAZADOS


def pago_coincide(
    *,
    pago: Mapping[str, Any],
    checkout: Mapping[str, Any],
    collector_id: str | None,
    moneda: str,
    es_produccion: bool,
) -> bool:
    """Conciliación estricta: referencia, monto, moneda y cuenta cobradora."""
    if pago.get("external_reference") != checkout["external_reference"]:
        return False
    try:
        monto_pago = dos_decimales(pago.get("transaction_amount"))
        monto_checkout = dos_decimales(checkout["monto"])
    except ValueError:
        return False
    if monto_pago != monto_checkout:
        return False
    if str(pago.get("currency_id", "")).upper() != moneda.upper():
        return False

    collector_pago = pago.get("collector_id")
    if collector_pago is not None and collector_id:
        if str(collector_pago) != str(collector_id):
            return False

    live_mode = pago.get("live_mode")
    if live_mode is not None and bool(live_mode) != es_produccion:
        return False
    return True
