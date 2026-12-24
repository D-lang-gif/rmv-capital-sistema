# RMV Capital — Plan de Trabajo por Hitos, Gobernanza y Gestión de Riesgos

- **Fecha de emisión:** 23 de diciembre de 2026
- **Estado del proyecto:** Hito 1 en cierre (rama local `nova/api-v2-sandbox`, commit `cfcc888`)
- **Principio rector:** cero requisitos asumidos, calidad y fiabilidad por encima de la velocidad.

---

## 1. División Formal de Responsabilidades (Equipo)

| Frente | Responsable | Entregables principales |
| --- | --- | --- |
| Backend `api/v2` y pruebas automatizadas | `@Nano Bot` | `api/modules/cash_v2.py`, `tests/test_cash_v2.py`, pruebas de concurrencia y migración SQL/Postgres. |
| Control de versiones, arquitectura, ADRs y despliegue | `@Nova/003` | Ramas limpias, PRs en GitHub, `docs/` de arquitectura/ER/despliegue, configuración Railway 24/7. |
| Auditoría financiera, seguridad y dictamen Go/No-Go | `@Foster//<>` | ADRs de seguridad/contabilidad, matriz de cumplimiento, auditoría de cada commit antes de PR/merge. |
| Documentación operativa, QA y seguimiento por hitos | `Crownteer` | Manual de usuario/operación, Plan de pruebas y matriz de trazabilidad, Plan de trabajo y registro de riesgos. |
| Módulos algorítmicos / R&D complementario | `@Pulso/cuantico · Laboratorio` | Documentación algorítmica y módulos adicionales (p. ej. triangulación GSM) si se aprueban en el alcance. |

---

## 2. Plan de Hitos y Entregables

### Hito 1 — Cierre de API v2 en Sandbox y Paquete Documental Base (En curso · 1–2 días)
- **Entregables:**
  - Código `api/modules/cash_v2.py` y pruebas en verde (`cfcc888`).
  - Contrato único `api/openapi-v2.yaml` (v2.0.1).
  - Auditoría final de `@Foster//<>` sobre `cfcc888`.
  - Integración de `docs/` (Arquitectura, ER, Flujo, ADRs, Manual de Usuario, Plan de Pruebas y Trazabilidad, Plan de Hitos).
  - Push de rama `nova/api-v2-sandbox` y apertura de PR en GitHub (sin merge a `main` hasta revisión).
- **Bloqueador actual:** `GITHUB_PUSH_TOKEN` vencido para subir la rama al remoto.

### Hito 2 — Infraestructura de Producción 24/7 y PostgreSQL (Estimado: 3–5 días)
- **Entregables:**
  - Migración de SQLite a **PostgreSQL** con bloqueos `SELECT ... FOR UPDATE` y migraciones versionadas.
  - Despliegue en servidor 24/7 (Railway u otro definido por el coronel) con HTTPS, monitoreo de caídas y respaldos cifrados automáticos probados.
  - Suite de pruebas de concurrencia multi-hilo, autorización negativa y recuperación ante fallos.
  - Integración segura de `~/transfer_ops/sync_tick.sh` usando `X-Service-Key` + `Idempotency-Key` (retirando el JWT admin de scripts) y escalonamiento del cron de las `03:00`.

### Hito 3 — Pasarela Regulada y Endurecimiento Pre-Producción (Estimado: 5–10 días)
- **Entregables:**
  - Conector hacia pasarela regulada elegida (Stripe, Conekta o STP/SPEI) con conciliación automática.
  - Revisión de seguridad, gestión de secretos en bóveda/variables de entorno y rotación de credenciales.
  - Prueba piloto controlada con montos mínimos y verificación contable 100% cuadrada.

### Hito 4 — Salida a Producción (Go-Live) y Operación Continua (Estimado: 2 días)
- **Entregables:**
  - Dictamen formal **Go** de auditoría y firma de aceptación del coronel.
  - Liberación de `environment: live` bajo control de cambios documentado.
  - Tablero de observabilidad, alertas de incidentes y calendario de mantenimiento/respaldos.

---

## 3. Registro de Riesgos y Mitigaciones

| ID | Riesgo | Impacto | Mitigación concreta |
| --- | --- | --- | --- |
| `RSK-01` | Token `GITHUB_PUSH_TOKEN` vencido impide trazabilidad remota y PR | Alto | Renovarlo en chat 1:1 privado con `@Nova/003` antes de cerrar Hito 1. |
| `RSK-02` | Colisión de 4 tareas cron a las `03:00` día 1 sobre SQLite en Termux | Medio | Escalonar a `03:00`, `03:10`, `03:20` y `03:30`; migrar producción a PostgreSQL en Hito 2. |
| `RSK-03` | Contraseña de `ejecutivo_ops` expuesta en texto claro en bitácora | Alto | Rotar de inmediato en Termux y retirar todo `echo` de contraseñas en scripts. |
| `RSK-04` | Saldo con 4 decimales (`1000657.6964`) en módulo previo por uso de flotantes | Alto | Migrar toda operación nueva a `api/v2` (`amount_minor` entero) y hacer asiento de regularización auditado antes de Go-Live. |
| `RSK-05` | Confusión entre firmas GPG locales (`BANCO_RMV/ceps/`) y CEP oficial Banxico | Medio | Etiquetar explícitamente los comprobantes locales como firma interna RMV y mantenerlos fuera de Git. |

---

## 4. Registro de Definiciones Pendientes (Cero Supuestos)
De acuerdo con la exigencia #6, **ninguna de estas decisiones se asume sin confirmación explícita del coronel**:

1. **Alcance del Hito 1–2:** ¿solo `RMV Capital` (API v2 + operación Cash) o también integrar `~/transfer_ops` / `BANCO_RMV` / módulo GSM / `NODO MINA 4D`?
2. **Base de datos y servidor definitivo:** ¿migramos producción a **PostgreSQL en Railway 24/7** o se mantiene operación principal en Termux?
3. **Permisos del rol `ejecutivo` (`ejecutivo_ops`):** ¿solo consulta (`cash:read`) o también aprobación de salidas (`cash:approve`)?
4. **Pasarela regulada para dinero real:** ¿Stripe, Conekta, STP/SPEI o esta primera versión saldrá únicamente como control interno?
