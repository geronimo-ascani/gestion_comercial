"""Diagnostico temporal: muestra como llega la IP del cliente. Borrar."""

from fastapi import APIRouter, Request

router = APIRouter(tags=["Diagnostico temporal"])


@router.get("/_diag/ip", include_in_schema=False)
def diagnostico_ip(request: Request) -> dict[str, object]:
    return {
        "client": request.client.host if request.client else None,
        "client_port": request.client.port if request.client else None,
        "x_forwarded_for": request.headers.get("x-forwarded-for"),
        "x_real_ip": request.headers.get("x-real-ip"),
        "cf_connecting_ip": request.headers.get("cf-connecting-ip"),
        "true_client_ip": request.headers.get("true-client-ip"),
        "forwarded": request.headers.get("forwarded"),
        "x_forwarded_host": request.headers.get("x-forwarded-host"),
        "x_forwarded_proto": request.headers.get("x-forwarded-proto"),
    }
