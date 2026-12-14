import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";

import { buttonVariants, Button } from "~/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "~/components/ui/card";
import { formatMoney } from "~/lib/currency";
import {
  conciliarCheckoutMercadoPago,
  obtenerCheckoutMercadoPago,
  type MpCheckoutApi,
} from "./mercadopago-api";

const estados: Record<MpCheckoutApi["estado"], string> = {
  pendiente: "Pendiente de conciliación",
  conciliado: "Pago acreditado",
  rechazado: "Pago rechazado por MercadoPago",
  fallido: "No se pudo completar el checkout",
  anulado: "Checkout reemplazado",
};

const descripciones: Record<MpCheckoutApi["estado"], string> = {
  conciliado:
    "El cobro quedó registrado y ya impacta el saldo del comprobante.",
  pendiente:
    "La notificación de MercadoPago todavía no se concilió. Podés verificarlo ahora o esperar al procesamiento automático.",
  rechazado:
    "MercadoPago rechazó el intento de pago. Si querés reintentar, volvé al comprobante y generá el cobro de nuevo.",
  fallido:
    "El cobro no se pudo completar. Volvé al comprobante para generar un nuevo checkout.",
  anulado:
    "El saldo del comprobante cambió y este checkout fue reemplazado. Generá un cobro nuevo desde el comprobante.",
};

function claseEstado(estado: MpCheckoutApi["estado"]): string {
  if (estado === "conciliado") {
    return "rounded-lg bg-emerald-500/10 px-4 py-3 text-sm text-emerald-700";
  }
  if (estado === "pendiente") {
    return "rounded-lg bg-amber-500/10 px-4 py-3 text-sm text-amber-700";
  }
  return "rounded-lg bg-destructive/10 px-4 py-3 text-sm text-destructive";
}

export function MercadoPagoResultPage() {
  const [searchParams] = useSearchParams();
  const idCheckout = Number(searchParams.get("checkout"));
  const valido = Number.isInteger(idCheckout) && idCheckout > 0;

  const [checkout, setCheckout] = useState<MpCheckoutApi | null>(null);
  const [loading, setLoading] = useState(valido);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const cargar = useCallback(async () => {
    if (!valido) return;
    setLoading(true);
    setError(null);
    try {
      setCheckout(await obtenerCheckoutMercadoPago(idCheckout));
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "No se pudo consultar el estado del pago."
      );
    } finally {
      setLoading(false);
    }
  }, [idCheckout, valido]);

  useEffect(() => {
    void cargar();
  }, [cargar]);

  async function verificar(silencioso = false) {
    if (!valido) return;
    if (!silencioso) setBusy(true);
    setError(null);
    try {
      setCheckout(await conciliarCheckoutMercadoPago(idCheckout));
    } catch (cause) {
      if (!silencioso) {
        setError(
          cause instanceof Error
            ? cause.message
            : "No se pudo verificar el pago con MercadoPago."
        );
      }
    } finally {
      if (!silencioso) setBusy(false);
    }
  }

  useEffect(() => {
    if (!valido || checkout?.estado !== "pendiente") return;
    let intentos = 0;
    const timer = window.setInterval(() => {
      intentos += 1;
      if (intentos > 20) {
        window.clearInterval(timer);
        return;
      }
      void verificar(true);
    }, 8000);
    return () => window.clearInterval(timer);
    // Solo se reprograma cuando cambia el estado del checkout.
  }, [checkout?.estado, idCheckout, valido]);

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <div>
        <h1 className="text-3xl font-bold">Resultado del cobro</h1>
        <p className="mt-1 text-muted-foreground">
          Estado informado por la conciliación de MercadoPago.
        </p>
      </div>

      {!valido ? (
        <Card>
          <CardContent className="py-8 text-center text-muted-foreground">
            El enlace no incluye un checkout válido.
          </CardContent>
        </Card>
      ) : (
        <Card>
          <CardHeader>
            <CardTitle>Checkout #{idCheckout}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {loading ? (
              <p className="text-sm text-muted-foreground">
                Consultando el estado del pago…
              </p>
            ) : checkout ? (
              <>
                <dl className="grid gap-x-4 gap-y-3 sm:grid-cols-2">
                  <div>
                    <dt className="text-sm text-muted-foreground">Comprobante</dt>
                    <dd className="font-mono text-sm">
                      {checkout.numero_comprobante ?? checkout.id_comprobante_venta}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-sm text-muted-foreground">Monto</dt>
                    <dd className="font-medium">
                      {formatMoney(Number(checkout.monto))} {checkout.moneda}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-sm text-muted-foreground">Estado</dt>
                    <dd className="font-medium">{estados[checkout.estado]}</dd>
                  </div>
                  <div>
                    <dt className="text-sm text-muted-foreground">
                      Estado en MercadoPago
                    </dt>
                    <dd>{checkout.ultimo_estado_mp ?? "—"}</dd>
                  </div>
                </dl>

                <p className={claseEstado(checkout.estado)} role="status">
                  {descripciones[checkout.estado]}
                </p>

                {checkout.estado !== "conciliado" &&
                  checkout.estado !== "anulado" && (
                    <Button disabled={busy} onClick={() => void verificar()}>
                      {busy ? "Verificando…" : "Verificar pago"}
                    </Button>
                  )}
              </>
            ) : (
              <p className="text-sm text-muted-foreground">
                No se encontró el checkout.
              </p>
            )}

            {error && (
              <p className="text-sm text-destructive" role="alert">
                {error}
              </p>
            )}

            <div className="flex flex-wrap gap-2">
              <Link to="/payments" className={buttonVariants({ variant: "outline" })}>
                Volver a pagos
              </Link>
              <Button variant="default" disabled={loading} onClick={() => void cargar()}>
                Actualizar estado
              </Button>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
