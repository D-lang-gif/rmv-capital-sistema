"""Pruebas de integridad XML de voucher: ElementTree, solo lectura, sin datos reales."""
import hashlib
import sqlite3
import sys
import xml.etree.ElementTree as ET
from functools import wraps
from pathlib import Path
from xml.dom import minidom

import pytest

RAIZ = Path(__file__).resolve().parents[1]
SERV = RAIZ / "servidor_termux"
sys.path.insert(0, str(SERV))

import verificar_voucher as VV  # noqa: E402

flask = pytest.importorskip("flask")
jwt = pytest.importorskip("jwt")


FOLIO_PRUEBA = "PRUEBA-VOUCHER-XML-001"


def _xml_compacto(folio=FOLIO_PRUEBA, monto="10.00"):
    root = ET.Element("voucher")
    for campo, valor in (
        ("folio", folio),
        ("tipo", "PRUEBA"),
        ("timestamp_utc", "2026-01-01T00:00:00+00:00"),
        ("monto", monto),
        ("moneda", "MXN"),
        ("firma_digital", "firma-de-prueba"),
    ):
        el = ET.SubElement(root, campo)
        el.text = valor
    return ET.tostring(root, encoding="utf-8")


def _xml_pretty(folio=FOLIO_PRUEBA, monto="10.00"):
    compacto = _xml_compacto(folio, monto)
    return minidom.parseString(compacto).toprettyxml(indent="  ", encoding="UTF-8")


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


def auth():
    import time
    return {"Authorization": "Bearer " + jwt.encode(
        {"usuario": "adminif", "rol": "soberano", "exp": int(time.time()) + 600},
        "secreto-de-prueba", algorithm="HS256")}


def test_sha256_xml_usa_serializacion_elementtree():
    pretty = _xml_pretty()
    compacto = ET.tostring(ET.fromstring(pretty), encoding="utf-8", method="xml")
    assert hashlib.sha256(pretty).hexdigest() != hashlib.sha256(compacto).hexdigest()
    assert VV._sha256_xml(pretty) == hashlib.sha256(compacto).hexdigest()


def test_raw_bytes_difieren_pero_elementtree_coincide():
    pretty = _xml_pretty()
    almacenado = VV._sha256_xml(pretty)
    r = VV.verificar_xml_voucher(pretty, almacenado)
    assert r["solo_lectura"] is True
    assert r["bytes_crudos_coinciden"] is False
    assert r["xml_parseado_elementtree"] is True
    assert r["sha256_xml_bytes_crudos"] != almacenado
    assert r["sha256_xml_recalculado"] == almacenado
    assert r["elementtree_coincide"] is True
    assert r["integridad_ok"] is True
    assert r["resultado"] == "INTEGRIDAD VERIFICADA"
    assert "XML descifrado" in r["verificado"]
    assert "parseo ElementTree válido" in r["verificado"]
    assert "SHA-256 tras serialización ElementTree coincide con el hash almacenado" in r["verificado"]
    assert "validez criptográfica de firma_digital" in r["no_verificado"]
    assert "liquidación SPEI bancaria externa" in r["no_verificado"]
    assert "existencia de CEP Banxico" in r["no_verificado"]


def test_xml_alterado_no_coincide():
    pretty = _xml_pretty()
    almacenado = VV._sha256_xml(pretty)
    alterado = pretty.replace(b"10.00", b"99.00")
    r = VV.verificar_xml_voucher(alterado, almacenado)
    assert r["xml_parseado_elementtree"] is True
    assert r["elementtree_coincide"] is False
    assert r["integridad_ok"] is False
    assert r["resultado"] == "INTEGRIDAD NO VERIFICADA"
    assert r["sha256_xml_recalculado"] != almacenado


def test_xml_invalido_no_parseable():
    r = VV.verificar_xml_voucher(b"<voucher><folio>x</folio>", "abc")
    assert r["xml_parseado_elementtree"] is False
    assert r["integridad_ok"] is False
    assert r["sha256_xml_recalculado"] is None
    assert r["elementtree_coincide"] is False
    assert r["error"]
    assert "parseable" in r["error"] or "inválido" in r["error"]
    assert r["resultado"] == "INTEGRIDAD NO VERIFICADA"


def _db_voucher(tmp_path, xml_bytes, sha, folio=FOLIO_PRUEBA):
    ruta = tmp_path / "rmv.db"
    cn = sqlite3.connect(str(ruta))
    cn.execute(
        """CREATE TABLE transacciones (
            folio TEXT PRIMARY KEY,
            voucher_xml_encrypted TEXT,
            sha256_xml TEXT,
            timestamp_utc TEXT,
            created_at TEXT,
            firma_digital TEXT
        )"""
    )
    cn.execute(
        "INSERT INTO transacciones VALUES (?,?,?,?,?,?)",
        (folio, xml_bytes.decode("utf-8"), sha, "2026-01-01T00:00:00+00:00",
         "2026-01-01T00:00:00+00:00", "firma-de-prueba"),
    )
    cn.commit()
    cn.close()
    return ruta


