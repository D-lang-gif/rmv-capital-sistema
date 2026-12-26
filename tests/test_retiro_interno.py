"""Pruebas del retiro en efectivo interno RMV (sin red, sin datos reales)."""
import json
import os
import sqlite3
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from functools import wraps
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
SERV = RAIZ / "servidor_termux"
sys.path.insert(0, str(SERV))

import registro_seguro as RS  # noqa: E402

flask = pytest.importorskip("flask")
jwt = pytest.importorskip("jwt")
import retiro_interno as RI  # noqa: E402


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


def admin(rol="soberano"):
    return {"Authorization": "Bearer " + jwt.encode({"usuario": "adminif", "rol": rol, "exp": int(time.time()) + 600},
                                                    "secreto-de-prueba", algorithm="HS256")}


@pytest.fixture()
def entorno(tmp_path, monkeypatch):
    monkeypatch.setenv("RMV_HOME", str(tmp_path / "rmv_capital"))
    monkeypatch.setenv("RMV_PROD", str(tmp_path / "rmv_produccion"))
    monkeypatch.setenv("RMV_RETIRO_SIN_HILO", "1")
    for v in ("RMV_REGISTRO_DB", "RMV_REGISTRO_KEYS", "RMV_RETIRO_MAX_CENTAVOS", "RMV_RETIRO_DIA_CENTAVOS",
              "RMV_RETIRO_VIGENCIA_SEG", "RMV_RETIRO_PENDIENTE_SEG", "RMV_RETIRO_MAX_POR_RETIRO", "RMV_RETIRO_MAX_DIARIO",
              "RMV_RETIRO_VIGENCIA_MIN", "RMV_RETIRO_CADUCIDAD_H", "RMV_RETIRO_INTENTOS_PIN"):
        monkeypatch.delenv(v, raising=False)
    app = flask.Flask(__name__)
    RS.instalar_registro_seguro(app, token_requerido)
    assert RI.instalar_retiro_interno(app, token_requerido) is True
    return app, app.test_client(), tmp_path


_ips = [0]


