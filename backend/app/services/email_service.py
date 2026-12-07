import base64
from dataclasses import dataclass
from email.message import EmailMessage
from smtplib import SMTP, SMTPException, SMTP_SSL

import httpx

from app.core.config import Settings, get_settings

BREVO_API_URL = "https://api.brevo.com/v3/smtp/email"
BREVO_TIMEOUT_SEGUNDOS = 15.0


class EmailError(Exception):
    pass


class EmailNoConfigurado(EmailError):
    pass


class ErrorEnvioEmail(EmailError):
    pass


@dataclass(frozen=True)
class AdjuntoEmail:
    nombre: str
    contenido: bytes
    tipo_mime: str = "application/pdf"


class EmailService:
    """Envío de correo reutilizable para recuperación y comprobantes."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or get_settings()

    @property
    def configurado(self) -> bool:
        """Hay remitente y al menos un transporte disponible.

        En Render Free el SMTP saliente está bloqueado (puertos 25/465/587),
        por eso se admite BREVO_API_KEY como transporte HTTPS alternativo.
        """
        if not self._settings.smtp_sender:
            return False
        return bool(self._brevo_api_key or self._settings.smtp_host)

    @property
    def _brevo_api_key(self) -> str | None:
        valor = getattr(self._settings, "brevo_api_key", None)
        if valor is None:
            return None
        obtener = getattr(valor, "get_secret_value", None)
        return obtener() if obtener else str(valor)

    def enviar(
        self,
        destinatario: str,
        asunto: str,
        cuerpo: str,
        cuerpo_html: str | None = None,
        adjuntos: list[AdjuntoEmail] | None = None,
        cc: list[str] | None = None,
        bcc: list[str] | None = None,
        reply_to: str | None = None,
    ) -> None:
        if not self.configurado:
            raise EmailNoConfigurado(
                "El envío de correo no está configurado en el servidor"
            )

        if self._brevo_api_key:
            self._enviar_brevo(
                destinatario=destinatario,
                asunto=asunto,
                cuerpo=cuerpo,
                cuerpo_html=cuerpo_html,
                adjuntos=adjuntos or [],
                cc=cc or [],
                bcc=bcc or [],
                reply_to=reply_to,
            )
            return

        self._enviar_smtp(
            destinatario=destinatario,
            asunto=asunto,
            cuerpo=cuerpo,
            cuerpo_html=cuerpo_html,
            adjuntos=adjuntos or [],
            cc=cc or [],
            bcc=bcc or [],
            reply_to=reply_to,
        )

    def _enviar_smtp(
        self,
        *,
        destinatario: str,
        asunto: str,
        cuerpo: str,
        cuerpo_html: str | None,
        adjuntos: list[AdjuntoEmail],
        cc: list[str],
        bcc: list[str],
        reply_to: str | None,
    ) -> None:
        mensaje = EmailMessage()
        mensaje["Subject"] = asunto
        mensaje["From"] = self._settings.smtp_sender
        mensaje["To"] = destinatario
        if cc:
            mensaje["Cc"] = ", ".join(cc)
        if bcc:
            mensaje["Bcc"] = ", ".join(bcc)
        if reply_to:
            mensaje["Reply-To"] = reply_to
        mensaje.set_content(cuerpo)
        if cuerpo_html:
            mensaje.add_alternative(cuerpo_html, subtype="html")
        for adjunto in adjuntos:
            maintype, _, subtype = adjunto.tipo_mime.partition("/")
            mensaje.add_attachment(
                adjunto.contenido,
                maintype=maintype or "application",
                subtype=subtype or "octet-stream",
                filename=adjunto.nombre,
            )

        try:
            smtp_class = SMTP_SSL if self._settings.smtp_use_ssl else SMTP
            with smtp_class(
                self._settings.smtp_host,
                self._settings.smtp_port,
                timeout=10,
            ) as smtp:
                if (
                    not self._settings.smtp_use_ssl
                    and self._settings.smtp_starttls
                ):
                    smtp.starttls()
                username = self._settings.smtp_username
                password = self._settings.smtp_password
                if username and password:
                    smtp.login(username, password.get_secret_value())
                smtp.send_message(mensaje)
        except (OSError, SMTPException) as exc:
            raise ErrorEnvioEmail(str(exc)) from exc

    def _enviar_brevo(
        self,
        *,
        destinatario: str,
        asunto: str,
        cuerpo: str,
        cuerpo_html: str | None,
        adjuntos: list[AdjuntoEmail],
        cc: list[str],
        bcc: list[str],
        reply_to: str | None,
    ) -> None:
        """Envía por la API HTTPS de Brevo (puerto 443, no bloqueado)."""
        carga: dict[str, object] = {
            "sender": {"email": self._settings.smtp_sender},
            "to": [{"email": destinatario}],
            "subject": asunto,
        }
        if cc:
            carga["cc"] = [{"email": correo} for correo in cc]
        if bcc:
            carga["bcc"] = [{"email": correo} for correo in bcc]
        if reply_to:
            carga["replyTo"] = {"email": reply_to}
        if cuerpo:
            carga["textContent"] = cuerpo
        if cuerpo_html:
            carga["htmlContent"] = cuerpo_html
        if adjuntos:
            carga["attachment"] = [
                {
                    "content": base64.b64encode(adjunto.contenido).decode(
                        "ascii"
                    ),
                    "name": adjunto.nombre,
                }
                for adjunto in adjuntos
            ]

        try:
            respuesta = httpx.post(
                BREVO_API_URL,
                json=carga,
                headers={
                    "api-key": self._brevo_api_key or "",
                    "accept": "application/json",
                },
                timeout=BREVO_TIMEOUT_SEGUNDOS,
            )
        except httpx.HTTPError as exc:
            raise ErrorEnvioEmail(
                f"No se pudo conectar con Brevo: {exc}"
            ) from exc

        if respuesta.status_code >= 400:
            detalle = respuesta.text.strip()[:300]
            raise ErrorEnvioEmail(
                f"Brevo rechazó el envío ({respuesta.status_code}): {detalle}"
            )

