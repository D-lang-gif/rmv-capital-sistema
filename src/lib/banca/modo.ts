/**
 * Estado operativo honesto de la Banca.
 * SPEI_AUTO_EXECUTE permanece desactivado: este portal nunca envía dinero solo.
 */
import { apiActiva, tokenApi } from "@/lib/banca/api";

/** El envío automático al proveedor SPEI está apagado en el cliente. */
export const SPEI_AUTO_EXECUTE = false;

export const ETIQUETA_DEMO = "DEMO / SIN CONEXIÓN A API";

/** Banca local: no hay API conectada o no hay token de administrador. */
export function modoSinApi(): boolean {
  return !apiActiva() || !tokenApi();
}

export function etiquetaConexionApi(): string {
  if (!apiActiva()) return ETIQUETA_DEMO;
  if (!tokenApi()) return "API activa · sin token";
  return "API conectada";
}
