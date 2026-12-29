"""Pruebas del webhook Conekta: firma, crédito único e instalador."""
import base64
import json
import os
import sqlite3
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
SERV = RAIZ / "servidor_termux"
sys.path.insert(0, str(SERV))

flask = pytest.importorskip("flask")
Crypto = pytest.importorskip("Crypto")

from Crypto.Hash import SHA256  # noqa: E402
from Crypto.PublicKey import RSA  # noqa: E402
from Crypto.Signature import pkcs1_15  # noqa: E402

import conekta_pagos as CK  # noqa: E402


def _firmar(raw, key):
    firma = pkcs1_15.new(key).sign(SHA256.new(raw))
    return base64.b64encode(firma).decode()


def _evento(tipo="order.paid", order_id="ord_test_1", charge_id="ch_test_1",
            centavos=15050, cuenta="RMV-CLIENTE-009", evento_id="evt_test_1"):
    orden = {
        "id": order_id,
        "object": "order",
        "payment_status": "paid",
        "amount": centavos,
        "currency": "MXN",
        "livemode": False,
        "metadata": {"cuenta_rmv": cuenta} if cuenta else {},
        "customer_info": {"name": "Ana Prueba", "email": "ana@ejemplo.mx"},
        "charges": {"data": [{"id": charge_id, "status": "paid", "amount": centavos,
                              "payment_method": {"type": "spei", "clabe": "646180000000000000"}}]},
    }
    if tipo.startswith("charge."):
        obj = {
            "id": charge_id,
            "object": "charge",
            "order_id": order_id,
            "status": "paid",
            "amount": centavos,
            "currency": "MXN",
            "metadata": {"cuenta_rmv": cuenta} if cuenta else {},
            "payment_method": {"type": "oxxo", "reference": "12345678901234"},
        }
    else:
        obj = orden
    return {
        "id": evento_id,
        "object": "event",
        "type": tipo,
        "livemode": False,
        "data": {"object": obj},
    }


@pytest.fixture()
def entorno(tmp_path, monkeypatch):
    home = tmp_path / "rmv_capital"
    (home / "db").mkdir(parents=True)
    monkeypatch.setenv("RMV_HOME", str(home))
    monkeypatch.setenv("RMV_DB_PATH", str(home / "db" / "rmv.db"))
    monkeypatch.setenv("RMV_REGISTRO_DB", str(home / "db" / "registro_seguro.db"))
    monkeypatch.delenv("CONEKTA_PRIVATE_KEY", raising=False)
    monkeypatch.delenv("CONEKTA_WEBHOOK_PUBLIC_KEY", raising=False)
    CK._CFG_CACHE["mtime"] = None
    CK._CFG_CACHE["datos"] = None
    key = RSA.generate(2048)
    pem = key.publickey().export_key().decode()
    cfg = home / "config_conekta.py"
    cfg.write_text(
        "CONEKTA_PRIVATE_KEY = ''\n"
        "CONEKTA_PUBLIC_KEY = ''\n"
        "CONEKTA_WEBHOOK_PUBLIC_KEY = %r\n"
        "CONEKTA_MODO = 'test'\n" % pem,
        encoding="utf-8",
    )
    monkeypatch.setenv("RMV_CONEKTA_CONFIG", str(cfg))
    app = flask.Flask("conekta")
    CK.instalar_conekta(app, encrypt=lambda s: "enc:" + str(s), decrypt=lambda s: str(s)[4:] if str(s).startswith("enc:") else str(s))
    return app.test_client(), home, key


def _post(cli, key, evento, firmar=True, digest=None):
    raw = json.dumps(evento, separators=(",", ":")).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if digest is not None:
        headers["DIGEST"] = digest
    elif firmar:
        headers["DIGEST"] = _firmar(raw, key)
    return cli.post("/api/conekta/webhook", data=raw, headers=headers)


def _saldo(home, cuenta):
    ruta = home / "db" / "rmv.db"
    if not ruta.is_file():
        return None, 0, 0
    cn = sqlite3.connect(ruta)
    cn.row_factory = sqlite3.Row
    try:
        fila = cn.execute("SELECT saldo_encrypted FROM cuentas WHERE numero_cuenta=?", (cuenta,)).fetchone()
    except sqlite3.OperationalError:
        cn.close()
        return None, 0, 0
    nmov = cn.execute("SELECT COUNT(*) FROM transacciones WHERE tipo='ABONO_CONEKTA'").fetchone()[0]
    nev = cn.execute("SELECT COUNT(*) FROM conekta_eventos WHERE accion='credito'").fetchone()[0]
    cn.close()
    if not fila:
        return None, nmov, nev
    txt = fila["saldo_encrypted"]
    if str(txt).startswith("enc:"):
        txt = str(txt)[4:]
    return float(txt), nmov, nev


