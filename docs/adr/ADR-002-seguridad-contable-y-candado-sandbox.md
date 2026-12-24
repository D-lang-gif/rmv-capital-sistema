# ADR-002: Controles de Seguridad Contable, Concurrencia y Candado Sandbox en RMV Capital API v2

- **Estado:** Aprobado para Fase 1 (Sandbox)
- **Fecha:** 2026-12-23
- **Responsable de auditoría:** Foster//<> (Gobernanza Financiera y Seguridad)
- **Rama verificada:** `nova/api-v2-sandbox` (`cfcc888`) / `nano/api-v2-cash-flow` (`3ea58ee`)
- **Artefactos cubiertos:** `api/modules/cash_v2.py`, `api/openapi-v2.yaml`, `tests/test_cash_v2.py`

## 1. Contexto
La API v1 de RMV Capital operaba con montos en punto flotante (`float`, evidenciado en saldos con residuos de cuatro decimales) y sin separación formal entre creación y aprobación de dispersiones. Para operar en producción real con consecuencias financieras y legales, la capa `/api/v2/` requiere integridad contable exacta, prevención de doble gasto, trazabilidad auditable y aislamiento estricto entre entorno de pruebas (`sandbox`) y fondos reales (`live`).

## 2. Decisiones Técnicas y Contables

| ID | Decisión | Implementación verificada | Motivo |
|---|---|---|---|
| SEC-01 | **Montos en centavos enteros** | `amount_minor` (`INTEGER`, `>= 1`), rechazo `400 INVALID_AMOUNT` ante flotantes; exposición legible vía `amount_decimal` | Eliminar errores de redondeo binario en saldos y asientos contables. |
| SEC-02 | **Partida doble inmutable** | `_post_double_entry()` escribe par `debit`/`credit` (`rmv_led_...`) con suma cero; `/reverse` crea contra-asiento, nunca borra registros | Garantizar cuadre contable (`débitos == créditos`) y pista de auditoría completa. |
| SEC-03 | **Idempotencia estricta** | Encabezado `Idempotency-Key` obligatorio en mutaciones; `409 IDEMPOTENCY_CONFLICT` si se reutiliza clave con payload distinto | Evitar cargos o dispersiones duplicadas por reintentos de red o cron (`sync_tick.sh`). |
| SEC-04 | **Separación de funciones** | Scope `cash:approve` obligatorio en `POST /api/v2/cash/{cash_id}/confirm`; `auto_settle` bloqueado arriba de `RMV_CASH_AUTO_SETTLE_MAX_MINOR` | Impedir que un servicio con `cash:write` cree y liquide dispersiones altas sin segunda autorización. |
| SEC-05 | **Control de concurrencia** | Transacción bloqueante `BEGIN IMMEDIATE` en SQLite antes de verificar saldo y asentar débito/crédito | Evitar condiciones de carrera y doble gasto simultáneo. *(En PostgreSQL migrar a `SELECT ... FOR UPDATE`).* |
| SEC-06 | **Webhooks firmados y secreto cifrado** | `/api/v2/webhooks/inbound` valida `HMAC-SHA256` (`hmac.compare_digest`) + ventana `X-RMV-Timestamp` ≤ 300 s; `webhook_secret` cifrado en reposo (`enc:` AES) | Prevenir suplantación, ataques replay y exposición en texto plano en la base de datos. |
| SEC-07 | **Candado `sandbox` obligatorio** | `RMV_CASH_ENV=sandbox` por defecto; bloqueo `403 SANDBOX_LOCK_ACTIVE` ante solicitudes `environment: live`; campo `environment` obligatorio en respuestas | Evitar confusión entre registros internos/pruebas y dinero bancario real. |

## 3. Consecuencias y Límites de Alcance
- **Positivas:** La API v2 cumple controles base de auditoría financiera sin romper los endpoints heredados de `/api/v1/`.
- **Límites explícitos:**
  - Los comprobantes firmados con GPG local (`BANCO_RMV/ceps/`) garantizan integridad interna, pero **no** sustituyen un CEP oficial de Banxico/SPEI.
  - La salida a `environment: live` permanece bloqueada hasta cumplir la Matriz Go / No-Go del Dictamen de Auditoría.
