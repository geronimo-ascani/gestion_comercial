from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import ConfigDict, Field

from app.schemas.base import SchemaBase


class MpConexionRead(SchemaBase):
    conectada: bool
    estado: Literal["sin_conectar", "conectada", "requiere_reconexion"]
    user_id: str | None = None
    live_mode: bool | None = None
    conectado_en: datetime | None = None
    expira_en: datetime | None = None
    mensaje: str | None = None


class MpUrlRead(SchemaBase):
    url: str


class MpCheckoutCreate(SchemaBase):
    id_comprobante_venta: str = Field(min_length=1, max_length=20)


class MpCheckoutRead(SchemaBase):
    # Las consultas traen columnas de apoyo para la bandeja; se ignoran aquí.
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    id_checkout: int
    id_comprobante_venta: str
    numero_comprobante: str | None = None
    external_reference: str
    monto: Decimal
    moneda: str
    estado: Literal[
        "pendiente", "conciliado", "rechazado", "fallido", "anulado"
    ]
    checkout_url: str
    preference_id: str | None = None
    ultimo_estado_mp: str | None = None
    creado_en: datetime


class MpCheckoutPendienteRead(SchemaBase):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    id_checkout: int
    id_empresa: str
    numero_comprobante: str | None = None
    cliente_nombre: str | None = None
    cliente_apellido: str | None = None
    monto: Decimal
    moneda: str
    estado: str
    ultimo_estado_mp: str | None = None
    intentos: int = 0
    creado_en: datetime


class MpProcesarRead(SchemaBase):
    notificaciones: int
    conciliadas: int
    renovadas: int
