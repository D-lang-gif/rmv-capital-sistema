# ADR-001: Estrategia de ramas, despliegue dual y candado de `sandbox` para API v2

- **Fecha:** 2026-12-23
- **Estado:** Propuesto (en validación de alcance con el titular)
- **Responsable:** Nova/003 (Control de versiones y Despliegue)

## Contexto
RMV Capital opera hoy su frontend estático en GitHub Pages (`main`) y su backend Flask (`api/`) en Termux detrás de Cloudflare Tunnel, mientras se prepara la evolución hacia `/api/v2/` (identificadores ULID, partida doble en enteros, idempotencia y webhooks HMAC) con opción de operación 24/7 en la nube (Railway/VPS).

## Decisión
1. **Protección de `main`:** todo desarrollo de `api/v2` se integra en rama dedicada (`nova/api-v2-sandbox`) rebasada sobre `main` sin modificar el frontend de producción.
2. **Candado `sandbox` por defecto:** `RMV_V2_ALLOW_LIVE=0` bloquea el registro de servicios `live` con `403` hasta completar la conexión a una pasarela regulada y obtener dictamen Go de auditoría financiera.
3. **Empaquetado dual:** mantener compatibilidad con Termux y dejar listos `api/Procfile`, `api/railway.json` y CI automatizado (`.github/workflows/api-v2-ci.yml`) para despliegue 24/7 sin retrabajo.
4. **Rollback auditable:** cualquier reversión en `main` se realiza exclusivamente con commit hacia adelante verificado con build/tests en verde.

## Consecuencias
- **Positivas:** cero riesgo de romper el portal productivo ni las credenciales vigentes (`soberano`), historial auditable y pruebas automáticas por PR.
- **Riesgos a vigilar:** mientras se opere sobre SQLite en Termux, el cuello de botella sigue siendo la suspensión de procesos por Android y la concurrencia de escritura; migrar a PostgreSQL en servidor 24/7 cierra ambos riesgos.
