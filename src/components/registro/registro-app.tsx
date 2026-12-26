/**
 * Página de registro seguro (#/registro), sesión de usuario aprobado y panel de aprobación.
 * Todo se guarda en el servidor de RMV (Termux de Raúl) a través del relé fijo.
 */
import { FormEvent, useEffect, useRef, useState } from "react";
import { QRCodeSVG } from "qrcode.react";
import {
  adminAbono, adminDecidir, adminListar, alta2fa, crearRegistro, estadoRegistro, iniciarSesionRmv,
  miCuentaInterna, misMovimientos, pedirReto, registroNuevoDisponible, resolverReto, salirSesion,
  transferirInterno, verificar2fa, type RegistroAdmin, type Sesion,
  adminCobrarRetiro, adminDecidirRetiro, adminRetiros, misRetiros, pesosACentavos, revelarRetiro, solicitarRetiro,
  ErrorRmv, type CodigoRevelado, type ListaRetiros, type RetiroAdmin,
  iniciarSesionAdmin, esRolAdmin,
} from "@/lib/banca/registro-seguro";
import { BotonInstalar } from "./instalar";

type Paso = "datos" | "2fa" | "listo";
const campo = "h-11 w-full rounded-lg border border-white/15 bg-black/30 px-3 text-sm text-fg outline-none focus:border-[#00d4aa]";
const boton = "btn-shimmer flex h-11 w-full items-center justify-center gap-2 rounded-lg text-sm disabled:opacity-50";
const borde = "flex h-11 w-full items-center justify-center gap-2 rounded-lg border border-[#00d4aa]/50 text-sm text-[#00d4aa] hover:bg-[#00d4aa]/10";

function msg(e: unknown) {
  return e instanceof Error ? e.message : "Ocurrió un error.";
}

export function RegistroApp() {
  const [vista, setVista] = useState<"registro" | "entrar" | "admin">(() =>
    typeof location !== "undefined" && location.hash.startsWith("#/registro/entrar") ? "entrar" : "registro");
  const [servidor, setServidor] = useState<"revisando" | "activo" | "pendiente">("revisando");
  useEffect(() => {
    registroNuevoDisponible().then(() => setServidor("activo")).catch(() => setServidor("pendiente"));
  }, []);

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-md flex-col px-4 py-8" data-testid="registro-seguro">
      <div className="mb-5 flex flex-col items-center text-center">
        <img src={import.meta.env.BASE_URL + "iconos/icono-192.png"} alt="RMV Capital" width={84} height={84} className="rounded-2xl" />
        <h1 className="mt-3 text-2xl font-extrabold tracking-tight"><span className="text-gradient">RMV Capital</span></h1>
        <p className="mt-1 text-xs text-fg-muted">Registro de usuarios · conectado solo al servidor de RMV</p>
        <p className="mt-2 text-[11px]" data-testid="estado-servidor">
          {servidor === "revisando" ? "Revisando servidor…" : servidor === "activo"
            ? <span className="text-[#00d4aa]">● Servidor de RMV en línea</span>
            : <span className="text-[#e0b15c]">● El registro nuevo aún no está activado en el servidor</span>}
        </p>
      </div>
      <BotonInstalar />
      <div className="mt-4 grid grid-cols-3 gap-2 text-xs">
        {(["registro", "entrar", "admin"] as const).map((v) => (
          <button key={v} type="button" onClick={() => setVista(v)}
            className={"h-9 rounded-lg border " + (vista === v ? "border-[#e0b15c] text-[#e0b15c]" : "border-white/15 text-fg-muted")}>
            {v === "registro" ? "Crear cuenta" : v === "entrar" ? "Entrar" : "Administrador"}
          </button>
        ))}
      </div>
      <div className="mt-4">
        {vista === "registro" ? <FormularioRegistro /> : vista === "entrar" ? <Entrar /> : <Admin />}
      </div>
      <a href={import.meta.env.BASE_URL} className="mt-6 text-center text-xs text-fg-subtle underline">Ir al portal de RMV Capital</a>
      <p className="mt-4 text-center text-[11px] text-fg-subtle">© 2026 Raúl Muñoz Villa · Todos los derechos reservados</p>
    </main>
  );
}

