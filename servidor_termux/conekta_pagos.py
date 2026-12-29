#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RMV Capital · cobros Conekta acreditados al libro SQLite.

Se engancha a la app Flask de Termux:

    from conekta_pagos import instalar_conekta
    instalar_conekta(app, token_requerido, encrypt=encrypt, decrypt=decrypt,
                     get_db=get_db, firma_hmac=firma_hmac)

Rutas
  POST /api/conekta/webhook     eventos Conekta (sin token; firma DIGEST o consulta a Conekta)
  GET  /api/conekta/version     estado del módulo (sin llaves)
  POST /api/conekta/ordenes     crea orden SPEI / OXXO / checkout (admin)

Las llaves viven en ~/rmv_capital/config_conekta.py o en variables de entorno.
Nunca se imprimen.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import importlib.util
import json
import os
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

VERSION_CONEKTA = "1.0.0"
CUENTA_MAESTRA = "RMV-MASTER-001"
CONEKTA_API = "https://api.conekta.io"
ACCEPT_CONEKTA = "application/vnd.conekta-v2.3.0+json"

EVENTOS_PAGO = {"order.paid", "charge.paid"}
EVENTOS_REVERSO = {
    "order.refunded", "order.partially_refunded", "charge.refunded",
    "order.charged_back", "charge.charged_back", "charge.chargeback.created",
}

_LOCK = threading.RLock()
_CFG_CACHE = {"mtime": None, "datos": None}


def _ahora_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _rmv_home():
    return Path(os.environ.get("RMV_HOME", str(Path.home() / "rmv_capital"))).expanduser()


def _db_rmv():
    env = os.environ.get("RMV_DB_PATH", "").strip()
    if env:
        return Path(env).expanduser()
    return _rmv_home() / "db" / "rmv.db"


def _db_libro():
    env = os.environ.get("RMV_REGISTRO_DB", "").strip()
    if env:
        return Path(env).expanduser()
    return _rmv_home() / "db" / "registro_seguro.db"


def _config_path():
    env = os.environ.get("RMV_CONEKTA_CONFIG", "").strip()
    if env:
        return Path(env).expanduser()
    return _rmv_home() / "config_conekta.py"


def cargar_config():
    """Lee config local y entorno. El entorno pisa el archivo. No registra secretos."""
    datos = {
        "CONEKTA_PRIVATE_KEY": "",
        "CONEKTA_PUBLIC_KEY": "",
        "CONEKTA_WEBHOOK_PUBLIC_KEY": "",
        "CONEKTA_MODO": "test",
    }
    ruta = _config_path()
    try:
        mtime = ruta.stat().st_mtime if ruta.is_file() else None
    except OSError:
        mtime = None
    if mtime and _CFG_CACHE["mtime"] == mtime and _CFG_CACHE["datos"] is not None:
        datos.update(_CFG_CACHE["datos"])
    elif mtime:
        spec = importlib.util.spec_from_file_location("config_conekta_local", ruta)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        leido = {}
        for k in datos:
            v = getattr(mod, k, "")
            leido[k] = "" if v is None else str(v).strip()
        _CFG_CACHE["mtime"] = mtime
        _CFG_CACHE["datos"] = leido
        datos.update(leido)
    for k in list(datos):
        env = os.environ.get(k, "").strip()
        if env:
            datos[k] = env
    if not datos["CONEKTA_MODO"]:
        datos["CONEKTA_MODO"] = "test"
    return datos


def _pem_publico(txt):
    txt = (txt or "").strip()
    if not txt:
        return ""
    if "BEGIN PUBLIC KEY" not in txt:
        cuerpo = "".join(txt.split())
        lineas = [cuerpo[i:i + 64] for i in range(0, len(cuerpo), 64)]
        txt = "-----BEGIN PUBLIC KEY-----\n" + "\n".join(lineas) + "\n-----END PUBLIC KEY-----"
    return txt


def verificar_digest(raw, digest_b64, pem):
    """RSA-SHA256 del cuerpo crudo, según la documentación de Conekta (cabecera DIGEST)."""
    if not raw or not digest_b64 or not pem:
        return False
    try:
        from Crypto.Hash import SHA256
        from Crypto.PublicKey import RSA
        from Crypto.Signature import pkcs1_15
        clave = RSA.import_key(_pem_publico(pem))
        firma = base64.b64decode(digest_b64)
        pkcs1_15.new(clave).verify(SHA256.new(raw), firma)
        return True
    except Exception:
        return False


