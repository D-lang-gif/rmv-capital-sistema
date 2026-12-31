import { FormEvent, useEffect, useMemo, useState } from "react";
import {
  Activity,
  ArrowUpRight,
  KeyRound,
  Landmark,
  LogOut,
  ShieldCheck,
  UserRound,
  Wallet,
} from "lucide-react";
import { cambiarClavePropia } from "@/lib/acceso/sesion";
import { FIRMA_BANCA, LEMA_BANCO, NOMBRE_BANCO } from "@/lib/banca/datos";
import { popupAviso } from "@/lib/banca/popup";
import { aNumero, estadoInfo, listaDe, montoParaApi, nuevaLlaveIdempotencia } from "@/lib/banca/api";
import {
  MENSAJE_ORDEN,
  afiliadoApi,
  tokenAfiliado,
  type OperacionAfiliado,
  type StatusAfiliado,
  type TokenAfiliado,
} from "@/lib/banca/afiliado";
import { fmtFecha, fmtMXN } from "@/lib/banca/formato";
import { mensajeError, useUsuariosStore, type CuentaInterna } from "@/lib/banca/usuarios";
import { hashAfiliado, leerHashAfiliado, type AfiliadoTab } from "@/lib/rutas";
import { useNexusStore } from "@/lib/nexus/store";
import { BadgeSoberana, CLAVE_MINIMA, CuentaCard, EstadoNube, Frase, MovimientosInternos, Transferir } from "./usuarios";
import { revisarRfc } from "@/lib/banca/rfc";
import { BotonShimmer, Campo, Card, Titulo, inputCls } from "./ui";
import { ErrorTarjeta } from "@/components/nexus/error-pantalla";

const MENU: Array<{ id: AfiliadoTab; label: string; icon: typeof Landmark }> = [
  { id: "status", label: "Status", icon: Landmark },
  { id: "operaciones", label: "Operaciones", icon: Activity },
  { id: "transferir", label: "Transferir", icon: ArrowUpRight },
  { id: "envios", label: "Envíos", icon: ArrowUpRight },
  { id: "pagos", label: "Pagos", icon: Wallet },
  { id: "token", label: "Token digital", icon: KeyRound },
];

/**
 * Menú del usuario afiliado: Status, Operaciones, Envíos, Pagos y Token digital.
 * Solo ve lo suyo. El administrador sigue usando Banca completa.
 */
