"""Pruebas del registro seguro y del instalador de Termux (sin red, sin datos reales)."""
import base64
import importlib.util
import os
import sqlite3
import sys
import time
from functools import wraps
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
SERV = RAIZ / "servidor_termux"
sys.path.insert(0, str(SERV))

import registro_seguro as RS  # noqa: E402


def _cargar(nombre):
    spec = importlib.util.spec_from_file_location(nombre, SERV / (nombre + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# ───────── funciones puras ─────────
def test_hash_scrypt_o_pbkdf2_fuerte():
    h = RS.hash_password("Clave-Fuerte-2026!")
    if h.startswith("scrypt$"):
        assert int(h.split("$")[1]) >= 2 ** 15
    else:
        assert h.startswith("pbkdf2_sha256$") and int(h.split("$")[1]) >= 600_000
    assert "Clave-Fuerte" not in h
    assert RS.verificar_password("Clave-Fuerte-2026!", h)
    assert not RS.verificar_password("otra", h)


def test_totp_vectores_rfc6238_sha1():
    sec = base64.b32encode(b"12345678901234567890").decode()
    vectores = [(59, "94287082"), (1111111109, "07081804"), (1111111111, "14050471"),
                (1234567890, "89005924"), (2000000000, "69279037"), (20000000000, "65353130")]
    for t, esperado in vectores:
        assert RS.totp(sec, t, digitos=8) == esperado


def test_totp_no_reutiliza_paso():
    sec = base64.b32encode(b"12345678901234567890").decode()
    t = 1111111111
    cod = RS.totp(sec, t)
    paso = RS.verificar_totp(sec, cod, t=t)
    assert paso is not None
    assert RS.verificar_totp(sec, cod, t=t, ultimo_paso=paso) is None
    assert RS.verificar_totp(sec, "12", t=t) is None


def test_cifrado_aes_gcm():
    k = os.urandom(32)
    c = RS._aesgcm_cifrar(k, b"dato sensible")
    assert c.startswith("gcm1:") and "dato" not in c
    assert RS._aesgcm_descifrar(k, c) == "dato sensible"
    with pytest.raises(Exception):
        RS._aesgcm_descifrar(os.urandom(32), c)


def test_validacion_password():
    assert RS.validar_password("corta", "juan") is not None
    assert RS.validar_password("solominusculas", "juan") is not None
    assert RS.validar_password("MiClave-Segura9", "juan") is None


def test_montos():
    assert RS._centavos("10.50") == 1050
    for malo in ("0", "-1", "1.005", "abc"):
        with pytest.raises(ValueError):
            RS._centavos(malo)


# ───────── integración con Flask mínimo ─────────
flask = pytest.importorskip("flask")
jwt = pytest.importorskip("jwt")


def token_requerido(f):
    @wraps(f)
    def w(*a, **kw):
        from flask import request, g, jsonify
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return jsonify({"error": "token requerido"}), 401
        try:
            d = jwt.decode(auth[7:], "secreto-de-prueba", algorithms=["HS256"])
        except Exception:
            return jsonify({"error": "token invalido"}), 401
        g.usuario, g.rol = d["usuario"], d["rol"]
        return f(*a, **kw)
    return w


class Cliente:
    def __init__(self, c):
        self.c = c
        self.n = 0

    def _h(self, h):
        h = dict(h or {})
        if "CF-Connecting-IP" not in h:
            self.n += 1
            h["CF-Connecting-IP"] = "10.1.%d.%d" % (self.n // 250, self.n % 250)
        return h

    def get(self, ruta, headers=None):
        return self.c.get(ruta, headers=self._h(headers))

    def post(self, ruta, json=None, headers=None):
        return self.c.post(ruta, json=json, headers=self._h(headers))


@pytest.fixture()
def entorno(tmp_path, monkeypatch):
    monkeypatch.setenv("RMV_HOME", str(tmp_path / "rmv_capital"))
    monkeypatch.setenv("RMV_PROD", str(tmp_path / "rmv_produccion"))
    monkeypatch.delenv("RMV_REGISTRO_DB", raising=False)
    monkeypatch.delenv("RMV_REGISTRO_KEYS", raising=False)
    app = flask.Flask(__name__)

    @app.route("/api/payout", methods=["POST"])
    def api_payout():
        return {"original": True}

    RS.instalar_registro_seguro(app, token_requerido)
    return app, Cliente(app.test_client()), tmp_path


def admin():
    return {"Authorization": "Bearer " + jwt.encode({"usuario": "Adminf", "rol": "soberano", "exp": int(time.time()) + 600},
                                                    "secreto-de-prueba", algorithm="HS256")}


def afiliado():
    return {"Authorization": "Bearer " + jwt.encode({"usuario": "x", "rol": "afiliado", "exp": int(time.time()) + 600},
                                                    "secreto-de-prueba", algorithm="HS256")}


def reto(c):
    r = c.get("/api/registro/reto").get_json()
    n = 0
    while not RS._pow_ok(r["reto"], n, r["dificultad"]):
        n += 1
    return r["reto"], n


def registrar(c, usuario, **extra):
    rt, n = reto(c)
    d = {"nombre": "Persona Prueba", "usuario": usuario, "password": "Clave-Fuerte-2026!", "telefono": "8711234567",
         "acepta_terminos": True, "reto": rt, "nonce": n}
    d.update(extra)
    return c.post("/api/registro", json=d)


def alta_completa(c, usuario):
    j = registrar(c, usuario).get_json()
    s = c.post("/api/registro/2fa/alta", json={"folio": j["folio"], "token_alta": j["token_alta"]}).get_json()["secreto"]
    r = c.post("/api/registro/2fa/verificar", json={"folio": j["folio"], "token_alta": j["token_alta"], "codigo": RS.totp(s)})
    assert r.status_code == 200
    return j, s


def test_enganche_idempotente(entorno):
    app, c, _ = entorno
    antes = len(list(app.url_map.iter_rules()))
    assert RS.instalar_registro_seguro(app, token_requerido) is False
    assert len(list(app.url_map.iter_rules())) == antes


def test_registro_pendiente_y_datos_cifrados(entorno):
    app, c, tmp = entorno
    r = registrar(c, "usuario1")
    assert r.status_code == 201 and r.get_json()["estado"] == "pendiente"
    db = sqlite3.connect(tmp / "rmv_capital" / "db" / "registro_seguro.db")
    tel, ph = db.execute("SELECT telefono_cif, password_hash FROM registros WHERE usuario='usuario1'").fetchone()
    assert tel.startswith("gcm1:") and "8711234567" not in tel
    assert "Clave-Fuerte" not in ph
    for k in (tmp / "rmv_produccion" / "keys").glob("registro_*.key"):
        assert oct(k.stat().st_mode & 0o777) == "0o600"


def test_validaciones_y_reto_de_un_uso(entorno):
    app, c, _ = entorno
    assert registrar(c, "debil", password="corta").status_code == 400
    assert registrar(c, "admin").status_code == 400
    assert registrar(c, "sinterminos", acepta_terminos=False).status_code == 400
    assert registrar(c, "sinreto", reto="x", nonce=1).status_code == 400
    rt, n = reto(c)
    base = {"nombre": "Persona Prueba", "password": "Clave-Fuerte-2026!", "acepta_terminos": True, "reto": rt, "nonce": n}
    assert c.post("/api/registro", json=dict(base, usuario="uno")).status_code == 201
    assert c.post("/api/registro", json=dict(base, usuario="dos")).status_code == 400
    assert registrar(c, "uno").status_code == 409


def test_flujo_aprobacion_sesion_y_libro(entorno):
    app, c, _ = entorno
    j, s = alta_completa(c, "ana")
    alta_completa(c, "beto")
    r = c.post("/api/sesion", json={"usuario": "ana", "password": "Clave-Fuerte-2026!", "codigo": RS.totp(s)})
    assert r.status_code == 403 and r.get_json()["estado"] == "pendiente"
    assert c.get("/api/admin/registros").status_code == 401
    assert c.get("/api/admin/registros", headers=afiliado()).status_code == 403
    lista = c.get("/api/admin/registros?estado=pendiente", headers=admin()).get_json()
    assert lista["pendientes"] == 2
    for f in [x["folio"] for x in lista["registros"]]:
        assert c.post("/api/admin/registros", json={"folio": f, "accion": "aprobar"}, headers=admin()).status_code == 200
    cod = RS.totp(s)
    r = c.post("/api/sesion", json={"usuario": "ana", "password": "Clave-Fuerte-2026!", "codigo": cod})
    assert r.status_code == 200
    ses = r.get_json()
    assert c.post("/api/sesion", json={"usuario": "ana", "password": "Clave-Fuerte-2026!", "codigo": cod}).status_code == 401
    h = {"Authorization": "Bearer " + ses["token"]}
    assert c.get("/api/libro/cuenta", headers=h).get_json()["saldo"] == "0.00"
    assert c.post("/api/libro/transferir", json={"destino": "beto", "monto": "5"}, headers=h).status_code == 409
    assert c.post("/api/admin/libro/abono", json={"usuario": "ana", "monto": "100.00"}, headers=admin()).get_json()["saldo"] == "100.00"
    r = c.post("/api/libro/transferir", json={"destino": "beto", "monto": "40.25", "idempotencia": "k1"}, headers=h)
    assert r.status_code == 201 and r.get_json()["saldo"] == "59.75"
    assert c.post("/api/libro/transferir", json={"destino": "beto", "monto": "40.25", "idempotencia": "k1"}, headers=h).get_json()["repetido"]
    assert c.get("/api/libro/cuenta", headers={"Authorization": "Bearer " + ses["token"][:-3] + "abc"}).status_code == 401
    # refresh con rotación y detección de reuso
    nuevo = c.post("/api/sesion/refresh", json={"refresh": ses["refresh"]})
    assert nuevo.status_code == 200
    assert c.post("/api/sesion/refresh", json={"refresh": ses["refresh"]}).status_code == 401
    assert c.post("/api/sesion/refresh", json={"refresh": nuevo.get_json()["refresh"]}).status_code == 401


def test_bloqueo_progresivo(entorno):
    app, c, _ = entorno
    j, s = alta_completa(c, "carla")
    c.post("/api/admin/registros", json={"folio": j["folio"], "accion": "aprobar"}, headers=admin())
    for _ in range(5):
        c.post("/api/sesion", json={"usuario": "carla", "password": "mala-clave-000", "codigo": "000000"})
    r = c.post("/api/sesion", json={"usuario": "carla", "password": "Clave-Fuerte-2026!", "codigo": RS.totp(s)})
    assert r.status_code == 429


def test_bitacora_encadenada_y_solo_agregado(entorno):
    app, c, tmp = entorno
    registrar(c, "dario")
    r = c.get("/api/admin/auditoria", headers=admin()).get_json()
    assert r["cadena_integra"] is True and r["eventos_verificados"] >= 1
    db = sqlite3.connect(tmp / "rmv_capital" / "db" / "registro_seguro.db")
    with pytest.raises(sqlite3.DatabaseError):
        db.execute("UPDATE auditoria SET actor='x'")
    with pytest.raises(sqlite3.DatabaseError):
        db.execute("DELETE FROM auditoria")


def test_encabezados_de_seguridad(entorno):
    app, c, _ = entorno
    h = c.get("/api/registro/version").headers
    assert h["X-Frame-Options"] == "DENY"
    assert h["X-Content-Type-Options"] == "nosniff"
    assert "max-age" in h["Strict-Transport-Security"]
    assert h["Referrer-Policy"] == "no-referrer"
    assert "default-src 'none'" in h["Content-Security-Policy"]


def test_aprobar_sin_2fa_rechazado(entorno):
    app, c, _ = entorno
    j = registrar(c, "elena").get_json()
    r = c.post("/api/admin/registros", json={"folio": j["folio"], "accion": "aprobar"}, headers=admin())
    assert r.status_code == 409


# ───────── instalador ─────────
def test_instalador_guardia_doble_registro():
    app = flask.Flask("g")

    @app.route("/api/payout", methods=["POST"])
    def api_payout():
        return {"original": True}

    fuente = (SERV / "instalar_lanzamiento.py").read_text(encoding="utf-8")
    ini = fuente.index("GUARDIA = '''") + len("GUARDIA = '''")
    guardia = fuente[ini:fuente.index("'''", ini)]
    exec(guardia, {"app": app})

    def api_payout():  # otra función con el mismo endpoint
        return {"repetida": True}

    app.add_url_rule("/api/payout", "api_payout", api_payout, methods=["POST"])
    assert app.test_client().post("/api/payout").get_json() == {"original": True}


def test_instalador_parche_cep_idempotente(tmp_path):
    fuente = (SERV / "instalar_lanzamiento.py").read_text(encoding="utf-8")
    assert 'if "cep_list_m" in ' in fuente
    import re
    c = 'def registrar_rutas_cep_multiclabe(app, token_requerido):\n    @app.route("/api/cep/multiclabe")\n    def cep_list_m():\n        pass\n'
    mm = re.search(r"(def\s+registrar_rutas_cep_multiclabe\s*\(\s*([A-Za-z_]\w*)[^)]*\)\s*:\s*\n(?:[ \t]*\n)*)([ \t]+)", c)
    assert mm
    c2 = c[:mm.end(1)] + mm.group(3) + 'if "cep_list_m" in ' + mm.group(2) + ".view_functions: return\n" + c[mm.end(1):]
    compile(c2, "cep", "exec")
    assert 'if "cep_list_m" in app.view_functions: return' in c2


def test_respaldo_y_restauracion(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("RMV_HOME", raising=False)
    monkeypatch.delenv("RMV_PROD", raising=False)
    monkeypatch.delenv("RMV_RESPALDO_DIR", raising=False)
    db = tmp_path / "rmv_capital" / "db"
    db.mkdir(parents=True)
    cn = sqlite3.connect(db / "rmv.db")
    cn.execute("CREATE TABLE t(x)")
    cn.execute("INSERT INTO t VALUES (42)")
    cn.commit()
    cn.close()
    resp = _cargar("rmv-respaldo")
    rest = _cargar("rmv-restaurar")
    assert resp.main() == 0
    copias = sorted((tmp_path / "rmv_capital" / "respaldos" / "cifrados").glob("*.enc"))
    assert len(copias) == 1
    assert b"CREATE TABLE" not in copias[0].read_bytes()
    assert oct((tmp_path / "rmv_produccion" / "keys" / "respaldo_aes.key").stat().st_mode & 0o777) == "0o600"
    monkeypatch.setattr(sys, "argv", ["rmv-restaurar.py"])
    assert rest.main() == 0
    restauradas = list((tmp_path / "rmv_capital" / "respaldos").glob("restaurado_*/db__rmv.db"))
    assert restauradas
    assert sqlite3.connect(restauradas[0]).execute("SELECT x FROM t").fetchone()[0] == 42
    assert sqlite3.connect(db / "rmv.db").execute("SELECT x FROM t").fetchone()[0] == 42


def _aprobar_todo(c):
    lista = c.get("/api/admin/registros?estado=pendiente", headers=admin()).get_json()
    for f in [x["folio"] for x in lista["registros"]]:
        assert c.post("/api/admin/registros", json={"folio": f, "accion": "aprobar"}, headers=admin()).status_code == 200


def test_transferencia_interna_admin(entorno):
    app, c, tmp = entorno
    alta_completa(c, "ana")
    alta_completa(c, "beto")
    _aprobar_todo(c)
    ruta = "/api/admin/libro/transferir"
    d = {"origen": "ana", "destino": "beto", "monto": "30.00", "idempotencia": "adm-0001"}
    assert c.post(ruta, json=d).status_code == 401
    assert c.post(ruta, json=d, headers=afiliado()).status_code == 403
    assert c.post("/api/admin/libro/abono", json={"usuario": "ana", "monto": "100.00"}, headers=admin()).status_code == 200
    r = c.post(ruta, json=d, headers=admin())
    assert r.status_code == 201, r.get_json()
    j = r.get_json()
    assert j["origen"]["saldo"] == "70.00" and j["destino"]["saldo"] == "30.00"
    assert j["folio"].startswith("INT-")
    # idempotencia: misma llave y mismos datos → mismo folio, sin mover otra vez
    r2 = c.post(ruta, json=d, headers=admin()).get_json()
    assert r2["repetido"] is True and r2["folio"] == j["folio"]
    assert r2["origen"]["saldo"] == "70.00" and r2["destino"]["saldo"] == "30.00"
    assert c.post(ruta, json=dict(d, monto="0", idempotencia="adm-cero"), headers=admin()).status_code == 400
    assert c.post(ruta, json=dict(d, monto="-5.00", idempotencia="adm-neg"), headers=admin()).status_code == 400
    assert c.post(ruta, json=dict(d, monto="31.00"), headers=admin()).status_code == 409
    # saldo insuficiente, misma cuenta, sin llave, destino inexistente
    assert c.post(ruta, json=dict(d, monto="500.00", idempotencia="adm-0002"), headers=admin()).status_code == 409
    assert c.post(ruta, json=dict(d, destino="ana", idempotencia="adm-0003"), headers=admin()).status_code == 400
    assert c.post(ruta, json={k: v for k, v in d.items() if k != "idempotencia"}, headers=admin()).status_code == 400
    assert c.post(ruta, json=dict(d, destino="nadie", idempotencia="adm-0004"), headers=admin()).status_code == 404
    # doble asiento: la suma de saldos no cambia
    db = next((tmp / "rmv_capital").rglob("*.db"), None) or next((tmp / "rmv_produccion").rglob("*.db"))
    cn = sqlite3.connect(db)
    total = cn.execute("SELECT SUM(saldo_centavos) FROM libro_cuentas").fetchone()[0]
    movs = cn.execute("SELECT COUNT(*) FROM libro_movs WHERE tipo='TRANSFERENCIA_INTERNA_RMV'").fetchone()[0]
    aud = cn.execute("SELECT COUNT(*) FROM auditoria WHERE evento='libro_transferencia_interna_admin'").fetchone()[0] \
        if "evento" in [x[1] for x in cn.execute("PRAGMA table_info(auditoria)")] else None
    cn.close()
    assert total == 10000
    assert movs == 1
    if aud is not None:
        assert aud == 1


def test_instalador_preflight_y_cep_duplicado(tmp_path):
    import subprocess
    home = tmp_path
    api = home / "rmv_capital" / "api"
    api.mkdir(parents=True)
    app_txt = (
        "from flask import Flask\napp = Flask(__name__)\n\n"
        "# RMV_CEP_MULTICLABE\ntry:\n    pass\nexcept Exception as _e:\n    pass\n\n"
        "# RMV_CEP_MULTICLABE_HOOK\nfrom cep_multiclabe import registrar_rutas_cep_multiclabe\n"
        "registrar_rutas_cep_multiclabe(app, token_requerido, DB_PATH, AES_KEY, HMAC_KEY)\n\n"
        "if __name__ == '__main__':\n    pass\n"
    )
    (api / "app.py").write_text(app_txt, encoding="utf-8")
    env = dict(os.environ, HOME=str(home))
    for _ in range(2):
        r = subprocess.run([sys.executable, str(SERV / "instalar_lanzamiento.py")], env=env, capture_output=True, text=True)
        assert "INSTALACION_OK" in r.stdout, r.stdout + r.stderr
    s = (api / "app.py").read_text(encoding="utf-8")
    assert s.count("RMV_OPTIONS_PREFLIGHT:") == 1
    assert s.index("app = Flask(__name__)") < s.index("RMV_OPTIONS_PREFLIGHT")
    assert "RMV_CEP_MULTICLABE_HOOK" not in s
    assert s.count("# RMV_CEP_MULTICLABE\n") == 1
    # el bloque insertado responde OPTIONS sin token
    app = flask.Flask("p")
    ini = s.index("# RMV_OPTIONS_PREFLIGHT")
    fin = s.index("return None", ini) + len("return None")
    exec(s[ini:fin], {"app": app})

    @app.route("/api/protegida")
    def protegida():
        return {"error": "token requerido"}, 401

    cli = app.test_client()
    assert cli.open("/api/protegida", method="OPTIONS").status_code == 200
    assert cli.get("/api/protegida").status_code == 401


def test_transferencia_admin_sin_limite_y_configurable(entorno, monkeypatch):
    app, c, tmp = entorno
    alta_completa(c, "ana")
    alta_completa(c, "beto")
    _aprobar_todo(c)
    ruta = "/api/admin/libro/transferir"
    monkeypatch.delenv("RMV_TRANSFER_MAX_DIARIO", raising=False)
    assert c.post("/api/admin/libro/abono", json={"usuario": "ana", "monto": "60000.00"}, headers=admin()).status_code == 200
    r = c.post(ruta, json={"origen": "ana", "destino": "beto", "monto": "55000.00", "idempotencia": "adm-grande-1"}, headers=admin())
    assert r.status_code == 201, r.get_json()
    assert c.get("/api/registro/version").get_json()["configuracion"]["RMV_TRANSFER_MAX_DIARIO"] == "sin límite"
    monkeypatch.setenv("RMV_TRANSFER_MAX_DIARIO", "1000")
    r = c.post(ruta, json={"origen": "ana", "destino": "beto", "monto": "1500.00", "idempotencia": "adm-tope-1"}, headers=admin())
    assert r.status_code == 409
    assert c.get("/api/registro/version").get_json()["configuracion"]["RMV_TRANSFER_MAX_DIARIO"] == "1000.00"


def test_transferencia_admin_no_exige_aprobado(entorno):
    app, c, tmp = entorno
    alta_completa(c, "ana")
    alta_completa(c, "beto")
    _aprobar_todo(c)
    assert c.post("/api/admin/libro/abono", json={"usuario": "ana", "monto": "100.00"}, headers=admin()).status_code == 200
    db = next((tmp / "rmv_capital").rglob("*.db"), None) or next((tmp / "rmv_produccion").rglob("*.db"))
    cn = sqlite3.connect(db)
    cn.execute("UPDATE registros SET estado='pendiente' WHERE usuario='beto'")
    cn.commit()
    cn.close()
    r = c.post("/api/admin/libro/transferir", json={"origen": "ana", "destino": "beto", "monto": "10.00", "idempotencia": "adm-noaprob-1"}, headers=admin())
    assert r.status_code == 201, r.get_json()
