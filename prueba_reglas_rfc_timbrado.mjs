// Pruebas de reglas: RFC destinatario, transferencias propias del usuario, timbres CFDI y config/servidor.
// Corre contra el emulador (auth 9099, firestore 8080). Usa datos de prueba del emulador únicamente.
import { initializeApp, deleteApp } from "firebase/app";
import { getAuth, connectAuthEmulator, createUserWithEmailAndPassword, signInWithEmailAndPassword } from "firebase/auth";
import { getFirestore, connectFirestoreEmulator, doc, getDoc, setDoc, updateDoc, collection, query, where, getDocs, runTransaction, increment, deleteDoc } from "firebase/firestore";
const cfg = { apiKey: "x", projectId: "rmv-banca-soberana", authDomain: "x" };
const D = "rmv-banca-soberana.firebaseapp.com";
function mk(n) { const a = initializeApp(cfg, n); const au = getAuth(a); connectAuthEmulator(au, "http://127.0.0.1:9099", { disableWarnings: true }); const db = getFirestore(a); connectFirestoreEmulator(db, "127.0.0.1", 8080); return { a, au, db }; }
let pass = 0, fail = 0;
async function t(name, fn, expectOk) { try { await fn(); if (expectOk) { pass++; console.log("OK  ", name); } else { fail++; console.log("FAIL (debió negar)", name); } } catch (e) { if (!expectOk) { pass++; console.log("OK  ", name, "(negado)"); } else { fail++; console.log("FAIL", name, e.code || e.message); } } }
const sfx = Date.now().toString(36);
const A = mk("adm" + sfx);
// admin: usa el soberano ya creado si existe; si no, lo crea
let adminUid;
try { const sc = await createUserWithEmailAndPassword(A.au, "soberano@" + D, "clave-prueba-emulador"); adminUid = sc.user.uid; }
catch { const sc = await signInWithEmailAndPassword(A.au, "soberano@" + D, "clave-prueba-emulador"); adminUid = sc.user.uid; }
const adm = await getDoc(doc(A.db, "config", "admin"));
if (!adm.exists()) await setDoc(doc(A.db, "config", "admin"), { uid: adminUid, creadoEn: "x" });
if (!(await getDoc(doc(A.db, "usuarios", adminUid))).exists()) await setDoc(doc(A.db, "usuarios", adminUid), { usuario: "soberano", rol: "admin", estado: "activa" });

async function nuevoUsuario(nombre) {
  const sec = mk("s" + nombre + sfx);
  const c = await createUserWithEmailAndPassword(sec.au, nombre + sfx + "@" + D, "temporal123");
  await deleteApp(sec.a);
  await setDoc(doc(A.db, "usuarios", c.user.uid), { usuario: nombre + sfx, nombre: nombre.toUpperCase(), rol: "usuario", estado: "activa", debeCambiarClave: false });
  const cli = mk("c" + nombre + sfx);
  await signInWithEmailAndPassword(cli.au, nombre + sfx + "@" + D, "temporal123");
  return { uid: c.user.uid, db: cli.db };
}
const ana = await nuevoUsuario("ana");
const beto = await nuevoUsuario("beto");
const caro = await nuevoUsuario("caro");
const cA = "cA" + sfx, cB = "cB" + sfx, cC = "cC" + sfx;
const nA = "RMV-A1A1-0001", nB = "RMV-B2B2-0002", nC = "RMV-C3C3-0003";
await setDoc(doc(A.db, "cuentas", cA), { uid: ana.uid, numero: nA + sfx.length, saldo: 0, estado: "activa", tarjeta: null, creadoEn: "x", moneda: "MXN" });
await setDoc(doc(A.db, "cuentas", cB), { uid: beto.uid, numero: nB, saldo: 0, estado: "activa", tarjeta: null, creadoEn: "x", moneda: "MXN" });
await setDoc(doc(A.db, "cuentas", cC), { uid: caro.uid, numero: nC, saldo: 0, estado: "activa", tarjeta: null, creadoEn: "x", moneda: "MXN" });
await updateDoc(doc(A.db, "cuentas", cA), { saldo: 1000 });
await updateDoc(doc(A.db, "cuentas", cC), { saldo: 50 });
const numA = nA + sfx.length;
for (const [id, num, uid, nombre] of [[cA, numA, ana.uid, "ANA"], [cB, nB, beto.uid, "BETO"], [cC, nC, caro.uid, "CARO"]]) {
  await t("admin publica directorio " + nombre, () => setDoc(doc(A.db, "directorio", num), { cuentaId: id, uid, numero: num, estado: "activa", nombre }), true);
}

// admin guarda RFC en movimiento de abono
await t("admin abono con RFC destinatario", () => runTransaction(A.db, async (tx) => {
  const s = await tx.get(doc(A.db, "cuentas", cB));
  tx.update(s.ref, { saldo: s.data().saldo + 10 });
  tx.set(doc(collection(A.db, "movimientos")), { folio: "RMV-ADM-" + sfx, cuentaId: cB, uid: beto.uid, tipo: "ABONO", monto: 10, concepto: "Abono", fecha: "x", rfcDestinatario: "GODE561231GR8" });
}), true);

