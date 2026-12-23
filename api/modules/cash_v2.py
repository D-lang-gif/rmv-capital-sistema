# ============================================================
# RMV CAPITAL - API v2: Identificadores, Flujo, Conexiones y Cash
# Modo sandbox por defecto (RMV_CASH_ENV=sandbox)
# ============================================================
import os
import time
import json
import hmac
import hashlib
import secrets
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import datetime, timezone
from functools import wraps
from flask import jsonify, request, g

_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"

RMV_CASH_ENV = os.environ.get("RMV_CASH_ENV", "sandbox").strip().lower()
if RMV_CASH_ENV not in ("sandbox", "live"):
    RMV_CASH_ENV = "sandbox"

RMV_CASH_MAX_OUT = Decimal(os.environ.get("RMV_CASH_MAX_OUT", "50000.00"))
RMV_CASH_WEBHOOK_WINDOW_SEC = int(os.environ.get("RMV_CASH_WEBHOOK_WINDOW_SEC", "300"))
RMV_TREASURY_ACC = "rmv_acc_000000000000000000TREASURY"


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


def _parse_amount(raw):
    try:
        amt = Decimal(str(raw)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        return None
    if amt <= Decimal("0.00"):
        return None
    return amt


def _cents(amt: Decimal) -> int:
    return int((amt * 100).to_integral_value(rounding=ROUND_HALF_UP))


def _from_cents(c: int) -> str:
    return f"{(Decimal(c) / Decimal(100)):.2f}"


def _sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _correlation_id():
    cid = getattr(g, "correlation_id", None)
    if cid:
        return cid
    incoming = (request.headers.get("X-Correlation-ID") or "").strip()
    cid = incoming[:80] if incoming else _new_id("rmv_req")
    g.correlation_id = cid
    return cid


def _v2_json(payload, status=200, extra_headers=None):
    if isinstance(payload, dict):
        payload.setdefault("correlation_id", _correlation_id())
        payload.setdefault("env", RMV_CASH_ENV)
    resp = jsonify(payload)
    resp.status_code = status
    resp.headers["X-Correlation-ID"] = _correlation_id()
    resp.headers["X-RMV-Env"] = RMV_CASH_ENV
    if extra_headers:
        for k, v in extra_headers.items():
            resp.headers[k] = v
    return resp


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
                env TEXT NOT NULL,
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
                env TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS v2_cash_movements (
                cash_id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                status TEXT NOT NULL,
                from_account TEXT NOT NULL,
                to_account TEXT NOT NULL,
                amount_cents INTEGER NOT NULL,
                currency TEXT NOT NULL DEFAULT 'MXN',
                reference TEXT,
                metadata_json TEXT,
                correlation_id TEXT NOT NULL,
                idempotency_key TEXT,
                actor TEXT NOT NULL,
                env TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS v2_ledger_entries (
                ledger_id TEXT PRIMARY KEY,
                cash_id TEXT NOT NULL,
                account_id TEXT NOT NULL,
                direction TEXT NOT NULL,
                amount_cents INTEGER NOT NULL,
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
               (account_id, owner, label, currency, status, env, created_at)
               VALUES (?, 'system', 'Tesorería Interna RMV (Contrapartida)', 'MXN', 'active', ?, ?)""",
            (RMV_TREASURY_ACC, RMV_CASH_ENV, _now_iso()),
        )
        db.commit()
    finally:
        if own:
            db.close()


_init_cash_v2_tables()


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
                    if admin_only and g.rol not in ROLES_ADMIN:
                        return _v2_json({"error": "se requiere rol administrador"}, 403)
                    return f(*args, **kwargs)
                except Exception as e:
                    return _v2_json({"error": f"token inválido: {e}"}, 401)

            if svc_key and not admin_only:
                db = get_db()
                row = db.execute(
                    "SELECT * FROM v2_services WHERE key_hash = ? AND active = 1",
                    (_sha256_hex(svc_key),),
                ).fetchone()
                if not row:
                    return _v2_json({"error": "X-Service-Key inválida o inactiva"}, 401)
                scopes = set(json.loads(row["scopes"]))
                if required_scope and required_scope not in scopes and "*" not in scopes:
                    return _v2_json({"error": f"scope insuficiente: se requiere {required_scope}"}, 403)
                g.usuario = row["name"]
                g.rol = "service"
                g.actor = f"svc:{row['service_id']}"
                g.service_id = row["service_id"]
                return f(*args, **kwargs)

            return _v2_json({"error": "autenticación requerida (Bearer JWT o X-Service-Key)"}, 401)
        return wrapper
    return decorator


def _idempotent_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        _correlation_id()
        ikey = (request.headers.get("Idempotency-Key") or "").strip()
        if not ikey or len(ikey) < 8 or len(ikey) > 128:
            return _v2_json(
                {"error": "cabecera Idempotency-Key obligatoria (8-128 caracteres)"},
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
                return _v2_json(
                    {"error": "Idempotency-Key reutilizada con un cuerpo distinto"},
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


def _account_balance_cents(db, account_id: str) -> int:
    row = db.execute(
        """SELECT
             COALESCE(SUM(CASE WHEN direction='credit' THEN amount_cents ELSE 0 END), 0) -
             COALESCE(SUM(CASE WHEN direction='debit'  THEN amount_cents ELSE 0 END), 0) AS bal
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


def _post_double_entry(db, cash_id: str, debit_acc: str, credit_acc: str, amount_cents: int, currency="MXN"):
    now = _now_iso()
    led_d = _new_id("rmv_led")
    led_c = _new_id("rmv_led")
    db.execute(
        """INSERT INTO v2_ledger_entries
           (ledger_id, cash_id, account_id, direction, amount_cents, currency, created_at)
           VALUES (?, ?, ?, 'debit', ?, ?, ?)""",
        (led_d, cash_id, debit_acc, amount_cents, currency, now),
    )
    db.execute(
        """INSERT INTO v2_ledger_entries
           (ledger_id, cash_id, account_id, direction, amount_cents, currency, created_at)
           VALUES (?, ?, ?, 'credit', ?, ?, ?)""",
        (led_c, cash_id, credit_acc, amount_cents, currency, now),
    )
    return [led_d, led_c]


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
        "mode": RMV_CASH_ENV,
        "limits": {"max_cash_out_mxn": f"{RMV_CASH_MAX_OUT:.2f}"},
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
def v2_services_register():
    body = request.get_json(silent=True) or {}
    name = (body.get("name") or "").strip()
    if not name or len(name) > 80:
        return _v2_json({"error": "name obligatorio (máx. 80 caracteres)"}, 400)
    scopes = body.get("scopes") or ["services:read", "cash:read", "cash:write"]
    if not isinstance(scopes, list) or not all(isinstance(s, str) for s in scopes):
        return _v2_json({"error": "scopes debe ser una lista de strings"}, 400)

    service_id = _new_id("rmv_svc")
    prefix = "rmv_live_" if RMV_CASH_ENV == "live" else "rmv_test_"
    raw_key = prefix + secrets.token_urlsafe(32)
    webhook_secret = "whsec_" + secrets.token_urlsafe(32)

    db = get_db()
    db.execute(
        """INSERT INTO v2_services
           (service_id, name, scopes, env, key_prefix, key_hash, webhook_secret, active, created_by, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)""",
        (service_id, name, json.dumps(scopes), RMV_CASH_ENV, prefix, _sha256_hex(raw_key), webhook_secret, g.actor, _now_iso()),
    )
    _record_event(db, "service.registered", {"service_id": service_id, "name": name, "scopes": scopes}, service_id=service_id)
    db.commit()

    return _v2_json({
        "service_id": service_id,
        "name": name,
        "scopes": scopes,
        "api_key": raw_key,
        "webhook_secret": webhook_secret,
        "notice": "Guarda api_key y webhook_secret ahora; no se vuelven a mostrar.",
    }, 201)


@app.route("/api/v2/webhooks/inbound", methods=["POST"])
def v2_webhooks_inbound():
    _correlation_id()
    service_id = (request.headers.get("X-RMV-Service-ID") or "").strip()
    ts_str = (request.headers.get("X-RMV-Timestamp") or "").strip()
    sig = (request.headers.get("X-RMV-Signature") or "").strip()
    if not service_id or not ts_str or not sig:
        return _v2_json({"error": "faltan cabeceras X-RMV-Service-ID, X-RMV-Timestamp o X-RMV-Signature"}, 400)

    try:
        ts = int(ts_str)
    except ValueError:
        return _v2_json({"error": "X-RMV-Timestamp inválido"}, 400)

    if abs(int(time.time()) - ts) > RMV_CASH_WEBHOOK_WINDOW_SEC:
        return _v2_json({"error": "webhook fuera de ventana de tiempo (posible replay)"}, 401)

    db = get_db()
    row = db.execute(
        "SELECT webhook_secret FROM v2_services WHERE service_id = ? AND active = 1",
        (service_id,),
    ).fetchone()
    if not row:
        return _v2_json({"error": "servicio no reconocido o inactivo"}, 401)

    raw_body = request.get_data(as_text=True) or ""
    expected = hmac.new(
        row["webhook_secret"].encode("utf-8"),
        f"{ts_str}.{raw_body}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return _v2_json({"error": "firma HMAC-SHA256 inválida"}, 401)

    try:
        payload = json.loads(raw_body) if raw_body else {}
    except Exception:
        return _v2_json({"error": "JSON inválido"}, 400)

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
    if not owner or len(currency) != 3:
        return _v2_json({"error": "owner y currency (3 letras) obligatorios"}, 400)

    acc_id = _new_id("rmv_acc")
    now = _now_iso()
    db = get_db()
    db.execute(
        """INSERT INTO v2_accounts (account_id, owner, label, currency, status, env, created_at)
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
        "balance": "0.00",
        "status": "active",
        "created_at": now,
    }, 201)


@app.route("/api/v2/accounts", methods=["GET"])
@_v2_auth(required_scope="cash:read")
def v2_accounts_list():
    db = get_db()
    rows = db.execute(
        "SELECT account_id, owner, label, currency, status, env, created_at FROM v2_accounts WHERE account_id != ? ORDER BY created_at DESC",
        (RMV_TREASURY_ACC,),
    ).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d["balance"] = _from_cents(_account_balance_cents(db, d["account_id"]))
        items.append(d)
    return _v2_json({"accounts": items, "total": len(items)})


# ─── 3. MOVIMIENTO CASH (in / out / transfer / confirm / reverse) ───
@app.route("/api/v2/cash/in", methods=["POST"])
@_v2_auth(required_scope="cash:write")
@_idempotent_required
def v2_cash_in():
    body = request.get_json(silent=True) or {}
    acc_id = (body.get("account_id") or "").strip()
    amt = _parse_amount(body.get("amount"))
    reference = (body.get("reference") or "").strip()[:120]
    auto_settle = bool(body.get("auto_settle", True))
    metadata = body.get("metadata") if isinstance(body.get("metadata"), dict) else {}

    if not acc_id or not amt:
        return _v2_json({"error": "account_id y amount (> 0) obligatorios"}, 400)

    db = get_db()
    acc = db.execute("SELECT * FROM v2_accounts WHERE account_id = ? AND status = 'active'", (acc_id,)).fetchone()
    if not acc:
        return _v2_json({"error": "cuenta destino no encontrada o inactiva"}, 404)

    cash_id = _new_id("rmv_cash")
    cents = _cents(amt)
    now = _now_iso()
    status = "settled" if auto_settle else "pending"

    db.execute(
        """INSERT INTO v2_cash_movements
           (cash_id, kind, status, from_account, to_account, amount_cents, currency, reference,
            metadata_json, correlation_id, idempotency_key, actor, env, created_at, updated_at)
           VALUES (?, 'cash_in', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (cash_id, status, RMV_TREASURY_ACC, acc_id, cents, acc["currency"], reference,
         json.dumps(metadata), _correlation_id(), g.idempotency_key, g.actor, RMV_CASH_ENV, now, now),
    )
    ledger_ids = []
    if auto_settle:
        ledger_ids = _post_double_entry(db, cash_id, RMV_TREASURY_ACC, acc_id, cents, acc["currency"])
    _record_event(db, f"cash.in.{status}", {"cash_id": cash_id, "account_id": acc_id, "amount": f"{amt:.2f}"}, cash_id=cash_id)
    db.commit()

    return _v2_json({
        "cash_id": cash_id,
        "kind": "cash_in",
        "status": status,
        "account_id": acc_id,
        "amount": f"{amt:.2f}",
        "currency": acc["currency"],
        "balance_after": _from_cents(_account_balance_cents(db, acc_id)),
        "ledger_ids": ledger_ids,
        "created_at": now,
    }, 201)


@app.route("/api/v2/cash/out", methods=["POST"])
@_v2_auth(required_scope="cash:write")
@_idempotent_required
def v2_cash_out():
    body = request.get_json(silent=True) or {}
    acc_id = (body.get("account_id") or "").strip()
    amt = _parse_amount(body.get("amount"))
    reference = (body.get("reference") or "").strip()[:120]
    auto_settle = bool(body.get("auto_settle", False))
    metadata = body.get("metadata") if isinstance(body.get("metadata"), dict) else {}

    if not acc_id or not amt:
        return _v2_json({"error": "account_id y amount (> 0) obligatorios"}, 400)
    if amt > RMV_CASH_MAX_OUT:
        return _v2_json({"error": f"monto excede tope por operación ({RMV_CASH_MAX_OUT:.2f} MXN)"}, 422)

    db = get_db()
    acc = db.execute("SELECT * FROM v2_accounts WHERE account_id = ? AND status = 'active'", (acc_id,)).fetchone()
    if not acc:
        return _v2_json({"error": "cuenta origen no encontrada o inactiva"}, 404)

    cents = _cents(amt)
    bal = _account_balance_cents(db, acc_id)
    if bal < cents:
        return _v2_json({"error": "saldo insuficiente", "available": _from_cents(bal)}, 422)

    cash_id = _new_id("rmv_cash")
    now = _now_iso()
    status = "settled" if auto_settle else "pending"

    db.execute(
        """INSERT INTO v2_cash_movements
           (cash_id, kind, status, from_account, to_account, amount_cents, currency, reference,
            metadata_json, correlation_id, idempotency_key, actor, env, created_at, updated_at)
           VALUES (?, 'cash_out', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (cash_id, status, acc_id, RMV_TREASURY_ACC, cents, acc["currency"], reference,
         json.dumps(metadata), _correlation_id(), g.idempotency_key, g.actor, RMV_CASH_ENV, now, now),
    )
    ledger_ids = []
    if auto_settle:
        ledger_ids = _post_double_entry(db, cash_id, acc_id, RMV_TREASURY_ACC, cents, acc["currency"])
    _record_event(db, f"cash.out.{status}", {"cash_id": cash_id, "account_id": acc_id, "amount": f"{amt:.2f}"}, cash_id=cash_id)
    db.commit()

    return _v2_json({
        "cash_id": cash_id,
        "kind": "cash_out",
        "status": status,
        "account_id": acc_id,
        "amount": f"{amt:.2f}",
        "currency": acc["currency"],
        "balance_after": _from_cents(_account_balance_cents(db, acc_id)),
        "ledger_ids": ledger_ids,
        "created_at": now,
    }, 201)


@app.route("/api/v2/cash/transfer", methods=["POST"])
@_v2_auth(required_scope="cash:write")
@_idempotent_required
def v2_cash_transfer():
    body = request.get_json(silent=True) or {}
    from_acc = (body.get("from_account_id") or "").strip()
    to_acc = (body.get("to_account_id") or "").strip()
    amt = _parse_amount(body.get("amount"))
    reference = (body.get("reference") or "").strip()[:120]
    metadata = body.get("metadata") if isinstance(body.get("metadata"), dict) else {}

    if not from_acc or not to_acc or not amt:
        return _v2_json({"error": "from_account_id, to_account_id y amount (> 0) obligatorios"}, 400)
    if from_acc == to_acc:
        return _v2_json({"error": "la cuenta origen y destino no pueden ser iguales"}, 400)

    db = get_db()
    a1 = db.execute("SELECT * FROM v2_accounts WHERE account_id = ? AND status = 'active'", (from_acc,)).fetchone()
    a2 = db.execute("SELECT * FROM v2_accounts WHERE account_id = ? AND status = 'active'", (to_acc,)).fetchone()
    if not a1 or not a2:
        return _v2_json({"error": "cuenta origen o destino no encontrada o inactiva"}, 404)
    if a1["currency"] != a2["currency"]:
        return _v2_json({"error": "las cuentas deben tener la misma moneda"}, 422)

    cents = _cents(amt)
    bal = _account_balance_cents(db, from_acc)
    if bal < cents:
        return _v2_json({"error": "saldo insuficiente", "available": _from_cents(bal)}, 422)

    cash_id = _new_id("rmv_cash")
    now = _now_iso()
    db.execute(
        """INSERT INTO v2_cash_movements
           (cash_id, kind, status, from_account, to_account, amount_cents, currency, reference,
            metadata_json, correlation_id, idempotency_key, actor, env, created_at, updated_at)
           VALUES (?, 'transfer', 'settled', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (cash_id, from_acc, to_acc, cents, a1["currency"], reference,
         json.dumps(metadata), _correlation_id(), g.idempotency_key, g.actor, RMV_CASH_ENV, now, now),
    )
    ledger_ids = _post_double_entry(db, cash_id, from_acc, to_acc, cents, a1["currency"])
    _record_event(
        db,
        "cash.transfer.settled",
        {"cash_id": cash_id, "from": from_acc, "to": to_acc, "amount": f"{amt:.2f}"},
        cash_id=cash_id,
    )
    db.commit()

    return _v2_json({
        "cash_id": cash_id,
        "kind": "transfer",
        "status": "settled",
        "from_account_id": from_acc,
        "to_account_id": to_acc,
        "amount": f"{amt:.2f}",
        "currency": a1["currency"],
        "from_balance_after": _from_cents(_account_balance_cents(db, from_acc)),
        "to_balance_after": _from_cents(_account_balance_cents(db, to_acc)),
        "ledger_ids": ledger_ids,
        "created_at": now,
    }, 201)


@app.route("/api/v2/cash/<cash_id>/confirm", methods=["POST"])
@_v2_auth(required_scope="cash:write")
@_idempotent_required
def v2_cash_confirm(cash_id):
    db = get_db()
    m = db.execute("SELECT * FROM v2_cash_movements WHERE cash_id = ?", (cash_id,)).fetchone()
    if not m:
        return _v2_json({"error": "movimiento no encontrado"}, 404)
    if m["status"] != "pending":
        return _v2_json({"error": f"solo se confirman movimientos pending (actual: {m['status']})"}, 409)

    if m["kind"] == "cash_out":
        bal = _account_balance_cents(db, m["from_account"])
        if bal < m["amount_cents"]:
            return _v2_json({"error": "saldo insuficiente al confirmar", "available": _from_cents(bal)}, 422)

    now = _now_iso()
    db.execute("UPDATE v2_cash_movements SET status = 'settled', updated_at = ? WHERE cash_id = ?", (now, cash_id))
    ledger_ids = _post_double_entry(db, cash_id, m["from_account"], m["to_account"], m["amount_cents"], m["currency"])
    _record_event(db, "cash.confirmed", {"cash_id": cash_id, "actor": g.actor}, cash_id=cash_id)
    db.commit()

    return _v2_json({
        "cash_id": cash_id,
        "status": "settled",
        "ledger_ids": ledger_ids,
        "updated_at": now,
    })


@app.route("/api/v2/cash/<cash_id>/reverse", methods=["POST"])
@_v2_auth(required_scope="cash:write")
@_idempotent_required
def v2_cash_reverse(cash_id):
    body = request.get_json(silent=True) or {}
    reason = (body.get("reason") or "reversa solicitada").strip()[:160]

    db = get_db()
    m = db.execute("SELECT * FROM v2_cash_movements WHERE cash_id = ?", (cash_id,)).fetchone()
    if not m:
        return _v2_json({"error": "movimiento no encontrado"}, 404)
    if m["status"] == "reversed":
        return _v2_json({"error": "el movimiento ya fue revertido"}, 409)

    now = _now_iso()
    ledger_ids = []
    if m["status"] == "settled":
        ledger_ids = _post_double_entry(db, cash_id, m["to_account"], m["from_account"], m["amount_cents"], m["currency"])

    db.execute("UPDATE v2_cash_movements SET status = 'reversed', updated_at = ? WHERE cash_id = ?", (now, cash_id))
    _record_event(db, "cash.reversed", {"cash_id": cash_id, "reason": reason, "actor": g.actor}, cash_id=cash_id)
    db.commit()

    return _v2_json({
        "cash_id": cash_id,
        "status": "reversed",
        "reason": reason,
        "compensating_ledger_ids": ledger_ids,
        "updated_at": now,
    })


# ─── 4. TRAZABILIDAD, LEDGER Y CONCILIACIÓN ───
@app.route("/api/v2/cash/flow/<cash_id>", methods=["GET"])
@_v2_auth(required_scope="cash:read")
def v2_cash_flow(cash_id):
    db = get_db()
    m = db.execute("SELECT * FROM v2_cash_movements WHERE cash_id = ?", (cash_id,)).fetchone()
    if not m:
        return _v2_json({"error": "movimiento no encontrado"}, 404)

    ledger = [
        {
            "ledger_id": r["ledger_id"],
            "account_id": r["account_id"],
            "direction": r["direction"],
            "amount": _from_cents(r["amount_cents"]),
            "currency": r["currency"],
            "created_at": r["created_at"],
        }
        for r in db.execute(
            "SELECT * FROM v2_ledger_entries WHERE cash_id = ? ORDER BY created_at ASC",
            (cash_id,),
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
            "kind": m["kind"],
            "status": m["status"],
            "from_account": m["from_account"],
            "to_account": m["to_account"],
            "amount": _from_cents(m["amount_cents"]),
            "currency": m["currency"],
            "reference": m["reference"],
            "actor": m["actor"],
            "idempotency_key": m["idempotency_key"],
            "created_at": m["created_at"],
            "updated_at": m["updated_at"],
        },
        "ledger": ledger,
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
            "amount": _from_cents(r["amount_cents"]),
            "currency": r["currency"],
            "created_at": r["created_at"],
        }
        for r in rows
    ]
    return _v2_json({"entries": items, "limit": limit, "offset": offset})


@app.route("/api/v2/cash/reconcile", methods=["POST"])
@_v2_auth(required_scope="cash:read")
def v2_cash_reconcile():
    db = get_db()
    totals = db.execute(
        """SELECT
             COALESCE(SUM(CASE WHEN direction='debit'  THEN amount_cents ELSE 0 END), 0) AS total_debit,
             COALESCE(SUM(CASE WHEN direction='credit' THEN amount_cents ELSE 0 END), 0) AS total_credit,
             COUNT(*) AS entry_count
           FROM v2_ledger_entries"""
    ).fetchone()
    by_status = {
        r["status"]: {"count": r["c"], "amount": _from_cents(r["s"] or 0)}
        for r in db.execute(
            "SELECT status, COUNT(*) AS c, SUM(amount_cents) AS s FROM v2_cash_movements GROUP BY status"
        ).fetchall()
    }
    td = int(totals["total_debit"] or 0)
    tc = int(totals["total_credit"] or 0)
    balanced = td == tc

    evt_id = _record_event(
        db,
        "cash.reconciled",
        {"balanced": balanced, "total_debit": _from_cents(td), "total_credit": _from_cents(tc)},
    )
    db.commit()

    return _v2_json({
        "reconcile_event_id": evt_id,
        "balanced": balanced,
        "difference": _from_cents(abs(td - tc)),
        "total_debit": _from_cents(td),
        "total_credit": _from_cents(tc),
        "ledger_entries": totals["entry_count"],
        "movements_by_status": by_status,
        "timestamp": _now_iso(),
    })