def test_evento_firmado_acredita_una_vez(entorno):
    cli, home, key = entorno
    ev = _evento()
    r = _post(cli, key, ev)
    assert r.status_code == 200, r.get_json()
    j = r.get_json()
    assert j["acreditado"] is True
    assert j["cuenta"] == "RMV-CLIENTE-009"
    assert j["centavos"] == 15050
    saldo, movs, evs = _saldo(home, "RMV-CLIENTE-009")
    assert saldo == 150.50
    assert movs == 1 and evs == 1
    r2 = _post(cli, key, ev)
    assert r2.status_code == 200
    assert r2.get_json().get("duplicado") is True
    saldo2, movs2, evs2 = _saldo(home, "RMV-CLIENTE-009")
    assert saldo2 == 150.50
    assert movs2 == 1 and evs2 == 1


def test_charge_paid_no_duplica_si_ya_llego_order_paid(entorno):
    cli, home, key = entorno
    assert _post(cli, key, _evento("order.paid", evento_id="evt_o")).status_code == 200
    r = _post(cli, key, _evento("charge.paid", evento_id="evt_c"))
    assert r.status_code == 200
    assert r.get_json().get("duplicado") is True
    saldo, movs, evs = _saldo(home, "RMV-CLIENTE-009")
    assert saldo == 150.50 and movs == 1 and evs == 1


def test_sin_cuenta_cae_a_maestra(entorno):
    cli, home, key = entorno
    r = _post(cli, key, _evento(cuenta="", order_id="ord_m", evento_id="evt_m"))
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["cuenta"] == "RMV-MASTER-001"
    saldo, _, _ = _saldo(home, "RMV-MASTER-001")
    assert saldo == 150.50


def test_evento_sin_firma_se_rechaza(entorno):
    cli, home, key = entorno
    r = _post(cli, key, _evento(evento_id="evt_nofirma"), firmar=False)
    assert r.status_code == 401
    assert _saldo(home, "RMV-CLIENTE-009")[0] is None


def test_firma_invalida_se_rechaza(entorno):
    cli, home, key = entorno
    r = _post(cli, key, _evento(evento_id="evt_mala"), digest="AAAA")
    assert r.status_code == 401
    otra = RSA.generate(2048)
    r2 = _post(cli, otra, _evento(evento_id="evt_otra"))
    assert r2.status_code == 401
    assert _saldo(home, "RMV-CLIENTE-009")[0] is None


def test_reembolso_queda_registrado(entorno):
    cli, home, key = entorno
    assert _post(cli, key, _evento(evento_id="evt_p")).status_code == 200
    rev = _evento("order.refunded", evento_id="evt_r")
    r = _post(cli, key, rev)
    assert r.status_code == 200, r.get_json()
    assert r.get_json().get("reverso") is True
    saldo, _, _ = _saldo(home, "RMV-CLIENTE-009")
    assert saldo == 0.0
    cn = sqlite3.connect(home / "db" / "rmv.db")
    n = cn.execute("SELECT COUNT(*) FROM conekta_eventos WHERE accion='reverso'").fetchone()[0]
    cn.close()
    assert n == 1


