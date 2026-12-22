/**
 * Inicio de sesión con usuario + contraseña sobre Firebase Auth (correo sintético).
 * - "soberano": Firebase Auth comprueba la contraseña. La cuenta de nube no se crea desde el navegador.
 * - Usuarios: Firebase Auth + documento usuarios/{uid}; estado "baja" = acceso bloqueado.
 */
import {
  EmailAuthProvider,
  reauthenticateWithCredential,
  signInWithEmailAndPassword,
  signOut,
  updatePassword,
  type User,
} from "firebase/auth";
import { doc, getDoc, setDoc, updateDoc } from "firebase/firestore";
import { auth, db } from "@/lib/firebase/app";
import { USUARIO_ADMIN, correoDe } from "@/lib/firebase/config";
import { loginAfiliado } from "@/lib/banca/afiliado";
import { apiActiva, guardarApiActiva, guardarToken } from "@/lib/banca/api";
import { limpiarClave } from "./verificar";

function hostActual(): string {
  try {
    return location.hostname;
  } catch {
    return "";
  }
}

/** El relé de la API solo admite el origen de GitHub Pages, salvo que el usuario ya conectó el servidor. */
function puedeIntentarLoginApi(): boolean {
  if (apiActiva()) return true;
  return hostActual() === "d-lang-gif.github.io";
}

/** Firebase Auth comprueba usuario y contraseña en cualquier origen donde corra el portal. */
function puedeUsarNube(): boolean {
  return typeof location !== "undefined";
}

const NUBE_MS = 8000;

function conTiempo<T>(p: Promise<T>, ms = NUBE_MS): Promise<T> {
  return new Promise((resolve, reject) => {
    const t = setTimeout(() => reject(Object.assign(new Error("timeout-nube"), { code: "auth/network-request-failed" })), ms);
    p.then(
      (v) => { clearTimeout(t); resolve(v); },
      (e) => { clearTimeout(t); reject(e); },
    );
  });
}

export type ResultadoAcceso =
  | { ok: true; rol: "admin"; nube: boolean; aviso?: string }
  | { ok: true; rol: "usuario"; uid: string; debeCambiarClave: boolean; origen?: "nube" | "api" }
  | { ok: false; error: string };

const codigo = (e: unknown) => (e as { code?: string })?.code ?? "";
const NO_EXISTE = ["auth/user-not-found", "auth/invalid-credential", "auth/invalid-login-credentials"];
const SIN_RED = ["auth/network-request-failed", "auth/internal-error"];

/** Garantiza config/admin y usuarios/{uid} del administrador. Lanza si otro uid ya es admin. */
async function asegurarAdmin(user: User): Promise<void> {
  const cfg = doc(db, "config", "admin");
  const s = await getDoc(cfg);
  if (!s.exists()) await setDoc(cfg, { uid: user.uid, creadoEn: new Date().toISOString() });
  else if (s.data().uid !== user.uid) throw Object.assign(new Error("admin-ajeno"), { code: "rmv/admin-ajeno" });
  const perfil = doc(db, "usuarios", user.uid);
  if (!(await getDoc(perfil)).exists()) {
    await setDoc(perfil, {
      usuario: USUARIO_ADMIN, nombre: "Banca Soberana", correo: "", telefono: "", tipo: "persona",
      rol: "admin", estado: "activa", debeCambiarClave: false, creadoEn: new Date().toISOString(), bajaEn: null,
    });
  }
}