export function AfiliadoApp() {
  const uid = useNexusStore((s) => s.usuarioId);
  const logout = useNexusStore((s) => s.logout);
  const usuarios = useUsuariosStore((s) => s.usuarios);
  const cuentasTodas = useUsuariosStore((s) => s.cuentas);
  const uNube = useMemo(() => usuarios.find((x) => x.id === uid || x.usuario === uid), [usuarios, uid]);
  const cuentasNube = useMemo(
    () => cuentasTodas.filter((c) => c.usuarioId === uNube?.id),
    [cuentasTodas, uNube?.id],
  );
  const nube = useUsuariosStore((s) => s.nube);
  const conApi = !!tokenAfiliado();

  const [tab, setTab] = useState<AfiliadoTab>(() => leerHashAfiliado(typeof location !== "undefined" ? location.hash : "") ?? "status");
  const [status, setStatus] = useState<StatusAfiliado | null>(null);
  const [errorApi, setErrorApi] = useState<string | null>(null);
  const [cargando, setCargando] = useState(conApi);

  useEffect(() => {
    const aplicar = () => setTab(leerHashAfiliado(location.hash) ?? "status");
    aplicar();
    window.addEventListener("hashchange", aplicar);
    return () => window.removeEventListener("hashchange", aplicar);
  }, []);

  function ir(t: AfiliadoTab) {
    setTab(t);
    const destino = hashAfiliado(t);
    if (location.hash !== destino) {
      const url = `${location.pathname}${location.search}${destino}`;
      history.pushState(null, "", url);
    }
  }

  async function recargarStatus() {
    if (!conApi) return;
    setCargando(true);
    try {
      const s = await afiliadoApi.status();
      setStatus(s);
      setErrorApi(null);
      if (s.estado === "baja") logout();
    } catch (e) {
      setErrorApi(mensajeError(e));
    } finally {
      setCargando(false);
    }
  }

  useEffect(() => {
    void recargarStatus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conApi]);

  useEffect(() => {
    if (uNube?.baja) logout();
  }, [uNube?.baja, logout]);

  if (uNube?.baja) {
    return (
      <div className="nexus-grid nexus-vignette flex min-h-dvh flex-col items-center justify-center gap-4 px-4 text-center">
        <BadgeSoberana />
        <p className="text-sm text-fg-muted">Esta cuenta no tiene acceso.</p>
        <button type="button" onClick={logout} className="flex h-9 items-center gap-1.5 rounded-lg border border-border px-3 text-xs text-fg-muted hover:text-fg">
          <LogOut className="size-3.5" /> Salir
        </button>
      </div>
    );
  }


  const debeCambiar = conApi ? !!status?.debe_cambiar_clave : !!uNube?.debeCambiarClave;
  const nombre = status?.nombre || uNube?.nombre || uid || "Afiliado";
  const usuario = status?.usuario || uNube?.usuario || uid || "";
  const estado = status?.estado || (uNube ? (uNube.baja ? "baja" : "activa") : conApi ? (cargando ? "…" : "—") : "activa (nube)");

  if (conApi && !status && cargando) {
    return (
      <div className="nexus-grid nexus-vignette flex min-h-dvh flex-col items-center justify-center gap-4 px-4">
        <BadgeSoberana />
        <p className="text-sm text-fg-muted">Cargando tu cuenta…</p>
      </div>
    );
  }

  if (!conApi && !uNube) {
    return (
      <div className="nexus-grid nexus-vignette flex min-h-dvh flex-col items-center justify-center gap-4 px-4">
        <BadgeSoberana />
        {nube === "sin-conexion" ? <EstadoNube /> : <p className="text-sm text-fg-muted">Conectando…</p>}
        {errorApi ? <p className="text-sm text-danger">{errorApi}</p> : null}
        <button type="button" onClick={logout} className="flex h-9 items-center gap-1.5 rounded-lg border border-border px-3 text-xs text-fg-muted hover:text-fg">
          <LogOut className="size-3.5" /> Salir
        </button>
      </div>
    );
  }

  return (
    <div className="nexus-grid nexus-vignette min-h-dvh">
      <div className="h-px w-full bg-gradient-to-r from-[#00d4aa] to-[#00a3e0] opacity-70" />
      <div className="mx-auto flex w-full max-w-5xl flex-col gap-5 px-4 py-6" data-testid="afiliado">
        <header className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <BadgeSoberana />
            <h1 className="mt-2 text-2xl font-extrabold tracking-tight sm:text-3xl">
              <span className="text-gradient">{NOMBRE_BANCO}</span>
              <span className="text-fg-muted"> · {LEMA_BANCO}</span>
            </h1>
            <p className="mt-1 flex items-center gap-1.5 text-sm text-fg-muted">
              <UserRound className="size-4 text-accent" /> {nombre} · <span className="font-mono">@{usuario}</span>
            </p>
          </div>
          <button
            type="button"
            onClick={logout}
            className="flex h-9 items-center gap-1.5 rounded-lg border border-border px-3 text-xs text-fg-muted hover:border-[rgba(0,212,170,0.3)] hover:text-fg"
          >
            <LogOut className="size-3.5" /> Salir
          </button>
        </header>

        {debeCambiar ? (
          <div className="mx-auto w-full max-w-lg" data-testid="cambio-obligatorio">
            <Card className="mb-4 flex flex-col gap-1">
              <Titulo icon={<KeyRound />} sub="Antes de continuar, crea una contraseña nueva.">
                Cambio de contraseña requerido
              </Titulo>
              <Frase />
            </Card>
            <CambiarClaveAfiliado origen={conApi ? "api" : "nube"} onOk={() => void recargarStatus()} />
          </div>
        ) : (
          <>
            <nav className="flex flex-wrap gap-1.5" aria-label="Menú del afiliado">
              {MENU.map((v) => (
                <button
                  key={v.id}
                  type="button"
                  data-tab={v.id}
                  onClick={() => ir(v.id)}
                  className={
                    tab === v.id
                      ? "flex h-9 items-center gap-1.5 rounded-lg border border-[rgba(0,212,170,0.4)] bg-[rgba(0,212,170,0.12)] px-3 text-xs text-fg"
                      : "flex h-9 items-center gap-1.5 rounded-lg border border-border px-3 text-xs text-fg-muted hover:border-[rgba(0,212,170,0.3)] hover:text-fg"
                  }
                >
                  <v.icon className="size-3.5" /> {v.label}
                </button>
              ))}
            </nav>

            {tab === "status" && (
              <ErrorTarjeta nombre="Status">
                <StatusVista
                  estado={estado}
                  usuario={usuario}
                  nombre={nombre}
                  status={status}
                  cuentasNube={cuentasNube}
                  conApi={conApi}
                  errorApi={errorApi}
                />
              </ErrorTarjeta>
            )}
            {tab === "operaciones" && (
              <ErrorTarjeta nombre="Operaciones">
                <OperacionesVista conApi={conApi} />
              </ErrorTarjeta>
            )}
            {tab === "transferir" && (
              <ErrorTarjeta nombre="Transferir">
                {uNube && cuentasNube.length > 0 ? (
                  <Transferir soloDe={uNube.id} propia />
                ) : (
                  <Card>
                    <p className="text-sm text-fg-muted">Para transferir entre cuentas internas necesitas una cuenta interna RMV. El administrador puede emitirte una.</p>
                  </Card>
                )}
              </ErrorTarjeta>
            )}
            {tab === "envios" && (
              <ErrorTarjeta nombre="Envíos">
                <EnviosVista conApi={conApi} cuentas={listaDe(status?.cuentas, ["cuentas"])} onHecho={() => void recargarStatus()} />
              </ErrorTarjeta>
            )}
            {tab === "pagos" && (
              <ErrorTarjeta nombre="Pagos">
                <PagosVista conApi={conApi} cuentas={listaDe(status?.cuentas, ["cuentas"])} onHecho={() => void recargarStatus()} />
              </ErrorTarjeta>
            )}
            {tab === "token" && (
              <ErrorTarjeta nombre="Token digital">
                <TokenVista conApi={conApi} />
              </ErrorTarjeta>
            )}
          </>
        )}

        <footer className="mt-2 border-t border-border pt-4 text-center">
          <p className="text-xs font-medium tracking-[0.14em] text-fg-muted">{FIRMA_BANCA} · RMV Capital © 2026</p>
          <div className="mt-1">
            <Frase />
          </div>
        </footer>
      </div>
    </div>
  );
}

