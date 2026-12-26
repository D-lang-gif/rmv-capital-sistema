"""Pruebas ligeras de la Terminal de Operaciones (#/operaciones) del portal (sin navegador)."""
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
MAIN = (RAIZ / "estatico/main.tsx").read_text(encoding="utf-8")
UI = (RAIZ / "src/components/operaciones/terminal-operaciones.tsx").read_text(encoding="utf-8")
LIB = (RAIZ / "src/lib/banca/terminal-operaciones.ts").read_text(encoding="utf-8")
ADMIN = (RAIZ / "src/components/registro/registro-app.tsx").read_text(encoding="utf-8")
SW = (RAIZ / "public/sw.js").read_text(encoding="utf-8")


def test_ruta_operaciones_registrada():
    assert "TerminalOperaciones" in MAIN
    assert "#\\/operaciones" in MAIN
    assert "if (operaciones) return <TerminalOperaciones />;" in MAIN


def test_enlace_solo_en_panel_admin_con_sesion():
    antes, despues = ADMIN.split("Sesión de administrador: <b>", 1)
    assert "admin-terminal-operaciones" not in antes
    assert 'href="#/operaciones"' in despues


def test_login_reutiliza_acceso_admin():
    assert "iniciarSesionAdmin" in UI and "esRolAdmin" in UI
    assert 'data-testid="terminal-form-login"' in UI
    assert "rmv@soberano:~$" in UI


def test_sesion_solo_sessionstorage():
    for src in (UI, LIB):
        assert not re.search(r"localStorage\s*\.\s*(set|get|remove)Item", src)
    assert "sessionStorage" in LIB
    assert 'CLAVE_SESION_ADMIN = "rmv_admin_sesion"' in LIB
    assert "expiraToken" in UI  # cierre automático al vencer


def test_comandos_fijos():
    for c in ["ayuda", "estado", "registros", "aprobar", "rechazar", "retiros", "autorizar",
              "rechazar-retiro", "cep", "multiclabe", "payout", "proveedores", "limpiar", "salir"]:
        assert f'case "{c}"' in LIB, c
    for ruta in ["/api/health", "/api/registro/version", "/api/retiros/version", "/api/admin/registros",
                 "/api/admin/retiros", "/api/admin/libro/abono", "/api/cep/comprobantes", "/api/cep/multiclabe",
                 "/api/payout/listar", "/api/payout/proveedores"]:
        assert ruta in LIB, ruta
    assert "¿Confirmas? (si/no)" in LIB
    # No hay ejecución de comandos del sistema ni rutas libres
    assert "eval(" not in LIB and "child_process" not in LIB


def test_pwa_actualizada():
    assert 'const VERSION = "rmv-pwa-v2";' in SW
