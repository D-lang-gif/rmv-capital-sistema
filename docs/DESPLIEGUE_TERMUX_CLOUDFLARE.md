# Despliegue real: Termux (teléfono de Raúl) + relé fijo de Cloudflare — costo $0

Esta guía sustituye, para la operación actual, las referencias anteriores a Railway.
El servidor de RMV Capital corre en el Termux del teléfono de Raúl y se publica por un túnel
de Cloudflare hacia el relé fijo `https://rmv-api.rmv-201258.workers.dev`. El portal se publica
en GitHub Pages: `https://d-lang-gif.github.io/rmv-capital-sistema/`.

## Piezas

| Pieza | Dónde vive | Qué guarda |
|---|---|---|
| Portal + app instalable (PWA) | GitHub Pages | Nada de usuarios; solo archivos estáticos |
| Relé fijo (Cloudflare Worker) | Cloudflare | Solo la dirección actual del túnel |
| API 3.1.0 (`~/rmv_capital/api/app.py`) | Termux | Base `~/rmv_capital/db/rmv.db` |
| Registro seguro (`registro_seguro.py`) | Termux | Base propia `~/rmv_capital/db/registro_seguro.db` |
| Llaves nuevas | Termux `~/rmv_produccion/keys/` (permisos 600) | Se generan en el teléfono; nunca se suben |

## Servicios

- `rmv-flask`: API HTTPS en `127.0.0.1:5002`.
- `rmv-tunel`: cloudflared; registra su URL en el relé.
- Vigía `~/rmv_capital/bin/rmv-vigia.sh`: cada minuto revisa `/api/health` local y público, reinicia el servicio caído, mantiene `termux-wake-lock` y corre el respaldo cifrado diario. Se vuelve a iniciar al abrir Termux si está instalado Termux:Boot (`~/.termux/boot/rmv-vigia-lanzamiento.sh`).

## Instalar el lanzamiento

Pegar **una sola vez** en Termux el bloque de `servidor_termux/COMANDO_TERMUX.txt`.
El bloque:

1. Escribe los archivos en `~/rmv_lanzamiento_inst` (contenido comprimido y en base64).
2. Respalda con fecha en `~/rmv_capital/respaldos/lanzamiento_<fecha>/` cada archivo antes de cambiarlo.
3. Instala `registro_seguro.py` y lo engancha en `app.py` antes de `if __name__ == '__main__':` (si no estaba).
4. Agrega la guardia contra doble registro de rutas (choque `api_payout`) justo después de crear `app`, sin borrar rutas.
5. Aplica la guardia ya probada en `cep_multiclabe.py` (si hace falta).
6. Compila todo con `py_compile`; si algo falla, restaura los respaldos y no reinicia.
7. Reinicia `rmv-flask`, arranca el vigía y hace el primer respaldo cifrado.
8. Muestra la salud local y pública y `/api/registro/version`.
9. Instala Conekta (`conekta_pagos.py`) y el webhook `POST /api/conekta/webhook`. Las llaves van en `~/rmv_capital/config_conekta.py`.

Es idempotente: se puede pegar otra vez sin duplicar enganches.

## Respaldo y restauración

- Respaldo manual: `python3 ~/rmv_capital/bin/rmv-respaldo.py`
- Copias: `~/rmv_capital/respaldos/cifrados/` (AES-256-GCM, se conservan las últimas 14).
- Restaurar (no toca las bases en uso; extrae a una carpeta nueva):
  `python3 ~/rmv_capital/bin/rmv-restaurar.py`
- La llave del respaldo está en `~/rmv_produccion/keys/respaldo_aes.key`. Si se pierde, los respaldos no se pueden abrir: conviene guardar una copia de esa llave fuera del teléfono, en un lugar seguro de Raúl.

## Límite conocido

Todo el servidor vive en el teléfono. Si el teléfono se apaga, se queda sin batería o sin internet, la API pública responde `503 tunel_caido` hasta que vuelva. El vigía reduce caídas por suspensión, pero no sustituye un equipo siempre encendido.