function FormularioRegistro() {
  const [paso, setPaso] = useState<Paso>("datos");
  const [nombre, setNombre] = useState("");
  const [usuario, setUsuario] = useState("");
  const [correo, setCorreo] = useState("");
  const [telefono, setTelefono] = useState("");
  const [curp, setCurp] = useState("");
  const [clave, setClave] = useState("");
  const [clave2, setClave2] = useState("");
  const [terminos, setTerminos] = useState(false);
  const [busy, setBusy] = useState(false);
  const [estado, setEstado] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [folio, setFolio] = useState("");
  const [tokenAlta, setTokenAlta] = useState("");
  const [secreto, setSecreto] = useState("");
  const [uri, setUri] = useState("");
  const [codigo, setCodigo] = useState("");

  async function enviar(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setError(null);
    const us = usuario.trim().toLowerCase();
    if (nombre.trim().length < 3) return setError("Escribe tu nombre completo.");
    if (!/^[a-z0-9._-]{3,24}$/.test(us)) return setError("El usuario debe tener de 3 a 24 caracteres: minúsculas, números, punto, guion.");
    if (clave.length < 10) return setError("La contraseña debe tener mínimo 10 caracteres.");
    if (clave !== clave2) return setError("Las contraseñas no coinciden.");
    if (telefono && telefono.replace(/\D/g, "").length !== 10) return setError("El teléfono debe tener 10 dígitos.");
    if (curp && !/^[A-Z]{4}\d{6}[HM][A-Z]{5}[A-Z0-9]\d$/.test(curp)) return setError("Revisa tu CURP: son 18 caracteres.");
    if (!terminos) return setError("Debes aceptar los términos y condiciones.");
    setBusy(true);
    try {
      setEstado("Verificación de seguridad…");
      const reto = await pedirReto();
      const nonce = await resolverReto(reto.reto, reto.dificultad);
      setEstado("Guardando tu registro en el servidor de RMV…");
      const r = await crearRegistro({
        nombre: nombre.trim().replace(/\s+/g, " "), usuario: us, password: clave,
        correo: correo.trim().toLowerCase(), telefono: telefono.replace(/\D/g, ""), curp: curp.trim().toUpperCase(),
        acepta_terminos: true, reto: reto.reto, nonce,
      });
      setClave(""); setClave2("");
      setFolio(r.folio); setTokenAlta(r.token_alta);
      setEstado("Preparando tu segundo factor…");
      const a = await alta2fa(r.folio, r.token_alta);
      setSecreto(a.secreto); setUri(a.otpauth_uri);
      setPaso("2fa");
    } catch (err) {
      setError(msg(err));
    } finally {
      setBusy(false); setEstado("");
    }
  }

  async function confirmar(e: FormEvent) {
    e.preventDefault();
    setError(null); setBusy(true);
    try {
      await verificar2fa(folio, tokenAlta, codigo);
      setPaso("listo");
    } catch (err) {
      setError(msg(err));
    } finally {
      setBusy(false);
    }
  }

  if (paso === "2fa") {
    return (
      <form onSubmit={confirmar} className="glass flex flex-col gap-4 rounded-2xl p-5" data-testid="paso-2fa">
        <h2 className="text-lg font-bold">Activa tu segundo factor</h2>
        <p className="text-sm text-fg-muted">Escanea este código con una app de autenticación (Google Authenticator, Microsoft Authenticator, Aegis…) o escribe la clave a mano. Luego escribe el código de 6 dígitos que te muestre.</p>
        <div className="flex justify-center rounded-xl bg-white p-3"><QRCodeSVG value={uri} size={180} /></div>
        <p className="break-all text-center font-mono text-xs" data-testid="secreto-2fa">{secreto}</p>
        <input className={campo} inputMode="numeric" autoComplete="one-time-code" maxLength={6} placeholder="Código de 6 dígitos"
          value={codigo} onChange={(e) => setCodigo(e.target.value.replace(/\D/g, "").slice(0, 6))} />
        {error ? <p className="text-sm text-danger" role="alert">{error}</p> : null}
        <button className={boton} disabled={busy || codigo.length !== 6}>{busy ? "Verificando…" : "Confirmar código"}</button>
        <p className="text-center font-mono text-xs text-fg-muted">Folio: {folio}</p>
      </form>
    );
  }
  if (paso === "listo") {
    return (
      <div className="glass flex flex-col gap-3 rounded-2xl p-5 text-sm" data-testid="registro-listo">
        <h2 className="text-lg font-bold text-[#00d4aa]">¡Registro guardado!</h2>
        <p>Tu segundo factor quedó activado. Tu cuenta está <b>pendiente de aprobación</b> del administrador.</p>
        <p className="font-mono text-xs">Folio: {folio}</p>
        <EstadoFolio folio={folio} token={tokenAlta} />
      </div>
    );
  }
  return (
    <form onSubmit={enviar} className="glass flex flex-col gap-3 rounded-2xl p-5" autoComplete="off" noValidate data-testid="form-registro">
      <label className="text-xs text-fg-muted">Nombre completo<input className={campo} value={nombre} maxLength={80} onChange={(e) => setNombre(e.target.value)} /></label>
      <label className="text-xs text-fg-muted">Usuario<input className={campo} value={usuario} maxLength={24} autoCapitalize="none" spellCheck={false} onChange={(e) => setUsuario(e.target.value.toLowerCase())} /></label>
      <label className="text-xs text-fg-muted">Correo (opcional)<input className={campo} type="email" value={correo} maxLength={120} onChange={(e) => setCorreo(e.target.value)} /></label>
      <label className="text-xs text-fg-muted">Teléfono (opcional)<input className={campo} inputMode="tel" value={telefono} maxLength={14} onChange={(e) => setTelefono(e.target.value)} /></label>
      <label className="text-xs text-fg-muted">CURP (opcional, se guarda cifrada)<input className={campo} value={curp} maxLength={18} autoCapitalize="characters" onChange={(e) => setCurp(e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, ""))} /></label>
      <label className="text-xs text-fg-muted">Contraseña (mínimo 10, combina letras, números o símbolos)<input className={campo} type="password" autoComplete="new-password" value={clave} onChange={(e) => setClave(e.target.value)} /></label>
      <label className="text-xs text-fg-muted">Repite la contraseña<input className={campo} type="password" autoComplete="new-password" value={clave2} onChange={(e) => setClave2(e.target.value)} /></label>
      <label className="flex items-start gap-2 text-sm text-fg-muted">
        <input type="checkbox" className="mt-0.5 size-4 accent-[#00d4aa]" checked={terminos} onChange={(e) => setTerminos(e.target.checked)} />
        <span>Acepto términos y condiciones</span>
      </label>
      {error ? <p className="text-sm text-danger" role="alert">{error}</p> : null}
      {estado ? <p className="text-xs text-[#e0b15c]" role="status">{estado}</p> : null}
      <button className={boton} disabled={busy || !terminos}>{busy ? "Procesando…" : "Crear mi cuenta"}</button>
    </form>
  );
}

