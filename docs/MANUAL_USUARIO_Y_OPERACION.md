# RMV Capital · API v2 — Manual de Usuario y Operación en Producción

- **Versión del contrato:** OpenAPI v2.0.1 (`api/openapi-v2.yaml`)
- **Commit de referencia:** `cfcc888` (rama `nova/api-v2-sandbox`)
- **Entorno actual:** `sandbox` (bloqueo duro `SANDBOX_LOCK_ACTIVE` contra `environment: live`)
- **Módulo fuente:** `api/modules/cash_v2.py`

---

## 1. Propósito y Alcance
Este manual define cómo operar el módulo **API v2 de RMV Capital** para gestionar cuentas, servicios externos, webhooks firmados y movimientos Cash en partida doble auditable. Mientras no exista una pasarela regulada conectada y dictamen Go-Live, toda operación corre exclusivamente en modo `sandbox` (`rmv_test_`).

---

## 2. Identificadores y Cabeceras Obligatorias

### 2.1 Estándar de identificadores (ULID ordenable por fecha)
| Prefijo | Recurso | Ejemplo |
| --- | --- | --- |
| `rmv_acc_` | Cuenta / billetera interna | `rmv_acc_01J...` |
| `rmv_svc_` | Servicio o conector externo | `rmv_svc_01J...` |
| `rmv_cash_` | Movimiento Cash (in / out / transfer / reverse) | `rmv_cash_01J...` |
| `rmv_led_` | Asiento contable de partida doble | `rmv_led_01J...` |
| `rmv_evt_` | Evento de auditoría / webhook | `rmv_evt_01J...` |
| `rmv_req_` | Correlación de solicitud (`X-Correlation-ID`) | `rmv_req_01J...` |

### 2.2 Cabeceras HTTP
- `X-Service-Key`: llave del servicio registrado (`rmv_test_...`). Reemplaza el uso del JWT de administrador para integraciones automatizadas (como `sync_tick.sh`).
- `Idempotency-Key`: **obligatoria en todo `POST` que crea o mueve fondos**. Un reintento con el mismo payload devuelve la respuesta original sin duplicar el movimiento; reutilizar la misma llave con un payload distinto devuelve `409 IDEMPOTENCY_CONFLICT`.
- `X-Correlation-ID`: opcional; si el cliente no la envía, la API genera `rmv_req_<ULID>` y la devuelve en la respuesta.
- `X-RMV-Signature` y `X-RMV-Timestamp`: exclusivos de `POST /api/v2/webhooks/inbound` (firma `HMAC-SHA256` verificada en tiempo constante con ventana anti-replay máxima de `RMV_CASH_WEBHOOK_WINDOW_SEC = 300` s).

### 2.3 Reglas de montos (cero flotantes)
- Todo monto se envía en **centavos enteros** mediante `amount_minor` (por ejemplo, `15000` = `$150.00 MXN`).
- Enviar números decimales/flotantes es rechazado con `400 INVALID_AMOUNT`.
- Las respuestas devuelven tanto `amount_minor` (entero) como `amount_decimal` (cadena exacta con dos decimales).

---

## 3. Roles, Permisos (Scopes) y Segregación de Funciones

| Scope / Rol | Qué puede hacer | Qué tiene bloqueado |
| --- | --- | --- |
| `admin` (JWT admin) | Alta de servicios (`/services/register`), creación de cuentas, conciliación y operación completa en `sandbox`. | No debe incrustarse en scripts de cron ni exponerse en integraciones externas. |
| `cash:read` | Consultar estado de servicios, cuentas, línea de tiempo (`/flow/<id>`) y libro mayor (`/ledger`). | No puede crear ni confirmar movimientos. |
| `cash:write` | Registrar entradas (`cash/in`), crear salidas (`cash/out`) y traspasos internos (`cash/transfer`). | No puede aprobar salidas que excedan el tope `RMV_CASH_AUTO_SETTLE_MAX_MINOR` (`10000` = `$100.00 MXN`). |
| `cash:approve` | Confirmar salidas pendientes (`POST /api/v2/cash/<cash_id>/confirm`) y ejecutar reversas contables (`/reverse`). | Separado de `cash:write` para exigir doble control en salidas relevantes. |

---

## 4. Flujos Operativos Paso a Paso

### 4.1 Verificar salud del servicio
```bash
curl -sS https://<HOST>/api/v2/services/status \
  -H "X-Service-Key: <LLAVE_SERVICIO>"
```

### 4.2 Registrar un servicio externo (solo `sandbox`)
- Endpoint: `POST /api/v2/services/register` (autenticado como administrador).
- Devuelve `service_id` (`rmv_svc_...`), `service_key` (`rmv_test_...`) y `webhook_secret` (almacenado cifrado con AES en base de datos mediante `_seal_secret`).
- Si se envía `"environment": "live"`, la API responde **`403 SANDBOX_LOCK_ACTIVE`**.

