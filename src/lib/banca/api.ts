/**
 * Cliente opcional para la API MAESTRA (Flask en Termux, publicada por túnel Cloudflare).
 * APAGADO por defecto: no se hace ninguna consulta hasta que el usuario activa
 * "Conectar con mi servidor" en Banca → Servidor. Si el servidor no responde, la Banca sigue en modo local.
 *
 * Dirección del servidor (en este orden):
 *   1. La que el usuario pegó en Banca → Servidor (localStorage, sin recompilar).
 *   2. VITE_RMV_API_URL al compilar.
 *   3. URL_API_TERMUX: servidor de Termux en https://apibanco.rmvcapital.mx
 *
 * Autorización: el usuario escribe en tiempo de ejecución su RMV_STATIC_AUTH_TOKEN o entra con
 * usuario/contraseña (JWT). Nunca se guarda un token en el código ni en el repositorio.
 */
const CLAVE_URL = "rmv-api-url";
const CLAVE_TOKEN = "rmv-api-token";
const CLAVE_ACTIVA = "rmv-api-activa";

/** Servidor de Termux de Raúl. Dirección por defecto de la API. */
export const URL_API_TERMUX = "https://apibanco.rmvcapital.mx";
/** @deprecated relé de Cloudflare anterior; se reconoce solo para migrarlo al servidor de Termux. */
export const URL_RELE_FIJO = "https://rmv-api.rmv-201258.workers.dev";
/** @deprecated túnel trycloudflare anterior; se conserva solo para reconocerlo y migrarlo. */
export const URL_PRODUCCION_CF = "https://roulette-rhythm-kurt-showed.trycloudflare.com";

/** Direcciones viejas que se cambian por el servidor de Termux. */
const URLS_LEGACY = [
  URL_RELE_FIJO,
  URL_PRODUCCION_CF,
  "http://10.24.85.184:5001",
  "http://10.24.85.184",
  "https://10.24.85.184:5001",
];

export const API_POR_DEFECTO = (
  (import.meta.env.VITE_RMV_API_URL as string | undefined)?.trim() || URL_API_TERMUX
).replace(/\/+$/, "");

function esUrlLegacy(u: string): boolean {
  const n = normalizarUrl(u) ?? u.trim().replace(/\/+$/, "");
  if (URLS_LEGACY.includes(n) || URLS_LEGACY.includes(u.trim().replace(/\/+$/, ""))) return true;
  try {
    const host = new URL(n).hostname;
    return host === "rmv-api.rmv-201258.workers.dev" || host.endsWith(".trycloudflare.com");
  } catch {
    return false;
  }
}

/** Normaliza y valida una dirección: https://… (o http://localhost / 127.0.0.1 para pruebas en la PC). */
export function normalizarUrl(u: string): string | null {
  const limpia = u.trim().replace(/\/+$/, "");
  try {
    const p = new URL(limpia);
    if (p.protocol === "https:") return `${p.origin}${p.pathname.replace(/\/+$/, "")}`;
    if (p.protocol === "http:" && /^(localhost|127\.0\.0\.1)$/.test(p.hostname)) return p.origin;
    return null;
  } catch {
    return null;
  }
}

/** ¿El usuario activó la conexión con su servidor? (por defecto: no) */
export function apiActiva(): boolean {
  try {
    return localStorage.getItem(CLAVE_ACTIVA) === "1";
  } catch {
    return false;
  }
}
export function guardarApiActiva(activa: boolean) {
  try {
    if (activa) localStorage.setItem(CLAVE_ACTIVA, "1");
    else localStorage.removeItem(CLAVE_ACTIVA);
  } catch {
    /* sin almacenamiento */
  }
}

export function urlApi(): string {
  try {
    const guardada = localStorage.getItem(CLAVE_URL);
    if (!guardada || esUrlLegacy(guardada) || !normalizarUrl(guardada)) {
      if (guardada && esUrlLegacy(guardada)) localStorage.setItem(CLAVE_URL, API_POR_DEFECTO);
      return API_POR_DEFECTO;
    }
    return normalizarUrl(guardada) ?? API_POR_DEFECTO;
  } catch {
    return API_POR_DEFECTO;
  }
}

