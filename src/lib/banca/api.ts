/**
 * Cliente opcional para la API MAESTRA (Flask en Termux, publicada por túnel Cloudflare).
 * APAGADO por defecto: no se hace ninguna consulta hasta que el usuario activa
 * "Conectar con mi servidor" en Banca → Servidor. Si el servidor no responde, la Banca sigue en modo local.
 *
 * Dirección del servidor (en este orden):
 *   1. La que el usuario pegó en Banca → Servidor (localStorage, sin recompilar).
 *   2. VITE_RMV_API_URL al compilar.
 *   3. URL_PRODUCCION_CF (túnel fijo, solo como respaldo).
 *
 * Autorización: el usuario escribe en tiempo de ejecución su RMV_STATIC_AUTH_TOKEN o entra con
 * usuario/contraseña (JWT). Nunca se guarda un token en el código ni en el repositorio.
 */
const CLAVE_URL = "rmv-api-url";
const CLAVE_TOKEN = "rmv-api-token";
const CLAVE_ACTIVA = "rmv-api-activa";

/** Túnel de respaldo (cloudflared). Cambia al reiniciar: pega la nueva dirección en Banca → Servidor. */
export const URL_PRODUCCION_CF = "https://roulette-rhythm-kurt-showed.trycloudflare.com";

/** Direcciones de pruebas viejas (localhost / IP de red local) que ya no sirven desde GitHub Pages. */
const URLS_LEGACY = [
  "http://10.24.85.184:5001",
  "http://10.24.85.184",
  "https://10.24.85.184:5001",
];

export const API_POR_DEFECTO = (
  (import.meta.env.VITE_RMV_API_URL as string | undefined)?.trim() || URL_PRODUCCION_CF
).replace(/\/+$/, "");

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
    if (!guardada || URLS_LEGACY.includes(guardada) || !normalizarUrl(guardada)) return API_POR_DEFECTO;
    return guardada;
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
  APLICADA: { etiqueta: "Aplicada (interna)", detalle: "Movimiento entre cuentas del libro interno.", tono: "ok" },
  CANCELADA: { etiqueta: "Cancelada", detalle: "Sin efecto.", tono: "neutro" },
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
export type CuentaApi = { id: number; numero: string; titular: string; saldo: Monto; moneda: string; activa: number; creada: string };
export type TxApi = { id: number; folio: string; tipo: string; monto: Monto; concepto: string; estado: string; firma: string; fecha: string };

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
    const data = (await res.json().catch(() => ({}))) as T & { error?: string };
    if (res.status === 401) throw new Error(data?.error || "Token no válido o vencido (401)");
    if (!res.ok) throw new Error(data?.error || `HTTP ${res.status}`);
    return data;
  } finally {
    clearTimeout(t);
  }
}

export type BanxicoResumen = {
  consultado_at: string;
  fuente: string;
  indicadores: Record<string, { valor: number | string; fecha: string }>;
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
  cuentas: () => pedir<CuentaApi[]>("/api/cuentas"),
  transacciones: (limite = 20) => pedir<TxApi[]>(`/api/transacciones?limite=${limite}`),
  modulos: () =>
    pedir<{ banxico: boolean; banxico_token: boolean; pasarela: boolean }>("/api/modulos", {}, 3000),
  banxico: () => pedir<BanxicoResumen>("/api/banxico/resumen", {}, 20000),
  pasarelaStats: () => pedir<PasarelaStats>("/api/pasarela/stats"),
  pasarelaOperaciones: () => pedir<PasarelaOp[]>("/api/pasarela/operaciones"),
  /** Transferencia interna (libro): ORDEN_PENDIENTE → APLICADA. Monto como texto "123.45". */
  transaccion: (d: { origen: string; destino: string; monto: string; concepto: string }, llave: string) =>
    pedir<{ status: string; folio: string; firma: string; monto: Monto; estado?: string }>(
      "/api/transaccion",
      { method: "POST", body: JSON.stringify(d) },
      8000,
      llave,
    ),
  speiConfig: () => pedir<SpeiConfig>("/api/spei/config"),
  speiOrdenes: () => pedir<SpeiOrden[]>("/api/spei/ordenes"),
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
};
