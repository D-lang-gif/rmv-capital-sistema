/**
 * Estado operativo de la Banca.
 * SPEI_AUTO_EXECUTE permanece desactivado: este portal nunca envía dinero solo.
 */
import { apiActiva, tokenApi } from "@/lib/banca/api";

/** El envío automático al proveedor SPEI está apagado en el cliente. */
export const SPEI_AUTO_EXECUTE = false;

export const ETIQUETA_SIN_API = "Modo local · Sin conexión a API";
export const ETIQUETA_SIN_SERVIDOR = "Sin conexión al servidor";
export const ETIQUETA_CONECTADO = "Conectado al servidor";
export const ETIQUETA_EN_LINEA = "En línea";

/** Banca local: no hay API conectada o no hay token de administrador. */
export function modoSinApi(): boolean {
  return !apiActiva() || !tokenApi();
}

export function etiquetaConexionApi(): string {
  if (!apiActiva()) return ETIQUETA_SIN_API;
  if (!tokenApi()) return ETIQUETA_SIN_SERVIDOR;
  return ETIQUETA_CONECTADO;
}