function EstadoFolio({ folio, token }: { folio: string; token: string }) {
  const [e, setE] = useState<string>("");
  return (
    <div className="flex flex-col gap-2">
      <button type="button" className={borde} onClick={() => estadoRegistro(folio, token).then((r) => setE(r.estado + (r.motivo ? " · " + r.motivo : ""))).catch((x) => setE(msg(x)))}>
        Consultar estado
      </button>
      {e ? <p className="text-center text-sm">Estado: <b>{e}</b></p> : null}
    </div>
  );
}

function Entrar() {
  const [usuario, setUsuario] = useState("");
  const [clave, setClave] = useState("");
  const [codigo, setCodigo] = useState("");
  const [ses, setSes] = useState<Sesion | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function entrar(e: FormEvent) {
    e.preventDefault();
    setError(null); setBusy(true);
    try {
      const s = await iniciarSesionRmv(usuario.trim().toLowerCase(), clave, codigo);
      setClave(""); setCodigo("");
      setSes(s);
    } catch (err) {
      setError(msg(err));
    } finally {
      setBusy(false);
    }
  }
  if (ses) return <MiLibro ses={ses} onSalir={() => setSes(null)} />;
  return (
    <form onSubmit={entrar} className="glass flex flex-col gap-3 rounded-2xl p-5" autoComplete="off" data-testid="form-entrar">
      <label className="text-xs text-fg-muted">Usuario<input className={campo} value={usuario} autoCapitalize="none" onChange={(e) => setUsuario(e.target.value)} /></label>
      <label className="text-xs text-fg-muted">Contraseña<input className={campo} type="password" value={clave} onChange={(e) => setClave(e.target.value)} /></label>
      <label className="text-xs text-fg-muted">Código de tu app de autenticación<input className={campo} inputMode="numeric" maxLength={6} value={codigo} onChange={(e) => setCodigo(e.target.value.replace(/\D/g, ""))} /></label>
      {error ? <p className="text-sm text-danger" role="alert">{error}</p> : null}
      <button className={boton} disabled={busy}>{busy ? "Entrando…" : "Entrar"}</button>
      <p className="text-center text-[11px] text-fg-subtle">Solo pueden entrar usuarios aprobados por el administrador.</p>
    </form>
  );
}

function MiLibro({ ses, onSalir }: { ses: Sesion; onSalir: () => void }) {
  const [cuenta, setCuenta] = useState<{ cuenta: string; saldo: string } | null>(null);
  const [movs, setMovs] = useState<{ folio: string; sentido: string; monto: string; concepto: string; creado: string }[]>([]);
  const [destino, setDestino] = useState("");
  const [monto, setMonto] = useState("");
  const [concepto, setConcepto] = useState("");
  const [aviso, setAviso] = useState<string | null>(null);

  async function cargar() {
    try {
      setCuenta(await miCuentaInterna(ses.token));
      setMovs((await misMovimientos(ses.token)).movimientos);
    } catch (e) {
      setAviso(msg(e));
    }
  }
  useEffect(() => { void cargar(); }, []);

  async function enviar(e: FormEvent) {
    e.preventDefault();
    setAviso(null);
    try {
      const r = await transferirInterno(ses.token, destino.trim(), monto.trim(), concepto.trim());
      setAviso("Movimiento interno RMV registrado. Folio " + r.folio);
      setDestino(""); setMonto(""); setConcepto("");
      await cargar();
    } catch (e) {
      setAviso(msg(e));
    }
  }
  return (
    <div className="glass flex flex-col gap-3 rounded-2xl p-5 text-sm" data-testid="mi-libro">
      <h2 className="text-lg font-bold">Hola, {ses.usuario}</h2>
      {cuenta ? <p>Cuenta interna <span className="font-mono">{cuenta.cuenta}</span> · Saldo <b>${cuenta.saldo} MXN</b></p> : null}
      <p className="text-[11px] text-fg-subtle">Libro interno RMV: movimientos solo entre usuarios RMV aprobados. No es una cuenta bancaria ni SPEI.</p>
      <form onSubmit={enviar} className="flex flex-col gap-2">
        <input className={campo} placeholder="Usuario o cuenta destino" value={destino} onChange={(e) => setDestino(e.target.value)} />
        <input className={campo} placeholder="Monto (ej. 100.00)" inputMode="decimal" value={monto} onChange={(e) => setMonto(e.target.value)} />
        <input className={campo} placeholder="Concepto" maxLength={140} value={concepto} onChange={(e) => setConcepto(e.target.value)} />
        <button className={boton}>Enviar a otro usuario RMV</button>
      </form>
      {aviso ? <p className="text-xs text-[#e0b15c]" role="status">{aviso}</p> : null}
      <ul className="flex flex-col gap-1 text-xs">
        {movs.map((m) => (
          <li key={m.folio} className="flex justify-between border-b border-white/10 py-1">
            <span>{m.sentido === "entrada" ? "↓" : "↑"} {m.concepto}</span>
            <span className="font-mono">{m.sentido === "entrada" ? "+" : "-"}${m.monto}</span>
          </li>
        ))}
      </ul>
      <RetirosUsuario ses={ses} />
      <button type="button" className={borde} onClick={() => salirSesion(ses.token).finally(onSalir)}>Salir</button>
    </div>
  );
}