def _http_conekta(metodo, ruta, llave, cuerpo=None, timeout=20):
    datos = None if cuerpo is None else json.dumps(cuerpo).encode("utf-8")
    req = urllib.request.Request(
        CONEKTA_API + ruta,
        data=datos,
        method=metodo,
        headers={
            "Accept": ACCEPT_CONEKTA,
            "Content-Type": "application/json",
            "Authorization": "Basic " + base64.b64encode((llave + ":").encode()).decode(),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        detalle = e.read().decode("utf-8", "replace")[:500]
        raise RuntimeError("Conekta HTTP %s: %s" % (e.code, detalle)) from e


def consultar_orden(order_id, llave):
    return _http_conekta("GET", "/orders/" + order_id, llave)


def consultar_cargo(charge_id, llave):
    return _http_conekta("GET", "/charges/" + charge_id, llave)


def _conectar(ruta):
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    cn = sqlite3.connect(str(ruta), timeout=20, isolation_level=None)
    cn.row_factory = sqlite3.Row
    cn.execute("PRAGMA busy_timeout=15000")
    return cn


def asegurar_esquema(cn):
    cn.executescript("""
    CREATE TABLE IF NOT EXISTS conekta_eventos(
      id INTEGER PRIMARY KEY,
      evento_id TEXT,
      tipo TEXT NOT NULL,
      order_id TEXT DEFAULT '',
      charge_id TEXT DEFAULT '',
      cuenta TEXT NOT NULL,
      centavos INTEGER NOT NULL,
      moneda TEXT DEFAULT 'MXN',
      pagador TEXT DEFAULT '',
      accion TEXT NOT NULL,
      folio TEXT DEFAULT '',
      livemode INTEGER DEFAULT 0,
      creado TEXT NOT NULL
    );
    CREATE UNIQUE INDEX IF NOT EXISTS conekta_evento_id
      ON conekta_eventos(evento_id) WHERE evento_id <> '';
    CREATE UNIQUE INDEX IF NOT EXISTS conekta_credito_orden
      ON conekta_eventos(order_id) WHERE accion='credito' AND order_id <> '';
    CREATE UNIQUE INDEX IF NOT EXISTS conekta_credito_cargo
      ON conekta_eventos(charge_id) WHERE accion='credito' AND charge_id <> '' AND order_id = '';
    CREATE UNIQUE INDEX IF NOT EXISTS conekta_reverso_evento
      ON conekta_eventos(evento_id, accion) WHERE accion='reverso' AND evento_id <> '';
    CREATE TABLE IF NOT EXISTS cuentas(
      id INTEGER PRIMARY KEY, numero_cuenta TEXT UNIQUE,
      beneficiario_encrypted TEXT, saldo_encrypted TEXT,
      moneda TEXT DEFAULT 'MXN', activa INTEGER DEFAULT 1,
      created_at TEXT);
    CREATE TABLE IF NOT EXISTS transacciones(
      id INTEGER PRIMARY KEY, folio TEXT UNIQUE, tipo TEXT,
      origen_encrypted TEXT, destino_encrypted TEXT,
      monto_encrypted TEXT, concepto_encrypted TEXT,
      estado TEXT, firma_digital TEXT, created_at TEXT);
    """)


def _columnas(cn, tabla):
    try:
        return [r[1] for r in cn.execute("PRAGMA table_info(%s)" % tabla)]
    except sqlite3.Error:
        return []


def _identidad(x):
    return x if isinstance(x, str) else str(x)


def _saldo_pesos(valor, decrypt):
    if valor is None or valor == "":
        return 0.0
    if decrypt:
        try:
            return float(decrypt(valor) or 0)
        except Exception:
            pass
    try:
        return float(valor)
    except (TypeError, ValueError):
        return 0.0


def _guardar_saldo(pesos, encrypt):
    texto = "%.2f" % pesos
    return encrypt(texto) if encrypt else texto


def _cuenta_pedida(orden, cargo):
    for obj in (orden, cargo):
        if not isinstance(obj, dict):
            continue
        meta = obj.get("metadata") or {}
        if isinstance(meta, dict):
            for k in ("cuenta_rmv", "cuenta", "rmv_account"):
                v = meta.get(k)
                if v:
                    return str(v).strip()
        info = obj.get("customer_info") or {}
        if isinstance(info, dict):
            meta = info.get("metadata") or {}
            if isinstance(meta, dict) and meta.get("cuenta_rmv"):
                return str(meta.get("cuenta_rmv")).strip()
    return ""


def _pagador(orden, cargo):
    partes = []
    for obj in (cargo, orden):
        if not isinstance(obj, dict):
            continue
        info = obj.get("customer_info") or {}
        if isinstance(info, dict):
            for k in ("email", "name", "phone", "customer_id"):
                if info.get(k):
                    partes.append(str(info.get(k)))
        pm = obj.get("payment_method") or {}
        if isinstance(pm, dict):
            for k in ("reference", "clabe", "auth_code", "last4", "type"):
                if pm.get(k):
                    partes.append("%s=%s" % (k, pm.get(k)))
        if obj.get("customer_id"):
            partes.append(str(obj.get("customer_id")))
    vistos = []
    for p in partes:
        if p not in vistos:
            vistos.append(p)
    return " | ".join(vistos)[:240]


def _centavos_de(obj):
    if not isinstance(obj, dict):
        return 0
    for k in ("amount", "amount_refunded"):
        v = obj.get(k)
        if isinstance(v, bool):
            continue
        if isinstance(v, int):
            return v
        if isinstance(v, float) and v == int(v):
            return int(v)
        if isinstance(v, str) and v.isdigit():
            return int(v)
    return 0


def _moneda_de(obj):
    if isinstance(obj, dict) and obj.get("currency"):
        return str(obj.get("currency")).upper()
    return "MXN"


def _ids_de_evento(evento):
    tipo = str(evento.get("type") or "")
    data = evento.get("data") or {}
    obj = data.get("object") if isinstance(data, dict) else {}
    if not isinstance(obj, dict):
        obj = {}
    order_id = ""
    charge_id = ""
    objeto = str(obj.get("object") or "")
    if objeto == "order" or tipo.startswith("order."):
        order_id = str(obj.get("id") or "")
        charges = obj.get("charges") or {}
        lista = charges.get("data") if isinstance(charges, dict) else charges
        if isinstance(lista, list) and lista:
            charge_id = str((lista[0] or {}).get("id") or "")
    elif objeto == "charge" or tipo.startswith("charge."):
        charge_id = str(obj.get("id") or "")
        order_id = str(obj.get("order_id") or "")
    return tipo, obj, order_id, charge_id


def _orden_desde_api(order_id, charge_id, llave):
    if order_id:
        return consultar_orden(order_id, llave)
    if charge_id:
        cargo = consultar_cargo(charge_id, llave)
        oid = str(cargo.get("order_id") or "")
        if oid:
            return consultar_orden(oid, llave)
        return {"id": "", "charges": {"data": [cargo]}, "amount": cargo.get("amount"),
                "currency": cargo.get("currency"), "payment_status": cargo.get("status"),
                "metadata": cargo.get("metadata") or {}, "customer_info": {}}
    raise RuntimeError("el evento no trae order_id ni charge_id")


def _pagado(orden, cargo, tipo, exigir_estado=False):
    estados_ok = {"paid", "charged"}
    st_orden = ""
    st_cargo = ""
    if isinstance(orden, dict):
        st_orden = str(orden.get("payment_status") or orden.get("status") or "").lower()
        if st_orden in estados_ok:
            return True
    if isinstance(cargo, dict):
        st_cargo = str(cargo.get("status") or "").lower()
        if st_cargo == "paid":
            return True
    if exigir_estado:
        return False
    if tipo in EVENTOS_PAGO:
        if st_orden in ("pending_payment", "declined", "expired", "canceled", "cancelled"):
            return False
        if st_cargo in ("declined", "expired", "canceled", "cancelled"):
            return False
        return True
    return False


def _libro_acreditar(cuenta, centavos, concepto, idem, firmar=None):
    ruta = _db_libro()
    if not ruta.is_file():
        return None
    cn = _conectar(ruta)
    try:
        cols = _columnas(cn, "libro_cuentas")
        if not cols:
            return None
        cn.execute("BEGIN IMMEDIATE")
        fila = cn.execute(
            "SELECT * FROM libro_cuentas WHERE numero=? OR usuario=?",
            (cuenta, cuenta.lower()),
        ).fetchone()
        if not fila:
            cn.execute("ROLLBACK")
            return None
        if idem:
            prev = cn.execute(
                "SELECT folio FROM libro_movs WHERE idem=? LIMIT 1", (idem,)
            ).fetchone()
            if prev:
                cn.execute("ROLLBACK")
                return prev["folio"]
        cn.execute(
            "UPDATE libro_cuentas SET saldo_centavos=saldo_centavos+? WHERE numero=?",
            (centavos, fila["numero"]),
        )
        saldo = cn.execute(
            "SELECT saldo_centavos FROM libro_cuentas WHERE numero=?", (fila["numero"],)
        ).fetchone()[0]
        folio = "CNK-" + datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + hashlib.sha256(
            (idem or concepto).encode()
        ).hexdigest()[:10].upper()
        datos = {"folio": folio, "tipo": "ABONO_CONEKTA", "origen": "", "destino": fila["numero"],
                 "centavos": centavos, "concepto": concepto}
        firma = firmar(datos) if firmar else hashlib.sha256(
            json.dumps(datos, sort_keys=True).encode()
        ).hexdigest()
        cn.execute(
            "INSERT INTO libro_movs(folio,tipo,origen,destino,centavos,concepto,"
            "saldo_origen_despues,saldo_destino_despues,idem,creado,firma) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (folio, "ABONO_CONEKTA", "", fila["numero"], centavos, concepto,
             None, saldo, idem or "", _ahora_iso(), firma),
        )
        cn.execute("COMMIT")
        return folio
    except Exception:
        try:
            cn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        cn.close()


def _libro_revertir(cuenta, centavos, concepto, idem, firmar=None):
    ruta = _db_libro()
    if not ruta.is_file():
        return None
    cn = _conectar(ruta)
    try:
        if not _columnas(cn, "libro_cuentas"):
            return None
        cn.execute("BEGIN IMMEDIATE")
        fila = cn.execute(
            "SELECT * FROM libro_cuentas WHERE numero=? OR usuario=?",
            (cuenta, cuenta.lower()),
        ).fetchone()
        if not fila:
            cn.execute("ROLLBACK")
            return None
        if idem:
            prev = cn.execute("SELECT folio FROM libro_movs WHERE idem=? LIMIT 1", (idem,)).fetchone()
            if prev:
                cn.execute("ROLLBACK")
                return prev["folio"]
        actual = int(fila["saldo_centavos"] or 0)
        debitar = centavos if actual >= centavos else actual
        cn.execute(
            "UPDATE libro_cuentas SET saldo_centavos=saldo_centavos-? WHERE numero=?",
            (debitar, fila["numero"]),
        )
        saldo = cn.execute(
            "SELECT saldo_centavos FROM libro_cuentas WHERE numero=?", (fila["numero"],)
        ).fetchone()[0]
        folio = "CNKR-" + datetime.now(timezone.utc).strftime("%Y%m%d") + "-" + hashlib.sha256(
            (idem or concepto).encode()
        ).hexdigest()[:10].upper()
        datos = {"folio": folio, "tipo": "REVERSO_CONEKTA", "origen": fila["numero"], "destino": "",
                 "centavos": debitar, "concepto": concepto}
        firma = firmar(datos) if firmar else hashlib.sha256(
            json.dumps(datos, sort_keys=True).encode()
        ).hexdigest()
        cn.execute(
            "INSERT INTO libro_movs(folio,tipo,origen,destino,centavos,concepto,"
            "saldo_origen_despues,saldo_destino_despues,idem,creado,firma) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (folio, "REVERSO_CONEKTA", fila["numero"], "", debitar, concepto,
             saldo, None, idem or "", _ahora_iso(), firma),
        )
        cn.execute("COMMIT")
        return folio
    except Exception:
        try:
            cn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        cn.close()


