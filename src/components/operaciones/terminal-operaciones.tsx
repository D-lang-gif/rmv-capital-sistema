/**
 * Terminal de Operaciones (#/operaciones) · consola privada del administrador de RMV Capital.
 * Solo se abre con usuario y contraseña de administrador (POST /api/login). El token vive solo en
 * memoria/sessionStorage de la pestaña y se cierra solo al vencer. No es una terminal del teléfono:
 * cada comando llama únicamente a una ruta fija de la API de RMV por el relé de Cloudflare.
 */
import { FormEvent, KeyboardEvent, useEffect, useRef, useState } from "react";
import { ErrorRmv, esRolAdmin, iniciarSesionAdmin } from "@/lib/banca/registro-seguro";
import {
  borrarSesionTerminal, ejecutarComando, esNo, esSi, expiraToken, guardarSesionTerminal, leerSesionTerminal,
  lineasAyuda, type Linea, type Pendiente, type SesionTerminal, type Tono,
} from "@/lib/banca/terminal-operaciones";

const AVISO_EXPIRADA = "Tu sesión de administrador expiró, entra de nuevo";
const PROMPT = "rmv@soberano:~$";

const COLOR: Record<Tono, string> = {
  normal: "text-[#d6e2f0]",
  ok: "text-[#00e6b8]",
  error: "text-[#ff6b7a]",
  aviso: "text-[#f0c36a]",
  titulo: "text-[#7cc4ff] font-semibold",
  tenue: "text-[#7f8ea3]",
  entrada: "text-[#ffffff]",
};

const RAPIDOS = ["ayuda", "estado", "registros", "transferir", "payout", "enviar", "proveedores", "retiros", "retiro-token", "cobrar", "interbancaria", "spei", "portal", "cep", "limpiar", "salir"];

function bienvenida(ses: SesionTerminal): Linea[] {
  return [
    { texto: "RMV Capital · Terminal de Operaciones · Banca Soberana", tono: "titulo" },
    { texto: `Conectada al servidor de RMV por el relé de Cloudflare. Sesión: ${ses.usuario} (${ses.rol}).`, tono: "tenue" },
    { texto: "Cada comando llama solo a una ruta fija de la API; no ejecuta nada en el teléfono.", tono: "tenue" },
    ...lineasAyuda(),
    { texto: "" },
  ];
}

export function TerminalOperaciones() {
  const [inicial] = useState(leerSesionTerminal);
  const [ses, setSes] = useState<SesionTerminal | null>(inicial.ses);
  const [avisoLogin, setAvisoLogin] = useState<string | null>(inicial.expirada ? AVISO_EXPIRADA : null);

  useEffect(() => {
    const previo = document.title;
    document.title = "Terminal de Operaciones · RMV Capital";
    return () => { document.title = previo; };
  }, []);

  function cerrar(mensaje: string | null) {
    borrarSesionTerminal();
    setSes(null);
    setAvisoLogin(mensaje);
  }

  if (!ses) return <AccesoTerminal aviso={avisoLogin} onEntrar={(s) => { guardarSesionTerminal(s); setAvisoLogin(null); setSes(s); }} />;
  return <Consola ses={ses} onCerrar={cerrar} />;
}

