import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.api import api_router
from app.core.config import get_settings
from app.core.db import close_pool, get_pool, open_pool
from app.core.errores import instalar_manejador_errores
from app.core.middleware import CorrelationIdMiddleware
from app.services.email_worker import (
    detener_worker as detener_email_worker,
    iniciar_worker as iniciar_email_worker,
)
from app.services.mercadopago_worker import (
    detener_worker as detener_mp_worker,
    iniciar_worker as iniciar_mp_worker,
)

logging.basicConfig(level=logging.INFO)

settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    open_pool()
    iniciar_email_worker()
    iniciar_mp_worker()
    try:
        yield
    finally:
        detener_mp_worker()
        detener_email_worker()
        close_pool()


app = FastAPI(
    title="Gestión Comercial API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)

app.add_middleware(CorrelationIdMiddleware)
instalar_manejador_errores(app)

app.include_router(api_router, prefix="/api/v1")


@app.get("/health", tags=["Salud"])
def health() -> dict[str, str]:
    try:
        with get_pool().connection(timeout=2) as conn:
            conn.execute("SELECT 1")
    except Exception:
        return {"status": "degraded", "database": "unavailable"}
    return {"status": "ok", "database": "ok"}


@app.get("/ping", tags=["Salud"])
def ping() -> dict[str, str]:
    """Liveness sin base de datos, para keep-alive de hosts gratuitos."""
    return {"status": "ok"}
