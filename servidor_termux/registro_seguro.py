#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
RMV Capital · Registro seguro de usuarios y libro interno RMV (modo real interno).

Se engancha a la app Flask que ya corre en Termux (API 3.1.0) sin tocar sus rutas:

    from registro_seguro import instalar_registro_seguro
    instalar_registro_seguro(app, token_requerido)

Rutas nuevas
  GET  /api/registro/reto                 reto de prueba de trabajo (anti-bots)
  POST /api/registro                      alta en estado "pendiente"
  POST /api/registro/2fa/alta             genera secreto TOTP (una sola vez por alta)
  POST /api/registro/2fa/verificar        confirma el TOTP con un código de 6 dígitos
  GET  /api/registro/estado               estado de la propia solicitud (folio + token de alta)
  POST /api/sesion                        usuario + contraseña + TOTP → token 15 min + refresh
  POST /api/sesion/refresh                rota el refresh y entrega token nuevo
  POST /api/sesion/salir                  revoca la sesión
  GET  /api/admin/registros               lista (solo admin/soberano con el token actual)
  POST /api/admin/registros               {"folio","accion":"aprobar"|"rechazar","motivo"}
  GET  /api/admin/auditoria               bitácora encadenada + verificación
  POST /api/admin/libro/abono             abono interno RMV (asiento del administrador)
  GET  /api/libro/cuenta                  cuenta y saldo interno del usuario con sesión
  GET  /api/libro/movimientos             movimientos internos del usuario
  POST /api/libro/transferir              movimiento entre usuarios RMV aprobados

