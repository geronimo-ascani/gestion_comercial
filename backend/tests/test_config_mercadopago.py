from app.core.config import Settings


def test_secretos_mp_vacios_se_tratan_como_no_configurados() -> None:
    settings = Settings(
        _env_file=None,
        database_url="postgresql://user:pass@localhost:5432/db",
        jwt_secret_key="clave-de-prueba-larga-suficiente-para-jwt",
        mp_client_id="",
        mp_client_secret="",
        mp_webhook_secret="",
        mp_token_encryption_key="",
    )

    assert settings.mp_client_id == ""
    assert settings.mp_client_secret is None
    assert settings.mp_webhook_secret is None
    assert settings.mp_token_encryption_key is None


def test_clave_de_cifrado_mp_debe_ser_base64_de_32_bytes() -> None:
    try:
        Settings(
            _env_file=None,
            database_url="postgresql://user:pass@localhost:5432/db",
            jwt_secret_key="clave-de-prueba-larga-suficiente-para-jwt",
            mp_token_encryption_key="Y29ydGE=",
        )
    except ValueError as exc:
        assert "32 bytes" in str(exc)
    else:
        raise AssertionError("La clave corta debería rechazarse")