function AvisoServidor() {
  return (
    <Card>
      <Titulo icon={<ShieldCheck />} sub="Esta sección vive en el servidor (API MAESTRA).">
        Pendiente de afiliación en el servidor
      </Titulo>
      <p className="text-sm text-fg-muted">
        El administrador debe conectarse en Banca → Servidor y registrarte en Usuarios → Afiliados del servidor
        (mismo usuario y contraseña temporal). Después de eso, entra de nuevo para ver Envíos, Pagos y tu Token digital.
      </p>
    </Card>
  );
}

function StatusVista({
  estado,
  usuario,
  nombre,
  status,
  cuentasNube,
  conApi,
  errorApi,
}: {
  estado: string;
  usuario: string;
  nombre: string;
  status: StatusAfiliado | null;
  cuentasNube: CuentaInterna[];
  conApi: boolean;
  errorApi: string | null;
}) {
  const saldo = conApi ? aNumero(status?.saldo_libro) : cuentasNube.reduce((s, c) => s + (c.saldo || 0), 0);
  const cuentasApi = listaDe(status?.cuentas, ["cuentas"]);
  const activa = String(estado).toLowerCase() === "activa" || String(estado).includes("activa");
  return (
    <div className="flex flex-col gap-5">
      {errorApi ? <p className="text-sm text-danger">{errorApi}</p> : null}
      <div className="grid gap-4 sm:grid-cols-3">
        <Card>
          <p className="text-[10px] tracking-[0.16em] text-fg-subtle uppercase">Estado de afiliación</p>
          <p className={`mt-1 text-lg font-semibold ${activa ? "text-accent" : "text-fg"}`}>{estado}</p>
        </Card>
        <Card>
          <p className="text-[10px] tracking-[0.16em] text-fg-subtle uppercase">Saldo del libro</p>
          <p className="text-gradient mt-1 text-2xl font-bold tabular">{fmtMXN(saldo)}</p>
          <p className="mt-1 text-xs text-fg-muted">Registro interno; no es un saldo bancario en tránsito.</p>
        </Card>
        <Card>
          <p className="text-[10px] tracking-[0.16em] text-fg-subtle uppercase">Cuenta</p>
          <p className="mt-1 font-mono text-sm">@{usuario}</p>
          <p className="mt-0.5 text-sm text-fg-muted">{nombre}</p>
        </Card>
      </div>
      {conApi ? (
        cuentasApi.length === 0 ? (
          <Card>
            <p className="text-sm text-fg-muted">Aún no tienes cuentas en el libro. El administrador puede emitirte una.</p>
          </Card>
        ) : (
          <div className="grid gap-3">
            {cuentasApi.map((c, i) => (
              <Card key={c.numero ?? i}>
                <p className="text-[10px] tracking-[0.16em] text-fg-subtle uppercase">Cuenta del libro</p>
                <p className="mt-1 font-mono text-sm">{c.numero}</p>
                <p className="text-gradient mt-1 text-xl font-bold tabular">{fmtMXN(aNumero(c.saldo))}</p>
                <p className="mt-1 text-xs text-fg-muted">{c.moneda} · {c.activa ? "activa" : "inactiva"}</p>
              </Card>
            ))}
          </div>
        )
      ) : (
        <>
          <EstadoNube />
          {cuentasNube.length === 0 ? (
            <Card>
              <p className="text-sm text-fg-muted">Aún no tienes cuentas. El administrador puede emitirte una.</p>
            </Card>
          ) : (
            cuentasNube.map((c) => <CuentaCard key={c.id} c={c} bloqueado={false} />)
          )}
        </>
      )}
    </div>
  );
}

