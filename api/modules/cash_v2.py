# ============================================================
# RMV CAPITAL - API v2.0.1: Identificadores, Flujo, Conexiones y Cash
# Alineado al contrato api/openapi-v2.yaml (v2.0.1)
# Candado sandbox activo por defecto (RMV_CASH_ENV=sandbox)
# ============================================================
import os
import time
import json
import hmac
import hashlib
import secrets
from decimal import Decimal
from datetime import datetime, timezone
from functools import wraps
from flask import jsonify, request, g

_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
_VALID_SCOPES = {"cash:read", "cash:write", "cash:approve", "cash:reconcile", "webhooks:write", "services:read"}
_VALID_CHANNELS = {"spei", "atm", "oxxo", "internal", "pasarela"}
_VALID_CURRENCIES = {"MXN", "USD"}

RMV_CASH_ENV = os.environ.get("RMV_CASH_ENV", "sandbox").strip().lower()
if RMV_CASH_ENV not in ("sandbox", "live"):
    RMV_CASH_ENV = "sandbox"

RMV_CASH_MAX_OUT_MINOR = int(os.environ.get("RMV_CASH_MAX_OUT_MINOR", "5000000"))  # 50,000.00 MXN
# Monto maximo (centavos) que cash/out puede liquidar solo con auto_settle; arriba queda pending hasta /confirm
RMV_CASH_AUTO_SETTLE_MAX_MINOR = int(os.environ.get("RMV_CASH_AUTO_SETTLE_MAX_MINOR", "10000"))  # 100.00 MXN
RMV_CASH_WEBHOOK_WINDOW_SEC = int(os.environ.get("RMV_CASH_WEBHOOK_WINDOW_SEC", "300"))
RMV_TREASURY_ACC = "rmv_acc_00000000000000000000000000"


def _now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _ulid():
    """Genera un ULID de 26 caracteres ordenable por tiempo (Crockford Base32)."""
    ms = int(time.time() * 1000)
    rand_bits = int.from_bytes(secrets.token_bytes(10), "big")
    val = (ms << 80) | rand_bits
    chars = []
    for _ in range(26):
        chars.append(_CROCKFORD[val & 31])
        val >>= 5
    return "".join(reversed(chars))


def _new_id(prefix):
    return f"{prefix}_{_ulid()}"


def _parse_amount_minor(raw):
    """Acepta únicamente enteros estrictos >= 1 (cero flotantes, cero booleanos)."""
    if isinstance(raw, bool) or not isinstance(raw, int):
        return None
    if raw < 1:
        return None
    return raw


def _minor_to_decimal_str(minor: int) -> str:
    return f"{(Decimal(minor) / Decimal(100)):.2f}"


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _correlation_id():
    cid = getattr(g, "correlation_id", None)
    if cid:
        return cid
    incoming = (request.headers.get("X-Correlation-ID") or "").strip()
    cid = incoming[:128] if incoming else _new_id("rmv_req")
    g.correlation_id = cid
    return cid


def _v2_json(payload, status=200, extra_headers=None):
    if isinstance(payload, dict):
        payload.setdefault("correlation_id", _correlation_id())
        if status < 400:
            payload.setdefault("environment", RMV_CASH_ENV)
    resp = jsonify(payload)
    resp.status_code = status
    resp.headers["X-Correlation-ID"] = _correlation_id()
    resp.headers["X-RMV-Environment"] = RMV_CASH_ENV
    if extra_headers:
        for k, v in extra_headers.items():
            resp.headers[k] = v
    return resp


def _v2_error(message: str, code: str, status: int, extra=None):
    body = {"error": message, "code": code, "correlation_id": _correlation_id()}
    if extra:
        body.update(extra)
    return _v2_json(body, status)


