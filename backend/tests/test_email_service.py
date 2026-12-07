from types import SimpleNamespace

import pytest

from app.services import email_service as modulo_email
from app.services.email_service import (
    AdjuntoEmail,
    EmailNoConfigurado,
    EmailService,
    ErrorEnvioEmail,
)


class FakeSMTP:
    instancias: list["FakeSMTP"] = []

    def __init__(self, host: str, port: int, timeout: float | None = None) -> None:
        self.host = host
        self.port = port
        self.timeout = timeout
        self.mensaje = None
        self.starttls_llamadas = 0
        self.credenciales: tuple[str, str] | None = None
        FakeSMTP.instancias.append(self)

    def __enter__(self) -> "FakeSMTP":
        return self

    def __exit__(self, *_args: object) -> bool:
        return False

    def starttls(self) -> None:
        self.starttls_llamadas += 1

    def login(self, usuario: str, contrasena: str) -> None:
        self.credenciales = (usuario, contrasena)

    def send_message(self, mensaje: object) -> None:
        self.mensaje = mensaje


def _settings() -> SimpleNamespace:
    return SimpleNamespace(
        smtp_host="smtp.example.com",
        smtp_port=587,
        smtp_username=None,
        smtp_password=None,
        smtp_sender="noreply@example.com",
        smtp_starttls=True,
        smtp_use_ssl=False,
    )


def test_enviar_incluye_cc_bcc_y_adjunto(monkeypatch) -> None:
    FakeSMTP.instancias.clear()
    monkeypatch.setattr(modulo_email, "SMTP", FakeSMTP)
    servicio = EmailService(settings=_settings())

    servicio.enviar(
        destinatario="destinatario@example.com",
        asunto="Comprobante 0001-00000001",
        cuerpo="Cuerpo en texto",
        cuerpo_html="<p>Cuerpo HTML</p>",
        adjuntos=[AdjuntoEmail(nombre="comprobante.pdf", contenido=b"%PDF-1.4")],
        cc=["cc1@example.com", "cc2@example.com"],
        bcc=["bcc@example.com"],
    )

    smtp = FakeSMTP.instancias[-1]
    assert smtp.host == "smtp.example.com"
    assert smtp.starttls_llamadas == 1
    assert smtp.mensaje["Subject"] == "Comprobante 0001-00000001"
    assert smtp.mensaje["From"] == "noreply@example.com"
    assert smtp.mensaje["To"] == "destinatario@example.com"
    assert smtp.mensaje["Cc"] == "cc1@example.com, cc2@example.com"
    assert smtp.mensaje["Bcc"] == "bcc@example.com"
    adjunto = smtp.mensaje.get_payload()[1]
    assert adjunto.get_filename() == "comprobante.pdf"


def test_enviar_incluye_reply_to_de_la_empresa(monkeypatch) -> None:
    FakeSMTP.instancias.clear()
    monkeypatch.setattr(modulo_email, "SMTP", FakeSMTP)
    servicio = EmailService(settings=_settings())

    servicio.enviar(
        destinatario="destinatario@example.com",
        asunto="Comprobante",
        cuerpo="Cuerpo",
        reply_to="empresa@example.com",
    )

    assert FakeSMTP.instancias[-1].mensaje["Reply-To"] == "empresa@example.com"


def test_enviar_sin_copias_no_agrega_headers(monkeypatch) -> None:
    FakeSMTP.instancias.clear()
    monkeypatch.setattr(modulo_email, "SMTP", FakeSMTP)
    servicio = EmailService(settings=_settings())

    servicio.enviar(
        destinatario="destinatario@example.com",
        asunto="Comprobante",
        cuerpo="Cuerpo",
    )

    smtp = FakeSMTP.instancias[-1]
    assert smtp.mensaje["Cc"] is None
    assert smtp.mensaje["Bcc"] is None


class FakeRespuestaHTTPX:
    def __init__(self, status_code: int, text: str = "") -> None:
        self.status_code = status_code
        self.text = text


def _settings_brevo() -> SimpleNamespace:
    return SimpleNamespace(
        smtp_host=None,
        smtp_port=587,
        smtp_username=None,
        smtp_password=None,
        smtp_sender="noreply@example.com",
        smtp_starttls=True,
        smtp_use_ssl=False,
        brevo_api_key="clave-brevo",
    )


def test_brevo_envia_por_api_https(monkeypatch) -> None:
    llamadas: list[dict[str, object]] = []

    def _post(url: str, **kwargs: object) -> FakeRespuestaHTTPX:
        llamadas.append({"url": url, **kwargs})
        return FakeRespuestaHTTPX(201)

    monkeypatch.setattr(modulo_email.httpx, "post", _post)
    servicio = EmailService(settings=_settings_brevo())

    assert servicio.configurado is True
    servicio.enviar(
        destinatario="destinatario@example.com",
        asunto="Comprobante 0001-00000001",
        cuerpo="Cuerpo en texto",
        cuerpo_html="<p>Cuerpo HTML</p>",
        adjuntos=[AdjuntoEmail(nombre="comprobante.pdf", contenido=b"%PDF-1.4")],
        cc=["cc@example.com"],
        bcc=["bcc@example.com"],
        reply_to="empresa@example.com",
    )

    assert len(llamadas) == 1
    llamada = llamadas[0]
    assert llamada["url"] == modulo_email.BREVO_API_URL
    assert llamada["headers"]["api-key"] == "clave-brevo"

    carga = llamada["json"]
    assert carga["sender"] == {"email": "noreply@example.com"}
    assert carga["to"] == [{"email": "destinatario@example.com"}]
    assert carga["subject"] == "Comprobante 0001-00000001"
    assert carga["textContent"] == "Cuerpo en texto"
    assert carga["htmlContent"] == "<p>Cuerpo HTML</p>"
    assert carga["cc"] == [{"email": "cc@example.com"}]
    assert carga["bcc"] == [{"email": "bcc@example.com"}]
    assert carga["replyTo"] == {"email": "empresa@example.com"}
    assert carga["attachment"][0]["name"] == "comprobante.pdf"
    assert carga["attachment"][0]["content"] == "JVBERi0xLjQ="


def test_brevo_error_http_lanza_error(monkeypatch) -> None:
    monkeypatch.setattr(
        modulo_email.httpx,
        "post",
        lambda *_args, **_kwargs: FakeRespuestaHTTPX(401, '{"message":"clave"}'),
    )
    servicio = EmailService(settings=_settings_brevo())

    with pytest.raises(ErrorEnvioEmail) as excinfo:
        servicio.enviar(
            destinatario="destinatario@example.com",
            asunto="Asunto",
            cuerpo="Cuerpo",
        )
    assert "401" in str(excinfo.value)


def test_sin_remitente_o_transporte_no_configurado() -> None:
    sin_nada = SimpleNamespace(
        smtp_host=None,
        smtp_port=587,
        smtp_username=None,
        smtp_password=None,
        smtp_sender=None,
        smtp_starttls=True,
        smtp_use_ssl=False,
        brevo_api_key=None,
    )
    servicio = EmailService(settings=sin_nada)
    assert servicio.configurado is False

    with pytest.raises(EmailNoConfigurado):
        servicio.enviar(
            destinatario="destinatario@example.com",
            asunto="Asunto",
            cuerpo="Cuerpo",
        )
