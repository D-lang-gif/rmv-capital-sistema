import os
import sys
import time
import json
import hmac
import hashlib
import tempfile
import unittest
from pathlib import Path

# Entorno aislado temporal antes de importar app.py
_TMP = tempfile.TemporaryDirectory()
_TMP_DIR = Path(_TMP.name)
os.environ["RMV_DB_PATH"] = str(_TMP_DIR / "test_rmv.db")
os.environ["RMV_MODULES_DIR"] = str(Path(__file__).resolve().parent.parent / "api" / "modules")
os.environ["RMV_SECRET_KEY"] = "test-jwt-secret-key-0123456789"
os.environ["RMV_KEYS_FILE"] = str(_TMP_DIR / "master_keys.json")
os.environ["RMV_GENERAR_LLAVES"] = "1"
os.environ["RMV_CASH_ENV"] = "sandbox"
os.environ["RMV_CASH_MAX_OUT"] = "10000.00"

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "api"))
import jwt
import app as rmv_app


class TestCashV2(unittest.TestCase):
    def setUp(self):
        self.client = rmv_app.app.test_client()
        self.admin_token = jwt.encode(
            {"usuario": "coronel_test", "rol": "soberano"},
            rmv_app.app.config["SECRET_KEY"],
            algorithm="HS256",
        )
        self.admin_headers = {"Authorization": f"Bearer {self.admin_token}"}

    def test_full_v2_flow(self):
        # 1. Módulo registrado en /api/modulos
        r = self.client.get("/api/modulos")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.get_json()["cash_v2"])

        # 2. Registrar servicio externo y obtener X-Service-Key (rmv_test_)
        r = self.client.post(
            "/api/v2/services/register",
            headers=self.admin_headers,
            json={"name": "conector-caja", "scopes": ["services:read", "cash:read", "cash:write"]},
        )
        self.assertEqual(r.status_code, 201)
        svc = r.get_json()
        self.assertTrue(svc["service_id"].startswith("rmv_svc_"))
        self.assertTrue(svc["api_key"].startswith("rmv_test_"))
        svc_headers = {"X-Service-Key": svc["api_key"], "X-Correlation-ID": "rmv_req_TRACE001"}

        # 3. Salud del servicio
        r = self.client.get("/api/v2/services/status", headers=svc_headers)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["mode"], "sandbox")
        self.assertEqual(r.headers.get("X-Correlation-ID"), "rmv_req_TRACE001")

        # 4. Crear dos cuentas rmv_acc_
        a1 = self.client.post("/api/v2/accounts", headers=svc_headers, json={"owner": "caja_norte", "label": "Caja Norte"}).get_json()["account_id"]
        a2 = self.client.post("/api/v2/accounts", headers=svc_headers, json={"owner": "caja_sur", "label": "Caja Sur"}).get_json()["account_id"]
        self.assertTrue(a1.startswith("rmv_acc_"))
        self.assertTrue(a2.startswith("rmv_acc_"))

        # 5. Cash IN con Idempotency-Key + replay + conflicto 409
        r_no_key = self.client.post("/api/v2/cash/in", headers=svc_headers, json={"account_id": a1, "amount": "5000.00"})
        self.assertEqual(r_no_key.status_code, 400)

        h_idem = {**svc_headers, "Idempotency-Key": "idem-cashin-0001"}
        r1 = self.client.post("/api/v2/cash/in", headers=h_idem, json={"account_id": a1, "amount": "5000.00", "reference": "fondeo-inicial"})
        self.assertEqual(r1.status_code, 201)
        cash_in_id = r1.get_json()["cash_id"]
        self.assertTrue(cash_in_id.startswith("rmv_cash_"))
        self.assertEqual(r1.get_json()["balance_after"], "5000.00")

        # Replay exacto devuelve el mismo cash_id sin duplicar saldo
        r1_rep = self.client.post("/api/v2/cash/in", headers=h_idem, json={"account_id": a1, "amount": "5000.00", "reference": "fondeo-inicial"})
        self.assertEqual(r1_rep.status_code, 201)
        self.assertEqual(r1_rep.headers.get("X-Idempotent-Replay"), "true")
        self.assertEqual(r1_rep.get_json()["cash_id"], cash_in_id)

        # Misma llave con monto distinto -> 409
        r1_conf = self.client.post("/api/v2/cash/in", headers=h_idem, json={"account_id": a1, "amount": "9999.00"})
        self.assertEqual(r1_conf.status_code, 409)

        # 6. Transferencia atómica a1 -> a2 ($1,250.50)
        r_tr = self.client.post(
            "/api/v2/cash/transfer",
            headers={**svc_headers, "Idempotency-Key": "idem-transfer-0001"},
            json={"from_account_id": a1, "to_account_id": a2, "amount": "1250.50", "reference": "traspaso-diario"},
        )
        self.assertEqual(r_tr.status_code, 201)
        tr_data = r_tr.get_json()
        self.assertEqual(tr_data["from_balance_after"], "3749.50")
        self.assertEqual(tr_data["to_balance_after"], "1250.50")

        # 7. Cash OUT en dos fases (pending -> confirm -> settled) + límite de tope
        r_over = self.client.post(
            "/api/v2/cash/out",
            headers={**svc_headers, "Idempotency-Key": "idem-out-over-0001"},
            json={"account_id": a1, "amount": "20000.00"},
        )
        self.assertEqual(r_over.status_code, 422)

        r_out = self.client.post(
            "/api/v2/cash/out",
            headers={**svc_headers, "Idempotency-Key": "idem-out-0001"},
            json={"account_id": a2, "amount": "250.50", "auto_settle": False},
        )
        self.assertEqual(r_out.status_code, 201)
        out_id = r_out.get_json()["cash_id"]
        self.assertEqual(r_out.get_json()["status"], "pending")

        r_conf = self.client.post(
            f"/api/v2/cash/{out_id}/confirm",
            headers={**svc_headers, "Idempotency-Key": "idem-out-conf-0001"},
        )
        self.assertEqual(r_conf.status_code, 200)
        self.assertEqual(r_conf.get_json()["status"], "settled")

        # 8. Reversa auditable con asiento compensatorio
        r_rev = self.client.post(
            f"/api/v2/cash/{out_id}/reverse",
            headers={**svc_headers, "Idempotency-Key": "idem-out-rev-0001"},
            json={"reason": "cancelacion_operativa"},
        )
        self.assertEqual(r_rev.status_code, 200)
        self.assertEqual(r_rev.get_json()["status"], "reversed")
        self.assertEqual(len(r_rev.get_json()["compensating_ledger_ids"]), 2)

        # 9. Línea de tiempo / flujo del movimiento
        r_flow = self.client.get(f"/api/v2/cash/flow/{out_id}", headers=svc_headers)
        self.assertEqual(r_flow.status_code, 200)
        flow = r_flow.get_json()
        self.assertEqual(len(flow["ledger"]), 4)  # 2 liquidación + 2 reversa
        self.assertEqual(len(flow["timeline"]), 3)  # pending, confirmed, reversed

        # 10. Webhook firmado HMAC-SHA256 válido + rechazo firma mala + rechazo replay viejo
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
        self.assertTrue(r_wh.get_json()["event_id"].startswith("rmv_evt_"))

        r_wh_bad = self.client.post(
            "/api/v2/webhooks/inbound",
            data=wh_body,
            content_type="application/json",
            headers={"X-RMV-Service-ID": svc["service_id"], "X-RMV-Timestamp": ts, "X-RMV-Signature": "bad"},
        )
        self.assertEqual(r_wh_bad.status_code, 401)

        old_ts = str(int(time.time()) - 600)
        old_sig = hmac.new(svc["webhook_secret"].encode(), f"{old_ts}.{wh_body}".encode(), hashlib.sha256).hexdigest()
        r_wh_old = self.client.post(
            "/api/v2/webhooks/inbound",
            data=wh_body,
            content_type="application/json",
            headers={"X-RMV-Service-ID": svc["service_id"], "X-RMV-Timestamp": old_ts, "X-RMV-Signature": old_sig},
        )
        self.assertEqual(r_wh_old.status_code, 401)

        # 11. Conciliación contable (débitos == créditos)
        r_rec = self.client.post("/api/v2/cash/reconcile", headers=svc_headers)
        self.assertEqual(r_rec.status_code, 200)
        rec = r_rec.get_json()
        self.assertTrue(rec["balanced"])
        self.assertEqual(rec["difference"], "0.00")


if __name__ == "__main__":
    unittest.main(verbosity=2)