/** Guarda la dirección pegada por el usuario. Devuelve false si no es válida. Vacía = volver al valor por defecto. */
export function guardarUrlApi(url: string): boolean {
  try {
    if (!url.trim()) {
      localStorage.removeItem(CLAVE_URL);
      return true;
    }
    const n = normalizarUrl(url);
    if (!n) return false;
    localStorage.setItem(CLAVE_URL, n);
    return true;
  } catch {
    return false;
  }
}

/* ───────────── Token (escrito por el usuario; nunca en el código) ───────────── */
export function tokenApi(): string | null {
  try {
    return sessionStorage.getItem(CLAVE_TOKEN) || localStorage.getItem(CLAVE_TOKEN);
  } catch {
    return null;
  }
}
/** ¿El token está recordado en este navegador (localStorage) y no solo en la pestaña? */
export function tokenRecordado(): boolean {
  try {
    return Boolean(localStorage.getItem(CLAVE_TOKEN));
  } catch {
    return false;
  }
}
/**
 * Guarda el token (RMV_STATIC_AUTH_TOKEN o JWT). Por defecto solo en esta pestaña (sessionStorage);
 * con `recordar` también en este navegador (localStorage). `null` lo borra de ambos.
 */
export function guardarToken(t: string | null, recordar = false) {
  try {
    sessionStorage.removeItem(CLAVE_TOKEN);
    localStorage.removeItem(CLAVE_TOKEN);
    const v = t?.trim();
    if (!v) return;
    sessionStorage.setItem(CLAVE_TOKEN, v);
    if (recordar) localStorage.setItem(CLAVE_TOKEN, v);
  } catch {
    /* sin almacenamiento */
  }
}

/* ───────────── Montos: la API puede mandarlos como texto ("1234.50") ───────────── */
export type Monto = number | string;
/** Para mostrar en pantalla (no para cálculos de dinero). */
export function aNumero(m: Monto | null | undefined): number {
  const n = Number(String(m ?? "0").replace(/,/g, ""));
  return Number.isFinite(n) ? n : 0;
}
/** Texto con 2 decimales exactos para enviar a la API (sin pasar por float). Null si no es válido o ≤ 0. */
export function montoParaApi(texto: string): string | null {
  const t = texto.replace(/[,\s]/g, "");
  const m = /^(\d+)(?:\.(\d{1,2}))?$/.exec(t);
  if (!m) return null;
  const entero = m[1].replace(/^0+(?=\d)/, "");
  const dec = (m[2] || "").padEnd(2, "0");
  if (/^0+$/.test(entero) && /^0+$/.test(dec)) return null;
  return `${entero}.${dec}`;
}

/* ───────────── Estados del libro (API endurecida) ───────────── */
export const ESTADOS: Record<string, { etiqueta: string; detalle: string; tono: "pendiente" | "ok" | "error" | "neutro" }> = {
  ORDEN_PENDIENTE: { etiqueta: "Orden pendiente", detalle: "Registrada, aún no enviada ni pagada.", tono: "pendiente" },
  ENVIADA_PROVEEDOR: { etiqueta: "Enviada al proveedor", detalle: "En espera de confirmación externa.", tono: "pendiente" },
  ERROR_PROVEEDOR: { etiqueta: "Error del proveedor", detalle: "El proveedor rechazó o no respondió. No se movió dinero.", tono: "error" },
  CONCILIADA: { etiqueta: "Conciliada", detalle: "Cuadrada con un comprobante externo del proveedor.", tono: "ok" },
  APLICADA: { etiqueta: "Aplicada (interna)", detalle: "Movimiento entre cuentas.", tono: "ok" },
  CANCELADA: { etiqueta: "Cancelada", detalle: "Sin efecto.", tono: "neutro" },
  ENVIADO: { etiqueta: "Enviado (sin confirmar)", detalle: "El proveedor aceptó la solicitud; falta comprobante.", tono: "pendiente" },
  FALLIDO: { etiqueta: "Fallido", detalle: "Ningún proveedor lo aceptó. No se movió dinero.", tono: "error" },
  CONFIRMADA: { etiqueta: "Confirmada (registro anterior)", detalle: "Estado de registros previos al endurecimiento.", tono: "neutro" },
};
export function estadoInfo(e: string | null | undefined) {
  const k = (e || "").toUpperCase();
  return ESTADOS[k] ?? { etiqueta: e || "—", detalle: "Estado no reconocido.", tono: "neutro" as const };
}

