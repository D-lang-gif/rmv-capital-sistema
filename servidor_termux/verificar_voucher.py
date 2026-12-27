#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RMV Capital · verificación de integridad del XML de voucher (solo lectura).

Se engancha a la app Flask de Termux:

    from verificar_voucher import instalar_verificar_voucher
    instalar_verificar_voucher(app, token_requerido, decrypt=decrypt, get_db=get_db)

Flujo verificado (el mismo que usa RMV al guardar el hash):
  1. Leer el voucher por folio (SELECT).
  2. Descifrar el XML almacenado.
  3. Parsear con xml.etree.ElementTree.
  4. Serializar con _sha256_xml() (ElementTree, encoding utf-8, method xml).
  5. Comparar ese SHA-256 con el hash guardado.

La comprobación de los bytes crudos descifrados se informa aparte: puede no
coincidir cuando el XML guardado está formateado (pretty-print) y el hash se
calculó sobre la serialización de ElementTree.

Esta verificación no escribe en la base ni regenera el voucher.
"""
from __future__ import annotations

import hashlib
import os
import sqlite3
import xml.etree.ElementTree as ET
from pathlib import Path

VERSION_VERIFICAR_VOUCHER = "1.0.0"

ALCANCE_VERIFICADO = (
    "XML descifrado",
    "parseo ElementTree válido",
    "SHA-256 tras serialización ElementTree coincide con el hash almacenado",
)
ALCANCE_NO_VERIFICADO = (
    "validez criptográfica de firma_digital",
    "liquidación SPEI bancaria externa",
    "existencia de CEP Banxico",
)


def _como_bytes(xml):
    if xml is None:
        return None
    if isinstance(xml, (bytes, bytearray)):
        return bytes(xml)
    return str(xml).encode("utf-8")


def _sha256_xml(xml_bytes):
    """Canonicalización RMV: parsear con ElementTree y hashear ET.tostring."""
    xml_bytes = _como_bytes(xml_bytes)
    try:
        root = ET.fromstring(xml_bytes)
        canon = ET.tostring(root, encoding="utf-8", method="xml")
    except Exception:
        canon = xml_bytes
    return hashlib.sha256(canon).hexdigest()


def _sha256_bytes_crudos(xml_bytes):
    xml_bytes = _como_bytes(xml_bytes) or b""
    return hashlib.sha256(xml_bytes).hexdigest()


def verificar_xml_voucher(xml, sha256_almacenado):
    """Compara el XML descifrado con el hash guardado. No toca disco ni base."""
    xml_bytes = _como_bytes(xml)
    sha_almacenado = (str(sha256_almacenado).strip() if sha256_almacenado is not None else "") or None
    sha_crudos = _sha256_bytes_crudos(xml_bytes) if xml_bytes is not None else None
    bytes_crudos_coinciden = bool(sha_almacenado and sha_crudos and sha_almacenado == sha_crudos)

    parseado = False
    sha_elementtree = None
    error = None
    if xml_bytes is None or xml_bytes.strip() == b"":
        error = "no hay XML descifrado"
    else:
        try:
            ET.fromstring(xml_bytes)
            parseado = True
            sha_elementtree = _sha256_xml(xml_bytes)
        except ET.ParseError as e:
            error = "XML inválido o no parseable: %s" % e
        except Exception as e:
            error = "XML inválido o no parseable: %s" % e

    elementtree_coincide = bool(
        parseado and sha_almacenado and sha_elementtree and sha_almacenado == sha_elementtree
    )
    integridad_ok = elementtree_coincide
    if integridad_ok:
        resultado = "INTEGRIDAD VERIFICADA"
    elif error:
        resultado = "INTEGRIDAD NO VERIFICADA"
    elif not sha_almacenado:
        resultado = "INTEGRIDAD NO VERIFICADA"
        error = error or "no hay hash SHA-256 almacenado"
    else:
        resultado = "INTEGRIDAD NO VERIFICADA"

    alcance_verificado = []
    if xml_bytes:
        alcance_verificado.append(ALCANCE_VERIFICADO[0])
    if parseado:
        alcance_verificado.append(ALCANCE_VERIFICADO[1])
    if integridad_ok:
        alcance_verificado.append(ALCANCE_VERIFICADO[2])

    return {
        "solo_lectura": True,
        "sha256_xml_almacenado": sha_almacenado,
        "sha256_xml_bytes_crudos": sha_crudos,
        "bytes_crudos_coinciden": bytes_crudos_coinciden,
        "xml_parseado_elementtree": parseado,
        "sha256_xml_recalculado": sha_elementtree,
        "sha256_xml_elementtree": sha_elementtree,
        "elementtree_coincide": elementtree_coincide,
        "integridad_ok": integridad_ok,
        "resultado": resultado,
        "verificado": alcance_verificado,
        "no_verificado": list(ALCANCE_NO_VERIFICADO),
        "error": error,
    }


def _db_path():
    env = os.environ.get("RMV_DB_PATH", "").strip()
    if env:
        return Path(env).expanduser()
    home = Path(os.environ.get("RMV_HOME", str(Path.home() / "rmv_capital"))).expanduser()
    return home / "db" / "rmv.db"


def _abrir_db_lectura(get_db=None):
    if get_db is not None:
        return get_db(), False
    ruta = _db_path()
    cn = sqlite3.connect("file:%s?mode=ro" % ruta, uri=True, timeout=15)
    cn.row_factory = sqlite3.Row
    return cn, True


def _fila_a_dict(row):
    if row is None:
        return None
    if isinstance(row, dict):
        return row
    try:
        return {k: row[k] for k in row.keys()}
    except Exception:
        return dict(row)


def _descifrar_xml(valor, decrypt):
    if valor is None or valor == "":
        return None, "no hay XML almacenado"
    texto = valor.decode("utf-8") if isinstance(valor, (bytes, bytearray)) else str(valor)
    parece_xml = texto.lstrip().startswith("<")
    if decrypt is None:
        if parece_xml:
            return texto, None
        return None, "no hay función de descifrado"
    try:
        claro = decrypt(valor)
    except Exception as e:
        if parece_xml:
            return texto, None
        return None, "no se pudo descifrar el XML: %s" % e
    if claro is None or claro == "":
        if parece_xml:
            return texto, None
        return None, "no se pudo descifrar el XML"
    if isinstance(claro, (bytes, bytearray)):
        try:
            claro = claro.decode("utf-8")
        except Exception:
            return None, "el XML descifrado no es UTF-8"
    return str(claro), None


def leer_voucher_folio(folio, decrypt=None, get_db=None):
    """SELECT de solo lectura. Devuelve (fila, xml_descifrado, error, http)."""
    folio = (folio or "").strip()
    if not folio:
        return None, None, "folio vacío", 400
    cn = None
    cerrar = False
    try:
        cn, cerrar = _abrir_db_lectura(get_db)
        try:
            row = cn.execute("SELECT * FROM transacciones WHERE folio=?", (folio,)).fetchone()
        except sqlite3.Error as e:
            return None, None, "no se pudo leer el voucher: %s" % e, 500
        if not row:
            return None, None, "folio no encontrado", 404
        datos = _fila_a_dict(row)
        xml_cif = datos.get("voucher_xml_encrypted")
        xml_texto, err_xml = _descifrar_xml(xml_cif, decrypt)
        return datos, xml_texto, err_xml, 200
    except sqlite3.Error as e:
        return None, None, "no se pudo abrir la base en solo lectura: %s" % e, 500
    finally:
        if cerrar and cn is not None:
            try:
                cn.close()
            except Exception:
                pass


def respuesta_verificacion(folio, decrypt=None, get_db=None):
    datos, xml_texto, err, status = leer_voucher_folio(folio, decrypt=decrypt, get_db=get_db)
    if status != 200:
        cuerpo = {
            "ok": False,
            "folio": (folio or "").strip(),
            "solo_lectura": True,
            "integridad_ok": False,
            "resultado": "INTEGRIDAD NO VERIFICADA",
            "error": err,
            "verificado": [],
            "no_verificado": list(ALCANCE_NO_VERIFICADO),
        }
        return cuerpo, status

    sha_almacenado = datos.get("sha256_xml")
    desglose = verificar_xml_voucher(xml_texto, sha_almacenado)
    if err and not xml_texto:
        desglose["error"] = err
        desglose["integridad_ok"] = False
        desglose["elementtree_coincide"] = False
        desglose["resultado"] = "INTEGRIDAD NO VERIFICADA"

    ts = datos.get("timestamp_utc") or datos.get("created_at")
    cuerpo = {
        "ok": True,
        "folio": datos.get("folio") or folio,
        "timestamp_utc": ts,
        "firma_digital": datos.get("firma_digital"),
        "voucher_xml_descifrado": xml_texto,
        "solo_lectura": True,
    }
    cuerpo.update(desglose)
    return cuerpo, 200


def _proteger_lectura(f):
    """Exige Bearer JWT (o RMV_STATIC_AUTH_TOKEN si está definido). No exige el token estático."""
    from functools import wraps
    from flask import current_app, jsonify, request

    @wraps(f)
    def w(*a, **kw):
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return jsonify({"error": "token requerido"}), 401
        tok = auth[7:].strip()
        static = (os.environ.get("RMV_STATIC_AUTH_TOKEN") or "").strip()
        if static and tok == static:
            return f(*a, **kw)
        try:
            import jwt
            jwt.decode(tok, current_app.config["SECRET_KEY"], algorithms=["HS256"])
        except Exception:
            return jsonify({"error": "token invalido"}), 401
        return f(*a, **kw)
    return w


def instalar_verificar_voucher(app, token_requerido=None, decrypt=None, get_db=None, **_kw):
    from flask import jsonify

    if getattr(app, "_rmv_verificar_voucher", False) or "vv_voucher_verificar" in app.view_functions:
        return False
    app._rmv_verificar_voucher = True

    def _handler(folio):
        cuerpo, status = respuesta_verificacion(folio, decrypt=decrypt, get_db=get_db)
        return jsonify(cuerpo), status

    # No se envuelve con token_requerido del host: en Termux ese decorador exige
    # RMV_STATIC_AUTH_TOKEN y el voucher original autenticaba solo con JWT.
    vista = _proteger_lectura(_handler)

    app.add_url_rule(
        "/api/voucher/verificar/<folio>",
        endpoint="vv_voucher_verificar",
        view_func=vista,
        methods=["GET"],
    )

    # El portal ya consulta GET /api/voucher/<folio>. Se sustituye esa vista
    # para devolver el desglose de ElementTree, conservando los campos previos.
    for rule in list(app.url_map.iter_rules()):
        if rule.rule == "/api/voucher/<folio>" and "GET" in (rule.methods or set()):
            app.view_functions[rule.endpoint] = vista
            break
    else:
        app.add_url_rule(
            "/api/voucher/<folio>",
            endpoint="vv_voucher_folio",
            view_func=vista,
            methods=["GET"],
        )
    return True
