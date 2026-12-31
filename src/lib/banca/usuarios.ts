/**
 * Usuarios · Banca Soberana (nube: Firebase Auth + Firestore).
 * - Acceso: Firebase Email/Password con correo sintético <usuario>@rmv-banca-soberana.firebaseapp.com.
 *   Las contraseñas nunca se guardan en Firestore ni en este navegador.
 * - Cuentas "RMV-XXXX-XXXX" (hexadecimal; nunca una CLABE de 18 dígitos).
 * - Tarjetas "RMV 0000 #### ####" (no son un PAN válido).
 * - Colecciones: usuarios/{uid}, cuentas/{id} (con tarjeta incrustada), movimientos/{id}, config/admin.
 * - Escucha en vivo (onSnapshot): el administrador ve los cambios al instante.
 */
import { create } from "zustand";
import { createUserWithEmailAndPassword } from "firebase/auth";
import {
  collection,
  doc,
  onSnapshot,
  query,
  runTransaction,
  getDoc,
  increment,
  setDoc,
  updateDoc,
  where,
  writeBatch,
  type Unsubscribe,
} from "firebase/firestore";
import { limpiarClave } from "@/lib/acceso/verificar";
import { api, apiActiva, tokenApi } from "@/lib/banca/api";
import { auth, conAppSecundaria, db } from "@/lib/firebase/app";
import { correoDe } from "@/lib/firebase/config";
import { nuevoFolio } from "./store";

export type TipoUsuario = "persona" | "negocio";
export type EstadoCuenta = "activa" | "suspendida";
export type EstadoTarjeta = "activa" | "bloqueada";
export type RolNube = "admin" | "usuario";

export type UsuarioInterno = {
  /** uid de Firebase Auth. */
  id: string;
  nombre: string;
  correo: string;
  telefono: string;
  tipo: TipoUsuario;
  usuario: string;
  rol: RolNube;
  estado: "activa" | "baja";
  /** El administrador pidió restablecer: debe cambiar la contraseña al entrar. */
  debeCambiarClave: boolean;
  alta: string;
  baja: string | null;
};

export type TarjetaNube = { numero: string; nombre: string; vence: string; estado: EstadoTarjeta; alta: string };

export type CuentaInterna = {
  id: string;
  usuarioId: string;
  numero: string;
  moneda: "MXN";
  saldo: number;
  estado: EstadoCuenta;
  alta: string;
  tarjeta: TarjetaNube | null;
};

/** Vista derivada de cuenta.tarjeta (id = id de la cuenta). */
export type TarjetaInterna = {
  id: string;
  cuentaId: string;
  numero: string;
  nombre: string;
  vencimiento: string;
  estado: EstadoTarjeta;
  alta: string;
};

export type TipoMovInterno = "ABONO" | "ENVIO" | "RECEPCION";
export type MovimientoInterno = {
  id: string;
  folio: string;
  cuentaId: string;
  uid: string;
  tipo: TipoMovInterno;
  monto: number;
  concepto: string;
  fecha: string;
  /** RFC de la persona a la que va dirigido el movimiento (opcional en movimientos internos). */
  rfcDestinatario?: string | null;
  nombreDestinatario?: string | null;
};

/** Datos del destinatario que acompañan a un movimiento. */
export type Destinatario = { rfc?: string | null; nombre?: string | null };

export type EstadoNube = "inactiva" | "conectando" | "conectada" | "sin-conexion";

type UsuariosState = {
  usuarios: UsuarioInterno[];
  cuentas: CuentaInterna[];
  tarjetas: TarjetaInterna[];
  movimientos: MovimientoInterno[];
  nube: EstadoNube;
  errorNube: string | null;
  iniciar: (rol: RolNube, uid?: string | null) => void;
  detener: () => void;
  registrarUsuario: (
    u: Pick<UsuarioInterno, "nombre" | "correo" | "telefono" | "tipo" | "usuario">,
    claveTemporal: string,
  ) => Promise<UsuarioInterno>;
  darDeBaja: (id: string) => Promise<void>;
  /** Marca al usuario para que cambie su contraseña en el siguiente acceso. */
  pedirCambioClave: (id: string) => Promise<void>;
  emitirCuenta: (usuarioId: string) => Promise<void>;
  emitirTarjeta: (cuentaId: string) => Promise<void>;
  alternarTarjeta: (cuentaId: string) => Promise<void>;
  /** Abono interno (transacción: saldo + movimiento). Devuelve el folio. */
  abonarInterno: (cuentaId: string, monto: number, dest?: Destinatario) => Promise<string>;
  /** Transferencia entre cuentas internas (transacción). Devuelve el folio. */
  moverSaldo: (origenId: string, destinoId: string, monto: number, dest?: Destinatario) => Promise<string>;
  /** Transferencia hecha por el propio usuario desde una de sus cuentas (verificada por las reglas). */
  transferirPropia: (origenId: string, numeroDestino: string, monto: number, dest?: Destinatario) => Promise<string>;
  /** Busca una cuenta destino por número en el directorio. */
  buscarDestino: (numero: string) => Promise<DestinoDirectorio | null>;
};