def _rmv_acreditar(cn, cuenta, centavos, moneda, concepto, folio, encrypt, decrypt, firma_hmac):
    fila = cn.execute("SELECT * FROM cuentas WHERE numero_cuenta=?", (cuenta,)).fetchone()
    if not fila:
        cn.execute(
            "INSERT INTO cuentas(numero_cuenta,beneficiario_encrypted,saldo_encrypted,moneda,activa,created_at) "
            "VALUES (?,?,?,?,1,?)",
            (cuenta, encrypt(cuenta) if encrypt else cuenta, _guardar_saldo(0, encrypt), moneda, _ahora_iso()),
        )
        fila = cn.execute("SELECT * FROM cuentas WHERE numero_cuenta=?", (cuenta,)).fetchone()
    pesos = _saldo_pesos(fila["saldo_encrypted"], decrypt)
    nuevo = round(pesos + (centavos / 100.0), 2)
    cn.execute("UPDATE cuentas SET saldo_encrypted=? WHERE numero_cuenta=?",
               (_guardar_saldo(nuevo, encrypt), cuenta))
    cols = _columnas(cn, "transacciones")
    ts = _ahora_iso()
    datos_firma = {"folio": folio, "tipo": "ABONO_CONEKTA", "cuenta": cuenta,
                   "centavos": centavos, "moneda": moneda, "ts": ts}
    firma = firma_hmac(datos_firma) if firma_hmac else hashlib.sha256(
        json.dumps(datos_firma, sort_keys=True).encode()
    ).hexdigest()
    campos = {"folio": folio, "tipo": "ABONO_CONEKTA", "estado": "CONFIRMADA",
              "firma_digital": firma, "created_at": ts}
    if "timestamp_utc" in cols:
        campos["timestamp_utc"] = ts
    enc = encrypt or _identidad
    if "origen_encrypted" in cols:
        campos["origen_encrypted"] = enc("CONEKTA")
    if "destino_encrypted" in cols:
        campos["destino_encrypted"] = enc(cuenta)
    if "monto_encrypted" in cols:
        campos["monto_encrypted"] = enc("%.2f" % (centavos / 100.0))
    if "concepto_encrypted" in cols:
        campos["concepto_encrypted"] = enc(concepto)
    nombres = ",".join(campos)
    marcas = ",".join("?" * len(campos))
    cn.execute("INSERT INTO transacciones (" + nombres + ") VALUES (" + marcas + ")",
               tuple(campos.values()))
    return nuevo