const AVISO_RETIRO = "Se cobra en un punto RMV. No funciona en cajeros bancarios.";

const NOMBRE_ESTADO: Record<string, string> = {
  pendiente: "Pendiente de autorización",
  autorizado: "Autorizado",
  cobrado: "Cobrado en punto RMV",
  rechazado: "Rechazado",
  caducado: "Caducado",
  bloqueado: "Bloqueado por intentos",
};

function RetirosUsuario({ ses }: { ses: Sesion }) {
  const [lista, setLista] = useState<ListaRetiros | null>(null);
  const [monto, setMonto] = useState("");
  const [punto, setPunto] = useState("");
  const [aviso, setAviso] = useState<string | null>(null);
  const [revelando, setRevelando] = useState<string | null>(null);
  const [totp, setTotp] = useState("");
  const [codigo, setCodigo] = useState<CodigoRevelado | null>(null);
  const [busy, setBusy] = useState(false);
  const idemRef = useRef<string>("");

  async function cargar() {
    try { setLista(await misRetiros(ses.token)); } catch (e) { setAviso(msg(e)); }
  }
  useEffect(() => { void cargar(); }, []);

  async function solicitar(e: FormEvent) {
    e.preventDefault();
    setAviso(null);
    const centavos = pesosACentavos(monto);
    if (!centavos) { setAviso("Escribe un monto válido, por ejemplo 250.00."); return; }
    if (!idemRef.current) idemRef.current = crypto.randomUUID();
    setBusy(true);
    try {
      const r = await solicitarRetiro(ses.token, centavos, punto.trim(), idemRef.current);
      idemRef.current = "";
      setAviso("Solicitud registrada. Folio " + r.retiro.folio + ". Queda pendiente de autorización.");
      setMonto(""); setPunto("");
      await cargar();
    } catch (e) {
      // Si fue error de red se conserva la misma llave para no duplicar la solicitud al reintentar.
      if (!(e instanceof ErrorRmv) || e.status !== 0) idemRef.current = "";
      setAviso(msg(e));
    } finally { setBusy(false); }
  }

  async function revelar(e: FormEvent) {
    e.preventDefault();
    if (!revelando) return;
    setAviso(null); setBusy(true);
    try {
      const r = await revelarRetiro(ses.token, revelando, totp);
      setCodigo(r);
      setRevelando(null);
      await cargar();
    } catch (e) { setAviso(msg(e)); } finally { setTotp(""); setBusy(false); }
  }

  return (
    <section className="mt-2 flex flex-col gap-3 border-t border-white/10 pt-3" data-testid="retiro-efectivo-rmv">
      <h3 className="text-base font-bold text-[#e0b15c]">Retiro en efectivo RMV</h3>
      <p className="rounded-lg border border-[#e0b15c]/50 bg-[#e0b15c]/10 p-2 text-xs font-semibold text-[#e0b15c]" role="note">{AVISO_RETIRO}</p>
      {lista ? (
        <p className="text-xs text-fg-muted">Disponible <b>${lista.disponible ?? "0.00"}</b> · Retenido por retiros ${lista.retenido ?? "0.00"} · Máximo por retiro ${lista.limites.maximo_retiro} · por día ${lista.limites.maximo_dia}</p>
      ) : null}
      <form onSubmit={solicitar} className="flex flex-col gap-2">
        <input className={campo} placeholder="Monto a retirar (ej. 250.00)" inputMode="decimal" value={monto} onChange={(e) => setMonto(e.target.value)} />
        <input className={campo} placeholder="Punto RMV donde lo cobrarás (opcional)" maxLength={80} value={punto} onChange={(e) => setPunto(e.target.value)} />
        <button className={boton} disabled={busy}>Solicitar retiro</button>
      </form>
      {aviso ? <p className="text-xs text-[#e0b15c]" role="status">{aviso}</p> : null}
      {codigo ? (
        <div className="flex flex-col gap-2 rounded-xl border-2 border-[#00d4aa] bg-black/40 p-3 text-center" data-testid="codigo-revelado">
          <p className="text-xs">Folio {codigo.folio} · ${codigo.monto} MXN</p>
          <p className="text-xs text-fg-muted">Código de retiro RMV</p>
          <p className="font-mono text-2xl tracking-[0.2em] text-[#00d4aa]">{codigo.codigo_retiro}</p>
          <p className="text-xs text-fg-muted">PIN</p>
          <p className="font-mono text-2xl tracking-[0.3em] text-[#00d4aa]">{codigo.pin}</p>
          <p className="text-xs">Vence: {new Date(codigo.expira).toLocaleString("es-MX")}</p>
          <p className="text-xs font-semibold text-[#e0b15c]">{codigo.importante}</p>
          <p className="text-xs font-semibold text-[#e0b15c]">{AVISO_RETIRO}</p>
          <button type="button" className={borde} onClick={() => setCodigo(null)}>Ya lo guardé, ocultar</button>
        </div>
      ) : null}
      {revelando ? (
        <form onSubmit={revelar} className="flex flex-col gap-2 rounded-lg border border-white/10 p-2">
          <p className="text-xs">Para ver el código de {revelando} escribe el código de 6 dígitos de tu app de autenticación. Se muestra <b>una sola vez</b>.</p>
          <input className={campo} inputMode="numeric" maxLength={6} autoComplete="one-time-code" placeholder="Código de 6 dígitos" value={totp} onChange={(e) => setTotp(e.target.value.replace(/\D/g, "").slice(0, 6))} />
          <div className="flex gap-2">
            <button className={boton} disabled={busy || totp.length !== 6}>Mostrar mi código</button>
            <button type="button" className={borde} onClick={() => { setRevelando(null); setTotp(""); }}>Cancelar</button>
          </div>
        </form>
      ) : null}
      <div className="flex items-center justify-between">
        <p className="text-xs text-fg-muted">Mis retiros</p>
        <button type="button" className="text-xs text-[#00d4aa] underline" onClick={() => void cargar()}>Actualizar</button>
      </div>
      <ul className="flex flex-col gap-2 text-xs">
        {lista && lista.retiros.length === 0 ? <li className="text-fg-muted">Todavía no tienes solicitudes de retiro.</li> : null}
        {lista?.retiros.map((r) => (
          <li key={r.folio} className="rounded-lg border border-white/10 p-2">
            <div className="flex justify-between"><b>${r.monto}</b><span>{NOMBRE_ESTADO[r.estado] || r.estado}</span></div>
            <div className="font-mono text-fg-muted">{r.folio}{r.punto ? " · " + r.punto : ""}</div>
            {r.motivo ? <div className="text-fg-muted">{r.motivo}</div> : null}
            {r.puede_revelar ? (
              <button type="button" className="mt-2 rounded border border-[#00d4aa]/60 px-3 py-1 text-[#00d4aa]" onClick={() => { setCodigo(null); setRevelando(r.folio); }}>Ver mi código (una sola vez)</button>
            ) : null}
            {r.codigo_ya_mostrado ? <div className="mt-1 text-fg-muted">El código ya se mostró una vez. Llévalo al punto RMV antes de que venza.</div> : null}
          </li>
        ))}
      </ul>
    </section>
  );
}

