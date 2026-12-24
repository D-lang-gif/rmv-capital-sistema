# Arquitectura del Sistema y Diagramas — RMV Capital (`api/v2`)

**Repositorio:** `D-lang-gif/rmv-capital-sistema`  
**Rama:** `nova/api-v2-sandbox`  
**Contrato vigente:** `api/openapi-v2.yaml` (v2.0.1)  
**Módulo principal:** `api/modules/cash_v2.py` (montado en `api/app.py`)  
**Responsable de documentación técnica:** Pulso/cuantico · Laboratorio

---

## 1. Visión general de la arquitectura

RMV Capital `api/v2` opera como un núcleo financiero modular montado sobre Flask (`api/app.py`) sin romper las rutas heredadas (`/api/transaccion`, `/api/saldo`, `/api/pasarela/*`). Sus principios de diseño son:

1. **Identificadores trazables y ordenables (ULID prefijados):** `rmv_svc_`, `rmv_acc_`, `rmv_cash_`, `rmv_led_`, `rmv_evt_` y `rmv_req_` (`X-Correlation-ID`).
2. **Aritmética exacta sin punto flotante:** todo monto viaja y se almacena en centavos enteros (`amount_minor: INTEGER`), con representación decimal derivada (`amount_decimal`).
3. **Partida doble estricta e inmutable:** cada liquidación genera exactamente dos asientos en `v2_ledger_entries` (`debit` y `credit`) que cuadran a `0.00`. Las correcciones jamás borran filas: crean contra-asientos vinculados mediante `reversed_from_cash_id`.
4. **Control de concurrencia e idempotencia:** las operaciones mutantes exigen `Idempotency-Key` (replay exacto en reintento; `409 IDEMPOTENCY_CONFLICT` si cambia el payload) y bloquean escritura con `BEGIN IMMEDIATE` antes de validar saldo y asentar.
5. **Segregación de funciones y candado de entorno:** las llaves de servicio (`X-Service-Key`) tienen permisos acotados (`services:read`, `cash:read`, `cash:write`, `cash:approve`, `cash:reconcile`). Por defecto `RMV_CASH_ENV=sandbox` bloquea cualquier registro `live` con `403 SANDBOX_LOCK_ACTIVE`.
6. **Secretos protegidos en reposo:** `key_hash` se guarda como hash irreversible y `webhook_secret` se cifra con AES/Fernet (`enc:...`) antes de persistirse.

---

## 2. Diagrama de Despliegue (Dual: Termux actual vs. Nube 24/7)

```mermaid
flowchart TB
    subgraph Clientes["Clientes y Sistemas Conectados"]
        Portal["Portal Web RMV Capital<br/>(GitHub Pages / main)"]
        TermuxOps["Termux ~/transfer_ops<br/>(sync_tick.sh cada 5 min)"]
        ExtSvc["Servicios Externos / Pasarela<br/>(Webhooks HMAC-SHA256)"]
    end

    subgraph Edge["Borde y Seguridad"]
        CF["Cloudflare Tunnel / HTTPS TLS<br/>apibanco.rmvcapital.mx"]
    end

    subgraph ProdA["Opción A — Nube 24/7 Recomendada (Railway / VPS)"]
        GunicornA["Gunicorn + Flask (api/app.py)<br/>Blueprint cash_v2.py"]
        PG["PostgreSQL Administrado<br/>(SELECT ... FOR UPDATE + WAL)"]
        SecretsA["Panel de Secretos<br/>RMV_JWT_SECRET · RMV_WEBHOOK_ENC_KEY<br/>RMV_CASH_ENV=sandbox"]
    end

    subgraph ProdB["Opción B — Operación Local Actual (Termux)"]
        RunitB["Supervisor único (runit)<br/>Flask / Gunicorn 127.0.0.1:5001"]
        SQLiteB["SQLite Local (BEGIN IMMEDIATE)<br/>+ Respaldos GPG diarios escalonados"]
    end

    subgraph CI["Control de Calidad (GitHub Actions)"]
        GHA["api-v2-ci.yml<br/>Valida openapi-v2.yaml + pytest test_cash_v2.py"]
    end

    Portal -->|HTTPS + Bearer JWT / CORS| CF
    TermuxOps -->|X-Service-Key + Idempotency-Key| CF
    ExtSvc -->|X-RMV-Signature + X-RMV-Timestamp| CF

    CF --> GunicornA
    CF -.->|Respaldo / operación actual| RunitB

    GunicornA --> PG
    SecretsA -.-> GunicornA
    RunitB --> SQLiteB
    GHA -.->|Bloquea PR si falla| GunicornA
```