def _rmv_revertir(cn, cuenta, centavos, moneda, concepto, folio, encrypt, decrypt, firma_hmac):
    fila = cn.execute("SELECT * FROM cuentas WHERE numero_cuenta=?", (cuenta,)).fetchone()
    if not fila:
        return None
    pesos = _saldo_pesos(fila["saldo_encrypted"], decrypt)
    nuevo = round(pesos - (centavos / 100.0), 2)
    cn.execute("UPDATE cuentas SET saldo_encrypted=? WHERE numero_cuenta=?",
               (_guardar_saldo(nuevo, encrypt), cuenta))
    cols = _columnas(cn, "transacciones")
    ts = _ahora_iso()
    datos_firma = {"folio": folio, "tipo": "REVERSO_CONEKTA", "cuenta": cuenta,
                   "centavos": centavos, "ts": ts}
    firma = firma_hmac(datos_firma) if firma_hmac else hashlib.sha256(
        json.dumps(datos_firma, sort_keys=True).encode()
    ).hexdigest()
    campos = {"folio": folio, "tipo": "REVERSO_CONEKTA", "estado": "CONFIRMADA",
              "firma_digital": firma, "created_at": ts}
    enc = encrypt or _identidad
    if "origen_encrypted" in cols:
        campos["origen_encrypted"] = enc(cuenta)
    if "destino_encrypted" in cols:
        campos["destino_encrypted"] = enc("CONEKTA")
    if "monto_encrypted" in cols:
        campos["monto_encrypted"] = enc("%.2f" % (centavos / 100.0))
    if "concepto_encrypted" in cols:
        campos["concepto_encrypted"] = enc(concepto)
    nombres = ",".join(campos)
    marcas = ",".join("?" * len(campos))
    cn.execute("INSERT INTO transacciones (" + nombres + ") VALUES (" + marcas + ")",
               tuple(campos.values()))
    return nuevo


