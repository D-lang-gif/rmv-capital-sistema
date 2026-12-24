import os
import sys
import time
import json
import hmac
import hashlib
import tempfile
import unittest
from pathlib import Path

_TMP = tempfile.TemporaryDirectory()
_TMP_DIR = Path(_TMP.name)
os.environ["RMV_DB_PATH"] = str(_TMP_DIR / "test_rmv_v201.db")
os.environ["RMV_MODULES_DIR"] = str(Path(__file__).resolve().parent.parent / "api" / "modules")
os.environ["RMV_SECRET_KEY"] = "test-jwt-secret-key-0123456789"
os.environ["RMV_KEYS_FILE"] = str(_TMP_DIR / "master_keys.json")
os.environ["RMV_GENERAR_LLAVES"] = "1"
os.environ["RMV_CASH_ENV"] = "sandbox"
os.environ["RMV_CASH_MAX_OUT_MINOR"] = "1000000"  # 10,000.00 MXN

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "api"))
import jwt
import app as rmv_app


class TestCashV201Contract(unittest.TestCase):
    def setUp(self):
        self.client = rmv_app.app.test_client()
        self.admin_token = jwt.encode(
            {"usuario": "coronel_test", "rol": "soberano"},
            rmv_app.app.config["SECRET_KEY"],
            algorithm="HS256",
        )
        self.admin_headers = {"Authorization": f"Bearer {self.admin_token}"}

    def test_v201_four_financial_locks_and_full_flow(self):
        # 1. Candado #2: bloquear environment: live con 403 en modo sandbox
        r_live = self.client.post(
            "/api/v2/services/register",
            headers={**self.admin_headers, "Idempotency-Key": "idem-reg-live-0001"},
            json={"name": "prod-attempt", "scopes": ["cash:read"], "environment": "live"},
        )
        self.assertEqual(r_live.status_code, 403)
        self.assertEqual(r_live.get_json()["code"], "SANDBOX_LOCK_ACTIVE")

        # 2. Registrar servicio sandbox con todos los scopes v2.0.1
        r = self.client.post(
            "/api/v2/services/register",
            headers={**self.admin_headers, "Idempotency-Key": "idem-reg-sbx-0001"},
            json={
                "name": "conector-caja",
                "scopes": ["services:read", "cash:read", "cash:write", "cash:reconcile"],
                "environment": "sandbox",
            },
        )
        self.assertEqual(r.status_code, 201)
        svc = r.get_json()
        self.assertTrue(svc["service_id"].startswith("rmv_svc_"))
        self.assertTrue(svc["api_key"].startswith("rmv_test_"))
        self.assertEqual(svc["environment"], "sandbox")
        svc_headers = {"X-Service-Key": svc["api_key"], "X-Correlation-ID": "rmv_req_TRACE201"}

        # 3. Salud y candado sandbox
        st = self.client.get("/api/v2/services/status", headers=svc_headers).get_json()
        self.assertEqual(st["environment"], "sandbox")
        self.assertTrue(st["sandbox_lock"])

        # 4. Crear dos cuentas rmv_acc_
        a1 = self.client.post("/api/v2/accounts", headers=svc_headers, json={"owner": "caja_norte", "label": "Caja Norte"}).get_json()["account_id"]
        a2 = self.client.post("/api/v2/accounts", headers=svc_headers, json={"owner": "caja_sur", "label": "Caja Sur"}).get_json()["account_id"]

        # 5. Candado #1: rechazar flotantes en amount_minor
        r_flt = self.client.post(
            "/api/v2/cash/in",
            headers={**svc_headers, "Idempotency-Key": "idem-float-0001"},
            json={"account_id": a1, "amount_minor": 500.25, "currency": "MXN"},
        )
        self.assertEqual(r_flt.status_code, 400)
        self.assertEqual(r_flt.get_json()["code"], "INVALID_AMOUNT")

        # 6. Cash IN con entero exacto (500000 centavos = 5000.00 MXN) + replay + conflicto 409
        h_in = {**svc_headers, "Idempotency-Key": "idem-in-exact-0001"}
        r_in = self.client.post(
            "/api/v2/cash/in",
            headers=h_in,
            json={"account_id": a1, "amount_minor": 500000, "currency": "MXN", "channel": "spei", "concept": "fondeo"},
        )
        self.assertEqual(r_in.status_code, 201)
        d_in = r_in.get_json()
        self.assertEqual(d_in["environment"], "sandbox")
        self.assertEqual(d_in["amount_minor"], 500000)
        self.assertEqual(d_in["amount_decimal"], "5000.00")
        self.assertEqual(len(d_in["ledger_entries"]), 2)

        # Replay exacto
        r_rep = self.client.post(
            "/api/v2/cash/in",
            headers=h_in,
            json={"account_id": a1, "amount_minor": 500000, "currency": "MXN", "channel": "spei", "concept": "fondeo"},
        )
        self.assertEqual(r_rep.status_code, 201)
        self.assertEqual(r_rep.headers.get("X-Idempotent-Replay"), "true")

        # Candado #4b: 409 Conflict por colisión de Idempotency-Key con distinto payload
        r_conf = self.client.post(
            "/api/v2/cash/in",
            headers=h_in,
            json={"account_id": a1, "amount_minor": 999900, "currency": "MXN"},
        )
        self.assertEqual(r_conf.status_code, 409)
        self.assertEqual(r_conf.get_json()["code"], "IDEMPOTENCY_CONFLICT")

        # 7. Transferencia interna a1 -> a2 usando counterparty_account_id (125050 = 1250.50 MXN)
        r_tr = self.client.post(
            "/api/v2/cash/transfer",
            headers={**svc_headers, "Idempotency-Key": "idem-tr-201-0001"},
            json={"account_id": a1, "counterparty_account_id": a2, "amount_minor": 125050, "currency": "MXN", "channel": "internal"},
        )
        self.assertEqual(r_tr.status_code, 201)
        self.assertEqual(r_tr.get_json()["from_balance_after_minor"], 374950)
        self.assertEqual(r_tr.get_json()["to_balance_after_minor"], 125050)

        # 8. Cash OUT (pending -> confirm -> settled) + Candado #3: Reversa contable
        r_out = self.client.post(
            "/api/v2/cash/out",
            headers={**svc_headers, "Idempotency-Key": "idem-out-201-0001"},
            json={"account_id": a2, "amount_minor": 25050, "currency": "MXN", "channel": "atm", "auto_settle": False},
        )
        self.assertEqual(r_out.status_code, 201)
        out_id = r_out.get_json()["cash_id"]

        # Separacion creacion/aprobacion: el servicio con solo cash:write no puede confirmar
        r_cf_denied = self.client.post(
            f"/api/v2/cash/{out_id}/confirm",
            headers={**svc_headers, "Idempotency-Key": "idem-out-cf-deny-01"},
        )
        self.assertEqual(r_cf_denied.status_code, 403)
        self.assertEqual(r_cf_denied.get_json()["code"], "INSUFFICIENT_SCOPE")

        # El admin registra un aprobador con cash:approve
        r_ap = self.client.post(
            "/api/v2/services/register",
            headers={**self.admin_headers, "Idempotency-Key": "idem-reg-aprob-0001"},
            json={"name": "aprobador-caja", "scopes": ["cash:read", "cash:approve"], "environment": "sandbox"},
        )
        self.assertEqual(r_ap.status_code, 201)
        aprob = r_ap.get_json()
        aprob_headers = {"X-Service-Key": aprob["api_key"]}

        r_cf = self.client.post(
            f"/api/v2/cash/{out_id}/confirm",
            headers={**aprob_headers, "Idempotency-Key": "idem-out-cf-0001"},
        )
        self.assertEqual(r_cf.status_code, 200)

        # auto_settle arriba del monto bajo queda pending
        r_big = self.client.post(
            "/api/v2/cash/out",
            headers={**svc_headers, "Idempotency-Key": "idem-out-big-0001"},
            json={"account_id": a1, "amount_minor": 50000, "currency": "MXN", "channel": "internal", "auto_settle": True},
        )
        self.assertEqual(r_big.status_code, 201)
        self.assertEqual(r_big.get_json()["status"], "pending")
        self.assertTrue(r_big.get_json()["auto_settle_blocked"])

        # auto_settle de monto bajo si se liquida
        r_small = self.client.post(
            "/api/v2/cash/out",
            headers={**svc_headers, "Idempotency-Key": "idem-out-small-001"},
            json={"account_id": a1, "amount_minor": 1000, "currency": "MXN", "channel": "internal", "auto_settle": True},
        )
        self.assertEqual(r_small.status_code, 201)
        self.assertEqual(r_small.get_json()["status"], "settled")

        # webhook_secret cifrado en reposo
        import sqlite3
        con = sqlite3.connect(os.environ["RMV_DB_PATH"])
        stored = con.execute("SELECT webhook_secret FROM v2_services WHERE service_id = ?", (svc["service_id"],)).fetchone()[0]
        con.close()
        self.assertTrue(stored.startswith("enc:"))
        self.assertNotIn(svc["webhook_secret"], stored)

        r_rev = self.client.post(
            f"/api/v2/cash/{out_id}/reverse",
            headers={**svc_headers, "Idempotency-Key": "idem-out-rev-0001"},
            json={"reason": "devolucion_operativa"},
        )
        self.assertEqual(r_rev.status_code, 201)
        d_rev = r_rev.get_json()
        self.assertEqual(d_rev["reversed_from_cash_id"], out_id)
        self.assertEqual(d_rev["status"], "reversed")
        self.assertEqual(len(d_rev["ledger_entries"]), 2)

        # Flujo incluye los 4 asientos (2 originales + 2 de contra-asiento)
        flow = self.client.get(f"/api/v2/cash/flow/{out_id}", headers=svc_headers).get_json()
        self.assertEqual(len(flow["ledger_entries"]), 4)

        # 9. Candado #4a: Webhook sin X-Service-Key, solo HMAC-SHA256 + ventana <= 300s
        ts = str(int(time.time()))
        wh_body = json.dumps({"type": "gateway.settled", "cash_id": out_id})
        sig = hmac.new(svc["webhook_secret"].encode(), f"{ts}.{wh_body}".encode(), hashlib.sha256).hexdigest()
        r_wh = self.client.post(
            "/api/v2/webhooks/inbound",
            data=wh_body,
            content_type="application/json",
            headers={"X-RMV-Service-ID": svc["service_id"], "X-RMV-Timestamp": ts, "X-RMV-Signature": sig},
        )
        self.assertEqual(r_wh.status_code, 200)

        old_ts = str(int(time.time()) - 400)
        old_sig = hmac.new(svc["webhook_secret"].encode(), f"{old_ts}.{wh_body}".encode(), hashlib.sha256).hexdigest()
        r_wh_old = self.client.post(
            "/api/v2/webhooks/inbound",
            data=wh_body,
            content_type="application/json",
            headers={"X-RMV-Service-ID": svc["service_id"], "X-RMV-Timestamp": old_ts, "X-RMV-Signature": old_sig},
        )
        self.assertEqual(r_wh_old.status_code, 401)
        self.assertEqual(r_wh_old.get_json()["code"], "WEBHOOK_REPLAY_WINDOW")

        # 10. Conciliación contable en partida doble (débitos == créditos)
        rec = self.client.post("/api/v2/cash/reconcile", headers=svc_headers).get_json()
        self.assertTrue(rec["balanced"])
        self.assertEqual(rec["difference_minor"], 0)
        self.assertEqual(rec["difference_decimal"], "0.00")


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestCashV201ProductionSuite(unittest.TestCase):
    """Suite de produccion con trazabilidad REQ-01..REQ-09 (seguridad, bordes y concurrencia)."""

    @classmethod
    def setUpClass(cls):
        cls.client = rmv_app.app.test_client()
        cls.admin_token = jwt.encode(
            {"usuario": "coronel_prod_test", "rol": "soberano"},
            rmv_app.app.config["SECRET_KEY"],
            algorithm="HS256",
        )
        cls.admin_headers = {"Authorization": f"Bearer {cls.admin_token}"}
        cls.writer = cls._register("suite-writer", ["services:read", "cash:read", "cash:write"], "idem-suite-wr-1")
        cls.approver = cls._register("suite-approver", ["cash:read", "cash:approve"], "idem-suite-ap-1")
        cls.auditor = cls._register("suite-auditor", ["cash:read", "cash:reconcile"], "idem-suite-au-1")

    @classmethod
    def _register(cls, name, scopes, idem):
        r = cls.client.post(
            "/api/v2/services/register",
            headers={**cls.admin_headers, "Idempotency-Key": idem},
            json={"name": name, "scopes": scopes, "environment": "sandbox"},
        )
        assert r.status_code == 201, r.get_data(as_text=True)
        return r.get_json()

    def _new_account(self, owner):
        r = self.client.post(
            "/api/v2/accounts",
            headers={"X-Service-Key": self.writer["api_key"]},
            json={"owner": owner, "label": f"Cuenta {owner}"},
        )
        self.assertEqual(r.status_code, 201)
        return r.get_json()["account_id"]

    def test_req01_auth_and_sandbox_boundaries(self):
        r_no_key = self.client.get("/api/v2/services/status")
        self.assertEqual(r_no_key.status_code, 401)
        r_bad_key = self.client.get("/api/v2/services/status", headers={"X-Service-Key": "rmv_test_invalid"})
        self.assertEqual(r_bad_key.status_code, 401)
        non_admin = jwt.encode({"usuario": "ejecutivo_ops", "rol": "ejecutivo"}, rmv_app.app.config["SECRET_KEY"], algorithm="HS256")
        r_non_adm = self.client.post(
            "/api/v2/services/register",
            headers={"Authorization": f"Bearer {non_admin}", "Idempotency-Key": "idem-nonadm-1"},
            json={"name": "unauth", "scopes": ["cash:read"], "environment": "sandbox"},
        )
        self.assertIn(r_non_adm.status_code, (401, 403))

    def test_req02_amount_minor_strict_integer_validation(self):
        acc = self._new_account("val_amounts")
        bad_values = [12.34, "1000", True, False, 0, -500, None]
        for idx, val in enumerate(bad_values):
            r = self.client.post(
                "/api/v2/cash/in",
                headers={"X-Service-Key": self.writer["api_key"], "Idempotency-Key": f"idem-bad-amt-{idx}"},
                json={"account_id": acc, "amount_minor": val, "currency": "MXN"},
            )
            self.assertEqual(r.status_code, 400, f"Valor invalido aceptado: {val!r}")
            self.assertEqual(r.get_json()["code"], "INVALID_AMOUNT")

    def test_req03_missing_idempotency_key_rejected(self):
        acc = self._new_account("no_idem")
        r = self.client.post(
            "/api/v2/cash/in",
            headers={"X-Service-Key": self.writer["api_key"]},
            json={"account_id": acc, "amount_minor": 1000, "currency": "MXN"},
        )
        self.assertEqual(r.status_code, 400)

    def test_req05_limits_insufficient_balance_and_reconcile_scope(self):
        acc = self._new_account("limits_test")
        # Sin saldo suficiente
        r_insuf = self.client.post(
            "/api/v2/cash/out",
            headers={"X-Service-Key": self.writer["api_key"], "Idempotency-Key": "idem-insuf-1"},
            json={"account_id": acc, "amount_minor": 5000, "currency": "MXN", "auto_settle": False},
        )
        self.assertIn(r_insuf.status_code, (400, 409, 422))

        # Exceder tope RMV_CASH_MAX_OUT_MINOR (1,000,000)
        r_over = self.client.post(
            "/api/v2/cash/out",
            headers={"X-Service-Key": self.writer["api_key"], "Idempotency-Key": "idem-over-max-1"},
            json={"account_id": acc, "amount_minor": 2000000, "currency": "MXN", "auto_settle": False},
        )
        self.assertIn(r_over.status_code, (400, 403, 422))

        # Writer sin cash:reconcile no puede conciliar
        r_rec_deny = self.client.post("/api/v2/cash/reconcile", headers={"X-Service-Key": self.writer["api_key"]})
        self.assertEqual(r_rec_deny.status_code, 403)

    def test_req06_double_reverse_prevented(self):
        acc = self._new_account("double_rev")
        r_in = self.client.post(
            "/api/v2/cash/in",
            headers={"X-Service-Key": self.writer["api_key"], "Idempotency-Key": "idem-drev-in-1"},
            json={"account_id": acc, "amount_minor": 5000, "currency": "MXN"},
        )
        self.assertEqual(r_in.status_code, 201)
        cid = r_in.get_json()["cash_id"]

        r_rev1 = self.client.post(
            f"/api/v2/cash/{cid}/reverse",
            headers={"X-Service-Key": self.writer["api_key"], "Idempotency-Key": "idem-drev-r1"},
            json={"reason": "primera_reversa"},
        )
        self.assertEqual(r_rev1.status_code, 201)

        r_rev2 = self.client.post(
            f"/api/v2/cash/{cid}/reverse",
            headers={"X-Service-Key": self.writer["api_key"], "Idempotency-Key": "idem-drev-r2"},
            json={"reason": "segunda_reversa_duplicada"},
        )
        self.assertIn(r_rev2.status_code, (400, 409))

    def test_req07_webhook_hmac_security_edges(self):
        body = json.dumps({"type": "gateway.ping"})
        ts = str(int(time.time()))
        # Firma invalida
        r_bad_sig = self.client.post(
            "/api/v2/webhooks/inbound",
            data=body,
            content_type="application/json",
            headers={"X-RMV-Service-ID": self.writer["service_id"], "X-RMV-Timestamp": ts, "X-RMV-Signature": "0" * 64},
        )
        self.assertEqual(r_bad_sig.status_code, 401)

        # Timestamp futuro fuera de ventana (>300s)
        fut_ts = str(int(time.time()) + 400)
        fut_sig = hmac.new(self.writer["webhook_secret"].encode(), f"{fut_ts}.{body}".encode(), hashlib.sha256).hexdigest()
        r_fut = self.client.post(
            "/api/v2/webhooks/inbound",
            data=body,
            content_type="application/json",
            headers={"X-RMV-Service-ID": self.writer["service_id"], "X-RMV-Timestamp": fut_ts, "X-RMV-Signature": fut_sig},
        )
        self.assertEqual(r_fut.status_code, 401)

        # Sin headers HMAC
        r_miss = self.client.post("/api/v2/webhooks/inbound", data=body, content_type="application/json")
        self.assertIn(r_miss.status_code, (400, 401))

    def test_req08_concurrent_cash_out_prevents_double_spend(self):
        import concurrent.futures
        acc = self._new_account("concurrency_box")
        r_in = self.client.post(
            "/api/v2/cash/in",
            headers={"X-Service-Key": self.writer["api_key"], "Idempotency-Key": "idem-conc-in-1"},
            json={"account_id": acc, "amount_minor": 2000, "currency": "MXN"},
        )
        self.assertEqual(r_in.status_code, 201)

        def attempt(idx):
            c = rmv_app.app.test_client()
            resp = c.post(
                "/api/v2/cash/out",
                headers={"X-Service-Key": self.writer["api_key"], "Idempotency-Key": f"idem-conc-out-{idx}"},
                json={"account_id": acc, "amount_minor": 1000, "currency": "MXN", "auto_settle": True},
            )
            return resp.status_code

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            codes = list(ex.map(attempt, range(6)))

        succeeded = sum(1 for c in codes if c == 201)
        self.assertEqual(succeeded, 2, f"Se esperaban exactamente 2 retiros exitosos, obtenidos: {codes}")

        rec = self.client.post("/api/v2/cash/reconcile", headers={"X-Service-Key": self.auditor["api_key"]}).get_json()
        self.assertTrue(rec["balanced"])
        self.assertEqual(rec["difference_minor"], 0)

    def test_req09_prefixed_ulids_and_correlation_id(self):
        import re
        ulid_re = r"[0-9A-HJKMNP-TV-Z]{26}"
        self.assertRegex(self.writer["service_id"], rf"^rmv_svc_{ulid_re}$")
        acc = self._new_account("ulid_check")
        self.assertRegex(acc, rf"^rmv_acc_{ulid_re}$")
        corr = "rmv_req_CORR_TRACE_0001"
        r_in = self.client.post(
            "/api/v2/cash/in",
            headers={"X-Service-Key": self.writer["api_key"], "Idempotency-Key": "idem-ulid-in-1", "X-Correlation-ID": corr},
            json={"account_id": acc, "amount_minor": 100, "currency": "MXN"},
        )
        self.assertEqual(r_in.status_code, 201)
        d = r_in.get_json()
        self.assertRegex(d["cash_id"], rf"^rmv_cash_{ulid_re}$")
        for le in d["ledger_entries"]:
            self.assertRegex(le["ledger_id"], rf"^rmv_led_{ulid_re}$")