function filaFecha(o: OperacionAfiliado) {
  return o.fecha || o.creado || "";
}

function ListaOperaciones({ items }: { items: OperacionAfiliado[] }) {
  const filas = listaDe<OperacionAfiliado>(items, ["operaciones", "envios", "pagos"]);
  if (!filas.length) {
    return (
      <Card>
        <p className="text-sm text-fg-muted">No hay movimientos todavía.</p>
      </Card>
    );
  }
  return (
    <div className="flex flex-col gap-2">
      {filas.map((o, i) => {
        const est = estadoInfo(o.estado);
        return (
          <Card key={`${o.folio || i}-${filaFecha(o)}`} className="flex flex-col gap-1">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <p className="font-mono text-xs text-fg-muted">{o.folio}</p>
              <p className="text-gradient font-mono text-sm font-semibold tabular">{fmtMXN(aNumero(o.monto))}</p>
            </div>
            <p className="text-sm">{o.concepto || o.tipo || o.metodo || "Movimiento"}</p>
            <p className="text-xs text-fg-muted">
              {est.etiqueta}
              {filaFecha(o) ? ` · ${fmtFecha(filaFecha(o))}` : ""}
            </p>
            {o.rfc_destinatario || o.rfc ? <p className="text-xs text-fg-muted">RFC destinatario: <span className="font-mono">{o.rfc_destinatario || o.rfc}</span></p> : null}
          </Card>
        );
      })}
    </div>
  );
}

function OperacionesVista({ conApi }: { conApi: boolean }) {
  const [items, setItems] = useState<OperacionAfiliado[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (!conApi) return;
    let vivo = true;
    afiliadoApi
      .operaciones()
      .then((r) => {
        if (vivo) setItems(listaDe(r, ["operaciones"]));
      })
      .catch((e) => {
        if (vivo) setError(mensajeError(e));
      });
    return () => {
      vivo = false;
    };
  }, [conApi]);
  if (!conApi) {
    return (
      <div className="flex flex-col gap-5">
        <EstadoNube />
        <MovimientosInternos titulo="Mis movimientos" timbrar />
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-4">
      <Card>
        <Titulo icon={<Activity />} sub="Solo tu historial en el libro y las órdenes que registraste.">
          Operaciones
        </Titulo>
      </Card>
      {error ? <p className="text-sm text-danger">{error}</p> : null}
      {items ? <ListaOperaciones items={items} /> : <p className="text-sm text-fg-muted">Cargando…</p>}
    </div>
  );
}

/** Muestra solo lo que devolvió la API, sin texto nuestro. */
function avisoDelSistema(r: { status?: string; estado?: string; mensaje?: string; folio?: string }) {
  const valor = (x: unknown) => (x == null ? "" : String(x).trim());
  const tieneStatus = valor(r.status) !== "";
  const partes = (tieneStatus ? [r.status, r.estado, r.mensaje, r.folio] : [r.mensaje, r.folio])
    .map(valor)
    .filter((x, i, a) => x !== "" && a.indexOf(x) === i);
  return { titulo: partes[0] || "", texto: partes.slice(1).join("\n") };
}

