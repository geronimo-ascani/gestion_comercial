import logging
from typing import Annotated, Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Path, Request, status
from fastapi.responses import RedirectResponse

from app.api.deps import (
    get_mercadopago_service,
    get_mercadopago_service_public,
)
from app.api.security import get_current_user, require_roles
from app.core.config import get_settings
from app.schemas.mercadopago import (
    MpCheckoutCreate,
    MpCheckoutPendienteRead,
    MpCheckoutRead,
    MpConexionRead,
    MpProcesarRead,
    MpUrlRead,
)
from app.services.mercadopago_errores import (
    MercadoPagoApiError,
    MercadoPagoConfirmacionInvalida,
    MercadoPagoDatosInvalidos,
    MercadoPagoError,
    MercadoPagoEstadoInvalido,
    MercadoPagoFirmaInvalida,
    MercadoPagoNoConectado,
    MercadoPagoNoConfigurado,
    MercadoPagoNoEncontrado,
)
from app.services.mercadopago_service import MercadoPagoService
from app.services.pago_service import PagoDatosInvalidos, PagoError, PagoEstadoInvalido

logger = logging.getLogger(__name__)

router = APIRouter(tags=["MercadoPago"])

MpService = Annotated[MercadoPagoService, Depends(get_mercadopago_service)]
MpServicePublic = Annotated[
    MercadoPagoService, Depends(get_mercadopago_service_public)
]
Usuario = Annotated[
    dict[str, Any],
    Depends(require_roles("administrador", "ventas")),
]
SoloAdmin = Annotated[dict[str, Any], Depends(require_roles("administrador"))]
CualquierRol = Annotated[dict[str, Any], Depends(get_current_user)]
IdCheckout = Annotated[int, Path(ge=1)]


def _error_http(exc: Exception) -> HTTPException:
    if isinstance(exc, (MercadoPagoNoEncontrado,)):
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)
        )
    if isinstance(
        exc,
        (
            MercadoPagoNoConfigurado,
            MercadoPagoNoConectado,
            MercadoPagoEstadoInvalido,
            MercadoPagoConfirmacionInvalida,
            PagoEstadoInvalido,
        ),
    ):
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail=str(exc)
        )
    if isinstance(
        exc,
        (
            MercadoPagoDatosInvalidos,
            MercadoPagoFirmaInvalida,
            PagoDatosInvalidos,
        ),
    ):
        return HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        )
    if isinstance(exc, MercadoPagoApiError):
        codigo = (
            status.HTTP_429_TOO_MANY_REQUESTS
            if exc.status_code == status.HTTP_429_TOO_MANY_REQUESTS
            else status.HTTP_502_BAD_GATEWAY
        )
        return HTTPException(status_code=codigo, detail=str(exc))
    if isinstance(exc, (MercadoPagoError, PagoError)):
        return HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        )
    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="No se pudo procesar la operación con MercadoPago",
    )


@router.get("/mercadopago/estado", response_model=MpConexionRead)
def estado_conexion(service: MpService, usuario: CualquierRol) -> MpConexionRead:
    return MpConexionRead.model_validate(service.estado(usuario["id_empresa"]))


@router.post("/mercadopago/conectar", response_model=MpUrlRead)
def conectar_mercadopago(service: MpService, usuario: SoloAdmin) -> MpUrlRead:
    try:
        url = service.conectar(
            usuario["id_empresa"], usuario["id_empleado"]
        )
    except MercadoPagoError as exc:
        raise _error_http(exc) from exc
    return MpUrlRead(url=url)


@router.get("/auth/mercadopago/callback", include_in_schema=False)
def callback_mercadopago(
    service: MpServicePublic,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    if error:
        motivo = "rechazado"
    else:
        conectado, motivo = service.callback(code, state)
        if not conectado:
            logger.warning("Callback de MercadoPago rechazado: %s", motivo)
    destino = get_settings().frontend_base_url.rstrip("/")
    return RedirectResponse(
        f"{destino}/company?{urlencode({'mercadopago': motivo})}",
        status_code=status.HTTP_303_SEE_OTHER,
    )


@router.post("/webhooks/mercadopago")
async def webhook_mercadopago(
    request: Request,
    service: MpServicePublic,
) -> dict[str, Any]:
    """Responde rápido; el worker consulta y concilia el pago después."""
    try:
        cuerpo = await request.json()
    except Exception:
        return {"recibido": False, "motivo": "json_invalido"}
    if not isinstance(cuerpo, dict):
        return {"recibido": False, "motivo": "json_invalido"}
    try:
        service.registrar_notificacion(
            cuerpo,
            x_signature=request.headers.get("x-signature"),
            x_request_id=request.headers.get("x-request-id"),
        )
    except MercadoPagoFirmaInvalida:
        return {"recibido": False, "motivo": "firma_invalida"}
    except MercadoPagoDatosInvalidos:
        return {"recibido": False, "motivo": "datos_invalidos"}
    except Exception:  # noqa: BLE001 - no devolver 500 al proveedor
        logger.exception("Falló el registro de una notificación de MercadoPago")
        return {"recibido": False, "motivo": "error_interno"}
    return {"recibido": True}


@router.post("/mercadopago/checkouts", response_model=MpCheckoutRead)
def crear_checkout(
    datos: MpCheckoutCreate,
    service: MpService,
    usuario: Usuario,
) -> MpCheckoutRead:
    try:
        fila = service.crear_checkout(
            datos.id_comprobante_venta, usuario["id_empresa"]
        )
    except Exception as exc:
        raise _error_http(exc) from exc
    return MpCheckoutRead.model_validate(fila)


@router.get(
    "/mercadopago/checkouts/{id_checkout}", response_model=MpCheckoutRead
)
def obtener_checkout(
    service: MpService,
    usuario: Usuario,
    id_checkout: IdCheckout,
) -> MpCheckoutRead:
    try:
        fila = service.obtener_checkout(id_checkout, usuario["id_empresa"])
    except Exception as exc:
        raise _error_http(exc) from exc
    return MpCheckoutRead.model_validate(fila)


@router.post(
    "/mercadopago/checkouts/{id_checkout}/conciliacion",
    response_model=MpCheckoutRead,
)
def conciliar_checkout(
    service: MpService,
    usuario: Usuario,
    id_checkout: IdCheckout,
) -> MpCheckoutRead:
    try:
        fila = service.conciliar(id_checkout, usuario["id_empresa"])
    except Exception as exc:
        raise _error_http(exc) from exc
    return MpCheckoutRead.model_validate(fila)


@router.get(
    "/mercadopago/pendientes",
    response_model=list[MpCheckoutPendienteRead],
)
def listar_pendientes(
    service: MpService,
    admin: SoloAdmin,
) -> list[MpCheckoutPendienteRead]:
    return [
        MpCheckoutPendienteRead.model_validate(fila)
        for fila in service.listar_pendientes(admin["id_empresa"])
    ]


@router.post("/mercadopago/procesar", response_model=MpProcesarRead)
def procesar_pendientes(
    service: MpService, admin: SoloAdmin
) -> MpProcesarRead:
    return MpProcesarRead(
        notificaciones=service.procesar_notificaciones(),
        conciliadas=service.procesar_checkouts_pendientes(),
        renovadas=service.renovar_tokens(),
    )