export type DestinoDirectorio = { cuentaId: string; uid: string; numero: string; estado: string; nombre: string };


const HEX = "0123456789ABCDEF";
function bloque(n = 4): string {
  const r = crypto.getRandomValues(new Uint8Array(n));
  return Array.from(r, (b) => HEX[b % 16]).join("");
}

export function numeroCuentaInterna(): string {
  return `RMV-${bloque()}-${bloque()}`;
}

export function numeroTarjetaInterna(): string {
  const d = crypto.getRandomValues(new Uint8Array(8));
  const dig = Array.from(d, (b) => String(b % 10)).join("");
  return `RMV 0000 ${dig.slice(0, 4)} ${dig.slice(4)}`;
}

function vencimientoTarjeta(): string {
  const d = new Date();
  return `${String(d.getMonth() + 1).padStart(2, "0")}/${String((d.getFullYear() + 3) % 100).padStart(2, "0")}`;
}

const redondear = (n: number) => Math.round(n * 100) / 100;
const ahora = () => new Date().toISOString();

/* eslint-disable @typescript-eslint/no-explicit-any */
function aUsuario(id: string, d: any): UsuarioInterno {
  return {
    id,
    nombre: d.nombre ?? "",
    correo: d.correo ?? "",
    telefono: d.telefono ?? "",
    tipo: d.tipo === "negocio" ? "negocio" : "persona",
    usuario: d.usuario ?? "",
    rol: d.rol === "admin" ? "admin" : "usuario",
    estado: d.estado === "baja" ? "baja" : "activa",
    debeCambiarClave: d.debeCambiarClave === true,
    alta: d.creadoEn ?? "",
    baja: d.estado === "baja" ? (d.bajaEn ?? d.creadoEn ?? "") : null,
  };
}
function aCuenta(id: string, d: any): CuentaInterna {
  return {
    id,
    usuarioId: d.uid,
    numero: d.numero,
    moneda: "MXN",
    saldo: Number(d.saldo) || 0,
    estado: d.estado === "suspendida" ? "suspendida" : "activa",
    alta: d.creadoEn ?? "",
    tarjeta: d.tarjeta ?? null,
  };
}
function aMov(id: string, d: any): MovimientoInterno {
  return { id, folio: d.folio ?? id, cuentaId: d.cuentaId, uid: d.uid, tipo: d.tipo, monto: Number(d.monto) || 0, concepto: d.concepto ?? "", fecha: d.fecha ?? "", rfcDestinatario: d.rfcDestinatario ?? null, nombreDestinatario: d.nombreDestinatario ?? null };
}
/* eslint-enable @typescript-eslint/no-explicit-any */

function tarjetasDe(cuentas: CuentaInterna[]): TarjetaInterna[] {
  return cuentas
    .filter((c) => c.tarjeta)
    .map((c) => ({
      id: c.id,
      cuentaId: c.id,
      numero: c.tarjeta!.numero,
      nombre: c.tarjeta!.nombre,
      vencimiento: c.tarjeta!.vence,
      estado: c.tarjeta!.estado,
      alta: c.tarjeta!.alta,
    }));
}

/**
 * Directorio de cuentas: directorio/{numero} = { cuentaId, uid, numero, estado, nombre }.
 * Solo lo escribe el administrador (al cargar sus cuentas); un usuario puede consultar UNA
 * cuenta por su número exacto, nunca listar. No contiene saldos.
 */
const directorioPublicado = new Map<string, string>();
let usuariosActuales: () => UsuarioInterno[] = () => [];
async function publicarDirectorio(cs: CuentaInterna[]) {
  const usuarios = usuariosActuales();
  for (const c of cs) {
    const nombre = usuarios.find((u) => u.id === c.usuarioId)?.nombre ?? "";
    const firma = [c.id, c.usuarioId, c.estado, nombre].join("|");
    if (directorioPublicado.get(c.numero) === firma) continue;
    try {
      const ref = doc(db, "directorio", c.numero);
      const prev = await getDoc(ref);
      const d = prev.exists() ? prev.data() : null;
      if (!d || d.cuentaId !== c.id || d.uid !== c.usuarioId || d.estado !== c.estado || (d.nombre ?? "") !== nombre) {
        await setDoc(ref, { cuentaId: c.id, uid: c.usuarioId, numero: c.numero, estado: c.estado, nombre });
      }
      directorioPublicado.set(c.numero, firma);
    } catch {
      /* se reintenta en el siguiente cambio */
    }
  }
}

