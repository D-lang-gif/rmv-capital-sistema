/**
 * Timbrado CFDI y configuración del servidor RMV (Banca Soberana).
 * - config/servidor (Firestore): URL del servidor RMV, ruta de timbrado y datos fiscales del emisor.
 *   Nunca guarda credenciales del PAC: esas viven solo en el servidor.
 * - El resultado del timbrado se guarda en timbres_cfdi/{movimientoId}; el movimiento original no se modifica.
 */
import { collection, doc, query, where, getDoc, onSnapshot, setDoc, type Unsubscribe } from "firebase/firestore";
import { db } from "@/lib/firebase/app";
import { normalizarUrl, tokenApi, urlApi } from "@/lib/banca/api";
import { tokenAfiliado } from "@/lib/banca/afiliado";
import { revisarRfc } from "@/lib/banca/rfc";

export type ConfigServidor = {
  url: string;
  rutaTimbrado: string;
  rfcEmisor: string;
  nombreEmisor: string;
  regimenFiscal: string;
  codigoPostal: string;
  usoCfdi: string;
  actualizadoEn?: string;
};

export const RUTA_TIMBRADO_DEFECTO = "/api/cfdi/timbrar";

export const CONFIG_SERVIDOR_VACIA: ConfigServidor = {
  url: "",
  rutaTimbrado: RUTA_TIMBRADO_DEFECTO,
  rfcEmisor: "",
  nombreEmisor: "",
  regimenFiscal: "601",
  codigoPostal: "",
  usoCfdi: "G03",
};

export const USOS_CFDI: Array<[string, string]> = [
  ["G03", "G03 · Gastos en general"],
  ["G01", "G01 · Adquisición de mercancías"],
  ["P01", "P01 · Por definir"],
  ["S01", "S01 · Sin efectos fiscales"],
  ["D01", "D01 · Honorarios médicos"],
  ["CP01", "CP01 · Pagos"],
];

export const REGIMENES: Array<[string, string]> = [
  ["601", "601 · General de Ley Personas Morales"],
  ["603", "603 · Personas Morales con Fines no Lucrativos"],
  ["612", "612 · Personas Físicas con Actividades Empresariales"],
  ["621", "621 · Incorporación Fiscal"],
  ["626", "626 · Régimen Simplificado de Confianza"],
  ["616", "616 · Sin obligaciones fiscales"],
];

const refConfig = () => doc(db, "config", "servidor");

export async function leerConfigServidor(): Promise<ConfigServidor> {
  const s = await getDoc(refConfig());
  return { ...CONFIG_SERVIDOR_VACIA, ...((s.exists() ? s.data() : {}) as Partial<ConfigServidor>) };
}

export function escucharConfigServidor(cb: (c: ConfigServidor) => void, err?: (e: unknown) => void): Unsubscribe {
  return onSnapshot(refConfig(), (s) => cb({ ...CONFIG_SERVIDOR_VACIA, ...((s.exists() ? s.data() : {}) as Partial<ConfigServidor>) }), (e) => err?.(e));
}

export async function guardarConfigServidor(c: ConfigServidor): Promise<ConfigServidor> {
  const url = c.url.trim() ? normalizarUrl(c.url) : "";
  if (c.url.trim() && !url) throw new Error("La URL del servidor RMV debe empezar con https://");
  const rfc = c.rfcEmisor.trim().toUpperCase();
  if (rfc) {
    const r = revisarRfc(rfc);
    if (!r.ok) throw new Error("RFC emisor: " + r.motivo);
  }
  const cp = c.codigoPostal.trim();
  if (cp && !/^[0-9]{5}$/.test(cp)) throw new Error("El código postal del emisor debe tener 5 dígitos.");
  let ruta = c.rutaTimbrado.trim() || RUTA_TIMBRADO_DEFECTO;
  if (!ruta.startsWith("/")) ruta = "/" + ruta;
  const limpia: ConfigServidor = {
    url: url || "",
    rutaTimbrado: ruta,
    rfcEmisor: rfc,
    nombreEmisor: c.nombreEmisor.trim(),
    regimenFiscal: c.regimenFiscal.trim() || "601",
    codigoPostal: cp,
    usoCfdi: c.usoCfdi.trim() || "G03",
    actualizadoEn: new Date().toISOString(),
  };
  await setDoc(refConfig(), limpia);
  return limpia;
}

export type TimbreCfdi = {
  movimientoId: string;
  uid: string;
  folio: string;
  uuid: string | null;
  folioFiscal: string | null;
  estado: string;
  mensaje: string;
  rfcEmisor: string;
  rfcReceptor: string;
  nombreReceptor: string;
  usoCfdi: string;
  regimenFiscal: string;
  codigoPostal: string;
  monto: number;
  timbradoEn: string;
  solicitadoPor: string;
};

export function escucharTimbres(cb: (t: Record<string, TimbreCfdi>) => void, uid?: string | null): Unsubscribe {
  return onSnapshot(
    uid ? query(collection(db, "timbres_cfdi"), where("uid", "==", uid)) : collection(db, "timbres_cfdi"),
    (s) => {
      const out: Record<string, TimbreCfdi> = {};
      s.docs.forEach((d) => (out[d.id] = d.data() as TimbreCfdi));
      cb(out);
    },
    () => cb({}),
  );
}

export type DatosTimbrado = {
  movimientoId: string;
  uid: string;
  folio: string;
  rfcReceptor: string;
  nombreReceptor: string;
  monto: number;
  concepto: string;
  usoCfdi: string;
  regimenFiscal: string;
  codigoPostal: string;
};