function AccesoTerminal({ aviso, onEntrar }: { aviso: string | null; onEntrar: (s: SesionTerminal) => void }) {
  const [usuario, setUsuario] = useState("");
  const [clave, setClave] = useState("");
  const [error, setError] = useState<string | null>(aviso);
  const [busy, setBusy] = useState(false);
  useEffect(() => { setError(aviso); }, [aviso]);

  async function entrar(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const u = usuario.trim();
    if (!u || !clave) { setError("Escribe tu usuario y tu contraseña de administrador."); return; }
    setBusy(true);
    try {
      const r = await iniciarSesionAdmin(u, clave);
      if (!r || typeof r.token !== "string" || !r.token) { setError("El servidor no devolvió una sesión. Intenta de nuevo."); return; }
      if (!esRolAdmin(r.rol)) { setError("Ese usuario no es administrador"); return; }
      setClave("");
      onEntrar({ token: r.token, usuario: r.usuario || u, rol: String(r.rol).toLowerCase() });
    } catch (err) {
      if (err instanceof ErrorRmv && err.status === 401) setError("Acceso denegado (401): usuario o contraseña incorrectos.");
      else if (err instanceof ErrorRmv && err.status === 403) setError("Ese usuario no es administrador (403).");
      else if (err instanceof ErrorRmv && err.status === 429) setError("Demasiados intentos. Espera unos minutos e intenta de nuevo.");
      else setError(err instanceof Error ? err.message : "Ocurrió un error.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="flex min-h-screen w-full items-center justify-center bg-[#05080f] px-4 py-8 font-mono text-[#d6e2f0]" data-testid="terminal-login">
      <div className="w-full max-w-md overflow-hidden rounded-xl border border-[#1d2b45] bg-[#0a1020] shadow-[0_0_40px_rgba(0,212,170,0.12)]">
        <div className="flex items-center gap-2 border-b border-[#1d2b45] bg-[#0d1528] px-4 py-2 text-xs">
          <span className="h-3 w-3 rounded-full bg-[#ff5f57]" /><span className="h-3 w-3 rounded-full bg-[#febc2e]" /><span className="h-3 w-3 rounded-full bg-[#28c840]" />
          <span className="ml-2 text-[#7f8ea3]">rmv@soberano — terminal privada</span>
        </div>
        <div className="flex flex-col gap-4 p-5 text-sm">
          <div className="flex items-center gap-3">
            <img src={import.meta.env.BASE_URL + "iconos/icono-192.png"} alt="RMV Capital" width={48} height={48} className="rounded-xl" />
            <div>
              <h1 className="text-lg font-bold text-[#00e6b8]">Terminal de Operaciones</h1>
              <p className="text-xs text-[#7f8ea3]">RMV Capital · acceso solo para el administrador</p>
            </div>
          </div>
          <p className="text-xs"><span className="text-[#00e6b8]">{PROMPT}</span> login --admin</p>
          {error ? <p className="rounded-lg border border-[#f0c36a]/50 bg-[#f0c36a]/10 p-2 text-xs text-[#f0c36a]" role="alert" data-testid="terminal-error">{error}</p> : null}
          <form onSubmit={entrar} className="flex flex-col gap-3" data-testid="terminal-form-login" autoComplete="on">
            <label className="text-xs text-[#9fb0c6]">Usuario
              <input className="mt-1 h-11 w-full rounded-lg border border-[#1d2b45] bg-black/40 px-3 text-sm text-white outline-none focus:border-[#00d4aa]"
                name="username" autoComplete="username" autoCapitalize="none" autoCorrect="off" spellCheck={false}
                value={usuario} onChange={(e) => setUsuario(e.target.value)} data-testid="terminal-usuario" />
            </label>
            <label className="text-xs text-[#9fb0c6]">Contraseña
              <input className="mt-1 h-11 w-full rounded-lg border border-[#1d2b45] bg-black/40 px-3 text-sm text-white outline-none focus:border-[#00d4aa]"
                name="password" type="password" autoComplete="current-password"
                value={clave} onChange={(e) => setClave(e.target.value)} data-testid="terminal-password" />
            </label>
            <button className="h-11 w-full rounded-lg bg-gradient-to-r from-[#00d4aa] to-[#0ea5a0] text-sm font-semibold text-[#04120e] disabled:opacity-50"
              disabled={busy} data-testid="terminal-entrar">{busy ? "Verificando…" : "Entrar a la terminal"}</button>
          </form>
          <a href="#/registro" className="text-center text-[11px] text-[#7f8ea3] underline">Ir al acceso de administrador</a>
        </div>
      </div>
    </main>
  );
}

function Consola({ ses, onCerrar }: { ses: SesionTerminal; onCerrar: (m: string | null) => void }) {
  const [lineas, setLineas] = useState<Linea[]>(() => bienvenida(ses));
  const [texto, setTexto] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [pendiente, setPendiente] = useState<Pendiente | null>(null);
  const historial = useRef<string[]>([]);
  const posHist = useRef<number>(-1);
  const borrador = useRef<string>("");
  const fin = useRef<HTMLDivElement>(null);
  const entrada = useRef<HTMLInputElement>(null);

  // Cierre automático al vencer el token (12 h).
  useEffect(() => {
    const exp = expiraToken(ses.token);
    if (exp === null) return;
    const falta = exp - Date.now();
    if (falta <= 0) { onCerrar(AVISO_EXPIRADA); return; }
    const id = window.setTimeout(() => onCerrar(AVISO_EXPIRADA), Math.min(falta, 2_000_000_000));
    return () => window.clearTimeout(id);
  }, [ses.token]);

  useEffect(() => { fin.current?.scrollIntoView({ block: "end" }); }, [lineas, ocupado]);

  function agregar(ls: Linea[]) { if (ls.length) setLineas((prev) => [...prev, ...ls]); }

  async function correr(linea: string) {
    const limpia = linea.trim();
    agregar([{ texto: `${pendiente ? "¿Confirmas? (si/no)" : PROMPT} ${limpia}`, tono: "entrada" }]);
    if (pendiente) {
      if (esSi(limpia)) {
        const p = pendiente;
        setPendiente(null);
        setOcupado(true);
        try {
          const r = await p.ejecutar();
          agregar(r.lineas);
          if (r.sesionInvalida) { onCerrar(AVISO_EXPIRADA); return; }
        }
        catch (e) { agregar([{ texto: e instanceof Error ? e.message : "Error", tono: "error" }]); }
        finally { setOcupado(false); }
      } else if (esNo(limpia) || !limpia) {
        setPendiente(null);
        agregar([{ texto: "Cancelado. No se hizo ningún cambio.", tono: "tenue" }]);
      } else {
        agregar([{ texto: "Responde si o no.", tono: "aviso" }]);
      }
      return;
    }
    if (!limpia) return;
    if (historial.current[historial.current.length - 1] !== limpia) historial.current.push(limpia);
    posHist.current = -1;
    setOcupado(true);
    try {
      const r = await ejecutarComando(limpia, ses);
      if (r.limpiar) setLineas([]);
      else agregar(r.lineas);
      if (r.pendiente) setPendiente(r.pendiente);
      if (r.salir) { onCerrar(null); return; }
      if (r.sesionInvalida) { onCerrar(AVISO_EXPIRADA); return; }
    } catch (e) {
      agregar([{ texto: e instanceof Error ? e.message : "Error", tono: "error" }]);
    } finally {
      setOcupado(false);
    }
  }

  function enviar(e?: FormEvent) {
    e?.preventDefault();
    if (ocupado) return;
    const l = texto;
    setTexto("");
    void correr(l);
  }

  function tecla(e: KeyboardEvent<HTMLInputElement>) {
    const h = historial.current;
    if (e.key === "ArrowUp") {
      e.preventDefault();
      if (!h.length) return;
      if (posHist.current === -1) { borrador.current = texto; posHist.current = h.length - 1; }
      else if (posHist.current > 0) posHist.current -= 1;
      setTexto(h[posHist.current]);
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      if (posHist.current === -1) return;
      if (posHist.current < h.length - 1) { posHist.current += 1; setTexto(h[posHist.current]); }
      else { posHist.current = -1; setTexto(borrador.current); }
    } else if (e.key === "l" && e.ctrlKey) {
      e.preventDefault();
      setLineas([]);
    }
  }

  function rapido(c: string) {
    if (ocupado) return;
    if (pendiente && c !== "salir") return;
    void correr(c);
    entrada.current?.focus();
  }

  return (
    <main className="flex h-[100dvh] w-full flex-col bg-[#05080f] font-mono text-[12.5px] text-[#d6e2f0] sm:text-sm" data-testid="terminal-consola"
      onClick={() => { if (window.getSelection()?.isCollapsed) entrada.current?.focus(); }}>
      <header className="flex items-center gap-2 border-b border-[#1d2b45] bg-[#0d1528] px-3 py-2 text-xs">
        <span className="h-3 w-3 rounded-full bg-[#ff5f57]" /><span className="h-3 w-3 rounded-full bg-[#febc2e]" /><span className="h-3 w-3 rounded-full bg-[#28c840]" />
        <span className="ml-2 truncate text-[#7f8ea3]">Terminal de Operaciones</span>
        <span className="ml-auto truncate text-[#00e6b8]" data-testid="terminal-sesion">{ses.usuario}</span>
        <button type="button" className="rounded border border-[#1d2b45] px-2 py-0.5 text-[#9fb0c6]" onClick={() => onCerrar(null)} data-testid="terminal-salir">Salir</button>
      </header>
      <div className="flex-1 overflow-auto px-3 py-2" data-testid="terminal-salida" aria-live="polite">
        <div className="w-full">
          {lineas.map((l, i) => (
            <pre key={i} className={(l.tabla ? "whitespace-pre" : "whitespace-pre-wrap break-words") + " font-mono leading-5 " + COLOR[l.tono ?? "normal"]}>{l.texto || " "}</pre>
          ))}
          {ocupado ? <pre className="font-mono leading-5 text-[#7f8ea3]">… consultando al servidor</pre> : null}
        </div>
        <div ref={fin} />
      </div>
      <div className="flex gap-1.5 overflow-x-auto border-t border-[#1d2b45] bg-[#0a1020] px-2 py-1.5" data-testid="terminal-rapidos">
        {pendiente ? (
          <>
            <button type="button" className="shrink-0 rounded-md border border-[#00d4aa]/60 px-3 py-1.5 text-xs text-[#00e6b8]" onClick={() => void correr("si")}>si</button>
            <button type="button" className="shrink-0 rounded-md border border-[#ff6b7a]/60 px-3 py-1.5 text-xs text-[#ff6b7a]" onClick={() => void correr("no")}>no</button>
          </>
        ) : RAPIDOS.map((c) => (
          <button key={c} type="button" className="shrink-0 rounded-md border border-[#1d2b45] bg-[#0d1528] px-3 py-1.5 text-xs text-[#9fd8ff] active:bg-[#13203a]" onClick={() => rapido(c)}>{c}</button>
        ))}
      </div>
      <form onSubmit={enviar} className="flex items-center gap-2 border-t border-[#1d2b45] bg-[#0a1020] px-3 py-2" autoComplete="off">
        <span className={"shrink-0 " + (pendiente ? "text-[#f0c36a]" : "text-[#00e6b8]")}>{pendiente ? "si/no ›" : PROMPT}</span>
        <input ref={entrada} className="h-10 min-w-0 flex-1 bg-transparent text-base text-white caret-[#00e6b8] outline-none sm:text-sm"
          value={texto} onChange={(e) => setTexto(e.target.value)} onKeyDown={tecla} autoFocus
          autoCapitalize="none" autoCorrect="off" spellCheck={false} enterKeyHint="send" aria-label="Comando"
          disabled={ocupado} data-testid="terminal-entrada" />
        <button className="shrink-0 rounded-md border border-[#00d4aa]/50 px-3 py-1.5 text-xs text-[#00e6b8]" disabled={ocupado}>↵</button>
      </form>
    </main>
  );
}
