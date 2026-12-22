import { describe, expect, it } from "vitest";
import { ETIQUETA_CONECTADO, ETIQUETA_SIN_API, SPEI_AUTO_EXECUTE } from "./modo";
import { API_POR_DEFECTO, URL_API_TERMUX } from "./api";
import { leerHash, hashDe } from "@/lib/rutas";
import { clabeValida } from "@/lib/banca/formato";
import { calcularApy } from "@/lib/apy/calculo";

describe("honestidad operativa", () => {
  it("mantiene SPEI_AUTO_EXECUTE desactivado", () => {
    expect(SPEI_AUTO_EXECUTE).toBe(false);
  });

  it("marca el modo sin API con un indicador técnico neutral", () => {
    expect(ETIQUETA_SIN_API).toBe("Modo local · Sin conexión a API");
    expect(ETIQUETA_CONECTADO).toBe("Conectado al servidor");
    expect(ETIQUETA_SIN_API).not.toMatch(/DEMO/i);
  });

  it("usa el servidor de Termux como API por defecto", () => {
    expect(URL_API_TERMUX).toBe("https://apibanco.rmvcapital.mx");
    expect(API_POR_DEFECTO).toBe("https://apibanco.rmvcapital.mx");
  });
});

describe("rutas hash", () => {
  it("lee escritorio, banca y certificados", () => {
    expect(leerHash("#/escritorio")).toEqual({ view: "escritorio", tab: undefined });
    expect(leerHash("#/banca/certificados")).toEqual({ view: "banca", tab: "certificados" });
    expect(leerHash("#/banca/servidor")).toEqual({ view: "banca", tab: "servidor" });
    expect(hashDe("banca", "spei")).toBe("#/banca/spei");
  });
});

describe("CLABE y APY", () => {
  it("rechaza una CLABE con dígito verificador incorrecto", () => {
    expect(clabeValida("012345678901234567")).toBe(false);
    expect(clabeValida("123")).toBe(false);
  });

  it("calcula APY Fast de 10,000 a 365 días", () => {
    const r = calcularApy(10000, 365);
    expect(r.apy).toBeGreaterThan(20);
    expect(r.final).toBeGreaterThan(12000);
  });
});
