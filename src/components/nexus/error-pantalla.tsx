import { Component, type ErrorInfo, type ReactNode } from "react";
import { LogOut, RotateCcw } from "lucide-react";

/** Mensaje técnico breve (sin pila) para diagnosticar en pantalla. */
export function mensajeTecnico(error: unknown): string {
  const bruto = error instanceof Error ? `${error.name}: ${error.message}` : String(error ?? "error desconocido");
  return bruto.replace(/\s+/g, " ").trim().slice(0, 220);
}

/**
 * Si una vista falla al pintar (dato nulo, excepción), no dejar la página
 * en negro: mostrar el nombre de la vista, un mensaje técnico breve y
 * permitir salir o recargar.
 */
export class ErrorPantalla extends Component<
  { children: ReactNode; vista?: string; compacto?: boolean; onSalir?: () => void },
  { fallo: boolean; mensaje: string }
> {
  state = { fallo: false, mensaje: "" };

  static getDerivedStateFromError(error: Error) {
    return { fallo: true, mensaje: mensajeTecnico(error) };
  }

  componentDidCatch(_error: Error, _info: ErrorInfo) {
    /* el aviso en pantalla basta para diagnosticar */
  }

  render() {
    if (!this.state.fallo) return this.props.children;
    const vista = this.props.vista?.trim() || "vista";
    return (
      <div
        className={
          this.props.compacto
            ? "flex min-h-[16rem] flex-col items-center justify-center gap-4 px-5 py-8 text-center"
            : "nexus-grid nexus-vignette flex min-h-dvh flex-col items-center justify-center gap-4 px-5 text-center"
        }
        role="alert"
      >
        <p className="text-lg font-semibold text-fg">La pantalla no pudo abrirse</p>
        <p className="text-sm font-medium text-fg">Vista: {vista}</p>
        {this.state.mensaje ? (
          <p className="max-w-md font-mono text-xs break-words text-fg-muted">{this.state.mensaje}</p>
        ) : null}
        <p className="max-w-sm text-sm text-fg-muted">
          Recarga la página o pulsa Salir e inicia sesión de nuevo.
        </p>
        <div className="flex flex-wrap items-center justify-center gap-2">
          <button
            type="button"
            onClick={() => location.reload()}
            className="flex h-10 items-center gap-1.5 rounded-lg border border-border px-4 text-sm text-fg hover:bg-surface"
          >
            <RotateCcw className="size-3.5" /> Recargar
          </button>
          {this.props.onSalir ? (
            <button
              type="button"
              onClick={() => {
                this.props.onSalir?.();
                this.setState({ fallo: false, mensaje: "" });
              }}
              className="flex h-10 items-center gap-1.5 rounded-lg border border-border px-4 text-sm text-fg-muted hover:text-fg"
            >
              <LogOut className="size-3.5" /> Salir
            </button>
          ) : null}
        </div>
      </div>
    );
  }
}

/**
 * Si una tarjeta falla (dato raro de la API), el error se queda en la tarjeta
 * y no tumba la vista entera.
 */
export class ErrorTarjeta extends Component<
  { children: ReactNode; nombre: string },
  { error: Error | null }
> {
  state: { error: Error | null } = { error: null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="rounded-xl border border-[rgba(239,68,68,0.35)] bg-[rgba(239,68,68,0.08)] px-4 py-3" role="alert">
        <p className="text-sm font-medium text-fg">No se pudo mostrar: {this.props.nombre}</p>
        <p className="mt-1 font-mono text-xs break-words text-fg-muted">{mensajeTecnico(this.state.error)}</p>
      </div>
    );
  }
}
