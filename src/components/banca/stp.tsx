import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { ArrowLeftRight, CheckCircle2, Clock, FileCode2, FileUp, Inbox, KeyRound, Link2, ListChecks, RefreshCw, Save, Send, Settings2, ShieldCheck, Sigma, Trash2 } from "lucide-react";
import { tokenApi } from "@/lib/banca/api";
import { eliminarMultiClabe, listarComprobantesCep, listarMultiClabe, registrarMultiClabe, validarCepXml, type ComprobanteCep, type MultiClabeItem } from "@/lib/banca/cep";
import { fmtFecha, fmtMXN } from "@/lib/banca/formato";
import { curpValida, revisarRfc } from "@/lib/banca/rfc";
import { popupAviso } from "@/lib/banca/popup";
import { mensajeError } from "@/lib/banca/usuarios";
import {
  CONFIG_VACIA, INSTITUCIONES, armarOrden, clabeValida, conciliarAutomatico, conciliarConPasarela, enviarAStp, estadisticasStp, guardarConfig, guardarOrden,
  importarAbonos, institucionDeClabe, leerConfig, listarAbonos, listarOrdenes, nuevaClaveRastreo, nuevaReferencia, parsearCsvAbonos,
  type AbonoStp, type ConfigStp, type OrdenStp,
} from "@/lib/soberano/stp";
import { cn } from "@/lib/utils";
import { BotonShimmer, Campo, Card, Titulo, inputCls } from "./ui";

/* Banca Soberana · STP / SPEI (solo "soberano"). La firma RSA ocurre en el relay. */

function Stat({ icon, label, valor }: { icon: React.ReactNode; label: string; valor: string }) {
  return (
    <Card className="p-4">
      <p className="flex items-center gap-1.5 text-xs tracking-wide text-fg-muted uppercase [&_svg]:size-4 [&_svg]:text-accent">{icon}{label}</p>
      <p className="mt-1 text-2xl font-bold tabular-nums">{valor}</p>
    </Card>
  );
}

const nombreInst = (c: string) => INSTITUCIONES.find((i) => i.clave === c)?.nombre ?? c;
const ORDEN_VACIA = { conceptoPago: "", cuentaBeneficiario: "", nombreBeneficiario: "", rfcCurpBeneficiario: "", institucionContraparte: "", monto: "" };

