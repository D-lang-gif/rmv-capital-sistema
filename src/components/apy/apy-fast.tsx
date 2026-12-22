import { FormEvent, useEffect, useState } from "react";
import { Calculator, Zap } from "lucide-react";
import { calcularApy } from "@/lib/apy/calculo";
import { APY_TASA_BASE } from "@/lib/banca/datos";
import { Card, Titulo, inputCls } from "@/components/banca/ui";

const num = new Intl.NumberFormat("es-MX", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

export function ApyFastView() {
  const [monto, setMonto] = useState("10000");
  const [dias, setDias] = useState("365");
  const [res, setRes] = useState<ReturnType<typeof calcularApy> | null>(null);

  function calcular(m = monto, d = dias) {
    setRes(calcularApy(m, d));
  }
  function rapido() {
    setMonto("10000");
    setDias("365");
    calcular("10000", "365");
  }
  useEffect(() => {
    const id = window.setTimeout(() => calcular(), 300);
    return () => window.clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div className="mx-auto flex w-full max-w-xl flex-col gap-5">
      <header>
        <p className="text-[11px] font-medium tracking-[0.22em] text-fg-muted uppercase">Calculadora</p>
        <h1 className="mt-1 text-2xl font-extrabold tracking-tight sm:text-3xl">
          <span className="text-gradient">APY Fast</span>
        </h1>
        <p className="mt-2 text-sm text-fg-muted">
          Interés compuesto con la tasa base del portal ({APY_TASA_BASE} % anual). Es un cálculo, no un producto
          contratado ni un rendimiento acreditado.
        </p>
      </header>

      <Card data-testid="apy-card">
        <Titulo icon={<Zap />} sub="Tasa anual base del sistema">
          {APY_TASA_BASE}% APY
        </Titulo>
        <form
          onSubmit={(e: FormEvent) => {
            e.preventDefault();
            calcular();
          }}
          className="flex flex-col gap-4"
        >
          <label className="text-sm text-fg-muted" htmlFor="apy-monto">
            Monto
            <input
              id="apy-monto"
              type="number"
              inputMode="decimal"
              className={`${inputCls} mt-1.5 tabular`}
              value={monto}
              onChange={(e) => setMonto(e.target.value)}
            />
          </label>
          <label className="text-sm text-fg-muted" htmlFor="apy-dias">
            Días
            <input
              id="apy-dias"
              type="number"
              inputMode="numeric"
              className={`${inputCls} mt-1.5 tabular`}
              value={dias}
              onChange={(e) => setDias(e.target.value)}
            />
          </label>
          <div className="grid gap-2 sm:grid-cols-2">
            <button type="submit" className="btn-shimmer flex h-11 items-center justify-center gap-2 rounded-lg text-sm">
              <Calculator className="size-4" /> Calcular
            </button>
            <button
              type="button"
              onClick={rapido}
              className="flex h-11 items-center justify-center rounded-lg border border-border text-sm text-fg hover:bg-surface-2"
            >
              Ejemplo 10,000 · 365 días
            </button>
          </div>
        </form>
        {res ? (
          <dl className="mt-5 divide-y divide-border" data-testid="apy-resultado">
            <div className="flex justify-between py-2 text-sm">
              <dt className="text-fg-muted">APY</dt>
              <dd className="font-semibold tabular text-accent" data-testid="apy-apy">
                {num.format(res.apy)}%
              </dd>
            </div>
            <div className="flex justify-between py-2 text-sm">
              <dt className="text-fg-muted">Final</dt>
              <dd className="font-semibold tabular" data-testid="apy-final">
                ${num.format(res.final)}
              </dd>
            </div>
            <div className="flex justify-between py-2 text-sm">
              <dt className="text-fg-muted">Ganancia</dt>
              <dd className="font-semibold tabular" data-testid="apy-ganancia">
                ${num.format(res.ganancia)}
              </dd>
            </div>
          </dl>
        ) : null}
      </Card>
    </div>
  );
}
