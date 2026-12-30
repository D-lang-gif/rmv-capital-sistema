#!/usr/bin/env python3
"""Prepara los fotogramas fijos y recorta la etiqueta de la ilustración de la pirámide.
Ejecutar desde /workspace/danzante-dorimen-temporada-1 antes de scripts/montar.py."""
import os, glob, subprocess
os.makedirs("trabajo", exist_ok=True)

def src(pref):
    return [f for f in glob.glob("fuentes/" + pref + "*")][0]

def ff(*args):
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)

ff("-i", src("f55cade2"), "-vf", "crop=1920:1000:0:0", "trabajo/piramide.jpg")
fotogramas = [
    ("jaguar", "687ae71e", 2.2, None),
    ("dorimen", "cfdcd0cd", 5.6, None),
    ("dragon", "687ae71e", 7.9, None),
    ("nino_tambor", "aa626fe9", 0.6, None),
    ("danzante_luz", "aa626fe9", 19.2, None),
    ("maestro_nina", "f47d0c33", 3.5, None),
    ("jaguar_callejon", "f47d0c33", 7.8, None),
    ("fuego", "cfdcd0cd", 3.6, None),
    ("dragon_lobos", "cfdcd0cd", 7.6, None),
    ("tamborileros", "f8f0d81a", 1.0, None),
    ("herencia", "c864990c", 4.5, "crop=1080:608:0:656"),
    ("ataque", "14b7c2b8", 6.5, None),
]
for nombre, pref, t, filtro in fotogramas:
    args = ["-ss", str(t), "-i", src(pref), "-frames:v", "1"]
    if filtro:
        args += ["-vf", filtro]
    ff(*args, f"trabajo/{nombre}.jpg")
print("Imágenes preparadas.")