const CLAVE_SESION_ADMIN = "rmv_admin_sesion";
const AVISO_EXPIRADA = "Tu sesión de administrador expiró, entra de nuevo";
type SesionAdmin = { token: string; usuario: string; rol: string };

/** Lee la expiración (exp) de un JWT sin verificar la firma; null si no es un JWT con exp. */
function expiraToken(token: string): number | null {
  try {
    const parte = token.split(".")[1];
    if (!parte) return null;
    const b64 = parte.replace(/-/g, "+").replace(/_/g, "/");
    const json = JSON.parse(atob(b64 + "=".repeat((4 - (b64.length % 4)) % 4))) as { exp?: unknown };
    return typeof json.exp === "number" ? json.exp * 1000 : null;
  } catch {
    return null;
  }
}

/** La sesión de administrador vive solo en sessionStorage de esta pestaña (nunca en localStorage). */
function leerSesionAdmin(): { ses: SesionAdmin | null; expirada: boolean } {
  try {
    const crudo = sessionStorage.getItem(CLAVE_SESION_ADMIN);
    if (!crudo) return { ses: null, expirada: false };
    const s = JSON.parse(crudo) as SesionAdmin;
    if (!s || typeof s.token !== "string" || !s.token) {
      sessionStorage.removeItem(CLAVE_SESION_ADMIN);
      return { ses: null, expirada: false };
    }
    const exp = expiraToken(s.token);
    if (exp !== null && exp <= Date.now()) {
      sessionStorage.removeItem(CLAVE_SESION_ADMIN);
      return { ses: null, expirada: true };
    }
    return { ses: { token: s.token, usuario: String(s.usuario || ""), rol: String(s.rol || "") }, expirada: false };
  } catch {
    return { ses: null, expirada: false };
  }
}
function guardarSesionAdmin(s: SesionAdmin) {
  try { sessionStorage.setItem(CLAVE_SESION_ADMIN, JSON.stringify(s)); } catch { /* sin almacenamiento: queda solo en memoria */ }
}
function borrarSesionAdmin() {
  try { sessionStorage.removeItem(CLAVE_SESION_ADMIN); } catch { /* nada */ }
}
function esNoAutorizado(e: unknown) {
  return e instanceof ErrorRmv && e.status === 401;
}

