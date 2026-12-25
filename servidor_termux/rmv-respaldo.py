#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""RMV Capital · respaldo cifrado de las bases (AES-256-GCM) con rotación de 14 copias.
Uso: python3 rmv-respaldo.py            → crea respaldo y borra los más viejos (deja 14)
No borra ni modifica las bases originales."""
import datetime, io, os, secrets, sqlite3, sys, tarfile, tempfile
from pathlib import Path

H = Path.home()
RMV = Path(os.environ.get("RMV_HOME", str(H / "rmv_capital"))).expanduser()
PROD = Path(os.environ.get("RMV_PROD", str(H / "rmv_produccion"))).expanduser()
DEST = Path(os.environ.get("RMV_RESPALDO_DIR", str(RMV / "respaldos" / "cifrados"))).expanduser()
LLAVE = PROD / "keys" / "respaldo_aes.key"
CONSERVAR = 14
MAGIA = b"RMVRESP1"


def llave():
    if not LLAVE.exists():
        LLAVE.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(LLAVE), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as f:
            f.write(secrets.token_bytes(32))
    os.chmod(LLAVE, 0o600)
    return LLAVE.read_bytes()[:32]


def cifrar(k, datos):
    nonce = secrets.token_bytes(12)
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        return nonce + AESGCM(k).encrypt(nonce, datos, MAGIA)
    except ImportError:
        from Crypto.Cipher import AES
        c = AES.new(k, AES.MODE_GCM, nonce=nonce)
        c.update(MAGIA)
        d, t = c.encrypt_and_digest(datos)
        return nonce + d + t


def bases():
    vistas, out = set(), []
    for carpeta in (RMV / "db", RMV, RMV / "api", PROD):
        if not carpeta.is_dir():
            continue
        for p in sorted(carpeta.glob("*.db")):
            rp = p.resolve()
            if rp in vistas or DEST in rp.parents:
                continue
            vistas.add(rp)
            out.append(p)
    return out


def main():
    DEST.mkdir(parents=True, exist_ok=True)
    os.chmod(DEST, 0o700)
    lista = bases()
    if not lista:
        print("No encontré bases .db para respaldar.")
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(os.path.join(tmp, "r.tar.gz"), "w:gz") as tar:
            for p in lista:
                copia = Path(tmp) / (p.parent.name + "__" + p.name)
                src = sqlite3.connect("file:%s?mode=ro" % p, uri=True)
                dst = sqlite3.connect(str(copia))
                src.backup(dst)  # copia consistente aunque la API esté escribiendo
                dst.close(); src.close()
                tar.add(str(copia), arcname=str(copia.name))
        datos = Path(tmp, "r.tar.gz").read_bytes()
    nombre = DEST / ("rmv_respaldo_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S") + ".tar.gz.enc")
    fd = os.open(str(nombre), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(MAGIA + cifrar(llave(), datos))
    copias = sorted(DEST.glob("rmv_respaldo_*.tar.gz.enc"))
    for viejo in copias[:-CONSERVAR]:
        viejo.unlink()
    print("Respaldo cifrado:", nombre.name, "· bases:", len(lista), "· copias guardadas:", min(len(copias), CONSERVAR))
    return 0


if __name__ == "__main__":
    sys.exit(main())
