import { apiRequest } from "~/lib/api";

export type MpConexionEstado =
  | "sin_conectar"
  | "conectada"
  | "requiere_reconexion";

export interface MpConexionApi {
  conectada: boolean;
  estado: MpConexionEstado;
  user_id: string | null;
  live_mode: boolean | null;
  conectado_en: string | null;
  expira_en: string | null;
  mensaje: string | null;
}

export type MpCheckoutEstado =
  | "pendiente"
  | "conciliado"
  | "rechazado"
  | "fallido"
  | "anulado";

export interface MpCheckoutApi {
  id_checkout: number;
  id_comprobante_venta: string;
  numero_comprobante: string | null;
  external_reference: string;
  monto: string;
  moneda: string;
  estado: MpCheckoutEstado;
  checkout_url: string;
  preference_id: string | null;
  ultimo_estado_mp: string | null;
  creado_en: string;
}

export interface MpCheckoutPendienteApi {
  id_checkout: number;
  id_empresa: string;
  numero_comprobante: string | null;
  cliente_nombre: string | null;
  cliente_apellido: string | null;
  monto: string;
  moneda: string;
  estado: string;
  ultimo_estado_mp: string | null;
  intentos: number;
  creado_en: string;
}

export interface MpProcesarApi {
  notificaciones: number;
  conciliadas: number;
  renovadas: number;
}

export async function obtenerEstadoMercadoPago(): Promise<MpConexionApi> {
  return apiRequest<MpConexionApi>("/mercadopago/estado");
}

export async function conectarMercadoPago(): Promise<{ url: string }> {
  return apiRequest<{ url: string }>("/mercadopago/conectar", {
    method: "POST",
  });
}

export async function crearCheckoutMercadoPago(
  idComprobante: string,
): Promise<MpCheckoutApi> {
  return apiRequest<MpCheckoutApi>("/mercadopago/checkouts", {
    method: "POST",
    body: JSON.stringify({ id_comprobante_venta: idComprobante }),
  });
}

export async function obtenerCheckoutMercadoPago(
  idCheckout: number,
): Promise<MpCheckoutApi> {
  return apiRequest<MpCheckoutApi>(
    `/mercadopago/checkouts/${encodeURIComponent(String(idCheckout))}`,
  );
}

export async function conciliarCheckoutMercadoPago(
  idCheckout: number,
): Promise<MpCheckoutApi> {
  return apiRequest<MpCheckoutApi>(
    `/mercadopago/checkouts/${encodeURIComponent(String(idCheckout))}/conciliacion`,
    { method: "POST" },
  );
}

export async function listarCheckoutsPendientesMercadoPago(): Promise<
  MpCheckoutPendienteApi[]
> {
  return apiRequest<MpCheckoutPendienteApi[]>("/mercadopago/pendientes");
}

export async function procesarMercadoPago(): Promise<MpProcesarApi> {
  return apiRequest<MpProcesarApi>("/mercadopago/procesar", {
    method: "POST",
  });
}
