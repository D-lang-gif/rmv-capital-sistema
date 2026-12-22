/**
 * Escritorio único (vista inicial tras entrar): conexiones, saldos, movimientos, payouts/SPEI y
 * comprobantes internos, todo leído de la API MAESTRA real (servidor de Termux o la dirección guardada).
 * Se actualiza cada 30 s mientras la pestaña está visible. Sin datos inventados: si algo no responde, se dice.
 */
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import {
  CheckCircle2,
  FileSearch,
  FileText,
  Landmark,
  LineChart,
  ListFilter,
  Plug,
  Power,
  RefreshCw,
  Server,
  Wallet,
  XCircle,
} from "lucide-react";
import {
  aNumero,
  api,
  apiActiva,
  esRele,
  guardarApiActiva,
  guardarUrlApi,
  listaDe,
  sondearSalud,
  tokenApi,
  urlApi,
  type BanxicoIndicador,
  type BanxicoResumen,
  type ComprobanteApi,
  type ComprobanteVerificacion,
  type Conexiones,
  type CuentaApi,
  type ModulosApi,
  type PayoutApi,
  type Sonda,
  type TxApi,
} from "@/lib/banca/api";
import { fmtFecha, fmtMXN } from "@/lib/banca/formato";
import { popupAviso } from "@/lib/banca/popup";
import { useBancaStore } from "@/lib/banca/store";
import { useNexusStore } from "@/lib/nexus/store";
import { cn } from "@/lib/utils";
import { EstadoTx, LoginApi, SpeiSalida } from "@/components/banca/servidor";
import { BotonShimmer, Card, Titulo, inputCls } from "@/components/banca/ui";
import { ErrorTarjeta } from "@/components/nexus/error-pantalla";

const CADA_MS = 30_000;
const PROVEEDORES: Array<[string, string]> = [
  ["SPEI", "SPEI"],
  ["BBVA", "BBVA"],
  ["BANORTE", "Banorte"],
  ["SANTANDER", "Santander"],
  ["CONEKTA", "Conekta"],
  ["MERCADOPAGO", "Mercado Pago"],
  ["STRIPE", "Stripe"],
];

type Parte<T> = { datos: T | null; error: string | null };
const vacio = <T,>(): Parte<T> => ({ datos: null, error: null });

function mensaje(e: unknown) {
  const m = e instanceof Error ? e.message : String(e);
  if (/HTTP 404/.test(m)) return "Ruta no disponible en la API: actualiza la API (git pull + reinicio).";
  return m;
}

