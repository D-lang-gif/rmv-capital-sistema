import { useEffect, useState } from "react";
import {
  BookOpen,
  Fingerprint,
  Landmark,
  LayoutDashboard,
  LogOut,
  MonitorSmartphone,
  Menu,
  ScrollText,
  Search,
  Wallet,
  Waves,
  Zap,
} from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { VERSION } from "@/lib/nexus/config";
import { formatHeight, formatUsd } from "@/lib/nexus/format";
import { useNetwork } from "@/lib/nexus/queries";
import { SESSION_KEY, useNexusStore } from "@/lib/nexus/store";
import { CREDENCIAL } from "@/lib/acceso/credencial";
import { BancaView } from "@/components/banca/banca";
import { AfiliadoApp } from "@/components/banca/afiliado";
import { afiliadoApi, tokenAfiliado, guardarTokenAfiliado } from "@/lib/banca/afiliado";
import { useUsuariosStore } from "@/lib/banca/usuarios";
import { auth, db } from "@/lib/firebase/app";
import { signOut } from "firebase/auth";
import { doc, getDoc } from "firebase/firestore";
import { ApyFastView } from "@/components/apy/apy-fast";
import { EscritorioView } from "@/components/escritorio/escritorio";
import type { NexusView } from "@/lib/nexus/types";
import { useRutaHash } from "@/lib/rutas";
import { ETIQUETA_CONECTADO, ETIQUETA_SIN_API, ETIQUETA_SIN_SERVIDOR, modoSinApi } from "@/lib/banca/modo";
import { apiActiva, sondearSalud } from "@/lib/banca/api";
import { AvisoDemo } from "@/components/banca/aviso-demo";
import { ExplorerView } from "./explorer";
import { IdentityView } from "./identity";
import { JournalView } from "./journal";
import { LiveRail } from "./live-rail";
import { ErrorPantalla } from "./error-pantalla";

import { LoginScreen } from "./login-screen";
import { LOGO_ESCUDO, MARCA } from "./marca";
import { TestimonioView } from "./testimonio";
import { OverviewView } from "./overview";
import { WalletsView } from "./wallets";
import { WhalesView } from "./whales";

const NAV: Array<{ id: NexusView; label: string; icon: typeof LayoutDashboard; grupo: string }> = [
  { id: "escritorio", label: "Escritorio", icon: MonitorSmartphone, grupo: "Principal" },
  { id: "banca", label: "Banca", icon: Landmark, grupo: "Principal" },
  { id: "overview", label: "Mesa", icon: LayoutDashboard, grupo: "Tesorería" },
  { id: "wallets", label: "Libro", icon: Wallet, grupo: "Tesorería" },
  { id: "journal", label: "Anotaciones", icon: BookOpen, grupo: "Tesorería" },
  { id: "explorer", label: "Explorador", icon: Search, grupo: "Tesorería" },
  { id: "whales", label: "Observatorio", icon: Waves, grupo: "Tesorería" },
  { id: "identity", label: "Identidad", icon: Fingerprint, grupo: "Tesorería" },
  { id: "apy", label: "APY Fast", icon: Zap, grupo: "Herramientas" },
  { id: "testimonio", label: "Testimonio", icon: ScrollText, grupo: "Herramientas" },
];

const MOVIL: NexusView[] = ["escritorio", "banca", "overview", "apy"];

function etiquetaVista(view: NexusView): string {
  return NAV.find((n) => n.id === view)?.label || view;
}

