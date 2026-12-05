import base64
from types import SimpleNamespace

from pydantic import SecretStr
import pytest

from app.services.mercadopago_crypto import TokenCipher
from app.services.mercadopago_errores import MercadoPagoNoConfigurado


def _settings(clave: bytes | None) -> SimpleNamespace:
    valor = base64.b64encode(clave).decode() if clave is not None else None
    return SimpleNamespace(
        mp_token_encryption_key=SecretStr(valor) if valor else None
    )


def test_token_cifrado_es_reversible_y_no_repite_cifrado() -> None:
    cifrador = TokenCipher(_settings(b"a" * 32))
    token = "APP_USR-token-oauth"

    primero = cifrador.cifrar(token)
    segundo = cifrador.cifrar(token)

    assert primero != segundo
    assert token not in primero
    assert cifrador.descifrar(primero) == token
    assert cifrador.descifrar(segundo) == token


def test_token_cifrado_rechaza_clave_ausente_o_corta() -> None:
    with pytest.raises(MercadoPagoNoConfigurado):
        TokenCipher(_settings(None))
    with pytest.raises(MercadoPagoNoConfigurado):
        TokenCipher(_settings(b"corta"))


def test_token_cifrado_detecta_cifrado_manipulado() -> None:
    cifrador = TokenCipher(_settings(b"b" * 32))
    cifrado = cifrador.cifrar("token")
    crudo = bytearray(base64.b64decode(cifrado))
    crudo[-1] ^= 1
    manipulado = base64.b64encode(bytes(crudo)).decode()

    with pytest.raises(MercadoPagoNoConfigurado):
        cifrador.descifrar(manipulado)