---

## 3. Diagrama Entidad-Relación (Base de Datos `v2_*`)

Corresponde exactamente a las 6 tablas definidas en `_init_cash_v2_tables()` dentro de `api/modules/cash_v2.py`:

```mermaid
erDiagram
    v2_services {
        TEXT service_id PK "rmv_svc_<ULID>"
        TEXT name
        TEXT scopes "JSON array de permisos"
        TEXT webhook_url
        TEXT environment "sandbox | live"
        TEXT key_prefix "rmv_test_ | rmv_live_"
        TEXT key_hash UK "Hash de X-Service-Key"
        TEXT webhook_secret "Cifrado en reposo (enc:...)"
        INTEGER active "1=activo, 0=revocado"
        TEXT created_by
        TEXT created_at
    }

    v2_accounts {
        TEXT account_id PK "rmv_acc_<ULID> o Tesorería"
        TEXT owner
        TEXT label
        TEXT currency "MXN | USD"
        TEXT status "active"
        TEXT environment "sandbox | live"
        TEXT created_at
    }

    v2_cash_movements {
        TEXT cash_id PK "rmv_cash_<ULID>"
        TEXT kind "in | out | transfer | reverse"
        TEXT status "pending | authorized | settled | reversed | failed"
        TEXT from_account FK "v2_accounts.account_id"
        TEXT to_account FK "v2_accounts.account_id"
        INTEGER amount_minor "Centavos enteros > 0"
        TEXT currency "MXN | USD"
        TEXT channel "spei | atm | oxxo | internal | pasarela"
        TEXT concept
        TEXT external_ref
        TEXT reversed_from_cash_id FK "v2_cash_movements.cash_id"
        TEXT metadata_json
        TEXT correlation_id "rmv_req_..."
        TEXT idempotency_key
        TEXT actor
        TEXT environment
        TEXT created_at
        TEXT updated_at
    }

    v2_ledger_entries {
        TEXT ledger_id PK "rmv_led_<ULID>"
        TEXT cash_id FK "v2_cash_movements.cash_id"
        TEXT account_id FK "v2_accounts.account_id"
        TEXT direction "debit | credit"
        INTEGER amount_minor "Centavos enteros > 0"
        TEXT currency
        TEXT created_at
    }

    v2_cash_events {
        TEXT event_id PK "rmv_evt_<ULID>"
        TEXT cash_id FK "v2_cash_movements.cash_id (nullable)"
        TEXT service_id FK "v2_services.service_id (nullable)"
        TEXT event_type
        TEXT payload_json
        TEXT correlation_id
        TEXT created_at
    }

    v2_idempotency {
        TEXT idempotency_key PK "Clave compuesta (key, route)"
        TEXT route PK "Ruta HTTP"
        TEXT request_hash "SHA-256 del cuerpo normalizado"
        INTEGER status_code
        TEXT response_json
        TEXT created_at
    }

    v2_accounts ||--o{ v2_cash_movements : "origen / destino"
    v2_cash_movements ||--o{ v2_ledger_entries : "genera asientos (par)"
    v2_accounts ||--o{ v2_ledger_entries : "afecta saldo"
    v2_cash_movements ||--o| v2_cash_movements : "reversa (reversed_from_cash_id)"
    v2_cash_movements ||--o{ v2_cash_events : "registra eventos"
    v2_services ||--o{ v2_cash_events : "origina webhook/evento"
```

---

## 4. Diagramas de Flujo Operativo

### 4.1 Flujo de salida de efectivo (`cash/out`), aprobación y reversa contable

