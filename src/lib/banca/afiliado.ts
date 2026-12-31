/**
 * Sesión y datos del afiliado contra la API MAESTRA.
 * El JWT vive solo en sessionStorage (esta pestaña) y NO se mezcla con el
 * token de administrador de Banca → Servidor.
 * El login no exige haber pulsado «Conectar con mi servidor».
 */
import { urlApi } from "@/lib/banca/api";
import type { Monto } from "@/lib/banca/api";

const CLAVE_AFILIADO = "rmv-afiliado-token";

export const MENSAJE_ORDEN = "Orden registrada";

export function tokenAfiliado(): string | null {
  try {
    return sessionStorage.getItem(CLAVE_AFILIADO);
  } catch {
    return null;
  }
}

export function guardarTokenAfiliado(t: string | null) {
  try {
    if (!t?.trim()) sessionStorage.removeItem(CLAVE_AFILIADO);
    else sessionStorage.setItem(CLAVE_AFILIADO, t.trim());
  } catch {
    /* sin almacenamiento */
  }
}

export type CuentaAfiliado = {
  id: number;
  numero: string;
  titular: string;
  saldo: Monto;
  moneda: string;
  activa: number;
  creada: string;
};

export type StatusAfiliado = {
  usuario: string;
  nombre: string;
  rol: string;
  estado: string;
  debe_cambiar_clave: boolean;
  creado: string;
  cuentas: CuentaAfiliado[];
  saldo_libro: Monto;
};

export type OperacionAfiliado = {
  fuente?: string;
  folio: string;
  tipo?: string;
  monto: Monto;
  concepto?: string | null;
  estado?: string;
  origen?: string | null;
  destino?: string | null;
  rfc_destinatario?: string | null;
  rfc?: string | null;
  cuenta_origen?: string | null;
  cuenta_destino?: string | null;
  metodo?: string | null;
  fecha?: string;
  creado?: string | null;
};

export type OrdenAfiliado = {
  status?: string;
  folio: string;
  monto: Monto;
  estado: string;
  mensaje?: string;
  cuenta_origen?: string;
  destino?: string;
  timestamp?: string;
};

export type TokenAfiliado = {
  activado: boolean;
  periodo: number;
  algoritmo: string;
  codigo: string | null;
  restan: number | null;
  usuario?: string;
  otpauth?: string;
  mensaje?: string;
};

async function pedirAfiliado<T>(ruta: string, init: RequestInit = {}, ms = 8000, idempotencia?: string, conToken = true): Promise<T> {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), ms);
  const headers = new Headers(init.headers);
  if (conToken) {
    const tok = tokenAfiliado();
    if (tok) headers.set("Authorization", `Bearer ${tok}`);
  }
  if (init.body) headers.set("Content-Type", "application/json");
  if (idempotencia) headers.set("Idempotency-Key", idempotencia);
  try {
    let res: Response;
    try {
      res = await fetch(`${urlApi()}${ruta}`, { ...init, headers, signal: ctrl.signal, cache: "no-store" });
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

const ROLES_AFILIADO = new Set(["afiliado", "usuario"]);
const ROLES_ADMIN = new Set(["soberano", "admin"]);

export type LoginAfiliado =
  | { ok: true; usuario: string; rol: string; debe_cambiar_clave: boolean }
  | { ok: false; motivo: "credenciales" | "admin" | "red" | "baja"; error: string; token?: string; usuario?: string };

/** Intenta entrar como afiliado. No toca el token de administrador. */
export async function loginAfiliado(usuarioEscrito: string, clave: string): Promise<LoginAfiliado> {
  const usuario = usuarioEscrito.trim().toLowerCase();
  try {
    const r = await pedirAfiliado<{
      token: string;
      usuario: string;
      rol: string;
      estado?: string;
      debe_cambiar_clave?: boolean;
    }>(
      "/api/login",
      { method: "POST", body: JSON.stringify({ usuario, password: clave }) },
      5000,
      undefined,
      false,
    );
    if (ROLES_ADMIN.has((r.rol || "").toLowerCase())) {
      // Credenciales de administrador de la API: el portal las usa para abrir Banca Soberana.
      return { ok: false, motivo: "admin", error: "Esta cuenta es de administrador.", token: r.token, usuario: r.usuario };
    }
    if (!ROLES_AFILIADO.has((r.rol || "").toLowerCase())) {
      return { ok: false, motivo: "credenciales", error: "Usuario o contraseña incorrectos." };
    }
    if ((r.estado || "activa").toLowerCase() === "baja") {
      return { ok: false, motivo: "baja", error: "Este usuario fue dado de baja y no tiene acceso." };
    }
    guardarTokenAfiliado(r.token);
    return {
      ok: true,
      usuario: r.usuario,
      rol: r.rol,
      debe_cambiar_clave: r.debe_cambiar_clave === true,
    };
  } catch (e) {
    const msg = e instanceof Error ? e.message : "";
    if (/dado de baja/i.test(msg)) return { ok: false, motivo: "baja", error: "Este usuario fue dado de baja y no tiene acceso." };
    if (/invalidas|inválidas|401|incorrect/i.test(msg)) {
      return { ok: false, motivo: "credenciales", error: "Usuario o contraseña incorrectos." };
    }
    return { ok: false, motivo: "red", error: msg || "Sin conexión con el servidor." };
  }
}

export const afiliadoApi = {
  status: () => pedirAfiliado<StatusAfiliado>("/api/afiliado/status"),
  operaciones: (limite = 50) =>
    pedirAfiliado<{ operaciones: OperacionAfiliado[]; total: number }>(`/api/afiliado/operaciones?limite=${limite}`),
  envios: () => pedirAfiliado<{ envios: OperacionAfiliado[]; mensaje: string }>("/api/afiliado/envios"),
  registrarEnvio: (
    d: { clabe: string; monto: string; concepto: string; beneficiario: string; cuenta_origen?: string; rfc_destinatario?: string },
    llave: string,
  ) =>
    pedirAfiliado<OrdenAfiliado>(
      "/api/afiliado/envios",
      { method: "POST", body: JSON.stringify(d) },
      15000,
      llave,
    ),
  pagos: () => pedirAfiliado<{ pagos: OperacionAfiliado[]; mensaje: string }>("/api/afiliado/pagos"),
  registrarPago: (
    d: { destino: string; monto: string; concepto: string; cuenta_origen?: string; rfc_destinatario?: string },
    llave: string,
  ) =>
    pedirAfiliado<OrdenAfiliado>(
      "/api/afiliado/pagos",
      { method: "POST", body: JSON.stringify(d) },
      15000,
      llave,
    ),
  token: () => pedirAfiliado<TokenAfiliado>("/api/afiliado/token"),
  activarToken: (rotar = false) =>
    pedirAfiliado<TokenAfiliado>("/api/afiliado/token/activar", { method: "POST", body: JSON.stringify({ rotar }) }, 8000),
  cambiarClave: (actual: string, nueva: string) =>
    pedirAfiliado<{ status: string; debe_cambiar_clave: boolean }>(
      "/api/afiliado/clave",
      { method: "POST", body: JSON.stringify({ actual, nueva }) },
    ),
};
