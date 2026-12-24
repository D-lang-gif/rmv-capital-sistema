# Dictamen de Auditoría Financiera y de Seguridad — RMV Capital API v2 (Fase 1)

- **Fecha:** 2026-12-23
- **Auditor:** Foster//<>
- **Commits verificados:** `cfcc888` (`nova/api-v2-sandbox`) / `3ea58ee` (`nano/api-v2-cash-flow`)
- **Veredicto Fase 1 (Entorno `sandbox` / PR en rama aparte):** **APROBADO (GO)**
- **Veredicto Producción con Dinero Real (`live`):** **BLOQUEADO (NO-GO) hasta cumplir requisitos de la Sección 3**

## 1. Controles Verificados en Código (Fase 1 — Aprobados)
1. **Unificación de contrato:** Un solo `api/openapi-v2.yaml` v2.0.1 alineado con `api/modules/cash_v2.py` (eliminado duplicado `openapi_v2.yaml`).
2. **Integridad aritmética:** `amount_minor` en enteros estrictos (`_parse_amount_minor`), cero flotantes en el libro mayor `v2_ledger_entries`.
3. **Partida doble y reversa auditable:** `_post_double_entry` balanceado + `POST /api/v2/cash/{cash_id}/reverse` con contra-asiento.
4. **Idempotencia:** `Idempotency-Key` obligatoria + `409 IDEMPOTENCY_CONFLICT` por colisión de payload.
5. **Separación de funciones:** Scope `cash:approve` exigido en `/confirm` + tope `RMV_CASH_AUTO_SETTLE_MAX_MINOR` para `auto_settle` en `/cash/out`.
6. **Concurrencia:** `BEGIN IMMEDIATE` en escritura de saldos y asientos.
7. **Seguridad de webhooks:** `HMAC-SHA256` con comparación en tiempo constante, ventana anti-replay ≤ 300 s y `webhook_secret` cifrado en reposo (`enc:` AES).
8. **Candado `sandbox`:** Bloqueo `403 SANDBOX_LOCK_ACTIVE` ante peticiones `live`.

## 2. Riesgos Operativos Detectados en Termux (Acción Inmediata)
- **Rotación de credencial:** Cambiar la contraseña de `ejecutivo_ops` (impresa en chat el 2026-12-23) y eliminar salidas de contraseña en scripts.
- **Colisión de cron a las 3:00 a.m.:** Escalonar los 4 trabajos del día 1 (`rmv_blindaje.sh`, `respaldo_automatico.sh`, `certificado_rmv_full.sh`, `generar_estado_cuenta.py`) cada 10 minutos para evitar bloqueos de SQLite.
- **Separación de credenciales de cron:** Migrar `~/transfer_ops/sync_tick.sh` a una `X-Service-Key` acotada con `Idempotency-Key` en lugar de usar JWT de administrador.

## 3. Requisitos Obligatorios Go / No-Go antes de `environment: live` (Dinero Real)
- [ ] Conexión a pasarela/proveedor financiero regulado (Stripe, Conekta o STP/SPEI) con webhooks reales verificados.
- [ ] Migración de motor de base de datos de SQLite a **PostgreSQL** con `SELECT ... FOR UPDATE`, respaldos cifrados automatizados y prueba de restauración (RPO/RTO).
- [ ] Gestión de secretos fuera de archivos planos y rotación completa de llaves JWT/AES/GPG de prueba.
- [ ] Definición formal del rol `ejecutivo` (solo lectura vs. `cash:approve`) y aprobación escrita del coronel antes de levantar `SANDBOX_LOCK_ACTIVE`.

## 4. Ampliación Verificada (`fcdde5a` — Suite y Trazabilidad)
- Verificado commit `fcdde5a` (`nano/api-v2-cash-flow`): agrega `docs/PLAN_PRUEBAS_V2.md` (matriz `REQ-01` a `REQ-09`) y amplía `tests/test_cash_v2.py` (+190 líneas) con validación de bordes en `amount_minor`, HMAC y prueba de concurrencia en 6 hilos sobre `BEGIN IMMEDIATE`. Dictamen **GO para Fase 1 (`sandbox`)** ratificado.