def _cuenta_en_libro(cuenta):
    ruta = _db_libro()
    if not ruta.is_file():
        return False
    cn = _conectar(ruta)
    try:
        if not _columnas(cn, "libro_cuentas"):
            return False
        fila = cn.execute(
            "SELECT 1 FROM libro_cuentas WHERE numero=? OR usuario=?",
            (cuenta, cuenta.lower()),
        ).fetchone()
        return bool(fila)
    finally:
        cn.close()


def _resolver_cuenta(pedida):
    pedida = (pedida or "").strip()
    return pedida if pedida else CUENTA_MAESTRA


def procesar_evento(evento, encrypt=None, decrypt=None, firma_hmac=None, consultar=None):
    """Aplica un evento ya autenticado. Idempotente por order_id / charge_id / evento_id."""
    tipo, obj, order_id, charge_id = _ids_de_evento(evento)
    evento_id = str(evento.get("id") or "")
    cfg = cargar_config()
    llave = cfg["CONEKTA_PRIVATE_KEY"]
    orden = obj if str(obj.get("object") or "") == "order" or tipo.startswith("order.") else {}
    cargo = obj if str(obj.get("object") or "") == "charge" or tipo.startswith("charge.") else {}

    if consultar:
        remoto = consultar(order_id, charge_id, llave)
        if isinstance(remoto, dict) and remoto.get("object") == "order":
            orden = remoto
            order_id = str(orden.get("id") or order_id)
            charges = orden.get("charges") or {}
            lista = charges.get("data") if isinstance(charges, dict) else []
            if isinstance(lista, list) and lista and not charge_id:
                charge_id = str((lista[0] or {}).get("id") or "")
                cargo = lista[0]
        elif isinstance(remoto, dict):
            cargo = remoto
            charge_id = str(cargo.get("id") or charge_id)
            order_id = str(cargo.get("order_id") or order_id)

    if tipo in EVENTOS_PAGO and not _pagado(orden or obj, cargo or obj, tipo, exigir_estado=bool(consultar)):
        return {"ok": True, "ignorado": True, "motivo": "no_pagado", "tipo": tipo}

    cuenta = _resolver_cuenta(_cuenta_pedida(orden or obj, cargo or obj))
    centavos = _centavos_de(orden) or _centavos_de(cargo) or _centavos_de(obj)
    moneda = _moneda_de(orden) or _moneda_de(cargo) or "MXN"
    pagador = _pagador(orden or obj, cargo or obj)
    livemode = 1 if evento.get("livemode") or (orden or {}).get("livemode") else 0

    cn = _conectar(_db_rmv())
    try:
        asegurar_esquema(cn)
        cn.execute("BEGIN IMMEDIATE")
        if evento_id:
            prev = cn.execute("SELECT * FROM conekta_eventos WHERE evento_id=?", (evento_id,)).fetchone()
            if prev:
                cn.execute("COMMIT")
                return {"ok": True, "duplicado": True, "folio": prev["folio"], "cuenta": prev["cuenta"],
                        "centavos": prev["centavos"]}
        if tipo in EVENTOS_PAGO:
            if order_id:
                prev = cn.execute(
                    "SELECT * FROM conekta_eventos WHERE accion='credito' AND order_id=?",
                    (order_id,),
                ).fetchone()
                if prev:
                    cn.execute("COMMIT")
                    return {"ok": True, "duplicado": True, "folio": prev["folio"], "cuenta": prev["cuenta"],
                            "centavos": prev["centavos"]}
            elif charge_id:
                prev = cn.execute(
                    "SELECT * FROM conekta_eventos WHERE accion='credito' AND charge_id=? AND order_id=''",
                    (charge_id,),
                ).fetchone()
                if prev:
                    cn.execute("COMMIT")
                    return {"ok": True, "duplicado": True, "folio": prev["folio"], "cuenta": prev["cuenta"],
                            "centavos": prev["centavos"]}
            if centavos <= 0:
                cn.execute("ROLLBACK")
                return {"ok": False, "error": "monto_invalido"}
            folio = "CNK-" + (order_id or charge_id or evento_id or hashlib.sha256(os.urandom(8)).hexdigest())[:24]
            concepto = "Conekta %s orden=%s cargo=%s pagador=%s" % (tipo, order_id, charge_id, pagador)
            en_libro = _cuenta_en_libro(cuenta)
            if en_libro:
                _libro_acreditar(cuenta, centavos, concepto, "conekta:" + (order_id or charge_id), None)
            _rmv_acreditar(cn, cuenta, centavos, moneda, concepto, folio, encrypt, decrypt, firma_hmac)
            cn.execute(
                "INSERT INTO conekta_eventos(evento_id,tipo,order_id,charge_id,cuenta,centavos,moneda,"
                "pagador,accion,folio,livemode,creado) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (evento_id, tipo, order_id, charge_id, cuenta, centavos, moneda, pagador,
                 "credito", folio, livemode, _ahora_iso()),
            )
            cn.execute("COMMIT")
            return {"ok": True, "acreditado": True, "folio": folio, "cuenta": cuenta,
                    "centavos": centavos, "moneda": moneda, "libro_interno": en_libro}
        if tipo in EVENTOS_REVERSO:
            prev_credito = None
            if order_id:
                prev_credito = cn.execute(
                    "SELECT * FROM conekta_eventos WHERE accion='credito' AND order_id=?",
                    (order_id,),
                ).fetchone()
            if prev_credito:
                cuenta = prev_credito["cuenta"]
                if not centavos:
                    centavos = int(prev_credito["centavos"])
            folio = "CNKR-" + (evento_id or order_id or charge_id)[:24]
            concepto = "Conekta %s orden=%s cargo=%s" % (tipo, order_id, charge_id)
            if centavos > 0:
                if _cuenta_en_libro(cuenta):
                    _libro_revertir(cuenta, centavos, concepto, "conekta-reverso:" + (evento_id or order_id), None)
                _rmv_revertir(cn, cuenta, centavos, moneda, concepto, folio, encrypt, decrypt, firma_hmac)
            cn.execute(
                "INSERT INTO conekta_eventos(evento_id,tipo,order_id,charge_id,cuenta,centavos,moneda,"
                "pagador,accion,folio,livemode,creado) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (evento_id or folio, tipo, order_id, charge_id, cuenta, centavos, moneda, pagador,
                 "reverso", folio, livemode, _ahora_iso()),
            )
            cn.execute("COMMIT")
            return {"ok": True, "reverso": True, "folio": folio, "cuenta": cuenta, "centavos": centavos}
        cn.execute(
            "INSERT INTO conekta_eventos(evento_id,tipo,order_id,charge_id,cuenta,centavos,moneda,"
            "pagador,accion,folio,livemode,creado) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (evento_id, tipo, order_id, charge_id, cuenta, centavos, moneda, pagador,
             "registro", "", livemode, _ahora_iso()),
        )
        cn.execute("COMMIT")
        return {"ok": True, "registrado": True, "tipo": tipo}
    except sqlite3.IntegrityError:
        try:
            cn.execute("ROLLBACK")
        except Exception:
            pass
        return {"ok": True, "duplicado": True}
    except Exception:
        try:
            cn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        cn.close()