export function StpSpei() {
  const [cfg, setCfg] = useState<ConfigStp>(CONFIG_VACIA);
  const [ordenes, setOrdenes] = useState<OrdenStp[]>([]);
  const [abonos, setAbonos] = useState<AbonoStp[]>([]);
  const [cargando, setCargando] = useState(true);
  const [busy, setBusy] = useState(false);
  const [f, setF] = useState(ORDEN_VACIA);
  const [clave, setClave] = useState(nuevaClaveRastreo);
  const [refNum, setRefNum] = useState(nuevaReferencia);

  const cargar = useCallback(async () => {
    setCargando(true);
    try {
      const [c, o, a] = await Promise.all([leerConfig(), listarOrdenes(), listarAbonos()]);
      setCfg(c); setOrdenes(o); setAbonos(a);
    } catch (e) { void popupAviso("STP", mensajeError(e), "error"); }
    finally { setCargando(false); }
  }, []);
  useEffect(() => { void cargar(); }, [cargar]);

  const st = useMemo(() => estadisticasStp(ordenes, abonos), [ordenes, abonos]);
  const clabeOk = clabeValida(f.cuentaBeneficiario);
  const ordenPrevia = useMemo(
    () => armarOrden({ ...f, monto: Number(f.monto) || 0, referenciaNumerica: refNum }, cfg, clave),
    [f, cfg, clave, refNum],
  );

  async function guardarCfg(e: FormEvent) {
    e.preventDefault();
    if (cfg.cuentaOrdenante && !clabeValida(cfg.cuentaOrdenante)) { void popupAviso("STP", "La CLABE ordenante no es válida.", "warning"); return; }
    if (cfg.relay && !/^https?:\/\//.test(cfg.relay)) { void popupAviso("STP", "La URL del relay debe iniciar con https://", "warning"); return; }
    setBusy(true);
    try { await guardarConfig(cfg); await cargar(); void popupAviso("STP", "Configuración guardada.", "info"); }
    catch (e) { void popupAviso("STP", mensajeError(e), "error"); }
    finally { setBusy(false); }
  }

  function cambiarClabe(v: string) {
    const c = v.replace(/\D/g, "").slice(0, 18);
    const inst = institucionDeClabe(c);
    setF((p) => ({ ...p, cuentaBeneficiario: c, institucionContraparte: inst ?? p.institucionContraparte }));
  }

  async function registrar(e: FormEvent) {
    e.preventDefault();
    const monto = Number(f.monto);
    if (!cfg.empresa || !cfg.cuentaOrdenante) { void popupAviso("STP", "Primero guarda empresa y CLABE ordenante en la configuración.", "warning"); return; }
    if (!clabeOk) { void popupAviso("STP", "La CLABE del beneficiario no es válida.", "warning"); return; }
    const rfcB = f.rfcCurpBeneficiario.trim().toUpperCase();
    const rfcOk = revisarRfc(rfcB);
    if (!rfcOk.ok && !curpValida(rfcB)) {
      void popupAviso("RFC del destinatario", rfcB.length === 18 ? "La CURP del beneficiario no es válida." : "Escribe el RFC del beneficiario (12 o 13 caracteres) o su CURP. " + rfcOk.motivo, "warning");
      return;
    }
    if (!f.nombreBeneficiario.trim() || !f.conceptoPago.trim() || !f.institucionContraparte || !(monto > 0)) {
      void popupAviso("STP", "Nombre, concepto, institución y un monto mayor a cero son obligatorios.", "warning"); return;
    }
    setBusy(true);
    try {
      const o = await guardarOrden(armarOrden({ ...f, monto, referenciaNumerica: refNum }, cfg, clave));
      setOrdenes((p) => [o, ...p]);
      setF(ORDEN_VACIA); setClave(nuevaClaveRastreo()); setRefNum(nuevaReferencia());
      void popupAviso("Orden SPEI registrada", `Clave de rastreo ${o.claveRastreo} · ${fmtMXN(o.monto)} a ${o.nombreBeneficiario}. Estado: PENDIENTE_FIRMA.${cfg.relay ? " Usa «Enviar a STP» para transmitirla." : " Se enviará a STP en cuanto se conecte el relay de STP."}`, "info");
    } catch (e) { void popupAviso("STP", mensajeError(e), "error"); }
    finally { setBusy(false); }
  }

  async function enviar(o: OrdenStp) {
    if (!cfg.relay) {
      void popupAviso("Orden guardada", `La orden ${o.claveRastreo} quedó guardada como PENDIENTE_FIRMA. Se enviará a STP en cuanto se conecte el relay de STP (URL del relay en Configuración).`, "info");
      return;
    }
    setBusy(true);
    try {
      const r = await enviarAStp(cfg.relay, o);
      setOrdenes((p) => p.map((x) => (x.claveRastreo === r.claveRastreo ? r : x)));
      void popupAviso("Enviar a STP", r.stp_id ? `Orden registrada en STP con id ${r.stp_id}.` : `STP no confirmó la orden. Estado: ${r.estado}.`, r.stp_id ? "info" : "warning");
    } catch (e) { void popupAviso("Enviar a STP", mensajeError(e), "error"); }
    finally { setBusy(false); }
  }

  async function importar(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    try {
      const { abonos: nuevos, errores } = parsearCsvAbonos(await file.text());
      const n = nuevos.length ? await importarAbonos(nuevos) : 0;
      if (n) await correrAuto();
      void popupAviso("Abonos SPEI", `${n} abonos nuevos importados${errores ? `, ${errores} filas omitidas` : ""}.`, n ? "info" : "warning");
      await cargar();
    } catch (e) { void popupAviso("Abonos SPEI", mensajeError(e), "error"); }
    finally { setBusy(false); }
  }

  async function conciliar() {
    setBusy(true);
    try {
      const r = await conciliarConPasarela();
      void popupAviso("Conciliación STP", `${r.conciliados} conciliados · ${r.yaConciliados} ya conciliados · ${r.sinCoincidencia} sin coincidencia en pasarela.`, "info");
      await cargar();
    } catch (e) { void popupAviso("Conciliación STP", mensajeError(e), "error"); }
    finally { setBusy(false); }
  }

  // Conciliación automática: al abrir, después de importar abonos y cada 2 minutos mientras la vista está abierta.
  const [auto, setAuto] = useState<string>("Conciliación automática: esperando…");
  const correrAuto = useCallback(async () => {
    try {
      const r = await conciliarAutomatico();
      const hora = new Date().toLocaleTimeString("es-MX", { hour: "2-digit", minute: "2-digit" });
      setAuto(`Conciliación automática (${hora}): ${r.conciliados} nuevos conciliados · ${r.yaConciliados} ya conciliados · ${r.sinCoincidencia} sin coincidencia.`);
      if (r.conciliados > 0) await cargar();
    } catch (e) {
      setAuto("Conciliación automática: no se pudo completar. " + mensajeError(e));
    }
  }, [cargar]);
  useEffect(() => {
    if (cargando) return;
    void correrAuto();
    const id = window.setInterval(() => void correrAuto(), 120000);
    return () => window.clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cargando]);

  const set = (k: keyof typeof ORDEN_VACIA) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF((p) => ({ ...p, [k]: e.target.value }));

  return (
    <div className="flex flex-col gap-4" data-testid="stp-spei">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat icon={<Sigma />} label="Total enviado" valor={fmtMXN(st.total_enviado)} />
        <Stat icon={<Clock />} label="Pendientes" valor={String(st.pendientes)} />
        <Stat icon={<Inbox />} label="Abonos recibidos" valor={String(st.abonos)} />
        <Stat icon={<ListChecks />} label="Monto abonado" valor={fmtMXN(st.monto_abonos)} />
      </div>

      <Card>
        <Titulo icon={<Settings2 />} sub="Se guarda en soberano/stp (solo soberano).">Conexión STP</Titulo>
        <form onSubmit={guardarCfg} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" data-testid="stp-config">
          <Campo label="Empresa" htmlFor="stp-empresa"><input id="stp-empresa" className={inputCls} value={cfg.empresa} onChange={(e) => setCfg((p) => ({ ...p, empresa: e.target.value }))} /></Campo>
          <Campo label="CLABE ordenante" htmlFor="stp-cuenta" hint={cfg.cuentaOrdenante ? (clabeValida(cfg.cuentaOrdenante) ? "CLABE válida" : "Dígito verificador incorrecto") : undefined}>
            <input id="stp-cuenta" inputMode="numeric" className={cn(inputCls, "font-mono")} value={cfg.cuentaOrdenante} onChange={(e) => setCfg((p) => ({ ...p, cuentaOrdenante: e.target.value.replace(/\D/g, "").slice(0, 18) }))} />
          </Campo>
          <Campo label="Ambiente" htmlFor="stp-ambiente">
            <select id="stp-ambiente" className={inputCls} value={cfg.ambiente} onChange={(e) => setCfg((p) => ({ ...p, ambiente: e.target.value as ConfigStp["ambiente"] }))}>
              <option value="pruebas">Pruebas</option>
              <option value="produccion">Producción</option>
            </select>
          </Campo>
          <Campo label="URL del relay (opcional)" htmlFor="stp-relay"><input id="stp-relay" placeholder="https://relay.ejemplo.mx" className={inputCls} value={cfg.relay} onChange={(e) => setCfg((p) => ({ ...p, relay: e.target.value }))} /></Campo>
          <div className="flex flex-wrap items-center gap-3 sm:col-span-2 lg:col-span-4">
            <BotonShimmer type="submit" disabled={busy}><Save /> Guardar configuración</BotonShimmer>
            <p className="flex items-center gap-1.5 text-xs text-fg-muted"><KeyRound className="size-3.5 text-[#d4af37]" /> La llave privada de STP permanece únicamente en el servidor relay; nunca se guarda en Firestore ni en el navegador.</p>
          </div>
        </form>
      </Card>

      <Card>
        <Titulo icon={<Send />} sub="Campos de registraOrden · tipoPago 1 · tipoCuentaBeneficiario 40">Nueva orden SPEI</Titulo>
        <form onSubmit={registrar} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4" data-testid="stp-orden">
          <Campo label="Clave de rastreo" htmlFor="stp-clave"><input id="stp-clave" readOnly className={cn(inputCls, "font-mono text-fg-muted")} value={clave} /></Campo>
          <Campo label="Referencia numérica" htmlFor="stp-ref"><input id="stp-ref" readOnly className={cn(inputCls, "font-mono text-fg-muted")} value={refNum} /></Campo>
          <Campo label="CLABE beneficiario" htmlFor="stp-clabe" hint={f.cuentaBeneficiario.length === 18 ? (clabeOk ? <span className="text-accent">CLABE válida</span> : <span className="text-red-400">Dígito verificador incorrecto</span>) : `${f.cuentaBeneficiario.length}/18 dígitos`}>
            <input id="stp-clabe" inputMode="numeric" className={cn(inputCls, "font-mono")} value={f.cuentaBeneficiario} onChange={(e) => cambiarClabe(e.target.value)} />
          </Campo>
          <Campo label="Institución contraparte" htmlFor="stp-inst">
            <select id="stp-inst" className={inputCls} value={f.institucionContraparte} onChange={set("institucionContraparte")}>
              <option value="">Selecciona…</option>
              {INSTITUCIONES.map((i) => <option key={i.clave} value={i.clave}>{i.clave} · {i.nombre}</option>)}
            </select>
          </Campo>
          <Campo label="Nombre beneficiario" htmlFor="stp-nombre"><input id="stp-nombre" className={inputCls} value={f.nombreBeneficiario} onChange={set("nombreBeneficiario")} /></Campo>
          <Campo label="RFC del destinatario (o CURP)" htmlFor="stp-rfc"><input id="stp-rfc" placeholder="RFC 12/13 o CURP" className={inputCls} value={f.rfcCurpBeneficiario} onChange={set("rfcCurpBeneficiario")} /></Campo>
          <Campo label="Monto (MXN)" htmlFor="stp-monto"><input id="stp-monto" type="number" step="0.01" min="0" className={inputCls} value={f.monto} onChange={set("monto")} /></Campo>
          <Campo label="Concepto de pago" htmlFor="stp-concepto"><input id="stp-concepto" maxLength={39} className={inputCls} value={f.conceptoPago} onChange={set("conceptoPago")} /></Campo>
          <div className="sm:col-span-2 lg:col-span-4">
            <p className="mb-1 text-xs tracking-wide text-fg-muted uppercase">Cadena original</p>
            <pre className="overflow-x-auto rounded-lg border border-border bg-black/30 p-3 font-mono text-xs break-all whitespace-pre-wrap text-[#d4af37]" data-testid="stp-cadena">{ordenPrevia.cadenaOriginal}</pre>
          </div>
          <div className="sm:col-span-2 lg:col-span-4"><BotonShimmer type="submit" disabled={busy}><Save /> Registrar orden</BotonShimmer></div>
        </form>
      </Card>

      <Card>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <Titulo icon={<ArrowLeftRight />}>Órdenes SPEI</Titulo>
          <div className="flex items-center gap-2">
            {!cfg.relay && <span className="text-xs text-fg-muted">Para enviar a STP configura la URL del relay.</span>}
            <button type="button" onClick={() => void cargar()} className="rounded-lg border border-border p-2 text-fg-muted hover:text-fg" aria-label="Actualizar"><RefreshCw className="size-4" /></button>
          </div>
        </div>
        {cargando ? <p className="text-sm text-fg-muted">Cargando…</p> : ordenes.length === 0 ? <p className="text-sm text-fg-muted">Sin órdenes registradas.</p> : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs tracking-wide text-fg-muted uppercase"><tr><th className="py-2 pr-3">Clave de rastreo</th><th className="pr-3">Beneficiario</th><th className="pr-3">Monto</th><th className="pr-3">Concepto</th><th className="pr-3">Estado</th><th className="pr-3">Fecha</th><th /></tr></thead>
              <tbody>
                {ordenes.map((o) => (
                  <tr key={o.claveRastreo} className="border-t border-border align-top">
                    <td className="py-2 pr-3 font-mono text-xs">{o.claveRastreo}<div className="text-fg-subtle">Ref. {o.referenciaNumerica}</div></td>
                    <td className="pr-3">{o.nombreBeneficiario}<div className="font-mono text-xs text-fg-muted">{o.cuentaBeneficiario} · {nombreInst(o.institucionContraparte)}</div></td>
                    <td className="pr-3 tabular-nums">{fmtMXN(o.monto)}</td>
                    <td className="pr-3">{o.conceptoPago}</td>
                    <td className="pr-3"><span className={cn("rounded-md px-2 py-0.5 text-xs font-semibold", o.stp_id ? "bg-[rgba(0,212,170,0.15)] text-accent" : "bg-[rgba(212,175,55,0.15)] text-[#d4af37]")}>{o.estado}</span>{o.stp_id && <div className="mt-1 text-[11px] text-fg-muted">id STP {o.stp_id}</div>}</td>
                    <td className="pr-3 text-xs text-fg-muted">{fmtFecha(o.creado_at)}</td>
                    <td className="py-2">
                      <button type="button" disabled={busy || !!o.stp_id} title={cfg.relay ? "Enviar a STP" : "Pendiente de relay STP: la orden queda guardada"} onClick={() => void enviar(o)} className="rounded-lg border border-border px-2.5 py-1 text-xs whitespace-nowrap enabled:hover:border-[rgba(0,212,170,0.4)] disabled:opacity-40">Enviar a STP</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <Card>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <Titulo icon={<Inbox />} sub="CSV: fechaOperacion, claveRastreo, monto, ordenante, concepto">Abonos recibidos · conciliación STP</Titulo>
          <div className="flex flex-wrap gap-2">
            <label className="flex h-10 cursor-pointer items-center gap-2 rounded-lg border border-border px-4 text-sm text-fg-muted hover:text-fg">
              <FileUp className="size-4" /> Importar CSV
              <input type="file" accept=".csv,text/csv" className="hidden" onChange={(e) => { void importar(e.target.files?.[0]); e.target.value = ""; }} />
            </label>
            <BotonShimmer type="button" disabled={busy || abonos.length === 0} onClick={() => void conciliar()}><CheckCircle2 /> Conciliar con pasarela</BotonShimmer>
          </div>
        </div>
        <p className="mb-3 text-xs text-fg-muted" data-testid="stp-auto-conciliacion">{auto} El botón queda como respaldo.</p>
        {cargando ? <p className="text-sm text-fg-muted">Cargando…</p> : abonos.length === 0 ? <p className="text-sm text-fg-muted">Sin abonos importados.</p> : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-xs tracking-wide text-fg-muted uppercase"><tr><th className="py-2 pr-3">Fecha</th><th className="pr-3">Clave de rastreo</th><th className="pr-3">Monto</th><th className="pr-3">Ordenante</th><th className="pr-3">Concepto</th><th>Conciliación</th></tr></thead>
              <tbody>
                {abonos.map((a) => (
                  <tr key={a.claveRastreo} className="border-t border-border">
                    <td className="py-2 pr-3 text-xs">{a.fechaOperacion}</td>
                    <td className="pr-3 font-mono text-xs">{a.claveRastreo}</td>
                    <td className="pr-3 tabular-nums">{fmtMXN(a.monto)}</td>
                    <td className="pr-3">{a.ordenante}</td>
                    <td className="pr-3">{a.concepto}</td>
                    <td>{a.conciliado ? <span className="rounded-md bg-[rgba(0,212,170,0.15)] px-2 py-0.5 text-xs font-semibold text-accent">CONCILIADO · {a.folio_pasarela}</span> : <span className="rounded-md bg-[rgba(212,175,55,0.15)] px-2 py-0.5 text-xs font-semibold text-[#d4af37]">PENDIENTE</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <ValidadorCepMultiClabe />
    </div>
  );
}

function luhnValida16(num: string): boolean {
  if (!/^\d{16}$/.test(num)) return false;
  let total = 0;
  for (let i = 0; i < 16; i++) {
    let d = Number(num[15 - i]);
    if (i % 2 === 1) {
      d *= 2;
      if (d > 9) d -= 9;
    }
    total += d;
  }
  return total % 10 === 0;
}

function ValidadorCepMultiClabe() {
  const token = tokenApi();
  const [clabes, setClabes] = useState<MultiClabeItem[]>([]);
  const [comprobantes, setComprobantes] = useState<ComprobanteCep[]>([]);
  const [cargandoCep, setCargandoCep] = useState(false);
  const [busyCep, setBusyCep] = useState(false);
  const [errCep, setErrCep] = useState<string | null>(null);

  const [clabeInput, setClabeInput] = useState("");
  const [instInput, setInstInput] = useState("");
  const [cuentaRmvInput, setCuentaRmvInput] = useState("");
  const [aliasInput, setAliasInput] = useState("");

  const [xmlInput, setXmlInput] = useState("");
  const [resultadoXml, setResultadoXml] = useState<ComprobanteCep | null>(null);
  const [errorXml, setErrorXml] = useState<string | null>(null);

  const esClabe18 = clabeInput.length === 18;
  const esTarjeta16 = clabeInput.length === 16;
  const clabeOk = esClabe18 && clabeValida(clabeInput);
  const tarjetaOk = esTarjeta16 && luhnValida16(clabeInput);
  const identValido = clabeOk || (tarjetaOk && Boolean(instInput));

  const instDetectada = useMemo(() => {
    if (!esClabe18) return null;
    const clave = institucionDeClabe(clabeInput);
    return clave ? INSTITUCIONES.find((i) => i.clave === clave) ?? null : null;
  }, [clabeInput, esClabe18]);

  const cargarCep = useCallback(async () => {
    const t = tokenApi();
    if (!t) return;
    setCargandoCep(true);
    setErrCep(null);
    try {
      const [mc, cp] = await Promise.all([listarMultiClabe(t), listarComprobantesCep(t)]);
      setClabes(mc.items);
      setComprobantes(cp.items);
    } catch (e) {
      setErrCep(mensajeError(e));
    } finally {
      setCargandoCep(false);
    }
  }, []);

  useEffect(() => {
    void cargarCep();
  }, [cargarCep]);

  async function vincularClabe(e: FormEvent) {
    e.preventDefault();
    const t = tokenApi();
    if (!t) { void popupAviso("Multi-CLABE", "Conecta tu servidor en Banca → Servidor.", "warning"); return; }
    if (!clabeOk && !tarjetaOk) { void popupAviso("Multi-CLABE", "Ingresa una CLABE válida de 18 dígitos o una tarjeta/cuenta válida de 16 dígitos.", "warning"); return; }
    if (tarjetaOk && !instInput) { void popupAviso("Multi-CLABE", "Selecciona la institución para la tarjeta/cuenta de 16 dígitos.", "warning"); return; }
    if (!cuentaRmvInput.trim()) { void popupAviso("Multi-CLABE", "Ingresa el número de cuenta RMV.", "warning"); return; }
    setBusyCep(true);
    try {
      await registrarMultiClabe(t, {
        clabe: clabeInput,
        cuenta_rmv: cuentaRmvInput.trim(),
        institucion: tarjetaOk ? instInput : undefined,
        alias: aliasInput.trim() || undefined,
      });
      setClabeInput("");
      setAliasInput("");
      await cargarCep();
      void popupAviso("Multi-CLABE", "Cuenta/CLABE vinculada y cifrada correctamente.", "info");
    } catch (e) {
      void popupAviso("Multi-CLABE", mensajeError(e), "error");
    } finally {
      setBusyCep(false);
    }
  }

  async function borrarClabe(id: number) {
    const t = tokenApi();
    if (!t) return;
    setBusyCep(true);
    try {
      await eliminarMultiClabe(t, id);
      await cargarCep();
    } catch (e) {
      void popupAviso("Multi-CLABE", mensajeError(e), "error");
    } finally {
      setBusyCep(false);
    }
  }

  async function cargarArchivoXml(file?: File) {
    if (!file) return;
    const text = await file.text();
    setXmlInput(text);
    setErrorXml(null);
  }

  async function validarXml(e: FormEvent) {
    e.preventDefault();
    const t = tokenApi();
    if (!t) { void popupAviso("CEP XML", "Conecta tu servidor en Banca → Servidor.", "warning"); return; }
    if (!xmlInput.trim()) { void popupAviso("CEP XML", "Pega o selecciona un archivo XML del CEP.", "warning"); return; }
    setBusyCep(true);
    setErrorXml(null);
    setResultadoXml(null);
    try {
      const res = await validarCepXml(t, xmlInput.trim());
      setResultadoXml(res.comprobante);
      setXmlInput("");
      await cargarCep();
    } catch (e) {
      setErrorXml(mensajeError(e));
    } finally {
      setBusyCep(false);
    }
  }

  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <Titulo icon={<ShieldCheck />} sub="Vinculación cifrada de CLABE (18) o Tarjeta/Cuenta (16) y reflejo automático por comprobante XML CEP">
          Validador XML CEP y Multi-CLABE
        </Titulo>
        <button type="button" onClick={() => void cargarCep()} disabled={cargandoCep || !token} className="rounded-lg border border-border p-2 text-fg-muted hover:text-fg disabled:opacity-40" aria-label="Actualizar CEP">
          <RefreshCw className="size-4" />
        </button>
      </div>

      {!token && (
        <p className="mb-4 text-sm text-fg-muted">
          Conecta tu servidor en <span className="font-semibold text-fg">Banca → Servidor</span> para administrar Multi-CLABE y validar comprobantes XML CEP.
        </p>
      )}
      {errCep && <p className="mb-4 rounded-lg border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-300">{errCep}</p>}

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="space-y-4">
          <p className="flex items-center gap-1.5 text-xs font-semibold tracking-wide text-fg-muted uppercase">
            <Link2 className="size-3.5 text-accent" /> Registro Multi-CLABE / Tarjeta 16
          </p>
          <form onSubmit={vincularClabe} className="grid gap-3 sm:grid-cols-2">
            <Campo
              label="CLABE (18) o Tarjeta (16)"
              htmlFor="cep-clabe"
              hint={
                esClabe18
                  ? clabeOk
                    ? <span className="text-accent">{instDetectada ? `CLABE válida · ${instDetectada.clave} ${instDetectada.nombre}` : "CLABE válida"}</span>
                    : <span className="text-red-400">Dígito verificador Banxico incorrecto</span>
                  : esTarjeta16
                    ? tarjetaOk
                      ? <span className="text-accent">Tarjeta/cuenta 16 dígitos válida (Luhn)</span>
                      : <span className="text-red-400">Dígito verificador Luhn incorrecto</span>
                    : `${clabeInput.length} dígitos (16 tarjeta o 18 CLABE)`
              }
            >
              <input
                id="cep-clabe"
                inputMode="numeric"
                className={cn(inputCls, "font-mono")}
                value={clabeInput}
                onChange={(e) => setClabeInput(e.target.value.replace(/\D/g, "").slice(0, 18))}
              />
            </Campo>
            <Campo label="Cuenta RMV destino" htmlFor="cep-cuenta-rmv">
              <input
                id="cep-cuenta-rmv"
                placeholder="Número de cuenta RMV"
                className={cn(inputCls, "font-mono")}
                value={cuentaRmvInput}
                onChange={(e) => setCuentaRmvInput(e.target.value)}
              />
            </Campo>
            {esTarjeta16 && (
              <Campo label="Institución (para 16 dígitos)" htmlFor="cep-inst" className="sm:col-span-2">
                <select id="cep-inst" className={inputCls} value={instInput} onChange={(e) => setInstInput(e.target.value)}>
                  <option value="">Selecciona institución…</option>
                  {INSTITUCIONES.map((i) => <option key={i.clave} value={i.clave}>{i.clave} · {i.nombre}</option>)}
                </select>
              </Campo>
            )}
            <Campo label="Alias (opcional)" htmlFor="cep-alias" className="sm:col-span-2">
              <input
                id="cep-alias"
                maxLength={60}
                placeholder="Ej. ASP Integra Principal"
                className={inputCls}
                value={aliasInput}
                onChange={(e) => setAliasInput(e.target.value)}
              />
            </Campo>
            <div className="sm:col-span-2">
              <BotonShimmer type="submit" disabled={busyCep || !token || !identValido || !cuentaRmvInput.trim()}>
                <Link2 /> Vincular cuenta / CLABE
              </BotonShimmer>
            </div>
          </form>

          {cargandoCep ? (
            <p className="text-xs text-fg-muted">Cargando vínculos…</p>
          ) : clabes.length === 0 ? (
            <p className="text-xs text-fg-muted">Sin CLABEs o tarjetas vinculadas todavía.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="text-[11px] tracking-wide text-fg-muted uppercase">
                  <tr><th className="py-1.5 pr-2">Institución</th><th className="pr-2">Identificador</th><th className="pr-2">Cuenta RMV</th><th className="pr-2">Alias</th><th /></tr>
                </thead>
                <tbody>
                  {clabes.map((c) => (
                    <tr key={c.id} className="border-t border-border">
                      <td className="py-1.5 pr-2 font-medium">{c.institucion_nombre}<div className="font-mono text-[10px] text-fg-muted">{c.institucion_clave}</div></td>
                      <td className="pr-2 font-mono">{c.clabe_mascara}<div className="text-[10px] text-fg-muted">{c.tipo_identificador === "tarjeta_16" ? "Tarjeta 16" : "CLABE 18"}</div></td>
                      <td className="pr-2 font-mono">{c.cuenta_rmv}</td>
                      <td className="pr-2 text-fg-muted">{c.alias || "—"}</td>
                      <td className="py-1.5 text-right">
                        <button type="button" disabled={busyCep} onClick={() => void borrarClabe(c.id)} className="rounded p-1 text-fg-muted hover:text-red-400 disabled:opacity-40" aria-label="Eliminar vínculo">
                          <Trash2 className="size-3.5" />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        <div className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="flex items-center gap-1.5 text-xs font-semibold tracking-wide text-fg-muted uppercase">
              <FileCode2 className="size-3.5 text-accent" /> Validar comprobante XML CEP
            </p>
            <label className="flex h-8 cursor-pointer items-center gap-1.5 rounded-lg border border-border px-3 text-xs text-fg-muted hover:text-fg">
              <FileUp className="size-3.5" /> Cargar .xml
              <input type="file" accept=".xml,text/xml,application/xml" className="hidden" onChange={(e) => { void cargarArchivoXml(e.target.files?.[0]); e.target.value = ""; }} />
            </label>
          </div>

          <form onSubmit={validarXml} className="space-y-3">
            <textarea
              rows={5}
              placeholder="Pega aquí el contenido del archivo XML del CEP de Banxico…"
              className={cn(inputCls, "h-auto py-2 font-mono text-xs")}
              value={xmlInput}
              onChange={(e) => setXmlInput(e.target.value)}
            />
            <BotonShimmer type="submit" disabled={busyCep || !token || !xmlInput.trim()}>
              <CheckCircle2 /> Validar CEP y reflejar saldo
            </BotonShimmer>
          </form>

          {errorXml && (
            <div className="rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-xs text-red-300">{errorXml}</div>
          )}

          {resultadoXml && (
            <div className="space-y-1.5 rounded-lg border border-[rgba(0,212,170,0.35)] bg-[rgba(0,212,170,0.08)] p-3 text-xs">
              <p className="font-semibold text-accent">Comprobante CEP validado y saldo reflejado</p>
              <div className="grid gap-x-4 gap-y-1 sm:grid-cols-2">
                <div><span className="text-fg-muted">Clave de rastreo:</span> <span className="font-mono">{resultadoXml.clave_rastreo}</span></div>
                <div><span className="text-fg-muted">Monto:</span> <span className="font-semibold tabular-nums">{fmtMXN(Number(resultadoXml.monto))}</span></div>
                <div><span className="text-fg-muted">Emisor:</span> {resultadoXml.institucion_emisora}</div>
                <div><span className="text-fg-muted">Receptor:</span> {resultadoXml.institucion_receptora}</div>
                <div><span className="text-fg-muted">Cuenta acreditada:</span> <span className="font-mono">{resultadoXml.cuenta_rmv_acreditada}</span></div>
                {resultadoXml.nuevo_saldo !== undefined && (
                  <div><span className="text-fg-muted">Nuevo saldo:</span> <span className="font-semibold tabular-nums text-accent">{fmtMXN(Number(resultadoXml.nuevo_saldo))}</span></div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>

      {comprobantes.length > 0 && (
        <div className="mt-6 border-t border-border pt-4">
          <p className="mb-2 text-xs font-semibold tracking-wide text-fg-muted uppercase">Comprobantes CEP validados recientes</p>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="text-[11px] tracking-wide text-fg-muted uppercase">
                <tr><th className="py-1.5 pr-3">Fecha</th><th className="pr-3">Clave de rastreo</th><th className="pr-3">Emisor → Receptor</th><th className="pr-3">Monto</th><th className="pr-3">Cuenta RMV</th><th>Estado</th></tr>
              </thead>
              <tbody>
                {comprobantes.map((cp) => (
                  <tr key={cp.id} className="border-t border-border">
                    <td className="py-1.5 pr-3 text-fg-muted">{cp.fecha_operacion || fmtFecha(cp.creado_en)}</td>
                    <td className="pr-3 font-mono">{cp.clave_rastreo}</td>
                    <td className="pr-3">{cp.institucion_emisora} → {cp.institucion_receptora}</td>
                    <td className="pr-3 font-medium tabular-nums">{fmtMXN(Number(cp.monto))}</td>
                    <td className="pr-3 font-mono">{cp.cuenta_rmv_acreditada}</td>
                    <td>
                      <span className="rounded-md bg-[rgba(0,212,170,0.15)] px-2 py-0.5 text-[11px] font-semibold text-accent">
                        {cp.reflejado ? "REFLEJADO" : "VALIDADO"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </Card>
  );
}
