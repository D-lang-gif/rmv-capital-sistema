# Manual de registro de usuarios — RMV Capital

## Link para compartir

**https://d-lang-gif.github.io/rmv-capital-sistema/#/registro**

La persona abre el link y ve:

1. **Instalar RMV Capital**: en Android/Chrome y PC instala la app; en iPhone se indica «Compartir → Agregar a inicio». La app solo se conecta al relé de RMV.
2. **Crear cuenta**: nombre, usuario, contraseña (mínimo 10 caracteres, combinando tipos), y opcionales correo, teléfono y CURP (se guardan cifrados).
3. **Segundo factor**: aparece un código QR para una app de autenticación (Google Authenticator, Microsoft Authenticator, Aegis). La persona escribe el código de 6 dígitos.
4. Recibe un **folio** y queda **pendiente de aprobación**.

## Aprobación (Raúl)

En el mismo link, pestaña **Administrador**:

1. Escribir el token de administrador actual (no se guarda en el código).
2. **Ver registros**.
3. **Aprobar** o **Rechazar**. Solo se puede aprobar si la persona ya confirmó su segundo factor.

Al aprobar se crea su cuenta en el **libro interno RMV** con saldo 0.00.

## Entrada del usuario aprobado

Pestaña **Entrar**: usuario + contraseña + código de 6 dígitos. Recibe una sesión de 15 minutos que se renueva con un refresh rotativo (7 días). Desde ahí ve su cuenta interna, sus movimientos y puede enviar saldo a otro usuario RMV aprobado.

## Libro interno RMV

- Solo mueve saldo entre usuarios RMV aprobados.
- El administrador puede registrar un **abono interno RMV** (asiento interno).
- Los comprobantes son **comprobantes internos RMV**, no CEP de Banxico.
- No envía ni recibe dinero de bancos externos. SPEI con bancos requiere un participante autorizado.

## Protecciones

- Contraseñas con scrypt (o PBKDF2-SHA256 con 600 000 iteraciones).
- Prueba de trabajo anti-bots y límite por IP en registro e inicio de sesión.
- Bloqueo progresivo tras 5 intentos fallidos.
- Segundo factor TOTP obligatorio.
- Tokens firmados de 15 minutos; refresh rotativo que revoca la sesión si se reutiliza.
- Teléfono, correo y CURP cifrados con AES-GCM; llaves 600 fuera del repositorio.
- Bitácora de solo agregado con hash encadenado.
