"""Resolución de la IP del cliente detrás del proxy de Render.

Render está detrás de Cloudflare, que agrega `CF-Connecting-IP` con la IP real
del cliente y rechaza los intentos de falsificarlo. Esa cabecera es la fuente
confiable; `X-Forwarded-For` no sirve para decidir porque la infraestructura
antepone el valor que mande el cliente y deja el real más adentro de la cadena.

Se usa para el límite de intentos de autenticación y para `ip_cliente` en la
auditoría. Sin las cabeceras (desarrollo local) se usa el peer de la conexión.
"""

from ipaddress import ip_address

from fastapi import Request

_CABECERAS_CONFIABLES = ("cf-connecting-ip", "true-client-ip")


def _normalizar(valor: str | None) -> str:
    if not valor:
        return ""
    try:
        return str(ip_address(valor.strip()))
    except ValueError:
        return ""


def obtener_ip_cliente(request: Request) -> str:
    """Devuelve la IP del cliente o cadena vacía si no se puede determinar."""
    for cabecera in _CABECERAS_CONFIABLES:
        ip = _normalizar(request.headers.get(cabecera))
        if ip:
            return ip
    if request.client is None:
        return ""
    return _normalizar(request.client.host)