export function EscritorioView() {
  const [activa, setActiva] = useState(apiActiva);
  const [sesion, setSesion] = useState(() => Boolean(tokenApi()));
  const [sonda, setSonda] = useState<Sonda | null>(null);
  const [cuentas, setCuentas] = useState<Parte<CuentaApi[]>>(vacio);
  const [txs, setTxs] = useState<Parte<TxApi[]>>(vacio);
  const [conex, setConex] = useState<Parte<Conexiones>>(vacio);
  const [payouts, setPayouts] = useState<Parte<PayoutApi[]>>(vacio);
  const [comps, setComps] = useState<Parte<ComprobanteApi[]>>(vacio);
  const [banxico, setBanxico] = useState<Parte<BanxicoResumen>>(vacio);
  const [mods, setMods] = useState<Parte<ModulosApi>>(vacio);
  const [cargando, setCargando] = useState(false);
  const [ultima, setUltima] = useState<Date | null>(null);
  const [pulso, setPulso] = useState(0);
  const enCurso = useRef(false);

  const cargar = useCallback(async () => {
    if (!apiActiva() || enCurso.current) return;
    enCurso.current = true;
    setCargando(true);
    try {
      const s = await sondearSalud();
      setSonda(s);
      if (s.estado === "en_linea") {
        try {
          setMods({ datos: await api.modulos(), error: null });
        } catch (e) {
          setMods({ datos: null, error: mensaje(e) });
        }
      }
      if (s.estado !== "en_linea" || !tokenApi()) return;
      const [c, t, cx, p, cp, bx] = await Promise.allSettled([
        api.cuentas(),
        api.transacciones(100),
        api.conexiones(),
        api.payouts(30),
        api.comprobantes(30),
        api.banxico(),
      ]);
      const sinToken = [c, t].some((r) => r.status === "rejected" && /401|token/i.test(mensaje(r.reason)));
      if (sinToken) {
        api.salir();
        setSesion(false);
        return;
      }
      const poner = <T,>(r: PromiseSettledResult<T>, set: (p: Parte<T>) => void) =>
        set(r.status === "fulfilled" ? { datos: r.value, error: null } : { datos: null, error: mensaje(r.reason) });
      poner(c, setCuentas);
      poner(t, setTxs);
      poner(cx, setConex);
      poner(p, setPayouts);
      poner(cp, setComps);
      poner(bx, setBanxico);
      setPulso((n) => n + 1);
    } finally {
      enCurso.current = false;
      setCargando(false);
      setUltima(new Date());
    }
  }, []);

  useEffect(() => {
    if (!activa) return;
    void cargar();
    const id = window.setInterval(() => {
      if (document.visibilityState === "visible") void cargar();
    }, CADA_MS);
    const alVolver = () => document.visibilityState === "visible" && void cargar();
    document.addEventListener("visibilitychange", alVolver);
    return () => {
      window.clearInterval(id);
      document.removeEventListener("visibilitychange", alVolver);
    };
  }, [activa, sesion, cargar]);

  if (!activa) return <Conectar onListo={() => setActiva(true)} />;

  const enLinea = sonda?.estado === "en_linea";
  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-4 pb-8" data-testid="escritorio">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="text-[10px] tracking-[0.2em] text-fg-subtle uppercase">Banca Soberana</p>
          <h1 className="text-2xl font-extrabold tracking-tight">Escritorio</h1>
        </div>
        <div className="flex items-center gap-2 text-xs text-fg-muted">
          <span>
            {ultima ? `Actualizado ${ultima.toLocaleTimeString("es-MX", { hour12: false })}` : "Cargando…"} · cada 30 s
          </span>
          <button
            type="button"
            onClick={() => void cargar()}
            aria-label="Actualizar ahora"
            className="flex h-9 items-center gap-1.5 rounded-lg border border-border px-3 hover:text-fg"
          >
            <RefreshCw className={cn("size-3.5", cargando && "animate-spin")} /> Actualizar
          </button>
        </div>
      </div>

      <ErrorTarjeta nombre="Conexiones">
        <ConexionesCard sonda={sonda} conex={conex} sesion={sesion} />
      </ErrorTarjeta>
      {enLinea ? (
        <ErrorTarjeta nombre="Servicios de tu servidor">
          <ServiciosCard mods={mods} />
        </ErrorTarjeta>
      ) : null}

      {enLinea && !sesion ? (
        <LoginApi
          onOk={() => {
            setSesion(true);
          }}
        />
      ) : null}

      {enLinea && sesion ? (
        <>
          <ErrorTarjeta nombre="Indicadores Banxico">
            <IndicadoresBanxico banxico={banxico} />
          </ErrorTarjeta>
          <ErrorTarjeta nombre="Cuentas y saldos">
            <Saldos cuentas={cuentas} />
          </ErrorTarjeta>
          <ErrorTarjeta nombre="Movimientos">
            <Movimientos txs={txs} />
          </ErrorTarjeta>
          <div className="grid gap-4 xl:grid-cols-[3fr_2fr]">
            <ErrorTarjeta nombre="SPEI de salida">
              <SpeiSalida pulso={pulso} onCambio={() => void cargar()} />
            </ErrorTarjeta>
            <ErrorTarjeta nombre="Payouts">
              <Payouts payouts={payouts} />
            </ErrorTarjeta>
          </div>
          <ErrorTarjeta nombre="Comprobantes RMV">
            <Comprobantes comps={comps} />
          </ErrorTarjeta>
        </>
      ) : null}
    </div>
  );
}

