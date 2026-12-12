"""Orquestación de OAuth, Checkout Pro, webhooks y conciliación."""

import json
import logging
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
from urllib.parse import urlencode

import jwt
from psycopg import errors

from app.core.config import Settings, get_settings
from app.repositories.comprobante_repository import ComprobanteRepository
from app.repositories.mercadopago_repository import MpRow, MercadoPagoRepository
from app.repositories.pago_repository import PagoRepository
from app.schemas.pagos import CobroCreate
from app.services.mercadopago_calculos import (
    construir_preferencia,
    pago_aprobado,
    pago_coincide,
    pago_rechazado,
    referencia_externa,
    validar_firma_mp,
)
from app.services.mercadopago_client import MercadoPagoClient
from app.services.mercadopago_crypto import TokenCipher
from app.services.mercadopago_errores import (
    MercadoPagoApiError,
    MercadoPagoConfirmacionInvalida,
    MercadoPagoDatosInvalidos,
    MercadoPagoEstadoInvalido,
    MercadoPagoFirmaInvalida,
    MercadoPagoNoConectado,
    MercadoPagoNoConfigurado,
    MercadoPagoNoEncontrado,
)
from app.services.pago_service import PagoService

logger = logging.getLogger(__name__)

_AUDIENCIA_ESTADO = "gestion-comercial-mp"
_MARGEN_REFRESCO_DIAS = 1
_VENCIMIENTO_POR_DEFECTO_SEGUNDOS = 15552000


def _decimal(valor: Any, por_defecto: Decimal = Decimal("0")) -> Decimal:
    if valor is None or valor == "":
        return por_defecto
    try:
        return Decimal(str(valor))
    except (ValueError, TypeError):
        return por_defecto


def _texto_valido(valor: Any) -> bool:
    return isinstance(valor, str) and bool(valor.strip())


def _identificador_valido(valor: Any) -> bool:
    """MercadoPago devuelve user_id numérico; se normaliza a texto."""
    if isinstance(valor, bool) or not isinstance(valor, (int, str)):
        return False
    return bool(str(valor).strip())


