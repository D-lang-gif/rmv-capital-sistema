/**
 * Entrada unificada de RMV Capital.
 * Hash routing (#/escritorio, #/banca/spei, …) para recargar sin perder la sección.
 */
import { StrictMode, useState, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { NexusApp } from "@/components/nexus/shell";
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

const raiz = document.getElementById("raiz");
if (!raiz) throw new Error("No se encontró el nodo #raiz");

createRoot(raiz).render(
  <StrictMode>
    <Proveedores>
      <NexusApp />
    </Proveedores>
  </StrictMode>,
);
