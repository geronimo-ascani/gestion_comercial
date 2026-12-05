"""Cifrado de los tokens OAuth de MercadoPago con AES-GCM (RNF-07)."""

import base64
import binascii
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import Settings
from app.services.mercadopago_errores import MercadoPagoNoConfigurado

NONCE_BYTES = 12


class TokenCipher:
    def __init__(self, settings: Settings) -> None:
        secreto = settings.mp_token_encryption_key
        if secreto is None:
            raise MercadoPagoNoConfigurado(
                "Falta MP_TOKEN_ENCRYPTION_KEY para guardar tokens de MercadoPago"
            )
        try:
            clave = base64.b64decode(secreto.get_secret_value(), validate=True)
        except (binascii.Error, ValueError) as exc:
            raise MercadoPagoNoConfigurado(
                "MP_TOKEN_ENCRYPTION_KEY no es un base64 válido"
            ) from exc
        if len(clave) != 32:
            raise MercadoPagoNoConfigurado(
                "MP_TOKEN_ENCRYPTION_KEY debe decodificar 32 bytes"
            )
        self._aes = AESGCM(clave)

    def cifrar(self, texto: str) -> str:
        nonces = os.urandom(NONCE_BYTES)
        cifrado = self._aes.encrypt(nonces, texto.encode("utf-8"), None)
        return base64.b64encode(nonces + cifrado).decode("ascii")

    def descifrar(self, valor: str) -> str:
        try:
            crudo = base64.b64decode(valor, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise MercadoPagoNoConfigurado(
                "El token almacenado de MercadoPago no es válido"
            ) from exc
        if len(crudo) < NONCE_BYTES + 1:
            raise MercadoPagoNoConfigurado(
                "El token almacenado de MercadoPago está corrupto"
            )
        try:
            return self._aes.decrypt(
                crudo[:NONCE_BYTES], crudo[NONCE_BYTES:], None
            ).decode("utf-8")
        except Exception as exc:  # InvalidTag u otros errores de cryptography
            raise MercadoPagoNoConfigurado(
                "No se pudo descifrar el token de MercadoPago"
            ) from exc