def _snapshot(ruta):
    cn = sqlite3.connect("file:%s?mode=ro" % ruta, uri=True)
    cn.row_factory = sqlite3.Row
    filas = [dict(r) for r in cn.execute("SELECT * FROM transacciones ORDER BY folio")]
    cn.close()
    return filas


@pytest.fixture()
def app_voucher(tmp_path, monkeypatch):
    pretty = _xml_pretty()
    sha = VV._sha256_xml(pretty)
    ruta = _db_voucher(tmp_path, pretty, sha)
    monkeypatch.setenv("RMV_DB_PATH", str(ruta))

    def get_db():
        cn = sqlite3.connect("file:%s?mode=ro" % ruta, uri=True)
        cn.row_factory = sqlite3.Row
        return cn

    app = flask.Flask(__name__)
    app.config["SECRET_KEY"] = "secreto-de-prueba"
    assert VV.instalar_verificar_voucher(
        app, token_requerido, decrypt=lambda v: v, get_db=get_db
    ) is True
    return app, app.test_client(), ruta, pretty, sha


def test_endpoint_solo_lectura_pretty_coincide(app_voucher):
    app, client, ruta, pretty, sha = app_voucher
    antes = _snapshot(ruta)
    r = client.get("/api/voucher/verificar/" + FOLIO_PRUEBA, headers=auth())
    assert r.status_code == 200
    d = r.get_json()
    assert d["solo_lectura"] is True
    assert d["bytes_crudos_coinciden"] is False
    assert d["xml_parseado_elementtree"] is True
    assert d["sha256_xml_almacenado"] == sha
    assert d["sha256_xml_recalculado"] == sha
    assert d["integridad_ok"] is True
    assert d["resultado"] == "INTEGRIDAD VERIFICADA"
    r2 = client.get("/api/voucher/" + FOLIO_PRUEBA, headers=auth())
    assert r2.status_code == 200
    assert r2.get_json()["integridad_ok"] is True
    assert _snapshot(ruta) == antes


def test_endpoint_xml_alterado(tmp_path, monkeypatch):
    pretty = _xml_pretty()
    sha = VV._sha256_xml(pretty)
    alterado = pretty.replace(b"10.00", b"99.00")
    ruta = _db_voucher(tmp_path, alterado, sha)
    monkeypatch.setenv("RMV_DB_PATH", str(ruta))

    def get_db():
        cn = sqlite3.connect(str(ruta))
        cn.row_factory = sqlite3.Row
        return cn

    app = flask.Flask(__name__)
    app.config["SECRET_KEY"] = "secreto-de-prueba"
    VV.instalar_verificar_voucher(app, token_requerido, decrypt=lambda v: v, get_db=get_db)
    antes = _snapshot(ruta)
    r = app.test_client().get("/api/voucher/verificar/" + FOLIO_PRUEBA, headers=auth())
    d = r.get_json()
    assert r.status_code == 200
    assert d["integridad_ok"] is False
    assert d["elementtree_coincide"] is False
    assert _snapshot(ruta) == antes


def test_endpoint_xml_invalido(tmp_path, monkeypatch):
    ruta = _db_voucher(tmp_path, b"<voucher><folio>roto</folio>", "abc123")
    monkeypatch.setenv("RMV_DB_PATH", str(ruta))

    def get_db():
        cn = sqlite3.connect(str(ruta))
        cn.row_factory = sqlite3.Row
        return cn

    app = flask.Flask(__name__)
    app.config["SECRET_KEY"] = "secreto-de-prueba"
    VV.instalar_verificar_voucher(app, token_requerido, decrypt=lambda v: v, get_db=get_db)
    antes = _snapshot(ruta)
    r = app.test_client().get("/api/voucher/verificar/" + FOLIO_PRUEBA, headers=auth())
    d = r.get_json()
    assert r.status_code == 200
    assert d["xml_parseado_elementtree"] is False
    assert d["integridad_ok"] is False
    assert d["error"]
    assert _snapshot(ruta) == antes


def test_endpoint_requiere_token(app_voucher):
    _app, client, _ruta, _pretty, _sha = app_voucher
    r = client.get("/api/voucher/verificar/" + FOLIO_PRUEBA)
    assert r.status_code == 401


def test_instalador_y_terminal_incluyen_voucher():
    ins = (RAIZ / "servidor_termux/instalar_lanzamiento.py").read_text(encoding="utf-8")
    assert "verificar_voucher.py" in ins
    assert "RMV_VERIFICAR_VOUCHER" in ins
    lib = (RAIZ / "src/lib/banca/terminal-operaciones.ts").read_text(encoding="utf-8")
    assert 'case "voucher"' in lib
    assert "/api/voucher/verificar/" in lib
    ui = (RAIZ / "src/components/banca/comprobantes-rmv.tsx").read_text(encoding="utf-8")
    assert "voucher-integridad" in ui
    assert "SHA-256 ElementTree" in ui