def _init_cash_v2_tables(db=None):
    own = db is None
    if own:
        db = sqlite3.connect(str(DB_PATH))
    try:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS v2_services (
                service_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                scopes TEXT NOT NULL,
                webhook_url TEXT,
                environment TEXT NOT NULL,
                key_prefix TEXT NOT NULL,
                key_hash TEXT NOT NULL UNIQUE,
                webhook_secret TEXT NOT NULL,
                active INTEGER NOT NULL DEFAULT 1,
                created_by TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS v2_accounts (
                account_id TEXT PRIMARY KEY,
                owner TEXT NOT NULL,
                label TEXT NOT NULL,
                currency TEXT NOT NULL DEFAULT 'MXN',
                status TEXT NOT NULL DEFAULT 'active',
                environment TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS v2_cash_movements (
                cash_id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                status TEXT NOT NULL,
                from_account TEXT NOT NULL,
                to_account TEXT NOT NULL,
                amount_minor INTEGER NOT NULL,
                currency TEXT NOT NULL DEFAULT 'MXN',
                channel TEXT NOT NULL DEFAULT 'internal',
                concept TEXT,
                external_ref TEXT,
                reversed_from_cash_id TEXT,
                metadata_json TEXT,
                correlation_id TEXT NOT NULL,
                idempotency_key TEXT,
                actor TEXT NOT NULL,
                environment TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS v2_ledger_entries (
                ledger_id TEXT PRIMARY KEY,
                cash_id TEXT NOT NULL,
                account_id TEXT NOT NULL,
                direction TEXT NOT NULL,
                amount_minor INTEGER NOT NULL,
                currency TEXT NOT NULL DEFAULT 'MXN',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS v2_cash_events (
                event_id TEXT PRIMARY KEY,
                cash_id TEXT,
                service_id TEXT,
                event_type TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                correlation_id TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS v2_idempotency (
                idempotency_key TEXT NOT NULL,
                route TEXT NOT NULL,
                request_hash TEXT NOT NULL,
                status_code INTEGER NOT NULL,
                response_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (idempotency_key, route)
            );

            CREATE INDEX IF NOT EXISTS idx_v2_ledger_acc ON v2_ledger_entries(account_id);
            CREATE INDEX IF NOT EXISTS idx_v2_ledger_cash ON v2_ledger_entries(cash_id);
            CREATE INDEX IF NOT EXISTS idx_v2_events_cash ON v2_cash_events(cash_id);
        """)
        db.execute(
            """INSERT OR IGNORE INTO v2_accounts
               (account_id, owner, label, currency, status, environment, created_at)
               VALUES (?, 'system', 'Tesorería Interna RMV (Contrapartida)', 'MXN', 'active', ?, ?)""",
            (RMV_TREASURY_ACC, RMV_CASH_ENV, _now_iso()),
        )
        db.commit()
    finally:
        if own:
            db.close()


_init_cash_v2_tables()


def _begin_immediate(db):
    """Toma el candado de escritura de SQLite antes de leer saldo y asentar (evita doble gasto)."""
    if db.in_transaction:
        db.commit()
    db.execute("BEGIN IMMEDIATE")


def _seal_secret(secret):
    """Cifra webhook_secret en reposo con el AES de la API."""
    return "enc:" + encrypt(secret)


def _open_secret(stored):
    if isinstance(stored, str) and stored.startswith("enc:"):
        return decrypt(stored[4:])
    return stored


def _v2_auth(required_scope=None, admin_only=False):
    def decorator(f):
        @wraps(f)
        def wrapper(*args, **kwargs):
            _correlation_id()
            auth = request.headers.get("Authorization", "")
            svc_key = (request.headers.get("X-Service-Key") or "").strip()

            if auth.startswith("Bearer "):
                try:
                    d = jwt.decode(auth[7:], app.config["SECRET_KEY"], algorithms=["HS256"])
                    g.usuario = d["usuario"]
                    g.rol = str(d.get("rol") or "").lower()
                    g.actor = f"user:{g.usuario}"
                    g.service_id = None
                    if admin_only and g.rol not in globals().get('ROLES_ADMIN', {'soberano', 'admin'}):
                        return _v2_error("se requiere rol administrador", "FORBIDDEN_ROLE", 403)
                    return f(*args, **kwargs)
                except Exception as e:
                    return _v2_error(f"token inválido: {e}", "INVALID_TOKEN", 401)

            if svc_key and not admin_only:
                db = get_db()
                row = db.execute(
                    "SELECT * FROM v2_services WHERE key_hash = ? AND active = 1",
                    (_sha256_hex(svc_key),),
                ).fetchone()
                if not row:
                    return _v2_error("X-Service-Key inválida o inactiva", "INVALID_SERVICE_KEY", 401)
                scopes = set(json.loads(row["scopes"]))
                if required_scope and required_scope not in scopes and "*" not in scopes:
                    return _v2_error(f"scope insuficiente: se requiere {required_scope}", "INSUFFICIENT_SCOPE", 403)
                g.usuario = row["name"]
                g.rol = "service"
                g.actor = f"svc:{row['service_id']}"
                g.service_id = row["service_id"]
                return f(*args, **kwargs)

            return _v2_error("autenticación requerida (Bearer JWT o X-Service-Key)", "AUTH_REQUIRED", 401)
        return wrapper
    return decorator


def _idempotent_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        _correlation_id()
        ikey = (request.headers.get("Idempotency-Key") or "").strip()
        if not ikey or len(ikey) < 8 or len(ikey) > 128:
            return _v2_error(
                "cabecera Idempotency-Key obligatoria (8-128 caracteres)",
                "MISSING_IDEMPOTENCY_KEY",
                400,
            )
        raw_body = request.get_data(as_text=True) or ""
        try:
            canonical = json.dumps(json.loads(raw_body), sort_keys=True) if raw_body else ""
        except Exception:
            canonical = raw_body
        req_hash = _sha256_hex(canonical)
        route_key = f"{request.method}:{request.path}"

        db = get_db()
        existing = db.execute(
            "SELECT request_hash, status_code, response_json FROM v2_idempotency WHERE idempotency_key = ? AND route = ?",
            (ikey, route_key),
        ).fetchone()
        if existing:
            if existing["request_hash"] != req_hash:
                return _v2_error(
                    "Idempotency-Key reutilizada con un payload distinto",
                    "IDEMPOTENCY_CONFLICT",
                    409,
                )
            cached = json.loads(existing["response_json"])
            return _v2_json(
                cached,
                existing["status_code"],
                extra_headers={"X-Idempotent-Replay": "true"},
            )

        g.idempotency_key = ikey
        resp = f(*args, **kwargs)
        if resp.status_code < 500:
            db.execute(
                """INSERT OR IGNORE INTO v2_idempotency
                   (idempotency_key, route, request_hash, status_code, response_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (ikey, route_key, req_hash, resp.status_code, resp.get_data(as_text=True), _now_iso()),
            )
            db.commit()
        return resp
    return wrapper


def _account_balance_minor(db, account_id: str) -> int:
    row = db.execute(
        """SELECT
             COALESCE(SUM(CASE WHEN direction='credit' THEN amount_minor ELSE 0 END), 0) -
             COALESCE(SUM(CASE WHEN direction='debit'  THEN amount_minor ELSE 0 END), 0) AS bal
           FROM v2_ledger_entries
           WHERE account_id = ?""",
        (account_id,),
    ).fetchone()
    return int(row["bal"] or 0)


def _record_event(db, event_type: str, payload: dict, cash_id=None, service_id=None):
    evt_id = _new_id("rmv_evt")
    db.execute(
        """INSERT INTO v2_cash_events
           (event_id, cash_id, service_id, event_type, payload_json, correlation_id, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)""",
        (evt_id, cash_id, service_id, event_type, json.dumps(payload, sort_keys=True), _correlation_id(), _now_iso()),
    )
    return evt_id


def _post_double_entry(db, cash_id: str, debit_acc: str, credit_acc: str, amount_minor: int, currency="MXN"):
    now = _now_iso()
    led_d = _new_id("rmv_led")
    led_c = _new_id("rmv_led")
    db.execute(
        """INSERT INTO v2_ledger_entries
           (ledger_id, cash_id, account_id, direction, amount_minor, currency, created_at)
           VALUES (?, ?, ?, 'debit', ?, ?, ?)""",
        (led_d, cash_id, debit_acc, amount_minor, currency, now),
    )
    db.execute(
        """INSERT INTO v2_ledger_entries
           (ledger_id, cash_id, account_id, direction, amount_minor, currency, created_at)
           VALUES (?, ?, ?, 'credit', ?, ?, ?)""",
        (led_c, cash_id, credit_acc, amount_minor, currency, now),
    )
    return [
        {"ledger_id": led_d, "account_id": debit_acc, "direction": "debit", "amount_minor": amount_minor},
        {"ledger_id": led_c, "account_id": credit_acc, "direction": "credit", "amount_minor": amount_minor},
    ]


# ─── 1. CONEXIONES Y SALUD ───
@app.route("/api/v2/services/status", methods=["GET"])
@_v2_auth(required_scope="services:read")
def v2_services_status():
    t0 = time.perf_counter()
    db_ok = True
    counts = {}
    try:
        db = get_db()
        for tbl in ("v2_services", "v2_accounts", "v2_cash_movements", "v2_ledger_entries", "v2_cash_events"):
            counts[tbl] = db.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
    except Exception:
        db_ok = False
    db_ms = round((time.perf_counter() - t0) * 1000, 2)

    return _v2_json({
        "status": "ok" if db_ok else "degraded",
        "environment": RMV_CASH_ENV,
        "sandbox_lock": RMV_CASH_ENV != "live",
        "limits": {
            "max_cash_out_minor": RMV_CASH_MAX_OUT_MINOR,
            "max_cash_out_decimal": _minor_to_decimal_str(RMV_CASH_MAX_OUT_MINOR),
        },
        "dependencies": {
            "sqlite": {"ok": db_ok, "latency_ms": db_ms},
            "banxico_module": {"loaded": "banxico_resumen" in globals(), "token_set": bool(globals().get("BANXICO_TOKEN"))},
            "pasarela_module": {"loaded": "pasarela_stats" in globals()},
        },
        "counts": counts,
        "timestamp": _now_iso(),
    })


@app.route("/api/v2/services/register", methods=["POST"])
@_v2_auth(admin_only=True)
@_idempotent_required
def v2_services_register():
    body = request.get_json(silent=True) or {}
    name = (body.get("name") or "").strip()
    if len(name) < 3 or len(name) > 64:
        return _v2_error("name obligatorio (3-64 caracteres)", "INVALID_NAME", 400)

    scopes = body.get("scopes")
    if not isinstance(scopes, list) or not scopes or not all(s in _VALID_SCOPES for s in scopes):
        return _v2_error(f"scopes inválidos; permitidos: {sorted(_VALID_SCOPES)}", "INVALID_SCOPES", 400)

    req_env = (body.get("environment") or "sandbox").strip().lower()
    if req_env not in ("sandbox", "live"):
        return _v2_error("environment debe ser sandbox o live", "INVALID_ENVIRONMENT", 400)
    if req_env == "live" and RMV_CASH_ENV != "live":
        return _v2_error(
            "environment: live bloqueado por candado de sandbox hasta conectar pasarela regulada",
            "SANDBOX_LOCK_ACTIVE",
            403,
        )

    webhook_url = (body.get("webhook_url") or "").strip() or None
    service_id = _new_id("rmv_svc")
    prefix = "rmv_live_" if req_env == "live" else "rmv_test_"
    raw_key = prefix + secrets.token_urlsafe(32)
    webhook_secret = "whsec_" + secrets.token_urlsafe(32)

    db = get_db()
    db.execute(
        """INSERT INTO v2_services
           (service_id, name, scopes, webhook_url, environment, key_prefix, key_hash, webhook_secret, active, created_by, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?)""",
        (service_id, name, json.dumps(scopes), webhook_url, req_env, prefix, _sha256_hex(raw_key), _seal_secret(webhook_secret), g.actor, _now_iso()),
    )
    _record_event(db, "service.registered", {"service_id": service_id, "name": name, "scopes": scopes, "environment": req_env}, service_id=service_id)
    db.commit()

    return _v2_json({
        "service_id": service_id,
        "name": name,
        "scopes": scopes,
        "environment": req_env,
        "api_key": raw_key,
        "webhook_secret": webhook_secret,
        "notice": "Guarda api_key y webhook_secret ahora; no se vuelven a mostrar.",
    }, 201)


@app.route("/api/v2/webhooks/inbound", methods=["POST"])
def v2_webhooks_inbound():
    """Autenticación exclusiva por HMAC-SHA256 + ventana anti-replay <= 300s (sin ServiceKeyAuth)."""
    _correlation_id()
    service_id = (request.headers.get("X-RMV-Service-ID") or "").strip()
    ts_str = (request.headers.get("X-RMV-Timestamp") or "").strip()
    sig = (request.headers.get("X-RMV-Signature") or "").strip()
    if not service_id or not ts_str or not sig:
        return _v2_error(
            "faltan cabeceras X-RMV-Service-ID, X-RMV-Timestamp o X-RMV-Signature",
            "MISSING_WEBHOOK_HEADERS",
            400,
        )

    try:
        ts = int(ts_str)
    except ValueError:
        return _v2_error("X-RMV-Timestamp inválido", "INVALID_TIMESTAMP", 400)

    if abs(int(time.time()) - ts) > RMV_CASH_WEBHOOK_WINDOW_SEC:
        return _v2_error("webhook fuera de ventana de tiempo (posible replay)", "WEBHOOK_REPLAY_WINDOW", 401)

    db = get_db()
    row = db.execute(
        "SELECT webhook_secret FROM v2_services WHERE service_id = ? AND active = 1",
        (service_id,),
    ).fetchone()
    if not row:
        return _v2_error("servicio no reconocido o inactivo", "UNKNOWN_SERVICE", 401)

    raw_body = request.get_data(as_text=True) or ""
    expected = hmac.new(
        _open_secret(row["webhook_secret"]).encode("utf-8"),
        f"{ts_str}.{raw_body}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return _v2_error("firma HMAC-SHA256 inválida", "INVALID_HMAC_SIGNATURE", 401)

    try:
        payload = json.loads(raw_body) if raw_body else {}
    except Exception:
        return _v2_error("JSON inválido", "INVALID_JSON", 400)

    event_type = str(payload.get("type") or "webhook.received")
    cash_id = payload.get("cash_id")
    evt_id = _record_event(db, event_type, payload, cash_id=cash_id, service_id=service_id)
    db.commit()

    return _v2_json({"received": True, "event_id": evt_id, "event_type": event_type}, 200)


# ─── 2. CUENTAS / BILLETERAS (rmv_acc_) ───
@app.route("/api/v2/accounts", methods=["POST"])
@_v2_auth(required_scope="cash:write")
def v2_accounts_create():
    body = request.get_json(silent=True) or {}
    owner = (body.get("owner") or g.usuario or "").strip()
    label = (body.get("label") or "Cuenta Cash RMV").strip()
    currency = (body.get("currency") or "MXN").strip().upper()
    if not owner or currency not in _VALID_CURRENCIES:
        return _v2_error("owner y currency (MXN/USD) obligatorios", "INVALID_ACCOUNT", 400)

    acc_id = _new_id("rmv_acc")
    now = _now_iso()
    db = get_db()
    db.execute(
        """INSERT INTO v2_accounts (account_id, owner, label, currency, status, environment, created_at)
           VALUES (?, ?, ?, ?, 'active', ?, ?)""",
        (acc_id, owner, label, currency, RMV_CASH_ENV, now),
    )
    _record_event(db, "account.created", {"account_id": acc_id, "owner": owner, "currency": currency})
    db.commit()

    return _v2_json({
        "account_id": acc_id,
        "owner": owner,
        "label": label,
        "currency": currency,
        "balance_minor": 0,
        "balance_decimal": "0.00",
        "status": "active",
        "created_at": now,
    }, 201)


@app.route("/api/v2/accounts", methods=["GET"])
@_v2_auth(required_scope="cash:read")
def v2_accounts_list():
    db = get_db()
    rows = db.execute(
        "SELECT account_id, owner, label, currency, status, environment, created_at FROM v2_accounts WHERE account_id != ? ORDER BY created_at DESC",
        (RMV_TREASURY_ACC,),
    ).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        bal = _account_balance_minor(db, d["account_id"])
        d["balance_minor"] = bal
        d["balance_decimal"] = _minor_to_decimal_str(bal)
        items.append(d)
    return _v2_json({"accounts": items, "total": len(items)})


# ─── 3. MOVIMIENTO CASH (in / out / transfer / confirm / reverse) ───
@app.route("/api/v2/cash/in", methods=["POST"])
@_v2_auth(required_scope="cash:write")
@_idempotent_required
def v2_cash_in():
    body = request.get_json(silent=True) or {}
    acc_id = (body.get("account_id") or "").strip()
    amount_minor = _parse_amount_minor(body.get("amount_minor"))
    currency = (body.get("currency") or "MXN").strip().upper()
    channel = (body.get("channel") or "internal").strip().lower()
    concept = (body.get("concept") or "").strip()[:140]
    external_ref = (body.get("external_ref") or "").strip()[:64]
    auto_settle = bool(body.get("auto_settle", True))
    metadata = body.get("metadata") if isinstance(body.get("metadata"), dict) else {}

    if not acc_id or amount_minor is None:
        return _v2_error("account_id y amount_minor (entero >= 1, sin flotantes) obligatorios", "INVALID_AMOUNT", 400)
    if currency not in _VALID_CURRENCIES or channel not in _VALID_CHANNELS:
        return _v2_error("currency o channel inválido", "INVALID_PARAMS", 400)

    db = get_db()
    _begin_immediate(db)
    acc = db.execute("SELECT * FROM v2_accounts WHERE account_id = ? AND status = 'active'", (acc_id,)).fetchone()
    if not acc:
        db.rollback()
        return _v2_error("cuenta destino no encontrada o inactiva", "ACCOUNT_NOT_FOUND", 404)

    cash_id = _new_id("rmv_cash")
    now = _now_iso()
    status = "settled" if auto_settle else "pending"

    db.execute(
        """INSERT INTO v2_cash_movements
           (cash_id, kind, status, from_account, to_account, amount_minor, currency, channel, concept, external_ref,
            metadata_json, correlation_id, idempotency_key, actor, environment, created_at, updated_at)
           VALUES (?, 'cash_in', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (cash_id, status, RMV_TREASURY_ACC, acc_id, amount_minor, currency, channel, concept, external_ref,
         json.dumps(metadata), _correlation_id(), g.idempotency_key, g.actor, RMV_CASH_ENV, now, now),
    )
    ledger_entries = []
    if auto_settle:
        ledger_entries = _post_double_entry(db, cash_id, RMV_TREASURY_ACC, acc_id, amount_minor, currency)
    _record_event(db, f"cash.in.{status}", {"cash_id": cash_id, "account_id": acc_id, "amount_minor": amount_minor}, cash_id=cash_id)
    db.commit()

    bal = _account_balance_minor(db, acc_id)
    return _v2_json({
        "cash_id": cash_id,
        "environment": RMV_CASH_ENV,
        "idempotency_key": g.idempotency_key,
        "kind": "cash_in",
        "status": status,
        "account_id": acc_id,
        "amount_minor": amount_minor,
        "amount_decimal": _minor_to_decimal_str(amount_minor),
        "currency": currency,
        "balance_after_minor": bal,
        "balance_after_decimal": _minor_to_decimal_str(bal),
        "ledger_entries": ledger_entries,
        "created_at": now,
    }, 201)


@app.route("/api/v2/cash/out", methods=["POST"])
@_v2_auth(required_scope="cash:write")
@_idempotent_required
def v2_cash_out():
    body = request.get_json(silent=True) or {}
    acc_id = (body.get("account_id") or "").strip()
    amount_minor = _parse_amount_minor(body.get("amount_minor"))
    currency = (body.get("currency") or "MXN").strip().upper()
    channel = (body.get("channel") or "internal").strip().lower()
    concept = (body.get("concept") or "").strip()[:140]
    external_ref = (body.get("external_ref") or "").strip()[:64]
    auto_settle = bool(body.get("auto_settle", False))
    metadata = body.get("metadata") if isinstance(body.get("metadata"), dict) else {}

    if not acc_id or amount_minor is None:
        return _v2_error("account_id y amount_minor (entero >= 1, sin flotantes) obligatorios", "INVALID_AMOUNT", 400)
    auto_settle_blocked = False
    if auto_settle and amount_minor > RMV_CASH_AUTO_SETTLE_MAX_MINOR:
        auto_settle = False
        auto_settle_blocked = True
    if currency not in _VALID_CURRENCIES or channel not in _VALID_CHANNELS:
        return _v2_error("currency o channel inválido", "INVALID_PARAMS", 400)
    if amount_minor > RMV_CASH_MAX_OUT_MINOR:
        return _v2_error(
            f"monto excede tope por operación ({_minor_to_decimal_str(RMV_CASH_MAX_OUT_MINOR)} {currency})",
            "LIMIT_EXCEEDED",
            422,
        )

    db = get_db()
    _begin_immediate(db)
    acc = db.execute("SELECT * FROM v2_accounts WHERE account_id = ? AND status = 'active'", (acc_id,)).fetchone()
    if not acc:
        db.rollback()
        return _v2_error("cuenta origen no encontrada o inactiva", "ACCOUNT_NOT_FOUND", 404)

    bal = _account_balance_minor(db, acc_id)
    if bal < amount_minor:
        db.rollback()
        return _v2_error("saldo insuficiente", "INSUFFICIENT_FUNDS", 422, {"available_minor": bal})

    cash_id = _new_id("rmv_cash")
    now = _now_iso()
    status = "settled" if auto_settle else "pending"

    db.execute(
        """INSERT INTO v2_cash_movements
           (cash_id, kind, status, from_account, to_account, amount_minor, currency, channel, concept, external_ref,
            metadata_json, correlation_id, idempotency_key, actor, environment, created_at, updated_at)
           VALUES (?, 'cash_out', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (cash_id, status, acc_id, RMV_TREASURY_ACC, amount_minor, currency, channel, concept, external_ref,
         json.dumps(metadata), _correlation_id(), g.idempotency_key, g.actor, RMV_CASH_ENV, now, now),
    )
    ledger_entries = []
    if auto_settle:
        ledger_entries = _post_double_entry(db, cash_id, acc_id, RMV_TREASURY_ACC, amount_minor, currency)
    _record_event(db, f"cash.out.{status}", {"cash_id": cash_id, "account_id": acc_id, "amount_minor": amount_minor}, cash_id=cash_id)
    db.commit()

    bal_after = _account_balance_minor(db, acc_id)
    out_resp = {
        "cash_id": cash_id,
        "environment": RMV_CASH_ENV,
        "idempotency_key": g.idempotency_key,
        "kind": "cash_out",
        "status": status,
        "account_id": acc_id,
        "amount_minor": amount_minor,
        "amount_decimal": _minor_to_decimal_str(amount_minor),
        "currency": currency,
        "balance_after_minor": bal_after,
        "balance_after_decimal": _minor_to_decimal_str(bal_after),
        "ledger_entries": ledger_entries,
        "created_at": now,
    }
    if auto_settle_blocked:
        out_resp["auto_settle_blocked"] = True
        out_resp["notice"] = (
            f"auto_settle desactivado arriba de {_minor_to_decimal_str(RMV_CASH_AUTO_SETTLE_MAX_MINOR)} {currency}; "
            "queda pending hasta que un aprobador con cash:approve lo confirme."
        )
    return _v2_json(out_resp, 201)


@app.route("/api/v2/cash/transfer", methods=["POST"])
@_v2_auth(required_scope="cash:write")
@_idempotent_required
def v2_cash_transfer():
    body = request.get_json(silent=True) or {}
    from_acc = (body.get("account_id") or body.get("from_account_id") or "").strip()
    to_acc = (body.get("counterparty_account_id") or body.get("to_account_id") or "").strip()
    amount_minor = _parse_amount_minor(body.get("amount_minor"))
    currency = (body.get("currency") or "MXN").strip().upper()
    channel = (body.get("channel") or "internal").strip().lower()
    concept = (body.get("concept") or "").strip()[:140]
    external_ref = (body.get("external_ref") or "").strip()[:64]
    metadata = body.get("metadata") if isinstance(body.get("metadata"), dict) else {}

    if not from_acc or not to_acc or amount_minor is None:
        return _v2_error("account_id, counterparty_account_id y amount_minor (entero >= 1) obligatorios", "INVALID_PARAMS", 400)
    if from_acc == to_acc:
        return _v2_error("la cuenta origen y destino no pueden ser iguales", "SAME_ACCOUNT", 400)

    db = get_db()
    _begin_immediate(db)
    a1 = db.execute("SELECT * FROM v2_accounts WHERE account_id = ? AND status = 'active'", (from_acc,)).fetchone()
    a2 = db.execute("SELECT * FROM v2_accounts WHERE account_id = ? AND status = 'active'", (to_acc,)).fetchone()
    if not a1 or not a2:
        db.rollback()
        return _v2_error("cuenta origen o destino no encontrada o inactiva", "ACCOUNT_NOT_FOUND", 404)
    if a1["currency"] != a2["currency"] or a1["currency"] != currency:
        db.rollback()
        return _v2_error("las cuentas deben coincidir en moneda", "CURRENCY_MISMATCH", 422)

    bal = _account_balance_minor(db, from_acc)
    if bal < amount_minor:
        db.rollback()
        return _v2_error("saldo insuficiente", "INSUFFICIENT_FUNDS", 422, {"available_minor": bal})

    cash_id = _new_id("rmv_cash")
    now = _now_iso()
    db.execute(
        """INSERT INTO v2_cash_movements
           (cash_id, kind, status, from_account, to_account, amount_minor, currency, channel, concept, external_ref,
            metadata_json, correlation_id, idempotency_key, actor, environment, created_at, updated_at)
           VALUES (?, 'transfer', 'settled', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (cash_id, from_acc, to_acc, amount_minor, currency, channel, concept, external_ref,
         json.dumps(metadata), _correlation_id(), g.idempotency_key, g.actor, RMV_CASH_ENV, now, now),
    )
    ledger_entries = _post_double_entry(db, cash_id, from_acc, to_acc, amount_minor, currency)
    _record_event(
        db,
        "cash.transfer.settled",
        {"cash_id": cash_id, "from": from_acc, "to": to_acc, "amount_minor": amount_minor},
        cash_id=cash_id,
    )
    db.commit()

    return _v2_json({
        "cash_id": cash_id,
        "environment": RMV_CASH_ENV,
        "idempotency_key": g.idempotency_key,
        "kind": "transfer",
        "status": "settled",
        "account_id": from_acc,
        "counterparty_account_id": to_acc,
        "amount_minor": amount_minor,
        "amount_decimal": _minor_to_decimal_str(amount_minor),
        "currency": currency,
        "from_balance_after_minor": _account_balance_minor(db, from_acc),
        "to_balance_after_minor": _account_balance_minor(db, to_acc),
        "ledger_entries": ledger_entries,
        "created_at": now,
    }, 201)


@app.route("/api/v2/cash/<cash_id>/confirm", methods=["POST"])
@_v2_auth(required_scope="cash:approve")
@_idempotent_required
def v2_cash_confirm(cash_id):
    db = get_db()
    _begin_immediate(db)
    m = db.execute("SELECT * FROM v2_cash_movements WHERE cash_id = ?", (cash_id,)).fetchone()
    if not m:
        db.rollback()
        return _v2_error("movimiento no encontrado", "MOVEMENT_NOT_FOUND", 404)
    if m["status"] != "pending":
        db.rollback()
        return _v2_error(f"solo se confirman movimientos pending (actual: {m['status']})", "INVALID_STATE", 409)

    if m["kind"] == "cash_out":
        bal = _account_balance_minor(db, m["from_account"])
        if bal < m["amount_minor"]:
            db.rollback()
            return _v2_error("saldo insuficiente al confirmar", "INSUFFICIENT_FUNDS", 422, {"available_minor": bal})

    now = _now_iso()
    db.execute("UPDATE v2_cash_movements SET status = 'settled', updated_at = ? WHERE cash_id = ?", (now, cash_id))
    ledger_entries = _post_double_entry(db, cash_id, m["from_account"], m["to_account"], m["amount_minor"], m["currency"])
    _record_event(db, "cash.confirmed", {"cash_id": cash_id, "actor": g.actor}, cash_id=cash_id)
    db.commit()

    return _v2_json({
        "cash_id": cash_id,
        "environment": RMV_CASH_ENV,
        "idempotency_key": g.idempotency_key,
        "status": "settled",
        "amount_minor": m["amount_minor"],
        "amount_decimal": _minor_to_decimal_str(m["amount_minor"]),
        "currency": m["currency"],
        "ledger_entries": ledger_entries,
        "created_at": m["created_at"],
        "updated_at": now,
    })


@app.route("/api/v2/cash/<cash_id>/reverse", methods=["POST"])
@_v2_auth(required_scope="cash:write")
@_idempotent_required
def v2_cash_reverse(cash_id):
    body = request.get_json(silent=True) or {}
    reason = (body.get("reason") or "").strip()
    if len(reason) < 3 or len(reason) > 200:
        return _v2_error("reason obligatorio (3-200 caracteres)", "INVALID_REASON", 400)

    db = get_db()
    _begin_immediate(db)
    m = db.execute("SELECT * FROM v2_cash_movements WHERE cash_id = ?", (cash_id,)).fetchone()
    if not m:
        db.rollback()
        return _v2_error("movimiento no encontrado", "MOVEMENT_NOT_FOUND", 404)
    if m["status"] == "reversed":
        db.rollback()
        return _v2_error("el movimiento ya fue revertido", "ALREADY_REVERSED", 409)

    now = _now_iso()
    rev_cash_id = _new_id("rmv_cash")
    ledger_entries = []
    if m["status"] == "settled":
        ledger_entries = _post_double_entry(db, rev_cash_id, m["to_account"], m["from_account"], m["amount_minor"], m["currency"])

    db.execute("UPDATE v2_cash_movements SET status = 'reversed', updated_at = ? WHERE cash_id = ?", (now, cash_id))
    db.execute(
        """INSERT INTO v2_cash_movements
           (cash_id, kind, status, from_account, to_account, amount_minor, currency, channel, concept,
            reversed_from_cash_id, metadata_json, correlation_id, idempotency_key, actor, environment, created_at, updated_at)
           VALUES (?, 'reversal', 'reversed', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (rev_cash_id, m["to_account"], m["from_account"], m["amount_minor"], m["currency"], m["channel"], reason,
         cash_id, json.dumps(body.get("metadata") or {}), _correlation_id(), g.idempotency_key, g.actor, RMV_CASH_ENV, now, now),
    )
    _record_event(db, "cash.reversed", {"cash_id": cash_id, "reversal_cash_id": rev_cash_id, "reason": reason, "actor": g.actor}, cash_id=cash_id)
    db.commit()

    return _v2_json({
        "cash_id": rev_cash_id,
        "reversed_from_cash_id": cash_id,
        "environment": RMV_CASH_ENV,
        "idempotency_key": g.idempotency_key,
        "status": "reversed",
        "amount_minor": m["amount_minor"],
        "amount_decimal": _minor_to_decimal_str(m["amount_minor"]),
        "currency": m["currency"],
        "reason": reason,
        "ledger_entries": ledger_entries,
        "created_at": now,
    }, 201)


# ─── 4. TRAZABILIDAD, LEDGER Y CONCILIACIÓN ───
@app.route("/api/v2/cash/flow/<cash_id>", methods=["GET"])
@_v2_auth(required_scope="cash:read")
def v2_cash_flow(cash_id):
    db = get_db()
    m = db.execute("SELECT * FROM v2_cash_movements WHERE cash_id = ?", (cash_id,)).fetchone()
    if not m:
        return _v2_error("movimiento no encontrado", "MOVEMENT_NOT_FOUND", 404)

    ledger = [
        {
            "ledger_id": r["ledger_id"],
            "cash_id": r["cash_id"],
            "account_id": r["account_id"],
            "direction": r["direction"],
            "amount_minor": r["amount_minor"],
            "amount_decimal": _minor_to_decimal_str(r["amount_minor"]),
            "currency": r["currency"],
            "created_at": r["created_at"],
        }
        for r in db.execute(
            """SELECT l.* FROM v2_ledger_entries l
               LEFT JOIN v2_cash_movements cm ON cm.cash_id = l.cash_id
               WHERE l.cash_id = ? OR cm.reversed_from_cash_id = ?
               ORDER BY l.created_at ASC""",
            (cash_id, cash_id),
        ).fetchall()
    ]
    events = [
        {
            "event_id": r["event_id"],
            "event_type": r["event_type"],
            "payload": json.loads(r["payload_json"]),
            "correlation_id": r["correlation_id"],
            "created_at": r["created_at"],
        }
        for r in db.execute(
            "SELECT * FROM v2_cash_events WHERE cash_id = ? ORDER BY created_at ASC",
            (cash_id,),
        ).fetchall()
    ]

    return _v2_json({
        "movement": {
            "cash_id": m["cash_id"],
            "environment": m["environment"],
            "kind": m["kind"],
            "status": m["status"],
            "from_account": m["from_account"],
            "to_account": m["to_account"],
            "amount_minor": m["amount_minor"],
            "amount_decimal": _minor_to_decimal_str(m["amount_minor"]),
            "currency": m["currency"],
            "channel": m["channel"],
            "concept": m["concept"],
            "external_ref": m["external_ref"],
            "reversed_from_cash_id": m["reversed_from_cash_id"],
            "actor": m["actor"],
            "idempotency_key": m["idempotency_key"],
            "created_at": m["created_at"],
            "updated_at": m["updated_at"],
        },
        "ledger_entries": ledger,
        "timeline": events,
    })


@app.route("/api/v2/cash/ledger", methods=["GET"])
@_v2_auth(required_scope="cash:read")
def v2_cash_ledger():
    account_id = (request.args.get("account_id") or "").strip()
    limit = min(max(int(request.args.get("limit", 50)), 1), 200)
    offset = max(int(request.args.get("offset", 0)), 0)

    db = get_db()
    params = []
    where = ""
    if account_id:
        where = "WHERE account_id = ?"
        params.append(account_id)

    rows = db.execute(
        f"SELECT * FROM v2_ledger_entries {where} ORDER BY created_at DESC LIMIT ? OFFSET ?",
        params + [limit, offset],
    ).fetchall()
    items = [
        {
            "ledger_id": r["ledger_id"],
            "cash_id": r["cash_id"],
            "account_id": r["account_id"],
            "direction": r["direction"],
            "amount_minor": r["amount_minor"],
            "amount_decimal": _minor_to_decimal_str(r["amount_minor"]),
            "currency": r["currency"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]
    return _v2_json({"entries": items, "limit": limit, "offset": offset})


@app.route("/api/v2/cash/reconcile", methods=["POST"])
@_v2_auth(required_scope="cash:reconcile")
def v2_cash_reconcile():
    db = get_db()
    totals = db.execute(
        """SELECT
             COALESCE(SUM(CASE WHEN direction='debit'  THEN amount_minor ELSE 0 END), 0) AS total_debit,
             COALESCE(SUM(CASE WHEN direction='credit' THEN amount_minor ELSE 0 END), 0) AS total_credit,
             COUNT(*) AS entry_count
           FROM v2_ledger_entries"""
    ).fetchone()
    by_status = {
        r["status"]: {
            "count": r["c"],
            "amount_minor": int(r["s"] or 0),
            "amount_decimal": _minor_to_decimal_str(int(r["s"] or 0)),
        }
        for r in db.execute(
            "SELECT status, COUNT(*) AS c, SUM(amount_minor) AS s FROM v2_cash_movements GROUP BY status"
        ).fetchall()
    }
    td = int(totals["total_debit"] or 0)
    tc = int(totals["total_credit"] or 0)
    balanced = td == tc

    evt_id = _record_event(
        db,
        "cash.reconciled",
        {"balanced": balanced, "total_debit_minor": td, "total_credit_minor": tc},
    )
    db.commit()

    return _v2_json({
        "reconcile_event_id": evt_id,
        "balanced": balanced,
        "difference_minor": abs(td - tc),
        "difference_decimal": _minor_to_decimal_str(abs(td - tc)),
        "total_debit_minor": td,
        "total_debit_decimal": _minor_to_decimal_str(td),
        "total_credit_minor": tc,
        "total_credit_decimal": _minor_to_decimal_str(tc),
        "ledger_entries": totals["entry_count"],
        "movements_by_status": by_status,
        "timestamp": _now_iso(),
    })
