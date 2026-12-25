#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RMV Capital · restaura un respaldo cifrado.
Por seguridad NO sobrescribe las bases en uso: descifra y extrae a una carpeta nueva.
Uso: python3 rmv-restaurar.py [archivo.tar.gz.enc]   (sin argumento usa el más reciente)
Para volver a usar una base restaurada: detén rmv-flask, respalda la actual y copia la restaurada."""
import io, os, sqlite3, sys, tarfile
from pathlib import Path
import datetime

H = Path.home()
RMV = Path(os.environ.get("RMV_HOME", str(H / "rmv_capital"))).expanduser()
PROD = Path(os.environ.get("RMV_PROD", str(H / "rmv_produccion"))).expanduser()
DEST = Path(os.environ.get("RMV_RESPALDO_DIR", str(RMV / "respaldos" / "cifrados"))).expanduser()
LLAVE = PROD / "keys" / "respaldo_aes.key"
MAGIA = b"RMVRESP1"


def descifrar(k, blob):
    nonce, ct = blob[:12], blob[12:]
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return AESGCM(k).decrypt(nonce, ct, MAGIA)
    except ImportError:
        from Crypto.Cipher import AES
        c = AES.new(k, AES.MODE_GCM, nonce=nonce)
        c.update(MAGIA)
        return c.decrypt_and_verify(ct[:-16], ct[-16:])


def main():
    if len(sys.argv) > 1:
        arch = Path(sys.argv[1]).expanduser()
    else:
        copias = sorted(DEST.glob("rmv_respaldo_*.tar.gz.enc"))
        if not copias:
            print("No hay respaldos en", DEST); return 1
        arch = copias[-1]
    raw = arch.read_bytes()
    if not raw.startswith(MAGIA):
        print("El archivo no es un respaldo RMV."); return 1
    try:
        datos = descifrar(LLAVE.read_bytes()[:32], raw[len(MAGIA):])
    except Exception:
        print("No se pudo descifrar: llave distinta o archivo dañado. No se cambió nada."); return 1
    salida = RMV / "respaldos" / ("restaurado_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
    salida.mkdir(parents=True, exist_ok=True)
    os.chmod(salida, 0o700)
    with tarfile.open(fileobj=io.BytesIO(datos), mode="r:gz") as tar:
        try:
            tar.extractall(str(salida), filter="data")
        except TypeError:
            tar.extractall(str(salida))
    ok = True
    for p in sorted(salida.glob("*.db")):
        r = sqlite3.connect(str(p)).execute("PRAGMA integrity_check").fetchone()[0]
        print(" ", p.name, "→", r)
        ok = ok and r == "ok"
    print("Restaurado en:", salida, "(las bases en uso no se tocaron)")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