```mermaid
sequenceDiagram
    autonumber
    participant Svc as Servicio (cash:write)
    participant API as RMV API v2 (cash_v2.py)
    participant DB as SQLite / PostgreSQL
    participant Apr as Aprobador (cash:approve)

    Svc->>API: POST /api/v2/cash/out (Idempotency-Key, amount_minor)
    API->>API: Valida X-Service-Key, entero > 0 (rechaza float con 400)
    API->>DB: Consulta v2_idempotency (key, route)
    alt Clave repetida con mismo payload
        DB-->>API: Respuesta previa
        API-->>Svc: Replay HTTP 201 (X-Idempotent-Replay: true)
    else Clave repetida con payload distinto
        API-->>Svc: HTTP 409 IDEMPOTENCY_CONFLICT
    else Operación nueva
        API->>DB: BEGIN IMMEDIATE + verifica saldo disponible
        alt auto_settle=true y monto <= RMV_CASH_AUTO_SETTLE_MAX_MINOR
            API->>DB: Inserta movimiento settled + 2 asientos (debit/credit) + evento + idempotency
            API-->>Svc: HTTP 201 (status: settled)
        else Requiere aprobación (monto alto o auto_settle=false)
            API->>DB: Inserta movimiento pending + evento + idempotency
            API-->>Svc: HTTP 201 (status: pending, auto_settle_blocked si aplica)
            Apr->>API: POST /api/v2/cash/{cash_id}/confirm (scope cash:approve)
            API->>DB: BEGIN IMMEDIATE + valida saldo + pasa a settled + 2 asientos
            API-->>Apr: HTTP 200 (status: settled)
        end
    end

    Note over Svc,DB: Reversa contable (sin borrar historial)
    Svc->>API: POST /api/v2/cash/{cash_id}/reverse (reason)
    API->>DB: BEGIN IMMEDIATE + inserta movimiento reversa + 2 contra-asientos
    API-->>Svc: HTTP 201 (status: reversed, reversed_from_cash_id)
```

### 4.2 Flujo de recepción de Webhooks entrantes (`POST /api/v2/webhooks/inbound`)

```mermaid
flowchart LR
    A["POST /api/v2/webhooks/inbound<br/>Headers: X-RMV-Service-ID,<br/>X-RMV-Timestamp, X-RMV-Signature"] --> B{"|now - ts| <= 300s?"}
    B -- No --> R1["HTTP 401<br/>WEBHOOK_REPLAY_WINDOW"]
    B -- Sí --> C["Consulta v2_services<br/>y descifra webhook_secret (enc:...)"]
    C --> D{"HMAC-SHA256(ts + '.' + body)<br/>== X-RMV-Signature?<br/>(compare_digest)"}
    D -- No --> R2["HTTP 401<br/>INVALID_SIGNATURE"]
    D -- Sí --> E["Inserta evento en v2_cash_events<br/>y responde HTTP 200"]
```

---

## 5. Catálogo de Endpoints `api/v2`

| Método | Ruta | Autenticación / Scope | Propósito |
|---|---|---|---|
| `GET` | `/api/v2/services/status` | `X-Service-Key` (`services:read`) | Salud de BD, entorno y candado `sandbox_lock`. |
| `POST` | `/api/v2/services/register` | `Bearer JWT` (admin) + `Idempotency-Key` | Alta de servicio (`rmv_svc_`), bloquea `live` con `403` si sandbox activo. |
| `POST` | `/api/v2/webhooks/inbound` | Solo `HMAC-SHA256` + ventana ≤ 300 s | Ingesta segura de eventos externos sin `X-Service-Key`. |
| `POST` | `/api/v2/accounts` | `X-Service-Key` (`cash:write`) | Alta de cuenta interna (`rmv_acc_`). |
| `GET` | `/api/v2/accounts` | `X-Service-Key` (`cash:read`) | Listado de cuentas y saldos calculados desde el libro mayor. |
| `POST` | `/api/v2/cash/in` | `X-Service-Key` (`cash:write`) + `Idempotency-Key` | Entrada / fondeo en partida doble contra Tesorería. |
| `POST` | `/api/v2/cash/out` | `X-Service-Key` (`cash:write`) + `Idempotency-Key` | Salida / dispersión con tope por operación y doble fase. |
| `POST` | `/api/v2/cash/transfer` | `X-Service-Key` (`cash:write`) + `Idempotency-Key` | Traspaso atómico entre dos cuentas `rmv_acc_`. |
| `POST` | `/api/v2/cash/<cash_id>/confirm` | `X-Service-Key` (`cash:approve`) + `Idempotency-Key` | Aprobación y liquidación de movimiento `pending`. |
| `POST` | `/api/v2/cash/<cash_id>/reverse` | `X-Service-Key` (`cash:write`) + `Idempotency-Key` | Reversa auditable con contra-asientos en partida doble. |
| `GET` | `/api/v2/cash/flow/<cash_id>` | `X-Service-Key` (`cash:read`) | Línea de tiempo completa (movimiento, asientos y eventos). |
| `GET` | `/api/v2/cash/ledger` | `X-Service-Key` (`cash:read`) | Consulta del libro mayor filtrable por cuenta y fechas. |
| `POST` | `/api/v2/cash/reconcile` | `X-Service-Key` (`cash:reconcile`) o Admin | Corte contable verificando `débitos == créditos` (`difference_minor == 0`). |
