/**
 * Entrada del SITIO ESTÁTICO (GitHub Pages). Sin TanStack Start ni servidor:
 * React + las mismas vistas (Tesorería Bitcoin, Banca, APY Fast).
 * Navegación con "#/..." (src/lib/rutas.ts) para que funcione al recargar.
 * Se construye con:  npm run build:pages   →  carpeta sitio/
 */
import { StrictMode, useEffect, useState, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { NexusApp } from "@/components/nexus/shell";
import { RegistroApp } from "@/components/registro/registro-app";
import { BotonInstalar } from "@/components/registro/instalar";
import { TerminalOperaciones } from "@/components/operaciones/terminal-operaciones";
import "@/styles.css";

function Proveedores({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: { retry: 1, refetchOnWindowFocus: false, staleTime: 15_000 },
        },
      }),
  );
  return (
    <QueryClientProvider client={client}>
      <TooltipProvider>
        {children}
        <Toaster />
      </TooltipProvider>
    </QueryClientProvider>
  );
}

function esOperaciones() {
  return typeof location !== "undefined" && /^#\/operaciones(\/|$|\?)/.test(location.hash);
}

function esRegistro() {
  return typeof location !== "undefined" && /^#\/registro(\/|$)/.test(location.hash);
}

function Raiz() {
  const [registro, setRegistro] = useState(esRegistro);
  const [operaciones, setOperaciones] = useState(esOperaciones);
  useEffect(() => {
    const f = () => { setRegistro(esRegistro()); setOperaciones(esOperaciones()); };
    window.addEventListener("hashchange", f);
    return () => window.removeEventListener("hashchange", f);
  }, []);
  if (operaciones) return <TerminalOperaciones />;
  if (registro) return <RegistroApp />;
  return (
    <>
      <NexusApp />
      <div className="fixed top-2 right-2 z-50 w-40 opacity-90" data-testid="instalar-flotante">
        <BotonInstalar compacto />
      </div>
    </>
  );
}

createRoot(document.getElementById("raiz")!).render(
  <StrictMode>
    <Proveedores>
      <Raiz />
    </Proveedores>
  </StrictMode>,
);
