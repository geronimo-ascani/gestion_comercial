import { useEffect, useState } from "react";
import { CheckCircle2, Copy, Loader2, QrCode, RefreshCw } from "lucide-react";

import { Button } from "~/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "~/components/ui/dialog";
import { formatMoney } from "~/lib/currency";
import type { Invoice } from "./payments-types";
import {
  conciliarCheckoutMercadoPago,
  crearCheckoutMercadoPago,
  type MpCheckoutApi,
} from "./mercadopago-api";

type Props = {
  invoice: Invoice | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onConciliado: () => void;
};

const estadoTexto: Record<MpCheckoutApi["estado"], string> = {
  pendiente: "Pendiente de pago",
  conciliado: "Pago acreditado",
  rechazado: "Pago rechazado",
  fallido: "No se pudo generar el cobro",
  anulado: "Cobro reemplazado",
};

function qrSrc(url: string): string {
  return `https://api.qrserver.com/v1/create-qr-code/?size=260x260&margin=10&data=${encodeURIComponent(url)}`;
}

export function MercadoPagoQrDialog({
  invoice,
  open,
  onOpenChange,
  onConciliado,
}: Props) {
  const [checkout, setCheckout] = useState<MpCheckoutApi | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!open || !invoice) return;
    let active = true;
    setCheckout(null);
    setError(null);
    setCopied(false);
    setLoading(true);
    void crearCheckoutMercadoPago(invoice.id)
      .then((res) => {
        if (active) setCheckout(res);
      })
      .catch((e: unknown) => {
        if (active) setError(e instanceof Error ? e.message : "No se pudo generar el cobro.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [open, invoice?.id]);

  useEffect(() => {
    if (!open || !checkout || checkout.estado !== "pendiente") return;
    const timer = window.setInterval(() => {
      void conciliarCheckoutMercadoPago(checkout.id_checkout)
        .then((res) => {
          setCheckout(res);
          if (res.estado === "conciliado") onConciliado();
        })
        .catch(() => undefined);
    }, 8000);
    return () => window.clearInterval(timer);
  }, [open, checkout?.id_checkout, checkout?.estado, onConciliado]);

  async function verificar() {
    if (!checkout) return;
    setBusy(true);
    setError(null);
    try {
      const res = await conciliarCheckoutMercadoPago(checkout.id_checkout);
      setCheckout(res);
      if (res.estado === "conciliado") onConciliado();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "No se pudo verificar el cobro.");
    } finally {
      setBusy(false);
    }
  }

  async function copiar() {
    if (!checkout?.checkout_url) return;
    try {
      await navigator.clipboard.writeText(checkout.checkout_url);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setError("No se pudo copiar el enlace.");
    }
  }

  const conciliado = checkout?.estado === "conciliado";

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <QrCode className="size-5" />
            Cobro con MercadoPago
          </DialogTitle>
          <DialogDescription>
            Mostrá este QR al cliente para que lo escanee con la app de Mercado Pago.
            La conciliación se registra automáticamente cuando se aprueba el pago.
          </DialogDescription>
        </DialogHeader>

        {loading ? (
          <div className="flex items-center justify-center gap-2 py-10 text-sm text-muted-foreground">
            <Loader2 className="size-4 animate-spin" /> Generando cobro...
          </div>
        ) : error && !checkout ? (
          <p className="text-sm text-destructive" role="alert">{error}</p>
        ) : checkout ? (
          <div className="space-y-4">
            <div className="rounded-lg border bg-muted/20 p-4 text-center">
              <p className="text-sm text-muted-foreground">Monto a cobrar</p>
              <p className="text-2xl font-bold">{formatMoney(Number(checkout.monto))}</p>
              <p className="mt-1 text-xs text-muted-foreground">
                Comprobante {checkout.numero_comprobante ?? checkout.id_comprobante_venta}
              </p>
            </div>

            {checkout.checkout_url && !conciliado ? (
              <div className="flex justify-center">
                <img
                  src={qrSrc(checkout.checkout_url)}
                  alt="QR de cobro MercadoPago"
                  width={260}
                  height={260}
                  className="rounded-lg border bg-white p-2"
                />
              </div>
            ) : null}

            <div
              className={
                conciliado
                  ? "rounded-lg bg-emerald-500/10 px-4 py-3 text-sm text-emerald-700"
                  : "rounded-lg bg-amber-500/10 px-4 py-3 text-sm text-amber-800"
              }
              role="status"
            >
              <div className="flex items-center gap-2 font-medium">
                {conciliado ? <CheckCircle2 className="size-4" /> : <RefreshCw className={busy ? "size-4 animate-spin" : "size-4"} />}
                {estadoTexto[checkout.estado]}
              </div>
              <p className="mt-1">
                {conciliado
                  ? "El cobro fue conciliado y el saldo del comprobante ya se actualizó."
                  : "Cuando el cliente pague, el sistema lo detectará automáticamente. También podés verificar manualmente."}
              </p>
            </div>

            {error && <p className="text-sm text-destructive" role="alert">{error}</p>}
          </div>
        ) : null}

        <DialogFooter className="gap-2 sm:justify-between">
          <div className="flex gap-2">
            {checkout?.checkout_url && !conciliado && (
              <Button type="button" variant="outline" onClick={() => void copiar()}>
                <Copy />
                {copied ? "Copiado" : "Copiar enlace"}
              </Button>
            )}
          </div>
          <div className="flex gap-2">
            {checkout && !conciliado && (
              <Button type="button" variant="default" disabled={busy} onClick={() => void verificar()}>
                {busy ? <Loader2 className="size-4 animate-spin" /> : <RefreshCw />}
                Verificar pago
              </Button>
            )}
            <Button type="button" variant={conciliado ? "default" : "outline"} onClick={() => onOpenChange(false)}>
              {conciliado ? "Cerrar" : "Cancelar"}
            </Button>
          </div>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
