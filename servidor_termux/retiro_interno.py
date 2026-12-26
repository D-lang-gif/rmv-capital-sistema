#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
RMV Capital · Retiro en efectivo interno RMV (códigos de retiro interno).

Módulo hermano de registro_seguro.py. Se engancha a la app Flask de Termux sin tocar sus rutas:

    from retiro_interno import instalar_retiro_interno
    instalar_retiro_interno(app, token_requerido)

Flujo
  1. Usuario aprobado con sesión: POST /api/retiros/solicitar {monto_centavos, punto?} + Idempotency-Key
     → retiene el monto en el libro interno (BEGIN IMMEDIATE) y crea la solicitud "pendiente".
  2. Admin: GET /api/admin/retiros · POST /api/admin/retiros {folio, accion: autorizar|rechazar, motivo}
     → autorizar deja el retiro listo para que el usuario revele su código; rechazar libera la retención.
  3. Usuario: GET /api/retiros · POST /api/retiros/<folio>/revelar {codigo: TOTP}
     → genera el código (10 dígitos) y el PIN (4 dígitos) y los muestra UNA sola vez.
  4. Punto RMV (admin/operador con rol admin): POST /api/admin/retiros/cobrar {codigo, pin}
     → verifica, marca "cobrado" y asienta el cargo definitivo.

Límites y vigencias: los decide la configuración del servidor (.env.produccion). Si la variable
no está o vale 0, no hay límite / no hay vencimiento / no hay bloqueo por PIN.
  RMV_RETIRO_MAX_POR_RETIRO   máximo por retiro, en pesos MXN
  RMV_RETIRO_MAX_DIARIO      máximo por usuario por día, en pesos MXN
  RMV_RETIRO_VIGENCIA_MIN    minutos de vigencia del código revelado/autorizado
  RMV_RETIRO_CADUCIDAD_H     horas para que caduque una solicitud sin revisar
  RMV_RETIRO_INTENTOS_PIN    intentos de PIN incorrecto antes de bloquear el código
