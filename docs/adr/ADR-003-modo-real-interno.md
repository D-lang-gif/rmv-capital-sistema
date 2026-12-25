# ADR-003 · Modo real interno del libro RMV

- **Fecha:** 2026-12-24
- **Estado:** Aceptado por el titular (Raúl aprobó «arranquen con todo el plan»)
- **Relación:** complementa ADR-002 (seguridad contable y candado sandbox de la API v2).

## Contexto

Raúl pidió que RMV Capital funcione de verdad, sin sandbox, y sin depender de terceros para sus datos.
El dinero que entra o sale de bancos externos por SPEI necesita, por ley, pasar por un participante autorizado.

## Decisión

1. El **libro interno RMV** opera en modo real interno: cuentas, saldos y movimientos entre usuarios RMV aprobados, guardados en el servidor de Raúl (Termux).
2. Se implementa en `registro_seguro.py`, con su propia base SQLite (WAL), montos en centavos enteros, transacciones `BEGIN IMMEDIATE`, idempotencia y bitácora encadenada.
3. **No hay salida a SPEI ni a bancos externos** desde este libro. No se simulan ni se presentan como reales operaciones bancarias.
4. Los comprobantes generados son **comprobantes internos RMV**, no CEP de Banxico.
5. La API v2 (`cash_v2`) conserva su candado sandbox; no se monta en modo live porque su modo live está ligado a canales externos (SPEI, OXXO, pasarela).

## Consecuencias

- Los usuarios aprobados pueden operar entre ellos dentro de RMV.
- Para fondear una cuenta interna, el administrador registra un abono interno, que queda en la bitácora.
- Conectar bancos externos queda pendiente de un participante autorizado.
