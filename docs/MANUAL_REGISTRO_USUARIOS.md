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

1. Escribir tu **Usuario** y tu **Contraseña** de administrador (por ejemplo `adminif`) y tocar **Entrar como administrador**. El usuario distingue mayúsculas y minúsculas. Si el usuario no tiene rol de administrador, aparece «Ese usuario no es administrador» y no se entra.
2. Arriba aparece «Sesión de administrador: <usuario> (rol)» y se cargan solas la lista de registros y la de **Retiros en efectivo RMV**. La sesión dura 12 horas y se guarda solo en esta pestaña del navegador (se borra al cerrarla o con **Salir**). Si vence, vuelve al formulario con el aviso «Tu sesión de administrador expiró, entra de nuevo».
3. **Aprobar** o **Rechazar** cada registro pendiente. Solo se puede aprobar si la persona ya confirmó su segundo factor.
4. Si hace falta, el enlace pequeño **Usar token avanzado** muestra el campo anterior para pegar un token de administrador.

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

## Retiro en efectivo RMV (código de retiro interno)


### Usuario aprobado

1. Entra en la pestaña **Entrar** y baja a **Retiro en efectivo RMV**.
2. Escribe el monto y, si quieres, el punto RMV donde lo cobrarás. **Solicitar retiro**.
3. El monto queda **retenido** de tu saldo disponible (no se puede gastar ni transferir mientras tanto) y la solicitud queda **pendiente de autorización** con un folio `RET-AAAAMMDD-XXXXXXXX`.
4. Cuando el administrador la autoriza, aparece **Ver mi código (una sola vez)**. Escribe el código de 6 dígitos de tu app de autenticación.
5. Se muestran el **código de retiro (10 dígitos)** y el **PIN (4 dígitos)** una sola vez, junto con la hora en que vencen (30 minutos por defecto). Guárdalos; no se pueden volver a ver.
6. Ve al punto RMV y entrégalos a la persona encargada, que te da el efectivo.

Estados: pendiente, autorizado, cobrado, rechazado, caducado, bloqueado (3 intentos fallidos de PIN).

### Administrador / punto RMV

En la pestaña **Administrador**, sección **Retiros en efectivo RMV**:

1. La lista de retiros se carga sola al entrar; **Actualizar retiros** la vuelve a consultar. Muestra las solicitudes pendientes con **Autorizar** y **Rechazar**. Rechazar (también un autorizado que el usuario perdió) libera la retención. Si el usuario perdió su código, se rechaza el retiro y él solicita otro.
2. **Cobrar retiro**: captura el código de 10 dígitos y el PIN de 4 dígitos. Si son correctos y están vigentes, el sistema registra el cargo definitivo en el libro interno y muestra el monto a entregar en efectivo.

### Reglas y protecciones

- Los límites y vigencias los decide la configuración del servidor en `.env.produccion` (o `.env`). Si la variable no está, está vacía o vale 0, no hay límite, no hay vencimiento o no hay bloqueo:
  - `RMV_RETIRO_MAX_POR_RETIRO`: máximo por retiro, en pesos MXN.
  - `RMV_RETIRO_MAX_DIARIO`: máximo por usuario por día, en pesos MXN.
  - `RMV_RETIRO_VIGENCIA_MIN`: minutos de vigencia del código.
  - `RMV_RETIRO_CADUCIDAD_H`: horas para que caduque una solicitud sin revisar.
  - `RMV_RETIRO_INTENTOS_PIN`: intentos de PIN incorrecto antes de bloquear el código.
  - `RMV_TRANSFER_MAX_DIARIO`: máximo diario de transferencias internas por cuenta de origen, en pesos MXN.
  - Los nombres anteriores `RMV_RETIRO_MAX_CENTAVOS`, `RMV_RETIRO_DIA_CENTAVOS`, `RMV_RETIRO_VIGENCIA_SEG` y `RMV_RETIRO_PENDIENTE_SEG` solo se usan si el nombre nuevo no está definido.
- La transferencia de administrador solo comprueba integridad: monto positivo, saldo suficiente en el origen, cuentas existentes, idempotencia y bitácora encadenada.
- `/api/retiros/version` y `/api/registro/version` muestran la configuración efectiva.
- Toda solicitud lleva `Idempotency-Key`: reintentar no duplica la retención.
- Reserva, autorización, cobro y liberación se hacen en transacciones `BEGIN IMMEDIATE`; dos cobros simultáneos del mismo código solo cobran una vez.
- Los códigos caducados liberan la retención al consultar o con una limpieza periódica.
- El código y el PIN solo se guardan como huella (HMAC con llave local + scrypt); nunca se escriben en la bitácora ni en registros.
- Cada paso queda en la bitácora encadenada. Las respuestas llevan `Cache-Control: no-store`.
- Verificar instalación: `GET /api/retiros/version` responde 200.
