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
          Comprobantes RMV
        </Titulo>
      </Card>
    );
  }

  return (
    <ErrorTarjeta nombre="Comprobantes RMV">
    <div className="flex flex-col gap-4" data-testid="comprobantes-rmv">
      <Card>
        <Titulo icon={<ShieldCheck />}>
          Comprobantes RMV
        </Titulo>
        <p className="text-sm text-fg-muted">
          Consulta por clave de rastreo, igual que el comando <span className="font-mono">rmv cep</span>.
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
              <dd>Comprobante RMV{verif.formato === "historico" ? " (archivo histórico)" : ""}</dd>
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
          <Titulo icon={<FileText />} sub="Ruta /api/voucher/… · integridad ElementTree, solo lectura">
            Voucher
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
                  {voucher.resultado || (voucher.integridad_ok ? "INTEGRIDAD VERIFICADA" : "No coincide o no hay XML")}
                </span>
              </p>
              <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-xs" data-testid="voucher-integridad">
                <dt className="text-fg-muted">Hash almacenado</dt>
                <dd className="break-all font-mono">{voucher.sha256_xml_almacenado || "—"}</dd>
                <dt className="text-fg-muted">SHA-256 bytes crudos</dt>
                <dd className="break-all font-mono">
                  {voucher.sha256_xml_bytes_crudos || "—"}
                  {voucher.bytes_crudos_coinciden != null
                    ? voucher.bytes_crudos_coinciden
                      ? " · coincide"
                      : " · no coincide"
                    : ""}
                </dd>
                <dt className="text-fg-muted">SHA-256 ElementTree</dt>
                <dd className="break-all font-mono">
                  {voucher.sha256_xml_elementtree || voucher.sha256_xml_recalculado || "—"}
                  {voucher.elementtree_coincide != null
                    ? voucher.elementtree_coincide
                      ? " · coincide"
                      : " · no coincide"
                    : voucher.sha256_xml_recalculado && voucher.sha256_xml_almacenado
                      ? voucher.sha256_xml_recalculado === voucher.sha256_xml_almacenado
                        ? " · coincide"
                        : " · no coincide"
                      : ""}
                </dd>
                <dt className="text-fg-muted">Parseo ElementTree</dt>
                <dd>
                  {voucher.xml_parseado_elementtree == null
                    ? "—"
                    : voucher.xml_parseado_elementtree
                      ? "válido"
                      : "no parseable"}
                </dd>
                <dt className="text-fg-muted">Coincide</dt>
                <dd>{voucher.integridad_ok ? "sí" : "no"}</dd>
              </dl>
              {voucher.verificado && voucher.verificado.length > 0 ? (
                <p className="text-xs text-fg-muted">Verificado: {voucher.verificado.join("; ")}</p>
              ) : null}
              {voucher.no_verificado && voucher.no_verificado.length > 0 ? (
                <p className="text-xs text-fg-muted">Esta comprobación no cubre: {voucher.no_verificado.join("; ")}</p>
              ) : null}
              {voucher.error ? <p className="text-xs text-warning">{voucher.error}</p> : null}
              {voucher.firma_digital ? (
                <p className="truncate font-mono text-xs text-fg-subtle">Firma: {voucher.firma_digital}</p>
              ) : null}
              {voucher.voucher_xml_descifrado ? (
                <details className="rounded-lg bg-white/[0.04] px-3 py-2">
                  <summary className="cursor-pointer text-xs text-fg-muted">Ver XML</summary>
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
          Emitidos
        </Titulo>
        {errorLista ? <p className="text-sm text-danger">{errorLista}</p> : null}
        <ul className="flex flex-col divide-y divide-border">
          {lista.map((c, i) => (
            <li key={c.folio ?? i} className="flex items-center justify-between gap-3 py-2">
              <div className="min-w-0">
                <p className="font-mono text-xs text-accent">{c.folio}</p>
                <p className="truncate text-xs text-fg-subtle">
                  {c.titulo || "Comprobante RMV"} · {c.fecha} {c.hora} · {c.banco_destino} {c.clabe_destino} ·{" "}
                  {c.concepto}
                </p>
              </div>
              <p className="shrink-0 font-semibold tabular">{fmtMXN(aNumero(c.monto))}</p>
            </li>
          ))}
          {!errorLista && lista.length === 0 ? (
            <li className="py-3 text-sm text-fg-muted">Sin comprobantes por ahora.</li>
          ) : null}
        </ul>
      </Card>
    </div>
    </ErrorTarjeta>
  );
}
