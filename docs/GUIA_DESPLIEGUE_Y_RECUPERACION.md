# Guía de Instalación, Despliegue y Recuperación ante Fallos — RMV Capital (`api/v2`)

**Repositorio:** `D-lang-gif/rmv-capital-sistema`  
**Rama de trabajo:** `nova/api-v2-sandbox` (no fusionar a `main` sin dictamen Go de auditoría y aprobación del titular)  
**Estado de entorno:** `sandbox` obligatorio (`RMV_V2_ALLOW_LIVE=0`) hasta conectar pasarela regulada y completar auditoría final.

---

## 1. Requisitos del entorno

- **Python:** 3.11+ (ver `api/.python-version`).
- **Dependencias:** `pip install -r api/requirements.txt`.
- **Variables de entorno obligatorias (nunca en el repositorio):**
  - `RMV_JWT_SECRET`: clave secreta para firma de JWT (mínimo 32 bytes aleatorios).
  - `RMV_WEBHOOK_ENC_KEY`: clave AES/Fernet de 32 bytes para cifrado en reposo de `webhook_secret`.
  - `RMV_V2_ALLOW_LIVE`: `0` (por defecto, bloquea `environment: live` con `403 SANDBOX_LOCK_ACTIVE`).
  - `RMV_DB_PATH` (SQLite) o `DATABASE_URL` (PostgreSQL para producción 24/7).
  - `RMV_ALLOWED_ORIGINS`: orígenes CORS permitidos (ej. `https://d-lang-gif.github.io`).

---

## 2. Instalación y verificación local

```bash
cd api
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pytest ../tests/test_cash_v2.py -v
```

Arranque local en desarrollo:
```bash
gunicorn --chdir api --bind 127.0.0.1:5000 --workers 2 --timeout 30 app:app
```

Verificación de salud:
```bash
curl -sf http://127.0.0.1:5000/api/health
curl -sf http://127.0.0.1:5000/api/v2/services/status
```

---

## 3. Despliegue en producción

### Opción A — Servidor 24/7 en la nube (Railway / VPS recomendado)
1. Configurar servicio apuntando a `api/` (`api/Procfile`, `api/railway.json`, `api/.python-version`).
2. Provisionar PostgreSQL administrado (para concurrencia real con `SELECT ... FOR UPDATE`) y cargar variables de entorno en el panel de secretos.
3. Verificar `GET /api/health` y `GET /api/v2/services/status` respondiendo `HTTP 200` antes de apuntar el DNS `apibanco.rmvcapital.mx`.

### Opción B — Operación en Termux + Túnel Cloudflare (actual)
1. Mantener un único supervisor (`runit`) para `app.py` (nunca duplicar supervisores).
2. Escalonar tareas de `crontab` para evitar colisiones sobre SQLite a las 03:00 (mínimo 10 minutos entre `rmv_blindaje.sh`, `respaldo_automatico.sh`, `certificado_rmv_full.sh` y `generar_estado_cuenta.py`).
3. Usar una `X-Service-Key` acotada + `Idempotency-Key` en `~/transfer_ops/sync_tick.sh` en lugar del JWT de administrador.

---

## 4. Respaldos y Recuperación ante Fallos (DR)

- **Respaldo diario cifrado:** copia atómica de BD (`sqlite3 ... ".backup"` o `pg_dump --format=custom`), cifrada con GPG antes de moverla fuera del host.
- **RPO objetivo:** ≤ 24 h en Termux / ≤ 1 h con WAL archiving o backups administrados en PostgreSQL.
- **RTO objetivo:** ≤ 15 minutos levantando imagen limpia + restaurando último respaldo verificado.
- **Rollback de código:** nunca usar `git push --force` en `main`; revertir siempre mediante commit limpio hacia adelante (`git revert` o restauración validada por PR) para preservar trazabilidad completa.
