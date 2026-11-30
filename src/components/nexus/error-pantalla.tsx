import { Component, type ReactNode } from "react";
import { LogOut, RotateCcw } from "lucide-react";

/**
 * Si una vista falla al pintar (dato nulo, excepción), no dejar la página
 * en negro: mostrar un aviso y permitir salir o recargar.
 */
export class ErrorPantalla extends Component<
  { children: ReactNode; onSalir?: () => void },
  { fallo: boolean }
> {
  state = { fallo: false };

  static getDerivedStateFromError() {
    return { fallo: true };
  }

  render() {
    if (!this.state.fallo) return this.props.children;
    return (
      <div className="nexus-grid nexus-vignette flex min-h-dvh flex-col items-center justify-center gap-4 px-5 text-center">
        <p className="text-lg font-semibold text-fg">La pantalla no pudo abrirse</p>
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
                this.setState({ fallo: false });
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
