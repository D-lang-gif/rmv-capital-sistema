/**
 * Validación de RFC mexicano (SAT).
 * - Persona moral: 12 caracteres (3 letras + fecha AAMMDD + homoclave de 3).
 * - Persona física: 13 caracteres (4 letras + fecha AAMMDD + homoclave de 3).
 * - El último carácter de la homoclave es el dígito verificador.
 * - Se aceptan los RFC genéricos XAXX010101000 (público en general) y XEXX010101000 (extranjeros).
 */

export const RFC_GENERICO_PUBLICO = "XAXX010101000";
export const RFC_GENERICO_EXTRANJERO = "XEXX010101000";

const PATRON = /^([A-ZÑ&]{3,4})([0-9]{2})([0-9]{2})([0-9]{2})([A-Z0-9]{2})([A0-9])$/;
const DICCIONARIO = "0123456789ABCDEFGHIJKLMN&OPQRSTUVWXYZ Ñ";

export function normalizarRfc(v: string): string {
  return (v || "").toUpperCase().replace(/[s-]/g, "");
}

/** Dígito verificador esperado para los primeros n-1 caracteres (algoritmo del SAT). */
export function digitoVerificadorRfc(rfcSinDigito: string): string {
  const base = rfcSinDigito.length === 11 ? " " + rfcSinDigito : rfcSinDigito;
  let suma = 0;
  for (let i = 0; i < 12; i++) {
    const idx = DICCIONARIO.indexOf(base[i] ?? " ");
    suma += (idx < 0 ? 0 : idx) * (13 - i);
  }
  const d = 11 - (suma % 11);
  if (d === 11) return "0";
  if (d === 10) return "A";
  return String(d);
}

export type ResultadoRfc = { ok: true; rfc: string; tipo: "fisica" | "moral" | "generico" } | { ok: false; rfc: string; motivo: string };

export function revisarRfc(valor: string): ResultadoRfc {
  const rfc = normalizarRfc(valor);
  if (!rfc) return { ok: false, rfc, motivo: "Escribe el RFC." };
  if (rfc === RFC_GENERICO_PUBLICO || rfc === RFC_GENERICO_EXTRANJERO) return { ok: true, rfc, tipo: "generico" };
  if (rfc.length !== 12 && rfc.length !== 13) return { ok: false, rfc, motivo: "El RFC tiene 12 (persona moral) o 13 (persona física) caracteres." };
  const m = PATRON.exec(rfc);
  if (!m) return { ok: false, rfc, motivo: "El formato del RFC no es válido (letras, fecha AAMMDD y homoclave)." };
  const mes = Number(m[3]);
  const dia = Number(m[4]);
  if (mes < 1 || mes > 12 || dia < 1 || dia > 31) return { ok: false, rfc, motivo: "La fecha dentro del RFC no es válida." };
  if (digitoVerificadorRfc(rfc.slice(0, -1)) !== rfc.slice(-1)) return { ok: false, rfc, motivo: "El dígito verificador del RFC no coincide; revisa que esté bien escrito." };
  return { ok: true, rfc, tipo: rfc.length === 13 ? "fisica" : "moral" };
}

export function rfcValido(valor: string): boolean {
  return revisarRfc(valor).ok;
}

/** CURP de 18 caracteres (STP acepta RFC o CURP del beneficiario). */
export function curpValida(valor: string): boolean {
  return /^[A-Z][AEIOUX][A-Z]{2}[0-9]{6}[HM][A-Z]{5}[A-Z0-9][0-9]$/.test(normalizarRfc(valor));
}