def autenticar_webhook(raw, headers, evento):
    """Devuelve (ok, motivo, consultar_api). consultar_api=True si hay que releer la orden."""
    cfg = cargar_config()
    pem = cfg["CONEKTA_WEBHOOK_PUBLIC_KEY"]
    digest = ""
    if headers:
        digest = headers.get("DIGEST") or headers.get("Digest") or headers.get("digest") or ""
    if pem:
        if verificar_digest(raw, digest, pem):
            return True, "digest", False
        return False, "firma_invalida", False
    if cfg["CONEKTA_PRIVATE_KEY"]:
        return True, "consulta_api", True
    return False, "sin_llaves", False


def crear_orden_conekta(cuenta_rmv, centavos, metodo, nombre="Cliente RMV",
                        correo="pagos@rmv.local", telefono="5500000000",
                        concepto="Abono RMV Capital"):
    cfg = cargar_config()
    llave = cfg["CONEKTA_PRIVATE_KEY"]
    if not llave:
        raise RuntimeError("Falta CONEKTA_PRIVATE_KEY en config_conekta.py o en el entorno")
    centavos = int(centavos)
    if centavos <= 0:
        raise RuntimeError("centavos debe ser un entero positivo")
    cuenta_rmv = (cuenta_rmv or "").strip() or CUENTA_MAESTRA
    cuerpo = {
        "currency": "MXN",
        "customer_info": {"name": nombre, "email": correo, "phone": telefono},
        "line_items": [{"name": concepto, "unit_price": centavos, "quantity": 1}],
        "metadata": {"cuenta_rmv": cuenta_rmv},
    }
    metodo = (metodo or "").lower()
    if metodo == "spei":
        cuerpo["charges"] = [{"payment_method": {"type": "spei"}}]
    elif metodo in ("oxxo", "cash"):
        cuerpo["charges"] = [{"payment_method": {"type": "cash"}}]
    elif metodo in ("tarjeta", "card", "checkout"):
        cuerpo["checkout"] = {
            "type": "HostedPayment",
            "success_url": "https://d-lang-gif.github.io/rmv-capital-sistema/",
            "failure_url": "https://d-lang-gif.github.io/rmv-capital-sistema/",
            "allowed_payment_methods": ["card"],
        }
    else:
        raise RuntimeError("metodo debe ser spei, oxxo o tarjeta")
    return _http_conekta("POST", "/orders", llave, cuerpo)


