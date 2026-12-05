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
};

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

  async function verificar() {
    setBusy(true);
    setError(null);
    try {
      setCheckout(await conciliarCheckoutMercadoPago(idCheckout));
    } catch (cause) {
      setError(
        cause instanceof Error
          ? cause.message
          : "No se pudo verificar el pago con MercadoPago."
      );
    } finally {
      setBusy(false);
    }
  }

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

                <p
                  className={
                    checkout.estado === "conciliado"
                      ? "rounded-lg bg-emerald-500/10 px-4 py-3 text-sm text-emerald-700"
                      : checkout.estado === "pendiente"
                        ? "rounded-lg bg-amber-500/10 px-4 py-3 text-sm text-amber-700"
                        : "rounded-lg bg-destructive/10 px-4 py-3 text-sm text-destructive"
                  }
                  role="status"
                >
                  {checkout.estado === "conciliado"
                    ? "El cobro quedó registrado y ya impacta el saldo del comprobante."
                    : checkout.estado === "pendiente"
                      ? "La notificación de MercadoPago todavía no se concilió. Podés verificarlo ahora o esperar al procesamiento automático."
                      : "El cobro no se registró. Si ya pagaste, contactá al administrador."}
                </p>

                {checkout.estado === "pendiente" && (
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
              <Button variant="ghost" disabled={loading} onClick={() => void cargar()}>
                Actualizar estado
              </Button>
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