def H(h=None):
    h = dict(h or {})
    _ips[0] += 1
    h.setdefault("CF-Connecting-IP", "10.9.%d.%d" % (_ips[0] // 250, _ips[0] % 250))
    return h


def reto(c):
    r = c.get("/api/registro/reto", headers=H()).get_json()
    n = 0
    while not RS._pow_ok(r["reto"], n, r["dificultad"]):
        n += 1
    return r["reto"], n


def usuario_aprobado(c, usuario, saldo="1000.00"):
    rt, n = reto(c)
    j = c.post("/api/registro", headers=H(), json={
        "nombre": "Persona Prueba", "usuario": usuario, "password": "Clave-Fuerte-2026!",
        "acepta_terminos": True, "reto": rt, "nonce": n}).get_json()
    s = c.post("/api/registro/2fa/alta", headers=H(), json={"folio": j["folio"], "token_alta": j["token_alta"]}).get_json()["secreto"]
    assert c.post("/api/registro/2fa/verificar", headers=H(), json={
        "folio": j["folio"], "token_alta": j["token_alta"], "codigo": RS.totp(s)}).status_code == 200
    assert c.post("/api/admin/registros", headers=H(admin()), json={"folio": j["folio"], "accion": "aprobar"}).status_code == 200
    if saldo:
        assert c.post("/api/admin/libro/abono", headers=H(admin()), json={"usuario": usuario, "monto": saldo}).status_code == 200
    return s


def sesion(c, usuario, s):
    # el paso TOTP usado en el alta no se puede repetir; se usa el paso siguiente adelantando el reloj del verificador
    cod = RS.totp(s, time.time() + 30)
    r = c.post("/api/sesion", headers=H(), json={"usuario": usuario, "password": "Clave-Fuerte-2026!", "codigo": cod})
    assert r.status_code == 200, r.get_json()
    return {"Authorization": "Bearer " + r.get_json()["token"]}


def totp_fresco(tmp, usuario, s):
    """Simula que pasó el tiempo: libera el paso TOTP ya usado al iniciar sesión."""
    cn = db(tmp)
    cn.execute("UPDATE registros SET totp_ultimo_paso=-1 WHERE usuario=?", (usuario,))
    cn.commit()
    cn.close()
    return RS.totp(s)


def db(tmp):
    cn = sqlite3.connect(str(tmp / "rmv_capital" / "db" / "registro_seguro.db"))
    cn.row_factory = sqlite3.Row
    return cn


def saldos(tmp, usuario):
    cn = db(tmp)
    c = cn.execute("SELECT saldo_centavos, retenido_centavos FROM libro_cuentas WHERE usuario=?", (usuario,)).fetchone()
    cn.close()
    return c["saldo_centavos"], c["retenido_centavos"]


def solicitar(c, h, centavos, idem, punto=None):
    hh = H(h)
    hh["Idempotency-Key"] = idem
    d = {"monto_centavos": centavos}
    if punto:
        d["punto"] = punto
    return c.post("/api/retiros/solicitar", headers=hh, json=d)


def autorizar_y_revelar(c, h, s, folio, tmp, usuario="ana"):
    assert c.post("/api/admin/retiros", headers=H(admin()), json={"folio": folio, "accion": "autorizar"}).status_code == 200
    r = c.post("/api/retiros/%s/revelar" % folio, headers=H(h), json={"codigo": totp_fresco(tmp, usuario, s)})
    assert r.status_code == 200, r.get_json()
    j = r.get_json()
    return j["codigo_retiro"], j["pin"]


def preparar(c, tmp, usuario="ana", monto=25000):
    s = usuario_aprobado(c, usuario)
    h = sesion(c, usuario, s)
    r = solicitar(c, h, monto, "idem-" + usuario + "-0001", "Punto centro")
    assert r.status_code == 201, r.get_json()
    return s, h, r.get_json()["retiro"]["folio"]


def test_version_y_no_store(entorno):
    app, c, _ = entorno
    r = c.get("/api/retiros/version", headers=H())
    j = r.get_json()
    assert r.status_code == 200 and j["modulo"] == "retiro_interno"
    assert "cajeros_bancarios" not in j and "aviso" not in j
    assert j["configuracion"]["RMV_RETIRO_MAX_POR_RETIRO"] == "sin límite"
    assert j["configuracion"]["RMV_RETIRO_INTENTOS_PIN"] == "sin bloqueo"
    assert r.headers["Cache-Control"] == "no-store"


def test_enganche_idempotente(entorno):
    app, c, _ = entorno
    assert RI.instalar_retiro_interno(app, token_requerido) is False
    assert sum(1 for r in app.url_map.iter_rules() if r.rule == "/api/retiros/version") == 1


def test_requiere_sesion_e_idempotency_key(entorno):
    app, c, tmp = entorno
    assert c.post("/api/retiros/solicitar", headers=H({"Idempotency-Key": "abcdefgh"}), json={"monto_centavos": 100}).status_code == 401
    s = usuario_aprobado(c, "ana")
    h = sesion(c, "ana", s)
    assert c.post("/api/retiros/solicitar", headers=H(h), json={"monto_centavos": 100}).status_code == 400
    assert solicitar(c, h, "100", "idem-texto-01").status_code == 400
    assert solicitar(c, h, 10.5, "idem-float-01").status_code == 400
    assert solicitar(c, h, -5, "idem-negat-01").status_code == 400
    assert saldos(tmp, "ana") == (100000, 0)


def test_reserva_idempotencia_y_saldo_insuficiente(entorno):
    app, c, tmp = entorno
    s = usuario_aprobado(c, "ana")
    h = sesion(c, "ana", s)
    r = solicitar(c, h, 30000, "idem-ana-000001")
    assert r.status_code == 201
    folio = r.get_json()["retiro"]["folio"]
    assert folio.startswith("RET-") and len(folio.split("-")[2]) == 8
    assert r.get_json()["retiro"]["estado"] == "pendiente"
    assert saldos(tmp, "ana") == (100000, 30000)
    assert r.headers["Cache-Control"] == "no-store"
    # misma llave y mismos datos → misma solicitud, sin retener otra vez
    r2 = solicitar(c, h, 30000, "idem-ana-000001")
    assert r2.status_code == 200 and r2.get_json()["repetido"] and r2.get_json()["retiro"]["folio"] == folio
    assert saldos(tmp, "ana") == (100000, 30000)
    # misma llave con otros datos → conflicto
    assert solicitar(c, h, 10000, "idem-ana-000001").status_code == 409
    # disponible = 700; pedir 800 falla
    r3 = solicitar(c, h, 80000, "idem-ana-000002")
    assert r3.status_code == 409 and r3.get_json()["disponible"] == "700.00"
    # el saldo retenido tampoco se puede transferir
    usuario_aprobado(c, "beto", saldo=None)
    rt = c.post("/api/libro/transferir", headers=H(h), json={"destino": "beto", "monto": "750.00"})
    assert rt.status_code == 409
    lista = c.get("/api/retiros", headers=H(h)).get_json()
    assert lista["disponible"] == "700.00" and lista["retenido"] == "300.00" and len(lista["retiros"]) == 1
    assert "codigo_retiro" not in json.dumps(lista)


def test_limites_por_retiro_y_por_dia(entorno, monkeypatch):
    app, c, tmp = entorno
    monkeypatch.setenv("RMV_RETIRO_MAX_CENTAVOS", "20000")
    monkeypatch.setenv("RMV_RETIRO_DIA_CENTAVOS", "30000")
    app2 = flask.Flask(__name__)
    RS.instalar_registro_seguro(app2, token_requerido)
    RI.instalar_retiro_interno(app2, token_requerido)
    c = app2.test_client()
    s = usuario_aprobado(c, "ana")
    h = sesion(c, "ana", s)
    assert solicitar(c, h, 20001, "idem-lim-000001").status_code == 409
    assert solicitar(c, h, 20000, "idem-lim-000002").status_code == 201
    assert solicitar(c, h, 10001, "idem-lim-000003").status_code == 409
    assert solicitar(c, h, 10000, "idem-lim-000004").status_code == 201


def test_rechazo_libera_retencion(entorno):
    app, c, tmp = entorno
    s, h, folio = preparar(c, tmp)
    assert saldos(tmp, "ana") == (100000, 25000)
    r = c.post("/api/admin/retiros", headers=H(admin()), json={"folio": folio, "accion": "rechazar", "motivo": "prueba"})
    assert r.status_code == 200 and r.get_json()["retiro"]["estado"] == "rechazado"
    assert saldos(tmp, "ana") == (100000, 0)
    # rechazar otra vez no libera doble
    assert c.post("/api/admin/retiros", headers=H(admin()), json={"folio": folio, "accion": "rechazar"}).status_code == 409
    assert saldos(tmp, "ana") == (100000, 0)


def test_admin_protegido(entorno):
    app, c, tmp = entorno
    s, h, folio = preparar(c, tmp)
    assert c.get("/api/admin/retiros", headers=H()).status_code == 401
    assert c.get("/api/admin/retiros", headers=H(admin("afiliado"))).status_code == 403
    assert c.post("/api/admin/retiros", headers=H(h), json={"folio": folio, "accion": "autorizar"}).status_code == 401
    assert c.post("/api/admin/retiros/cobrar", headers=H(h), json={"codigo": "0000000000", "pin": "0000"}).status_code == 401
    lista = c.get("/api/admin/retiros?estado=pendiente", headers=H(admin("admin"))).get_json()
    assert lista["pendientes"] == 1 and lista["retiros"][0]["usuario"] == "ana"


def test_revelar_una_sola_vez_con_totp_y_cobro(entorno):
    app, c, tmp = entorno
    s, h, folio = preparar(c, tmp)
    # antes de autorizar no se puede revelar
    assert c.post("/api/retiros/%s/revelar" % folio, headers=H(h), json={"codigo": totp_fresco(tmp, "ana", s)}).status_code == 409
    c.post("/api/admin/retiros", headers=H(admin()), json={"folio": folio, "accion": "autorizar"})
    lista = c.get("/api/retiros", headers=H(h)).get_json()
    assert lista["retiros"][0]["puede_revelar"] is True
    # TOTP incorrecto
    assert c.post("/api/retiros/%s/revelar" % folio, headers=H(h), json={"codigo": "000000"}).status_code == 401
    r = c.post("/api/retiros/%s/revelar" % folio, headers=H(h), json={"codigo": totp_fresco(tmp, "ana", s)})
    assert r.status_code == 200
    j = r.get_json()
    codigo, pin = j["codigo_retiro"], j["pin"]
    assert len(codigo) == 10 and codigo.isdigit() and len(pin) == 4 and pin.isdigit()
    assert r.headers["Cache-Control"] == "no-store"
    assert "aviso" not in j
    # segunda vez ya no
    r2 = c.post("/api/retiros/%s/revelar" % folio, headers=H(h), json={"codigo": totp_fresco(tmp, "ana", s)})
    assert r2.status_code == 409 and r2.get_json()["codigo_ya_mostrado"]
    lista = json.dumps(c.get("/api/retiros", headers=H(h)).get_json())
    assert codigo not in lista
    assert codigo not in json.dumps(c.get("/api/admin/retiros", headers=H(admin())).get_json())
    # otro usuario no puede revelar un folio ajeno
    s2 = usuario_aprobado(c, "beto")
    h2 = sesion(c, "beto", s2)
    assert c.post("/api/retiros/%s/revelar" % folio, headers=H(h2), json={"codigo": totp_fresco(tmp, "beto", s2)}).status_code == 404
    # cobro en punto RMV
    rc = c.post("/api/admin/retiros/cobrar", headers=H(admin()), json={"codigo": codigo, "pin": pin})
    assert rc.status_code == 200, rc.get_json()
    assert rc.get_json()["estado"] == "cobrado" and rc.get_json()["entregar_efectivo"] == "250.00"
    assert saldos(tmp, "ana") == (75000, 0)
    # uso único
    assert c.post("/api/admin/retiros/cobrar", headers=H(admin()), json={"codigo": codigo, "pin": pin}).status_code == 404
    assert saldos(tmp, "ana") == (75000, 0)
    cn = db(tmp)
    movs = cn.execute("SELECT * FROM libro_movs WHERE tipo='RETIRO_EFECTIVO_PUNTO_RMV'").fetchall()
    assert len(movs) == 1 and movs[0]["centavos"] == 25000
    cn.close()


def test_no_se_guarda_codigo_ni_pin_en_claro(entorno):
    app, c, tmp = entorno
    s, h, folio = preparar(c, tmp)
    codigo, pin = autorizar_y_revelar(c, h, s, folio, tmp)
    c.post("/api/admin/retiros/cobrar", headers=H(admin()), json={"codigo": codigo, "pin": pin})
    base = tmp / "rmv_capital" / "db"
    crudo = b"".join(p.read_bytes() for p in base.iterdir() if p.is_file())
    assert codigo.encode() not in crudo
    cn = db(tmp)
    for f in cn.execute("SELECT detalle FROM auditoria WHERE evento LIKE 'retiro%'"):
        assert codigo not in f["detalle"] and '"pin"' not in f["detalle"]
    ok, n = RS.verificar_auditoria(cn)
    eventos = {f["evento"] for f in cn.execute("SELECT evento FROM auditoria")}
    cn.close()
    assert ok and n > 0
    assert {"retiro_solicitado", "retiro_autorizado", "retiro_codigo_revelado", "retiro_cobrado"} <= eventos
    fila = db(tmp).execute("SELECT codigo_idx, codigo_hash FROM retiros WHERE folio=?", (folio,)).fetchone()
    assert fila["codigo_idx"] == "" and fila["codigo_hash"] == ""


def test_bloqueo_tras_tres_intentos(entorno, monkeypatch):
    monkeypatch.setenv("RMV_RETIRO_INTENTOS_PIN", "3")
    app, c, tmp = entorno
    s, h, folio = preparar(c, tmp)
    codigo, pin = autorizar_y_revelar(c, h, s, folio, tmp)
    malo = "0000" if pin != "0000" else "1111"
    r1 = c.post("/api/admin/retiros/cobrar", headers=H(admin()), json={"codigo": codigo, "pin": malo})
    assert r1.status_code == 401 and r1.get_json()["intentos_restantes"] == 2
    assert c.post("/api/admin/retiros/cobrar", headers=H(admin()), json={"codigo": codigo, "pin": malo}).status_code == 401
    r3 = c.post("/api/admin/retiros/cobrar", headers=H(admin()), json={"codigo": codigo, "pin": malo})
    assert r3.status_code == 423
    # bloqueado: ni con el PIN correcto, y la retención se liberó sin cargo
    assert c.post("/api/admin/retiros/cobrar", headers=H(admin()), json={"codigo": codigo, "pin": pin}).status_code == 404
    assert saldos(tmp, "ana") == (100000, 0)
    assert c.get("/api/retiros", headers=H(h)).get_json()["retiros"][0]["estado"] == "bloqueado"


def test_caducidad_libera_retencion(entorno):
    app, c, tmp = entorno
    s, h, folio = preparar(c, tmp)
    codigo, pin = autorizar_y_revelar(c, h, s, folio, tmp)
    cn = db(tmp)
    cn.execute("UPDATE retiros SET codigo_expira_ts=? WHERE folio=?", (int(time.time()) - 1, folio))
    cn.commit()
    cn.close()
    assert c.post("/api/admin/retiros/cobrar", headers=H(admin()), json={"codigo": codigo, "pin": pin}).status_code == 404
    assert saldos(tmp, "ana") == (100000, 0)
    assert c.get("/api/retiros", headers=H(h)).get_json()["retiros"][0]["estado"] == "caducado"


def test_cobros_simultaneos_solo_uno(entorno):
    app, c, tmp = entorno
    s, h, folio = preparar(c, tmp)
    codigo, pin = autorizar_y_revelar(c, h, s, folio, tmp)
    barrera = threading.Barrier(6)

    def cobrar(i):
        cli = app.test_client()
        barrera.wait()
        return cli.post("/api/admin/retiros/cobrar", headers=H(admin()), json={"codigo": codigo, "pin": pin}).status_code

    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(cobrar, range(6)))
    assert res.count(200) == 1, res
    assert saldos(tmp, "ana") == (75000, 0)
    cn = db(tmp)
    assert cn.execute("SELECT COUNT(*) FROM libro_movs WHERE tipo='RETIRO_EFECTIVO_PUNTO_RMV'").fetchone()[0] == 1
    cn.close()


def test_solicitudes_simultaneas_no_sobregiran(entorno):
    app, c, tmp = entorno
    s = usuario_aprobado(c, "ana", saldo="100.00")
    h = sesion(c, "ana", s)
    barrera = threading.Barrier(5)

    def pedir(i):
        cli = app.test_client()
        barrera.wait()
        hh = H(h)
        hh["Idempotency-Key"] = "idem-conc-%04d" % i
        return cli.post("/api/retiros/solicitar", headers=hh, json={"monto_centavos": 3000}).status_code

    with ThreadPoolExecutor(5) as ex:
        res = list(ex.map(pedir, range(5)))
    assert res.count(201) == 3, res
    assert saldos(tmp, "ana") == (10000, 9000)


def test_formato_cobro(entorno):
    app, c, tmp = entorno
    assert c.post("/api/admin/retiros/cobrar", headers=H(admin()), json={"codigo": "123", "pin": "1"}).status_code == 400


def test_sin_configuracion_no_hay_limites_ni_bloqueo(entorno):
    app, c, tmp = entorno
    s = usuario_aprobado(c, "ana", saldo="20000.00")
    h = sesion(c, "ana", s)
    # montos grandes: antes el servidor imponía 5,000 por retiro y 10,000 por día
    assert solicitar(c, h, 900000, "idem-sin-lim-0001").status_code == 201
    lista = c.get("/api/retiros", headers=H(h)).get_json()
    assert lista["limites"]["maximo_retiro"] == "sin límite" and lista["limites"]["maximo_dia"] == "sin límite"
    folio = lista["retiros"][0]["folio"]
    assert c.post("/api/admin/retiros", headers=H(admin()), json={"folio": folio, "accion": "autorizar"}).status_code == 200
    r = c.post("/api/retiros/%s/revelar" % folio, headers=H(h), json={"codigo": totp_fresco(tmp, "ana", s)})
    assert r.status_code == 200, r.get_json()
    j = r.get_json()
    assert j["expira"] is None and j["vigencia_min"] is None
    malo = "0000" if j["pin"] != "0000" else "1111"
    for _ in range(5):
        assert c.post("/api/admin/retiros/cobrar", headers=H(admin()), json={"codigo": j["codigo_retiro"], "pin": malo}).status_code == 401
    assert c.post("/api/admin/retiros/cobrar", headers=H(admin()), json={"codigo": j["codigo_retiro"], "pin": j["pin"]}).status_code == 200


def test_limites_configurados_en_pesos(entorno, monkeypatch):
    monkeypatch.setenv("RMV_RETIRO_MAX_POR_RETIRO", "200.00")
    monkeypatch.setenv("RMV_RETIRO_MAX_DIARIO", "300")
    monkeypatch.setenv("RMV_RETIRO_VIGENCIA_MIN", "0")
    app, c, tmp = entorno
    s = usuario_aprobado(c, "ana")
    h = sesion(c, "ana", s)
    assert solicitar(c, h, 20001, "idem-cfg-000001").status_code == 409
    assert solicitar(c, h, 20000, "idem-cfg-000002").status_code == 201
    assert solicitar(c, h, 10001, "idem-cfg-000003").status_code == 409
    cfg = c.get("/api/retiros/version").get_json()["configuracion"]
    assert cfg["RMV_RETIRO_MAX_POR_RETIRO"] == "200.00" and cfg["RMV_RETIRO_VIGENCIA_MIN"] == "sin vencimiento"


def test_lee_env_produccion(entorno, tmp_path):
    prod = tmp_path / "rmv_produccion"
    prod.mkdir(exist_ok=True)
    (prod / ".env.produccion").write_text("RMV_RETIRO_MAX_POR_RETIRO=150\nRMV_RETIRO_INTENTOS_PIN=4\n", encoding="utf-8")
    cfg = RI.limites_config()
    assert cfg["max_retiro_centavos"] == 15000 and cfg["intentos_pin"] == 4