class MercadoPagoService:
    def __init__(
        self,
        repo: MercadoPagoRepository,
        *,
        client: MercadoPagoClient | None = None,
        cipher: TokenCipher | None = None,
        settings: Settings | None = None,
    ) -> None:
        self._repo = repo
        self._conn = repo.conn
        self._settings = settings or get_settings()
        self._client = client or MercadoPagoClient(self._settings)
        self._cifrador = cipher

    def _cifrador_tokens(self) -> TokenCipher:
        # Se crea bajo demanda: consultar el estado no requiere clave de cifrado.
        if self._cifrador is None:
            self._cifrador = TokenCipher(self._settings)
        return self._cifrador

    def _servicio_pagos(self, id_empresa: str) -> PagoService:
        comprobantes = ComprobanteRepository(self._conn, id_empresa)
        pagos = PagoRepository(self._conn, id_empresa)
        return PagoService(comprobantes, pagos)

    def _validar_oauth(self) -> None:
        if not self._settings.mp_client_id or self._settings.mp_client_secret is None:
            raise MercadoPagoNoConfigurado(
                "La aplicación de MercadoPago no está configurada en el servidor"
            )
        if not self._settings.mp_redirect_uri:
            raise MercadoPagoNoConfigurado("Falta MP_REDIRECT_URI")

    def _validar_checkout(self) -> None:
        self._validar_oauth()
        if not self._settings.mp_notification_url:
            raise MercadoPagoNoConfigurado("Falta MP_NOTIFICATION_URL")

    def conectar(self, id_empresa: str, id_empleado: str) -> str:
        self._validar_oauth()
        ahora = datetime.now(timezone.utc)
        estado = jwt.encode(
            {
                "sub": id_empleado,
                "emp": id_empresa,
                "aud": _AUDIENCIA_ESTADO,
                "iat": int(ahora.timestamp()),
                "exp": int((ahora + timedelta(minutes=10)).timestamp()),
                "nonce": secrets.token_urlsafe(16),
            },
            self._settings.jwt_secret_key.get_secret_value(),
            algorithm="HS256",
        )
        return self._client.url_autorizacion(estado)

    def callback(self, code: str | None, state: str | None) -> tuple[bool, str]:
        if not code or not state:
            return False, "invalido"
        try:
            claims = jwt.decode(
                state,
                self._settings.jwt_secret_key.get_secret_value(),
                algorithms=["HS256"],
                audience=_AUDIENCIA_ESTADO,
            )
        except jwt.InvalidTokenError:
            return False, "estado_invalido"
        id_empresa = claims.get("emp")
        if not isinstance(id_empresa, str) or not id_empresa:
            return False, "estado_invalido"

        try:
            tokens = self._client.intercambiar_codigo(code, state)
        except (MercadoPagoApiError, MercadoPagoNoConfigurado):
            return False, "intercambio_fallido"

        access_token = tokens.get("access_token")
        user_id = tokens.get("user_id")
        if not _texto_valido(access_token) or not _identificador_valido(user_id):
            logger.warning(
                "Respuesta de /oauth/token incompleta: claves=%s", sorted(tokens)
            )
            return False, "respuesta_invalida"
        refresh_token = tokens.get("refresh_token")
        if not _texto_valido(refresh_token):
            logger.warning(
                "MercadoPago no devolvió refresh_token al conectar la cuenta"
            )
            refresh_token = ""

        segundos = _decimal(tokens.get("expires_in")).to_integral_value()
        vence = datetime.now(timezone.utc) + timedelta(
            seconds=int(segundos) or _VENCIMIENTO_POR_DEFECTO_SEGUNDOS
        )
        try:
            cifrador = self._cifrador_tokens()
            with self._repo.transaction():
                self._repo.guardar_conexion(
                    {
                        "id_empresa": id_empresa,
                        "access_token": cifrador.cifrar(access_token),
                        "refresh_token": cifrador.cifrar(refresh_token),
                        "user_id": str(user_id),
                        "public_key": str(tokens.get("public_key") or ""),
                        "live_mode": bool(tokens.get("live_mode", False)),
                        "scope": str(tokens.get("scope") or ""),
                        "expira_en": vence,
                    }
                )
        except MercadoPagoNoConfigurado:
            return False, "sin_clave_cifrado"
        return True, "conectado"

    def estado(self, id_empresa: str) -> dict[str, Any]:
        conexion = self._repo.obtener_conexion(id_empresa)
        if conexion is None:
            mensaje = (
                None
                if self._settings.mp_client_id
                and self._settings.mp_client_secret is not None
                else "La aplicación de MercadoPago no está configurada en el servidor"
            )
            return {
                "conectada": False,
                "estado": "sin_conectar",
                "user_id": None,
                "live_mode": None,
                "conectado_en": None,
                "expira_en": None,
                "mensaje": mensaje,
            }
        expira = conexion.get("expira_en")
        vencida = expira is not None and expira <= datetime.now(timezone.utc)
        return {
            "conectada": not vencida,
            "estado": "conectada" if not vencida else "requiere_reconexion",
            "user_id": conexion.get("user_id"),
            "live_mode": conexion.get("live_mode"),
            "conectado_en": conexion.get("conectado_en"),
            "expira_en": expira,
            "mensaje": (
                "La autorización venció; volvé a conectar MercadoPago"
                if vencida
                else None
            ),
        }

    def _access_token(
        self, conexion: MpRow, *, margen_dias: float = _MARGEN_REFRESCO_DIAS
    ) -> str:
        cifrador = self._cifrador_tokens()
        expira = conexion.get("expira_en")
        if expira is None or expira > datetime.now(timezone.utc) + timedelta(
            days=margen_dias
        ):
            return cifrador.descifrar(conexion["access_token"])
        respuesta = self._client.renovar_token(
            cifrador.descifrar(conexion["refresh_token"])
        )
        access_token = respuesta.get("access_token")
        if not isinstance(access_token, str) or not access_token:
            raise MercadoPagoApiError("MercadoPago no devolvió un access_token")
        refresh_token = respuesta.get("refresh_token") or conexion["refresh_token"]
        segundos = _decimal(respuesta.get("expires_in")).to_integral_value()
        vence = datetime.now(timezone.utc) + timedelta(
            seconds=int(segundos) or _VENCIMIENTO_POR_DEFECTO_SEGUNDOS
        )
        nuevo_access = cifrador.cifrar(access_token)
        nuevo_refresh = (
            cifrador.cifrar(refresh_token)
            if refresh_token != conexion["refresh_token"]
            else refresh_token
        )
        with self._repo.transaction():
            self._repo.actualizar_token(
                conexion["id_empresa"],
                access_token=nuevo_access,
                refresh_token=nuevo_refresh,
                expira_en=vence,
                scope=str(respuesta.get("scope") or ""),
            )
        return access_token

    def crear_checkout(
        self, id_comprobante_venta: str, id_empresa: str
    ) -> MpRow:
        self._validar_checkout()
        comprobantes = ComprobanteRepository(self._conn, id_empresa)
        comprobante = comprobantes.obtener(id_comprobante_venta)
        if comprobante is None:
            raise MercadoPagoNoEncontrado(id_comprobante_venta)

        saldo = _decimal(comprobante.get("saldo_pendiente"))
        if comprobante.get("estado_pago") == "pagada" or saldo <= 0:
            raise MercadoPagoEstadoInvalido("El comprobante ya está pagado")
        pedido = comprobantes.obtener_pedido(comprobante["id_pedido_cliente"])
        if pedido is not None and pedido.get("estado_envio") == "cancelado":
            raise MercadoPagoEstadoInvalido(
                "El pedido está cancelado; no se puede cobrar"
            )

        conexion = self._repo.obtener_conexion(id_empresa)
        if conexion is None or (
            conexion.get("expira_en")
            and conexion["expira_en"] <= datetime.now(timezone.utc)
        ):
            raise MercadoPagoNoConectado(
                "La empresa no tiene una cuenta de MercadoPago conectada"
            )
        id_medio_pago = self._repo.medio_pago_id(id_empresa)
        if id_medio_pago is None:
            raise MercadoPagoNoConfigurado(
                "No existe el medio de pago MercadoPago en esta empresa"
            )

        checkout = self._checkout_reutilizable(
            id_comprobante_venta, id_empresa, saldo
        )
        if checkout is not None and checkout.get("checkout_url"):
            return checkout

        if checkout is None:
            id_checkout = self._repo.proximo_id_checkout()
            # La referencia se conoce antes del INSERT: no hay referencia
            # temporal ni actualización posterior de la fila.
            referencia = referencia_externa(
                id_empresa, id_comprobante_venta, id_checkout
            )
            try:
                with self._repo.transaction():
                    checkout = self._repo.crear_checkout(
                        {
                            "id_checkout": id_checkout,
                            "id_empresa": id_empresa,
                            "id_comprobante_venta": id_comprobante_venta,
                            "id_medio_pago": id_medio_pago,
                            "monto": saldo,
                            "moneda": self._settings.mp_moneda,
                            "external_reference": referencia,
                        }
                    )
            except errors.UniqueViolation:
                # Otra petición creó el checkout activo en paralelo.
                checkout = self._repo.obtener_checkout_activo(
                    id_comprobante_venta, id_empresa
                )
                if checkout is None:
                    raise
                return checkout
        else:
            referencia = str(checkout["external_reference"])
            with self._repo.transaction():
                self._repo.actualizar_checkout(
                    checkout["id_checkout"],
                    id_empresa,
                    {
                        "estado": "pendiente",
                        "monto": saldo,
                        "error": None,
                        "ultimo_intento_en": datetime.now(timezone.utc),
                    },
                )

        numero = comprobante.get("numero_comprobante") or id_comprobante_venta
        preferencia = construir_preferencia(
            titulo=f"Comprobante {numero}",
            monto=saldo,
            moneda=self._settings.mp_moneda,
            external_reference=referencia,
            payer_email=str(comprobante.get("cliente_email") or ""),
            payer_nombre=" ".join(
                filtro
                for filtro in (
                    str(comprobante.get("cliente_nombre") or ""),
                    str(comprobante.get("cliente_apellido") or ""),
                )
                if filtro
            ),
            back_url=self._url_resultado(checkout["id_checkout"]),
            notification_url=self._settings.mp_notification_url or "",
        )
        try:
            access_token = self._access_token(conexion)
            respuesta = self._client.crear_preferencia(access_token, preferencia)
        except (MercadoPagoApiError, MercadoPagoNoConfigurado) as exc:
            with self._repo.transaction():
                self._repo.actualizar_checkout(
                    checkout["id_checkout"],
                    id_empresa,
                    {"estado": "fallido", "error": str(exc)[:200]},
                )
            raise

        url = (
            respuesta.get("sandbox_init_point")
            if self._settings.mp_env == "test"
            else respuesta.get("init_point")
        ) or respuesta.get("init_point")
        if not isinstance(url, str) or not url:
            with self._repo.transaction():
                self._repo.actualizar_checkout(
                    checkout["id_checkout"],
                    id_empresa,
                    {
                        "estado": "fallido",
                        "error": "MercadoPago no devolvió la URL de pago",
                    },
                )
            raise MercadoPagoApiError(
                "MercadoPago no devolvió la URL de pago"
            )

        with self._repo.transaction():
            self._repo.actualizar_checkout(
                checkout["id_checkout"],
                id_empresa,
                {
                    "preference_id": str(respuesta.get("id") or "") or None,
                    "checkout_url": url,
                    "error": None,
                },
            )
        return (
            self._repo.obtener_checkout(checkout["id_checkout"], id_empresa)
            or checkout
        )

    def _checkout_reutilizable(
        self,
        id_comprobante_venta: str,
        id_empresa: str,
        saldo: Decimal,
    ) -> MpRow | None:
        activo = self._repo.obtener_checkout_activo(
            id_comprobante_venta, id_empresa
        )
        if activo is None:
            return None
        if _decimal(activo.get("monto")) == saldo:
            return activo
        # El saldo cambió: el checkout anterior ya no es cobrable por ese monto.
        # Se anula para poder generar uno nuevo con el saldo actual.
        with self._repo.transaction():
            self._repo.actualizar_checkout(
                activo["id_checkout"],
                id_empresa,
                {
                    "estado": "anulado",
                    "error": (
                        "El saldo del comprobante cambió; "
                        "se generó un nuevo checkout"
                    ),
                },
            )
        return None

    def _url_resultado(self, id_checkout: int) -> str:
        separador = "&" if "?" in self._settings.mp_back_url else "?"
        return (
            f"{self._settings.mp_back_url}{separador}"
            f"{urlencode({'checkout': id_checkout})}"
        )

    def obtener_checkout(self, id_checkout: int, id_empresa: str) -> MpRow:
        checkout = self._repo.obtener_checkout(id_checkout, id_empresa)
        if checkout is None:
            raise MercadoPagoNoEncontrado(str(id_checkout))
        return checkout

    def listar_pendientes(self, id_empresa: str) -> list[MpRow]:
        return self._repo.listar_checkouts_a_conciliar(
            self._settings.mp_reconciliar_dias, id_empresa=id_empresa
        )

    def _pagos_coincidentes(
        self,
        checkout: MpRow,
        conexion: MpRow,
        pagos: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        return [
            pago
            for pago in pagos
            if pago.get("id")
            and pago_coincide(
                pago=pago,
                checkout=checkout,
                collector_id=conexion.get("user_id"),
                moneda=self._settings.mp_moneda,
                es_produccion=self._settings.mp_env == "production",
            )
        ]

    @staticmethod
    def _pago_preferido(pagos: list[dict[str, Any]]) -> dict[str, Any]:
        """Prioriza un cobro aprobado; si no hay, informa el último estado."""
        aprobados = [pago for pago in pagos if pago_aprobado(pago)]
        if aprobados:
            return sorted(
                aprobados,
                key=lambda pago: str(pago.get("date_created") or ""),
            )[0]
        rechazados = [pago for pago in pagos if pago_rechazado(pago)]
        if rechazados:
            return rechazados[0]
        return pagos[0]

    def conciliar(self, id_checkout: int, id_empresa: str) -> MpRow:
        checkout = self.obtener_checkout(id_checkout, id_empresa)
        if checkout["estado"] == "conciliado":
            return checkout
        conexion = self._repo.obtener_conexion(id_empresa)
        if conexion is None:
            raise MercadoPagoNoConectado(
                "La empresa no tiene una cuenta de MercadoPago conectada"
            )
        token = self._access_token(conexion)
        pagos = self._pagos_coincidentes(
            checkout,
            conexion,
            self._client.buscar_pagos(token, checkout["external_reference"]),
        )
        if pagos:
            self._aplicar_pago(checkout, self._pago_preferido(pagos), conexion)
        # Si MercadoPago todavía no informó el pago, el checkout sigue pendiente
        # y la UI puede volver a consultar. Solo un estado inválido da 409.
        return self.obtener_checkout(id_checkout, id_empresa)

    def registrar_notificacion(
        self,
        cuerpo: dict[str, Any],
        *,
        x_signature: str | None,
        x_request_id: str | None,
    ) -> int | None:
        topic = str(cuerpo.get("type") or cuerpo.get("topic") or "")
        if topic.lower() != "payment":
            return None
        datos = cuerpo.get("data") or {}
        payment_id = str(datos.get("id") or "")
        if not payment_id:
            raise MercadoPagoDatosInvalidos(
                "La notificación no incluye data.id"
            )
        request_id = str(x_request_id or "")
        secreto = (
            self._settings.mp_webhook_secret.get_secret_value()
            if self._settings.mp_webhook_secret
            else None
        )
        if not validar_firma_mp(
            secreto=secreto,
            cabecera=x_signature,
            request_id=request_id,
            data_id=payment_id,
        ):
            raise MercadoPagoFirmaInvalida("Firma del webhook inválida")
        with self._repo.transaction():
            return self._repo.registrar_notificacion(
                {
                    "topic": topic,
                    "payment_id": payment_id,
                    "request_id": request_id,
                    "firma_valida": bool(secreto),
                    "payload": json.dumps(cuerpo, default=str),
                }
            )

    def procesar_notificaciones(self, limite: int = 25) -> int:
        notificaciones = self._repo.reclamar_notificaciones(
            limite,
            self._settings.mp_notificacion_stale_minutes,
            self._settings.mp_notificacion_reintento_minutos,
        )
        for notificacion in notificaciones:
            self.procesar_notificacion(notificacion)
        return len(notificaciones)

    def procesar_notificacion(self, notificacion: MpRow) -> None:
        id_notificacion = notificacion["id_notificacion"]
        intentos = int(notificacion.get("intentos") or 0)
        try:
            checkout = self._aplicar_notificacion(notificacion)
        except MercadoPagoApiError as exc:
            # Una falla transitoria de MercadoPago no pierde la notificación:
            # se reprograma y se reintenta hasta el límite configurado.
            logger.warning(
                "No se pudo consultar la notificación MercadoPago %s: %s",
                id_notificacion,
                exc,
            )
            self._reprogramar(id_notificacion, str(exc), intentos)
            return
        except Exception as exc:  # noqa: BLE001 - la cola debe sobrevivir
            logger.warning(
                "Falló la notificación MercadoPago %s: %s", id_notificacion, exc
            )
            self._finalizar(id_notificacion, "fallido", str(exc)[:200])
            return
        if checkout is None:
            self._finalizar(
                id_notificacion,
                "fallido",
                "El pago no corresponde a un checkout local",
            )
        else:
            self._finalizar(id_notificacion, "procesado")

    def _aplicar_notificacion(self, notificacion: MpRow) -> MpRow | None:
        payment_id = str(notificacion["payment_id"])
        consultado = False
        ultimo_error: MercadoPagoApiError | None = None
        for conexion in self._repo.listar_conexiones():
            try:
                token = self._access_token(conexion)
                pago = self._client.obtener_pago(token, payment_id)
            except (MercadoPagoApiError, MercadoPagoNoConfigurado) as exc:
                if isinstance(exc, MercadoPagoApiError):
                    ultimo_error = exc
                continue
            consultado = True
            referencia = str(pago.get("external_reference") or "")
            if not referencia:
                continue
            checkout = self._repo.obtener_checkout_por_referencia(
                referencia, conexion["id_empresa"]
            )
            if checkout is None:
                continue
            self._aplicar_pago(checkout, pago, conexion)
            return checkout
        if not consultado:
            raise ultimo_error or MercadoPagoApiError(
                "No se pudo consultar el pago en MercadoPago"
            )
        return None

    def _reprogramar(
        self, id_notificacion: int, error: str, intentos: int
    ) -> None:
        if intentos >= self._settings.mp_notificacion_max_intentos:
            self._finalizar(id_notificacion, "fallido", error[:200])
            return
        with self._repo.transaction():
            self._repo.reprogramar_notificacion(id_notificacion, error[:200])

    def _finalizar(
        self,
        id_notificacion: int,
        estado: str,
        error: str | None = None,
    ) -> None:
        with self._repo.transaction():
            self._repo.finalizar_notificacion(id_notificacion, estado, error)

    def _aplicar_pago(
        self,
        checkout: MpRow,
        pago: dict[str, Any],
        conexion: MpRow,
    ) -> None:
        if checkout["estado"] == "conciliado":
            return
        if not pago.get("id"):
            raise MercadoPagoDatosInvalidos("El pago de MercadoPago no tiene id")
        if not pago_coincide(
            pago=pago,
            checkout=checkout,
            collector_id=conexion.get("user_id"),
            moneda=self._settings.mp_moneda,
            es_produccion=self._settings.mp_env == "production",
        ):
            raise MercadoPagoConfirmacionInvalida(
                "El pago recibido no coincide con el checkout local"
            )

        id_empresa = checkout["id_empresa"]
        id_checkout = checkout["id_checkout"]
        id_mp_pago = str(pago["id"])
        estado_mp = str(pago.get("status") or "")

        if pago_rechazado(pago):
            with self._repo.transaction():
                self._repo.actualizar_checkout(
                    id_checkout,
                    id_empresa,
                    {"estado": "rechazado", "ultimo_estado_mp": estado_mp},
                )
            return
        if not pago_aprobado(pago):
            with self._repo.transaction():
                self._repo.actualizar_checkout(
                    id_checkout,
                    id_empresa,
                    {"ultimo_estado_mp": estado_mp},
                )
            return

        comprobantes = ComprobanteRepository(self._conn, id_empresa)
        comprobante = comprobantes.obtener(checkout["id_comprobante_venta"])
        saldo_actual = _decimal(
            comprobante.get("saldo_pendiente") if comprobante else None
        )
        if comprobante is None or saldo_actual < _decimal(checkout["monto"]):
            with self._repo.transaction():
                self._repo.actualizar_checkout(
                    id_checkout,
                    id_empresa,
                    {
                        "estado": "fallido",
                        "error": "El saldo del comprobante cambió antes de la conciliación",
                    },
                )
            raise MercadoPagoEstadoInvalido(
                "El saldo del comprobante cambió antes de la conciliación"
            )

        pagos = PagoRepository(self._conn, id_empresa)
        try:
            with self._repo.transaction():
                actual = self._repo.obtener_checkout(id_checkout, id_empresa)
                if actual is None or actual["estado"] == "conciliado":
                    return
                if pagos.existe_mp_pago(id_mp_pago):
                    self._repo.actualizar_checkout(
                        id_checkout,
                        id_empresa,
                        {
                            "estado": "conciliado",
                            "ultimo_estado_mp": estado_mp,
                            "id_mp_pago": id_mp_pago,
                        },
                    )
                    return
                self._servicio_pagos(id_empresa).registrar(
                    checkout["id_comprobante_venta"],
                    CobroCreate(
                        id_medio_pago=checkout["id_medio_pago"],
                        monto=_decimal(checkout["monto"]),
                        referencia=checkout["external_reference"],
                    ),
                    id_mp_pago=id_mp_pago,
                    origen="mercadopago",
                )
                self._repo.actualizar_checkout(
                    id_checkout,
                    id_empresa,
                    {
                        "estado": "conciliado",
                        "ultimo_estado_mp": estado_mp,
                        "id_mp_pago": id_mp_pago,
                        "error": None,
                    },
                )
        except errors.UniqueViolation:
            # Otro proceso registró el mismo cobro: la conciliación es idempotente.
            with self._repo.transaction():
                self._repo.actualizar_checkout(
                    id_checkout,
                    id_empresa,
                    {"estado": "conciliado", "id_mp_pago": id_mp_pago},
                )

    def procesar_checkouts_pendientes(self, limite: int = 50) -> int:
        conciliados = 0
        for checkout in self._repo.listar_checkouts_a_conciliar(
            self._settings.mp_reconciliar_dias,
            limite,
            minutos_reintento=self._settings.mp_reintento_minutos,
        ):
            id_empresa = checkout["id_empresa"]
            conexion = self._repo.obtener_conexion(id_empresa)
            if conexion is None:
                continue
            with self._repo.transaction():
                self._repo.marcar_intento(
                    checkout["id_checkout"], id_empresa
                )
            try:
                token = self._access_token(conexion)
                pagos = self._pagos_coincidentes(
                    checkout,
                    conexion,
                    self._client.buscar_pagos(
                        token, checkout["external_reference"]
                    ),
                )
                if not pagos:
                    continue
                elegido = self._pago_preferido(pagos)
                self._aplicar_pago(checkout, elegido, conexion)
                if pago_aprobado(elegido):
                    conciliados += 1
            except Exception as exc:  # noqa: BLE001 - un tenant no bloquea al resto
                logger.warning(
                    "Falló la conciliación del checkout %s: %s",
                    checkout["id_checkout"],
                    exc,
                )
        return conciliados

    def renovar_tokens(self) -> int:
        renovados = 0
        for conexion in self._repo.listar_conexiones_por_vencer(7):
            try:
                self._access_token(conexion, margen_dias=7)
                renovados += 1
            except Exception as exc:  # noqa: BLE001 - se reintentará luego
                logger.warning(
                    "No se pudo renovar el token de %s: %s",
                    conexion["id_empresa"],
                    exc,
                )
        return renovados