export function NexusApp() {
  const authed = useNexusStore((s) => s.authed);
  const rol = useNexusStore((s) => s.rol);
  const usuarioId = useNexusStore((s) => s.usuarioId);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    // Mantiene la sesión al recargar la pestaña (se borra al cerrar el navegador o con "Salir").
    let vivo = true;
    (async () => {
      try {
        // Si Firebase no responde, no dejar la página en negro.
        await Promise.race([
          auth.authStateReady(),
          new Promise<void>((r) => setTimeout(r, 8000)),
        ]);
        const ses = sessionStorage.getItem(SESSION_KEY);
        if (!useNexusStore.getState().authed) {
          // La marca local "1" no es una credencial: exige volver a verificar usuario y contraseña.
          if (ses === "1") sessionStorage.removeItem(SESSION_KEY);
          else if (ses?.startsWith("a:")) {
            const usuario = ses.slice(2);
            const tok = tokenAfiliado();
            if (tok && usuario) {
              try {
                const st = await afiliadoApi.status();
                if (st.estado === "activa") {
                  useNexusStore.setState({ authed: true, rol: "usuario", usuarioId: st.usuario || usuario });
                } else {
                  guardarTokenAfiliado(null);
                  sessionStorage.removeItem(SESSION_KEY);
                }
              } catch {
                guardarTokenAfiliado(null);
                sessionStorage.removeItem(SESSION_KEY);
              }
            } else {
              sessionStorage.removeItem(SESSION_KEY);
            }
          } else if (ses?.startsWith("u:")) {
            const uid = ses.slice(2);
            // Solo si la sesión de nube es la misma y el usuario sigue activo (no dado de baja).
            const perfil = auth.currentUser?.uid === uid ? await getDoc(doc(db, "usuarios", uid)).catch(() => null) : null;
            if (perfil?.exists() && perfil.data().estado === "activa") {
              useNexusStore.setState({ authed: true, rol: "usuario", usuarioId: uid });
            } else {
              sessionStorage.removeItem(SESSION_KEY);
              await signOut(auth).catch(() => {});
            }
          }
        }
      } catch {
        /* sin almacenamiento */
      }
      if (vivo) setReady(true);
    })();
    return () => {
      vivo = false;
    };
  }, []);
  // Escucha en vivo de Firestore según el rol de la sesión.
  useEffect(() => {
    if (!authed) return;
    useUsuariosStore.getState().iniciar(rol, usuarioId);
    return () => useUsuariosStore.getState().detener();
  }, [authed, rol, usuarioId]);
  if (!ready) {
    return (
      <div className="nexus-grid nexus-vignette flex min-h-dvh flex-col items-center justify-center gap-3 px-5">
        <p className="text-sm text-fg-muted">Cargando sesión…</p>
      </div>
    );
  }
  if (!authed) return <LoginScreen />;
  return (
    <ErrorPantalla vista={rol === "usuario" ? "Afiliado" : "aplicación"} onSalir={() => useNexusStore.getState().logout()}>
      {rol === "usuario" ? <AfiliadoApp /> : <NexusShell />}
    </ErrorPantalla>
  );
}

