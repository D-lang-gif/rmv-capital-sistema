import { FormEvent, useCallback, useEffect, useState } from "react";
import { ArrowUpRight, KeyRound, Landmark, LogIn, LogOut, Power, RefreshCw, Send, Server, Smartphone, Waypoints } from "lucide-react";
import {
  API_POR_DEFECTO,
  aNumero,
  api,
  apiActiva,
  estadoInfo,
  sondearSalud,
  type Sonda,
  guardarApiActiva,
  guardarToken,
  guardarUrlApi,
  montoParaApi,
  nuevaLlaveIdempotencia,
  tokenApi,
  listaDe,
  tokenRecordado,
  urlApi,
  type BanxicoResumen,
  type CuentaApi,
  type PasarelaOp,
  type PasarelaStats,
  type Salud,
  type SpeiOrden,
  type TxApi,
} from "@/lib/banca/api";
import { fmtFecha, fmtMXN } from "@/lib/banca/formato";
import { popupAviso, popupConfirmar, popupRegistrada } from "@/lib/banca/popup";
import { cn } from "@/lib/utils";
import { BotonShimmer, Campo, Card, Titulo, inputCls } from "./ui";

export function Servidor() {
  const [activa, setActiva] = useState<boolean>(() => apiActiva());
  if (!activa) {
    return (
      <ServidorApagado
        onActivar={() => {
          guardarApiActiva(true);
          setActiva(true);
        }}
      />
    );
  }
  return (
    <ServidorActivo
      onApagar={() => {
        api.salir();
        guardarApiActiva(false);
        setActiva(false);
      }}
    />
  );
}

/** Explicación cuando la conexión está apagada (estado por defecto, p. ej. en GitHub Pages). */
function textoSalud(s: Sonda | null): string {
  if (!s) return "Comprobando /api/health…";
  if (s.estado === "en_linea") return `Servidor Termux en línea${s.ms != null ? ` · ${s.ms} ms` : ""}`;
  if (s.estado === "apagado") return "Conexión apagada en este navegador";
  return "Servidor Termux apagado o sin respuesta";
}

function ServidorApagado({ onActivar }: { onActivar: () => void }) {
  const [url, setUrl] = useState(urlApi());
  const [sonda, setSonda] = useState<Sonda | null>(null);
  useEffect(() => {
    let vivo = true;
    void sondearSalud(8000, true).then((s) => {
      if (vivo) setSonda(s);
    });
    return () => {
      vivo = false;
    };
  }, []);
  return (
    <div className="flex flex-col gap-5">
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <Titulo icon={<Server />} sub="Banca Soberana · API MAESTRA (opcional)">
            Servidor
          </Titulo>
          <span data-testid="api-estado" className="flex items-center gap-2 rounded-full bg-white/5 px-3 py-1 text-xs font-medium text-fg-muted">
            {textoSalud(sonda)}
          </span>
        </div>
        <div className="flex flex-col gap-3 text-sm text-fg-muted" data-testid="api-explicacion">
          <p>
            La Banca de esta página funciona en <b className="text-fg">DEMO / SIN CONEXIÓN A API</b>: SPEI, pagos, recargas y
            solicitudes de tarjeta se guardan solo en este navegador (con su folio en «Movimientos»). El dinero no se mueve
            y SPEI_AUTO_EXECUTE permanece apagado.
          </p>
          <p className="flex gap-2">
            <Smartphone className="mt-0.5 size-4 shrink-0 text-accent" />
            <span>
              La <b className="text-fg">API MAESTRA</b> (Flask) corre en tu teléfono (Termux). La dirección por defecto es{" "}
              <code className="font-mono text-xs break-all">{API_POR_DEFECTO}</code>. Solo pega otra si usas un
              servidor distinto (se guarda en este navegador, no hace falta recompilar).
            </span>
          </p>
          <p>
            Si el servidor de Termux está encendido, deja esa dirección y pulsa «Conectar con mi servidor».
            Para que este panel conecte, la API debe permitir este origen en{" "}
            <code className="font-mono text-xs">RMV_CORS_ORIGINS</code>.
          </p>
        </div>
        <form
          className="mt-4 flex flex-col gap-2 sm:flex-row"
          onSubmit={(e) => {
            e.preventDefault();
            if (!guardarUrlApi(url)) {
              void popupAviso("Dirección no válida", "Usa una dirección https://… (por defecto el servidor de Termux).");
              return;
            }
            onActivar();
          }}
        >
          <input
            aria-label="Dirección del servidor"
            placeholder={API_POR_DEFECTO}
            className={cn(inputCls, "font-mono")}
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
          <BotonShimmer type="submit" className="shrink-0">
            <Power /> Conectar con mi servidor
          </BotonShimmer>
        </form>
        <button
          type="button"
          className="mt-2 text-left text-xs text-accent underline-offset-4 hover:underline"
          onClick={() => {
            guardarUrlApi(API_POR_DEFECTO);
            setUrl(API_POR_DEFECTO);
            setSonda(null);
            void sondearSalud(8000, true).then(setSonda);
          }}
        >
          Usar {API_POR_DEFECTO}
        </button>
        <p className="mt-2 text-xs text-fg-muted" data-testid="api-salud">
          {textoSalud(sonda)} · {urlApi()}
        </p>
      </Card>
    </div>
  );
}

