import { AlertTriangle } from "lucide-react";
import { ETIQUETA_DEMO, modoSinApi } from "@/lib/banca/modo";
import { cn } from "@/lib/utils";

/** Aviso visible cuando los saldos y movimientos son de demostración local. */
export function AvisoDemo({ className, compacto = false }: { className?: string; compacto?: boolean }) {
  if (!modoSinApi()) return null;
  return (
    <div
      role="status"
      data-testid="aviso-demo"
      className={cn(
        "flex items-start gap-3 rounded-xl border border-[#e0b15c]/40 bg-[#e0b15c]/10 px-3 py-2.5 text-left",
        className,
      )}
    >
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-[#e0b15c]" aria-hidden="true" />
      <div className="min-w-0">
        <p className="text-[11px] font-semibold tracking-[0.16em] text-[#e0b15c] uppercase">{ETIQUETA_DEMO}</p>
        {compacto ? null : (
          <p className="mt-1 text-xs leading-relaxed text-fg-muted">
            Los saldos, tarjetas y movimientos de esta vista son de demostración local. No hay un proveedor SPEI
            regulado conectado y el dinero no se mueve. SPEI_AUTO_EXECUTE permanece apagado.
          </p>
        )}
      </div>
    </div>
  );
}
