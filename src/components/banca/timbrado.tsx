import { FormEvent, useEffect, useState } from "react";
import { FileCheck2, Server } from "lucide-react";
import { popupAviso } from "@/lib/banca/popup";
import { revisarRfc } from "@/lib/banca/rfc";
import {
  CONFIG_SERVIDOR_VACIA,
  REGIMENES,
  RUTA_TIMBRADO_DEFECTO,
  USOS_CFDI,
  guardarConfigServidor,
  leerConfigServidor,
  timbrarCfdi,
  type ConfigServidor,
  type TimbreCfdi,
} from "@/lib/banca/timbrado";
import type { MovimientoInterno } from "@/lib/banca/usuarios";
import { BotonShimmer, Campo, Card, Titulo, inputCls } from "./ui";

/** Administrador: URL del servidor RMV y datos fiscales del emisor para timbrar CFDI. */
export function ConfigServidorTimbrado() {
  const [cfg, setCfg] = useState<ConfigServidor>(CONFIG_SERVIDOR_VACIA);
  const [busy, setBusy] = useState(false);
  const [cargado, setCargado] = useState(false);
  useEffect(() => {
    leerConfigServidor()
      .then((c) => setCfg(c))
      .catch(() => undefined)
      .finally(() => setCargado(true));
  }, []);
  const set = (k: keyof ConfigServidor) => (e: { target: { value: string } }) => setCfg((p) => ({ ...p, [k]: e.target.value }));

  async function guardar(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      const c = await guardarConfigServidor(cfg);
      setCfg(c);
      void popupAviso("Servidor y timbrado", "Configuración guardada.", "info");
    } catch (err) {
      void popupAviso("Servidor y timbrado", err instanceof Error ? err.message : String(err), "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card data-testid="config-servidor-timbrado">
      <Titulo icon={<Server />} sub="URL del servidor RMV (Termux o su relé fijo) y datos fiscales del emisor. Las credenciales del PAC se quedan en el servidor.">
        Servidor y timbrado CFDI
      </Titulo>
      <form onSubmit={guardar} className="grid gap-3 sm:grid-cols-2" noValidate>
        <Campo label="URL del servidor RMV" htmlFor="cfg-url" hint="https://… Si se deja vacía se usa la dirección de Banca → Servidor.">
          <input id="cfg-url" className={inputCls} value={cfg.url} onChange={set("url")} placeholder="https://" autoComplete="off" />
        </Campo>
        <Campo label="Ruta de timbrado" htmlFor="cfg-ruta" hint={"Por defecto " + RUTA_TIMBRADO_DEFECTO}>
          <input id="cfg-ruta" className={inputCls + " font-mono"} value={cfg.rutaTimbrado} onChange={set("rutaTimbrado")} />
        </Campo>
        <Campo label="RFC emisor" htmlFor="cfg-rfc">
          <input id="cfg-rfc" className={inputCls + " font-mono uppercase"} value={cfg.rfcEmisor} onChange={set("rfcEmisor")} maxLength={13} />
        </Campo>
        <Campo label="Nombre o razón social del emisor" htmlFor="cfg-nombre">
          <input id="cfg-nombre" className={inputCls} value={cfg.nombreEmisor} onChange={set("nombreEmisor")} />
        </Campo>
        <Campo label="Régimen fiscal del emisor" htmlFor="cfg-reg">
          <select id="cfg-reg" className={inputCls} value={cfg.regimenFiscal} onChange={set("regimenFiscal")}>
            {REGIMENES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Campo>
        <Campo label="Código postal del emisor" htmlFor="cfg-cp">
          <input id="cfg-cp" inputMode="numeric" className={inputCls} value={cfg.codigoPostal} onChange={set("codigoPostal")} maxLength={5} />
        </Campo>
        <Campo label="Uso de CFDI por defecto" htmlFor="cfg-uso">
          <select id="cfg-uso" className={inputCls} value={cfg.usoCfdi} onChange={set("usoCfdi")}>
            {USOS_CFDI.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </Campo>
        <div className="sm:col-span-2">
          <BotonShimmer type="submit" disabled={busy || !cargado}><Server /> {busy ? "Guardando…" : "Guardar configuración"}</BotonShimmer>
        </div>
      </form>
    </Card>
  );
}

/** Botón "Timbrar CFDI" de un movimiento, con su formulario y el resultado guardado. */
export function TimbrarMovimiento({ m, timbre, solicitadoPor }: { m: MovimientoInterno; timbre?: TimbreCfdi; solicitadoPor: string }) {
  const [abierto, setAbierto] = useState(false);
  const [rfc, setRfc] = useState(m.rfcDestinatario ?? "");
  const [nombre, setNombre] = useState(m.nombreDestinatario ?? "");
  const [uso, setUso] = useState("G03");
  const [regimen, setRegimen] = useState("616");
  const [cp, setCp] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (timbre?.uuid) {
    return (
      <p className="mt-1 text-[11px] text-accent" data-testid="timbre-cfdi">
        CFDI {timbre.estado}: <span className="font-mono">{timbre.uuid}</span>
        {timbre.folioFiscal && timbre.folioFiscal !== timbre.uuid ? " · folio fiscal " + timbre.folioFiscal : ""}
      </p>
    );
  }

  async function timbrar(e: FormEvent) {
    e.preventDefault();
    setError(null);
    const r = revisarRfc(rfc);
    if (!r.ok) return setError("RFC del destinatario: " + r.motivo);
    if (!nombre.trim()) return setError("Escribe el nombre del destinatario.");
    if (!/^[0-9]{5}$/.test(cp)) return setError("El código postal del destinatario debe tener 5 dígitos.");
    setBusy(true);
    try {
      const cfg = await leerConfigServidor();
      const t = await timbrarCfdi(
        cfg,
        {
          movimientoId: m.id,
          uid: m.uid,
          folio: m.folio,
          rfcReceptor: r.rfc,
          nombreReceptor: nombre.trim(),
          monto: m.monto,
          concepto: m.concepto,
          usoCfdi: uso,
          regimenFiscal: regimen,
          codigoPostal: cp,
        },
        solicitadoPor,
      );
      setAbierto(false);
      void popupAviso("CFDI timbrado", "UUID " + t.uuid + " · " + t.estado, "info");
    } catch (err) {
      const msg = err instanceof Error ? err.message : String(err);
      setError(msg);
      void popupAviso("No se timbró", msg, "error");
    } finally {
      setBusy(false);
    }
  }

  if (!abierto) {
    return (
      <button type="button" onClick={() => setAbierto(true)} className="mt-1 inline-flex h-7 items-center gap-1 rounded-lg border border-border px-2 text-[11px] text-fg-muted hover:border-[rgba(0,212,170,0.4)] hover:text-fg" data-testid="btn-timbrar">
        <FileCheck2 className="size-3" /> Timbrar CFDI
      </button>
    );
  }

  return (
    <form onSubmit={timbrar} className="mt-2 grid w-full min-w-[16rem] gap-2 rounded-lg border border-border bg-white/[0.03] p-3 sm:grid-cols-2" noValidate data-testid="form-timbrar">
      <Campo label="RFC del destinatario" htmlFor={"tb-rfc-" + m.id}>
        <input id={"tb-rfc-" + m.id} className={inputCls + " font-mono uppercase"} value={rfc} onChange={(e) => setRfc(e.target.value)} maxLength={13} />
      </Campo>
      <Campo label="Nombre del destinatario" htmlFor={"tb-nom-" + m.id}>
        <input id={"tb-nom-" + m.id} className={inputCls} value={nombre} onChange={(e) => setNombre(e.target.value)} />
      </Campo>
      <Campo label="Uso de CFDI" htmlFor={"tb-uso-" + m.id}>
        <select id={"tb-uso-" + m.id} className={inputCls} value={uso} onChange={(e) => setUso(e.target.value)}>
          {USOS_CFDI.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </Campo>
      <Campo label="Régimen fiscal del destinatario" htmlFor={"tb-reg-" + m.id}>
        <select id={"tb-reg-" + m.id} className={inputCls} value={regimen} onChange={(e) => setRegimen(e.target.value)}>
          {REGIMENES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </Campo>
      <Campo label="Código postal del destinatario" htmlFor={"tb-cp-" + m.id}>
        <input id={"tb-cp-" + m.id} inputMode="numeric" className={inputCls} value={cp} onChange={(e) => setCp(e.target.value.replace(/\D/g, "").slice(0, 5))} />
      </Campo>
      {error ? <p className="text-xs text-danger sm:col-span-2" role="alert">{error}</p> : null}
      <div className="flex gap-2 sm:col-span-2">
        <BotonShimmer type="submit" disabled={busy}><FileCheck2 /> {busy ? "Timbrando…" : "Timbrar"}</BotonShimmer>
        <button type="button" onClick={() => setAbierto(false)} className="h-9 rounded-lg border border-border px-3 text-xs text-fg-muted">Cancelar</button>
      </div>
    </form>
  );
}
