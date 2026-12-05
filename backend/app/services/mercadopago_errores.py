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
    pass


class MercadoPagoNoEncontrado(MercadoPagoError):
    pass