await t("usuario consulta directorio por número exacto", async () => { const s = await getDoc(doc(ana.db, "directorio", nB)); if (!s.exists()) throw new Error("no"); }, true);
await t("usuario NO lista el directorio", () => getDocs(collection(ana.db, "directorio")), false);
await t("usuario NO escribe el directorio", () => setDoc(doc(ana.db, "directorio", nB), { cuentaId: cA }), false);
await t("usuario NO lee la cuenta de otro directamente", () => getDoc(doc(ana.db, "cuentas", cB)), false);

async function transferir(cli, origenId, destino, monto, folio, opts = {}) {
  const oRef = doc(cli.db, "cuentas", origenId);
  const dRef = doc(cli.db, "cuentas", destino.cuentaId);
  await runTransaction(cli.db, async (tx) => {
    const so = await tx.get(oRef);
    const o = so.data();
    const f = new Date().toISOString();
    const m = opts.montoRegistro ?? monto;
    tx.set(doc(cli.db, "transferencias", folio), { folio, origenId, destinoId: destino.cuentaId, origenUid: opts.origenUid ?? o.uid, destinoUid: destino.uid, monto: m, rfcDestinatario: "GODE561231GR8", nombreDestinatario: destino.nombre, creadoPor: opts.creadoPor ?? cli.uid, fecha: f });
    tx.update(oRef, { saldo: Math.round((o.saldo - (opts.descuento ?? monto)) * 100) / 100, ultimoFolioTransferencia: folio });
    tx.update(dRef, { saldo: increment(opts.abono ?? monto), ultimoFolioTransferencia: folio });
    if (!opts.sinMovs) {
      tx.set(doc(cli.db, "movimientos", folio + "-E"), { folio, cuentaId: origenId, uid: o.uid, tipo: "ENVIO", monto: -m, concepto: "envio", fecha: f, rfcDestinatario: "GODE561231GR8" });
      tx.set(doc(cli.db, "movimientos", folio + "-R"), { folio, cuentaId: destino.cuentaId, uid: destino.uid, tipo: "RECEPCION", monto: opts.recepcion ?? m, concepto: "recepcion", fecha: f, rfcDestinatario: "GODE561231GR8" });
    }
  });
}
const dB = { cuentaId: cB, uid: beto.uid, nombre: "BETO" };
const dC = { cuentaId: cC, uid: caro.uid, nombre: "CARO" };
const dA = { cuentaId: cA, uid: ana.uid, nombre: "ANA" };

const f1 = "RMV-T1-" + sfx;
await t("usuario transfiere desde su cuenta a otra (transacción completa)", () => transferir(ana, cA, dB, 250.5, f1), true);
await t("saldo origen bajó exacto", async () => { const s = await getDoc(doc(A.db, "cuentas", cA)); if (s.data().saldo !== 749.5) throw new Error("saldo " + s.data().saldo); }, true);
await t("saldo destino subió exacto", async () => { const s = await getDoc(doc(A.db, "cuentas", cB)); if (s.data().saldo !== 260.5) throw new Error("saldo " + s.data().saldo); }, true);
await t("destinatario ve su recepción con RFC", async () => { const s = await getDoc(doc(beto.db, "movimientos", f1 + "-R")); if (!s.exists() || s.data().rfcDestinatario !== "GODE561231GR8") throw new Error("sin recepcion"); }, true);
await t("usuario ve su comprobante de transferencia", () => getDoc(doc(ana.db, "transferencias", f1)), true);
await t("tercero NO ve el comprobante de transferencia", () => getDoc(doc(caro.db, "transferencias", f1)), false);

await t("usuario NO transfiere más de su saldo", () => transferir(ana, cA, dB, 5000, "RMV-T2-" + sfx), false);
await t("usuario NO transfiere desde cuenta ajena", () => transferir(ana, cC, dB, 10, "RMV-T3-" + sfx), false);
await t("usuario NO descuenta menos de lo que envía", () => transferir(ana, cA, dB, 100, "RMV-T4-" + sfx, { descuento: 1 }), false);
await t("usuario NO abona al destino más de lo enviado", () => transferir(ana, cA, dB, 100, "RMV-T5-" + sfx, { abono: 200 }), false);
await t("usuario NO altera el monto de la recepción", () => transferir(ana, cA, dB, 100, "RMV-T6-" + sfx, { recepcion: 999 }), false);
await t("usuario NO cambia saldo sin comprobante", () => updateDoc(doc(ana.db, "cuentas", cA), { saldo: 99999, ultimoFolioTransferencia: "nada" }), false);
await t("usuario NO cambia otros campos de su cuenta", () => updateDoc(doc(ana.db, "cuentas", cA), { estado: "suspendida" }), false);
await t("nadie modifica un comprobante de transferencia", () => updateDoc(doc(ana.db, "transferencias", f1), { monto: 1 }), false);
await t("usuario NO crea movimiento suelto", () => setDoc(doc(ana.db, "movimientos", "RMV-T1-" + sfx + "-E2"), { folio: f1, cuentaId: cA, uid: ana.uid, tipo: "ENVIO", monto: -1 }), false);
await t("usuario NO modifica un movimiento", () => updateDoc(doc(ana.db, "movimientos", f1 + "-E"), { monto: 0 }), false);
await t("saldos intactos tras los intentos rechazados", async () => { const s = await getDoc(doc(A.db, "cuentas", cA)); if (s.data().saldo !== 749.5) throw new Error("saldo " + s.data().saldo); }, true);