function AvisoDinero() {
  return (
    <p className="rounded-lg border border-[rgba(0,212,170,0.3)] bg-[rgba(0,212,170,0.08)] px-3 py-2 text-sm text-fg">
      {MENSAJE_ORDEN}. Aquí solo queda el registro; la API no envía el dinero sola.
    </p>
  );
}

function EnviosVista({
  conApi,
  cuentas,
  onHecho,
}: {
  conApi: boolean;
  cuentas: StatusAfiliado["cuentas"];
  onHecho: () => void;
}) {
  const [lista, setLista] = useState<OperacionAfiliado[] | null>(null);
  const [clabe, setClabe] = useState("");
  const [monto, setMonto] = useState("");
  const [concepto, setConcepto] = useState("");
  const [beneficiario, setBeneficiario] = useState("");
  const [rfc, setRfc] = useState("");
  const [origen, setOrigen] = useState(cuentas[0]?.numero ?? "");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!origen && cuentas[0]) setOrigen(cuentas[0].numero);
  }, [cuentas, origen]);

  async function cargar() {
    const r = await afiliadoApi.envios();
    setLista(listaDe(r, ["envios"]));
  }
  useEffect(() => {
    if (!conApi) return;
    void cargar().catch((e) => popupAviso("No se pudieron cargar los envíos", mensajeError(e), "error"));
  }, [conApi]);

  if (!conApi) return <AvisoServidor />;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const m = montoParaApi(monto);
    const cl = clabe.replace(/\D/g, "");
    if (cl.length !== 18) return popupAviso("CLABE no válida", "Deben ser 18 dígitos.");
    if (!m) return popupAviso("Monto no válido", "Escribe un monto mayor a cero, con hasta 2 decimales.");
    const rv = revisarRfc(rfc);
    if (!rv.ok) return popupAviso("RFC del destinatario no válido", rv.motivo);
    setBusy(true);
    try {
      const r = await afiliadoApi.registrarEnvio(
        { clabe: cl, monto: m, concepto: concepto.trim() || "Envío SPEI", beneficiario: beneficiario.trim(), cuenta_origen: origen || undefined, rfc_destinatario: rv.rfc },
        nuevaLlaveIdempotencia(),
      );
      const aviso = avisoDelSistema(r);
      popupAviso(aviso.titulo, aviso.texto, "info");
      setClabe("");
      setMonto("");
      setConcepto("");
      setBeneficiario("");
      setRfc("");
      await cargar();
      onHecho();
    } catch (err) {
      popupAviso(err instanceof Error ? err.message : String(err), "", "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Card>
        <Titulo icon={<ArrowUpRight />} sub="Registra una orden SPEI saliente. No se ejecuta sola.">
          Nuevo envío
        </Titulo>
        <AvisoDinero />
        <form onSubmit={onSubmit} className="mt-4 flex flex-col gap-3" noValidate>
          {cuentas.length > 1 ? (
            <Campo label="Cuenta de origen (libro)" htmlFor="env-origen">
              <select id="env-origen" className={inputCls} value={origen} onChange={(e) => setOrigen(e.target.value)}>
                {cuentas.map((c) => (
                  <option key={c.numero} value={c.numero}>
                    {c.numero} · {fmtMXN(aNumero(c.saldo))}
                  </option>
                ))}
              </select>
            </Campo>
          ) : null}
          <Campo label="CLABE destino (18 dígitos)" htmlFor="env-clabe">
            <input id="env-clabe" inputMode="numeric" className={inputCls} value={clabe} onChange={(e) => setClabe(e.target.value.replace(/\D/g, "").slice(0, 18))} maxLength={18} />
          </Campo>
          <Campo label="Beneficiario" htmlFor="env-ben">
            <input id="env-ben" className={inputCls} value={beneficiario} onChange={(e) => setBeneficiario(e.target.value)} maxLength={200} />
          </Campo>
          <Campo label="RFC del destinatario" htmlFor="env-rfc" hint={rfc.trim() ? (revisarRfc(rfc).ok ? "✓ RFC válido" : (revisarRfc(rfc) as { ok: false; motivo: string }).motivo) : "Obligatorio · 12 o 13 caracteres"}>
            <input id="env-rfc" className={inputCls + " font-mono uppercase"} value={rfc} onChange={(e) => setRfc(e.target.value.toUpperCase().slice(0, 13))} maxLength={13} autoComplete="off" />
          </Campo>
          <Campo label="Monto (MXN)" htmlFor="env-monto">
            <input id="env-monto" inputMode="decimal" className={inputCls} value={monto} onChange={(e) => setMonto(e.target.value)} placeholder="0.00" />
          </Campo>
          <Campo label="Concepto" htmlFor="env-concepto">
            <input id="env-concepto" className={inputCls} value={concepto} onChange={(e) => setConcepto(e.target.value)} maxLength={200} />
          </Campo>
          <BotonShimmer type="submit" disabled={busy} className="self-start">
            <ArrowUpRight /> {busy ? "Registrando…" : "Registrar envío"}
          </BotonShimmer>
        </form>
      </Card>
      <div className="flex flex-col gap-3">
        <Card>
          <Titulo icon={<Activity />} sub="Solo tus órdenes.">
            Envíos registrados
          </Titulo>
        </Card>
        {lista ? <ListaOperaciones items={lista} /> : <p className="text-sm text-fg-muted">Cargando…</p>}
      </div>
    </div>
  );
}