El código y el PIN nunca se guardan ni se registran en claro.
"""
import datetime as _dt
import hashlib
import hmac
import os
import re
import secrets
import sqlite3
import threading
import time
from functools import wraps
from zoneinfo import ZoneInfo

import registro_seguro as RS

VERSION_RETIRO = "1.0.0"
ETIQUETA = "Retiro en efectivo interno RMV"
ACTIVOS = ("pendiente", "autorizado")
ZONA_MX = ZoneInfo("America/Mexico_City")

_LOCK = threading.RLock()


def cargar_env_produccion():
    """Lee .env.produccion (mismas rutas que multipayout) sin pisar variables ya definidas."""
    from pathlib import Path
    prod = Path(os.environ.get("RMV_PROD", str(Path.home() / "rmv_produccion"))).expanduser()
    rmv = Path(os.environ.get("RMV_HOME", str(Path.home() / "rmv_capital"))).expanduser()
    for p in (prod / ".env.produccion", prod / ".env", rmv / ".env.produccion", rmv / ".env"):
        try:
            if not p.is_file():
                continue
            for line in p.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                if line.startswith("export "):
                    line = line[7:].strip()
                k, v = line.split("=", 1)
                k, v = k.strip(), v.strip().strip('"').strip("'")
                if k and k not in os.environ:
                    os.environ[k] = v
        except Exception:
            pass


def _numero_env(nombres):
    """Primer valor definido de la lista. None si no está, está vacío, es 0 o no es válido."""
    from decimal import Decimal, InvalidOperation
    for nombre in nombres:
        crudo = os.environ.get(nombre)
        if crudo is None or str(crudo).strip() == "":
            continue
        try:
            v = Decimal(str(crudo).replace(",", "").replace("$", "").strip())
        except InvalidOperation:
            return None
        if not v.is_finite() or v <= 0:
            return None
        return v
    return None


def limites_config():
    cargar_env_produccion()
    por = _numero_env(("RMV_RETIRO_MAX_POR_RETIRO",))
    if por is None and not (os.environ.get("RMV_RETIRO_MAX_POR_RETIRO") or "").strip():
        viejo = _numero_env(("RMV_RETIRO_MAX_CENTAVOS",))
        por_cent = int(viejo) if viejo is not None else None
    else:
        por_cent = int(por * 100) if por is not None else None
    dia = _numero_env(("RMV_RETIRO_MAX_DIARIO",))
    if dia is None and not (os.environ.get("RMV_RETIRO_MAX_DIARIO") or "").strip():
        viejo = _numero_env(("RMV_RETIRO_DIA_CENTAVOS",))
        dia_cent = int(viejo) if viejo is not None else None
    else:
        dia_cent = int(dia * 100) if dia is not None else None
    vig = _numero_env(("RMV_RETIRO_VIGENCIA_MIN",))
    if vig is None and not (os.environ.get("RMV_RETIRO_VIGENCIA_MIN") or "").strip():
        viejo = _numero_env(("RMV_RETIRO_VIGENCIA_SEG",))
        vig_seg = int(viejo) if viejo is not None else 0
    else:
        vig_seg = int(vig * 60) if vig is not None else 0
    cad = _numero_env(("RMV_RETIRO_CADUCIDAD_H",))
    if cad is None and not (os.environ.get("RMV_RETIRO_CADUCIDAD_H") or "").strip():
        viejo = _numero_env(("RMV_RETIRO_PENDIENTE_SEG",))
        cad_seg = int(viejo) if viejo is not None else 0
    else:
        cad_seg = int(cad * 3600) if cad is not None else 0
    intentos = _numero_env(("RMV_RETIRO_INTENTOS_PIN",))
    limp = os.environ.get("RMV_RETIRO_LIMPIEZA_SEG", "")
    try:
        limpieza = max(5, int(limp)) if str(limp).strip() else 60
    except ValueError:
        limpieza = 60
    return {
        "max_retiro_centavos": por_cent,
        "max_dia_centavos": dia_cent,
        "vigencia_seg": vig_seg,
        "pendiente_seg": cad_seg,
        "intentos_pin": int(intentos) if intentos is not None else 0,
        "limpieza_seg": limpieza,
    }


ESQUEMA = """
CREATE TABLE IF NOT EXISTS retiros(
  id INTEGER PRIMARY KEY,
  folio TEXT UNIQUE NOT NULL,
  usuario TEXT NOT NULL,
  cuenta TEXT NOT NULL,
  centavos INTEGER NOT NULL CHECK (centavos > 0),
  punto TEXT DEFAULT '',
  estado TEXT NOT NULL DEFAULT 'pendiente',
  idem TEXT NOT NULL,
  idem_huella TEXT NOT NULL,
  creado TEXT NOT NULL,
  creado_ts INTEGER NOT NULL,
  dia_mx TEXT NOT NULL,
  resuelto TEXT DEFAULT '',
  resuelto_por TEXT DEFAULT '',
  motivo TEXT DEFAULT '',
  autorizado_ts INTEGER DEFAULT 0,
  revelado INTEGER DEFAULT 0,
  revelado_ts INTEGER DEFAULT 0,
  codigo_idx TEXT DEFAULT '',
  codigo_sal TEXT DEFAULT '',
  codigo_hash TEXT DEFAULT '',
  codigo_expira_ts INTEGER DEFAULT 0,
  intentos INTEGER DEFAULT 0,
  cobrado TEXT DEFAULT '',
  cobrado_por TEXT DEFAULT '',
  mov_folio TEXT DEFAULT '',
  cerrado_ts INTEGER DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS retiros_idem ON retiros(usuario, idem);
CREATE INDEX IF NOT EXISTS retiros_codigo_idx ON retiros(codigo_idx) WHERE codigo_idx <> '';
CREATE INDEX IF NOT EXISTS retiros_usuario ON retiros(usuario, id);
"""


def _columnas(cn, tabla):
    return {r[1] for r in cn.execute("PRAGMA table_info(%s)" % tabla)}


def preparar_esquema(ctx):
    cn = ctx.db()
    try:
        cn.executescript(ESQUEMA)
        if "retenido_centavos" not in _columnas(cn, "libro_cuentas"):
            try:
                cn.execute("ALTER TABLE libro_cuentas ADD COLUMN retenido_centavos INTEGER NOT NULL DEFAULT 0")
            except sqlite3.OperationalError as e:
                if "duplicate column" not in str(e).lower():
                    raise
    finally:
        cn.close()


def _dia_mx(ts=None):
    t = _dt.datetime.fromtimestamp(ts if ts is not None else time.time(), ZONA_MX)
    return t.strftime("%Y-%m-%d")


def _iso_ts(ts):
    if not ts:
        return None
    return _dt.datetime.fromtimestamp(ts, _dt.timezone.utc).isoformat(timespec="seconds")


def _pesos(c):
    return RS._pesos(c)


# ───────────────────────── hashes del código ─────────────────────────
def _idx_codigo(k, codigo):
    return hmac.new(k, b"rmv-retiro-idx|" + codigo.encode(), hashlib.sha256).hexdigest()


def _hash_codigo(k, sal, codigo, pin):
    base = hmac.new(k, b"rmv-retiro|" + codigo.encode() + b"|" + pin.encode(), hashlib.sha256).digest()
    return hashlib.scrypt(base, salt=sal, n=2 ** 14, r=8, p=1, dklen=32, maxmem=128 * 2 ** 14 * 8 * 2).hex()


def _disponible(c):
    return c["saldo_centavos"] - (c["retenido_centavos"] or 0)


def instalar_retiro_interno(app, token_requerido=None, **_kw):
    from flask import request, jsonify, g

    if "ri_version" in app.view_functions or getattr(app, "_rmv_retiro_interno", False):
        return False
    ctx = app.extensions.get("rmv_registro_seguro") if hasattr(app, "extensions") else None
    if ctx is None:
        raise RuntimeError("retiro_interno necesita que registro_seguro esté enganchado antes")
    app._rmv_retiro_interno = True
    preparar_esquema(ctx)
    k_codigo = RS._llave("retiro_codigo_hmac.key")
    class _CfgViva(dict):
        def __getitem__(self, k):
            return limites_config()[k]
    cfg = _CfgViva()

    # ── utilidades ──
    def ip_cliente():
        remoto = request.remote_addr or ""
        cf = request.headers.get("CF-Connecting-IP", "")
        if remoto in ("127.0.0.1", "::1") and cf:
            return cf.strip()[:64]
        return remoto[:64]

    def limitar(nombre, maximo, segundos, extra=""):
        clave = "ri|" + nombre + "|" + ctx.indice(ip_cliente() + "|" + extra)[:32]
        ahora = int(time.time())
        cn = ctx.db()
        try:
            cn.execute("BEGIN IMMEDIATE")
            f = cn.execute("SELECT ventana, cuenta FROM limites WHERE clave=?", (clave,)).fetchone()
            if not f or ahora - f["ventana"] >= segundos:
                cn.execute("INSERT OR REPLACE INTO limites(clave,ventana,cuenta) VALUES (?,?,1)", (clave, ahora))
                ok = True
            elif f["cuenta"] >= maximo:
                ok = False
            else:
                cn.execute("UPDATE limites SET cuenta=cuenta+1 WHERE clave=?", (clave,))
                ok = True
            cn.execute("COMMIT")
        except Exception:
            try:
                cn.execute("ROLLBACK")
            except Exception:
                pass
            ok = True
        finally:
            cn.close()
        return ok

    def err(msg, code, **extra):
        cuerpo = {"status": "error", "error": msg}
        cuerpo.update(extra)
        return jsonify(cuerpo), code

    def cuerpo_json(permitir_vacio=False):
        crudo = request.get_data() or b""
        if len(crudo) > 8192:
            raise ValueError("Solicitud demasiado grande.")
        if permitir_vacio and not crudo.strip():
            return {}
        d = request.get_json(silent=True)
        if not isinstance(d, dict):
            raise ValueError("Se esperaba un cuerpo JSON.")
        return d

    def opciones():
        return ("", 204)

    def _rollback(cn):
        try:
            cn.execute("ROLLBACK")
        except Exception:
            pass

    # ── sesión de usuario aprobado (misma sesión de registro_seguro) ──
    def _sesion_actual():
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return None
        c = RS._leer_acceso(ctx, auth[7:].strip())
        if not c:
            return None
        cn = ctx.db()
        s = cn.execute("SELECT familia FROM sesiones WHERE id=?", (c.get("sid"),)).fetchone()
        viva = s and cn.execute("SELECT 1 FROM sesiones WHERE familia=? AND revocada=0 AND expira>?",
                                (s["familia"], int(time.time()))).fetchone()
        reg = cn.execute("SELECT estado FROM registros WHERE usuario=?", (c.get("u"),)).fetchone()
        cn.close()
        if not viva or not reg or reg["estado"] != "aprobado":
            return None
        return c["u"]

    def requiere_sesion(f):
        @wraps(f)
        def w(*a, **kw):
            if request.method == "OPTIONS":
                return opciones()
            u = _sesion_actual()
            if not u:
                return err("Sesión no válida o vencida.", 401)
            g.rs_usuario = u
            return f(*a, **kw)
        return w

    def solo_admin(f):
        if token_requerido is None:
            @wraps(f)
            def sin(*a, **kw):
                return err("Administración no disponible.", 503)
            return sin

        @wraps(f)
        @token_requerido
        def w(*a, **kw):
            rol = str(getattr(g, "rol", "") or "").lower()
            if rol not in ("admin", "soberano", "administrador"):
                return err("no autorizado", 403)
            return f(*a, **kw)
        return w

    def _admin_nombre():
        return str(getattr(g, "usuario", "") or "admin")

    # ── caducidad: libera retenciones vencidas (dentro de una transacción abierta) ──
    def _liberar(cn, f, nuevo_estado, evento, actor, motivo=""):
        cn.execute("UPDATE libro_cuentas SET retenido_centavos=MAX(0, retenido_centavos-?) WHERE numero=?",
                   (f["centavos"], f["cuenta"]))
        cn.execute("UPDATE retiros SET estado=?, motivo=CASE WHEN ?<>'' THEN ? ELSE motivo END, cerrado_ts=?, "
                   "codigo_idx='', codigo_sal='', codigo_hash='' WHERE id=?",
                   (nuevo_estado, motivo, motivo, int(time.time()), f["id"]))
        ctx.auditar(cn, evento, actor, {"folio": f["folio"], "usuario": f["usuario"],
                                       "monto": _pesos(f["centavos"]), "motivo": motivo})

    def _caducar(cn):
        ahora = int(time.time())
        n = 0
        for f in cn.execute("SELECT * FROM retiros WHERE estado='autorizado' AND codigo_expira_ts>0 AND codigo_expira_ts<=?",
                            (ahora,)).fetchall():
            _liberar(cn, f, "caducado", "retiro_caducado", "sistema", "venció la vigencia del código")
            n += 1
        pendientes = [] if not cfg["pendiente_seg"] else cn.execute(
            "SELECT * FROM retiros WHERE estado='pendiente' AND creado_ts+?<=?",
            (cfg["pendiente_seg"], ahora)).fetchall()
        for f in pendientes:
            _liberar(cn, f, "caducado", "retiro_caducado", "sistema", "la solicitud no fue revisada a tiempo")
            n += 1
        return n

    def limpiar_caducados():
        cn = ctx.db()
        try:
            cn.execute("BEGIN IMMEDIATE")
            n = _caducar(cn)
            cn.execute("COMMIT")
            return n
        except Exception:
            _rollback(cn)
            return 0
        finally:
            cn.close()

    if not os.environ.get("RMV_RETIRO_SIN_HILO"):
        def _bucle():
            while True:
                time.sleep(cfg["limpieza_seg"])
                try:
                    limpiar_caducados()
                except Exception:
                    pass
        threading.Thread(target=_bucle, name="rmv-retiro-limpieza", daemon=True).start()

    def _vista(f, admin=False):
        ahora = int(time.time())
        d = {"folio": f["folio"], "monto": _pesos(f["centavos"]), "monto_centavos": f["centavos"],
             "punto": f["punto"] or "", "estado": f["estado"], "creado": f["creado"],
             "motivo": f["motivo"] or "", "resuelto": f["resuelto"] or None,
             "codigo_expira": _iso_ts(f["codigo_expira_ts"]) if f["estado"] == "autorizado" and f["codigo_expira_ts"] else None,
             "segundos_restantes": max(0, f["codigo_expira_ts"] - ahora) if f["estado"] == "autorizado" and f["codigo_expira_ts"] else None,
             "cobrado": f["cobrado"] or None, "movimiento": f["mov_folio"] or None}
        if admin:
            d.update({"usuario": f["usuario"], "cuenta": f["cuenta"], "resuelto_por": f["resuelto_por"] or None,
                      "cobrado_por": f["cobrado_por"] or None, "intentos_fallidos": f["intentos"],
                      "revelado_por_usuario": bool(f["revelado"])})
        else:
            d["puede_revelar"] = f["estado"] == "autorizado" and not f["revelado"]
            d["codigo_ya_mostrado"] = f["estado"] == "autorizado" and bool(f["revelado"])
        return d

    # ── usuario: solicitar ──
    @app.route("/api/retiros/solicitar", methods=["POST", "OPTIONS"], endpoint="ri_solicitar")
    @requiere_sesion
    def ri_solicitar():
        if not limitar("solicitar", 20, 600, g.rs_usuario):
            return err("Demasiadas solicitudes seguidas. Espera un momento.", 429)
        idem = (request.headers.get("Idempotency-Key") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9._:-]{8,100}", idem):
            return err("Falta el encabezado Idempotency-Key (8 a 100 caracteres).", 400)
        try:
            d = cuerpo_json()
            monto = d.get("monto_centavos")
            if isinstance(monto, bool) or not isinstance(monto, int):
                raise ValueError("monto_centavos debe ser un entero en centavos.")
            if monto <= 0:
                raise ValueError("El monto debe ser mayor que cero.")
            punto = RS._texto(d.get("punto"), 80)
        except ValueError as e:
            return err(str(e), 400)
        huella = RS._sha("%d|%s" % (monto, punto))
        cn = ctx.db()
        try:
            cn.execute("BEGIN IMMEDIATE")
            _caducar(cn)
            previo = cn.execute("SELECT * FROM retiros WHERE usuario=? AND idem=?", (g.rs_usuario, idem)).fetchone()
            if previo:
                cn.execute("COMMIT")
                if not hmac.compare_digest(previo["idem_huella"], huella):
                    return err("Esa Idempotency-Key ya se usó con otros datos.", 409)
                return jsonify({"status": "ok", "repetido": True, "retiro": _vista(previo)}), 200
            if cfg["max_retiro_centavos"] is not None and monto > cfg["max_retiro_centavos"]:
                cn.execute("COMMIT")
                return err("El monto supera el máximo por retiro ($%s MXN)." % _pesos(cfg["max_retiro_centavos"]), 409,
                           maximo_retiro=_pesos(cfg["max_retiro_centavos"]))
            dia = _dia_mx()
            usado = cn.execute("SELECT COALESCE(SUM(centavos),0) FROM retiros WHERE usuario=? AND dia_mx=? "
                               "AND estado IN ('pendiente','autorizado','cobrado')", (g.rs_usuario, dia)).fetchone()[0]
            if cfg["max_dia_centavos"] is not None and usado + monto > cfg["max_dia_centavos"]:
                cn.execute("COMMIT")
                return err("Supera el máximo de retiros por día ($%s MXN)." % _pesos(cfg["max_dia_centavos"]), 409,
                           maximo_dia=_pesos(cfg["max_dia_centavos"]), usado_hoy=_pesos(usado))
            c = cn.execute("SELECT * FROM libro_cuentas WHERE usuario=?", (g.rs_usuario,)).fetchone()
            if not c:
                cn.execute("COMMIT")
                return err("Sin cuenta interna.", 404)
            if _disponible(c) < monto:
                cn.execute("COMMIT")
                return err("Saldo disponible insuficiente.", 409, disponible=_pesos(_disponible(c)))
            cn.execute("UPDATE libro_cuentas SET retenido_centavos=retenido_centavos+? WHERE numero=?", (monto, c["numero"]))
            folio = "RET-" + _dt.datetime.now(ZONA_MX).strftime("%Y%m%d") + "-" + secrets.token_hex(4).upper()
            cn.execute("INSERT INTO retiros(folio,usuario,cuenta,centavos,punto,estado,idem,idem_huella,creado,creado_ts,dia_mx) "
                       "VALUES (?,?,?,?,?,'pendiente',?,?,?,?,?)",
                       (folio, g.rs_usuario, c["numero"], monto, punto, idem, huella, RS._iso(), int(time.time()), dia))
            ctx.auditar(cn, "retiro_solicitado", g.rs_usuario,
                        {"folio": folio, "monto": _pesos(monto), "punto": punto})
            cn.execute("COMMIT")
        except sqlite3.IntegrityError:
            _rollback(cn)
            cn.close()
            return err("Solicitud duplicada.", 409)
        except Exception:
            _rollback(cn)
            cn.close()
            return err("No se pudo registrar la solicitud.", 500)
        f = cn.execute("SELECT * FROM retiros WHERE folio=?", (folio,)).fetchone()
        c = cn.execute("SELECT * FROM libro_cuentas WHERE numero=?", (f["cuenta"],)).fetchone()
        cn.close()
        return jsonify({"status": "ok", "retiro": _vista(f), "disponible": _pesos(_disponible(c)),
                        "retenido": _pesos(c["retenido_centavos"]),
                        "siguiente": "Espera la autorización del administrador."}), 201

    # ── usuario: listar ──
    @app.route("/api/retiros", methods=["GET", "OPTIONS"], endpoint="ri_listar")
    @requiere_sesion
    def ri_listar():
        limpiar_caducados()
        cn = ctx.db()
        filas = cn.execute("SELECT * FROM retiros WHERE usuario=? ORDER BY id DESC LIMIT 100", (g.rs_usuario,)).fetchall()
        c = cn.execute("SELECT * FROM libro_cuentas WHERE usuario=?", (g.rs_usuario,)).fetchone()
        cn.close()
        salida = {"status": "ok", "retiros": [_vista(f) for f in filas],
                  "limites": {"maximo_retiro": _pesos(cfg["max_retiro_centavos"]) if cfg["max_retiro_centavos"] else "sin límite",
                              "maximo_dia": _pesos(cfg["max_dia_centavos"]) if cfg["max_dia_centavos"] else "sin límite",
                              "vigencia_codigo_min": (cfg["vigencia_seg"] // 60) if cfg["vigencia_seg"] else None}}
        if c:
            salida.update({"saldo": _pesos(c["saldo_centavos"]), "retenido": _pesos(c["retenido_centavos"]),
                           "disponible": _pesos(_disponible(c))})
        return jsonify(salida)

    # ── usuario: revelar código una sola vez, con TOTP ──
    @app.route("/api/retiros/<folio>/revelar", methods=["POST", "OPTIONS"], endpoint="ri_revelar")
    @requiere_sesion
    def ri_revelar(folio):
        if not limitar("revelar", 10, 600, g.rs_usuario):
            return err("Demasiados intentos. Espera unos minutos.", 429)
        try:
            d = cuerpo_json()
        except ValueError as e:
            return err(str(e), 400)
        folio = str(folio or "")[:40]
        cn = ctx.db()
        try:
            cn.execute("BEGIN IMMEDIATE")
            _caducar(cn)
            f = cn.execute("SELECT * FROM retiros WHERE folio=? AND usuario=?", (folio, g.rs_usuario)).fetchone()
            if not f:
                cn.execute("COMMIT")
                return err("Retiro no encontrado.", 404)
            if f["estado"] != "autorizado":
                cn.execute("COMMIT")
                return err("Este retiro no está autorizado o ya no está vigente.", 409, estado=f["estado"])
            if f["revelado"]:
                cn.execute("COMMIT")
                return err("El código de este retiro ya se mostró una vez y no se puede volver a ver. "
                           "Si lo perdiste, pide al administrador que lo rechace y solicita otro.", 409,
                           codigo_ya_mostrado=True)
            reg = cn.execute("SELECT * FROM registros WHERE usuario=?", (g.rs_usuario,)).fetchone()
            paso = None
            if reg and reg["totp_cif"] and reg["totp_confirmado"]:
                paso = RS.verificar_totp(RS._aesgcm_descifrar(ctx.k_datos, reg["totp_cif"]), d.get("codigo"),
                                         ultimo_paso=reg["totp_ultimo_paso"])
            if paso is None:
                ctx.auditar(cn, "retiro_revelar_totp_incorrecto", g.rs_usuario, {"folio": folio})
                cn.execute("COMMIT")
                return err("Código de tu app de autenticación incorrecto o ya usado. Espera el siguiente código.", 401)
            cn.execute("UPDATE registros SET totp_ultimo_paso=? WHERE id=?", (paso, reg["id"]))
            for _ in range(50):
                codigo = "".join(str(secrets.randbelow(10)) for _ in range(10))
                idx = _idx_codigo(k_codigo, codigo)
                if not cn.execute("SELECT 1 FROM retiros WHERE codigo_idx=? AND estado='autorizado'", (idx,)).fetchone():
                    break
            pin = "".join(str(secrets.randbelow(10)) for _ in range(4))
            sal = secrets.token_bytes(16)
            ahora = int(time.time())
            expira = (ahora + cfg["vigencia_seg"]) if cfg["vigencia_seg"] else 0
            cn.execute("UPDATE retiros SET revelado=1, revelado_ts=?, codigo_idx=?, codigo_sal=?, codigo_hash=?, "
                       "codigo_expira_ts=?, intentos=0 WHERE id=?",
                       (ahora, idx, sal.hex(), _hash_codigo(k_codigo, sal, codigo, pin), expira, f["id"]))
            ctx.auditar(cn, "retiro_codigo_revelado", g.rs_usuario,
                        {"folio": folio, "monto": _pesos(f["centavos"]), "expira": _iso_ts(expira)})
            cn.execute("COMMIT")
        except Exception:
            _rollback(cn)
            cn.close()
            return err("No se pudo generar el código.", 500)
        cn.close()
        return jsonify({"status": "ok", "folio": folio, "monto": _pesos(f["centavos"]),
                        "codigo_retiro": codigo, "pin": pin, "expira": _iso_ts(expira),
                        "vigencia_min": (cfg["vigencia_seg"] // 60) if cfg["vigencia_seg"] else None, "punto": f["punto"] or "",
                        "importante": "Guárdalo ahora: se muestra una sola vez. Entrégalo solo a la persona del punto RMV."})

    # ── admin: listar y decidir ──
    @app.route("/api/admin/retiros", methods=["GET", "POST", "OPTIONS"], endpoint="ri_admin_retiros")
    @solo_admin
    def ri_admin_retiros():
        if request.method == "OPTIONS":
            return opciones()
        limpiar_caducados()
        cn = ctx.db()
        if request.method == "GET":
            estado = (request.args.get("estado") or "").strip().lower()
            if estado:
                filas = cn.execute("SELECT * FROM retiros WHERE estado=? ORDER BY id DESC LIMIT 500", (estado,)).fetchall()
            else:
                filas = cn.execute("SELECT * FROM retiros ORDER BY id DESC LIMIT 500").fetchall()
            pend = cn.execute("SELECT COUNT(*) FROM retiros WHERE estado='pendiente'").fetchone()[0]
            cn.close()
            return jsonify({"status": "ok", "pendientes": pend, "retiros": [_vista(f, admin=True) for f in filas],
                            })
        try:
            d = cuerpo_json()
            folio = RS._texto(d.get("folio"), 40)
            accion = RS._texto(d.get("accion"), 12).lower()
            motivo = RS._texto(d.get("motivo"), 300)
        except ValueError as e:
            cn.close()
            return err(str(e), 400)
        if accion not in ("autorizar", "rechazar"):
            cn.close()
            return err("accion debe ser autorizar o rechazar", 400)
        quien = _admin_nombre()
        try:
            cn.execute("BEGIN IMMEDIATE")
            _caducar(cn)
            f = cn.execute("SELECT * FROM retiros WHERE folio=?", (folio,)).fetchone()
            if not f:
                cn.execute("COMMIT")
                return err("folio no encontrado", 404)
            if accion == "autorizar":
                if f["estado"] == "autorizado":
                    cn.execute("COMMIT")
                    return jsonify({"status": "ok", "folio": folio, "estado": "autorizado", "aviso": "ya estaba autorizado"})
                if f["estado"] != "pendiente":
                    cn.execute("COMMIT")
                    return err("Solo se autorizan solicitudes pendientes.", 409, estado=f["estado"])
                reg = cn.execute("SELECT estado FROM registros WHERE usuario=?", (f["usuario"],)).fetchone()
                if not reg or reg["estado"] != "aprobado":
                    cn.execute("COMMIT")
                    return err("El usuario ya no está aprobado.", 409)
                ahora = int(time.time())
                # Ventana para revelar: si no lo revela, caduca y se libera la retención.
                cn.execute("UPDATE retiros SET estado='autorizado', resuelto=?, resuelto_por=?, motivo=?, "
                           "autorizado_ts=?, codigo_expira_ts=? WHERE id=?",
                           (RS._iso(), quien, motivo, ahora, (ahora + cfg["vigencia_seg"]) if cfg["vigencia_seg"] else 0, f["id"]))
                ctx.auditar(cn, "retiro_autorizado", quien, {"folio": folio, "usuario": f["usuario"],
                                                            "monto": _pesos(f["centavos"]), "motivo": motivo})
            else:
                if f["estado"] not in ACTIVOS:
                    cn.execute("COMMIT")
                    return err("Solo se rechazan retiros pendientes o autorizados.", 409, estado=f["estado"])
                _liberar(cn, f, "rechazado", "retiro_rechazado", quien, motivo or "rechazado por el administrador")
                cn.execute("UPDATE retiros SET resuelto=?, resuelto_por=? WHERE id=?", (RS._iso(), quien, f["id"]))
            cn.execute("COMMIT")
        except Exception:
            _rollback(cn)
            cn.close()
            return err("No se pudo actualizar el retiro.", 500)
        f = cn.execute("SELECT * FROM retiros WHERE folio=?", (folio,)).fetchone()
        cn.close()
        return jsonify({"status": "ok", "retiro": _vista(f, admin=True)})

    # ── punto RMV: cobrar ──
    @app.route("/api/admin/retiros/cobrar", methods=["POST", "OPTIONS"], endpoint="ri_admin_cobrar")
    @solo_admin
    def ri_admin_cobrar():
        if request.method == "OPTIONS":
            return opciones()
        if not limitar("cobrar", 30, 600):
            return err("Demasiados intentos desde esta conexión. Espera unos minutos.", 429)
        try:
            d = cuerpo_json()
        except ValueError as e:
            return err(str(e), 400)
        codigo = re.sub(r"\s+", "", str(d.get("codigo") or ""))
        pin = re.sub(r"\s+", "", str(d.get("pin") or ""))
        if not re.fullmatch(r"\d{10}", codigo) or not re.fullmatch(r"\d{4}", pin):
            return err("El código debe tener 10 dígitos y el PIN 4 dígitos.", 400)
        quien = _admin_nombre()
        idx = _idx_codigo(k_codigo, codigo)
        cn = ctx.db()
        try:
            cn.execute("BEGIN IMMEDIATE")
            _caducar(cn)
            f = cn.execute("SELECT * FROM retiros WHERE codigo_idx=? AND estado='autorizado' ORDER BY id DESC LIMIT 1",
                           (idx,)).fetchone()
            if not f:
                ctx.auditar(cn, "retiro_cobro_rechazado", quien, {"causa": "codigo_no_vigente"})
                cn.execute("COMMIT")
                return err("Código no válido o ya no vigente.", 404)
            esperado = _hash_codigo(k_codigo, bytes.fromhex(f["codigo_sal"]), codigo, pin)
            if not hmac.compare_digest(esperado, f["codigo_hash"]):
                intentos = f["intentos"] + 1
                if cfg["intentos_pin"] and intentos >= cfg["intentos_pin"]:
                    _liberar(cn, f, "bloqueado", "retiro_bloqueado_intentos", quien,
                             "bloqueado tras %d intentos fallidos" % intentos)
                    cn.execute("UPDATE retiros SET intentos=? WHERE id=?", (intentos, f["id"]))
                    cn.execute("COMMIT")
                    return err("Código bloqueado tras %d intentos fallidos. La retención se liberó." % cfg["intentos_pin"], 423)
                cn.execute("UPDATE retiros SET intentos=? WHERE id=?", (intentos, f["id"]))
                ctx.auditar(cn, "retiro_cobro_pin_incorrecto", quien, {"folio": f["folio"], "intentos": intentos})
                cn.execute("COMMIT")
                return err("PIN incorrecto.", 401, intentos_restantes=(cfg["intentos_pin"] - intentos) if cfg["intentos_pin"] else None)
            c = cn.execute("SELECT * FROM libro_cuentas WHERE numero=?", (f["cuenta"],)).fetchone()
            if not c or c["saldo_centavos"] < f["centavos"] or (c["retenido_centavos"] or 0) < f["centavos"]:
                cn.execute("COMMIT")
                return err("El libro interno no cuadra con la retención; no se cobró.", 409)
            cn.execute("UPDATE libro_cuentas SET saldo_centavos=saldo_centavos-?, retenido_centavos=retenido_centavos-? "
                       "WHERE numero=?", (f["centavos"], f["centavos"], f["cuenta"]))
            saldo = cn.execute("SELECT saldo_centavos FROM libro_cuentas WHERE numero=?", (f["cuenta"],)).fetchone()[0]
            mov = "INT-" + RS._ahora().strftime("%Y%m%d") + "-" + secrets.token_hex(5).upper()
            concepto = "Retiro en efectivo en punto RMV " + f["folio"]
            datos = {"folio": mov, "tipo": "RETIRO_EFECTIVO_PUNTO_RMV", "origen": f["cuenta"], "destino": "",
                     "centavos": f["centavos"], "concepto": concepto}
            cn.execute("INSERT INTO libro_movs(folio,tipo,origen,destino,centavos,concepto,saldo_origen_despues,"
                       "saldo_destino_despues,idem,creado,firma) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                       (mov, datos["tipo"], f["cuenta"], "", f["centavos"], concepto, saldo, None,
                        "retiro:" + f["folio"], RS._iso(), ctx.firmar_mov(datos)))
            cn.execute("UPDATE retiros SET estado='cobrado', cobrado=?, cobrado_por=?, mov_folio=?, cerrado_ts=?, "
                       "codigo_idx='', codigo_sal='', codigo_hash='' WHERE id=? AND estado='autorizado'",
                       (RS._iso(), quien, mov, int(time.time()), f["id"]))
            ctx.auditar(cn, "retiro_cobrado", quien, {"folio": f["folio"], "usuario": f["usuario"],
                                                     "monto": _pesos(f["centavos"]), "movimiento": mov,
                                                     "punto": f["punto"] or ""})
            cn.execute("COMMIT")
        except sqlite3.IntegrityError:
            _rollback(cn)
            cn.close()
            return err("Este retiro ya fue cobrado.", 409)
        except Exception:
            _rollback(cn)
            cn.close()
            return err("No se pudo registrar el cobro.", 500)
        cn.close()
        return jsonify({"status": "ok", "folio": f["folio"], "usuario": f["usuario"], "monto": _pesos(f["centavos"]),
                        "estado": "cobrado", "movimiento": mov, "saldo_usuario": _pesos(saldo),
                        "entregar_efectivo": _pesos(f["centavos"]), "etiqueta": ETIQUETA})

    @app.route("/api/retiros/version", methods=["GET", "OPTIONS"], endpoint="ri_version")
    def ri_version():
        if request.method == "OPTIONS":
            return opciones()
        c = limites_config()
        return jsonify({"status": "ok", "modulo": "retiro_interno", "version": VERSION_RETIRO,
                        "libro": "interno RMV",
                        "configuracion": {
                            "RMV_RETIRO_MAX_POR_RETIRO": _pesos(c["max_retiro_centavos"]) if c["max_retiro_centavos"] else "sin límite",
                            "RMV_RETIRO_MAX_DIARIO": _pesos(c["max_dia_centavos"]) if c["max_dia_centavos"] else "sin límite",
                            "RMV_RETIRO_VIGENCIA_MIN": (c["vigencia_seg"] // 60) if c["vigencia_seg"] else "sin vencimiento",
                            "RMV_RETIRO_CADUCIDAD_H": (c["pendiente_seg"] // 3600) if c["pendiente_seg"] else "sin caducidad",
                            "RMV_RETIRO_INTENTOS_PIN": c["intentos_pin"] if c["intentos_pin"] else "sin bloqueo",
                        }})

    # Respuestas de retiros nunca en caché (también si el registro no puso encabezados).
    @app.after_request
    def _ri_no_store(resp):
        p = request.path or ""
        if p.startswith("/api/retiros") or p.startswith("/api/admin/retiros"):
            resp.headers["Cache-Control"] = "no-store"
            resp.headers["Pragma"] = "no-cache"
        return resp

    return True
