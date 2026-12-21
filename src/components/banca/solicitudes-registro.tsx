import { useCallback, useEffect, useState } from "react";
import { CheckCircle2, Eye, RefreshCw, XCircle } from "lucide-react";
import { fmtFecha } from "@/lib/banca/formato";
import {
  registroAdmin,
  urlRegistroApi,
  type CorreoPreparado,
  type NotificacionUsuario,
  type SolicitudDetalle,
  type SolicitudResumen,
} from "@/lib/banca/registro";
import { mensajeError, useUsuariosStore } from "@/lib/banca/usuarios";
import { cn } from "@/lib/utils";
import { BotonMini } from "./usuarios";
import { Card, inputCls } from "./ui";

/* Solicitudes de registro enviadas desde el portal público. Solo administrador. */

const COLOR: Record<string, string> = {
  PENDIENTE: "bg-[#e0b15c]/15 text-[#e0b15c]",
  ACEPTADA: "bg-[rgba(0,212,170,0.14)] text-accent",
  ANULADA: "bg-white/10 text-fg-muted",
};

export function SolicitudesRegistro() {
  const [lista, setLista] = useState<SolicitudResumen[]>([]);
  const [pendientes, setPendientes] = useState(0);
  const [avisos, setAvisos] = useState<{ id: number; mensaje: string; creado: string; leida: number }[]>([]);
  const [detalle, setDetalle] = useState<SolicitudDetalle | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [cargando, setCargando] = useState(false);

  const cargar = useCallback(async () => {
    setCargando(true);
    try {
      const r = await registroAdmin.listar();
      setLista(r.solicitudes);
      setPendientes(r.pendientes);
      setAvisos(r.notificaciones);
      setError(null);
    } catch (e) {
      setError(mensajeError(e));
    } finally {
      setCargando(false);
    }
  }, []);

  useEffect(() => {
    void cargar();
  }, [cargar]);

  async function abrir(folio: string) {
    try {
      setDetalle(await registroAdmin.ver(folio));
      setError(null);
      void cargar();
    } catch (e) {
      setError(mensajeError(e));
    }
  }

  return (
    <div className="flex flex-col gap-4" data-testid="solicitudes-registro">
      <Card className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <p className="text-sm font-semibold">Solicitudes de registro</p>
          <p className="text-xs text-fg-muted">
            Pendientes: <span data-testid="sol-pendientes">{pendientes}</span> · servidor {urlRegistroApi()}
          </p>
        </div>
        <BotonMini onClick={() => void cargar()} disabled={cargando}>
          <RefreshCw /> Actualizar
        </BotonMini>
      </Card>

      {error ? (
        <p className="rounded-lg border border-danger/40 px-3 py-2 text-sm text-danger" role="alert">
          {error}
        </p>
      ) : null}

      {detalle ? (
        <DetalleSolicitud
          d={detalle}
          onVolver={() => {
            setDetalle(null);
            void cargar();
          }}
          onCambio={(f) => abrir(f)}
        />
      ) : (
        <>
          <Card>
            {lista.length === 0 ? (
              <p className="rounded-xl border border-dashed border-border px-4 py-8 text-center text-sm text-fg-muted">Sin solicitudes.</p>
            ) : (
              <ul className="flex flex-col divide-y divide-border" data-testid="lista-solicitudes">
                {lista.map((s) => (
                  <li key={s.folio} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
                    <div className="min-w-0">
                      <p className="flex flex-wrap items-center gap-2 text-sm">
                        <span className={cn("rounded px-1.5 py-0.5 text-[10px] font-semibold tracking-wider", COLOR[s.estado])}>{s.estado}</span>
                        {s.prueba ? <span className="rounded bg-white/10 px-1.5 py-0.5 text-[10px] text-fg-muted">PRUEBA</span> : null}
                        <span className="font-mono text-xs">{s.folio}</span>
                        <span className="font-mono text-xs text-fg-muted">@{s.usuario}</span>
                      </p>
                      <p className="mt-0.5 text-xs text-fg-subtle">Recibida {fmtFecha(s.creado)}</p>
                    </div>
                    <BotonMini onClick={() => void abrir(s.folio)}>
                      <Eye /> Revisar
                    </BotonMini>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card>
            <p className="mb-2 text-xs font-semibold tracking-wider text-fg-muted uppercase">Notificaciones</p>
            {avisos.length === 0 ? (
              <p className="text-sm text-fg-muted">Sin notificaciones.</p>
            ) : (
              <ul className="flex flex-col gap-1 text-xs" data-testid="notificaciones-admin">
                {avisos.slice(0, 20).map((n) => (
                  <li key={n.id} className={cn(n.leida ? "text-fg-subtle" : "text-fg")}>
                    {fmtFecha(n.creado)} · {n.mensaje}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </>
      )}
    </div>
  );
}

function Fila({ k, v, mono }: { k: string; v: string; mono?: boolean }) {
  return (
    <div className="flex flex-wrap justify-between gap-2 border-b border-border/60 py-1.5 text-sm">
      <span className="text-fg-muted">{k}</span>
      <span className={cn("text-right break-all", mono && "font-mono text-xs")}>{v || "—"}</span>
    </div>
  );
}

function DetalleSolicitud({ d, onVolver, onCambio }: { d: SolicitudDetalle; onVolver: () => void; onCambio: (folio: string) => Promise<void> }) {
  const registrar = useUsuariosStore((s) => s.registrarUsuario);
  const [motivo, setMotivo] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [correo, setCorreo] = useState<CorreoPreparado | null>(d.correo_preparado ?? null);
  const [avisoUsuario, setAvisoUsuario] = useState<NotificacionUsuario | null>(d.notificacion_usuario ?? null);
  const pendiente = d.estado === "PENDIENTE";

  async function aceptar() {
    setBusy(true);
    setError(null);
    try {
      // 1) Datos para el alta (la contraseña viaja solo del servidor al navegador del administrador, por HTTPS).
      const alta = await registroAdmin.datosAlta(d.folio);
      // 2) Mismo camino que usa el administrador en Usuarios → Registro.
      let uid: string;
      try {
        const u = await registrar(
          { nombre: alta.nombre, correo: alta.correo, telefono: alta.telefono, tipo: "persona", usuario: alta.usuario },
          alta.password,
        );
        uid = u.id;
      } catch (e) {
        const uidPrevio = (e as { firebaseUid?: string }).firebaseUid;
        if (!uidPrevio) throw e;
        uid = uidPrevio; // quedó en la nube; falló solo el alta en el servidor
      }
      // 3) Marcar aceptada: timbrado interno RMV y notificación para el usuario.
      const r = await registroAdmin.aceptar(d.folio, uid);
      setAvisoUsuario(r.notificacion_usuario);
      await onCambio(d.folio);
    } catch (e) {
      setError(mensajeError(e));
    } finally {
      setBusy(false);
    }
  }

  async function anular() {
    if (motivo.trim().length < 3) return setError("Escribe el motivo de la anulación.");
    setBusy(true);
    setError(null);
    try {
      const r = await registroAdmin.anular(d.folio, motivo.trim());
      setCorreo(r.correo_preparado);
      await onCambio(d.folio);
    } catch (e) {
      setError(mensajeError(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex items-center gap-2 text-sm font-semibold">
          <span className={cn("rounded px-1.5 py-0.5 text-[10px] font-semibold tracking-wider", COLOR[d.estado])} data-testid="sol-estado">
            {d.estado}
          </span>
          {d.prueba ? <span className="rounded bg-white/10 px-1.5 py-0.5 text-[10px] text-fg-muted">PRUEBA</span> : null}
          <span className="font-mono">{d.folio}</span>
        </p>
        <BotonMini onClick={onVolver}>Volver a la lista</BotonMini>
      </div>
      <div data-testid="sol-detalle">
        <Fila k="Nombre completo" v={d.nombre} />
        <Fila k="Correo" v={d.correo} />
        <Fila k="CURP" v={d.curp} mono />
        <Fila k="Tarjeta" v={d.tarjeta_digitos ? d.tarjeta_digitos + " dígitos · termina en " + d.tarjeta_ultimos4 : "No dio tarjeta"} />
        <Fila k="Teléfono" v={d.telefono} />
        <Fila k="Usuario" v={"@" + d.usuario} mono />
        <Fila k="Términos y condiciones" v={d.terminos_aceptados ? "Aceptados · " + fmtFecha(d.terminos_fecha) : "No aceptados"} />
        <Fila k="Token" v={d.token + (d.token_valido ? " · válido" : " · NO coincide")} mono />
        <Fila k="Guardado" v={d.paquete} />
        <Fila k="Recibida" v={fmtFecha(d.creado)} />
        {d.motivo ? <Fila k="Motivo de anulación" v={d.motivo} /> : null}
      </div>

      {error ? (
        <p className="text-sm text-danger" role="alert">
          {error}
        </p>
      ) : null}

      {pendiente ? (
        <div className="flex flex-col gap-3">
          <button
            type="button"
            disabled={busy}
            onClick={() => void aceptar()}
            className="btn-shimmer flex h-11 items-center justify-center gap-2 rounded-lg text-sm disabled:opacity-50"
            data-testid="sol-aceptar"
          >
            <CheckCircle2 className="size-4" /> Aceptar
          </button>
          <div className="flex flex-col gap-2 sm:flex-row">
            <input
              aria-label="Motivo de anulación"
              className={inputCls}
              value={motivo}
              onChange={(e) => setMotivo(e.target.value)}
              placeholder="Motivo de anulación"
              maxLength={300}
              data-testid="sol-motivo"
            />
            <button
              type="button"
              disabled={busy}
              onClick={() => void anular()}
              className="flex h-11 shrink-0 items-center justify-center gap-2 rounded-lg border border-danger/50 px-4 text-sm text-danger hover:bg-danger/10 disabled:opacity-50"
              data-testid="sol-anular"
            >
              <XCircle className="size-4" /> Anular
            </button>
          </div>
        </div>
      ) : null}

      {correo ? (
        <div className="rounded-lg border border-border bg-white/[0.03] p-3 text-xs" data-testid="sol-correo">
          <p className="font-semibold">Correo preparado para el usuario (no enviado)</p>
          <p className="mt-1">Para: {correo.para}</p>
          <p>Asunto: {correo.asunto}</p>
          <pre className="mt-2 font-sans whitespace-pre-wrap text-fg-muted">{correo.cuerpo}</pre>
        </div>
      ) : null}

      {avisoUsuario ? (
        <div className="rounded-lg border border-accent/40 bg-[rgba(0,212,170,0.06)] p-3 text-xs" data-testid="sol-notificacion">
          <p className="font-semibold">Notificación para el usuario</p>
          <p className="mt-1">Para: {avisoUsuario.para}</p>
          <p>{avisoUsuario.mensaje}</p>
          <p className="mt-1 font-mono break-all">Timbrado: {avisoUsuario.folio_timbrado} · {avisoUsuario.timbrado}</p>
          <p className="font-mono break-all">Sello: {avisoUsuario.sello}</p>
        </div>
      ) : null}
    </Card>
  );
}
