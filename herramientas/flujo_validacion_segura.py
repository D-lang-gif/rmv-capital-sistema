#!/usr/bin/env python3
"""
RMV Capital - descubrimiento y validacion segura del flujo.
Solo inspecciona el repositorio y, con --ejecutar, ejecuta el build local.
Nunca envia SPEI, acredita APY, timbra CFDI ni modifica saldos.
Python 3.9+
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple

TEXT_EXTS = {".py", ".ts", ".tsx", ".js", ".jsx", ".json", ".md", ".yml", ".yaml", ".toml"}
SKIP_DIRS = {".git", "node_modules", "dist", "build", ".venv", "venv", "__pycache__"}
SECRET_NAME = re.compile(r"(PRIVATE_KEY|SECRET|PASSWORD|TOKEN|API_KEY|CSD)", re.I)


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="ignore")
    except (OSError, UnicodeError):
        return ""


def walk_files(root: Path):
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            p = Path(base) / name
            if p.suffix.lower() in TEXT_EXTS and p.is_file():
                yield p


def find_files(files: List[Path], terms: Tuple[str, ...]) -> List[Path]:
    out = []
    for p in files:
        low = str(p).lower()
        if any(t in low for t in terms):
            out.append(p)
    return out


def contains_any(text: str, patterns: Tuple[str, ...]) -> bool:
    return any(re.search(p, text, re.I | re.M) for p in patterns)


def check(label: str, ok: bool, detail: str, severity: str = "WARN") -> Dict[str, str]:
    return {"control": label, "status": "PASS" if ok else severity, "detail": detail}


def main() -> int:
    parser = argparse.ArgumentParser(description="Valida el flujo RMV sin ejecutar operaciones financieras.")
    parser.add_argument("--ejecutar", action="store_true",
                        help="ejecuta tambien el build local; no envia ni liquida operaciones")
    parser.add_argument("--raiz", default=".", help="ruta del repositorio (por defecto: carpeta actual)")
    parser.add_argument("--salida", default="reporte_validacion_rmv.json", help="archivo de reporte")
    args = parser.parse_args()

    root = Path(args.raiz).expanduser().resolve()
    if not root.is_dir():
        print("ERROR: la ruta indicada no es una carpeta.", file=sys.stderr)
        return 2

    files = list(walk_files(root))
    all_text = {p: read_text(p) for p in files}
    joined = "\n".join(all_text.values())
    results: List[Dict[str, str]] = []

    package = root / "package.json"
    pkg = {}
    if package.exists():
        try:
            pkg = json.loads(read_text(package))
        except json.JSONDecodeError:
            pass
    deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
    results.append(check("Repositorio", bool(files), f"{len(files)} archivos de texto inspeccionados.", "FAIL"))
    results.append(check("Firebase SDK", "firebase" in deps,
                         "Dependencia firebase declarada." if "firebase" in deps else "No se encontro firebase en package.json.", "FAIL"))

    stp_files = find_files(files, ("stp", "spei"))
    stp_text = "\n".join(all_text[p] for p in stp_files)
    stp_auth = contains_any(stp_text, (r"verify_id_token", r"verifyIdToken", r"firebase_admin", r"Authorization.*Bearer"))
    stp_role = contains_any(stp_text, (r"role.{0,20}admin", r"rol.{0,20}admin", r"custom_claims", r"claims"))
    stp_decimal = contains_any(stp_text, (r"Decimal\s*\(", r"decimal\.Decimal"))
    stp_idempotency = contains_any(stp_text, (r"idempot", r"Idempotency-Key"))
    results.append(check("STP/SPEI: autenticacion", stp_auth,
                         "Se detecto validacion de token; revisar UID/issuer/audience en el codigo." if stp_auth else "No se detecto validacion clara de token en los modulos STP/SPEI.", "BLOCK"))
    results.append(check("STP/SPEI: autorizacion soberana", stp_role,
                         "Hay indicios de control de rol/claims; requiere revision manual." if stp_role else "No se detecto control explicito de rol administrativo.", "BLOCK"))
    results.append(check("STP/SPEI: precision monetaria", stp_decimal,
                         "Se detecto Decimal." if stp_decimal else "No se detecto Decimal; evitar float para importes.", "BLOCK"))
    results.append(check("STP/SPEI: idempotencia", stp_idempotency,
                         "Se detecto una clave/mecanismo de idempotencia." if stp_idempotency else "No se detecto proteccion clara contra reenvios duplicados.", "BLOCK"))

    apy_files = find_files(files, ("apy", "rendimiento", "interes", "interés"))
    apy_text = "\n".join(all_text[p] for p in apy_files)
    if not apy_text:
        apy_text = "\n".join(v for p, v in all_text.items() if re.search(r"APY|TASA_BASE|rendimiento", v, re.I))
    apy_rate = re.search(r"(?:APY_TASA_BASE|APY_RATE|TASA_APY)\s*[:=]\s*([0-9]+(?:\.[0-9]+)?)", apy_text, re.I)
    apy_ledger = contains_any(apy_text, (r"libro.?mayor", r"ledger", r"asiento", r"journal", r"deveng"))
    apy_source = contains_any(apy_text, (r"fuente.?rendimiento", r"yield.?source", r"contrato.?rendimiento", r"provider.?yield"))
    results.append(check("APY: configuracion localizada", bool(apy_files or apy_rate),
                         f"Tasa configurada detectada: {apy_rate.group(1)}%." if apy_rate else "No se identifico una tasa APY declarada.", "WARN"))
    results.append(check("APY: libro contable", apy_ledger,
                         "Se detectaron indicios de libro/asientos; verificar trazabilidad." if apy_ledger else "No se detecto un libro de devengo verificable.", "BLOCK"))
    results.append(check("APY: fuente real de rendimiento", apy_source,
                         "Se detecto referencia a fuente/contrato; requiere evidencia externa." if apy_source else "Una tasa fija por si sola no acredita rendimiento real.", "BLOCK"))

    cfdi_files = find_files(files, ("cfdi", "factura", "timbr"))
    cfdi_text = "\n".join(all_text[p] for p in cfdi_files)
    pac = contains_any(cfdi_text, (r"\bPAC\b", r"proveedor.{0,20}certificacion", r"timbrado.{0,30}api", r"stamp.{0,20}provider"))
    uuid = contains_any(cfdi_text, (r"TimbreFiscalDigital", r"UUID", r"uuid"))
    results.append(check("CFDI: integracion PAC", pac,
                         "Hay referencias a PAC; confirmar proveedor, ambiente y respuesta de timbrado." if pac else "No se detecto una integracion PAC verificable.", "BLOCK"))
    results.append(check("CFDI: evidencia de timbrado", uuid,
                         "Hay referencias a UUID/timbre; validar XML y sello del SAT/PAC." if uuid else "No se detecto evidencia de UUID/timbre fiscal.", "BLOCK"))

    env_names = set()
    for p in files:
        if p.name.startswith(".env") or p.name.endswith(".example"):
            for line in all_text[p].splitlines():
                m = re.match(r"\s*([A-Z][A-Z0-9_]+)\s*=", line)
                if m:
                    env_names.add(m.group(1))
    required_names = {"STP_PRIVATE_KEY_PATH", "STP_KEY_PASSPHRASE", "STP_EMPRESA",
                      "FIREBASE_PROJECT_ID", "PAC_PROVIDER"}
    present = sorted(required_names & env_names)
    results.append(check("Configuracion sensible", True,
                         f"Se inspeccionaron nombres de variables sin imprimir valores. Presentes: {', '.join(present) or 'ninguna en archivos de ejemplo'}."))
    tracked_secrets = []
    git = shutil.which("git")
    if git:
        try:
            r = subprocess.run([git, "-C", str(root), "ls-files"], capture_output=True, text=True, timeout=15)
            for line in r.stdout.splitlines():
                name = Path(line).name.lower()
                if name in {".env", ".env.production", "id_rsa", "server.key"} or name.endswith((".pem", ".p12", ".pfx")):
                    tracked_secrets.append(line)
        except (OSError, subprocess.TimeoutExpired):
            pass
    results.append(check("Secretos versionados", not tracked_secrets,
                         "No se detectaron archivos de llave/entorno versionados." if not tracked_secrets
                         else "Revisar inmediatamente: " + ", ".join(tracked_secrets), "BLOCK"))

    build_result = "NO EJECUTADO (usar --ejecutar)"
    if args.ejecutar:
        npm = shutil.which("npm")
        if not npm or not package.exists():
            build_result = "NO EJECUTADO: npm o package.json no disponible."
            results.append(check("Build local", False, build_result, "BLOCK"))
        else:
            try:
                proc = subprocess.run([npm, "run", "build"], cwd=root, capture_output=True,
                                      text=True, timeout=600)
                build_result = f"codigo={proc.returncode}"
                results.append(check("Build local", proc.returncode == 0,
                                     build_result + "; salida resumida: " + (proc.stderr or proc.stdout)[-1200:],
                                     "BLOCK"))
            except subprocess.TimeoutExpired:
                build_result = "TIEMPO AGOTADO (600 s)"
                results.append(check("Build local", False, build_result, "BLOCK"))
            except OSError as exc:
                build_result = "ERROR: " + type(exc).__name__
                results.append(check("Build local", False, build_result, "BLOCK"))

    blockers = sum(1 for x in results if x["status"] == "BLOCK")
    warnings = sum(1 for x in results if x["status"] == "WARN")
    report = {
        "proyecto": "RMV Capital",
        "fecha_utc": datetime.now(timezone.utc).isoformat(),
        "raiz": str(root),
        "modo": "validacion_y_build_local" if args.ejecutar else "solo_validacion",
        "archivos_inspeccionados": len(files),
        "bloqueos": blockers,
        "advertencias": warnings,
        "build": build_result,
        "controles": results,
        "limite_seguridad": "No envia SPEI, no acredita APY, no timbra CFDI, no modifica saldos ni llama servicios financieros."
    }
    out = (root / args.salida).resolve()
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    for item in results:
        print(f"[{item['status']}] {item['control']}: {item['detail']}")
    print(f"\nResumen: {blockers} bloqueos | {warnings} advertencias")
    print(f"Reporte: {out}")
    print("Seguridad: ninguna operacion financiera fue ejecutada.")
    return 1 if blockers else 0


if __name__ == "__main__":
    raise SystemExit(main())