export class ErrorTimbrado extends Error {}

/** URL a usar: la guardada en config/servidor o, si no hay, la de Banca → Servidor. */
export function urlServidorTimbrado(cfg: ConfigServidor): string {
  return (cfg.url || "").trim() || urlApi();
}

/**
 * Pide el timbrado CFDI al servidor RMV. Lanza ErrorTimbrado con un mensaje claro en español
 * si falta la URL, si no hay conexión o si el servidor rechaza la solicitud.
 */
export async function timbrarCfdi(cfg: ConfigServidor, d: DatosTimbrado, solicitadoPor: string): Promise<TimbreCfdi> {
  const base = urlServidorTimbrado(cfg);
  if (!base) throw new ErrorTimbrado("Falta la URL del servidor RMV. El administrador la guarda en Pasarela y conciliación → Servidor y timbrado.");
  if (!cfg.rfcEmisor) throw new ErrorTimbrado("Falta el RFC emisor. El administrador lo guarda en Pasarela y conciliación → Servidor y timbrado.");
  const rfcR = revisarRfc(d.rfcReceptor);
  if (!rfcR.ok) throw new ErrorTimbrado("RFC del destinatario: " + rfcR.motivo);
  const token = tokenApi() || tokenAfiliado();
  if (!token) throw new ErrorTimbrado("No hay sesión con el servidor RMV. Entra en Banca → Servidor con el usuario de la API y vuelve a timbrar.");
  const ruta = cfg.rutaTimbrado || RUTA_TIMBRADO_DEFECTO;
  const cuerpo = {
    rfc_emisor: cfg.rfcEmisor,
    nombre_emisor: cfg.nombreEmisor,
    regimen_fiscal_emisor: cfg.regimenFiscal,
    lugar_expedicion: cfg.codigoPostal,
    rfc_receptor: rfcR.rfc,
    nombre_receptor: d.nombreReceptor,
    regimen_fiscal_receptor: d.regimenFiscal,
    domicilio_fiscal_receptor: d.codigoPostal,
    uso_cfdi: d.usoCfdi,
    monto: Math.abs(Math.round(d.monto * 100) / 100),
    total: Math.abs(Math.round(d.monto * 100) / 100),
    concepto: d.concepto,
    folio: d.folio,
    movimiento_id: d.movimientoId,
  };
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), 30000);
  let res: Response;
  try {
    res = await fetch(base.replace(/\/+$/, "") + ruta, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: "Bearer " + token },
      body: JSON.stringify(cuerpo),
      signal: ctrl.signal,
      cache: "no-store",
    });
  } catch (e) {
    clearTimeout(t);
    const abortado = e instanceof Error && e.name === "AbortError";
    throw new ErrorTimbrado(
      abortado
        ? "El servidor RMV no contestó a tiempo (" + base + "). Revisa que esté encendido."
        : "No se pudo conectar con el servidor RMV en " + base + ". Revisa que el servidor y el túnel estén encendidos y que la URL sea la actual.",
    );
  }
  clearTimeout(t);
  const texto = await res.text();
  let data: Record<string, unknown> = {};
  try {
    data = texto ? (JSON.parse(texto) as Record<string, unknown>) : {};
  } catch {
    data = {};
  }
  if (res.status === 404 || res.status === 405) {
    throw new ErrorTimbrado("El servidor RMV no tiene la ruta de timbrado " + ruta + " (HTTP " + res.status + "). Falta instalar el timbrado CFDI en el servidor.");
  }
  if (res.status === 401 || res.status === 403) {
    throw new ErrorTimbrado("El servidor RMV rechazó la sesión (HTTP " + res.status + "). Vuelve a entrar en Banca → Servidor.");
  }
  if (!res.ok) {
    const msg = String(data.error ?? data.detalle ?? data.mensaje ?? "").trim();
    throw new ErrorTimbrado("El servidor RMV no timbró (HTTP " + res.status + ")" + (msg ? ": " + msg : "."));
  }
  const timbre = (data.timbre ?? data.TimbreFiscalDigital ?? {}) as Record<string, unknown>;
  const uuid = String(data.uuid ?? data.UUID ?? data.Uuid ?? timbre.UUID ?? "").trim() || null;
  const folioFiscal = String(data.folio_fiscal ?? data.folioFiscal ?? uuid ?? "").trim() || null;
  const satTimbrado = data.timbrado_sat;
  const estado = String(data.estado ?? data.estatus ?? data.status ?? (uuid ? "TIMBRADO" : "SIN_UUID"));
  const mensaje = String(data.mensaje ?? data.nota ?? "").trim();
  if (satTimbrado === false || !uuid) {
    throw new ErrorTimbrado("El servidor respondió, pero no devolvió un UUID de timbrado" + (mensaje ? ": " + mensaje : "."));
  }
  const reg: TimbreCfdi = {
    movimientoId: d.movimientoId,
    uid: d.uid,
    folio: d.folio,
    uuid,
    folioFiscal,
    estado,
    mensaje,
    rfcEmisor: cfg.rfcEmisor,
    rfcReceptor: rfcR.rfc,
    nombreReceptor: d.nombreReceptor,
    usoCfdi: d.usoCfdi,
    regimenFiscal: d.regimenFiscal,
    codigoPostal: d.codigoPostal,
    monto: Math.abs(Math.round(d.monto * 100) / 100),
    timbradoEn: new Date().toISOString(),
    solicitadoPor,
  };
  await setDoc(doc(db, "timbres_cfdi", d.movimientoId), reg);
  return reg;
}
