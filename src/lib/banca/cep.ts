/**
 * Cliente API para Multi-CLABE / Tarjeta 16 y validación de comprobantes XML CEP de Banxico.
 */
import { urlApi, tokenApi, API_POR_DEFECTO } from "@/lib/banca/api";

export function urlCepApi(): string {
  try {
    const u = urlApi();
    if (!u || /\.trycloudflare\.com($|\/)/i.test(u)) return API_POR_DEFECTO;
    return u;
  } catch {
    return API_POR_DEFECTO;
  }
}

async function pedirCep<T>(ruta: string, token: string | null | undefined, init: RequestInit = {}): Promise<T> {
  const t = (token ?? tokenApi() ?? "").trim();
  if (!t) throw new Error("Conecta tu servidor en Banca → Servidor para usar Multi-CLABE y el validador CEP.");
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Authorization: "Bearer " + t,
  };
  let r: Response;
  const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), 20000) : null;
  try {
    r = await fetch(urlCepApi() + ruta, {
      ...init,
      headers,
      ...(ctrl ? { signal: ctrl.signal } : {}),
    });
  } catch {
    throw new Error("No se pudo conectar con la API de RMV.");
  } finally {
    if (timer) clearTimeout(timer);
  }
  const cuerpo = (await r.json().catch(() => ({}))) as Record<string, unknown>;
  if (!r.ok) {
    if (r.status === 404 && !cuerpo.error) {
      throw new Error("El módulo CEP Multi-CLABE todavía no está instalado en tu servidor.");
    }
    throw new Error(typeof cuerpo.error === "string" ? cuerpo.error : "Error HTTP " + r.status);
  }
  return cuerpo as T;
}

export type TipoIdentificadorCep = "clabe" | "tarjeta_16";

export type MultiClabeItem = {
  id: number;
  cuenta_rmv: string;
  tipo_identificador: TipoIdentificadorCep;
  institucion_prefijo: string;
  institucion_clave: string;
  institucion_nombre: string;
  clabe_mascara: string;
  alias: string;
  activa: boolean;
  creado_en: string;
};

export type RegistrarMultiClabePayload = {
  clabe: string;
  cuenta_rmv: string;
  institucion?: string;
  alias?: string;
};

export type ComprobanteCep = {
  id: number;
  clave_rastreo: string;
  fecha_operacion: string;
  monto: string;
  institucion_emisora: string;
  institucion_receptora: string;
  clabe_beneficiaria_mascara: string;
  cuenta_rmv_acreditada: string;
  tipo_identificador?: TipoIdentificadorCep;
  saldo_anterior?: string;
  nuevo_saldo?: string;
  tiene_sello_digital: boolean;
  numero_certificado: string;
  xml_sha256: string;
  reflejado: boolean;
  transaccion_id: number | null;
  folio_transaccion?: string;
  creado_en: string;
};

export function listarMultiClabe(token?: string | null) {
  return pedirCep<{ items: MultiClabeItem[]; total: number }>("/api/cep/multiclabe", token);
}

export function registrarMultiClabe(token: string | null | undefined, payload: RegistrarMultiClabePayload) {
  return pedirCep<{ ok: boolean; item: MultiClabeItem }>("/api/cep/multiclabe", token, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export function eliminarMultiClabe(token: string | null | undefined, id: number) {
  return pedirCep<{ ok: boolean; id: number }>("/api/cep/multiclabe/" + encodeURIComponent(String(id)), token, {
    method: "DELETE",
  });
}

export function validarCepXml(token: string | null | undefined, xml: string) {
  return pedirCep<{ ok: boolean; comprobante: ComprobanteCep }>("/api/cep/validar-xml", token, {
    method: "POST",
    body: JSON.stringify({ xml }),
  });
}

export function listarComprobantesCep(token?: string | null) {
  return pedirCep<{ items: ComprobanteCep[]; total: number }>("/api/cep/comprobantes", token);
}
