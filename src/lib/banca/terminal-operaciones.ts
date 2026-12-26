/**
 * Terminal de Operaciones (#/operaciones) · lógica de comandos.
 * Cada comando se traduce SOLO a una llamada fija de la API de RMV (relé de Cloudflare → servidor de Raúl).
 * No es una terminal del teléfono: no ejecuta comandos del sistema ni acepta rutas libres.
 * Los comandos que mueven dinero o cambian estados (aprobar, rechazar, autorizar, rechazar-retiro, abono)
 * se ejecutan de inmediato, sin preguntas de confirmación.
 */
import { RELE_RMV, ErrorRmv, esRolAdmin } from "./registro-seguro";

export type SesionTerminal = { token: string; usuario: string; rol: string };
export const CLAVE_SESION_ADMIN = "rmv_admin_sesion";

export type Respuesta = { status: number; ok: boolean; datos: unknown };

/** Llamada a una ruta fija del relé. Devuelve el cuerpo tal cual lo manda la API (también en errores). */
export async function llamarApi(ruta: string, init: RequestInit = {}, token?: string): Promise<Respuesta> {
  if (!ruta.startsWith("/api/")) throw new Error("Ruta no permitida");
  const headers: Record<string, string> = { "Content-Type": "application/json", ...((init.headers as Record<string, string>) || {}) };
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

export const AYUDA: [string, [string, string][]][] = [
  ["General", [
    ["ayuda", "muestra esta lista"],
    ["estado", "salud del servidor y versiones de registro y retiros"],
    ["portal", "enlaces a las secciones de la banca (SPEI, pagos, pasarela, retiros, afiliados)"],
    ["limpiar", "limpia la pantalla"],
    ["salir", "cierra la sesión de administrador"],
  ]],
  ["Administración", [
    ["registros [estado]", "registros de usuarios (por defecto: pendientes)"],
    ["aprobar <folio|usuario>", "aprueba un registro pendiente"],
    ["rechazar <folio|usuario> [motivo]", "rechaza un registro"],
    ["auditoria", "bitácora de auditoría del registro seguro"],
    ["cep", "comprobantes CEP internos"],
    ["multiclabe", "cuentas multiclabe CEP"],
  ]],
  ["Dinero interno (libro RMV)", [
    ["abono <usuario> <monto> [concepto]", "abono interno RMV a un usuario aprobado"],
    ["transferir <origen> <destino> <monto> [concepto]", "transferencia interna RMV entre dos usuarios aprobados, ordenada por el administrador"],
    ["saldo", "saldo del servidor"],
    ["cuentas", "cuentas del libro del servidor"],
    ["cuenta-maestra", "cuenta maestra"],
    ["libro-cuenta", "cuenta interna RMV de la sesión"],
    ["libro-movimientos", "movimientos internos RMV de la sesión"],
    ["movimientos [n]", "últimos movimientos del libro del servidor"],
  ]],
  ["Envíos y pagos", [
    ["payout | pagos | envios", "pagos (payout) registrados"],
    ["proveedores", "proveedores de payout y si están disponibles"],
    ["payout-estado <folio>", "estado de un payout PAY-…"],
    ["enviar <clabe18> <monto> [nombre] [concepto]", "envía un payout por el proveedor configurado (no envía si no hay proveedor)"],
    ["pasarela", "operaciones y estadísticas de la pasarela"],
    ["afiliado-envios", "envíos registrados de afiliados"],
    ["afiliado-pagos", "pagos registrados de afiliados"],
    ["estado-cuenta", "estado de cuenta Bancomer registrado en el servidor"],
    ["timbrado-retiro", "timbrado de retiro ATM"],
  ]],
  ["Retiros con token", [
    ["retiros [estado]", "retiros en efectivo RMV (todos, o filtrados por estado)"],
    ["retiro-token", "retiros autorizados que esperan cobro con código y PIN"],
    ["autorizar <folio>", "autoriza un retiro pendiente"],
    ["rechazar-retiro <folio> [motivo]", "rechaza un retiro"],
    ["cobrar <codigo10> <pin4>", "cobra en punto RMV un retiro autorizado"],
  ]],
  ["Interbancario", [
    ["interbancaria | spei", "estado real de SPEI interbancario y órdenes SPEI de salida"],
    ["spei-ordenes", "órdenes SPEI de salida registradas"],
    ["spei-orden <clabe18> <monto> [beneficiario] [concepto]", "crea una orden SPEI de salida solo si hay proveedor conectado"],
    ["envio-externo <cuenta_origen> <clabe18> <monto> [beneficiario] [concepto]", "envío externo SPEI solo si hay proveedor conectado"],
    ["swift <cuenta_beneficiario> <monto> [nombre] [bic] [moneda]", "envío SWIFT solo si hay proveedor conectado"],
  ]],
];

export function lineasAyuda(): Linea[] {
  const out: Linea[] = [L("Comandos disponibles (cada uno llama solo a una ruta fija de la API de RMV):", "titulo")];
  for (const [seccion, cmds] of AYUDA) {
    out.push(L("── " + seccion + " ──", "titulo"));
    for (const [c, d] of cmds) out.push(L("  " + c, "ok"), L("      " + d, "tenue"));
  }
  out.push(L("Flechas ↑ ↓: historial de comandos. Los comandos se ejecutan de inmediato.", "tenue"));
  return out;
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
function nuevaIdem(): string {
  try { return "term-" + crypto.randomUUID(); } catch { return "term-" + Date.now().toString(36) + "-" + Math.random().toString(36).slice(2, 10); }
}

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
        lineas: [L(`${cmd.toUpperCase()} el registro ${folio}${args[0].toUpperCase() !== folio ? ` (usuario ${args[0]})` : ""}${motivo ? ` · motivo: ${motivo}` : ""}.`, "aviso")],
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
        lineas: [L(`${accion.toUpperCase()} el retiro ${folio}${motivo ? ` · motivo: ${motivo}` : ""}.`, "aviso")],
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
        lineas: [L(`registrar un ABONO INTERNO RMV de $${monto} MXN a "${usuario}" · concepto: ${concepto}.`, "aviso")],
        pendiente: {
          descripcion: `abono ${usuario} ${monto}`,
          ejecutar: async () => revisar401(await llamarApi("/api/admin/libro/abono", { method: "POST", body: JSON.stringify({ usuario, monto, concepto }) }, token), "POST /api/admin/libro/abono"),
        },
      };
    }
    case "portal":
      return { lineas: [
        L("Secciones del portal (abre el enlace):", "titulo"),
        L("  SPEI / interbancario:      #/banca/spei", "ok"),
        L("  Pagos:                     #/banca/pagos", "ok"),
        L("  Pasarela y conciliación:   #/banca/pasarela", "ok"),
        L("  Comprobantes RMV:          #/banca/comprobantes", "ok"),
        L("  Afiliados · envíos:        #/afiliado/envios", "ok"),
        L("  Afiliados · pagos:         #/afiliado/pagos", "ok"),
        L("  Registro y administrador:  #/registro", "ok"),
        L("  Mi cuenta y retiros (usuario): #/registro/entrar", "ok"),
      ] };

    case "cuentas": return get(token, "/api/cuentas", "GET /api/cuentas");
    case "movimientos": {
      const n = Math.max(1, Math.min(200, parseInt(args[0] || "20", 10) || 20));
      return get(token, "/api/transacciones?limite=" + n, "GET /api/transacciones");
    }
    case "pagos": case "envios": case "payout": {
      if (cmd === "payout" && args[0] && /^PAY-/i.test(args[0])) {
        return get(token, "/api/payout/estado/" + encodeURIComponent(args[0].toUpperCase()), "GET /api/payout/estado");
      }
      return get(token, "/api/payout/listar", "GET /api/payout/listar");
    }
    case "payout-estado": {
      if (!args[0]) return uso("payout-estado <folio PAY-…>");
      return get(token, "/api/payout/estado/" + encodeURIComponent(args[0].toUpperCase()), "GET /api/payout/estado");
    }
    case "pasarela": {
      const a = await get(token, "/api/pasarela/stats", "GET /api/pasarela/stats");
      if (a.sesionInvalida) return a;
      const b = await get(token, "/api/pasarela/operaciones", "GET /api/pasarela/operaciones");
      return { lineas: [...a.lineas, ...b.lineas], sesionInvalida: b.sesionInvalida };
    }
    case "enviar": {
      if (args.length < 2) return uso("enviar <clabe18> <monto> [nombre] [concepto]");
      const clabe = args[0].replace(/\D/g, "");
      if (clabe.length !== 18) return { lineas: [L("La CLABE debe tener 18 dígitos.", "aviso")] };
      const monto = montoTexto(args[1]);
      if (!monto) return { lineas: [L("Monto no válido. Ejemplo: enviar 012345678901234567 150.00 Juan", "aviso")] };
      const nombre = args[2] || "";
      const concepto = args.slice(3).join(" ") || "Payout RMV";
      const previo: Linea[] = [];
      for (const [ruta, nombre] of [["/api/spei/config", "GET /api/spei/config"], ["/api/conexiones", "GET /api/conexiones"]] as [string, string][]) {
        const q = await llamarApi(ruta, {}, token);
        if (q.status === 401) return revisar401(q, nombre);
        previo.push(...mostrarRespuesta(nombre, q));
      }
      const pr = await llamarApi("/api/payout/proveedores", {}, token);
      if (pr.status === 401) return revisar401(pr, "GET /api/payout/proveedores");
      const disp = esObjeto(pr.datos) ? Object.entries(pr.datos).filter(([, v]) => v === true || (esObjeto(v) && (v.disponible === true || v.configurado === true))).map(([k]) => k) : [];
      if (!pr.ok || disp.length === 0) {
        return { lineas: [
          ...previo,
          ...mostrarRespuesta("GET /api/payout/proveedores", pr),
          L("No hay proveedor de payout disponible: no se envió nada.", "error"),
        ] };
      }
      return {
        lineas: [
          ...previo,
          L(`ENVIAR un payout de $${monto} MXN a la CLABE ••••${clabe.slice(-4)}${nombre ? ` (${nombre})` : ""} · concepto: ${concepto}.`, "aviso"),
          L(`Proveedores disponibles: ${disp.join(", ")}. El resultado lo decide el proveedor; aquí se mostrará tal cual.`, "tenue"),
        ],
        pendiente: {
          descripcion: `enviar ${monto}`,
          ejecutar: async () => revisar401(await llamarApi("/api/payout", { method: "POST", body: JSON.stringify({ clabe, monto, nombre, concepto }) }, token), "POST /api/payout"),
        },
      };
    }
    case "transferir": {
      // Administrador: POST /api/admin/libro/transferir {origen, destino, monto, concepto, idempotencia}.
      // Sesión que no es de administrador: ruta de usuario POST /api/libro/transferir (descuenta de su propia cuenta).
      const admin = esRolAdmin(ses.rol);
      const idem = nuevaIdem();
      if (admin) {
        if (args.length < 3) return uso("transferir <origen> <destino> <monto> [concepto]");
        const origen = args[0].toLowerCase();
        const destino = args[1].toLowerCase();
        const monto = montoTexto(args[2]);
        if (!monto) return { lineas: [L("Monto no válido. Ejemplo: transferir ana luis 150.00", "aviso")] };
        if (origen === destino) return { lineas: [L("El origen y el destino son el mismo usuario.", "aviso")] };
        const concepto = args.slice(3).join(" ") || "Transferencia interna RMV (administrador)";
        return {
          lineas: [
            L(`TRANSFERENCIA INTERNA RMV de $${monto} MXN: de "${origen}" a "${destino}" · concepto: ${concepto}.`, "aviso"),
            L("Libro interno RMV. No sale a SPEI ni a ningún banco.", "tenue"),
          ],
          pendiente: {
            descripcion: `transferir ${origen} ${destino} ${monto}`,
            ejecutar: async () => {
              const r = await llamarApi("/api/admin/libro/transferir", { method: "POST", body: JSON.stringify({ origen, destino, monto, concepto, idempotencia: idem }) }, token);
              const res = revisar401(r, "POST /api/admin/libro/transferir");
              if (r.status === 404 || r.status === 405) {
                const msg = esObjeto(r.datos) && typeof r.datos.error === "string" ? r.datos.error : "";
                if (!/cuenta/i.test(msg)) res.lineas.push(L("El servidor todavía no tiene la transferencia de administrador. Hay que instalar la actualización del servidor en Termux.", "aviso"));
              }
              return res;
            },
          },
        };
      }
      if (args.length < 2) return uso("transferir <usuario_destino> <monto> [concepto]");
      const destino = args[0].toLowerCase();
      const monto = montoTexto(args[1]);
      if (!monto) return { lineas: [L("Monto no válido. Ejemplo: transferir luis 150.00", "aviso")] };
      const concepto = args.slice(2).join(" ") || "Movimiento interno RMV";
      return {
        lineas: [L(`TRANSFERENCIA INTERNA RMV de $${monto} MXN a "${destino}" · concepto: ${concepto}.`, "aviso")],
        pendiente: {
          descripcion: `transferir ${destino} ${monto}`,
          ejecutar: async () => revisar401(await llamarApi("/api/libro/transferir", { method: "POST", body: JSON.stringify({ destino, monto, concepto, idempotencia: idem }) }, token), "POST /api/libro/transferir"),
        },
      };
    }
    case "retiro-token": {
      const r = await llamarApi("/api/admin/retiros?estado=autorizado", {}, token);
      const res = revisar401(r, "GET /api/admin/retiros?estado=autorizado");
      res.lineas.unshift(
        L("Retiros con token: el usuario pide el retiro, el administrador lo autoriza y el usuario revela en su app", "titulo"),
        L("un código de 10 dígitos y un PIN de 4 dígitos. En el punto RMV se capturan con: cobrar <codigo> <pin>", "titulo"),
      );
      return res;
    }
    case "cobrar": {
      if (args.length < 2) return uso("cobrar <codigo10> <pin4>");
      const codigo = args[0].replace(/\D/g, "");
      const pin = args[1].replace(/\D/g, "");
      if (codigo.length !== 10 || pin.length !== 4) return { lineas: [L("El código debe tener 10 dígitos y el PIN 4 dígitos.", "aviso")] };
      return {
        lineas: [
          L(`COBRAR un retiro con el código ••••••${codigo.slice(-4)} y su PIN.`, "aviso"),
          L("Si el código y el PIN son correctos, el retiro queda cobrado y se descuenta del libro interno. Entrega el efectivo solo después de ver el monto que responda el servidor.", "tenue"),
        ],
        pendiente: {
          descripcion: "cobrar retiro",
          ejecutar: async () => revisar401(await llamarApi("/api/admin/retiros/cobrar", { method: "POST", body: JSON.stringify({ codigo, pin }) }, token), "POST /api/admin/retiros/cobrar"),
        },
      };
    }
    case "saldo": return get(token, "/api/saldo", "GET /api/saldo");
    case "cuenta-maestra": return get(token, "/api/cuenta-maestra", "GET /api/cuenta-maestra");
    case "libro-cuenta": return get(token, "/api/libro/cuenta", "GET /api/libro/cuenta");
    case "libro-movimientos": return get(token, "/api/libro/movimientos", "GET /api/libro/movimientos");
    case "afiliado-envios": return get(token, "/api/afiliado/envios", "GET /api/afiliado/envios");
    case "afiliado-pagos": return get(token, "/api/afiliado/pagos", "GET /api/afiliado/pagos");
    case "estado-cuenta": return get(token, "/api/bancomer/estado-cuenta", "GET /api/bancomer/estado-cuenta");
    case "timbrado-retiro": return get(token, "/api/atm/retiro/timbrado", "GET /api/atm/retiro/timbrado");
    case "spei-orden": case "envio-externo": case "swift": {
      const esSwift = cmd === "swift";
      const esExt = cmd === "envio-externo";
      let cuerpo: Record<string, string>;
      let resumen: string;
      if (esExt) {
        if (args.length < 3) return uso("envio-externo <cuenta_origen> <clabe18> <monto> [beneficiario] [concepto]");
        const clabe = args[1].replace(/\D/g, "");
        const monto = montoTexto(args[2]);
        if (clabe.length !== 18 || !monto) return { lineas: [L("CLABE de 18 dígitos y monto válido requeridos.", "aviso")] };
        cuerpo = { cuenta_origen: args[0], clabe, monto, beneficiario: args[3] || "", concepto: args.slice(4).join(" ") || "Envío externo RMV" };
        resumen = `ENVÍO EXTERNO de $${monto} MXN desde ${args[0]} a la CLABE ••••${clabe.slice(-4)}`;
      } else if (esSwift) {
        if (args.length < 2) return uso("swift <cuenta_beneficiario> <monto> [nombre] [bic] [moneda]");
        const monto = montoTexto(args[1]);
        if (!monto) return { lineas: [L("Monto no válido.", "aviso")] };
        cuerpo = { beneficiario_cuenta: args[0], monto, beneficiario_nombre: args[2] || "" };
        if (args[3]) cuerpo.beneficiario_bic = args[3].toUpperCase();
        if (args[4]) cuerpo.moneda = args[4].toUpperCase();
        resumen = `ENVÍO SWIFT de ${monto} ${cuerpo.moneda || "USD"} a la cuenta ••••${args[0].slice(-4)}`;
      } else {
        if (args.length < 2) return uso("spei-orden <clabe18> <monto> [beneficiario] [concepto]");
        const clabe = args[0].replace(/\D/g, "");
        const monto = montoTexto(args[1]);
        if (clabe.length !== 18 || !monto) return { lineas: [L("CLABE de 18 dígitos y monto válido requeridos.", "aviso")] };
        cuerpo = { clabe, monto, beneficiario: args[2] || "", concepto: args.slice(3).join(" ") || "Orden SPEI RMV" };
        resumen = `ORDEN SPEI de $${monto} MXN a la CLABE ••••${clabe.slice(-4)}`;
      }
      const ruta = esExt ? "/api/envio_externo" : esSwift ? "/api/swift/enviar" : "/api/spei/orden";
      const lineas: Linea[] = [];
      const cfg = await llamarApi("/api/spei/config", {}, token);
      if (cfg.status === 401) return revisar401(cfg, "GET /api/spei/config");
      const cx = await llamarApi("/api/conexiones", {}, token);
      if (cx.status === 401) return revisar401(cx, "GET /api/conexiones");
      lineas.push(...mostrarRespuesta("GET /api/spei/config", cfg));
      lineas.push(...mostrarRespuesta("GET /api/conexiones", cx));
      const d = esObjeto(cfg.datos) ? cfg.datos : {};
      const provs = esObjeto(cx.datos) && esObjeto(cx.datos.proveedores) ? cx.datos.proveedores : {};
      const conectado = (v: unknown) => v === true || (esObjeto(v) && (v.configurado === true || v.disponible === true));
      const alguno = Object.values(provs).some(conectado);
      const stp = Object.entries(provs).some(([k, v]) => k.toLowerCase() === "stp" && conectado(v));
      const ok = esSwift ? alguno : (stp || d.proveedor_url_configurada === true);
      if (!ok) {
        lineas.push(L(esSwift ? "No hay proveedor conectado: no se envió nada." : "SPEI interbancario: pendiente de conectar proveedor (STP). No se envió nada.", "error"));
        return { lineas };
      }
      const idem = nuevaIdem();
      lineas.push(L(`registrar: ${resumen}.`, "aviso"));
      return {
        lineas,
        pendiente: {
          descripcion: cmd,
          ejecutar: async () => revisar401(await llamarApi(ruta, { method: "POST", headers: { "Idempotency-Key": idem }, body: JSON.stringify(cuerpo) }, token), `POST ${ruta}`),
        },
      };
    }
    case "spei-ordenes": return get(token, "/api/spei/ordenes", "GET /api/spei/ordenes");
    case "interbancaria": case "interbancarias": case "spei": {
      const lineas: Linea[] = [];
      const cfg = await llamarApi("/api/spei/config", {}, token);
      if (cfg.status === 401) return revisar401(cfg, "GET /api/spei/config");
      const cx = await llamarApi("/api/conexiones", {}, token);
      if (cx.status === 401) return revisar401(cx, "GET /api/conexiones");
      const d = esObjeto(cfg.datos) ? cfg.datos : {};
      const provs = esObjeto(cx.datos) && esObjeto(cx.datos.proveedores) ? cx.datos.proveedores : {};
      const stpRaw = Object.entries(provs).find(([k]) => k.toLowerCase() === "stp");
      const stpV = stpRaw ? stpRaw[1] : undefined;
      const stp = stpV === true || (esObjeto(stpV) && stpV.configurado === true);
      const proveedorOk = d.proveedor_url_configurada === true;
      if (cfg.ok) lineas.push(...mostrarRespuesta("GET /api/spei/config", cfg));
      if (cx.ok) lineas.push(...mostrarRespuesta("GET /api/conexiones", cx));
      if (!cfg.ok && !cx.ok) lineas.push(...mostrarRespuesta("GET /api/spei/config", cfg));
      if (stp || proveedorOk) {
        lineas.push(L(`SPEI interbancario: proveedor configurado (modo ${String(d.modo ?? "—")}, envío automático ${d.auto_execute === true ? "sí" : "no"}).`, "ok"));
      } else {
        lineas.push(L("SPEI interbancario: pendiente de conectar proveedor (STP)", "aviso"));
      }
      const ord = await llamarApi("/api/spei/ordenes", {}, token);
      if (ord.status === 401) return revisar401(ord, "GET /api/spei/ordenes");
      lineas.push(...mostrarRespuesta("GET /api/spei/ordenes", ord));
      lineas.push(L("Esta terminal no simula transferencias interbancarias ni genera folios o CEP.", "tenue"));
      return { lineas };
    }
    default:
      return { lineas: [L(`Comando no reconocido: "${cmd}". Escribe "ayuda" para ver la lista.`, "error")] };
  }
}

export function esSi(t: string) { return /^(si|sí|s|yes|y)$/i.test(t.trim()); }
export function esNo(t: string) { return /^(no|n)$/i.test(t.trim()); }
