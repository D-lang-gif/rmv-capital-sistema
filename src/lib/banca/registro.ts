/**
 * Solicitudes de registro · portal público → API de RMV (Termux de Raúl, por el relé fijo).
 * El portal es estático: no guarda nada en el navegador ni en la nube. La solicitud se manda
 * a la API, que la guarda cifrada como PENDIENTE y devuelve folio y token.
 *
 * Dirección de la API (en este orden):
 *   1. ?registro_api=... en la dirección (solo http://localhost o 127.0.0.1, para pruebas locales).
 *   2. La dirección guardada en Banca → Servidor, si es local o el relé.
 *   3. El relé fijo https://rmv-api.rmv-201258.workers.dev
 */
import { normalizarUrl, urlApi, tokenApi, URL_RELE_FIJO } from "@/lib/banca/api";

export function urlRegistroApi(): string {
  try {
    const q = new URLSearchParams(location.search).get("registro_api");
    if (q) {
      const n = normalizarUrl(q);
      if (n && /^http:\/\/(localhost|127\.0\.0\.1)/.test(n)) return n;
    }
  } catch {
    /* sin ventana */
  }
  try {
    const u = urlApi();
    if (!u || /\.trycloudflare\.com($|\/)/i.test(u)) return URL_RELE_FIJO;
    return u;
  } catch {
    return URL_RELE_FIJO;
  }
}

async function pedir<T>(ruta: string, init: RequestInit = {}, admin = false): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (admin) {
    const t = tokenApi();
    if (!t) throw new Error("Falta conectar el servidor: entra a Banca → Servidor y conecta tu API.");
    headers.Authorization = "Bearer " + t;
  }
  let r: Response;
  const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), 20000) : null;
  try {
    r = await fetch(urlRegistroApi() + ruta, {
      ...init,
      headers,
      ...(ctrl ? { signal: ctrl.signal } : {}),
    });
  } catch {
    throw new Error("No se pudo conectar con el servidor de RMV. Tu registro no se guardó; intenta de nuevo más tarde.");
  } finally {
    if (timer) clearTimeout(timer);
  }
  const cuerpo = (await r.json().catch(() => ({}))) as Record<string, unknown>;
  if (!r.ok) {
    if (r.status === 404 && !cuerpo.error) throw new Error("El servidor de RMV todavía no tiene el registro activado. Tu registro no se guardó.");
    throw new Error(typeof cuerpo.error === "string" ? cuerpo.error : "Error " + r.status);
  }
  return cuerpo as T;
}

export type SolicitudGuardada = { status: string; folio: string; token: string; estado: string; aviso: string };

export function enviarSolicitudRegistro(d: {
  nombre: string;
  correo: string;
  curp: string;
  tarjeta: string;
  telefono: string;
  usuario: string;
  password: string;
  acepta_terminos: boolean;
}) {
  const prueba = (() => {
    try {
      return new URLSearchParams(location.search).has("registro_prueba");
    } catch {
      return false;
    }
  })();
  return pedir<SolicitudGuardada>("/api/registro/solicitud", {
    method: "POST",
    body: JSON.stringify({ ...d, ...(prueba ? { prueba: true } : {}) }),
  });
}

export type SolicitudResumen = {
  folio: string;
  usuario: string;
  estado: "PENDIENTE" | "ACEPTADA" | "ANULADA";
  creado: string;
  revisado: string | null;
  motivo: string | null;
  timbrado_folio: string | null;
  prueba: boolean;
};

export type CorreoPreparado = { para: string; asunto: string; cuerpo: string; enviado: boolean; nota: string };

export type NotificacionUsuario = {
  para: string;
  folio_registro: string;
  folio_timbrado: string;
  sello: string;
  timbrado: string;
  token: string;
  mensaje: string;
  cuando: string;
};

export type SolicitudDetalle = SolicitudResumen & {
  nombre: string;
  correo: string;
  curp: string;
  telefono: string;
  tarjeta_ultimos4: string;
  tarjeta_digitos: number;
  terminos_aceptados: boolean;
  terminos_fecha: string;
  token: string;
  token_valido: boolean;
  paquete: string;
  uid_nube: string | null;
  correo_preparado?: CorreoPreparado;
  notificacion_usuario?: NotificacionUsuario;
  timbrado?: { folio_timbrado: string; sello: string; etiqueta: string; creado: string };
};

export type NotificacionAdmin = { id: number; folio: string; tipo: string; mensaje: string; creado: string; leida: number };

export const registroAdmin = {
  listar: () =>
    pedir<{ solicitudes: SolicitudResumen[]; notificaciones: NotificacionAdmin[]; pendientes: number }>(
      "/api/registro/solicitudes",
      {},
      true,
    ),
  ver: (folio: string) => pedir<SolicitudDetalle>("/api/registro/solicitudes/" + encodeURIComponent(folio), {}, true),
  datosAlta: (folio: string) =>
    pedir<{ folio: string; nombre: string; correo: string; telefono: string; usuario: string; password: string }>(
      "/api/registro/solicitudes/" + encodeURIComponent(folio) + "/datos-alta",
      { method: "POST", body: "{}" },
      true,
    ),
  aceptar: (folio: string, uid_nube: string) =>
    pedir<{ status: string; folio: string; timbrado: { folio_timbrado: string; sello: string; etiqueta: string }; notificacion_usuario: NotificacionUsuario }>(
      "/api/registro/solicitudes/" + encodeURIComponent(folio) + "/aceptar",
      { method: "POST", body: JSON.stringify({ uid_nube }) },
      true,
    ),
  anular: (folio: string, motivo: string) =>
    pedir<{ status: string; folio: string; motivo: string; correo_preparado: CorreoPreparado }>(
      "/api/registro/solicitudes/" + encodeURIComponent(folio) + "/anular",
      { method: "POST", body: JSON.stringify({ motivo }) },
      true,
    ),
};
