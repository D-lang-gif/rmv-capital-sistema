# Plan de Pruebas y Matriz de Trazabilidad — RMV Capital (`api/v2`)

**Repositorio:** `D-lang-gif/rmv-capital-sistema`  
**Rama:** `nova/api-v2-sandbox`  
**Suite automatizada:** `tests/test_cash_v2.py`  
**Pipeline CI:** `.github/workflows/api-v2-ci.yml`  
**Responsable:** Pulso/cuantico · Laboratorio

---

## 1. Estrategia y alcance de pruebas

El aseguramiento de calidad para `api/v2` se estructura en tres niveles obligatorios antes de cualquier pase a `main`:

1. **Validación de contrato (OpenAPI 3.1):** verificación sintáctica y estructural de `api/openapi-v2.yaml` en cada commit/PR.
2. **Pruebas unitarias e integración local (`tests/test_cash_v2.py`):** ejecución contra base de datos SQLite aislada en directorio temporal con `RMV_CASH_ENV=sandbox`, validando cada candado financiero, flujo completo y cuadre de partida doble.
3. **Pruebas de pre-producción (pendientes para Fase 2 / salida `live`):** pruebas de concurrencia real bajo carga en PostgreSQL (`SELECT ... FOR UPDATE`), integración con sandbox oficial de pasarela regulada (Stripe / Conekta / STP) y simulacro de restauración de respaldo cifrado GPG.

---

## 2. Comandos de ejecución y criterios de aceptación

```bash
cd /workspace/rmv_railway_deploy/rmv-capital-sistema
python3 -m pytest tests/test_cash_v2.py -v
```

**Criterios de aprobación para Fase 1 (`sandbox`):**
- 100 % de las pruebas en `tests/test_cash_v2.py` en estado `PASSED`.
- `api/openapi-v2.yaml` válido sin errores de esquema.
- Cero errores de redondeo (`difference_minor == 0`, `difference_decimal == "0.00"`).
- Ningún secreto, token o contraseña en texto plano dentro del repositorio o de la tabla `v2_services`.

---

## 3. Matriz de Trazabilidad (Requisitos ↔ Código ↔ Pruebas)

| ID | Requisito de Producción / Auditoría | Implementación en Código | Verificación en `tests/test_cash_v2.py` | Estado |
|---|---|---|---|---|
| **REQ-01** | Identificadores únicos prefijados con ULID (`rmv_svc_`, `rmv_acc_`, `rmv_cash_`, `rmv_led_`, `rmv_evt_`) y `X-Correlation-ID` | `api/modules/cash_v2.py` (generador ULID + headers) | `test_v201_four_financial_locks_and_full_flow` (pasos 2, 4, 6) | Cubierto |
| **REQ-02** | Candado #1: montos estrictamente en centavos enteros (`amount_minor`), cero flotantes | `api/modules/cash_v2.py` (validación `INVALID_AMOUNT`) | Paso 5: `amount_minor: 500.25` devuelve `400 INVALID_AMOUNT` | Cubierto |
| **REQ-03** | Candado #2: bloqueo duro de `environment: live` mientras `RMV_CASH_ENV=sandbox` | `api/modules/cash_v2.py` (`/api/v2/services/register`, `/status`) | Paso 1 y 3: `403 SANDBOX_LOCK_ACTIVE` + `environment: "sandbox"` | Cubierto |
| **REQ-04** | Idempotencia obligatoria con replay seguro y detección de colisión (`409`) | `api/modules/cash_v2.py` (tabla `v2_idempotency`) | Paso 6: replay `X-Idempotent-Replay: true` y payload distinto `409 IDEMPOTENCY_CONFLICT` | Cubierto |
| **REQ-05** | Partida doble atómica en fondeo (`cash/in`) y traspasos (`cash/transfer`) | `api/modules/cash_v2.py` (`v2_ledger_entries`, `BEGIN IMMEDIATE`) | Pasos 6 y 7: 2 asientos por operación y saldos exactos (`374950` / `125050`) | Cubierto |
| **REQ-06** | Segregación de funciones en salidas (`cash:write` crea, `cash:approve` confirma) y tope de `auto_settle` | `api/modules/cash_v2.py` (`/cash/out`, `/confirm`, `RMV_CASH_AUTO_SETTLE_MAX_MINOR`) | Paso 8: `403 INSUFFICIENT_SCOPE` sin `cash:approve`; `auto_settle_blocked` en monto alto; liquidación automática en monto bajo | Cubierto |
| **REQ-07** | Candado #3: reversa contable auditable sin borrar registros históricos | `api/modules/cash_v2.py` (`POST /api/v2/cash/<cash_id>/reverse`, `GET /flow/<cash_id>`) | Paso 8: `reversed_from_cash_id` + 4 asientos en `/flow` (2 originales + 2 contra-asientos) | Cubierto |
| **REQ-08** | Candado #4: webhooks entrantes autenticados solo por `HMAC-SHA256` + ventana ≤ 300 s | `api/modules/cash_v2.py` (`POST /api/v2/webhooks/inbound`, `hmac.compare_digest`) | Paso 9: firma vigente `200`; timestamp vencido (-400 s) `401 WEBHOOK_REPLAY_WINDOW` | Cubierto |
| **REQ-09** | Cifrado en reposo de `webhook_secret` en base de datos | `api/modules/cash_v2.py` (cifrado AES/Fernet con prefijo `enc:`) | Paso 8: consulta directa a `v2_services` confirma prefijo `enc:` y ausencia de texto claro | Cubierto |
| **REQ-10** | Conciliación contable verificando balance global (`débitos == créditos`) | `api/modules/cash_v2.py` (`POST /api/v2/cash/reconcile`) | Paso 10: `balanced: true`, `difference_minor: 0`, `difference_decimal: "0.00"` | Cubierto |
| **REQ-11** | Concurrencia multi-proceso sobre PostgreSQL (`SELECT ... FOR UPDATE`) | Pendiente de migración de motor BD (Fase 2) | Prueba de carga concurrente multi-hilo en PostgreSQL | Pendiente (bloquea `live`) |
| **REQ-12** | Integración con pasarela regulada real (Stripe / Conekta / STP-SPEI) | Pendiente de definición de proveedor con el titular | Pruebas end-to-end contra sandbox oficial de la pasarela elegida | Pendiente (bloquea `live`) |

---

## 4. Criterios de salida a Producción (`Go / No-Go`)

- **Fase 1 (`sandbox` en rama/PR):** lista para revisión y merge a rama de pruebas una vez cerrados los documentos en `docs/`, con CI en verde y dictamen Go de Auditoría (`docs/auditoria/DICTAMEN-AUDITORIA-FASE1-SANDBOX.md`).
- **Fase 2 (`live` con dinero real):** estrictamente bloqueada (`No-Go` automático por `RMV_CASH_ENV=sandbox`) hasta cumplir **REQ-11**, **REQ-12**, prueba de restauración de backup GPG y autorización expresa del titular.