/* ───────────── Conectar (la API está apagada por defecto) ───────────── */
function Conectar({ onListo }: { onListo: () => void }) {
  const [url, setUrl] = useState(urlApi());
  return (
    <div className="mx-auto flex w-full max-w-2xl flex-col gap-4">
      <h1 className="text-2xl font-extrabold tracking-tight">Escritorio</h1>
      <Card>
        <Titulo icon={<Plug />} sub="Servidor de Termux · apibanco.rmvcapital.mx">
          Conectar con mi servidor
        </Titulo>
        <p className="mb-3 text-sm text-fg-muted">
          El Escritorio lee tu API real: conexiones, saldos, movimientos, SPEI y comprobantes. La dirección por defecto es
          https://apibanco.rmvcapital.mx; puedes cambiarla aquí o en Banca → Servidor.
        </p>
        <form
          className="flex flex-col gap-2 sm:flex-row"
          onSubmit={(e) => {
            e.preventDefault();
            if (!guardarUrlApi(url)) {
              void popupAviso("Dirección no válida", "Usa una dirección https://…");
              return;
            }
            guardarApiActiva(true);
            onListo();
          }}
        >
          <input
            aria-label="Dirección del servidor"
            className={cn(inputCls, "font-mono")}
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
          <BotonShimmer type="submit" className="shrink-0">
            <Power /> Conectar
          </BotonShimmer>
        </form>
      </Card>
    </div>
  );
}

/* ───────────── Conexiones ───────────── */
const TEXTO_SONDA: Record<Sonda["estado"], { t: string; d: string; ok: boolean }> = {
  en_linea: { t: "Conectado al servidor · En línea", d: "La API respondió /api/health.", ok: true },
  tunel_caido: { t: "Sin conexión al servidor", d: "El servidor respondió, pero se reportó fuera de línea.", ok: false },
  error_http: { t: "Con error", d: "Hubo respuesta, pero con error.", ok: false },
  sin_respuesta: {
    t: "Sin conexión al servidor",
    d: "No llegó respuesta de /api/health: el servidor está apagado o no permite este origen (RMV_CORS_ORIGINS).",
    ok: false,
  },
  apagado: { t: "Desconectado", d: "Conexión apagada en este navegador.", ok: false },
};

function Pastilla({ ok, children, tono }: { ok: boolean; children: ReactNode; tono?: "aviso" }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold",
        ok
          ? "bg-[rgba(34,197,94,0.12)] text-[#4ade80]"
          : tono === "aviso"
            ? "bg-[rgba(234,179,8,0.12)] text-[#facc15]"
            : "bg-[rgba(239,68,68,0.12)] text-[#f87171]",
      )}
    >
      {ok ? <CheckCircle2 className="size-3" /> : <XCircle className="size-3" />}
      {children}
    </span>
  );
}

