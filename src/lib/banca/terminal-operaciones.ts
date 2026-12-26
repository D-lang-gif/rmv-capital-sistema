/**
 * Terminal de Operaciones (#/operaciones) · lógica de comandos.
 * Cada comando se traduce SOLO a una llamada fija de la API de RMV (relé de Cloudflare → servidor de Raúl).
 * No es una terminal del teléfono: no ejecuta comandos del sistema ni acepta rutas libres.
 * Los comandos que mueven dinero o cambian estados (aprobar, rechazar, autorizar, rechazar-retiro, abono)
 * piden confirmación "¿Confirmas? (si/no)" antes de llamar a la API.
 */
import { RELE_RMV, ErrorRmv } from "./registro-seguro";

export type SesionTerminal = { token: string; usuario: string; rol: string };
export const CLAVE_SESION_ADMIN = "rmv_admin_sesion";

export type Respuesta = { status: number; ok: boolean; datos: unknown };

/** Llamada a una ruta fija del relé. Devuelve el cuerpo tal cual lo manda la API (también en errores). */
export async function llamarApi(ruta: string, init: RequestInit = {}, token?: string): Promise<Respuesta> {
  if (!ruta.startsWith("/api/")) throw new Error("Ruta no permitida");
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), 25000);
  let r: Response;
  try {
    r = await fetch(RELE_RMV + ruta, { ...init, headers, signal: ctrl.signal, cache: "no-store", credentials: "omit" });
  } catch {
    throw new ErrorRmv("No hay conexión con el servidor de RMV (relé). Revisa tu internet e intenta de nuevo.", 0);
  } finally {
    clearTimeout(t);
  }
  const texto = await r.text();
  let datos: unknown = texto;
  try { datos = texto ? JSON.parse(texto) : {}; } catch { datos = { respuesta: texto.slice(0, 500) }; }
  return { status: r.status, ok: r.ok, datos };
}