function PagosVista({
  conApi,
  cuentas,
  onHecho,
}: {
  conApi: boolean;
  cuentas: StatusAfiliado["cuentas"];
  onHecho: () => void;
}) {
  const [lista, setLista] = useState<OperacionAfiliado[] | null>(null);
  const [destino, setDestino] = useState("");
  const [monto, setMonto] = useState("");
  const [concepto, setConcepto] = useState("");
  const [origen, setOrigen] = useState(cuentas[0]?.numero ?? "");
  const [rfc, setRfc] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!origen && cuentas[0]) setOrigen(cuentas[0].numero);
  }, [cuentas, origen]);

  async function cargar() {
    const r = await afiliadoApi.pagos();
    setLista(listaDe(r, ["pagos"]));
  }
  useEffect(() => {
    if (!conApi) return;
    void cargar().catch((e) => popupAviso("No se pudieron cargar los pagos", mensajeError(e), "error"));
  }, [conApi]);

  if (!conApi) return <AvisoServidor />;

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const m = montoParaApi(monto);
    if (!destino.trim()) return popupAviso("Falta el destino", "Escribe una referencia o cuenta de destino.");
    if (!m) return popupAviso("Monto no válido", "Escribe un monto mayor a cero, con hasta 2 decimales.");
    const rv = revisarRfc(rfc);
    if (!rv.ok) return popupAviso("RFC del destinatario no válido", rv.motivo);
    setBusy(true);
    try {
      const r = await afiliadoApi.registrarPago(
        { destino: destino.trim(), monto: m, concepto: concepto.trim() || "Pago", cuenta_origen: origen || undefined, rfc_destinatario: rv.rfc },
        nuevaLlaveIdempotencia(),
      );
      const aviso = avisoDelSistema(r);
      popupAviso(aviso.titulo, aviso.texto, "info");
      setDestino("");
      setMonto("");
      setConcepto("");
      setRfc("");
      await cargar();
      onHecho();
    } catch (err) {
      popupAviso(err instanceof Error ? err.message : String(err), "", "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Card>
        <Titulo icon={<Wallet />} sub="Registra un pago. No se ejecuta solo.">
          Nuevo pago
        </Titulo>
        <AvisoDinero />
        <form onSubmit={onSubmit} className="mt-4 flex flex-col gap-3" noValidate>
          {cuentas.length > 1 ? (
            <Campo label="Cuenta de origen (libro)" htmlFor="pg-origen">
              <select id="pg-origen" className={inputCls} value={origen} onChange={(e) => setOrigen(e.target.value)}>
                {cuentas.map((c) => (
                  <option key={c.numero} value={c.numero}>
                    {c.numero} · {fmtMXN(aNumero(c.saldo))}
                  </option>
                ))}
              </select>
            </Campo>
          ) : null}
          <Campo label="Destino o referencia" htmlFor="pg-dst">
            <input id="pg-dst" className={inputCls} value={destino} onChange={(e) => setDestino(e.target.value)} maxLength={40} />
          </Campo>
          <Campo label="RFC del destinatario" htmlFor="pg-rfc" hint={rfc.trim() ? (revisarRfc(rfc).ok ? "✓ RFC válido" : (revisarRfc(rfc) as { ok: false; motivo: string }).motivo) : "Obligatorio · 12 o 13 caracteres"}>
            <input id="pg-rfc" className={inputCls + " font-mono uppercase"} value={rfc} onChange={(e) => setRfc(e.target.value.toUpperCase().slice(0, 13))} maxLength={13} autoComplete="off" />
          </Campo>
          <Campo label="Monto (MXN)" htmlFor="pg-monto">
            <input id="pg-monto" inputMode="decimal" className={inputCls} value={monto} onChange={(e) => setMonto(e.target.value)} placeholder="0.00" />
          </Campo>
          <Campo label="Concepto" htmlFor="pg-concepto">
            <input id="pg-concepto" className={inputCls} value={concepto} onChange={(e) => setConcepto(e.target.value)} maxLength={200} />
          </Campo>
          <BotonShimmer type="submit" disabled={busy} className="self-start">
            <Wallet /> {busy ? "Registrando…" : "Registrar pago"}
          </BotonShimmer>
        </form>
      </Card>
      <div className="flex flex-col gap-3">
        <Card>
          <Titulo icon={<Activity />} sub="Solo tus pagos.">
            Pagos registrados
          </Titulo>
        </Card>
        {lista ? <ListaOperaciones items={lista} /> : <p className="text-sm text-fg-muted">Cargando…</p>}
      </div>
    </div>
  );
}