function RetirosAdmin({ token, onSesionInvalida }: { token: string; onSesionInvalida: () => void }) {
  const [lista, setLista] = useState<RetiroAdmin[] | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [codigo, setCodigo] = useState("");
  const [pin, setPin] = useState("");
  const [cobro, setCobro] = useState<string | null>(null);

  function fallo(e: unknown, poner: (m: string) => void) {
    if (esNoAutorizado(e)) { onSesionInvalida(); return; }
    poner(msg(e));
  }
  async function cargar() {
    setAviso(null);
    try { setLista((await adminRetiros(token.trim())).retiros); } catch (e) { fallo(e, setAviso); }
  }
  useEffect(() => { void cargar(); }, [token]);
  async function decidir(folio: string, accion: "autorizar" | "rechazar") {
    try {
      await adminDecidirRetiro(token.trim(), folio, accion, accion === "rechazar" ? "Rechazado por el administrador" : "");
      await cargar();
    } catch (e) { fallo(e, setAviso); }
  }
  async function cobrar(e: FormEvent) {
    e.preventDefault();
    setCobro(null);
    try {
      const r = await adminCobrarRetiro(token.trim(), codigo, pin);
      setCobro("Cobro registrado. Folio " + r.folio + " · usuario " + r.usuario + ". Entrega en efectivo $" + r.entregar_efectivo + " MXN.");
      setCodigo(""); setPin("");
      if (lista) await cargar();
    } catch (e) { fallo(e, setCobro); }
  }
  const pendientes = lista?.filter((r) => r.estado === "pendiente") ?? [];
  const otros = lista?.filter((r) => r.estado !== "pendiente") ?? [];
  return (
    <div className="mt-2 flex flex-col gap-3 border-t border-white/10 pt-3" data-testid="admin-retiros">
      <h3 className="text-base font-bold text-[#e0b15c]">Retiros en efectivo RMV</h3>
      <p className="text-xs text-fg-muted">{AVISO_RETIRO}</p>
      <button type="button" className={borde} onClick={cargar}>Actualizar retiros</button>
      {aviso ? <p className="text-xs text-[#e0b15c]" role="status">{aviso}</p> : null}
      {lista ? (
        <>
          <p className="text-xs text-fg-muted">Pendientes de autorización: {pendientes.length}</p>
          <ul className="flex flex-col gap-2">
            {pendientes.map((r) => (
              <li key={r.folio} className="rounded-lg border border-white/10 p-2 text-xs">
                <div className="flex justify-between"><b>{r.usuario}</b><span>${r.monto}</span></div>
                <div className="font-mono text-fg-muted">{r.folio}{r.punto ? " · " + r.punto : ""}</div>
                <div className="mt-2 flex gap-2">
                  <button type="button" className="rounded border border-[#00d4aa]/60 px-3 py-1 text-[#00d4aa]" onClick={() => decidir(r.folio, "autorizar")}>Autorizar</button>
                  <button type="button" className="rounded border border-danger/60 px-3 py-1" onClick={() => decidir(r.folio, "rechazar")}>Rechazar</button>
                </div>
              </li>
            ))}
          </ul>
          {otros.length ? (
            <ul className="flex flex-col gap-1 text-xs">
              {otros.slice(0, 30).map((r) => (
                <li key={r.folio} className="flex justify-between border-b border-white/10 py-1">
                  <span>{r.usuario} · <span className="font-mono">{r.folio}</span></span>
                  <span>${r.monto} · {NOMBRE_ESTADO[r.estado] || r.estado}{r.estado === "autorizado" && !r.revelado_por_usuario ? " (sin revelar)" : ""}</span>
                </li>
              ))}
            </ul>
          ) : null}
          {otros.some((r) => r.estado === "autorizado") ? (
            <ul className="flex flex-col gap-1 text-xs">
              {otros.filter((r) => r.estado === "autorizado").map((r) => (
                <li key={r.folio}>
                  <button type="button" className="text-danger underline" onClick={() => decidir(r.folio, "rechazar")}>Cancelar autorizado {r.folio} (libera la retención)</button>
                </li>
              ))}
            </ul>
          ) : null}
        </>
      ) : null}
      <form onSubmit={cobrar} className="flex flex-col gap-2 border-t border-white/10 pt-3" autoComplete="off" data-testid="cobrar-retiro">
        <p className="text-sm font-semibold">Cobrar retiro (punto RMV)</p>
        <p className="text-xs text-fg-muted">Captura el código y el PIN que te muestre la persona. Antes de entregar el efectivo confirma el monto que aparece aquí.</p>
        <input className={campo} inputMode="numeric" maxLength={10} placeholder="Código de retiro (10 dígitos)" value={codigo} onChange={(e) => setCodigo(e.target.value.replace(/\D/g, "").slice(0, 10))} />
        <input className={campo} inputMode="numeric" maxLength={4} type="password" placeholder="PIN (4 dígitos)" value={pin} onChange={(e) => setPin(e.target.value.replace(/\D/g, "").slice(0, 4))} />
        <button className={boton} disabled={codigo.length !== 10 || pin.length !== 4}>Cobrar y registrar entrega</button>
        {cobro ? <p className="text-xs text-[#e0b15c]" role="status">{cobro}</p> : null}
      </form>
    </div>
  );
}