function camposDestinatario(dest?: Destinatario): Record<string, string> {
  const out: Record<string, string> = {};
  const rfc = (dest?.rfc ?? "").trim().toUpperCase();
  const nombre = (dest?.nombre ?? "").trim();
  if (rfc) out.rfcDestinatario = rfc;
  if (nombre) out.nombreDestinatario = nombre;
  return out;
}

const porFechaDesc = <T extends { fecha: string }>(a: T, b: T) => (a.fecha < b.fecha ? 1 : a.fecha > b.fecha ? -1 : 0);

let escuchas: Unsubscribe[] = [];

export function mensajeError(e: unknown): string {
  const code = (e as { code?: string })?.code ?? "";
  if (code.includes("permission-denied")) return "La nube rechazó la operación: la sesión no tiene permiso de administrador. Cierra sesión y entra de nuevo como soberano (y verifica que las reglas de Firestore estén publicadas).";
  if (code.includes("unavailable") || code.includes("network")) return e instanceof Error && e.message.startsWith("La nube") ? e.message : "Sin conexión con la nube. Intenta de nuevo.";
  if (code.includes("unauthenticated")) return "La sesión expiró. Inicia sesión de nuevo como soberano.";
  if (code.includes("email-already-in-use")) return "Ese usuario ya existe.";
  if (code.includes("weak-password")) return "La contraseña es demasiado débil.";
  if (e instanceof Error && e.message && !code) return e.message;
  return "No se pudo completar la operación en la nube.";
}