function TokenVista({ conApi }: { conApi: boolean }) {
  const [tok, setTok] = useState<TokenAfiliado | null>(null);
  const [restan, setRestan] = useState(0);
  const [otpauth, setOtpauth] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function cargar() {
    const t = await afiliadoApi.token();
    setTok(t);
    setRestan(t.restan ?? t.periodo ?? 30);
  }

  useEffect(() => {
    if (!conApi) return;
    let vivo = true;
    void cargar()
      .catch((e) => popupAviso("No se pudo leer el token", mensajeError(e), "error"))
      .then(() => {
        if (!vivo) return;
      });
    const id = window.setInterval(() => {
      setRestan((s) => {
        if (s <= 1) {
          void cargar().catch(() => {});
          return tok?.periodo ?? 30;
        }
        return s - 1;
      });
    }, 1000);
    return () => {
      vivo = false;
      window.clearInterval(id);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [conApi]);

  if (!conApi) return <AvisoServidor />;

  const periodo = tok?.periodo ?? 30;
  const pct = (restan / periodo) * 100;
  const r = 54;
  const circ = 2 * Math.PI * r;
  const codigo = tok?.codigo;

  async function activar(rotar = false) {
    setBusy(true);
    try {
      const t = await afiliadoApi.activarToken(rotar);
      setTok(t);
      setRestan(t.restan ?? t.periodo ?? 30);
      if (t.otpauth) setOtpauth(t.otpauth);
      popupAviso("Token digital activado", t.mensaje || "Guarda el código en tu app de autenticación. El secreto no se vuelve a mostrar.", "info");
    } catch (e) {
      popupAviso("No se pudo activar", mensajeError(e), "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <Card className="flex flex-col items-center text-center">
        <Titulo icon={<KeyRound />}>Token digital RMV Capital</Titulo>
        {tok?.activado ? (
          <>
            <div className="relative my-2 size-44">
              <svg viewBox="0 0 120 120" className="size-full -rotate-90">
                <circle cx="60" cy="60" r={r} fill="none" stroke="rgb(255 255 255 / 0.08)" strokeWidth="6" />
                <circle
                  cx="60"
                  cy="60"
                  r={r}
                  fill="none"
                  stroke="url(#rmv-af-grad)"
                  strokeWidth="6"
                  strokeLinecap="round"
                  strokeDasharray={circ}
                  strokeDashoffset={circ * (1 - pct / 100)}
                  style={{ transition: "stroke-dashoffset 1s linear" }}
                />
                <defs>
                  <linearGradient id="rmv-af-grad" x1="0" y1="0" x2="1" y2="1">
                    <stop offset="0%" stopColor="#00d4aa" />
                    <stop offset="100%" stopColor="#00a3e0" />
                  </linearGradient>
                </defs>
              </svg>
              <div className="absolute inset-0 flex flex-col items-center justify-center">
                <span className="text-3xl font-bold tabular" data-testid="token-segundos">
                  {restan}
                </span>
                <span className="text-[10px] tracking-[0.16em] text-fg-subtle uppercase">segundos</span>
              </div>
            </div>
            <p className="text-gradient font-mono text-5xl font-bold tracking-[0.18em] tabular" data-testid="token-codigo">
              {codigo ? `${codigo.slice(0, 3)} ${codigo.slice(3)}` : "··· ···"}
            </p>
            <p className="mt-3 text-sm text-fg-muted">El código cambia cada {periodo} segundos. Es solo tuyo.</p>
          </>
        ) : (
          <div className="my-6 flex flex-col items-center gap-3">
            <p className="text-sm text-fg-muted">Aún no tienes un token digital. Actívalo para obtener tu clave dinámica de 6 dígitos.</p>
            <BotonShimmer type="button" disabled={busy} onClick={() => void activar(false)}>
              <KeyRound /> {busy ? "Activando…" : "Activar token digital"}
            </BotonShimmer>
          </div>
        )}
      </Card>
      <Card>
        <Titulo icon={<ShieldCheck />} sub="Clave dinámica de tu afiliación, no de este dispositivo ajeno.">
          Detalles
        </Titulo>
        <dl className="grid gap-3">
          {[
            ["Algoritmo", tok?.algoritmo || "TOTP · HMAC-SHA1 · 6 dígitos"],
            ["Vigencia", `${periodo} segundos`],
            ["Estado", tok?.activado ? "Activo" : "Sin activar"],
          ].map(([k, v]) => (
            <div key={k} className="rounded-lg bg-white/[0.04] px-3 py-2">
              <dt className="text-[10px] tracking-[0.16em] text-fg-subtle uppercase">{k}</dt>
              <dd className="mt-0.5 text-sm">{v}</dd>
            </div>
          ))}
        </dl>
        {otpauth ? (
          <div className="mt-4 rounded-lg border border-border bg-white/[0.04] px-3 py-2">
            <p className="text-xs text-fg-muted">URI para tu app de autenticación (cópiala ahora; no se vuelve a mostrar el secreto):</p>
            <p className="mt-1 break-all font-mono text-[11px]">{otpauth}</p>
          </div>
        ) : null}
      </Card>
    </div>
  );
}

function CambiarClaveAfiliado({ origen, onOk }: { origen: "api" | "nube"; onOk?: () => void }) {
  const [actual, setActual] = useState("");
  const [nueva, setNueva] = useState("");
  const [repite, setRepite] = useState("");
  const [busy, setBusy] = useState(false);

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    if (nueva.length < CLAVE_MINIMA) return popupAviso("Contraseña muy corta", `Mínimo ${CLAVE_MINIMA} caracteres.`);
    if (nueva !== repite) return popupAviso("No coinciden", "Escribe la misma contraseña nueva dos veces.");
    setBusy(true);
    try {
      if (origen === "api") await afiliadoApi.cambiarClave(actual, nueva);
      else await cambiarClavePropia(actual, nueva);
      setActual("");
      setNueva("");
      setRepite("");
      popupAviso("Contraseña actualizada", "Usa la nueva contraseña la próxima vez que entres.", "info");
      onOk?.();
    } catch (err) {
      popupAviso("No se pudo cambiar", mensajeError(err), "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <Titulo icon={<KeyRound />} sub={origen === "api" ? "Se actualiza en el servidor" : "Se actualiza en tu acceso de nube"}>
        Cambiar contraseña
      </Titulo>
      <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
        <Campo label="Contraseña actual" htmlFor="af-cc-actual">
          <input id="af-cc-actual" type="password" autoComplete="current-password" className={inputCls} value={actual} onChange={(e) => setActual(e.target.value)} />
        </Campo>
        <Campo label="Nueva contraseña" htmlFor="af-cc-nueva">
          <input id="af-cc-nueva" type="password" autoComplete="new-password" className={inputCls} value={nueva} onChange={(e) => setNueva(e.target.value)} />
        </Campo>
        <Campo label="Repite la nueva contraseña" htmlFor="af-cc-repite">
          <input id="af-cc-repite" type="password" autoComplete="new-password" className={inputCls} value={repite} onChange={(e) => setRepite(e.target.value)} />
        </Campo>
        <BotonShimmer type="submit" disabled={busy} className="self-start">
          <KeyRound /> {busy ? "Guardando…" : "Actualizar"}
        </BotonShimmer>
      </form>
    </Card>
  );
}
