/**
 * Registro seguro y sesión de usuarios · habla SOLO con el relé fijo de RMV
 * (https://rmv-api.rmv-201258.workers.dev), que llega al servidor de Raúl en Termux.
 * No guarda contraseñas. Los tokens de sesión se guardan solo en memoria/sessionStorage de la pestaña.
 */
export const RELE_RMV = "https://rmv-api.rmv-201258.workers.dev";

export class ErrorRmv extends Error {
  status: number;
  codigo?: string;
  constructor(msg: string, status: number, codigo?: string) {
    super(msg);
    this.status = status;
    this.codigo = codigo;
  }
}

async function pedir<T>(ruta: string, init: RequestInit = {}, token?: string): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (token) headers.Authorization = "Bearer " + token;
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), 25000);
  let r: Response;
  try {
    r = await fetch(RELE_RMV + ruta, { ...init, headers, signal: ctrl.signal, cache: "no-store", credentials: "omit" });
  } catch {
    throw new ErrorRmv("No hay conexión con el servidor de RMV. Revisa tu internet e intenta de nuevo.", 0);
  } finally {
    clearTimeout(t);
  }
  const cuerpo = (await r.json().catch(() => ({}))) as Record<string, unknown>;
  if (!r.ok) {
    if (r.status === 404) throw new ErrorRmv("El servidor de RMV todavía no tiene activado el registro nuevo.", 404);
    if (r.status === 503) throw new ErrorRmv("El servidor de RMV está apagado en este momento. Intenta más tarde.", 503);
    const msg = typeof cuerpo.error === "string" ? cuerpo.error : "Error " + r.status;
    throw new ErrorRmv(msg, r.status, typeof cuerpo.codigo === "string" ? cuerpo.codigo : undefined);
  }
  return cuerpo as T;
}

export type Reto = { reto: string; dificultad: number };

export function pedirReto() {
  return pedir<Reto>("/api/registro/reto");
}

/** Prueba de trabajo: busca un nonce tal que SHA-256(reto:nonce) empiece con `dificultad` bits en cero. */
export async function resolverReto(reto: string, dificultad: number, aviso?: (n: number) => void): Promise<number> {
  const enc = new TextEncoder();
  for (let n = 0; n < 50_000_000; n++) {
    const h = new Uint8Array(await crypto.subtle.digest("SHA-256", enc.encode(reto + ":" + n)));
    let bits = 0;
    for (const b of h) {
      if (b === 0) { bits += 8; continue; }
      for (let k = 7; k >= 0; k--) { if ((b >> k) & 1) break; bits++; }
      break;
    }
    if (bits >= dificultad) return n;
    if (aviso && n % 2000 === 0) aviso(n);
  }
  throw new Error("No se pudo completar la verificación.");
}

export type RegistroCreado = { folio: string; token_alta: string; estado: string; aviso: string };

export function crearRegistro(d: {
  nombre: string; usuario: string; password: string; correo?: string; telefono?: string; curp?: string;
  acepta_terminos: boolean; reto: string; nonce: number;
}) {
  return pedir<RegistroCreado>("/api/registro", { method: "POST", body: JSON.stringify(d) });
}

export function alta2fa(folio: string, token_alta: string) {
  return pedir<{ secreto: string; otpauth_uri: string }>("/api/registro/2fa/alta", {
    method: "POST", body: JSON.stringify({ folio, token_alta }),
  });
}

export function verificar2fa(folio: string, token_alta: string, codigo: string) {
  return pedir<{ totp: string; estado: string; aviso: string }>("/api/registro/2fa/verificar", {
    method: "POST", body: JSON.stringify({ folio, token_alta, codigo }),
  });
}

export function estadoRegistro(folio: string, token_alta: string) {
  return pedir<{ estado: string; totp_confirmado: boolean; motivo: string }>("/api/registro/estado", {
    method: "POST", body: JSON.stringify({ folio, token_alta }),
  });
}

export type Sesion = { token: string; refresh: string; expira_en: number; usuario: string };

export function iniciarSesionRmv(usuario: string, password: string, codigo: string) {
  return pedir<Sesion>("/api/sesion", { method: "POST", body: JSON.stringify({ usuario, password, codigo }) });
}
export function renovarSesion(refresh: string) {
  return pedir<Sesion>("/api/sesion/refresh", { method: "POST", body: JSON.stringify({ refresh }) });
}
export function salirSesion(token: string) {
  return pedir<{ status: string }>("/api/sesion/salir", { method: "POST", body: "{}" }, token);
}
export function miCuentaInterna(token: string) {
  return pedir<{ cuenta: string; saldo: string; libro: string }>("/api/libro/cuenta", {}, token);
}
export function misMovimientos(token: string) {
  return pedir<{ movimientos: { folio: string; sentido: string; monto: string; concepto: string; creado: string; contraparte: string }[] }>(
    "/api/libro/movimientos", {}, token);
}
export function transferirInterno(token: string, destino: string, monto: string, concepto: string) {
  return pedir<{ folio: string; saldo: string; etiqueta: string }>("/api/libro/transferir", {
    method: "POST",
    body: JSON.stringify({ destino, monto, concepto, idempotencia: crypto.randomUUID() }),
  }, token);
}

/* ── Administración (token de admin que Raúl escribe; nunca va en el código) ── */
export type RegistroAdmin = {
  folio: string; usuario: string; nombre: string; estado: string; totp_confirmado: boolean;
  creado: string; motivo: string | null;
};
export function adminListar(token: string) {
  return pedir<{ pendientes: number; registros: RegistroAdmin[] }>("/api/admin/registros", {}, token);
}
export function adminDecidir(token: string, folio: string, accion: "aprobar" | "rechazar", motivo = "") {
  return pedir<{ estado: string; cuenta_interna?: string }>("/api/admin/registros", {
    method: "POST", body: JSON.stringify({ folio, accion, motivo }),
  }, token);
}
export function adminAbono(token: string, usuario: string, monto: string, concepto: string) {
  return pedir<{ folio: string; saldo: string }>("/api/admin/libro/abono", {
    method: "POST", body: JSON.stringify({ usuario, monto, concepto }),
  }, token);
}
export function registroNuevoDisponible() {
  return pedir<{ version: string }>("/api/registro/version");
}