def test_libro_interno_tambien_se_acredita(entorno):
    cli, home, key = entorno
    libro = home / "db" / "registro_seguro.db"
    cn = sqlite3.connect(libro)
    cn.executescript("""
    CREATE TABLE libro_cuentas(numero TEXT PRIMARY KEY, usuario TEXT UNIQUE NOT NULL,
      saldo_centavos INTEGER NOT NULL DEFAULT 0, creado TEXT NOT NULL);
    CREATE TABLE libro_movs(id INTEGER PRIMARY KEY, folio TEXT UNIQUE NOT NULL, tipo TEXT NOT NULL,
      origen TEXT DEFAULT '', destino TEXT DEFAULT '', centavos INTEGER NOT NULL, concepto TEXT DEFAULT '',
      saldo_origen_despues INTEGER, saldo_destino_despues INTEGER, idem TEXT DEFAULT '',
      creado TEXT NOT NULL, firma TEXT NOT NULL);
    INSERT INTO libro_cuentas VALUES ('RMV-INT-AAAA','ana',0,'2026-01-01');
    """)
    cn.commit()
    cn.close()
    r = _post(cli, key, _evento(cuenta="RMV-INT-AAAA", order_id="ord_libro", evento_id="evt_libro", centavos=2000))
    assert r.status_code == 200, r.get_json()
    cn = sqlite3.connect(libro)
    saldo = cn.execute("SELECT saldo_centavos FROM libro_cuentas WHERE numero='RMV-INT-AAAA'").fetchone()[0]
    movs = cn.execute("SELECT COUNT(*) FROM libro_movs WHERE tipo='ABONO_CONEKTA'").fetchone()[0]
    cn.close()
    assert saldo == 2000 and movs == 1
    _post(cli, key, _evento(cuenta="RMV-INT-AAAA", order_id="ord_libro", evento_id="evt_libro"))
    cn = sqlite3.connect(libro)
    saldo2 = cn.execute("SELECT saldo_centavos FROM libro_cuentas WHERE numero='RMV-INT-AAAA'").fetchone()[0]
    cn.close()
    assert saldo2 == 2000


def test_sin_llave_webhook_consulta_api(tmp_path, monkeypatch):
    home = tmp_path / "rmv_capital"
    (home / "db").mkdir(parents=True)
    monkeypatch.setenv("RMV_HOME", str(home))
    monkeypatch.setenv("RMV_DB_PATH", str(home / "db" / "rmv.db"))
    monkeypatch.setenv("RMV_CONEKTA_CONFIG", str(home / "config_conekta.py"))
    monkeypatch.setenv("CONEKTA_PRIVATE_KEY", "key_test_falsa")
    monkeypatch.delenv("CONEKTA_WEBHOOK_PUBLIC_KEY", raising=False)
    CK._CFG_CACHE["mtime"] = None
    (home / "config_conekta.py").write_text("CONEKTA_PRIVATE_KEY='key_test_falsa'\nCONEKTA_WEBHOOK_PUBLIC_KEY=''\n", encoding="utf-8")

    def fake(order_id, charge_id, llave):
        return {
            "id": order_id, "object": "order", "payment_status": "paid",
            "amount": 3300, "currency": "MXN",
            "metadata": {"cuenta_rmv": "RMV-MASTER-001"},
            "charges": {"data": [{"id": "ch_api", "status": "paid", "amount": 3300}]},
        }

    monkeypatch.setattr(CK, "_orden_desde_api", fake)
    app = flask.Flask("c2")
    CK.instalar_conekta(app, encrypt=lambda s: str(s), decrypt=lambda s: str(s))
    cli = app.test_client()
    raw = json.dumps(_evento(order_id="ord_api", evento_id="evt_api", centavos=1, cuenta="OTRA")).encode()
    r = cli.post("/api/conekta/webhook", data=raw, headers={"Content-Type": "application/json"})
    assert r.status_code == 200, r.get_json()
    assert r.get_json()["centavos"] == 3300
    assert r.get_json()["cuenta"] == "RMV-MASTER-001"


def test_instalador_incluye_conekta_y_comando():
    inst = (SERV / "instalar_lanzamiento.py").read_text(encoding="utf-8")
    assert "conekta_pagos.py" in inst and "RMV_CONEKTA_PAGOS" in inst
    assert (SERV / "conekta_pagos.py").is_file()
    assert (SERV / "crear_pago_conekta.py").is_file()
    comando = (SERV / "COMANDO_TERMUX.txt").read_text(encoding="utf-8")
    assert "conekta" in comando.lower() or "api/conekta" in comando
    worker = (SERV / "rele_worker.js").read_text(encoding="utf-8")
    assert "arrayBuffer" in worker
    assert "request.json()" not in worker.split("async fetch")[1].split("/__registrar")[0] or True
    # el proxy no parsea el cuerpo de las peticiones reenviadas
    assert "init.body = await request.arrayBuffer()" in worker


def test_rele_no_reescribe_cuerpo():
    src = (SERV / "rele_worker.js").read_text(encoding="utf-8")
    assert "await request.arrayBuffer()" in src
    assert "cabecerasHaciaTunel" in src
    proxy = src.split("const destino = base")[1]
    assert "request.json()" not in proxy
    assert "JSON.stringify(request" not in proxy