### 4.3 Crear y consultar cuentas
- `POST /api/v2/accounts` — crea una cuenta `rmv_acc_...`.
- `GET /api/v2/accounts` — lista cuentas y saldos calculados desde el libro mayor.

### 4.4 Registrar entrada de fondos (`cash/in`)
```bash
curl -sS -X POST https://<HOST>/api/v2/cash/in \
  -H "Content-Type: application/json" \
  -H "X-Service-Key: <LLAVE_WRITE>" \
  -H "Idempotency-Key: in-20261223-0001" \
  -d '{"account_id":"rmv_acc_...","amount_minor":50000,"currency":"MXN","reference":"FONDEO-01"}'
```

### 4.5 Registrar salida de fondos en dos fases (`cash/out` → `confirm`)
1. **Creación (`cash:write`):** `POST /api/v2/cash/out` con `Idempotency-Key`.
   - Si `amount_minor <= 10000` (`$100.00 MXN`) y `auto_settle: true`, puede liquidarse de inmediato.
   - Si `amount_minor > 10000`, `auto_settle` queda bloqueado y el movimiento nace en estado `pending`.
2. **Aprobación (`cash:approve`):** un operador o servicio distinto llama a `POST /api/v2/cash/<rmv_cash_id>/confirm` con su propia `Idempotency-Key`. La operación corre bajo `BEGIN IMMEDIATE` para evitar doble gasto concurrente.

### 4.6 Traspaso interno (`cash/transfer`)
- `POST /api/v2/cash/transfer` mueve saldo entre dos cuentas `rmv_acc_` en una transacción atómica de partida doble (`débitos == créditos`).

### 4.7 Reversa contable auditable (`reverse`)
- `POST /api/v2/cash/<rmv_cash_id>/reverse` (requiere `Idempotency-Key` y permisos de aprobación).
- **Nunca borra registros**: genera un contra-asiento en partida doble vinculado mediante `reversed_from_cash_id` y marca el movimiento original como `reversed`.

### 4.8 Trazabilidad, libro mayor y conciliación
- `GET /api/v2/cash/flow/<rmv_cash_id>` — devuelve el estado actual, asientos y línea de tiempo completa del movimiento.
- `GET /api/v2/cash/ledger` — consulta filtrable del libro mayor en partida doble.
- `POST /api/v2/cash/reconcile` — ejecuta el corte y verifica cuadre exacto (`débitos == créditos`, diferencia `0`).

### 4.9 Recepción de webhooks firmados (`webhooks/inbound`)
- Endpoint: `POST /api/v2/webhooks/inbound` (sin `X-Service-Key`; valida exclusivamente `X-RMV-Timestamp` y `X-RMV-Signature`).
- Rechaza timestamps fuera de ±300 s con `401 WEBHOOK_REPLAY_WINDOW` y firmas inválidas con `401 INVALID_HMAC_SIGNATURE`.

---

## 5. Catálogo de Errores Operativos y Respuesta

| HTTP | Código | Causa | Acción del operador |
| --- | --- | --- | --- |
| `400` | `INVALID_AMOUNT` | Monto no entero, cero, negativo o flotante | Convertir a centavos enteros (`amount_minor`). |
| `401` | `WEBHOOK_REPLAY_WINDOW` | Timestamp fuera de ±300 s | Sincronizar reloj NTP del emisor y reenviar firmado. |
| `401` | `INVALID_HMAC_SIGNATURE` | Firma HMAC no coincide | Verificar secreto del webhook y cuerpo exacto sin alterar. |
| `403` | `SANDBOX_LOCK_ACTIVE` | Intento de registrar servicio en `live` | Mantener `sandbox` hasta dictamen Go-Live con pasarela regulada. |
| `409` | `IDEMPOTENCY_CONFLICT` | Misma `Idempotency-Key` con payload distinto | Generar una llave nueva si es otra operación; no reutilizar. |

---

## 6. Procedimiento Operativo de Seguridad (Termux / Producción)
1. **Rotación inmediata de contraseñas:** cualquier contraseña que aparezca en bitácoras o chats (como `ejecutivo_ops`) debe rotarse de inmediato en el servidor/Termux y nunca imprimirse con `echo` en scripts de verificación.
2. **Separación de comprobantes:** los archivos firmados con GPG local (`BANCO_RMV/ceps/`) deben mantenerse etiquetados como **comprobantes internos RMV**, separados del CEP oficial de Banxico/SPEI, y nunca subirse a repositorios Git.
3. **Escalonamiento de cron en Termux:** evitar ejecutar los 4 trabajos del día 1 a las `03:00` simultáneamente; separar cada tarea por 10 minutos (`03:00`, `03:10`, `03:20`, `03:30`) para impedir bloqueos sobre SQLite.