function NexusShell() {
  const view = useNexusStore((s) => s.view);
  const setView = useNexusStore((s) => s.setView);
  const logout = useNexusStore((s) => s.logout);
  const network = useNetwork();
  useRutaHash();
  const [menu, setMenu] = useState(false);
  const [clock, setClock] = useState(() => new Date());
  const [apiTxt, setApiTxt] = useState(ETIQUETA_SIN_API);

  useEffect(() => {
    const id = window.setInterval(() => setClock(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);

  useEffect(() => {
    const sync = () => {
      if (!apiActiva()) {
        setApiTxt(ETIQUETA_SIN_API);
        return;
      }
      void sondearSalud().then((s) => {
        setApiTxt(s.estado === "en_linea" ? ETIQUETA_CONECTADO : ETIQUETA_SIN_SERVIDOR);
      });
    };
    sync();
    window.addEventListener("storage", sync);
    const id = window.setInterval(sync, 8000);
    return () => {
      window.removeEventListener("storage", sync);
      window.clearInterval(id);
    };
  }, [view]);

  const snap = network.data;
  const online = snap?.online ?? false;
  const sinApi = modoSinApi();

  return (
    <div className="flex min-h-dvh flex-col text-fg">
      <div className="h-px bg-gradient-to-r from-[#00d4aa] to-[#00a3e0] opacity-70" />
      <header className="sticky top-0 z-30 flex items-center gap-3 border-b border-border bg-bg-elevated/90 px-3 py-3 backdrop-blur-md sm:px-5">
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          className="lg:hidden"
          aria-label="Menú"
          onClick={() => setMenu(true)}
        >
          <Menu />
        </Button>
        <img src={LOGO_ESCUDO} alt="RMV" width={36} height={36} className="size-9 rounded-md border border-[#e0b15c]/40" />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-baseline gap-2">
            <span className="text-gradient text-lg leading-none font-extrabold tracking-tight">RMV Capital</span>
            <span className="hidden font-mono text-[10px] text-fg-subtle sm:inline">v{VERSION}</span>
          </div>
          <p className="truncate text-[11px] text-fg-muted">{MARCA}</p>
        </div>
        <div className="hidden items-center gap-3 md:flex">
          <div className="text-right">
            <div className="font-mono text-sm tabular text-bitcoin">{formatUsd(snap?.usd ?? null)}</div>
            <div className="font-mono text-[11px] text-fg-subtle tabular">blk {formatHeight(snap?.height ?? null)}</div>
          </div>
        </div>
        <Badge variant={sinApi ? "warning" : "success"} className="hidden max-w-[14rem] truncate sm:inline-flex">
          {apiTxt}
        </Badge>
        <Button type="button" variant="ghost" size="sm" onClick={logout} className="hidden sm:inline-flex">
          <LogOut />
          Salir
        </Button>
      </header>

      <div className="flex min-h-0 flex-1">
        <nav className="hidden w-60 shrink-0 flex-col border-r border-border bg-bg-elevated/60 p-3 lg:flex">
          <NavList view={view} onSelect={(id) => setView(id)} />
        </nav>

        <div className="flex min-w-0 flex-1 flex-col">
          <main className="min-h-0 flex-1 overflow-y-auto px-4 py-5 pb-24 sm:px-6 lg:pb-5">
            {sinApi ? <AvisoDemo className="mb-4" /> : null}
            <ErrorPantalla vista={etiquetaVista(view)} compacto onSalir={logout}>
              <ViewBody view={view} />
            </ErrorPantalla>
          </main>
        </div>

        {view !== "escritorio" && view !== "banca" && view !== "apy" && view !== "testimonio" ? (
          <div className="hidden w-72 shrink-0 xl:block">
            <LiveRail />
          </div>
        ) : null}
      </div>

      <nav
        className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-4 border-t border-border bg-bg-elevated/95 px-1 py-1 backdrop-blur-md lg:hidden"
        aria-label="Navegación principal"
      >
        {MOVIL.map((id) => {
          const item = NAV.find((n) => n.id === id)!;
          const active = item.id === view;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setView(item.id)}
              className={`flex min-h-12 flex-col items-center justify-center gap-0.5 rounded-md text-[11px] ${
                active ? "text-accent" : "text-fg-muted"
              }`}
            >
              <item.icon className="size-4" />
              {item.label}
            </button>
          );
        })}
      </nav>

      <footer className="hidden items-center gap-3 border-t border-border bg-bg-elevated/80 px-4 py-2 text-[11px] lg:flex">
        <Badge variant={online ? "success" : "danger"}>{online ? "Bitcoin mainnet en línea" : "Bitcoin sin datos"}</Badge>
        <Badge variant={sinApi ? "warning" : "success"}>{apiTxt}</Badge>
        <span className="hidden text-fg-muted sm:inline">{CREDENCIAL.usuario}</span>
        <span className="ml-auto font-mono tabular text-fg-subtle">
          {clock.toLocaleTimeString("es-MX", { hour12: false })}
        </span>
      </footer>

      <Sheet open={menu} onOpenChange={setMenu}>
        <SheetContent side="left">
          <SheetHeader>
            <SheetTitle>RMV Capital</SheetTitle>
          </SheetHeader>
          <NavList
            view={view}
            onSelect={(id) => {
              setView(id);
              setMenu(false);
            }}
          />
          <Button
            type="button"
            variant="outline"
            className="mt-auto"
            onClick={() => {
              setMenu(false);
              logout();
            }}
          >
            <LogOut />
            Salir
          </Button>
        </SheetContent>
      </Sheet>
    </div>
  );
}

function NavList({
  view,
  onSelect,
}: {
  view: NexusView;
  onSelect: (id: NexusView) => void;
}) {
  const grupos = [...new Set(NAV.map((n) => n.grupo))];
  return (
    <div className="flex flex-col gap-4">
      {grupos.map((grupo) => (
        <div key={grupo}>
          <p className="px-2 pb-2 text-[10px] tracking-[0.18em] text-fg-subtle uppercase">{grupo}</p>
          <ul className="flex flex-col gap-1">
            {NAV.filter((n) => n.grupo === grupo).map((item) => {
              const active = item.id === view;
              return (
                <li key={item.id}>
                  <button
                    type="button"
                    onClick={() => onSelect(item.id)}
                    className={`flex h-11 w-full items-center gap-2 rounded-md px-3 text-sm ${
                      active ? "bg-surface-2 text-fg" : "text-fg-muted hover:bg-surface hover:text-fg"
                    }`}
                  >
                    <item.icon className="size-4" />
                    {item.label}
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      ))}
    </div>
  );
}

function ViewBody({ view }: { view: NexusView }) {
  switch (view) {
    case "escritorio":
      return <EscritorioView />;
    case "overview":
      return <OverviewView />;
    case "wallets":
      return <WalletsView />;
    case "journal":
      return <JournalView />;
    case "explorer":
      return <ExplorerView />;
    case "whales":
      return <WhalesView />;
    case "identity":
      return <IdentityView />;
    case "banca":
      return <BancaView />;
    case "apy":
      return <ApyFastView />;
    case "testimonio":
      return <TestimonioView />;
  }
}