// destino suspendido
await updateDoc(doc(A.db, "cuentas", cC), { estado: "suspendida" });
await t("usuario NO transfiere a cuenta suspendida", () => transferir(ana, cA, dC, 10, "RMV-T7-" + sfx), false);
await updateDoc(doc(A.db, "cuentas", cC), { estado: "activa" });
// usuario dado de baja
await updateDoc(doc(A.db, "usuarios", caro.uid), { estado: "baja" });
await t("usuario de baja NO transfiere", () => transferir(caro, cC, dB, 10, "RMV-T8-" + sfx), false);

// config/servidor
await t("admin guarda config/servidor", () => setDoc(doc(A.db, "config", "servidor"), { url: "https://rmv-api.rmv-201258.workers.dev", rutaTimbrado: "/api/cfdi/timbrar", rfcEmisor: "MAB9307148T4", nombreEmisor: "RMV", regimenFiscal: "601", codigoPostal: "35000", usoCfdi: "G03", actualizadoEn: "x" }), true);
await t("admin NO guarda campos extra en config/servidor (p. ej. credenciales PAC)", () => setDoc(doc(A.db, "config", "servidor"), { url: "x", pacPassword: "x" }), false);
await t("usuario activo lee config/servidor", () => getDoc(doc(ana.db, "config", "servidor")), true);
await t("usuario NO escribe config/servidor", () => setDoc(doc(ana.db, "config", "servidor"), { url: "https://malo" }), false);
await t("usuario sigue sin leer config/admin", () => getDoc(doc(ana.db, "config", "admin")), false);

// timbres
const timbre = (uid, id) => ({ movimientoId: id, uid, folio: f1, uuid: "AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE", folioFiscal: "AAAAAAAA-BBBB-CCCC-DDDD-EEEEEEEEEEEE", estado: "TIMBRADO", mensaje: "", rfcEmisor: "MAB9307148T4", rfcReceptor: "GODE561231GR8", nombreReceptor: "ANA", usoCfdi: "G03", regimenFiscal: "616", codigoPostal: "35000", monto: 250.5, timbradoEn: "x", solicitadoPor: "usuario" });
await t("usuario guarda timbre de su propio movimiento", () => setDoc(doc(ana.db, "timbres_cfdi", f1 + "-E"), timbre(ana.uid, f1 + "-E")), true);
await t("usuario NO guarda timbre de movimiento ajeno", () => setDoc(doc(ana.db, "timbres_cfdi", f1 + "-R"), timbre(ana.uid, f1 + "-R")), false);
await t("usuario NO guarda timbre a nombre de otro", () => setDoc(doc(beto.db, "timbres_cfdi", f1 + "-E"), timbre(ana.uid, f1 + "-E")), false);
await t("admin guarda timbre de cualquier movimiento", () => setDoc(doc(A.db, "timbres_cfdi", f1 + "-R"), { ...timbre(beto.uid, f1 + "-R"), solicitadoPor: "admin" }), true);
await t("timbre NO admite credenciales extra", () => setDoc(doc(A.db, "timbres_cfdi", f1 + "-R"), { ...timbre(beto.uid, f1 + "-R"), pacToken: "x" }), false);
await t("usuario lee su timbre", () => getDoc(doc(ana.db, "timbres_cfdi", f1 + "-E")), true);
await t("tercero NO lee timbre ajeno", () => getDoc(doc(beto.db, "timbres_cfdi", f1 + "-E")), false);
await t("usuario lista sus timbres", () => getDocs(query(collection(ana.db, "timbres_cfdi"), where("uid", "==", ana.uid))), true);
await t("nadie borra timbres", () => deleteDoc(doc(A.db, "timbres_cfdi", f1 + "-E")), false);
await t("el movimiento original no cambió tras timbrar", async () => { const s = await getDoc(doc(A.db, "movimientos", f1 + "-E")); if (s.data().monto !== -250.5) throw new Error("cambio"); }, true);

console.log("\n" + pass + " correctas, " + fail + " fallidas");
process.exit(fail ? 1 : 0);