function ServidorActivo({ onApagar }: { onApagar: () => void }) {
  const [url, setUrl] = useState(urlApi());
  const [salud, setSalud] = useState<Salud | null>(null);
  const [estado, setEstado] = useState<"probando" | "ok" | "local">("probando");
  const [sesion, setSesion] = useState<boolean>(() => Boolean(tokenApi()));
  const [cuentas, setCuentas] = useState<CuentaApi[]>([]);
  const [txs, setTxs] = useState<TxApi[]>([]);

  const probar = useCallback(async () => {
    setEstado("probando");
    try {
      setSalud(await api.salud());
      setEstado("ok");
    } catch {
      setSalud(null);
      setEstado("local");
    }
  }, []);

  const cargar = useCallback(async () => {
    try {
      const [c, t] = await Promise.all([api.cuentas(), api.transacciones()]);
      setCuentas(c);
      setTxs(t);
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      if (/token|expired|signature|401/i.test(msg)) {
        api.salir();
        setSesion(false);
      }
    }
  }, []);

  useEffect(() => {
    void probar();
  }, [probar]);

  useEffect(() => {
    if (estado === "ok" && sesion) void cargar();
  }, [estado, sesion, cargar]);

  return (
    <div className="flex flex-col gap-5">
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <Titulo icon={<Server />} sub="Banca Soberana · API MAESTRA (opcional)">
            Servidor
          </Titulo>
          <span
            data-testid="api-estado"
            className={cn(
              "flex items-center gap-2 rounded-full px-3 py-1 text-xs font-medium",
              estado === "ok" ? "bg-[rgba(34,197,94,0.12)] text-[#4ade80]" : "bg-white/5 text-fg-muted",
            )}
          >
            {estado === "ok" ? <span className="dot-online" /> : null}
            {estado === "ok" ? "Servidor Termux en línea" : estado === "probando" ? "Probando /api/health…" : "Servidor Termux apagado"}
          </span>
        </div>
        <form
          className="flex flex-col gap-2 sm:flex-row"
          onSubmit={(e) => {
            e.preventDefault();
            if (!guardarUrlApi(url)) {
              void popupAviso("Dirección no válida", "Usa una dirección https://… (por defecto el servidor de Termux).");
              return;
            }
            setUrl(urlApi());
            void probar();
          }}
        >
          <input
            aria-label="Dirección del servidor"
            placeholder={API_POR_DEFECTO}
            className={cn(inputCls, "font-mono")}
            value={url}
            onChange={(e) => setUrl(e.target.value)}
          />
          <button
            type="submit"
            className="flex h-11 shrink-0 items-center justify-center gap-2 rounded-lg border border-border px-4 text-sm hover:border-[rgba(0,212,170,0.3)]"
          >
            <RefreshCw className="size-4" /> Probar
          </button>
          <button
            type="button"
            onClick={onApagar}
            className="flex h-11 shrink-0 items-center justify-center gap-2 rounded-lg border border-border px-4 text-sm text-fg-muted hover:text-fg"
          >
            <Power className="size-4" /> Desconectar
          </button>
        </form>
        {salud ? (
          <dl className="mt-4 grid grid-cols-2 gap-2 sm:grid-cols-4">
            {[
              ["Estado", salud.status],
              ["Versión", salud.version || "—"],
              ["Hora del servidor", salud.timestamp ? fmtFecha(salud.timestamp) : "—"],
              ["Sesión", sesion ? (tokenRecordado() ? "Token recordado" : "Token en esta pestaña") : "Sin token"],
            ].map(([k, v]) => (
              <div key={k} className="rounded-lg bg-white/[0.04] px-3 py-2">
                <dt className="text-[10px] tracking-[0.16em] text-fg-subtle uppercase">{k}</dt>
                <dd className="mt-0.5 truncate font-mono text-sm">{v}</dd>
              </div>
            ))}
          </dl>
        ) : estado === "local" ? (
          <p className="mt-3 text-sm text-fg-muted">
            Servidor Termux apagado o sin respuesta en <span className="font-mono">{urlApi()}</span>. Revisa que la API
            esté encendida en Termux y que permita este origen
            (<span className="font-mono">RMV_CORS_ORIGINS</span>).
            Las demás pestañas siguen funcionando en modo local.
          </p>
        ) : null}
      </Card>

      {estado === "ok" && !sesion ? <LoginApi onOk={() => setSesion(true)} /> : null}

      {estado === "ok" && sesion ? (
        <>
          <div className="grid gap-5 lg:grid-cols-2">
            <Card>
              <div className="flex items-start justify-between gap-3">
                <Titulo sub={`${cuentas.length} en el servidor`}>Cuentas</Titulo>
                <button
                  type="button"
                  onClick={() => {
                    api.salir();
                    setSesion(false);
                  }}
                  className="flex h-9 items-center gap-1.5 rounded-lg border border-border px-3 text-xs text-fg-muted hover:text-fg"
                >
                  <LogOut className="size-3.5" /> Salir del servidor
                </button>
              </div>
              <ul className="flex flex-col divide-y divide-border" data-testid="api-cuentas">
                {cuentas.map((c) => (
                  <li key={c.id} className="flex items-center justify-between gap-3 py-2.5">
                    <div className="min-w-0">
                      <p className="font-mono text-sm">{c.numero}</p>
                      <p className="truncate text-xs text-fg-subtle">{c.titular}</p>
                    </div>
                    <p className="font-semibold tabular">{fmtMXN(aNumero(c.saldo))}</p>
                  </li>
                ))}
                {cuentas.length === 0 ? <li className="py-4 text-sm text-fg-muted">Sin cuentas.</li> : null}
              </ul>
            </Card>
            <TransferenciaApi cuentas={cuentas} onHecha={cargar} />
          </div>
          <SpeiSalida />
          <div className="grid gap-5 lg:grid-cols-2">
            <Banxico />
            <Pasarela />
          </div>
          <Card>
            <Titulo sub="Últimas 20">Transacciones del servidor</Titulo>
            <ul className="flex flex-col divide-y divide-border" data-testid="api-transacciones">
              {txs.map((t) => (
                <li key={t.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                  <div className="min-w-0">
                    <p className="text-sm">
                      <span className="mr-2 rounded bg-[rgba(0,212,170,0.12)] px-1.5 py-0.5 text-[10px] font-semibold text-accent">
                        {t.tipo}
                      </span>
                      {t.concepto || "—"}
                    </p>
                    <p className="text-xs text-fg-subtle">
                      {fmtFecha(t.fecha)} · <EstadoTx estado={t.estado} />
                    </p>
                  </div>
                  <div className="text-right">
                    <p className="font-semibold tabular">{fmtMXN(aNumero(t.monto))}</p>
                    <p className="font-mono text-[11px] text-accent">{t.folio}</p>
                  </div>
                </li>
              ))}
              {txs.length === 0 ? <li className="py-4 text-sm text-fg-muted">Sin transacciones.</li> : null}
            </ul>
          </Card>
        </>
      ) : null}
    </div>
  );
}

export function LoginApi({ onOk }: { onOk: () => void }) {
  const [token, setToken] = useState("");
  const [usuario, setUsuario] = useState("");
  const [password, setPassword] = useState("");
  const [recordar, setRecordar] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function conToken(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (token.trim().length < 24) return setError("El token debe tener al menos 24 caracteres (RMV_STATIC_AUTH_TOKEN).");
    guardarToken(token, recordar);
    try {
      await api.cuentas();
      setToken("");
      onOk();
    } catch (err) {
      guardarToken(null);
      setError(err instanceof Error ? err.message : "El servidor no aceptó el token.");
    }
  }
  async function conUsuario(e: FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      await api.entrar(usuario, password, recordar);
      setPassword("");
      onOk();
    } catch {
      setError("Usuario o contraseña del servidor incorrectos.");
    }
  }
  return (
    <Card>
      <Titulo icon={<KeyRound />} sub="Se guarda solo en este navegador; nunca en el código">
        Autorización del servidor
      </Titulo>
      <form onSubmit={conToken} className="grid gap-4 sm:grid-cols-[1fr_auto] sm:items-end" data-testid="api-token-form">
        <Campo label="Token del servidor (RMV_STATIC_AUTH_TOKEN)" htmlFor="api-token">
          <input
            id="api-token"
            type="password"
            className={cn(inputCls, "font-mono")}
            autoComplete="off"
            spellCheck={false}
            placeholder="Pega aquí tu token"
            value={token}
            onChange={(e) => setToken(e.target.value)}
          />
        </Campo>
        <BotonShimmer type="submit">
          <KeyRound /> Usar token
        </BotonShimmer>
      </form>
      <label className="mt-3 flex items-center gap-2 text-sm text-fg-muted">
        <input type="checkbox" checked={recordar} onChange={(e) => setRecordar(e.target.checked)} />
        Recordar en este navegador (si no, se borra al cerrar la pestaña)
      </label>
      <p className="mt-4 text-xs tracking-[0.16em] text-fg-subtle uppercase">o con usuario del servidor</p>
      <form onSubmit={conUsuario} className="mt-2 grid gap-4 sm:grid-cols-[1fr_1fr_auto] sm:items-end">
        <Campo label="Usuario" htmlFor="api-user">
          <input id="api-user" className={inputCls} autoComplete="off" value={usuario} onChange={(e) => setUsuario(e.target.value)} />
        </Campo>
        <Campo label="Contraseña" htmlFor="api-pass">
          <input
            id="api-pass"
            type="password"
            className={inputCls}
            autoComplete="off"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </Campo>
        <BotonShimmer type="submit">
          <LogIn /> Entrar
        </BotonShimmer>
      </form>
      {error ? (
        <p className="mt-3 text-sm text-danger" role="alert">
          {error}
        </p>
      ) : null}
    </Card>
  );
}