function ConexionesCard({ sonda, conex, sesion }: { sonda: Sonda | null; conex: Parte<Conexiones>; sesion: boolean }) {
  const ir = () => {
    useBancaStore.getState().setTab("servidor");
    useNexusStore.getState().setView("banca");
  };
  const s = sonda ? TEXTO_SONDA[sonda.estado] : null;
  const rele = esRele(sonda?.url ?? urlApi());
  const releOk = sonda ? sonda.estado === "en_linea" || sonda.estado === "tunel_caido" || sonda.estado === "error_http" : false;
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <Titulo icon={<Server />} sub="Salud de /api/health en el servidor de Termux">
          Conexiones
        </Titulo>
        <button type="button" onClick={ir} className="text-xs text-accent underline-offset-4 hover:underline">
          Cambiar dirección o token
        </button>
      </div>
      <div className="grid gap-2 sm:grid-cols-3">
        <Fila
          k="API (host)"
          v={s ? <Pastilla ok={s.ok}>{s.t}</Pastilla> : "Probando…"}
          sub={
            sonda?.estado === "en_linea"
              ? `${sonda.ms} ms · v${sonda.salud?.version ?? "?"}`
              : sonda?.http
                ? `${s?.d} (HTTP ${sonda.http})`
                : s?.d
          }
        />
        <Fila
          k={rele ? "Relé anterior" : "Servidor Termux"}
          v={
            sonda ? (
              rele ? (
                sonda.estado === "en_linea" ? (
                  <Pastilla ok>Relé y túnel OK</Pastilla>
                ) : sonda.estado === "tunel_caido" ? (
                  <Pastilla ok={false} tono="aviso">
                    Relé OK · túnel caído
                  </Pastilla>
                ) : releOk ? (
                  <Pastilla ok={false} tono="aviso">
                    Relé responde
                  </Pastilla>
                ) : (
                  <Pastilla ok={false}>Sin respuesta</Pastilla>
                )
              ) : (
                <Pastilla ok={sonda.estado === "en_linea"}>{sonda.estado === "en_linea" ? "Túnel OK" : "Sin respuesta"}</Pastilla>
              )
            ) : (
              "Probando…"
            )
          }
          sub={sonda?.url ?? urlApi()}
          mono
        />
        <Fila
          k="Autorización"
          v={<Pastilla ok={sesion}>{sesion ? "Con token" : "Sin token"}</Pastilla>}
          sub={sesion ? "Guardado solo en este navegador" : "Escribe tu RMV_STATIC_AUTH_TOKEN abajo"}
        />
      </div>

      <p className="mt-4 mb-2 text-[10px] tracking-[0.18em] text-fg-subtle uppercase">Proveedores de payout</p>
      {conex.error ? (
        <p className="text-sm text-fg-muted" role="status">
          No disponible: {conex.error}
        </p>
      ) : !conex.datos ? (
        <p className="text-sm text-fg-muted">{sesion && sonda?.estado === "en_linea" ? "Consultando…" : "Requiere API en línea y token."}</p>
      ) : (
        <>
          <ul className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-7" data-testid="proveedores">
            {PROVEEDORES.map(([id, nombre]) => {
              const ok = Boolean(conex.datos?.proveedores?.[id]?.configurado);
              return (
                <li key={id} className="rounded-lg bg-white/[0.04] px-3 py-2">
                  <p className="text-sm font-medium">{nombre}</p>
                  <Pastilla ok={ok} tono="aviso">
                    {ok ? "Configurado" : "Sin llaves reales"}
                  </Pastilla>
                </li>
              );
            })}
          </ul>
          <p className="mt-2 text-xs text-fg-subtle">
            Envío automático al proveedor (SPEI_AUTO_EXECUTE): {conex.datos.spei_auto_execute ? "activado en la API — este portal no lo usa para pagar solo" : "apagado"}. «Configurado»
            solo indica que hay llaves con forma real; la API nunca envía las llaves. El cliente mantiene auto_execute en false.
          </p>
        </>
      )}
    </Card>
  );
}

function Fila({ k, v, sub, mono }: { k: string; v: ReactNode; sub?: string; mono?: boolean }) {
  return (
    <div className="min-w-0 rounded-lg bg-white/[0.04] px-3 py-2">
      <p className="text-[10px] tracking-[0.16em] text-fg-subtle uppercase">{k}</p>
      <div className="mt-1">{v}</div>
      {sub ? <p className={cn("mt-1 truncate text-[11px] text-fg-muted", mono && "font-mono")}>{sub}</p> : null}
    </div>
  );
}

function Aviso({ error }: { error: string | null }) {
  return error ? (
    <p className="rounded-lg bg-[rgba(239,68,68,0.08)] px-3 py-2 text-sm text-[#f87171]" role="alert">
      No disponible: {error}
    </p>
  ) : null;
}