def instalar_conekta(app, token_requerido=None, encrypt=None, decrypt=None,
                     get_db=None, firma_hmac=None, **_kw):
    from flask import jsonify, request

    if getattr(app, "_rmv_conekta", False) or "conekta_webhook" in app.view_functions:
        return False
    app._rmv_conekta = True

    @app.route("/api/conekta/version", methods=["GET"], endpoint="conekta_version")
    def conekta_version():
        cfg = cargar_config()
        return jsonify({
            "status": "ok",
            "modulo": "conekta_pagos",
            "version": VERSION_CONEKTA,
            "modo": cfg["CONEKTA_MODO"],
            "tiene_llave_privada": bool(cfg["CONEKTA_PRIVATE_KEY"]),
            "tiene_llave_webhook": bool(cfg["CONEKTA_WEBHOOK_PUBLIC_KEY"]),
            "webhook": "/api/conekta/webhook",
            "cuenta_maestra": CUENTA_MAESTRA,
        })

    @app.route("/api/conekta/webhook", methods=["POST"], endpoint="conekta_webhook")
    def conekta_webhook():
        raw = request.get_data(cache=True, as_text=False) or b""
        try:
            evento = json.loads(raw.decode("utf-8"))
        except Exception:
            return jsonify({"error": "json invalido"}), 400
        if not isinstance(evento, dict):
            return jsonify({"error": "evento invalido"}), 400
        ok, motivo, consultar_api = autenticar_webhook(raw, request.headers, evento)
        if not ok:
            return jsonify({"error": "no verificado", "motivo": motivo}), 401

        def _consultar(order_id, charge_id, llave):
            if not llave:
                raise RuntimeError("sin llave privada")
            return _orden_desde_api(order_id, charge_id, llave)

        try:
            with _LOCK:
                resultado = procesar_evento(
                    evento, encrypt=encrypt, decrypt=decrypt, firma_hmac=firma_hmac,
                    consultar=_consultar if consultar_api else None,
                )
        except Exception as e:
            return jsonify({"error": "no se pudo procesar", "detalle": str(e)[:200]}), 500
        status = 200 if resultado.get("ok") else 400
        return jsonify(resultado), status

    def _crear():
        d = request.get_json(silent=True) or {}
        try:
            orden = crear_orden_conekta(
                cuenta_rmv=d.get("cuenta_rmv") or d.get("cuenta") or "",
                centavos=d.get("centavos") or d.get("amount"),
                metodo=d.get("metodo") or "spei",
                nombre=d.get("nombre") or "Cliente RMV",
                correo=d.get("correo") or "pagos@rmv.local",
                telefono=d.get("telefono") or "5500000000",
                concepto=d.get("concepto") or "Abono RMV Capital",
            )
        except Exception as e:
            return jsonify({"error": str(e)[:300]}), 400
        return jsonify({"status": "ok", "orden": orden}), 201

    vista = token_requerido(_crear) if token_requerido else _crear
    app.add_url_rule("/api/conekta/ordenes", endpoint="conekta_ordenes",
                     view_func=vista, methods=["POST"])
    return True