export async function iniciarSesion(usuarioEscrito: string, claveEscrita: string): Promise<ResultadoAcceso> {
  const usuario = usuarioEscrito.trim().toLowerCase();
  const clave = limpiarClave(claveEscrita);
  const correo = correoDe(usuario);

  if (usuario === USUARIO_ADMIN) {
    try {
      const cred = await conTiempo(signInWithEmailAndPassword(auth, correo, clave));
      try {
        await conTiempo(asegurarAdmin(cred.user));
      } catch (e) {
        if (codigo(e) === "rmv/admin-ajeno") {
          await signOut(auth);
          return { ok: false, error: "Otra cuenta figura como administrador en la nube." };
        }
        return { ok: true, rol: "admin", nube: false, aviso: "Sin conexión con la base de datos en la nube (¿reglas de Firestore publicadas?)." };
      }
      return { ok: true, rol: "admin", nube: true };
    } catch (e) {
      await signOut(auth).catch(() => {});
      const c = codigo(e);
      if (NO_EXISTE.includes(c) || c === "auth/wrong-password" || c === "auth/invalid-email") {
        return { ok: false, error: "Usuario o contraseña incorrectos." };
      }
      if (c === "auth/too-many-requests") return { ok: false, error: "Demasiados intentos. Espera unos minutos." };
      return { ok: false, error: "Sin conexión con la nube. Intenta de nuevo." };
    }
  }

  // 1) Afiliado en la API MAESTRA (JWT propio; no usa el token de administrador).
  // En localhost / Grok Build el relé solo admite GitHub Pages: no llamar si CORS fallaría.
  const apiIntento = puedeIntentarLoginApi()
    ? await loginAfiliado(usuario, clave)
    : { ok: false as const, motivo: "red" as const, error: "API no consultada en este origen." };
  if (apiIntento.ok) {
    return {
      ok: true,
      rol: "usuario",
      uid: apiIntento.usuario,
      debeCambiarClave: apiIntento.debe_cambiar_clave,
      origen: "api",
    };
  }
  // Adminf (u otro rol soberano/admin de la API): abrir la Banca, no el menú de afiliado.
  if (apiIntento.motivo === "admin" && apiIntento.token) {
    guardarToken(apiIntento.token, false);
    guardarApiActiva(true);
    return { ok: true, rol: "admin", nube: false };
  }
  if (apiIntento.motivo === "baja") return { ok: false, error: apiIntento.error };

  if (!puedeUsarNube()) {
    return { ok: false, error: "Usuario o contraseña incorrectos." };
  }

  try {
    const cred = await conTiempo(signInWithEmailAndPassword(auth, correo, clave));
    const perfil = await conTiempo(getDoc(doc(db, "usuarios", cred.user.uid)));
    if (!perfil.exists() || perfil.data().estado !== "activa" || perfil.data().rol !== "usuario") {
      await signOut(auth);
      return { ok: false, error: perfil.exists() && perfil.data().estado === "baja" ? "Este usuario fue dado de baja y no tiene acceso." : "Usuario o contraseña incorrectos." };
    }
    return { ok: true, rol: "usuario", uid: cred.user.uid, debeCambiarClave: perfil.data().debeCambiarClave === true, origen: "nube" };
  } catch (e) {
    await signOut(auth).catch(() => {});
    const c = codigo(e);
    if (NO_EXISTE.includes(c) || c === "auth/wrong-password" || c === "auth/invalid-email") return { ok: false, error: "Usuario o contraseña incorrectos." };
    if (c === "auth/too-many-requests") return { ok: false, error: "Demasiados intentos. Espera unos minutos." };
    if (c.includes("permission-denied")) return { ok: false, error: "La nube no está lista todavía (reglas de Firestore sin publicar)." };
    return { ok: false, error: "Sin conexión con la nube. Intenta de nuevo." };
  }
}

/** Cambia la contraseña propia (reautentica con la actual y usa updatePassword). */
export async function cambiarClavePropia(actual: string, nueva: string): Promise<void> {
  const u = auth.currentUser;
  if (!u?.email) throw new Error("Sesión no iniciada.");
  try {
    await reauthenticateWithCredential(u, EmailAuthProvider.credential(u.email, limpiarClave(actual)));
  } catch {
    throw new Error("Contraseña actual incorrecta.");
  }
  await updatePassword(u, limpiarClave(nueva));
  await updateDoc(doc(db, "usuarios", u.uid), { debeCambiarClave: false }).catch(() => {});
}

export async function cerrarSesionNube(): Promise<void> {
  await signOut(auth).catch(() => {});
}