/** Etiqueta honesta del estado que reporta la API. */
export function EstadoTx({ estado }: { estado: string }) {
  const i = estadoInfo(estado);
  return (
    <span
      title={i.detalle}
      className={cn(
        "rounded px-1.5 py-0.5 text-[10px] font-semibold",
        i.tono === "ok" && "bg-[rgba(34,197,94,0.12)] text-[#4ade80]",
        i.tono === "pendiente" && "bg-[rgba(234,179,8,0.12)] text-[#facc15]",
        i.tono === "error" && "bg-[rgba(239,68,68,0.12)] text-[#f87171]",
        i.tono === "neutro" && "bg-white/5 text-fg-muted",
      )}
    >
      {i.etiqueta}
    </span>
  );
}

function TransferenciaApi({ cuentas, onHecha }: { cuentas: CuentaApi[]; onHecha: () => void }) {
  const [origen, setOrigen] = useState("");
  const [destino, setDestino] = useState("");
  const [monto, setMonto] = useState("");
  const [concepto, setConcepto] = useState("");
  // Una llave por operación: si se reintenta (doble clic, red lenta) el servidor no duplica.
  const [llave, setLlave] = useState(nuevaLlaveIdempotencia);

  useEffect(() => {
    if (!origen && cuentas[0]) setOrigen(cuentas[0].numero);
    if (!destino && cuentas[1]) setDestino(cuentas[1].numero);
  }, [cuentas, origen, destino]);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const m = montoParaApi(monto);
    if (!origen || !destino || origen === destino) return popupAviso("Cuentas no válidas", "Elige dos cuentas distintas.");
    if (!m) return popupAviso("Monto no válido", "Escribe un monto mayor a cero, con máximo 2 decimales.");
    const filas: Array<[string, string]> = [
      ["Origen", origen],
      ["Destino", destino],
      ["Monto", fmtMXN(aNumero(m))],
      ["Concepto", concepto || "—"],
    ];
    if (!(await popupConfirmar("¿Confirmar transferencia en el servidor?", filas))) return;
    try {
      const r = await api.transaccion({ origen, destino, monto: m, concepto }, llave);
      setMonto("");
      setConcepto("");
      setLlave(nuevaLlaveIdempotencia());
      onHecha();
      await popupRegistrada([...filas, ["Estado", estadoInfo(r.estado || "APLICADA").etiqueta]], r.folio);
    } catch (err) {
      await popupAviso("No se registró", err instanceof Error ? err.message : String(err), "error");
    }
  }

  const sel = cn(inputCls, "bg-[#111a30] font-mono");
  return (
    <Card>
      <Titulo icon={<Send />} sub="Entre cuentas (queda «Aplicada»)">
        Transferir
      </Titulo>
      <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
        <div className="grid gap-4 sm:grid-cols-2">
          <Campo label="Origen" htmlFor="api-origen">
            <select id="api-origen" className={sel} value={origen} onChange={(e) => setOrigen(e.target.value)}>
              {cuentas.map((c) => (
                <option key={c.id} value={c.numero}>
                  {c.numero}
                </option>
              ))}
            </select>
          </Campo>
          <Campo label="Destino" htmlFor="api-destino">
            <select id="api-destino" className={sel} value={destino} onChange={(e) => setDestino(e.target.value)}>
              {cuentas.map((c) => (
                <option key={c.id} value={c.numero}>
                  {c.numero}
                </option>
              ))}
            </select>
          </Campo>
        </div>
        <Campo label="Monto (MXN)" htmlFor="api-monto">
          <input
            id="api-monto"
            className={cn(inputCls, "tabular")}
            inputMode="decimal"
            placeholder="0.00"
            value={monto}
            onChange={(e) => setMonto(e.target.value.replace(/[^\d.,]/g, ""))}
          />
        </Campo>
        <Campo label="Concepto" htmlFor="api-concepto">
          <input id="api-concepto" className={inputCls} maxLength={40} value={concepto} onChange={(e) => setConcepto(e.target.value)} />
        </Campo>
        <BotonShimmer type="submit">
          <Send /> Transferir
        </BotonShimmer>
      </form>
    </Card>
  );
}