/* ───────────── Indicadores Banxico ───────────── */
const ETIQUETAS_BX: Array<[string, string, (v: number) => string]> = [
  ["udis", "UDIS", (v) => v.toLocaleString("es-MX", { minimumFractionDigits: 6, maximumFractionDigits: 6 })],
  ["tipo_cambio", "Tipo de cambio USD/MXN", (v) => v.toLocaleString("es-MX", { minimumFractionDigits: 4, maximumFractionDigits: 4 })],
  ["tasa_objetivo", "Tasa objetivo", (v) => `${v.toLocaleString("es-MX", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%`],
  ["cetes_28", "CETES 28 días", (v) => `${v.toLocaleString("es-MX", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%`],
  ["tiie_28", "TIIE 28 días", (v) => `${v.toLocaleString("es-MX", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}%`],
];

function filasBanxico(datos: BanxicoResumen | null): BanxicoIndicador[] {
  const crudo = datos?.indicadores as unknown;
  const valores = Array.isArray(crudo)
    ? crudo
    : crudo && typeof crudo === "object"
      ? Object.values(crudo)
      : [];
  const extra = datos?.por_serie && typeof datos.por_serie === "object" ? Object.values(datos.por_serie) : [];
  return [...valores, ...extra].filter((x): x is BanxicoIndicador => !!x && typeof x === "object");
}

function datoBanxico(datos: BanxicoResumen | null, id: string) {
  const directo = datos?.por_serie && typeof datos.por_serie === "object" ? datos.por_serie[id] : undefined;
  if (directo && typeof directo === "object") return directo;
  const indic = filasBanxico(datos);
  const porId = indic.find((x) => x.id === id);
  if (porId) return porId;
  const claves: Record<string, string[]> = {
    udis: ["udis"],
    tipo_cambio: ["tipo de cambio", "fix"],
    tasa_objetivo: ["objetivo"],
    cetes_28: ["cetes"],
    tiie_28: ["tiie"],
  };
  const needles = claves[id] || [id];
  const mapa = datos?.indicadores && !Array.isArray(datos.indicadores) && typeof datos.indicadores === "object" ? datos.indicadores : null;
  return indic.find((x) => {
    const clave = mapa ? Object.keys(mapa).find((k) => mapa[k] === x) || "" : "";
    const t = `${x.titulo || ""} ${clave}`.toLowerCase();
    return needles.some((n) => t.includes(n));
  });
}

function IndicadoresBanxico({ banxico }: { banxico: Parte<BanxicoResumen> }) {
  const items = ETIQUETAS_BX.map(([id, etiqueta, fmt]) => {
    const d = datoBanxico(banxico.datos, id);
    const n = d && Number(d.valor);
    return {
      id,
      etiqueta,
      texto: d && Number.isFinite(n) ? fmt(n as number) : "—",
      fecha: d?.fecha || "",
    };
  });
  const hay = items.some((i) => i.texto !== "—");
  return (
    <Card>
      <Titulo icon={<LineChart />} sub={banxico.datos?.fuente ? `${banxico.datos.fuente} · lectura oficial, caché de 10 min en la API` : "SIE de Banxico (UDIS, tipo de cambio, tasas)"}>
        Indicadores Banxico
      </Titulo>
      <Aviso error={banxico.error} />
      {!banxico.error && !banxico.datos ? <p className="text-sm text-fg-muted">Consultando…</p> : null}
      {!banxico.error && banxico.datos && !hay ? (
        <p className="text-sm text-fg-muted">Sin datos vigentes (Banxico publicó N/E).</p>
      ) : null}
      {hay ? (
        <ul className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5" data-testid="indicadores-banxico">
          {items.map((i) => (
            <li key={i.id} className="rounded-xl bg-white/[0.04] px-3 py-3">
              <p className="text-[10px] tracking-[0.16em] text-fg-subtle uppercase">{i.etiqueta}</p>
              <p className="mt-1 text-lg font-bold tabular">{i.texto}</p>
              {i.fecha ? <p className="mt-1 text-[11px] text-fg-muted">{i.fecha}</p> : null}
            </li>
          ))}
        </ul>
      ) : null}
    </Card>
  );
}

