"""Prueba ligera del acceso de administrador por usuario y contraseña en el portal (sin navegador)."""
import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
APP = (RAIZ / "src/components/registro/registro-app.tsx").read_text(encoding="utf-8")
LIB = (RAIZ / "src/lib/banca/registro-seguro.ts").read_text(encoding="utf-8")


def test_cliente_usa_login_del_servidor():
    assert '"/api/login"' in LIB
    assert "export function iniciarSesionAdmin" in LIB
    for rol in ("admin", "soberano", "administrador"):
        assert f'"{rol}"' in LIB


def test_panel_pide_usuario_y_contrasena():
    assert "Entrar como administrador" in APP
    assert 'autoComplete="username"' in APP
    assert 'autoComplete="current-password"' in APP
    assert "Ese usuario no es administrador" in APP
    assert "Sesión de administrador:" in APP
    assert "Usar token avanzado" in APP
    assert "Tu sesión de administrador expiró, entra de nuevo" in APP


def test_token_admin_no_va_a_localstorage():
    bloque = APP[APP.index("CLAVE_SESION_ADMIN"):]
    assert "sessionStorage" in bloque
    assert not re.search(r"localStorage\s*\.\s*(set|get|remove)Item", bloque)


def test_listas_se_cargan_al_entrar():
    assert re.search(r"useEffect\(\(\) => \{ if \(ses\) void cargar\(\); \}, \[ses\?\.token\]\)", APP)
    assert re.search(r"useEffect\(\(\) => \{ void cargar\(\); \}, \[token\]\);", APP)