/* ───────────── Sesión (misma llave que la pestaña Administrador; solo sessionStorage) ───────────── */
export function expiraToken(token: string): number | null {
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
export function leerSesionTerminal(): { ses: SesionTerminal | null; expirada: boolean } {
  try {
    const crudo = sessionStorage.getItem(CLAVE_SESION_ADMIN);
    if (!crudo) return { ses: null, expirada: false };
    const s = JSON.parse(crudo) as SesionTerminal;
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
export function guardarSesionTerminal(s: SesionTerminal) {
  try { sessionStorage.setItem(CLAVE_SESION_ADMIN, JSON.stringify(s)); } catch { /* queda solo en memoria */ }
}
export function borrarSesionTerminal() {
  try { sessionStorage.removeItem(CLAVE_SESION_ADMIN); } catch { /* nada */ }
}

/* ───────────── Formato de salida ───────────── */
export type Tono = "normal" | "ok" | "error" | "aviso" | "titulo" | "tenue" | "entrada";
export type Linea = { texto: string; tono?: Tono; tabla?: boolean };

const L = (texto: string, tono?: Tono): Linea => ({ texto, tono });

function celda(v: unknown): string {
  if (v === null || v === undefined) return "—";
  if (typeof v === "boolean") return v ? "sí" : "no";
  if (typeof v === "object") return JSON.stringify(v);
  return String(v);
}

/** Tabla de texto monoespaciada. */
export function tabla(filas: Record<string, unknown>[], columnas?: string[]): string[] {
  if (!filas.length) return [];
  const cols = columnas ?? Array.from(new Set(filas.flatMap((f) => Object.keys(f))));
  const ancho = cols.map((c) => Math.max(c.length, ...filas.map((f) => celda(f[c]).length)));
  const linea = (vals: string[]) => vals.map((v, i) => v.padEnd(ancho[i])).join("  ").trimEnd();
  return [
    linea(cols),
    linea(ancho.map((a) => "─".repeat(a))),
    ...filas.map((f) => linea(cols.map((c) => celda(f[c])))),
  ];
}

function esObjeto(v: unknown): v is Record<string, unknown> {
  return v != null && typeof v === "object" && !Array.isArray(v);
}

/** Muestra la respuesta EXACTA de la API: resumen en tabla si trae una lista, y siempre el JSON completo. */
export function mostrarRespuesta(titulo: string, r: Respuesta): Linea[] {
  const out: Linea[] = [L(`[${titulo}] HTTP ${r.status}`, r.ok ? "ok" : "error")];
  const d = r.datos;
  let lista: Record<string, unknown>[] | null = null;
  if (Array.isArray(d)) lista = d.filter(esObjeto);
  else if (esObjeto(d)) {
    const arrs = Object.entries(d).filter(([, v]) => Array.isArray(v));
    if (arrs.length === 1) lista = (arrs[0][1] as unknown[]).filter(esObjeto);
    for (const [k, v] of Object.entries(d)) {
      if (!Array.isArray(v) && !esObjeto(v)) out.push(L(`  ${k}: ${celda(v)}`, "tenue"));
    }
  }
  if (lista) {
    if (lista.length === 0) out.push(L("  (lista vacía)", "tenue"));
    else for (const t of tabla(lista)) out.push({ texto: t, tabla: true });
  }
  out.push(L("JSON:", "tenue"));
  for (const j of JSON.stringify(d, null, 2).split("\n")) out.push(L(j, r.ok ? "normal" : "error"));
  return out;
}

/* ───────────── Comandos ───────────── */
export type Pendiente = {
  descripcion: string;
  ejecutar: () => Promise<Resultado>;
};

export type Resultado = {
  lineas: Linea[];
  limpiar?: boolean;
  salir?: boolean;
  pendiente?: Pendiente;
  sesionInvalida?: boolean;
};

export const AYUDA: [string, string][] = [
  ["ayuda", "muestra esta lista"],
  ["estado", "salud del servidor y versiones de registro y retiros"],
  ["registros [estado]", "registros de usuarios (por defecto: pendientes)"],
  ["aprobar <folio|usuario>", "aprueba un registro pendiente (pide confirmación)"],
  ["rechazar <folio|usuario> [motivo]", "rechaza un registro (pide confirmación)"],
  ["retiros [estado]", "retiros en efectivo RMV (todos, o filtrados por estado)"],
  ["autorizar <folio>", "autoriza un retiro pendiente (pide confirmación)"],
  ["rechazar-retiro <folio> [motivo]", "rechaza un retiro (pide confirmación)"],
  ["abono <usuario> <monto> [concepto]", "abono interno RMV a un usuario aprobado (pide confirmación)"],
  ["cep", "comprobantes CEP internos"],
  ["multiclabe", "cuentas multiclabe CEP"],
  ["payout", "pagos (payout) registrados"],
  ["proveedores", "proveedores de payout"],
  ["limpiar", "limpia la pantalla"],
  ["salir", "cierra la sesión de administrador"],
];

export function lineasAyuda(): Linea[] {
  return [
    L("Comandos disponibles (cada uno llama solo a una ruta fija de la API de RMV):", "titulo"),
    ...AYUDA.flatMap(([c, d]) => [L("  " + c, "ok"), L("      " + d, "tenue")]),
    L("Flechas ↑ ↓: historial de comandos. Los comandos con dinero o cambios piden confirmación si/no.", "tenue"),
  ];
}

/** Separa la línea en palabras respetando comillas. */
export function partir(linea: string): string[] {
  const out: string[] = [];
  const re = /"([^"]*)"|'([^']*)'|(\S+)/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(linea))) out.push(m[1] ?? m[2] ?? m[3]);
  return out;
}

type Registro = { folio: string; usuario: string; nombre?: string; estado: string; totp_confirmado?: boolean };

async function listaRegistros(token: string, estado = ""): Promise<{ r: Respuesta; registros: Registro[] }> {
  const r = await llamarApi("/api/admin/registros" + (estado ? "?estado=" + encodeURIComponent(estado) : ""), {}, token);
  const regs = esObjeto(r.datos) && Array.isArray(r.datos.registros) ? (r.datos.registros as Registro[]) : [];
  return { r, registros: regs };
}

/** Resuelve folio o usuario a un folio de registro. */
async function folioRegistro(token: string, clave: string): Promise<{ folio?: string; error?: Linea[]; invalida?: boolean }> {
  if (/^REG-/i.test(clave)) return { folio: clave.toUpperCase() };
  const { r, registros } = await listaRegistros(token);
  if (r.status === 401) return { invalida: true, error: [L("Sesión no válida o vencida (401).", "error")] };
  if (!r.ok) return { error: mostrarRespuesta("registros", r) };
  const k = clave.toLowerCase();
  const cand = registros.filter((x) => String(x.usuario).toLowerCase() === k);
  if (!cand.length) return { error: [L(`No encontré ningún registro con folio o usuario "${clave}".`, "error")] };
  const pend = cand.filter((x) => x.estado === "pendiente");
  const elegido = pend.length === 1 ? pend[0] : cand.length === 1 ? cand[0] : null;
  if (!elegido) return { error: [L(`Hay ${cand.length} registros del usuario "${clave}". Usa el folio:`, "aviso"), ...cand.map((x) => L(`  ${x.folio}  ${x.estado}`))] };
  return { folio: elegido.folio };
}

async function folioRetiro(token: string, clave: string): Promise<{ folio?: string; error?: Linea[]; invalida?: boolean }> {
  if (/^RET-/i.test(clave)) return { folio: clave.toUpperCase() };
  const r = await llamarApi("/api/admin/retiros", {}, token);
  if (r.status === 401) return { invalida: true, error: [L("Sesión no válida o vencida (401).", "error")] };
  if (!r.ok) return { error: mostrarRespuesta("retiros", r) };
  const lista = esObjeto(r.datos) && Array.isArray(r.datos.retiros) ? (r.datos.retiros as { folio: string; usuario: string; estado: string }[]) : [];
  const cand = lista.filter((x) => String(x.usuario).toLowerCase() === clave.toLowerCase() && (x.estado === "pendiente" || x.estado === "autorizado"));
  if (cand.length === 1) return { folio: cand[0].folio };
  if (!cand.length) return { error: [L(`No encontré un retiro pendiente o autorizado de "${clave}". Usa el folio RET-…`, "error")] };
  return { error: [L(`"${clave}" tiene ${cand.length} retiros activos. Usa el folio:`, "aviso"), ...cand.map((x) => L(`  ${x.folio}  ${x.estado}`))] };
}

function revisar401(r: Respuesta, titulo: string): Resultado {
  if (r.status === 401) return { lineas: [L("Tu sesión de administrador expiró o no es válida (401). Entra de nuevo.", "error")], sesionInvalida: true };
  return { lineas: mostrarRespuesta(titulo, r) };
}

async function get(token: string, ruta: string, titulo: string): Promise<Resultado> {
  return revisar401(await llamarApi(ruta, {}, token), titulo);
}

const MONTO = /^\$?\s*(\d{1,9})(?:[.,](\d{1,2}))?$/;
function montoTexto(t: string): string | null {
  const m = MONTO.exec(t.trim());
  if (!m) return null;
  const ent = m[1].replace(/^0+(?=\d)/, "");
  const dec = (m[2] || "").padEnd(2, "0");
  if (/^0+$/.test(ent) && /^0+$/.test(dec)) return null;
  return `${ent}.${dec}`;
}

export async function ejecutarComando(linea: string, ses: SesionTerminal): Promise<Resultado> {
  const partes = partir(linea.trim());
  if (!partes.length) return { lineas: [] };
  const cmd = partes[0].toLowerCase();
  const args = partes.slice(1);
  const token = ses.token;
  const uso = (u: string): Resultado => ({ lineas: [L("Uso: " + u, "aviso")] });

  switch (cmd) {
    case "ayuda": case "help": case "?":
      return { lineas: lineasAyuda() };
    case "limpiar": case "clear":
      return { lineas: [], limpiar: true };
    case "salir": case "exit": case "logout":
      return { lineas: [L("Sesión cerrada.", "ok")], salir: true };
    case "estado": {
      const rutas: [string, string][] = [["/api/health", "salud"], ["/api/registro/version", "registro"], ["/api/retiros/version", "retiros"]];
      const lineas: Linea[] = [];
      for (const [ruta, nombre] of rutas) {
        try {
          const t0 = Date.now();
          const r = await llamarApi(ruta);
          lineas.push(...mostrarRespuesta(`${nombre} · GET ${ruta} · ${Date.now() - t0} ms`, r));
        } catch (e) {
          lineas.push(L(`[${nombre}] ${e instanceof Error ? e.message : "error"}`, "error"));
        }
      }
      const exp = expiraToken(token);
      lineas.push(L(`sesión: ${ses.usuario} (${ses.rol})` + (exp ? ` · vence ${new Date(exp).toLocaleString("es-MX")}` : ""), "tenue"));
      return { lineas };
    }
    case "registros": {
      const estado = args[0] ? args[0].toLowerCase() : "pendiente";
      return get(token, "/api/admin/registros" + (estado === "todos" ? "" : "?estado=" + encodeURIComponent(estado)), "GET /api/admin/registros");
    }
    case "retiros": {
      const estado = args[0] ? args[0].toLowerCase() : "";
      return get(token, "/api/admin/retiros" + (estado && estado !== "todos" ? "?estado=" + encodeURIComponent(estado) : ""), "GET /api/admin/retiros");
    }
    case "cep": return get(token, "/api/cep/comprobantes", "GET /api/cep/comprobantes");
    case "multiclabe": return get(token, "/api/cep/multiclabe", "GET /api/cep/multiclabe");
    case "payout": return get(token, "/api/payout/listar", "GET /api/payout/listar");
    case "proveedores": return get(token, "/api/payout/proveedores", "GET /api/payout/proveedores");
    case "auditoria": return get(token, "/api/admin/auditoria", "GET /api/admin/auditoria");

    case "aprobar": case "rechazar": {
      if (!args[0]) return uso(`${cmd} <folio|usuario>` + (cmd === "rechazar" ? " [motivo]" : ""));
      const res = await folioRegistro(token, args[0]);
      if (res.invalida) return { lineas: res.error!, sesionInvalida: true };
      if (!res.folio) return { lineas: res.error! };
      const folio = res.folio;
      const motivo = cmd === "rechazar" ? (args.slice(1).join(" ") || "No aprobado") : "";
      return {
        lineas: [L(`Vas a ${cmd.toUpperCase()} el registro ${folio}${args[0].toUpperCase() !== folio ? ` (usuario ${args[0]})` : ""}${motivo ? ` · motivo: ${motivo}` : ""}.`, "aviso"), L("¿Confirmas? (si/no)", "aviso")],
        pendiente: {
          descripcion: `${cmd} ${folio}`,
          ejecutar: async () => revisar401(await llamarApi("/api/admin/registros", { method: "POST", body: JSON.stringify({ folio, accion: cmd, motivo }) }, token), `POST /api/admin/registros · ${cmd} ${folio}`),
        },
      };
    }
    case "autorizar": case "rechazar-retiro": {
      if (!args[0]) return uso(`${cmd} <folio>` + (cmd === "rechazar-retiro" ? " [motivo]" : ""));
      const res = await folioRetiro(token, args[0]);
      if (res.invalida) return { lineas: res.error!, sesionInvalida: true };
      if (!res.folio) return { lineas: res.error! };
      const folio = res.folio;
      const accion = cmd === "autorizar" ? "autorizar" : "rechazar";
      const motivo = accion === "rechazar" ? (args.slice(1).join(" ") || "Rechazado por el administrador") : "";
      return {
        lineas: [L(`Vas a ${accion.toUpperCase()} el retiro ${folio}${motivo ? ` · motivo: ${motivo}` : ""}.`, "aviso"), L("¿Confirmas? (si/no)", "aviso")],
        pendiente: {
          descripcion: `${accion} retiro ${folio}`,
          ejecutar: async () => revisar401(await llamarApi("/api/admin/retiros", { method: "POST", body: JSON.stringify({ folio, accion, motivo }) }, token), `POST /api/admin/retiros · ${accion} ${folio}`),
        },
      };
    }
    case "abono": {
      if (args.length < 2) return uso("abono <usuario> <monto> [concepto]");
      const usuario = args[0].toLowerCase();
      const monto = montoTexto(args[1]);
      if (!monto) return { lineas: [L("Monto no válido. Ejemplo: abono juan 150.00", "aviso")] };
      const concepto = args.slice(2).join(" ") || "Abono interno RMV";
      return {
        lineas: [L(`Vas a registrar un ABONO INTERNO RMV de $${monto} MXN a "${usuario}" · concepto: ${concepto}.`, "aviso"), L("¿Confirmas? (si/no)", "aviso")],
        pendiente: {
          descripcion: `abono ${usuario} ${monto}`,
          ejecutar: async () => revisar401(await llamarApi("/api/admin/libro/abono", { method: "POST", body: JSON.stringify({ usuario, monto, concepto }) }, token), "POST /api/admin/libro/abono"),
        },
      };
    }
    default:
      return { lineas: [L(`Comando no reconocido: "${cmd}". Escribe "ayuda" para ver la lista.`, "error")] };
  }
}

export function esSi(t: string) { return /^(si|sí|s|yes|y)$/i.test(t.trim()); }
export function esNo(t: string) { return /^(no|n)$/i.test(t.trim()); }
