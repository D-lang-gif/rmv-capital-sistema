# ADR-004 · Retiro en efectivo interno RMV

- **Fecha:** 2026-12-24
- **Estado:** Aceptado por el titular (Raúl aprobó «Las dos» el 24-dic-2026)
- **Relación:** complementa ADR-003 (modo real interno del libro RMV).

## Contexto

Raúl pidió generar y autorizar códigos para retiro de efectivo. Los cajeros de redes bancarias (RED, Prosa, multirred) solo pagan un retiro sin tarjeta si lo emite y verifica el banco o participante autorizado dueño de la cuenta. RMV no está conectado a esas redes.

## Decisión

1. Se crea el **retiro en efectivo interno RMV** en `servidor_termux/retiro_interno.py`, módulo hermano de `registro_seguro.py` sobre el mismo libro interno.
2. Flujo: el usuario aprobado solicita → se retiene el monto (`retenido_centavos`) → el administrador autoriza o rechaza → el usuario revela una sola vez, con TOTP, un código de 10 dígitos y un PIN de 4 → en un **punto RMV** el administrador u operador cobra el código y se asienta el cargo definitivo.
3. Los códigos **se cobran solo en un punto RMV**. No son códigos de cajero bancario ni datos bancarios oficiales, y la interfaz lo dice: «Se cobra en un punto RMV. No funciona en cajeros bancarios.»
4. Código y PIN se guardan solo como huella (HMAC con llave local + scrypt), con vigencia, uso único y bloqueo tras 3 intentos fallidos.
5. El saldo retenido no se puede transferir ni volver a retirar.

## Consecuencias

- Los usuarios pueden retirar su saldo interno en efectivo en puntos RMV, con autorización del administrador.
- El retiro en cajeros bancarios reales queda pendiente de conectar RMV con un banco o fintech autorizado que ofrezca retiro sin tarjeta; no se simula.