function Admin() {
  const [inicial] = useState(leerSesionAdmin);
  const [ses, setSes] = useState<SesionAdmin | null>(inicial.ses);
  const [usuario, setUsuario] = useState("");
  const [clave, setClave] = useState("");
  const [error, setError] = useState<string | null>(inicial.expirada ? AVISO_EXPIRADA : null);
  const [busy, setBusy] = useState(false);
  const [avanzado, setAvanzado] = useState(false);
  const [tokenAdv, setTokenAdv] = useState("");
  const [lista, setLista] = useState<RegistroAdmin[] | null>(null);
  const [aviso, setAviso] = useState<string | null>(null);
  const [abUsuario, setAbUsuario] = useState("");
  const [abMonto, setAbMonto] = useState("");
  const token = ses?.token ?? "";

  function cerrar(mensaje: string | null) {
    borrarSesionAdmin();
    setSes(null); setLista(null); setAviso(null);
    setClave(""); setTokenAdv("");
    setError(mensaje);
  }
  const expirar = () => cerrar(AVISO_EXPIRADA);

  function fallo(e: unknown) {
    if (esNoAutorizado(e)) { expirar(); return; }
    setAviso(msg(e));
  }

  // Al vencer el token (12 h) se regresa al formulario aunque no se haya hecho ninguna acción.
  useEffect(() => {
    if (!ses) return;
    const exp = expiraToken(ses.token);
    if (exp === null) return;
    const falta = exp - Date.now();
    if (falta <= 0) { expirar(); return; }
    const id = window.setTimeout(expirar, Math.min(falta, 2_000_000_000));
    return () => window.clearTimeout(id);
  }, [ses]);

  async function cargar() {
    if (!token) return;
    setAviso(null);
    try { setLista((await adminListar(token.trim())).registros); } catch (e) { fallo(e); }
  }
  // Al entrar se carga sola la lista de registros (la de retiros la carga RetirosAdmin).
  useEffect(() => { if (ses) void cargar(); }, [ses?.token]);

  function abrir(s: SesionAdmin) {
    guardarSesionAdmin(s);
    setError(null);
    setClave(""); setTokenAdv("");
    setSes(s);
  }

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
      abrir({ token: r.token, usuario: r.usuario || u, rol: String(r.rol).toLowerCase() });
    } catch (err) {
      if (err instanceof ErrorRmv && err.status === 401) setError("Usuario o contraseña incorrectos (credenciales inválidas).");
      else if (err instanceof ErrorRmv && err.status === 403) setError("Ese usuario no es administrador");
      else if (err instanceof ErrorRmv && err.status === 429) setError("Demasiados intentos. Espera unos minutos e intenta de nuevo.");
      else setError(msg(err));
    } finally {
      setBusy(false);
    }
  }

  function entrarConToken(e: FormEvent) {
    e.preventDefault();
    const t = tokenAdv.trim();
    if (!t) { setError("Pega el token de administrador."); return; }
    abrir({ token: t, usuario: "token avanzado", rol: "administrador" });
  }

  async function decidir(folio: string, accion: "aprobar" | "rechazar") {
    try { await adminDecidir(token.trim(), folio, accion, accion === "rechazar" ? "No aprobado" : ""); await cargar(); } catch (e) { fallo(e); }
  }
  async function abonar(e: FormEvent) {
    e.preventDefault();
    try {
      const r = await adminAbono(token.trim(), abUsuario.trim().toLowerCase(), abMonto.trim(), "Abono interno RMV");
      setAviso("Abono interno registrado. Folio " + r.folio + " · saldo $" + r.saldo);
    } catch (e) { fallo(e); }
  }

  if (!ses) {
    return (
      <div className="glass flex flex-col gap-3 rounded-2xl p-5 text-sm" data-testid="panel-admin">
        <h2 className="text-lg font-bold">Acceso de administrador</h2>
        {error ? <p className="rounded-lg border border-[#e0b15c]/50 bg-[#e0b15c]/10 p-2 text-sm text-[#e0b15c]" role="alert" data-testid="admin-error">{error}</p> : null}
        <form onSubmit={entrar} className="flex flex-col gap-3" data-testid="form-admin-login">
          <label className="text-xs text-fg-muted">Usuario
            <input className={campo} name="username" autoComplete="username" autoCapitalize="none" autoCorrect="off" spellCheck={false}
              value={usuario} onChange={(e) => setUsuario(e.target.value)} data-testid="admin-usuario" />
          </label>
          <label className="text-xs text-fg-muted">Contraseña
            <input className={campo} name="password" type="password" autoComplete="current-password"
              value={clave} onChange={(e) => setClave(e.target.value)} data-testid="admin-password" />
          </label>
          <button className={boton} disabled={busy} data-testid="admin-entrar">{busy ? "Entrando…" : "Entrar como administrador"}</button>
        </form>
        <button type="button" className="self-center text-[11px] text-fg-subtle underline" onClick={() => setAvanzado((v) => !v)} data-testid="admin-token-avanzado">
          Usar token avanzado
        </button>
        {avanzado ? (
          <form onSubmit={entrarConToken} className="flex flex-col gap-2 border-t border-white/10 pt-3" autoComplete="off">
            <input className={campo} type="password" placeholder="Token de administrador" autoComplete="off" value={tokenAdv} onChange={(e) => setTokenAdv(e.target.value)} />
            <button className={borde}>Entrar con token</button>
          </form>
        ) : null}
      </div>
    );
  }

  return (
    <div className="glass flex flex-col gap-3 rounded-2xl p-5 text-sm" data-testid="panel-admin">
      <div className="flex items-center justify-between gap-2 rounded-lg border border-[#00d4aa]/40 bg-[#00d4aa]/10 p-2 text-xs">
        <span data-testid="admin-sesion">Sesión de administrador: <b>{ses.usuario}</b> ({ses.rol})</span>
        <button type="button" className="rounded border border-white/20 px-3 py-1" onClick={() => cerrar(null)} data-testid="admin-salir">Salir</button>
      </div>
      <a href="#/operaciones" className="flex h-11 w-full items-center justify-center gap-2 rounded-lg border border-[#7cc4ff]/50 bg-black/30 font-mono text-sm text-[#7cc4ff] hover:bg-[#7cc4ff]/10" data-testid="admin-terminal-operaciones">
        ▸ Abrir Terminal de Operaciones
      </a>
      <nav className="flex flex-wrap gap-2 text-xs" aria-label="Secciones de dinero" data-testid="admin-enlaces-dinero">
        {[["#/banca/spei", "SPEI / interbancario"], ["#/banca/pagos", "Pagos"], ["#/banca/pasarela", "Pasarela y conciliación"], ["#/banca/comprobantes", "Comprobantes RMV"], ["#/afiliado/envios", "Afiliados · envíos"], ["#/afiliado/pagos", "Afiliados · pagos"], ["#/registro/entrar", "Mi cuenta y retiros"]].map(([h, n]) => (
          <a key={h} href={h} className="rounded-lg border border-white/15 px-3 py-1.5 text-fg-muted hover:border-[#00d4aa]/60 hover:text-[#00d4aa]">{n}</a>
        ))}
      </nav>
      <h2 className="text-lg font-bold">Aprobación de registros</h2>
      <button type="button" className={borde} onClick={cargar}>Actualizar registros</button>
      {aviso ? <p className="text-xs text-[#e0b15c]" role="status">{aviso}</p> : null}
      {lista ? (
        <ul className="flex flex-col gap-2" data-testid="admin-lista-registros">
          {lista.length === 0 ? <li className="text-xs text-fg-muted">No hay registros todavía.</li> : null}
          {lista.map((r) => (
            <li key={r.folio} className="rounded-lg border border-white/10 p-2 text-xs">
              <div className="flex justify-between"><b>{r.usuario}</b><span>{r.estado}</span></div>
              <div className="text-fg-muted">{r.nombre} · {r.folio} · 2FA {r.totp_confirmado ? "✓" : "pendiente"}</div>
              {r.estado === "pendiente" ? (
                <div className="mt-2 flex gap-2">
                  <button type="button" className="rounded border border-[#00d4aa]/60 px-3 py-1 text-[#00d4aa]" onClick={() => decidir(r.folio, "aprobar")}>Aprobar</button>
                  <button type="button" className="rounded border border-danger/60 px-3 py-1" onClick={() => decidir(r.folio, "rechazar")}>Rechazar</button>
                </div>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
      <form onSubmit={abonar} className="mt-2 flex flex-col gap-2 border-t border-white/10 pt-3">
        <p className="text-xs text-fg-muted">Abono interno RMV (asiento del administrador, no es depósito bancario)</p>
        <input className={campo} placeholder="Usuario" value={abUsuario} onChange={(e) => setAbUsuario(e.target.value)} />
        <input className={campo} placeholder="Monto" inputMode="decimal" value={abMonto} onChange={(e) => setAbMonto(e.target.value)} />
        <button className={borde}>Registrar abono interno</button>
      </form>
      <RetirosAdmin token={token} onSesionInvalida={expirar} />
    </div>
  );
}
