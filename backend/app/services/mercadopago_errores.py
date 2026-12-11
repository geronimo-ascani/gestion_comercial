"""Errores de dominio de la integración con MercadoPago."""


class MercadoPagoError(Exception):
    pass


class MercadoPagoNoConfigurado(MercadoPagoError):
    pass


class MercadoPagoNoConectado(MercadoPagoError):
    pass


class MercadoPagoDatosInvalidos(MercadoPagoError):
    pass


class MercadoPagoEstadoInvalido(MercadoPagoError):
    pass


class MercadoPagoConfirmacionInvalida(MercadoPagoError):
    """El pago recibido no coincide exactamente con el checkout local."""


class MercadoPagoFirmaInvalida(MercadoPagoError):
    pass


class MercadoPagoApiError(MercadoPagoError):
    """Falla al comunicarse con MercadoPago; `status_code` es el HTTP remoto."""

    def __init__(self, mensaje: str, *, status_code: int | None = None) -> None:
        super().__init__(mensaje)
        self.status_code = status_code


class MercadoPagoNoEncontrado(MercadoPagoError):
    pass