export const useUsuariosStore = create<UsuariosState>()((set, get) => {
  usuariosActuales = () => get().usuarios;
  return {
  usuarios: [],
  cuentas: [],
  tarjetas: [],
  movimientos: [],
  nube: "inactiva",
  errorNube: null,

  iniciar: (rol, uid) => {
    get().detener();
    const actual = auth.currentUser;
    if (!actual) {
      set({ nube: "sin-conexion", errorNube: "Sesión de nube no iniciada." });
      return;
    }
    set({ nube: "conectando", errorNube: null });
    const fallo = (e: unknown) => set({ nube: "sin-conexion", errorNube: mensajeError(e) });
    const ok = () => set({ nube: "conectada", errorNube: null });
    if (rol === "admin") {
      escuchas.push(
        onSnapshot(collection(db, "usuarios"), (s) => {
          const us = s.docs.map((d) => aUsuario(d.id, d.data())).filter((u) => u.rol !== "admin");
          us.sort((a, b) => (a.alta < b.alta ? 1 : -1));
          set({ usuarios: us });
          ok();
        }, fallo),
        onSnapshot(collection(db, "cuentas"), (s) => {
          const cs = s.docs.map((d) => aCuenta(d.id, d.data())).sort((a, b) => (a.alta < b.alta ? -1 : 1));
          set({ cuentas: cs, tarjetas: tarjetasDe(cs) });
          void publicarDirectorio(cs);
        }, fallo),
        onSnapshot(collection(db, "movimientos"), (s) => {
          set({ movimientos: s.docs.map((d) => aMov(d.id, d.data())).sort(porFechaDesc) });
        }, fallo),
      );
    } else {
      const id = uid ?? actual.uid;
      escuchas.push(
        onSnapshot(doc(db, "usuarios", id), (s) => {
          set({ usuarios: s.exists() ? [aUsuario(s.id, s.data())] : [] });
          ok();
        }, fallo),
        onSnapshot(query(collection(db, "cuentas"), where("uid", "==", id)), (s) => {
          const cs = s.docs.map((d) => aCuenta(d.id, d.data())).sort((a, b) => (a.alta < b.alta ? -1 : 1));
          set({ cuentas: cs, tarjetas: tarjetasDe(cs) });
        }, fallo),
        onSnapshot(query(collection(db, "movimientos"), where("uid", "==", id)), (s) => {
          set({ movimientos: s.docs.map((d) => aMov(d.id, d.data())).sort(porFechaDesc) });
        }, fallo),
      );
    }
  },

  detener: () => {
    escuchas.forEach((u) => u());
    escuchas = [];
    set({ usuarios: [], cuentas: [], tarjetas: [], movimientos: [], nube: "inactiva", errorNube: null });
  },

  registrarUsuario: async (u, claveTemporal) => {
    const usuario = u.usuario.trim().toLowerCase();
    // Instancia secundaria: el administrador NO pierde su sesión.
    const uid = await conAppSecundaria(async (a) => {
      const cred = await createUserWithEmailAndPassword(a, correoDe(usuario), limpiarClave(claveTemporal));
      return cred.user.uid;
    });
    const datos = {
      usuario,
      nombre: u.nombre,
      correo: u.correo,
      telefono: u.telefono,
      tipo: u.tipo,
      rol: "usuario",
      estado: "activa",
      // Contraseña inicial = temporal: se pide cambiarla en el primer acceso.
      debeCambiarClave: true,
      creadoEn: ahora(),
      bajaEn: null,
    };
    await setDoc(doc(db, "usuarios", uid), datos);
    // Si el servidor está conectado, el mismo usuario queda afiliado en la API (Envíos, Pagos, Token).
    if (apiActiva() && tokenApi()) {
      try {
        await api.crearAfiliado({ usuario, password: claveTemporal, nombre: u.nombre, saldo_inicial: "0.00" });
      } catch (e) {
        const err = e instanceof Error ? e.message : "error";
        throw Object.assign(new Error(`Registrado en la nube, pero no en el servidor: ${err}`), { code: "rmv/api-afiliado", firebaseUid: uid });
      }
    }
    return aUsuario(uid, datos);
  },

  darDeBaja: async (uid) => {
    const b = writeBatch(db);
    b.update(doc(db, "usuarios", uid), { estado: "baja", bajaEn: ahora() });
    for (const c of get().cuentas.filter((x) => x.usuarioId === uid)) {
      b.update(doc(db, "cuentas", c.id), c.tarjeta ? { estado: "suspendida", "tarjeta.estado": "bloqueada" } : { estado: "suspendida" });
    }
    await b.commit();
  },

  pedirCambioClave: async (uid) => {
    await updateDoc(doc(db, "usuarios", uid), { debeCambiarClave: true });
  },

  emitirCuenta: async (usuarioId) => {
    const ref = doc(collection(db, "cuentas"));
    await setDoc(ref, { uid: usuarioId, numero: numeroCuentaInterna(), moneda: "MXN", saldo: 0, estado: "activa", creadoEn: ahora(), tarjeta: null });
  },

  emitirTarjeta: async (cuentaId) => {
    const c = get().cuentas.find((x) => x.id === cuentaId);
    const u = c && get().usuarios.find((x) => x.id === c.usuarioId);
    if (!c || !u) throw new Error("Cuenta no encontrada.");
    if (c.tarjeta) throw new Error("Esta cuenta ya tiene tarjeta virtual.");
    await updateDoc(doc(db, "cuentas", cuentaId), {
      tarjeta: { numero: numeroTarjetaInterna(), nombre: u.nombre.toUpperCase(), vence: vencimientoTarjeta(), estado: "activa", alta: ahora() },
    });
  },

  alternarTarjeta: async (cuentaId) => {
    const c = get().cuentas.find((x) => x.id === cuentaId);
    if (!c?.tarjeta) return;
    await updateDoc(doc(db, "cuentas", cuentaId), { "tarjeta.estado": c.tarjeta.estado === "activa" ? "bloqueada" : "activa" });
  },

  abonarInterno: async (cuentaId, monto, dest) => {
    const folio = nuevoFolio();
    const cRef = doc(db, "cuentas", cuentaId);
    await runTransaction(db, async (tx) => {
      const s = await tx.get(cRef);
      if (!s.exists()) throw new Error("Cuenta no encontrada.");
      const d = s.data();
      if (d.estado !== "activa") throw new Error("La cuenta no está activa.");
      tx.update(cRef, { saldo: redondear((Number(d.saldo) || 0) + monto) });
      tx.set(doc(collection(db, "movimientos")), {
        folio, cuentaId, uid: d.uid, tipo: "ABONO", monto: redondear(monto), concepto: `Abono interno a ${d.numero}`, fecha: ahora(), ...camposDestinatario(dest),
      });
    });
    return folio;
  },

  buscarDestino: async (numero) => {
    const n = numero.trim().toUpperCase();
    if (!/^RMV-[0-9A-F]{4}-[0-9A-F]{4}$/.test(n)) return null;
    const s = await getDoc(doc(db, "directorio", n));
    if (!s.exists()) return null;
    const d = s.data();
    return { cuentaId: d.cuentaId, uid: d.uid, numero: d.numero ?? n, estado: d.estado ?? "activa", nombre: d.nombre ?? "" };
  },

  transferirPropia: async (origenId, numeroDestino, monto, dest) => {
    const uid = auth.currentUser?.uid;
    if (!uid) throw new Error("Inicia sesión de nuevo.");
    const destino = await get().buscarDestino(numeroDestino);
    if (!destino) throw new Error("No existe una cuenta interna con ese número. Revísalo con quien te lo dio.");
    if (destino.cuentaId === origenId) throw new Error("La cuenta destino debe ser distinta de la cuenta origen.");
    if (destino.estado !== "activa") throw new Error("La cuenta destino no está activa.");
    const folio = nuevoFolio();
    const m = redondear(monto);
    const oRef = doc(db, "cuentas", origenId);
    const dRef = doc(db, "cuentas", destino.cuentaId);
    await runTransaction(db, async (tx) => {
      const so = await tx.get(oRef);
      if (!so.exists()) throw new Error("Cuenta origen no encontrada.");
      const o = so.data();
      if (o.uid !== uid) throw new Error("La cuenta origen no es tuya.");
      if (o.estado !== "activa") throw new Error("Tu cuenta no está activa.");
      const saldo = Number(o.saldo) || 0;
      if (m > saldo) throw new Error("Saldo insuficiente.");
      // No se lee la cuenta destino (el usuario no puede ver saldos ajenos): el saldo se suma con increment()
      // y las reglas comprueban que la cuenta exista, esté activa y reciba exactamente el monto.
      const d = { uid: destino.uid, numero: destino.numero };
      const f = ahora();
      const rfc = (dest?.rfc ?? "").trim().toUpperCase() || null;
      const nombre = (dest?.nombre ?? "").trim() || destino.nombre || null;
      tx.set(doc(db, "transferencias", folio), {
        folio, origenId, destinoId: destino.cuentaId, origenUid: o.uid, destinoUid: d.uid, monto: m,
        rfcDestinatario: rfc, nombreDestinatario: nombre, creadoPor: uid, fecha: f,
      });
      tx.update(oRef, { saldo: redondear(saldo - m), ultimoFolioTransferencia: folio });
      tx.update(dRef, { saldo: increment(m), ultimoFolioTransferencia: folio });
      const extra = { ...(rfc ? { rfcDestinatario: rfc } : {}), ...(nombre ? { nombreDestinatario: nombre } : {}) };
      tx.set(doc(db, "movimientos", `${folio}-E`), { folio, cuentaId: origenId, uid: o.uid, tipo: "ENVIO", monto: -m, concepto: `${o.numero} → ${d.numero}`, fecha: f, ...extra });
      tx.set(doc(db, "movimientos", `${folio}-R`), { folio, cuentaId: destino.cuentaId, uid: d.uid, tipo: "RECEPCION", monto: m, concepto: `${o.numero} → ${d.numero}`, fecha: f, ...extra });
    });
    return folio;
  },

  moverSaldo: async (origenId, destinoId, monto, dest) => {
    const folio = nuevoFolio();
    const oRef = doc(db, "cuentas", origenId);
    const dRef = doc(db, "cuentas", destinoId);
    await runTransaction(db, async (tx) => {
      const [so, sd] = [await tx.get(oRef), await tx.get(dRef)];
      if (!so.exists() || !sd.exists()) throw new Error("Cuenta no encontrada.");
      const o = so.data();
      const d = sd.data();
      if (o.estado !== "activa" || d.estado !== "activa") throw new Error("Ambas cuentas deben estar activas.");
      const so$ = Number(o.saldo) || 0;
      if (monto > so$) throw new Error("Saldo insuficiente.");
      const f = ahora();
      tx.update(oRef, { saldo: redondear(so$ - monto) });
      tx.update(dRef, { saldo: redondear((Number(d.saldo) || 0) + monto) });
      tx.set(doc(collection(db, "movimientos")), { folio, cuentaId: origenId, uid: o.uid, tipo: "ENVIO", monto: -redondear(monto), concepto: `${o.numero} → ${d.numero}`, fecha: f, ...camposDestinatario(dest) });
      tx.set(doc(collection(db, "movimientos")), { folio, cuentaId: destinoId, uid: d.uid, tipo: "RECEPCION", monto: redondear(monto), concepto: `${o.numero} → ${d.numero}`, fecha: f, ...camposDestinatario(dest) });
    });
    return folio;
  },
};
});
