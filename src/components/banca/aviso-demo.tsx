import { AlertTriangle } from "lucide-react";
import { ETIQUETA_SIN_API, modoSinApi } from "@/lib/banca/modo";
import { cn } from "@/lib/utils";

/** Aviso visible cuando la Banca opera en modo local, sin conexión a la API. */
export function AvisoDemo({ className, compacto = false }: { className?: string; compacto?: boolean }) {
  if (!modoSinApi()) return null;
  return (
    <div
      role="status"
      data-testid="aviso-sin-api"
      className={cn(
        "flex items-start gap-3 rounded-xl border border-[#e0b15c]/40 bg-[#e0b15c]/10 px-3 py-2.5 text-left",
        className,
      )}
    >
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-[#e0b15c]" aria-hidden="true" />
      <div className="min-w-0">
        <p className="text-[11px] font-semibold tracking-[0.16em] text-[#e0b15c] uppercase">{ETIQUETA_SIN_API}</p>
        {compacto ? null : (
          <p className="mt-1 text-xs leading-relaxed text-fg-muted">
            Los saldos y movimientos de esta vista quedan en el libro local. No hay un proveedor SPEI regulado
            conectado y el dinero no se mueve. SPEI_AUTO_EXECUTE permanece apagado.
          </p>
        )}
      </div>
    </div>
  );
}
