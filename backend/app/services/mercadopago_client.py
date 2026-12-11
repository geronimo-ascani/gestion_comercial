"""Cliente HTTP de MercadoPago usando httpx (sin SDK nuevo)."""

from typing import Any

import httpx

from app.core.config import Settings
from app.services.mercadopago_calculos import url_autorizacion
from app.services.mercadopago_errores import (
    MercadoPagoApiError,
    MercadoPagoNoConfigurado,
)

API_BASE = "https://api.mercadopago.com"
TIMEOUT = httpx.Timeout(10.0, connect=5.0)


class MercadoPagoClient:
    def __init__(
        self, settings: Settings, http: httpx.Client | None = None
    ) -> None:
        self._settings = settings
        self._http = http or httpx.Client(base_url=API_BASE, timeout=TIMEOUT)

    def _credenciales(self) -> tuple[str, str]:
        if not self._settings.mp_client_id or self._settings.mp_client_secret is None:
            raise MercadoPagoNoConfigurado(
                "Faltan MP_CLIENT_ID o MP_CLIENT_SECRET"
            )
        return self._settings.mp_client_id, (
            self._settings.mp_client_secret.get_secret_value()
        )

    def url_autorizacion(self, state: str) -> str:
        client_id, _ = self._credenciales()
        if not self._settings.mp_redirect_uri:
            raise MercadoPagoNoConfigurado("Falta MP_REDIRECT_URI")
        return url_autorizacion(
            client_id=client_id,
            site_id=self._settings.mp_site_id,
            redirect_uri=self._settings.mp_redirect_uri,
            state=state,
        )

    def _post_token(self, datos: dict[str, str]) -> dict[str, Any]:
        client_id, client_secret = self._credenciales()
        cuerpo = {
            "client_id": client_id,
            "client_secret": client_secret,
            **datos,
        }
        if self._settings.mp_env == "test":
            cuerpo["test_token"] = "true"
        return self._request("POST", "/oauth/token", data=cuerpo)

    def intercambiar_codigo(
        self, code: str, state: str
    ) -> dict[str, Any]:
        if not self._settings.mp_redirect_uri:
            raise MercadoPagoNoConfigurado("Falta MP_REDIRECT_URI")
        return self._post_token(
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self._settings.mp_redirect_uri,
                "state": state,
            }
        )

    def renovar_token(self, refresh_token: str) -> dict[str, Any]:
        return self._post_token(
            {"grant_type": "refresh_token", "refresh_token": refresh_token}
        )

    def crear_preferencia(
        self, access_token: str, preferencia: dict[str, Any]
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/checkout/preferences",
            json=preferencia,
            access_token=access_token,
        )

    def obtener_pago(
        self, access_token: str, id_pago: str
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/v1/payments/{id_pago}",
            access_token=access_token,
        )

    def buscar_pagos(
        self, access_token: str, external_reference: str
    ) -> list[dict[str, Any]]:
        respuesta = self._request(
            "GET",
            "/v1/payments/search",
            params={
                "external_reference": external_reference,
                "sort": "date_created",
                "criteria": "desc",
                "limit": 10,
            },
            access_token=access_token,
        )
        resultados = respuesta.get("results", [])
        return [item for item in resultados if isinstance(item, dict)]

    def _request(
        self,
        metodo: str,
        ruta: str,
        *,
        access_token: str | None = None,
        **kwargs: Any,
    ) -> dict[str, Any]:
        cabeceras = {"Accept": "application/json"}
        if access_token:
            cabeceras["Authorization"] = f"Bearer {access_token}"
        try:
            respuesta = self._http.request(
                metodo, ruta, headers=cabeceras, **kwargs
            )
        except httpx.HTTPError as exc:
            raise MercadoPagoApiError(
                "No se pudo contactar con MercadoPago"
            ) from exc
        if not respuesta.is_success:
            raise MercadoPagoApiError(
                f"MercadoPago devolvió {respuesta.status_code}",
                status_code=respuesta.status_code,
            )
        try:
            cuerpo = respuesta.json()
        except ValueError as exc:
            raise MercadoPagoApiError(
                "MercadoPago devolvió una respuesta inválida"
            ) from exc
        if not isinstance(cuerpo, dict):
            raise MercadoPagoApiError(
                "MercadoPago devolvió una respuesta inválida"
            )
        return cuerpo