Sin dependencias nuevas: scrypt/PBKDF2 de hashlib, TOTP RFC 6238 en Python puro,
AES-GCM de la biblioteca estándar? No: se usa 'cryptography' o 'pycryptodome', que la
API ya usa. El libro interno RMV NO mueve dinero de bancos externos ni emite CEP.
"""
import base64
import datetime as _dt
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import struct
import threading
import time
import unicodedata
from decimal import Decimal, InvalidOperation
from functools import wraps
from pathlib import Path

VERSION_REGISTRO = "1.0.0"
VERSION_RMV = "3.2.0"  # versión de RMV Capital (portal, app y API)
PORTAL = "https://d-lang-gif.github.io"
ACCESO_SEG = 15 * 60
REFRESH_SEG = 7 * 24 * 3600
ALTA_SEG = 30 * 60
RETO_SEG = 10 * 60
POW_DIFICULTAD = int(os.environ.get("RMV_REGISTRO_POW", "16"))  # bits en cero al inicio del SHA-256
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 15, 8, 1
PBKDF2_ITER = 600_000

_LOCK = threading.RLock()


# ───────────────────────── utilidades ─────────────────────────
def _ahora():
    return _dt.datetime.now(_dt.timezone.utc)


def _iso(t=None):
    return (t or _ahora()).isoformat(timespec="seconds")


def _b64u(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _b64u_dec(s):
    s = str(s)
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _sha(t):
    if isinstance(t, str):
        t = t.encode("utf-8")
    return hashlib.sha256(t).hexdigest()


def _rutas_base():
    rmv = Path(os.environ.get("RMV_HOME", str(Path.home() / "rmv_capital"))).expanduser()
    prod = Path(os.environ.get("RMV_PROD", str(Path.home() / "rmv_produccion"))).expanduser()
    return rmv, prod


def _escribir_privado(ruta, datos):
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(ruta.parent, 0o700)
    except OSError:
        pass
    fd = os.open(str(ruta), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(datos)
    os.chmod(ruta, 0o600)


def _llave(nombre, n=32):
    """Lee o crea una llave aleatoria en ~/rmv_produccion/keys (permisos 600)."""
    _, prod = _rutas_base()
    carpeta = Path(os.environ.get("RMV_REGISTRO_KEYS", str(prod / "keys"))).expanduser()
    ruta = carpeta / nombre
    if not ruta.exists():
        try:
            _escribir_privado(ruta, secrets.token_bytes(n))
        except FileExistsError:
            pass
    datos = ruta.read_bytes()
    if len(datos) < n:
        raise RuntimeError("llave %s inválida" % nombre)
    try:
        os.chmod(ruta, 0o600)
    except OSError:
        pass
    return datos[:n] if nombre.endswith(".key") else datos


# ───────────────────────── cifrado AES-GCM ─────────────────────────
def _aesgcm_cifrar(llave, claro, aad=b"rmv-registro"):
    nonce = secrets.token_bytes(12)
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        ct = AESGCM(llave).encrypt(nonce, claro, aad)
    except ImportError:
        from Crypto.Cipher import AES
        c = AES.new(llave, AES.MODE_GCM, nonce=nonce)
        c.update(aad)
        datos, tag = c.encrypt_and_digest(claro)
        ct = datos + tag
    return "gcm1:" + base64.b64encode(nonce + ct).decode()


def _aesgcm_descifrar(llave, txt, aad=b"rmv-registro"):
    if txt is None or txt == "":
        return ""
    if not str(txt).startswith("gcm1:"):
        raise ValueError("formato cifrado desconocido")
    raw = base64.b64decode(txt[5:])
    nonce, ct = raw[:12], raw[12:]
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return AESGCM(llave).decrypt(nonce, ct, aad).decode("utf-8")
    except ImportError:
        from Crypto.Cipher import AES
        c = AES.new(llave, AES.MODE_GCM, nonce=nonce)
        c.update(aad)
        return c.decrypt_and_verify(ct[:-16], ct[-16:]).decode("utf-8")


# ───────────────────────── contraseñas ─────────────────────────
def hash_password(clave):
    sal = secrets.token_bytes(16)
    try:
        h = hashlib.scrypt(clave.encode("utf-8"), salt=sal, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P,
                           dklen=32, maxmem=128 * SCRYPT_N * SCRYPT_R * 2)
        return "scrypt$%d$%d$%d$%s$%s" % (SCRYPT_N, SCRYPT_R, SCRYPT_P, _b64u(sal), _b64u(h))
    except (AttributeError, ValueError, MemoryError):
        h = hashlib.pbkdf2_hmac("sha256", clave.encode("utf-8"), sal, PBKDF2_ITER, 32)
        return "pbkdf2_sha256$%d$%s$%s" % (PBKDF2_ITER, _b64u(sal), _b64u(h))


def verificar_password(clave, guardado):
    try:
        partes = str(guardado).split("$")
        if partes[0] == "scrypt":
            n, r, p = int(partes[1]), int(partes[2]), int(partes[3])
            sal, esperado = _b64u_dec(partes[4]), _b64u_dec(partes[5])
            h = hashlib.scrypt(clave.encode("utf-8"), salt=sal, n=n, r=r, p=p, dklen=len(esperado),
                               maxmem=128 * n * r * 2)
        elif partes[0] == "pbkdf2_sha256":
            it = int(partes[1])
            sal, esperado = _b64u_dec(partes[2]), _b64u_dec(partes[3])
            h = hashlib.pbkdf2_hmac("sha256", clave.encode("utf-8"), sal, it, len(esperado))
        else:
            return False
        return hmac.compare_digest(h, esperado)
    except Exception:
        return False


_HASH_SENUELO = None


def _senuelo():
    global _HASH_SENUELO
    if _HASH_SENUELO is None:
        _HASH_SENUELO = hash_password(secrets.token_hex(12))
    return _HASH_SENUELO


# ───────────────────────── TOTP RFC 6238 (Python puro) ─────────────────────────
def totp(secreto_b32, t=None, paso=30, digitos=6, algoritmo="sha1"):
    s = re.sub(r"\s+", "", secreto_b32).upper()
    s += "=" * (-len(s) % 8)
    llave = base64.b32decode(s)
    contador = int((time.time() if t is None else t) // paso)
    msg = struct.pack(">Q", contador)
    h = hmac.new(llave, msg, getattr(hashlib, algoritmo)).digest()
    o = h[-1] & 0x0F
    codigo = (struct.unpack(">I", h[o:o + 4])[0] & 0x7FFFFFFF) % (10 ** digitos)
    return str(codigo).zfill(digitos)


def verificar_totp(secreto_b32, codigo, t=None, ventana=1, ultimo_paso=-1):
    """Devuelve el paso aceptado o None. No acepta reutilizar un paso ya usado."""
    codigo = re.sub(r"\s+", "", str(codigo or ""))
    if not re.fullmatch(r"\d{6}", codigo):
        return None
    ahora = time.time() if t is None else t
    actual = int(ahora // 30)
    for d in range(-ventana, ventana + 1):
        paso = actual + d
        if paso <= (ultimo_paso if ultimo_paso is not None else -1):
            continue
        if hmac.compare_digest(totp(secreto_b32, paso * 30), codigo):
            return paso
    return None


# ───────────────────────── validación ─────────────────────────
USUARIO_RE = re.compile(r"^[a-z0-9._-]{3,24}$")
RESERVADOS = {"admin", "adminf", "administrador", "soberano", "root", "static-sync", "rmv", "sistema"}
CURP_RE = re.compile(r"^[A-Z]{4}\d{6}[HM][A-Z]{5}[A-Z0-9]\d$")
CORREO_RE = re.compile(r"^[^\s@]{1,64}@[^\s@]+\.[^\s@]{2,}$")
COMUNES = {"1234567890", "contrasena", "contraseña", "password", "password123", "qwertyuiop",
           "rmvcapital", "12345678910", "0987654321"}


def _texto(v, maximo):
    if v is None:
        return ""
    if not isinstance(v, str):
        raise ValueError("formato inválido")
    v = unicodedata.normalize("NFC", v).strip()
    if len(v) > maximo or any(ord(c) < 32 for c in v):
        raise ValueError("texto inválido o demasiado largo")
    return v


def validar_password(clave, usuario):
    if not isinstance(clave, str) or len(clave) < 10 or len(clave) > 128:
        return "La contraseña debe tener entre 10 y 128 caracteres."
    clases = sum(bool(re.search(p, clave)) for p in (r"[a-záéíóúñ]", r"[A-ZÁÉÍÓÚÑ]", r"\d", r"[^\w\s]"))
    if clases < 3:
        return "La contraseña debe combinar al menos 3 de: minúsculas, mayúsculas, números y símbolos."
    if clave.lower() in COMUNES or (usuario and usuario in clave.lower()):
        return "La contraseña es demasiado fácil de adivinar."
    return None


def _cargar_env_produccion():
    """Lee .env.produccion (mismas rutas que multipayout) sin pisar variables ya definidas."""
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


def _transfer_max_diario_centavos():
    """RMV_TRANSFER_MAX_DIARIO en pesos MXN. Sin variable, vacía o 0 = sin límite."""
    _cargar_env_produccion()
    crudo = (os.environ.get("RMV_TRANSFER_MAX_DIARIO") or "").strip()
    if not crudo:
        return None
    try:
        v = Decimal(crudo.replace(",", "").replace("$", ""))
    except InvalidOperation:
        return None
    if not v.is_finite() or v <= 0:
        return None
    return int(v * 100)


def _centavos(monto):
    try:
        d = Decimal(str(monto).replace(",", "").strip())
    except (InvalidOperation, AttributeError):
        raise ValueError("monto inválido")
    if not d.is_finite() or d <= 0 or d > Decimal("10000000"):
        raise ValueError("monto inválido")
    if d != d.quantize(Decimal("0.01")):
        raise ValueError("el monto admite máximo 2 decimales")
    return int(d * 100)


def _pesos(c):
    return "%d.%02d" % (c // 100, c % 100) if c >= 0 else "-%d.%02d" % (-c // 100, -c % 100)


# ───────────────────────── base de datos ─────────────────────────
ESQUEMA = """
CREATE TABLE IF NOT EXISTS registros(
  id INTEGER PRIMARY KEY,
  folio TEXT UNIQUE NOT NULL,
  usuario TEXT UNIQUE NOT NULL,
  nombre TEXT NOT NULL,
  correo_cif TEXT DEFAULT '',
  telefono_cif TEXT DEFAULT '',
  curp_cif TEXT DEFAULT '',
  password_hash TEXT NOT NULL,
  totp_cif TEXT DEFAULT '',
  totp_confirmado INTEGER DEFAULT 0,
  totp_ultimo_paso INTEGER DEFAULT -1,
  alta_token_hash TEXT NOT NULL,
  alta_expira INTEGER NOT NULL,
  estado TEXT NOT NULL DEFAULT 'pendiente',
  motivo TEXT DEFAULT '',
  fallos INTEGER DEFAULT 0,
  bloqueado_hasta INTEGER DEFAULT 0,
  bloqueos INTEGER DEFAULT 0,
  ip_hash TEXT DEFAULT '',
  creado TEXT NOT NULL,
  revisado TEXT DEFAULT '',
  revisado_por TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS sesiones(
  id INTEGER PRIMARY KEY,
  usuario TEXT NOT NULL,
  refresh_hash TEXT UNIQUE NOT NULL,
  familia TEXT NOT NULL,
  expira INTEGER NOT NULL,
  revocada INTEGER DEFAULT 0,
  creado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS retos(
  reto TEXT PRIMARY KEY,
  expira INTEGER NOT NULL,
  usado INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS limites(
  clave TEXT PRIMARY KEY,
  ventana INTEGER NOT NULL,
  cuenta INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS libro_cuentas(
  numero TEXT PRIMARY KEY,
  usuario TEXT UNIQUE NOT NULL,
  saldo_centavos INTEGER NOT NULL DEFAULT 0 CHECK (saldo_centavos >= 0),
  creado TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS libro_movs(
  id INTEGER PRIMARY KEY,
  folio TEXT UNIQUE NOT NULL,
  tipo TEXT NOT NULL,
  origen TEXT DEFAULT '',
  destino TEXT DEFAULT '',
  centavos INTEGER NOT NULL,
  concepto TEXT DEFAULT '',
  saldo_origen_despues INTEGER,
  saldo_destino_despues INTEGER,
  idem TEXT DEFAULT '',
  creado TEXT NOT NULL,
  firma TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS libro_idem ON libro_movs(origen, idem) WHERE idem <> '';
CREATE TABLE IF NOT EXISTS auditoria(
  id INTEGER PRIMARY KEY,
  ts TEXT NOT NULL,
  evento TEXT NOT NULL,
  actor TEXT NOT NULL,
  detalle TEXT NOT NULL,
  prev_hash TEXT NOT NULL,
  hash TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS auditoria_no_update BEFORE UPDATE ON auditoria
BEGIN SELECT RAISE(ABORT, 'bitacora de solo agregado'); END;
CREATE TRIGGER IF NOT EXISTS auditoria_no_delete BEFORE DELETE ON auditoria
BEGIN SELECT RAISE(ABORT, 'bitacora de solo agregado'); END;
"""


class Contexto:
    def __init__(self):
        rmv, _ = _rutas_base()
        self.db_path = Path(os.environ.get("RMV_REGISTRO_DB", str(rmv / "db" / "registro_seguro.db"))).expanduser()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.k_datos = _llave("registro_datos_aes.key")
        self.k_sesion = _llave("registro_sesion_hmac.key")
        self.k_indice = _llave("registro_indice_hmac.key")
        cn = self.db()
        cn.executescript(ESQUEMA)
        cn.commit()
        cn.close()
        try:
            os.chmod(self.db_path, 0o600)
        except OSError:
            pass

    def db(self):
        cn = sqlite3.connect(str(self.db_path), timeout=15, isolation_level=None)
        cn.row_factory = sqlite3.Row
        cn.execute("PRAGMA journal_mode=WAL")
        cn.execute("PRAGMA foreign_keys=ON")
        cn.execute("PRAGMA busy_timeout=15000")
        return cn

    def indice(self, texto):
        return hmac.new(self.k_indice, str(texto).encode(), hashlib.sha256).hexdigest()

    def auditar(self, cn, evento, actor, detalle):
        detalle = json.dumps(detalle, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        fila = cn.execute("SELECT hash FROM auditoria ORDER BY id DESC LIMIT 1").fetchone()
        prev = fila["hash"] if fila else "0" * 64
        ts = _iso()
        h = _sha(prev + "|" + ts + "|" + evento + "|" + actor + "|" + detalle)
        cn.execute("INSERT INTO auditoria(ts,evento,actor,detalle,prev_hash,hash) VALUES (?,?,?,?,?,?)",
                   (ts, evento, actor, detalle, prev, h))

    def firmar_mov(self, datos):
        return hmac.new(self.k_sesion, json.dumps(datos, sort_keys=True, separators=(",", ":")).encode(),
                        hashlib.sha256).hexdigest()


def verificar_auditoria(cn):
    prev = "0" * 64
    n = 0
    for f in cn.execute("SELECT * FROM auditoria ORDER BY id ASC"):
        if f["prev_hash"] != prev:
            return False, n
        h = _sha(prev + "|" + f["ts"] + "|" + f["evento"] + "|" + f["actor"] + "|" + f["detalle"])
        if not hmac.compare_digest(h, f["hash"]):
            return False, n
        prev = f["hash"]
        n += 1
    return True, n


# ───────────────────────── tokens de sesión ─────────────────────────
def _firmar_acceso(ctx, usuario, sid):
    ahora = int(time.time())
    cuerpo = {"u": usuario, "sid": sid, "typ": "acceso", "iat": ahora, "exp": ahora + ACCESO_SEG,
              "jti": secrets.token_hex(8)}
    p = _b64u(json.dumps(cuerpo, separators=(",", ":")).encode())
    firma = _b64u(hmac.new(ctx.k_sesion, ("rmv1." + p).encode(), hashlib.sha256).digest())
    return "rmv1." + p + "." + firma, ahora + ACCESO_SEG


def _leer_acceso(ctx, tok):
    try:
        pre, p, firma = tok.split(".")
        if pre != "rmv1":
            return None
        esperada = _b64u(hmac.new(ctx.k_sesion, ("rmv1." + p).encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(firma, esperada):
            return None
        c = json.loads(_b64u_dec(p))
        if c.get("typ") != "acceso" or int(c.get("exp", 0)) < time.time():
            return None
        return c
    except Exception:
        return None


def _pow_ok(reto, nonce, dificultad):
    h = hashlib.sha256((reto + ":" + str(nonce)).encode()).digest()
    bits = int.from_bytes(h, "big")
    return bits >> (256 - dificultad) == 0


# ───────────────────────── enganche ─────────────────────────
def instalar_registro_seguro(app, token_requerido=None, **_kw):
    from flask import request, jsonify, g

    if "rs_registro" in app.view_functions or getattr(app, "_rmv_registro_seguro", False):
        return False
    app._rmv_registro_seguro = True
    ctx = Contexto()
    app.extensions = getattr(app, "extensions", {})
    app.extensions["rmv_registro_seguro"] = ctx

    def ip_cliente():
        # Detrás del túnel de Cloudflare la IP real viene en CF-Connecting-IP; cloudflared conecta desde 127.0.0.1.
        remoto = request.remote_addr or ""
        cf = request.headers.get("CF-Connecting-IP", "")
        if remoto in ("127.0.0.1", "::1") and cf:
            return cf.strip()[:64]
        return remoto[:64]

    def limitar(nombre, maximo, segundos, extra=""):
        clave = nombre + "|" + ctx.indice(ip_cliente() + "|" + extra)[:32]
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
            cn.execute("DELETE FROM limites WHERE ventana < ?", (ahora - 86400,))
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

    def cuerpo_json():
        d = request.get_json(silent=True)
        if not isinstance(d, dict):
            raise ValueError("Se esperaba un cuerpo JSON.")
        if len(request.get_data() or b"") > 16384:
            raise ValueError("Solicitud demasiado grande.")
        return d

    def opciones():
        return ("", 204)

    # ── encabezados de seguridad (idempotente) ──
    if not getattr(app, "_rmv_encabezados_seguridad", False):
        app._rmv_encabezados_seguridad = True

        @app.after_request
        def _rmv_encabezados(resp):
            h = resp.headers
            h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
            h.setdefault("X-Content-Type-Options", "nosniff")
            h.setdefault("X-Frame-Options", "DENY")
            h.setdefault("Referrer-Policy", "no-referrer")
            h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(), payment=(), usb=()")
            h.setdefault("Cross-Origin-Resource-Policy", "same-site")
            if (request.path or "").startswith("/api/"):
                h.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'; base-uri 'none'")
                h.setdefault("Cache-Control", "no-store")
            return resp

    # ── reto de prueba de trabajo ──
    @app.route("/api/registro/reto", methods=["GET", "OPTIONS"], endpoint="rs_reto")
    def rs_reto():
        if request.method == "OPTIONS":
            return opciones()
        if not limitar("reto", 30, 600):
            return err("Demasiadas solicitudes. Espera unos minutos.", 429)
        expira = int(time.time()) + RETO_SEG
        azar = secrets.token_urlsafe(18)
        base = "%d.%d.%s" % (expira, POW_DIFICULTAD, azar)
        firma = _b64u(hmac.new(ctx.k_sesion, ("reto|" + base).encode(), hashlib.sha256).digest())[:32]
        return jsonify({"status": "ok", "reto": base + "." + firma, "dificultad": POW_DIFICULTAD,
                        "algoritmo": "sha256", "expira": expira})

    def _reto_valido(cn, reto, nonce):
        try:
            expira, dif, azar, firma = str(reto).split(".")
            base = "%d.%d.%s" % (int(expira), int(dif), azar)
        except Exception:
            return False
        esperada = _b64u(hmac.new(ctx.k_sesion, ("reto|" + base).encode(), hashlib.sha256).digest())[:32]
        if not hmac.compare_digest(firma, esperada) or int(expira) < time.time():
            return False
        if int(dif) < POW_DIFICULTAD or not _pow_ok(reto, nonce, int(dif)):
            return False
        cn.execute("DELETE FROM retos WHERE expira < ?", (int(time.time()),))
        try:
            cn.execute("INSERT INTO retos(reto,expira,usado) VALUES (?,?,1)", (_sha(reto), int(expira)))
        except sqlite3.IntegrityError:
            return False  # reto ya usado
        return True

    # ── alta ──
    @app.route("/api/registro", methods=["POST", "OPTIONS"], endpoint="rs_registro")
    def rs_registro():
        if request.method == "OPTIONS":
            return opciones()
        if not limitar("registro", 5, 3600):
            return err("Demasiados registros desde esta conexión. Intenta más tarde.", 429)
        try:
            d = cuerpo_json()
            nombre = _texto(d.get("nombre"), 80)
            usuario = _texto(d.get("usuario"), 24).lower()
            correo = _texto(d.get("correo"), 120).lower()
            telefono = re.sub(r"\D", "", _texto(d.get("telefono"), 20))
            curp = _texto(d.get("curp"), 18).upper()
        except ValueError as e:
            return err(str(e), 400)
        clave = d.get("password")
        if len(nombre) < 3:
            return err("Escribe tu nombre completo.", 400)
        if not USUARIO_RE.match(usuario) or usuario in RESERVADOS:
            return err("El usuario debe tener de 3 a 24 caracteres: minúsculas, números, punto, guion o guion bajo.", 400)
        problema = validar_password(clave, usuario)
        if problema:
            return err(problema, 400)
        if correo and not CORREO_RE.match(correo):
            return err("Revisa tu correo electrónico.", 400)
        if telefono and len(telefono) != 10:
            return err("El teléfono debe tener 10 dígitos.", 400)
        if curp and not CURP_RE.match(curp):
            return err("Revisa tu CURP: son 18 caracteres.", 400)
        if d.get("acepta_terminos") is not True:
            return err("Debes aceptar los términos y condiciones.", 400)
        cn = ctx.db()
        try:
            cn.execute("BEGIN IMMEDIATE")
            if not _reto_valido(cn, d.get("reto"), d.get("nonce")):
                cn.execute("ROLLBACK")
                return err("La verificación anti-bots no es válida o ya se usó. Vuelve a intentarlo.", 400,
                           codigo="RETO_INVALIDO")
            if cn.execute("SELECT 1 FROM registros WHERE usuario=?", (usuario,)).fetchone():
                cn.execute("ROLLBACK")
                return err("Ese usuario no está disponible.", 409)
            folio = "REG-" + _ahora().strftime("%Y%m%d") + "-" + secrets.token_hex(4).upper()
            token_alta = secrets.token_urlsafe(32)
            cn.execute(
                "INSERT INTO registros(folio,usuario,nombre,correo_cif,telefono_cif,curp_cif,password_hash,"
                "alta_token_hash,alta_expira,estado,ip_hash,creado) VALUES (?,?,?,?,?,?,?,?,?,'pendiente',?,?)",
                (folio, usuario, nombre,
                 _aesgcm_cifrar(ctx.k_datos, correo.encode()) if correo else "",
                 _aesgcm_cifrar(ctx.k_datos, telefono.encode()) if telefono else "",
                 _aesgcm_cifrar(ctx.k_datos, curp.encode()) if curp else "",
                 hash_password(clave), _sha(token_alta), int(time.time()) + ALTA_SEG,
                 ctx.indice(ip_cliente())[:24], _iso()))
            ctx.auditar(cn, "registro_creado", usuario, {"folio": folio})
            cn.execute("COMMIT")
        except Exception:
            try:
                cn.execute("ROLLBACK")
            except Exception:
                pass
            cn.close()
            return err("No se pudo guardar el registro.", 500)
        cn.close()
        return jsonify({"status": "ok", "folio": folio, "estado": "pendiente", "token_alta": token_alta,
                        "siguiente": "POST /api/registro/2fa/alta",
                        "aviso": "Tu registro queda pendiente de aprobación del administrador."}), 201

    def _fila_alta(cn, d):
        folio = _texto(d.get("folio"), 40)
        tok = d.get("token_alta")
        if not isinstance(tok, str) or not tok:
            return None
        f = cn.execute("SELECT * FROM registros WHERE folio=?", (folio,)).fetchone()
        if not f or not hmac.compare_digest(f["alta_token_hash"], _sha(tok)):
            return None
        if f["alta_expira"] < time.time() and not f["totp_confirmado"]:
            return None
        return f

    @app.route("/api/registro/2fa/alta", methods=["POST", "OPTIONS"], endpoint="rs_2fa_alta")
    def rs_2fa_alta():
        if request.method == "OPTIONS":
            return opciones()
        if not limitar("2fa", 20, 600):
            return err("Demasiados intentos. Espera unos minutos.", 429)
        try:
            d = cuerpo_json()
        except ValueError as e:
            return err(str(e), 400)
        cn = ctx.db()
        try:
            cn.execute("BEGIN IMMEDIATE")
            f = _fila_alta(cn, d)
            if not f:
                cn.execute("ROLLBACK")
                return err("Folio o token de alta inválido o vencido.", 401)
            if f["totp_confirmado"]:
                cn.execute("ROLLBACK")
                return err("El segundo factor ya quedó activado.", 409)
            if f["totp_cif"] and not d.get("reiniciar"):
                secreto = _aesgcm_descifrar(ctx.k_datos, f["totp_cif"])
            else:
                secreto = base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")
                cn.execute("UPDATE registros SET totp_cif=? WHERE id=?",
                           (_aesgcm_cifrar(ctx.k_datos, secreto.encode()), f["id"]))
                ctx.auditar(cn, "2fa_secreto_generado", f["usuario"], {"folio": f["folio"]})
            cn.execute("COMMIT")
        except Exception:
            try:
                cn.execute("ROLLBACK")
            except Exception:
                pass
            cn.close()
            return err("No se pudo preparar el segundo factor.", 500)
        cn.close()
        from urllib.parse import quote
        uri = "otpauth://totp/%s?secret=%s&issuer=%s&algorithm=SHA1&digits=6&period=30" % (
            quote("RMV Capital:" + f["usuario"]), secreto, quote("RMV Capital"))
        return jsonify({"status": "ok", "folio": f["folio"], "secreto": secreto, "otpauth_uri": uri,
                        "digitos": 6, "periodo": 30,
                        "siguiente": "POST /api/registro/2fa/verificar con {folio, token_alta, codigo}"})

    @app.route("/api/registro/2fa/verificar", methods=["POST", "OPTIONS"], endpoint="rs_2fa_verificar")
    def rs_2fa_verificar():
        if request.method == "OPTIONS":
            return opciones()
        if not limitar("2fa", 20, 600):
            return err("Demasiados intentos. Espera unos minutos.", 429)
        try:
            d = cuerpo_json()
        except ValueError as e:
            return err(str(e), 400)
        cn = ctx.db()
        try:
            cn.execute("BEGIN IMMEDIATE")
            f = _fila_alta(cn, d)
            if not f or not f["totp_cif"]:
                cn.execute("ROLLBACK")
                return err("Folio o token de alta inválido, o falta generar el segundo factor.", 401)
            if f["totp_confirmado"]:
                cn.execute("ROLLBACK")
                return jsonify({"status": "ok", "folio": f["folio"], "totp": "confirmado", "estado": f["estado"]})
            paso = verificar_totp(_aesgcm_descifrar(ctx.k_datos, f["totp_cif"]), d.get("codigo"))
            if paso is None:
                ctx.auditar(cn, "2fa_codigo_incorrecto", f["usuario"], {"folio": f["folio"]})
                cn.execute("COMMIT")
                return err("Código incorrecto. Revisa la hora de tu teléfono e intenta con el código actual.", 400)
            cn.execute("UPDATE registros SET totp_confirmado=1 WHERE id=?", (f["id"],))
            ctx.auditar(cn, "2fa_confirmado", f["usuario"], {"folio": f["folio"]})
            cn.execute("COMMIT")
        except Exception:
            try:
                cn.execute("ROLLBACK")
            except Exception:
                pass
            cn.close()
            return err("No se pudo verificar el código.", 500)
        cn.close()
        return jsonify({"status": "ok", "folio": f["folio"], "totp": "confirmado", "estado": "pendiente",
                        "aviso": "Segundo factor activado. Tu registro queda pendiente de aprobación del administrador."})

    @app.route("/api/registro/estado", methods=["POST", "OPTIONS"], endpoint="rs_estado")
    def rs_estado():
        if request.method == "OPTIONS":
            return opciones()
        if not limitar("estado", 60, 600):
            return err("Demasiadas consultas.", 429)
        try:
            d = cuerpo_json()
        except ValueError as e:
            return err(str(e), 400)
        cn = ctx.db()
        f = cn.execute("SELECT * FROM registros WHERE folio=?", (_texto(d.get("folio"), 40),)).fetchone()
        tok = d.get("token_alta")
        cn.close()
        if not f or not isinstance(tok, str) or not hmac.compare_digest(f["alta_token_hash"], _sha(tok)):
            return err("Folio o token inválido.", 401)
        return jsonify({"status": "ok", "folio": f["folio"], "usuario": f["usuario"], "estado": f["estado"],
                        "totp_confirmado": bool(f["totp_confirmado"]), "motivo": f["motivo"] or ""})

    # ── sesión ──
    def _emitir_sesion(cn, usuario, familia=None):
        refresh = secrets.token_urlsafe(48)
        familia = familia or secrets.token_hex(12)
        cur = cn.execute("INSERT INTO sesiones(usuario,refresh_hash,familia,expira,creado) VALUES (?,?,?,?,?)",
                         (usuario, _sha(refresh), familia, int(time.time()) + REFRESH_SEG, _iso()))
        acceso, exp = _firmar_acceso(ctx, usuario, cur.lastrowid)
        return {"status": "ok", "token": acceso, "tipo": "Bearer", "expira_en": ACCESO_SEG,
                "refresh": refresh, "refresh_expira_en": REFRESH_SEG, "usuario": usuario}

    def _bloqueo_seg(bloqueos):
        return min(60 * (2 ** max(0, bloqueos - 1)), 24 * 3600)

    @app.route("/api/sesion", methods=["POST", "OPTIONS"], endpoint="rs_sesion")
    def rs_sesion():
        if request.method == "OPTIONS":
            return opciones()
        if not limitar("sesion", 20, 600):
            return err("Demasiados intentos desde esta conexión. Espera unos minutos.", 429)
        try:
            d = cuerpo_json()
            usuario = _texto(d.get("usuario"), 24).lower()
        except ValueError as e:
            return err(str(e), 400)
        clave = d.get("password") if isinstance(d.get("password"), str) else ""
        cn = ctx.db()
        try:
            cn.execute("BEGIN IMMEDIATE")
            f = cn.execute("SELECT * FROM registros WHERE usuario=?", (usuario,)).fetchone()
            ahora = int(time.time())
            if f and f["bloqueado_hasta"] > ahora:
                cn.execute("ROLLBACK")
                return err("Cuenta bloqueada temporalmente por intentos fallidos.", 429,
                           reintentar_en=f["bloqueado_hasta"] - ahora)
            ok_clave = verificar_password(clave[:128], f["password_hash"] if f else _senuelo())
            paso = None
            if f and ok_clave and f["totp_confirmado"]:
                paso = verificar_totp(_aesgcm_descifrar(ctx.k_datos, f["totp_cif"]), d.get("codigo"),
                                      ultimo_paso=f["totp_ultimo_paso"])
            if not f or not ok_clave or paso is None:
                if f:
                    fallos = f["fallos"] + 1
                    if fallos >= 5:
                        bloqueos = f["bloqueos"] + 1
                        hasta = ahora + _bloqueo_seg(bloqueos)
                        cn.execute("UPDATE registros SET fallos=0, bloqueos=?, bloqueado_hasta=? WHERE id=?",
                                   (bloqueos, hasta, f["id"]))
                        ctx.auditar(cn, "sesion_bloqueo", usuario, {"segundos": hasta - ahora})
                    else:
                        cn.execute("UPDATE registros SET fallos=? WHERE id=?", (fallos, f["id"]))
                    ctx.auditar(cn, "sesion_fallida", usuario, {})
                else:
                    ctx.auditar(cn, "sesion_fallida", "desconocido", {"usuario_hash": ctx.indice(usuario)[:16]})
                cn.execute("COMMIT")
                return err("Usuario, contraseña o código incorrectos.", 401)
            if f["estado"] != "aprobado":
                cn.execute("COMMIT")
                msg = {"pendiente": "Tu registro sigue pendiente de aprobación del administrador.",
                       "rechazado": "Tu registro no fue aprobado."}.get(f["estado"], "Tu cuenta no está activa.")
                return err(msg, 403, estado=f["estado"])
            cn.execute("UPDATE registros SET fallos=0, bloqueos=0, bloqueado_hasta=0, totp_ultimo_paso=? WHERE id=?",
                       (paso, f["id"]))
            salida = _emitir_sesion(cn, usuario)
            ctx.auditar(cn, "sesion_iniciada", usuario, {})
            cn.execute("COMMIT")
        except Exception:
            try:
                cn.execute("ROLLBACK")
            except Exception:
                pass
            cn.close()
            return err("No se pudo iniciar sesión.", 500)
        cn.close()
        return jsonify(salida)

    @app.route("/api/sesion/refresh", methods=["POST", "OPTIONS"], endpoint="rs_refresh")
    def rs_refresh():
        if request.method == "OPTIONS":
            return opciones()
        if not limitar("refresh", 60, 600):
            return err("Demasiadas solicitudes.", 429)
        try:
            d = cuerpo_json()
        except ValueError as e:
            return err(str(e), 400)
        r = d.get("refresh")
        if not isinstance(r, str) or len(r) < 20:
            return err("Refresh inválido.", 401)
        cn = ctx.db()
        try:
            cn.execute("BEGIN IMMEDIATE")
            s = cn.execute("SELECT * FROM sesiones WHERE refresh_hash=?", (_sha(r),)).fetchone()
            if not s:
                cn.execute("ROLLBACK")
                return err("Refresh inválido.", 401)
            if s["revocada"]:
                # Reuso de un refresh ya rotado: posible robo → se revoca toda la familia.
                cn.execute("UPDATE sesiones SET revocada=1 WHERE familia=?", (s["familia"],))
                ctx.auditar(cn, "refresh_reutilizado", s["usuario"], {})
                cn.execute("COMMIT")
                return err("Sesión revocada. Vuelve a iniciar sesión.", 401)
            if s["expira"] < time.time():
                cn.execute("ROLLBACK")
                return err("Sesión vencida. Vuelve a iniciar sesión.", 401)
            reg = cn.execute("SELECT estado FROM registros WHERE usuario=?", (s["usuario"],)).fetchone()
            if not reg or reg["estado"] != "aprobado":
                cn.execute("UPDATE sesiones SET revocada=1 WHERE familia=?", (s["familia"],))
                cn.execute("COMMIT")
                return err("Tu cuenta no está activa.", 403)
            cn.execute("UPDATE sesiones SET revocada=1 WHERE id=?", (s["id"],))
            salida = _emitir_sesion(cn, s["usuario"], s["familia"])
            ctx.auditar(cn, "sesion_renovada", s["usuario"], {})
            cn.execute("COMMIT")
        except Exception:
            try:
                cn.execute("ROLLBACK")
            except Exception:
                pass
            cn.close()
            return err("No se pudo renovar la sesión.", 500)
        cn.close()
        return jsonify(salida)

    def _sesion_actual():
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return None
        c = _leer_acceso(ctx, auth[7:].strip())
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

    @app.route("/api/sesion/salir", methods=["POST", "OPTIONS"], endpoint="rs_salir")
    def rs_salir():
        if request.method == "OPTIONS":
            return opciones()
        auth = request.headers.get("Authorization", "")
        c = _leer_acceso(ctx, auth[7:].strip()) if auth.startswith("Bearer ") else None
        if not c:
            return err("Sesión no válida.", 401)
        cn = ctx.db()
        s = cn.execute("SELECT familia FROM sesiones WHERE id=?", (c.get("sid"),)).fetchone()
        if s:
            cn.execute("UPDATE sesiones SET revocada=1 WHERE familia=?", (s["familia"],))
        ctx.auditar(cn, "sesion_cerrada", c.get("u", ""), {})
        cn.commit()
        cn.close()
        return jsonify({"status": "ok"})

    # ── administración ──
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

    def _resumen(f):
        return {"folio": f["folio"], "usuario": f["usuario"], "nombre": f["nombre"], "estado": f["estado"],
                "totp_confirmado": bool(f["totp_confirmado"]), "creado": f["creado"],
                "revisado": f["revisado"] or None, "revisado_por": f["revisado_por"] or None,
                "motivo": f["motivo"] or None}

    @app.route("/api/admin/registros", methods=["GET", "POST", "OPTIONS"], endpoint="rs_admin_registros")
    @solo_admin
    def rs_admin_registros():
        if request.method == "OPTIONS":
            return opciones()
        cn = ctx.db()
        if request.method == "GET":
            estado = (request.args.get("estado") or "").strip().lower()
            folio = (request.args.get("folio") or "").strip()
            if folio:
                f = cn.execute("SELECT * FROM registros WHERE folio=?", (folio,)).fetchone()
                if not f:
                    cn.close()
                    return err("folio no encontrado", 404)
                det = _resumen(f)
                for campo in ("correo", "telefono", "curp"):
                    try:
                        det[campo] = _aesgcm_descifrar(ctx.k_datos, f[campo + "_cif"])
                    except Exception:
                        det[campo] = ""
                cn.close()
                return jsonify({"status": "ok", "registro": det})
            if estado:
                filas = cn.execute("SELECT * FROM registros WHERE estado=? ORDER BY id DESC LIMIT 500",
                                   (estado,)).fetchall()
            else:
                filas = cn.execute("SELECT * FROM registros ORDER BY id DESC LIMIT 500").fetchall()
            pend = cn.execute("SELECT COUNT(*) FROM registros WHERE estado='pendiente'").fetchone()[0]
            cn.close()
            return jsonify({"status": "ok", "pendientes": pend, "registros": [_resumen(f) for f in filas]})
        try:
            d = cuerpo_json()
            folio = _texto(d.get("folio"), 40)
            accion = _texto(d.get("accion"), 12).lower()
            motivo = _texto(d.get("motivo"), 300)
        except ValueError as e:
            cn.close()
            return err(str(e), 400)
        if accion not in ("aprobar", "rechazar"):
            cn.close()
            return err("accion debe ser aprobar o rechazar", 400)
        quien = str(getattr(g, "usuario", "") or "admin")
        try:
            cn.execute("BEGIN IMMEDIATE")
            f = cn.execute("SELECT * FROM registros WHERE folio=?", (folio,)).fetchone()
            if not f:
                cn.execute("ROLLBACK")
                return err("folio no encontrado", 404)
            if accion == "aprobar":
                if not f["totp_confirmado"]:
                    cn.execute("ROLLBACK")
                    return err("El usuario todavía no confirma su segundo factor (2FA).", 409)
                if f["estado"] == "aprobado":
                    cn.execute("ROLLBACK")
                    return jsonify({"status": "ok", "folio": folio, "estado": "aprobado", "aviso": "ya estaba aprobado"})
                cn.execute("UPDATE registros SET estado='aprobado', motivo='', revisado=?, revisado_por=? WHERE id=?",
                           (_iso(), quien, f["id"]))
                if not cn.execute("SELECT 1 FROM libro_cuentas WHERE usuario=?", (f["usuario"],)).fetchone():
                    numero = "RMV-INT-" + secrets.token_hex(4).upper()
                    cn.execute("INSERT INTO libro_cuentas(numero,usuario,saldo_centavos,creado) VALUES (?,?,0,?)",
                               (numero, f["usuario"], _iso()))
                ctx.auditar(cn, "registro_aprobado", quien, {"folio": folio, "usuario": f["usuario"]})
            else:
                cn.execute("UPDATE registros SET estado='rechazado', motivo=?, revisado=?, revisado_por=? WHERE id=?",
                           (motivo, _iso(), quien, f["id"]))
                cn.execute("UPDATE sesiones SET revocada=1 WHERE usuario=?", (f["usuario"],))
                ctx.auditar(cn, "registro_rechazado", quien, {"folio": folio, "usuario": f["usuario"], "motivo": motivo})
            cn.execute("COMMIT")
        except Exception:
            try:
                cn.execute("ROLLBACK")
            except Exception:
                pass
            cn.close()
            return err("No se pudo actualizar el registro.", 500)
        f = cn.execute("SELECT * FROM registros WHERE folio=?", (folio,)).fetchone()
        cuenta = cn.execute("SELECT numero FROM libro_cuentas WHERE usuario=?", (f["usuario"],)).fetchone()
        cn.close()
        salida = {"status": "ok", "folio": folio, "estado": f["estado"]}
        if cuenta:
            salida["cuenta_interna"] = cuenta["numero"]
        return jsonify(salida)

    @app.route("/api/admin/auditoria", methods=["GET", "OPTIONS"], endpoint="rs_admin_auditoria")
    @solo_admin
    def rs_admin_auditoria():
        if request.method == "OPTIONS":
            return opciones()
        cn = ctx.db()
        ok, n = verificar_auditoria(cn)
        filas = [dict(r) for r in cn.execute("SELECT * FROM auditoria ORDER BY id DESC LIMIT 200")]
        cn.close()
        return jsonify({"status": "ok", "cadena_integra": ok, "eventos_verificados": n, "ultimos": filas})

    # ── libro interno RMV (solo entre usuarios RMV; nunca bancos externos) ──
    def _mov(cn, tipo, origen, destino, centavos, concepto, idem=""):
        folio = "INT-" + _ahora().strftime("%Y%m%d") + "-" + secrets.token_hex(5).upper()
        so = sd = None
        if origen:
            so = cn.execute("SELECT saldo_centavos FROM libro_cuentas WHERE numero=?", (origen,)).fetchone()[0]
        if destino:
            sd = cn.execute("SELECT saldo_centavos FROM libro_cuentas WHERE numero=?", (destino,)).fetchone()[0]
        datos = {"folio": folio, "tipo": tipo, "origen": origen, "destino": destino, "centavos": centavos,
                 "concepto": concepto}
        cn.execute("INSERT INTO libro_movs(folio,tipo,origen,destino,centavos,concepto,saldo_origen_despues,"
                   "saldo_destino_despues,idem,creado,firma) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                   (folio, tipo, origen, destino, centavos, concepto, so, sd, idem, _iso(), ctx.firmar_mov(datos)))
        return folio

    @app.route("/api/admin/libro/abono", methods=["POST", "OPTIONS"], endpoint="rs_admin_abono")
    @solo_admin
    def rs_admin_abono():
        if request.method == "OPTIONS":
            return opciones()
        try:
            d = cuerpo_json()
            usuario = _texto(d.get("usuario"), 24).lower()
            centavos = _centavos(d.get("monto"))
            concepto = _texto(d.get("concepto"), 140) or "Abono interno RMV"
        except ValueError as e:
            return err(str(e), 400)
        cn = ctx.db()
        try:
            cn.execute("BEGIN IMMEDIATE")
            c = cn.execute("SELECT * FROM libro_cuentas WHERE usuario=?", (usuario,)).fetchone()
            if not c:
                cn.execute("ROLLBACK")
                return err("El usuario no tiene cuenta interna (¿ya fue aprobado?).", 404)
            cn.execute("UPDATE libro_cuentas SET saldo_centavos=saldo_centavos+? WHERE numero=?", (centavos, c["numero"]))
            folio = _mov(cn, "ABONO_INTERNO_RMV", "", c["numero"], centavos, concepto)
            ctx.auditar(cn, "libro_abono_interno", str(getattr(g, "usuario", "") or "admin"),
                        {"folio": folio, "usuario": usuario, "monto": _pesos(centavos)})
            cn.execute("COMMIT")
        except Exception:
            try:
                cn.execute("ROLLBACK")
            except Exception:
                pass
            cn.close()
            return err("No se pudo registrar el abono.", 500)
        saldo = cn.execute("SELECT saldo_centavos FROM libro_cuentas WHERE numero=?", (c["numero"],)).fetchone()[0]
        cn.close()
        return jsonify({"status": "ok", "folio": folio, "tipo": "ABONO_INTERNO_RMV", "saldo": _pesos(saldo),
                        "etiqueta": "Comprobante interno RMV (no es CEP de Banxico)"})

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

    @app.route("/api/libro/cuenta", methods=["GET", "OPTIONS"], endpoint="rs_libro_cuenta")
    @requiere_sesion
    def rs_libro_cuenta():
        cn = ctx.db()
        c = cn.execute("SELECT * FROM libro_cuentas WHERE usuario=?", (g.rs_usuario,)).fetchone()
        cn.close()
        if not c:
            return err("Sin cuenta interna.", 404)
        return jsonify({"status": "ok", "usuario": g.rs_usuario, "cuenta": c["numero"],
                        "saldo": _pesos(c["saldo_centavos"]), "moneda": "MXN",
                        "libro": "Libro interno RMV (modo real interno; no es cuenta bancaria)"})

    @app.route("/api/libro/movimientos", methods=["GET", "OPTIONS"], endpoint="rs_libro_movs")
    @requiere_sesion
    def rs_libro_movs():
        cn = ctx.db()
        c = cn.execute("SELECT numero FROM libro_cuentas WHERE usuario=?", (g.rs_usuario,)).fetchone()
        if not c:
            cn.close()
            return err("Sin cuenta interna.", 404)
        filas = cn.execute("SELECT * FROM libro_movs WHERE origen=? OR destino=? ORDER BY id DESC LIMIT 100",
                           (c["numero"], c["numero"])).fetchall()
        cn.close()
        movs = []
        for m in filas:
            entra = m["destino"] == c["numero"]
            movs.append({"folio": m["folio"], "tipo": m["tipo"], "sentido": "entrada" if entra else "salida",
                         "monto": _pesos(m["centavos"]), "concepto": m["concepto"], "creado": m["creado"],
                         "contraparte": (m["origen"] if entra else m["destino"]) or "RMV",
                         "etiqueta": "Comprobante interno RMV"})
        return jsonify({"status": "ok", "cuenta": c["numero"], "movimientos": movs})

    @app.route("/api/libro/transferir", methods=["POST", "OPTIONS"], endpoint="rs_libro_transferir")
    @requiere_sesion
    def rs_libro_transferir():
        if not limitar("transferir", 30, 600, g.rs_usuario):
            return err("Demasiados movimientos seguidos. Espera un momento.", 429)
        try:
            d = cuerpo_json()
            destino_txt = _texto(d.get("destino"), 40)
            centavos = _centavos(d.get("monto"))
            concepto = _texto(d.get("concepto"), 140) or "Movimiento interno RMV"
            idem = _texto(d.get("idempotencia") or request.headers.get("Idempotency-Key"), 80)
        except ValueError as e:
            return err(str(e), 400)
        cn = ctx.db()
        try:
            cn.execute("BEGIN IMMEDIATE")
            o = cn.execute("SELECT * FROM libro_cuentas WHERE usuario=?", (g.rs_usuario,)).fetchone()
            dst = cn.execute(
                "SELECT lc.* FROM libro_cuentas lc JOIN registros r ON r.usuario=lc.usuario "
                "WHERE (lc.usuario=? OR lc.numero=?) AND r.estado='aprobado'",
                (destino_txt.lower(), destino_txt.upper())).fetchone()
            if not o or not dst:
                cn.execute("ROLLBACK")
                return err("La cuenta destino no existe o no está aprobada.", 404)
            if dst["numero"] == o["numero"]:
                cn.execute("ROLLBACK")
                return err("No puedes mover saldo a tu misma cuenta.", 400)
            if idem:
                previo = cn.execute("SELECT * FROM libro_movs WHERE origen=? AND idem=?", (o["numero"], idem)).fetchone()
                if previo:
                    cn.execute("ROLLBACK")
                    return jsonify({"status": "ok", "folio": previo["folio"], "repetido": True})
            # Retiro interno RMV: el saldo retenido por retiros en curso no se puede transferir.
            _retenido = o["retenido_centavos"] if "retenido_centavos" in o.keys() else 0
            tope = _transfer_max_diario_centavos()
            if tope is not None:
                desde = _iso(_ahora() - _dt.timedelta(days=1))
                movido = cn.execute(
                    "SELECT COALESCE(SUM(centavos),0) FROM libro_movs WHERE origen=? AND tipo='TRANSFERENCIA_INTERNA_RMV' "
                    "AND creado>=?", (o["numero"], desde)).fetchone()[0]
                if movido + centavos > tope:
                    cn.execute("ROLLBACK")
                    return err("Límite diario de transferencias internas configurado en el servidor (RMV_TRANSFER_MAX_DIARIO).", 409)
            if o["saldo_centavos"] - (_retenido or 0) < centavos:
                cn.execute("ROLLBACK")
                return err("Saldo insuficiente.", 409)
            cn.execute("UPDATE libro_cuentas SET saldo_centavos=saldo_centavos-? WHERE numero=?", (centavos, o["numero"]))
            cn.execute("UPDATE libro_cuentas SET saldo_centavos=saldo_centavos+? WHERE numero=?", (centavos, dst["numero"]))
            folio = _mov(cn, "TRANSFERENCIA_INTERNA_RMV", o["numero"], dst["numero"], centavos, concepto, idem)
            ctx.auditar(cn, "libro_transferencia_interna", g.rs_usuario,
                        {"folio": folio, "destino": dst["numero"], "monto": _pesos(centavos)})
            cn.execute("COMMIT")
        except sqlite3.IntegrityError:
            try:
                cn.execute("ROLLBACK")
            except Exception:
                pass
            cn.close()
            return err("Movimiento duplicado.", 409)
        except Exception:
            try:
                cn.execute("ROLLBACK")
            except Exception:
                pass
            cn.close()
            return err("No se pudo registrar el movimiento.", 500)
        saldo = cn.execute("SELECT saldo_centavos FROM libro_cuentas WHERE numero=?", (o["numero"],)).fetchone()[0]
        cn.close()
        return jsonify({"status": "ok", "folio": folio, "tipo": "TRANSFERENCIA_INTERNA_RMV",
                        "monto": _pesos(centavos), "saldo": _pesos(saldo),
                        "etiqueta": "Comprobante interno RMV (no es CEP de Banxico)"}), 201

    # RMV_ADMIN_TRANSFERENCIA_INTERNA: transferencia entre usuarios del libro interno RMV, ordenada por el administrador.
    # Doble asiento (resta al origen, suma al destino), auditada, idempotente, con saldo disponible y límites.
    # No sale a SPEI ni a ningún banco.
    @app.route("/api/admin/libro/transferir", methods=["POST", "OPTIONS"], endpoint="rs_admin_transferir")
    @solo_admin
    def rs_admin_transferir():
        if request.method == "OPTIONS":
            return opciones()
        if not limitar("admin_transferir", 60, 600):
            return err("Demasiadas transferencias seguidas. Espera unos minutos.", 429)
        try:
            d = cuerpo_json()
            origen_txt = _texto(d.get("origen"), 40)
            destino_txt = _texto(d.get("destino"), 40)
            centavos = _centavos(d.get("monto"))
            concepto = _texto(d.get("concepto"), 140) or "Transferencia interna RMV (administrador)"
            idem = _texto(d.get("idempotencia") or request.headers.get("Idempotency-Key"), 80)
        except ValueError as e:
            return err(str(e), 400)
        if not origen_txt or not destino_txt:
            return err("Faltan el usuario de origen y el de destino.", 400)
        if not idem or not re.fullmatch(r"[A-Za-z0-9._:-]{8,80}", idem):
            return err("Falta la llave de idempotencia (8 a 80 caracteres).", 400)
        quien = str(getattr(g, "usuario", "") or "admin")

        def _cuenta(cn, txt):
            return cn.execute(
                "SELECT lc.* FROM libro_cuentas lc "
                "WHERE (lc.usuario=? OR lc.numero=?)",
                (txt.lower(), txt.upper())).fetchone()

        cn = ctx.db()
        try:
            cn.execute("BEGIN IMMEDIATE")
            o = _cuenta(cn, origen_txt)
            dst = _cuenta(cn, destino_txt)
            if not o or not dst:
                cn.execute("ROLLBACK")
                return err("La cuenta de origen o la de destino no existe.", 404)
            if dst["numero"] == o["numero"]:
                cn.execute("ROLLBACK")
                return err("El origen y el destino son la misma cuenta.", 400)
            previo = cn.execute("SELECT * FROM libro_movs WHERE origen=? AND idem=?", (o["numero"], idem)).fetchone()
            if previo:
                cn.execute("ROLLBACK")
                if previo["destino"] != dst["numero"] or previo["centavos"] != centavos:
                    return err("Esa llave de idempotencia ya se usó con otros datos.", 409)
                so = cn.execute("SELECT saldo_centavos FROM libro_cuentas WHERE numero=?", (o["numero"],)).fetchone()[0]
                sd = cn.execute("SELECT saldo_centavos FROM libro_cuentas WHERE numero=?", (dst["numero"],)).fetchone()[0]
                cn.close()
                return jsonify({"status": "ok", "folio": previo["folio"], "repetido": True,
                                "origen": {"usuario": o["usuario"], "cuenta": o["numero"], "saldo": _pesos(so)},
                                "destino": {"usuario": dst["usuario"], "cuenta": dst["numero"], "saldo": _pesos(sd)},
                                "monto": _pesos(previo["centavos"]),
                                "etiqueta": "Comprobante interno RMV (no es CEP de Banxico)"})
            retenido = o["retenido_centavos"] if "retenido_centavos" in o.keys() else 0
            disponible = o["saldo_centavos"] - (retenido or 0)
            if disponible < centavos:
                cn.execute("ROLLBACK")
                return err("Saldo disponible insuficiente en la cuenta de origen.", 409,
                           disponible=_pesos(max(0, disponible)))
            tope = _transfer_max_diario_centavos()
            if tope is not None:
                desde = _iso(_ahora() - _dt.timedelta(days=1))
                movido = cn.execute(
                    "SELECT COALESCE(SUM(centavos),0) FROM libro_movs WHERE origen=? AND tipo='TRANSFERENCIA_INTERNA_RMV' "
                    "AND creado>=?", (o["numero"], desde)).fetchone()[0]
                if movido + centavos > tope:
                    cn.execute("ROLLBACK")
                    return err("Límite diario de transferencias internas configurado en el servidor (RMV_TRANSFER_MAX_DIARIO).", 409)
            cn.execute("UPDATE libro_cuentas SET saldo_centavos=saldo_centavos-? WHERE numero=?", (centavos, o["numero"]))
            cn.execute("UPDATE libro_cuentas SET saldo_centavos=saldo_centavos+? WHERE numero=?", (centavos, dst["numero"]))
            folio = _mov(cn, "TRANSFERENCIA_INTERNA_RMV", o["numero"], dst["numero"], centavos, concepto, idem)
            ctx.auditar(cn, "libro_transferencia_interna_admin", quien,
                        {"folio": folio, "origen": o["numero"], "destino": dst["numero"], "monto": _pesos(centavos)})
            cn.execute("COMMIT")
        except sqlite3.IntegrityError:
            try:
                cn.execute("ROLLBACK")
            except Exception:
                pass
            cn.close()
            return err("Movimiento duplicado.", 409)
        except Exception:
            try:
                cn.execute("ROLLBACK")
            except Exception:
                pass
            cn.close()
            return err("No se pudo registrar la transferencia.", 500)
        so = cn.execute("SELECT saldo_centavos FROM libro_cuentas WHERE numero=?", (o["numero"],)).fetchone()[0]
        sd = cn.execute("SELECT saldo_centavos FROM libro_cuentas WHERE numero=?", (dst["numero"],)).fetchone()[0]
        cn.close()
        return jsonify({"status": "ok", "folio": folio, "tipo": "TRANSFERENCIA_INTERNA_RMV",
                        "origen": {"usuario": o["usuario"], "cuenta": o["numero"], "saldo": _pesos(so)},
                        "destino": {"usuario": dst["usuario"], "cuenta": dst["numero"], "saldo": _pesos(sd)},
                        "monto": _pesos(centavos), "ordenado_por": quien,
                        "etiqueta": "Comprobante interno RMV (no es CEP de Banxico)"}), 201

    @app.route("/api/registro/version", methods=["GET", "OPTIONS"], endpoint="rs_version")
    def rs_version():
        if request.method == "OPTIONS":
            return opciones()
        tope = _transfer_max_diario_centavos()
        return jsonify({"status": "ok", "modulo": "registro_seguro", "version": VERSION_REGISTRO,
                        "rmv_version": VERSION_RMV,
                        "libro": "interno RMV", "spei_externo": False,
                        "configuracion": {"RMV_TRANSFER_MAX_DIARIO": _pesos(tope) if tope else "sin límite"}})

    return True
