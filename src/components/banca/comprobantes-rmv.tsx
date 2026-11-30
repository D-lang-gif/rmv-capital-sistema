import { FormEvent, useEffect, useState } from "react";
import { FileSearch, FileText, ShieldCheck } from "lucide-react";
import {
  aNumero,
  api,
  apiActiva,
  listaDe,
  tokenApi,
  type ComprobanteApi,
  type ComprobanteVerificacion,
  type VoucherApi,
} from "@/lib/banca/api";
import { fmtMXN } from "@/lib/banca/formato";
import { popupAviso } from "@/lib/banca/popup";
import { BotonShimmer, Campo, Card, Titulo, inputCls } from "./ui";
import { ErrorTarjeta } from "@/components/nexus/error-pantalla";

const AVISO =
  "Estos son comprobantes internos de RMV Capital, firmados por el sistema. No son un CEP oficial de Banxico ni un documento de gobierno.";

function mensaje(e: unknown) {
  return e instanceof Error ? e.message : String(e);
}

/**
 * Consulta y listado de comprobantes internos (equivalente a `rmv cep <CLAVE>`).
 * No emite transferencias ni mueve dinero.
 */
export function ComprobantesRmv() {
  const listo = apiActiva() && Boolean(tokenApi());
  const [clave, setClave] = useState("");
  const [folioV, setFolioV] = useState("");
  const [verif, setVerif] = useState<ComprobanteVerificacion | null>(null);
  const [voucher, setVoucher] = useState<VoucherApi | null>(null);
  const [lista, setLista] = useState<ComprobanteApi[]>([]);
  const [errorLista, setErrorLista] = useState<string | null>(null);
  const [busy, setBusy] = useState<"ver" | "vou" | null>(null);

  useEffect(() => {
    if (!listo) return;
    let vivo = true;
    void api
      .comprobantes(50)
      .then((r) => {
        if (vivo) {
          setLista(listaDe(r, ["comprobantes"]));
          setErrorLista(null);
        }
      })
      .catch((e) => {
        if (vivo) setErrorLista(mensaje(e));
      });
    return () => {
      vivo = false;
    };
  }, [listo]);

  async function consultar(e: FormEvent) {
    e.preventDefault();
    const k = clave.trim();
    if (!k) return popupAviso("Falta la clave", "Escribe la clave de rastreo o el folio interno.");
    setBusy("ver");
    setVerif(null);
    try {
      setVerif(await api.verificarComprobante(k));
    } catch (err) {
      void popupAviso("No se pudo consultar", mensaje(err), "error");
    } finally {
      setBusy(null);
    }
  }

  async function verVoucher(e: FormEvent) {
    e.preventDefault();
    const f = folioV.trim();
    if (!f) return popupAviso("Falta el folio", "Escribe el folio del voucher interno.");
    setBusy("vou");
    setVoucher(null);
    try {
      setVoucher(await api.voucher(f));
    } catch (err) {
      void popupAviso("No se pudo leer el voucher", mensaje(err), "error");
    } finally {
      setBusy(null);
    }
  }

  if (!listo) {
    return (
      <Card>
        <Titulo icon={<FileText />} sub="Conecta el servidor e inicia sesión de administrador para ver tus comprobantes.">
          Comprobantes internos RMV
        </Titulo>
        <p className="text-sm text-fg-muted">{AVISO}</p>
      </Card>
    );
  }

  return (
    <ErrorTarjeta nombre="Comprobantes internos RMV">
    <div className="flex flex-col gap-4" data-testid="comprobantes-rmv">
      <Card>
        <Titulo icon={<ShieldCheck />} sub={AVISO}>
          Comprobantes internos RMV
        </Titulo>
        <p className="text-sm text-fg-muted">
          Consulta por clave de rastreo (igual que el comando <span className="font-mono">rmv cep</span>) y el voucher
          firmado del libro interno. SPEI solo se registra y se concilia: aquí no se mueve dinero.
        </p>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <Titulo icon={<FileSearch />} sub="Ruta /api/comprobante/verificar/…">
            Consultar comprobante
          </Titulo>
          <form onSubmit={(e) => void consultar(e)} className="flex flex-col gap-3">
            <Campo label="Clave de rastreo o folio interno" htmlFor="cmp-clave">
              <input
                id="cmp-clave"
                className={inputCls + " font-mono"}
                value={clave}
                onChange={(e) => setClave(e.target.value)}
                autoCapitalize="characters"
                spellCheck={false}
              />
            </Campo>
            <BotonShimmer type="submit" disabled={busy === "ver"}>
              {busy === "ver" ? "Consultando…" : "Consultar"}
            </BotonShimmer>
          </form>
          {verif ? (
            <dl className="mt-4 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm" data-testid="comprobante-verificacion">
              <dt className="text-fg-muted">Folio</dt>
              <dd className="font-mono">{verif.folio}</dd>
              <dt className="text-fg-muted">Tipo</dt>
              <dd>Comprobante interno RMV{verif.formato === "historico" ? " (archivo histórico)" : ""}</dd>
              <dt className="text-fg-muted">Emisor</dt>
              <dd>{verif.emisor || "RMV Capital"}</dd>
              <dt className="text-fg-muted">Firma</dt>
              <dd>{verif.firma_emisor_valida ? "Válida" : "No válida o no comprobada"}</dd>
              <dt className="text-fg-muted">Destino</dt>
              <dd>{verif.banco_destino_segun_clabe || "—"}</dd>
              <dt className="text-fg-muted">Monto</dt>
              <dd className="tabular">{verif.monto != null ? fmtMXN(aNumero(verif.monto)) : "—"}</dd>
            </dl>
          ) : null}
        </Card>

        <Card>
          <Titulo icon={<FileText />} sub="Ruta /api/voucher/… · comprobante interno, no CEP de Banxico">
            Voucher interno
          </Titulo>
          <form onSubmit={(e) => void verVoucher(e)} className="flex flex-col gap-3">
            <Campo label="Folio del voucher" htmlFor="vou-folio">
              <input
                id="vou-folio"
                className={inputCls + " font-mono"}
                value={folioV}
                onChange={(e) => setFolioV(e.target.value)}
                spellCheck={false}
              />
            </Campo>
            <BotonShimmer type="submit" disabled={busy === "vou"}>
              {busy === "vou" ? "Leyendo…" : "Ver voucher"}
            </BotonShimmer>
          </form>
          {voucher ? (
            <div className="mt-4 flex flex-col gap-2 text-sm" data-testid="voucher-interno">
              <p>
                Folio <span className="font-mono">{voucher.folio}</span>
                {voucher.timestamp_utc ? ` · ${voucher.timestamp_utc}` : ""}
              </p>
              <p>
                Integridad del XML:{" "}
                <span className={voucher.integridad_ok ? "text-success" : "text-warning"}>
                  {voucher.integridad_ok ? "Coincide con la firma guardada" : "No coincide o no hay XML"}
                </span>
              </p>
              {voucher.firma_digital ? (
                <p className="truncate font-mono text-xs text-fg-subtle">Firma: {voucher.firma_digital}</p>
              ) : null}
              {voucher.voucher_xml_descifrado ? (
                <details className="rounded-lg bg-white/[0.04] px-3 py-2">
                  <summary className="cursor-pointer text-xs text-fg-muted">Ver XML interno (no es CEP oficial)</summary>
                  <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-all font-mono text-[11px] text-fg-muted">
                    {voucher.voucher_xml_descifrado}
                  </pre>
                </details>
              ) : null}
            </div>
          ) : null}
        </Card>
      </div>

      <Card>
        <Titulo icon={<FileText />} sub="Listado de /api/comprobante/listar (CLABE enmascarada)">
          Emitidos en el libro interno
        </Titulo>
        {errorLista ? <p className="text-sm text-danger">{errorLista}</p> : null}
        <ul className="flex flex-col divide-y divide-border">
          {lista.map((c, i) => (
            <li key={c.folio ?? i} className="flex items-center justify-between gap-3 py-2">
              <div className="min-w-0">
                <p className="font-mono text-xs text-accent">{c.folio}</p>
                <p className="truncate text-xs text-fg-subtle">
                  {c.titulo || "Comprobante interno RMV"} · {c.fecha} {c.hora} · {c.banco_destino} {c.clabe_destino} ·{" "}
                  {c.concepto}
                </p>
              </div>
              <p className="shrink-0 font-semibold tabular">{fmtMXN(aNumero(c.monto))}</p>
            </li>
          ))}
          {!errorLista && lista.length === 0 ? (
            <li className="py-3 text-sm text-fg-muted">Sin comprobantes internos por ahora.</li>
          ) : null}
        </ul>
      </Card>
    </div>
    </ErrorTarjeta>
  );
}
