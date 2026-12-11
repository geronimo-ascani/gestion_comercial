"""Tests de la resolución de IP del cliente detrás del proxy."""

from typing import Any

from starlette.requests import Request

from app.core.cliente_ip import obtener_ip_cliente


def _request(
    cabeceras: dict[str, str] | None = None,
    peer: tuple[str, int] | None = ("127.0.0.1", 40000),
) -> Request:
    headers = [
        (clave.lower().encode(), valor.encode())
        for clave, valor in (cabeceras or {}).items()
    ]
    scope: dict[str, Any] = {
        "type": "http",
        "http_version": "1.1",
        "method": "POST",
        "scheme": "https",
        "path": "/api/v1/auth/login",
        "raw_path": b"/api/v1/auth/login",
        "query_string": b"",
        "root_path": "",
        "headers": headers,
        "client": peer,
        "server": ("testserver", 443),
    }
    return Request(scope)


def test_usa_cf_connecting_ip_sobre_forwarded_for() -> None:
    request = _request(
        {
            "CF-Connecting-IP": "190.123.145.93",
            "X-Forwarded-For": "203.0.113.7, 190.123.145.93, 10.28.76.200",
        }
    )
    assert obtener_ip_cliente(request) == "190.123.145.93"


def test_ignora_forwarded_for_falsificado() -> None:
    request = _request(
        {
            "X-Forwarded-For": "203.0.113.7, 190.123.145.93, 10.28.76.200",
            "CF-Connecting-IP": "190.123.145.93",
        },
        peer=("127.0.0.1", 40000),
    )
    assert obtener_ip_cliente(request) == "190.123.145.93"


def test_usa_true_client_ip_si_falta_cf_connecting_ip() -> None:
    request = _request({"True-Client-IP": "200.63.12.9"})
    assert obtener_ip_cliente(request) == "200.63.12.9"


def test_cae_al_peer_sin_cabeceras() -> None:
    request = _request(peer=("198.51.100.4", 5555))
    assert obtener_ip_cliente(request) == "198.51.100.4"


def test_cae_al_peer_si_las_cabeceras_no_son_ip() -> None:
    request = _request(
        {"CF-Connecting-IP": "no-es-una-ip", "True-Client-IP": ""},
        peer=("198.51.100.4", 5555),
    )
    assert obtener_ip_cliente(request) == "198.51.100.4"


def test_normaliza_ipv6() -> None:
    request = _request({"CF-Connecting-IP": "2001:0db8:0000:0000:0000:0000:0000:0001"})
    assert obtener_ip_cliente(request) == "2001:db8::1"


def test_sin_cliente_devuelve_vacio() -> None:
    request = _request(peer=None)
    assert obtener_ip_cliente(request) == ""
