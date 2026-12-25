/** Botón «Instalar RMV Capital»: Android/Chrome y PC usan el instalador del navegador; iPhone muestra cómo agregarla a inicio. */
import { useEffect, useState } from "react";

type EventoInstalar = Event & { prompt: () => Promise<void>; userChoice: Promise<{ outcome: string }> };

export function BotonInstalar({ compacto = false }: { compacto?: boolean }) {
  const [evento, setEvento] = useState<EventoInstalar | null>(null);
  const [instalada, setInstalada] = useState(false);
  const [ayuda, setAyuda] = useState<string | null>(null);
  const esIOS = typeof navigator !== "undefined" && /iphone|ipad|ipod/i.test(navigator.userAgent);

  useEffect(() => {
    const standalone = window.matchMedia?.("(display-mode: standalone)").matches || (navigator as unknown as { standalone?: boolean }).standalone;
    if (standalone) setInstalada(true);
    const al = (e: Event) => { e.preventDefault(); setEvento(e as EventoInstalar); };
    const hecho = () => setInstalada(true);
    window.addEventListener("beforeinstallprompt", al);
    window.addEventListener("appinstalled", hecho);
    if ("serviceWorker" in navigator) {
      navigator.serviceWorker.register(import.meta.env.BASE_URL + "sw.js", { scope: import.meta.env.BASE_URL }).catch(() => undefined);
    }
    return () => { window.removeEventListener("beforeinstallprompt", al); window.removeEventListener("appinstalled", hecho); };
  }, []);

  async function instalar() {
    if (evento) {
      await evento.prompt();
      const r = await evento.userChoice.catch(() => ({ outcome: "" }));
      if (r.outcome === "accepted") setInstalada(true);
      setEvento(null);
      return;
    }
    if (esIOS) setAyuda("En iPhone: toca el botón Compartir (el cuadro con la flecha hacia arriba) y luego «Agregar a inicio».");
    else setAyuda("En Chrome: abre el menú ⋮ y elige «Instalar aplicación» o «Agregar a pantalla principal». En PC: usa el ícono de instalar en la barra de direcciones.");
  }

  if (instalada) return compacto ? null : <p className="text-center text-xs text-[#00d4aa]">✓ RMV Capital está instalada en este dispositivo</p>;
  return (
    <div className={compacto ? "" : "flex flex-col gap-2"}>
      <button type="button" onClick={instalar} data-testid="instalar-rmv"
        className="flex h-11 w-full items-center justify-center gap-2 rounded-lg border border-[#e0b15c]/60 bg-[#e0b15c]/10 text-sm font-semibold text-[#e0b15c]">
        ⬇ Instalar RMV Capital
      </button>
      {ayuda ? <p className="text-center text-xs text-fg-muted" role="status">{ayuda}</p> : null}
    </div>
  );
}