/* ───────────── Cuentas y saldos ───────────── */
function Saldos({ cuentas }: { cuentas: Parte<CuentaApi[]> }) {
  const lista = listaDe<CuentaApi>(cuentas.datos, ["cuentas"]);
  const totales = useMemo(() => {
    const m = new Map<string, number>();
    for (const c of lista) m.set(c.moneda || "MXN", (m.get(c.moneda || "MXN") ?? 0) + Math.round(aNumero(c.saldo) * 100));
    return [...m.entries()];
  }, [lista]);
  return (
    <Card>
      <Titulo icon={<Wallet />} sub={`${lista.length} cuentas de la API`}>
        Cuentas y saldos
      </Titulo>
      <Aviso error={cuentas.error} />
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
        {totales.map(([moneda, centavos]) => (
          <div key={moneda} className="rounded-xl bg-white/[0.04] px-4 py-3">
            <p className="text-[10px] tracking-[0.16em] text-fg-subtle uppercase">Total {moneda}</p>
            <p className="mt-1 text-2xl font-bold tabular">
              {moneda === "MXN" ? fmtMXN(centavos / 100) : `${(centavos / 100).toFixed(2)} ${moneda}`}
            </p>
          </div>
        ))}
        {!cuentas.error && lista.length === 0 ? <p className="text-sm text-fg-muted">Sin cuentas.</p> : null}
      </div>
      {lista.length ? (
        <details className="mt-3">
          <summary className="cursor-pointer text-sm text-fg-muted">Ver cuentas</summary>
          <ul className="mt-2 flex flex-col divide-y divide-border">
            {lista.map((c, i) => (
              <li key={c.id ?? c.numero ?? i} className="flex items-center justify-between gap-3 py-2">
                <div className="min-w-0">
                  <p className="truncate font-mono text-sm">{c.numero}</p>
                  <p className="truncate text-xs text-fg-subtle">{c.titular || "—"}</p>
                </div>
                <p className="shrink-0 font-semibold tabular">{fmtMXN(aNumero(c.saldo))}</p>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </Card>
  );
}

/* ───────────── Movimientos ───────────── */
function Movimientos({ txs }: { txs: Parte<TxApi[]> }) {
  const [q, setQ] = useState("");
  const [estado, setEstado] = useState("");
  const lista = listaDe<TxApi>(txs.datos, ["transacciones", "txs"]);
  const estados = useMemo(() => [...new Set(lista.map((t) => t.estado).filter(Boolean))].sort(), [lista]);
  const filtrados = useMemo(() => {
    const b = q.trim().toLowerCase();
    return lista.filter(
      (t) =>
        (!estado || t.estado === estado) &&
        (!b || [t.folio, t.tipo, t.concepto].some((x) => (x || "").toLowerCase().includes(b))),
    );
  }, [lista, q, estado]);
  return (
    <Card>
      <Titulo icon={<ListFilter />} sub="Operaciones → movimientos del libro (últimos 100)">
        Movimientos
      </Titulo>
      <Aviso error={txs.error} />
      <div className="mb-2 grid gap-2 sm:grid-cols-[1fr_auto]">
        <input
          aria-label="Buscar movimiento"
          className={inputCls}
          placeholder="Buscar folio, tipo o concepto"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <select aria-label="Filtrar por estado" className={cn(inputCls, "bg-[#111a30]")} value={estado} onChange={(e) => setEstado(e.target.value)}>
          <option value="">Todos los estados</option>
          {estados.map((e) => (
            <option key={e} value={e}>
              {e}
            </option>
          ))}
        </select>
      </div>
      <ul className="flex max-h-[28rem] flex-col divide-y divide-border overflow-y-auto" data-testid="movimientos">
        {filtrados.map((t, i) => (
          <li key={t.id ?? t.folio ?? i} className="flex items-center justify-between gap-3 py-2">
            <div className="min-w-0">
              <p className="truncate text-sm">
                <span className="mr-1.5 rounded bg-[rgba(0,212,170,0.12)] px-1.5 py-0.5 text-[10px] font-semibold text-accent">{t.tipo}</span>
                {t.concepto || "—"}
              </p>
              <p className="truncate text-xs text-fg-subtle">
                {t.fecha ? fmtFecha(t.fecha) : "—"} · <EstadoTx estado={t.estado} />
              </p>
            </div>
            <div className="shrink-0 text-right">
              <p className="font-semibold tabular">{fmtMXN(aNumero(t.monto))}</p>
              <p className="font-mono text-[10px] text-accent">{t.folio}</p>
            </div>
          </li>
        ))}
        {!txs.error && filtrados.length === 0 ? <li className="py-3 text-sm text-fg-muted">Sin movimientos.</li> : null}
      </ul>
    </Card>
  );
}

/* ───────────── Payouts (historial, solo lectura) ───────────── */
function Payouts({ payouts }: { payouts: Parte<PayoutApi[]> }) {
  const lista = listaDe<PayoutApi>(payouts.datos, ["payouts", "ordenes"]);
  return (
    <Card>
      <Titulo icon={<Landmark />} sub="Historial de payouts multi-proveedor (solo lectura)">
        Payouts
      </Titulo>
      <Aviso error={payouts.error} />
      <ul className="flex flex-col divide-y divide-border">
        {lista.map((p, i) => (
          <li key={p.folio ?? i} className="flex items-center justify-between gap-3 py-2">
            <div className="min-w-0">
              <p className="font-mono text-xs text-accent">{p.folio}</p>
              <p className="truncate text-xs text-fg-subtle">
                {p.proveedor} · {p.clabe || "—"} · <EstadoTx estado={p.estado} />
              </p>
            </div>
            <p className="shrink-0 font-semibold tabular">{fmtMXN(aNumero(p.monto))}</p>
          </li>
        ))}
        {!payouts.error && lista.length === 0 ? <li className="py-3 text-sm text-fg-muted">Sin payouts registrados.</li> : null}
      </ul>
    </Card>
  );
}

/* ───────────── Comprobantes internos ───────────── */
const ETIQUETA_MODULO: Record<string, string> = {
  banxico: "Banxico (SIE)",
  pasarela: "Pasarela y conciliación",
  oxxo: "OXXO",
  recargas: "Recargas",
  spei_salida: "SPEI (registro)",
  conexiones: "Conexiones",
  tdc_lab: "Tarjetas",
  token_cvv: "Token digital",
  auditoria_casa: "Auditoría",
  cfdi_validar: "CFDI",
  afiliados: "Afiliados",
  comprobantes: "Comprobantes RMV",
};

function ServiciosCard({ mods }: { mods: Parte<ModulosApi> }) {
  const ir = () => {
    useBancaStore.getState().setTab("comprobantes");
    useNexusStore.getState().setView("banca");
  };
  const crudo = mods.datos as unknown;
  const activos = (
    Array.isArray(crudo)
      ? crudo
          .map((x) => (typeof x === "string" ? x : x && typeof x === "object" && "nombre" in (x as object) ? String((x as { nombre: unknown }).nombre) : ""))
          .filter(Boolean)
          .map((k) => ETIQUETA_MODULO[k] || k)
      : Object.entries(crudo && typeof crudo === "object" ? crudo : {})
          .filter(([, v]) => v)
          .map(([k]) => ETIQUETA_MODULO[k] || k)
  ).filter((n) => n !== "banxico_token");
  // El servicio de comprobantes existe en la API aunque /api/modulos aún no lo enumere.
  if (!activos.some((n) => /comprobante/i.test(n))) activos.push("Comprobantes RMV");
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <Titulo icon={<Plug />} sub="Módulos que responde tu API en este momento">
          Servicios de tu servidor
        </Titulo>
        <button type="button" onClick={ir} className="text-xs text-accent underline-offset-4 hover:underline">
          Consultar comprobantes RMV
        </button>
      </div>
      <Aviso error={mods.error} />
      {activos.length ? (
        <ul className="flex flex-wrap gap-1.5">
          {activos.map((n) => (
            <li key={n} className="rounded-full border border-border bg-white/[0.04] px-2.5 py-1 text-xs text-fg">
              {n}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-fg-muted">Aún no se pudieron leer los módulos.</p>
      )}
    </Card>
  );
}

function Comprobantes({ comps }: { comps: Parte<ComprobanteApi[]> }) {
  const lista = listaDe<ComprobanteApi>(comps.datos, ["comprobantes"]);
  const [clave, setClave] = useState("");
  const [verif, setVerif] = useState<ComprobanteVerificacion | null>(null);
  const [busy, setBusy] = useState(false);
  const ir = () => {
    useBancaStore.getState().setTab("comprobantes");
    useNexusStore.getState().setView("banca");
  };
  async function consultar(e: FormEvent) {
    e.preventDefault();
    const k = clave.trim();
    if (!k) return;
    setBusy(true);
    setVerif(null);
    try {
      setVerif(await api.verificarComprobante(k));
    } catch (err) {
      void popupAviso("No se pudo consultar", err instanceof Error ? err.message : String(err), "error");
    } finally {
      setBusy(false);
    }
  }
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <Titulo icon={<FileText />} sub="Emitidos por la API">
          Comprobantes RMV
        </Titulo>
        <button type="button" onClick={ir} className="text-xs text-accent underline-offset-4 hover:underline">
          Abrir sección completa
        </button>
      </div>
      <form onSubmit={(e) => void consultar(e)} className="mb-3 flex flex-wrap items-end gap-2">
        <div className="min-w-[12rem] flex-1">
          <label htmlFor="esc-cmp-clave" className="text-[10px] tracking-wide text-fg-subtle uppercase">
            Consultar por clave (rmv cep)
          </label>
          <input
            id="esc-cmp-clave"
            className={cn(inputCls, "font-mono")}
            value={clave}
            onChange={(e) => setClave(e.target.value)}
            spellCheck={false}
          />
        </div>
        <button type="submit" disabled={busy || !clave.trim()} className="flex h-11 items-center gap-1.5 rounded-lg border border-border px-3 text-sm hover:text-fg disabled:opacity-60">
          <FileSearch className="size-3.5" /> {busy ? "Consultando…" : "Consultar"}
        </button>
      </form>
      {verif ? (
        <p className="mb-3 text-sm" data-testid="escritorio-comprobante">
          Folio <span className="font-mono">{verif.folio}</span> · firma{" "}
          {verif.firma_emisor_valida ? "válida" : "no válida"} · {verif.banco_destino_segun_clabe || "—"} ·{" "}
          {verif.monto != null ? fmtMXN(aNumero(verif.monto)) : "—"}
        </p>
      ) : null}
      <Aviso error={comps.error} />
      <ul className="flex flex-col divide-y divide-border">
        {lista.map((c, i) => (
          <li key={c.folio ?? i} className="flex items-center justify-between gap-3 py-2">
            <div className="min-w-0">
              <p className="font-mono text-xs text-accent">{c.folio}</p>
              <p className="truncate text-xs text-fg-subtle">
                {c.titulo || "Comprobante RMV"} · {c.fecha} {c.hora} · {c.banco_destino} {c.clabe_destino} · {c.concepto}
              </p>
            </div>
            <p className="shrink-0 font-semibold tabular">{fmtMXN(aNumero(c.monto))}</p>
          </li>
        ))}
        {!comps.error && lista.length === 0 ? <li className="py-3 text-sm text-fg-muted">Sin comprobantes.</li> : null}
      </ul>
    </Card>
  );
}