/** Llave única por operación de dinero; reusar la misma en reintentos evita duplicados. */
export function nuevaLlaveIdempotencia(): string {
  try {
    return crypto.randomUUID();
  } catch {
    return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`;
  }
}

export type Salud = { status: string; version?: string; timestamp?: string };

/** ¿La dirección es el servidor de Termux por defecto? */
export function esServidorTermux(u: string = urlApi()): boolean {
  try {
    return new URL(u).hostname === "apibanco.rmvcapital.mx";
  } catch {
    return false;
  }
}

/** @deprecated el relé de Cloudflare ya no es la dirección por defecto. */
export function esRele(u: string = urlApi()): boolean {
  try {
    return new URL(u).hostname.endsWith(".workers.dev");
  } catch {
    return false;
  }
}

/**
 * Prueba de salud con latencia (ruta pública /api/health, sin token).
 *  - "en_linea": el servidor de Termux respondió /api/health.
 *  - "tunel_caido": hubo respuesta 503 {status:"offline"}.
 *  - "error_http": hubo respuesta pero con error (p. ej. 502).
 *  - "sin_respuesta": no se pudo leer respuesta (servidor apagado, CORS o sin red).
 *  - "apagado": la conexión está desactivada en este navegador; igual se puede sondear con forzar.
 */
export type Sonda = {
  estado: "en_linea" | "tunel_caido" | "error_http" | "sin_respuesta" | "apagado";
  ms: number | null;
  http: number | null;
  salud: Salud | null;
  url: string;
};
export async function sondearSalud(ms = 8000, forzar = false): Promise<Sonda> {
  const url = urlApi();
  if (!forzar && !apiActiva()) return { estado: "apagado", ms: null, http: null, salud: null, url };
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), ms);
  const t0 = performance.now();
  try {
    const res = await fetch(`${url}/api/health`, { signal: ctrl.signal, cache: "no-store" });
    const dt = Math.round(performance.now() - t0);
    const data = (await res.json().catch(() => null)) as (Salud & { status?: string }) | null;
    if (res.ok) return { estado: "en_linea", ms: dt, http: res.status, salud: data, url };
    if (res.status === 503 && data?.status === "offline") return { estado: "tunel_caido", ms: dt, http: 503, salud: null, url };
    return { estado: "error_http", ms: dt, http: res.status, salud: null, url };
  } catch {
    return { estado: "sin_respuesta", ms: null, http: null, salud: null, url };
  } finally {
    clearTimeout(t);
  }
}
export type CuentaApi = { id: number; numero: string; titular: string; saldo: Monto; moneda: string; activa: number; creada: string };
export type TxApi = { id: number; folio: string; tipo: string; monto: Monto; concepto: string; estado: string; firma: string; fecha: string };

/**
 * Acepta un arreglo o un objeto envuelto (`{cuentas}`, `{transacciones}`, …).
 * Descarta filas nulas o que no son objeto (la API a veces envuelve o manda huecos).
 */
export function listaDe<T extends object>(data: unknown, claves: string[] = []): T[] {
  const filas = (v: unknown): T[] =>
    Array.isArray(v) ? v.filter((x): x is T => x != null && typeof x === "object") : [];
  if (Array.isArray(data)) return filas(data);
  if (data && typeof data === "object") {
    const rec = data as Record<string, unknown>;
    for (const k of claves) {
      if (Array.isArray(rec[k])) return filas(rec[k]);
    }
    const arrs = Object.values(rec).filter(Array.isArray);
    if (arrs.length === 1) return filas(arrs[0]);
  }
  return [];
}

async function pedirLista<T extends object>(ruta: string, claves: string[], ms?: number): Promise<T[]> {
  return listaDe<T>(await pedir<unknown>(ruta, {}, ms), claves);
}

async function pedir<T>(ruta: string, init: RequestInit = {}, ms = 5000, idempotencia?: string): Promise<T> {
  if (!apiActiva()) throw new Error("Conexión con el servidor desactivada (modo local)");
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), ms);
  const headers = new Headers(init.headers);
  const tok = tokenApi();
  if (tok) headers.set("Authorization", `Bearer ${tok}`);
  if (init.body) headers.set("Content-Type", "application/json");
  if (idempotencia) headers.set("Idempotency-Key", idempotencia);
  try {
    let res: Response;
    try {
      res = await fetch(`${urlApi()}${ruta}`, { ...init, headers, signal: ctrl.signal });
    } catch {
      throw new Error("Sin conexión con el servidor");
    }
    const data = (await res.json().catch(() => ({}))) as T & { error?: string; detalle?: string };
    if (res.status === 401) throw new Error(data?.error || "Token no válido o vencido (401)");
    if (!res.ok) throw new Error(data?.error || data?.detalle || `HTTP ${res.status}`);
    return data;
  } finally {
    clearTimeout(t);
  }
}

export type BanxicoIndicador = { valor: number | string; fecha: string; id?: string; titulo?: string };
export type BanxicoResumen = {
  consultado_at: string;
  fuente: string;
  indicadores: Record<string, BanxicoIndicador>;
  por_serie?: Record<string, BanxicoIndicador>;
};
export type PasarelaStats = { total: number; pendientes: number; conciliados: number; monto_total: Monto; timestamp: string };
export type PasarelaOp = {
  id: number;
  folio: string;
  origen: string | null;
  cuenta_destino: string | null;
  monto: Monto;
  moneda: string;
  concepto: string | null;
  estado: string;
  metodo: string | null;
  conciliado: number;
  fecha_operacion: string | null;
  creado: string | null;
};
export type SpeiOrden = {
  folio: string;
  monto: Monto;
  moneda: string;
  concepto: string | null;
  cuenta_origen: string | null;
  cuenta_destino: string | null;
  estado: string;
  referencia_externa: string | null;
  conciliado: number;
  creado: string | null;
};
export type Conexiones = {
  proveedores: Record<string, { configurado: boolean }>;
  spei_auto_execute: boolean;
  timestamp: string;
};
export type PayoutApi = {
  folio: string;
  proveedor: string;
  monto: Monto;
  clabe: string;
  nombre: string | null;
  concepto: string | null;
  estado: string;
  creado: string | null;
};
export type ComprobanteApi = {
  folio: string;
  fecha: string;
  hora: string;
  banco_destino: string;
  clabe_destino: string;
  monto: Monto;
  concepto: string;
  creado: string | null;
  titulo: string;
  tipo?: string;
};
/** Consulta de un comprobante interno RMV (no es un CEP oficial de Banxico). */
export type ComprobanteVerificacion = {
  ok: boolean;
  folio: string;
  formato?: string;
  emisor?: string;
  firma_emisor_valida?: boolean;
  banco_destino_segun_clabe?: string;
  monto?: Monto;
  error?: string;
};
export type VoucherApi = {
  folio: string;
  timestamp_utc: string | null;
  sha256_xml_almacenado: string | null;
  sha256_xml_recalculado: string | null;
  integridad_ok: boolean;
  voucher_xml_descifrado: string | null;
  firma_digital: string | null;
};
export type ModulosApi = {
  banxico?: boolean;
  banxico_token?: boolean;
  pasarela?: boolean;
  oxxo?: boolean;
  recargas?: boolean;
  spei_salida?: boolean;
  conexiones?: boolean;
  tdc_lab?: boolean;
  token_cvv?: boolean;
  auditoria_casa?: boolean;
  cfdi_validar?: boolean;
  afiliados?: boolean;
  [k: string]: boolean | undefined;
};
export type SpeiConfig = { modo: string; auto_execute: boolean; proveedor_url_configurada: boolean; flujo: string };

export const api = {
  salud: () => pedir<Salud>("/api/health", {}, 3000),
  async entrar(usuario: string, password: string, recordar = false) {
    const r = await pedir<{ token: string; usuario: string; rol: string }>("/api/login", {
      method: "POST",
      body: JSON.stringify({ usuario, password }),
    });
    guardarToken(r.token, recordar);
    return r;
  },
  salir: () => guardarToken(null),
  cuentas: () => pedirLista<CuentaApi>("/api/cuentas", ["cuentas"]),
  transacciones: (limite = 20) => pedirLista<TxApi>(`/api/transacciones?limite=${limite}`, ["transacciones", "txs"]),
  async modulos() {
    const d = await pedir<unknown>("/api/modulos", {}, 3000);
    return d && typeof d === "object" && !Array.isArray(d) ? (d as ModulosApi) : {};
  },
  banxico: () => pedir<BanxicoResumen>("/api/banxico/resumen", {}, 20000),
  pasarelaStats: () => pedir<PasarelaStats>("/api/pasarela/stats"),
  pasarelaOperaciones: () => pedirLista<PasarelaOp>("/api/pasarela/operaciones", ["operaciones"]),
  /** Transferencia interna (libro): ORDEN_PENDIENTE → APLICADA. Monto como texto "123.45". */
  transaccion: (d: { origen: string; destino: string; monto: string; concepto: string }, llave: string) =>
    pedir<{ status: string; folio: string; firma: string; monto: Monto; estado?: string }>(
      "/api/transaccion",
      { method: "POST", body: JSON.stringify(d) },
      8000,
      llave,
    ),
  speiConfig: () => pedir<SpeiConfig>("/api/spei/config"),
  /** Solo lectura: por proveedor {configurado}. Nunca trae llaves. */
  async conexiones() {
    const d = await pedir<Conexiones>("/api/conexiones");
    const prov = d && typeof d.proveedores === "object" && d.proveedores ? d.proveedores : {};
    return { ...d, proveedores: prov };
  },
  payouts: (limite = 50) => pedirLista<PayoutApi>(`/api/payout/listar?limite=${limite}`, ["payouts", "ordenes"]),
  comprobantes: (limite = 50) => pedirLista<ComprobanteApi>(`/api/comprobante/listar?limite=${limite}`, ["comprobantes"]),
  /** Consulta por clave de rastreo / folio interno. Misma ruta que `rmv cep <CLAVE>`. */
  verificarComprobante: (clave: string) =>
    pedir<ComprobanteVerificacion>(`/api/comprobante/verificar/${encodeURIComponent(clave)}`),
  voucher: (folio: string) => pedir<VoucherApi>(`/api/voucher/${encodeURIComponent(folio)}`),
  speiOrdenes: () => pedirLista<SpeiOrden>("/api/spei/ordenes", ["ordenes"]),
  /** Crea una orden SPEI de salida (queda en ORDEN_PENDIENTE; no se paga sola). */
  speiOrden: (
    d: { clabe: string; monto: string; concepto: string; beneficiario: string; cuenta_origen?: string },
    llave: string,
  ) =>
    pedir<{ status: string; folio: string; monto: Monto; estado: string; error?: string }>(
      "/api/spei/orden",
      { method: "POST", body: JSON.stringify(d) },
      15000,
      llave,
    ),
  /** Concilia una orden: requiere el CEP real del proveedor/banco (sin CEP la API la rechaza). */
  speiConciliar: (d: { folio: string; cep: string; referencia_bancaria?: string }, llave: string) =>
    pedir<{ status: string; folio_spei?: string; folio_transaccion?: string; estado: string }>(
      "/api/spei/conciliar",
      { method: "POST", body: JSON.stringify(d) },
      15000,
      llave,
    ),
  /** Alta de un afiliado en la API (admin, servidor conectado). No devuelve la contraseña. */
  crearAfiliado: (d: { usuario: string; password: string; nombre: string; saldo_inicial?: string }) =>
    pedir<AfiliadoAdmin>("/api/usuarios", { method: "POST", body: JSON.stringify(d) }, 8000),
  listarAfiliados: () => pedir<{ usuarios: AfiliadoAdmin[]; total: number }>("/api/usuarios"),
  bajaAfiliado: (usuario: string) =>
    pedir<AfiliadoAdmin>(`/api/usuarios/${encodeURIComponent(usuario)}/baja`, { method: "POST", body: "{}" }),
  cuentaAfiliado: (usuario: string, saldo_inicial = "0.00") =>
    pedir<{ status: string; usuario: string; numero: string }>(
      `/api/usuarios/${encodeURIComponent(usuario)}/cuenta`,
      { method: "POST", body: JSON.stringify({ saldo_inicial }) },
    ),
};

export type AfiliadoAdmin = {
  usuario: string;
  nombre: string;
  rol: string;
  estado: string;
  debe_cambiar_clave: boolean;
  creado: string;
  cuentas: { numero: string; saldo: Monto; moneda: string; activa: number }[];
  saldo_libro: Monto;
  cuenta_nueva?: string;
  status?: string;
};
