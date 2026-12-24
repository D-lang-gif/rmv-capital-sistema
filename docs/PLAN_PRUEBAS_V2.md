# Plan de Pruebas y Matriz de Trazabilidad — RMV Capital API v2 (`cash_v2`)

**Versión del contrato:** OpenAPI `2.0.1` (`api/openapi-v2.yaml`)  
**Módulo bajo prueba:** `api/modules/cash_v2.py`  
**Suite automatizada:** `tests/test_cash_v2.py`  
**Entorno actual:** `sandbox` (`RMV_CASH_ENV=sandbox`, candado `SANDBOX_LOCK_ACTIVE` habilitado)

## 1. Estrategia y Niveles de Prueba

1. **Pruebas de contrato y validación estricta:** tipos de datos en unidades menores enteras (`amount_minor`), encabezados obligatorios (`Idempotency-Key`, `X-Service-Key`, `Authorization`), códigos de error estandarizados (`400`, `401`, `403`, `409`).
2. **Pruebas de seguridad financiera y autorización:** aislamiento de `environment: live` (403), separación de funciones (`cash:write` vs `cash:approve` vs `cash:reconcile`), tope de `auto_settle`, firmas `HMAC-SHA256` con ventana anti-replay de 300 segundos y cifrado AES en reposo de `webhook_secret`.
3. **Pruebas de integridad contable y concurrencia:** partida doble inmutable (débitos == créditos), contra-asientos en reversa sin borrado de historial, prevención de doble reversa y prueba multi-hilo con transacciones `BEGIN IMMEDIATE` para impedir doble gasto.

## 2. Matriz de Trazabilidad (Requisitos ↔ Código ↔ Pruebas)

| ID | Requisito de producción | Endpoint / Componente | Pruebas que lo verifican | Estado |
|---|---|---|---|---|
| **REQ-01** | Bloqueo duro de `environment: live` en modo sandbox y frontera de autenticación (`X-Service-Key` / JWT admin) | `POST /api/v2/services/register`, `GET /api/v2/services/status` | `test_v201_four_financial_locks_and_full_flow`, `test_req01_auth_and_sandbox_boundaries` | Pasa |
| **REQ-02** | Montos exactos en centavos enteros (`amount_minor`); rechazo estricto de flotantes, cadenas, booleanos, cero y negativos | `POST /api/v2/cash/in`, `/out`, `/transfer` | `test_v201_four_financial_locks_and_full_flow`, `test_req02_amount_minor_strict_integer_validation` | Pasa |
| **REQ-03** | Idempotencia obligatoria: replay exacto con `X-Idempotent-Replay: true` y conflicto `409 IDEMPOTENCY_CONFLICT` ante distinto payload | `v2_idempotency` en todos los `POST /api/v2/cash/*` | `test_v201_four_financial_locks_and_full_flow`, `test_req03_missing_idempotency_key_rejected` | Pasa |
| **REQ-04** | Contabilidad en partida doble y conciliación global con diferencia cero | `v2_ledger_entries`, `POST /api/v2/cash/reconcile` | `test_v201_four_financial_locks_and_full_flow`, `test_req08_concurrent_cash_out_prevents_double_spend` | Pasa |
| **REQ-05** | Separación creación/aprobación (`cash:approve` en `/confirm`), tope de `auto_settle` (100.00 MXN), límite máximo de salida y saldo suficiente | `POST /api/v2/cash/out`, `POST /api/v2/cash/{cash_id}/confirm` | `test_v201_four_financial_locks_and_full_flow`, `test_req05_limits_insufficient_balance_and_reconcile_scope` | Pasa |
| **REQ-06** | Reversa auditable mediante contra-asiento (sin borrar historial) y bloqueo de doble reversa | `POST /api/v2/cash/{cash_id}/reverse`, `GET /api/v2/cash/flow/{cash_id}` | `test_v201_four_financial_locks_and_full_flow`, `test_req06_double_reverse_prevented` | Pasa |
| **REQ-07** | Webhooks autenticados únicamente por `HMAC-SHA256` + ventana `<= 300s` (pasado y futuro) y `webhook_secret` cifrado AES (`enc:`) en BD | `POST /api/v2/webhooks/inbound`, `v2_services.webhook_secret` | `test_v201_four_financial_locks_and_full_flow`, `test_req07_webhook_hmac_security_edges` | Pasa |
| **REQ-08** | Prevención de doble gasto bajo concurrencia con transacciones `BEGIN IMMEDIATE` | `cash/out` concurrente (6 hilos simultáneos) | `test_req08_concurrent_cash_out_prevents_double_spend` | Pasa |
| **REQ-09** | Identificadores ULID prefijados (`rmv_svc_`, `rmv_acc_`, `rmv_cash_`, `rmv_led_`) y trazabilidad por `X-Correlation-ID` | Generador ULID y encabezados de trazabilidad | `test_req09_prefixed_ulids_and_correlation_id` | Pasa |

## 3. Comando de Ejecución Reproducible

```bash
/workspace/rmv_railway_deploy/venv/bin/python -m unittest discover -s tests -v
```

## 4. Criterio de Salida a Producción (Pre-requisitos)

- 100% de la suite en verde (`9/9 OK`).
- Revisión y dictamen Go / No-Go de auditoría financiera y seguridad.
- Migración validada a motor transaccional de producción (PostgreSQL) si el despliegue definitivo corre con múltiples workers en la nube.