/* ───────────── SPEI de salida (módulo spei_outbound.py) ───────────── */
export function SpeiSalida({ pulso = 0, onCambio }: { pulso?: number; onCambio?: () => void } = {}) {
  const [ordenes, setOrdenes] = useState<SpeiOrden[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [clabe, setClabe] = useState("");
  const [beneficiario, setBeneficiario] = useState("");
  const [monto, setMonto] = useState("");
  const [concepto, setConcepto] = useState("");
  const [llaveOrden, setLlaveOrden] = useState(nuevaLlaveIdempotencia);
  const [folio, setFolio] = useState("");
  const [cep, setCep] = useState("");
  const [referencia, setReferencia] = useState("");
  const [llaveConc, setLlaveConc] = useState(nuevaLlaveIdempotencia);

  const cargar = useCallback(async () => {
    try {
      setOrdenes(listaDe(await api.speiOrdenes(), ["ordenes"]));
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, []);
  useEffect(() => {
    void cargar();
  }, [cargar, pulso]);

  async function crearOrden(e: FormEvent) {
    e.preventDefault();
    const m = montoParaApi(monto);
    const c = clabe.replace(/\D/g, "");
    if (c.length !== 18) return popupAviso("CLABE no válida", "La CLABE debe tener 18 dígitos.");
    if (!m) return popupAviso("Monto no válido", "Escribe un monto mayor a cero, con máximo 2 decimales.");
    const filas: Array<[string, string]> = [
      ["CLABE", c],
      ["Beneficiario", beneficiario || "—"],
      ["Monto", fmtMXN(aNumero(m))],
      ["Concepto", concepto || "—"],
    ];
    if (!(await popupConfirmar("¿Registrar orden SPEI? (queda pendiente, no se paga sola)", filas))) return;
    try {
      const r = await api.speiOrden({ clabe: c, monto: m, concepto, beneficiario }, llaveOrden);
      setLlaveOrden(nuevaLlaveIdempotencia());
      setMonto("");
      setFolio(r.folio);
      void cargar();
      onCambio?.();
      await popupRegistrada([...filas, ["Estado", estadoInfo(r.estado).etiqueta]], r.folio);
    } catch (err) {
      await popupAviso("No se registró", err instanceof Error ? err.message : String(err), "error");
    }
  }

  async function conciliar(e: FormEvent) {
    e.preventDefault();
    if (!folio.trim()) return popupAviso("Falta el folio", "Escribe el folio de la orden.");
    if (!cep.trim())
      return popupAviso("Falta el CEP", "Solo se concilia con el CEP real que emite el banco o proveedor tras el pago.");
    try {
      const r = await api.speiConciliar(
        { folio: folio.trim().toUpperCase(), cep: cep.trim(), referencia_bancaria: referencia.trim() || undefined },
        llaveConc,
      );
      setLlaveConc(nuevaLlaveIdempotencia());
      setCep("");
      setReferencia("");
      void cargar();
      onCambio?.();
      await popupAviso("Orden conciliada", `${r.folio_spei || folio} · ${estadoInfo(r.estado).etiqueta}`);
    } catch (err) {
      await popupAviso("No se concilió", err instanceof Error ? err.message : String(err), "error");
    }
  }

  return (
    <Card>
      <div className="flex items-start justify-between gap-3">
        <Titulo icon={<ArrowUpRight />} sub="Orden → pago en tu banca o proveedor → conciliar con CEP real">
          SPEI de salida
        </Titulo>
        <button
          type="button"
          onClick={() => void cargar()}
          aria-label="Actualizar órdenes"
          className="flex size-9 items-center justify-center rounded-lg border border-border text-fg-muted hover:text-fg"
        >
          <RefreshCw className="size-3.5" />
        </button>
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <form onSubmit={crearOrden} className="flex flex-col gap-3" noValidate>
          <Campo label="CLABE destino" htmlFor="spei-clabe">
            <input id="spei-clabe" className={cn(inputCls, "font-mono")} inputMode="numeric" maxLength={18} value={clabe}
              onChange={(e) => setClabe(e.target.value.replace(/\D/g, ""))} />
          </Campo>
          <Campo label="Beneficiario" htmlFor="spei-benef">
            <input id="spei-benef" className={inputCls} maxLength={120} value={beneficiario} onChange={(e) => setBeneficiario(e.target.value)} />
          </Campo>
          <div className="grid gap-3 sm:grid-cols-2">
            <Campo label="Monto (MXN)" htmlFor="spei-monto">
              <input id="spei-monto" className={cn(inputCls, "tabular")} inputMode="decimal" placeholder="0.00" value={monto}
                onChange={(e) => setMonto(e.target.value.replace(/[^\d.,]/g, ""))} />
            </Campo>
            <Campo label="Concepto" htmlFor="spei-concepto">
              <input id="spei-concepto" className={inputCls} maxLength={40} value={concepto} onChange={(e) => setConcepto(e.target.value)} />
            </Campo>
          </div>
          <BotonShimmer type="submit">
            <Send /> Registrar orden
          </BotonShimmer>
        </form>
        <form onSubmit={conciliar} className="flex flex-col gap-3" noValidate>
          <Campo label="Folio de la orden" htmlFor="spei-folio">
            <input id="spei-folio" className={cn(inputCls, "font-mono")} value={folio} onChange={(e) => setFolio(e.target.value)} />
          </Campo>
          <Campo label="CEP del banco o proveedor (obligatorio)" htmlFor="spei-cep">
            <input id="spei-cep" className={cn(inputCls, "font-mono")} value={cep} onChange={(e) => setCep(e.target.value)} />
          </Campo>
          <Campo label="Referencia bancaria (opcional)" htmlFor="spei-ref">
            <input id="spei-ref" className={cn(inputCls, "font-mono")} value={referencia} onChange={(e) => setReferencia(e.target.value)} />
          </Campo>
          <BotonShimmer type="submit">
            <RefreshCw /> Conciliar
          </BotonShimmer>
        </form>
      </div>
      {error ? <p className="mt-3 text-sm text-fg-muted">No disponible: {error}</p> : null}
      <ul className="mt-3 flex flex-col divide-y divide-border" data-testid="spei-ordenes">
        {ordenes.map((o, i) => (
          <li key={o.folio ?? i} className="flex items-center justify-between gap-3 py-2">
            <button type="button" className="min-w-0 text-left" onClick={() => setFolio(o.folio)}>
              <p className="font-mono text-xs text-accent">{o.folio}</p>
              <p className="truncate text-xs text-fg-subtle">
                {o.cuenta_destino || "—"} · <EstadoTx estado={o.estado} />
              </p>
            </button>
            <p className="font-semibold tabular">{fmtMXN(aNumero(o.monto))}</p>
          </li>
        ))}
        {!error && ordenes.length === 0 ? <li className="py-3 text-sm text-fg-muted">Sin órdenes SPEI.</li> : null}
      </ul>
    </Card>
  );
}

/* ───────────── Indicadores Banxico (módulo banxico.py) ───────────── */
function Banxico() {
  const [datos, setDatos] = useState<BanxicoResumen | null>(null);
  const [estado, setEstado] = useState<"cargando" | "ok" | "sin-token" | "error">("cargando");
  const [detalle, setDetalle] = useState("");

  const cargar = useCallback(async () => {
    setEstado("cargando");
    try {
      const m = await api.modulos().catch(() => null);
      if (m && (!m.banxico || !m.banxico_token)) {
        setEstado("sin-token");
        return;
      }
      setDatos(await api.banxico());
      setEstado("ok");
    } catch (e) {
      const msg = e instanceof Error ? e.message : String(e);
      setDetalle(msg);
      setEstado(/token/i.test(msg) || /HTTP 404/.test(msg) ? "sin-token" : "error");
    }
  }, []);

  useEffect(() => {
    void cargar();
  }, [cargar]);

  const filas = datos ? Object.entries(datos.indicadores) : [];
  return (
    <Card>
      <div className="flex items-start justify-between gap-3">
        <Titulo icon={<Landmark />} sub="Banxico SIE · fuente oficial">
          Indicadores Banxico
        </Titulo>
        <button
          type="button"
          onClick={() => void cargar()}
          aria-label="Actualizar indicadores"
          className="flex size-9 items-center justify-center rounded-lg border border-border text-fg-muted hover:text-fg"
        >
          <RefreshCw className="size-3.5" />
        </button>
      </div>
      {estado === "cargando" ? <p className="text-sm text-fg-muted">Consultando…</p> : null}
      {estado === "sin-token" ? (
        <div className="rounded-xl bg-white/[0.04] px-4 py-3 text-sm" data-testid="banxico-sin-token">
          <p className="font-medium">Configura tu token de Banxico</p>
          <p className="mt-1 text-fg-muted">
            Obtén un token gratuito en{" "}
            <a
              className="text-accent underline-offset-4 hover:underline"
              href="https://www.banxico.org.mx/SieAPIRest/service/v1/token"
              target="_blank"
              rel="noreferrer"
            >
              banxico.org.mx
            </a>{" "}
            y arranca el servidor con la variable <code className="font-mono text-xs">BANXICO_TOKEN</code>.
          </p>
        </div>
      ) : null}
      {estado === "error" ? <p className="text-sm text-fg-muted">No disponible: {detalle}</p> : null}
      {estado === "ok" ? (
        filas.length ? (
          <ul className="flex flex-col divide-y divide-border">
            {filas.map(([k, v]) => (
              <li key={k} className="flex items-center justify-between gap-3 py-2">
                <span className="min-w-0 text-sm text-fg-muted">{k}</span>
                <span className="text-right">
                  <span className="block font-mono text-sm tabular">{String(v.valor)}</span>
                  <span className="text-[11px] text-fg-subtle">{v.fecha}</span>
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-fg-muted">Sin datos publicados en los últimos días.</p>
        )
      ) : null}
    </Card>
  );
}

/* ───────────── Pasarela (módulo pasarela.py) ───────────── */
function Pasarela() {
  const [stats, setStats] = useState<PasarelaStats | null>(null);
  const [ops, setOps] = useState<PasarelaOp[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let vivo = true;
    api
      .modulos()
      .catch(() => ({ pasarela: true }))
      .then((m) => {
        if (!m.pasarela) throw new Error("módulo pasarela.py no cargado");
        return Promise.all([api.pasarelaStats(), api.pasarelaOperaciones()]);
      })
      .then(([s, o]) => {
        if (!vivo) return;
        setStats(s);
        setOps(o);
      })
      .catch((e) => vivo && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      vivo = false;
    };
  }, []);

  return (
    <Card>
      <Titulo icon={<Waypoints />} sub="Operaciones y conciliación">
        Pasarela
      </Titulo>
      {error ? <p className="text-sm text-fg-muted">No disponible: {error}</p> : null}
      {stats ? (
        <dl className="grid grid-cols-2 gap-2 sm:grid-cols-4" data-testid="pasarela-stats">
          {[
            ["Total", String(stats.total)],
            ["Pendientes", String(stats.pendientes)],
            ["Conciliadas", String(stats.conciliados)],
            ["Monto", fmtMXN(aNumero(stats.monto_total))],
          ].map(([k, v]) => (
            <div key={k} className="rounded-lg bg-white/[0.04] px-3 py-2">
              <dt className="text-[10px] tracking-[0.16em] text-fg-subtle uppercase">{k}</dt>
              <dd className="mt-0.5 truncate font-mono text-sm tabular">{v}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      <ul className="mt-3 flex flex-col divide-y divide-border">
        {ops.map((o) => (
          <li key={o.id} className="flex items-center justify-between gap-3 py-2">
            <div className="min-w-0">
              <p className="font-mono text-xs text-accent">{o.folio}</p>
              <p className="truncate text-xs text-fg-subtle">
                {o.concepto || o.metodo || "—"} · <EstadoTx estado={o.estado} />
              </p>
            </div>
            <p className="font-semibold tabular">{fmtMXN(aNumero(o.monto))}</p>
          </li>
        ))}
        {stats && ops.length === 0 ? <li className="py-3 text-sm text-fg-muted">Sin operaciones.</li> : null}
      </ul>
    </Card>
  );
}
