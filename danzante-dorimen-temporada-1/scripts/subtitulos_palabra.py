#!/usr/bin/env python3
"""Subtítulos karaoke palabra por palabra (ASS) para el Motor de Video Raíces.

Python puro + ffmpeg (libass). Funciona en Termux. Sin dependencias pesadas.
"""
PITCH = "+0Hz"
import argparse, hashlib, json, os, re, subprocess, sys
from pathlib import Path

TICKS = 10_000_000  # edge-tts: offset/duration en unidades de 100 ns


def hash_texto(texto, voz="", rate=""):
    return hashlib.sha1(f"{voz}|{rate}|{texto}".encode("utf-8")).hexdigest()[:16]


def duracion_audio(audio):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                        "-of", "csv=p=0", str(audio)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffprobe falló con {audio}:\n{r.stderr}")
    return float(r.stdout.strip())


async def tts_con_palabras(texto, voz, mp3, rate="+0%"):
    """Genera mp3 con edge-tts y devuelve [{palabra, ini, fin}] (segundos).
    Compatible con edge-tts que emite WordBoundary por defecto (<7) y con
    versiones nuevas que requieren boundary='WordBoundary'."""
    import edge_tts
    try:
        com = edge_tts.Communicate(texto, voz, rate=rate, pitch=PITCH, boundary="WordBoundary")
    except TypeError:
        com = edge_tts.Communicate(texto, voz, rate=rate, pitch=PITCH)
    palabras = []
    with open(mp3, "wb") as f:
        async for ch in com.stream():
            if ch["type"] == "audio":
                f.write(ch["data"])
            elif ch["type"] == "WordBoundary":
                ini = ch["offset"] / TICKS
                palabras.append({"palabra": ch["text"], "ini": ini, "fin": ini + ch["duration"] / TICKS})
    return palabras


def tiempos_palabras(texto, audio, boundaries=None):
    """Tiempos por palabra. Usa boundaries si existen; si no (p. ej. espeak-ng/piper),
    reparte la duración del audio (ffprobe) proporcional a la longitud de cada palabra."""
    if boundaries:
        return [dict(b) for b in boundaries]
    tokens = texto.split()
    if not tokens:
        return []
    total = duracion_audio(audio)
    pesos = [len(re.sub(r"\W", "", t)) + 1 + (3 if re.search(r"[.,;:!?…]$", t) else 0) for t in tokens]
    s, t, out = sum(pesos), 0.0, []
    for tok, p in zip(tokens, pesos):
        d = total * p / s
        out.append({"palabra": tok, "ini": t, "fin": t + d * 0.92}); t += d
    return out


def alinear_puntuacion(texto, palabras):
    """edge-tts entrega palabras sin puntuación: recupera la forma del texto original."""
    tokens = texto.split()
    if not palabras:
        return palabras
    norm = lambda x: re.sub(r"\W", "", x).lower()
    j = 0
    for p in palabras:
        k = j
        while k < len(tokens) and norm(p["palabra"]) and norm(p["palabra"]) not in norm(tokens[k]):
            k += 1
        if k < len(tokens):
            p["palabra"] = tokens[k]; j = k + 1
    return palabras


def agrupar(palabras, max_pal=7, pausa=0.45):
    """Líneas cortas: corta por cantidad, por pausa o por puntuación final."""
    lineas, cur = [], []
    for i, p in enumerate(palabras):
        if cur and (len(cur) >= max_pal or p["ini"] - cur[-1]["fin"] > pausa):
            lineas.append(cur); cur = []
        cur.append(p)
        if re.search(r"[.!?…:;]$", p["palabra"]) and len(cur) >= 3:
            lineas.append(cur); cur = []
    if cur:
        lineas.append(cur)
    return lineas


def estilo(play_x, play_y):
    vertical = play_y > play_x
    if vertical:  # 1080x1920: letra grande, centrado abajo con margen seguro (UI de reels)
        return dict(size=round(play_y * 0.040), outline=6, margin_v=round(play_y * 0.20), margin_lr=80, max_pal=4)
    return dict(size=round(play_y * 0.056), outline=4, margin_v=round(play_y * 0.065), margin_lr=120, max_pal=7)


def _t(x):
    x = max(0.0, x); cs = int(round(x * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _esc(s):
    return s.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def generar_ass(bloques, ruta, play_x=1920, play_y=1080, max_pal=None, fuente="DejaVu Sans"):
    """bloques: lista de (inicio_en_video_seg, [palabras]). Texto blanco, palabra dicha en dorado,
    contorno oscuro. Usa \\kf (barrido karaoke): SecondaryColour=blanco -> PrimaryColour=dorado."""
    e = estilo(play_x, play_y); mp = max_pal or e["max_pal"]
    cab = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {play_x}
PlayResY: {play_y}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Karaoke,{fuente},{e['size']},&H0037AFD4,&H00FFFFFF,&H00140A05,&H96000000,-1,0,0,0,100,100,0,0,1,{e['outline']},2,2,{e['margin_lr']},{e['margin_lr']},{e['margin_v']},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    for t0, palabras in bloques:
        lineas = agrupar(palabras, mp)
        for n, linea in enumerate(lineas):
            ini = t0 + linea[0]["ini"]; fin = t0 + linea[-1]["fin"] + 0.25
            if n + 1 < len(lineas): fin = min(fin, t0 + lineas[n + 1][0]["ini"])  # sin líneas encimadas
            partes, cursor = [], linea[0]["ini"]
            for p in linea:
                hueco = int(round((p["ini"] - cursor) * 100))
                if hueco > 0: partes.append(f"{{\\k{hueco}}}")
                partes.append(f"{{\\kf{max(1, int(round((p['fin'] - p['ini']) * 100)))}}}{_esc(p['palabra'])} ")
                cursor = p["fin"]
            ev.append(f"Dialogue: 0,{_t(ini)},{_t(fin)},Karaoke,,0,0,0,,{''.join(partes).rstrip()}")
    Path(ruta).write_text(cab + "\n".join(ev) + "\n", encoding="utf-8")
    return ruta


def escapar_ruta_filtro(ruta):
    """Escapa una ruta para usarla dentro de un filtergraph de ffmpeg (ass=filename=...).
    Nivel 1 (valor de opción): \\ ' : ; nivel 2 (grafo): \\ ' [ ] , ;"""
    s = str(Path(ruta).resolve()).replace("\\", "/")
    for c in ("\\", "'", ":"):
        s = s.replace(c, "\\" + c)
    for c in ("\\", "'", "[", "]", ",", ";"):
        s = s.replace(c, "\\" + c)
    return s


def dir_fuentes():
    """Carpeta de fuentes: Termux ($PREFIX/share/fonts[/TTF]) o Linux estándar."""
    cands = []
    pre = os.environ.get("PREFIX")
    if pre: cands += [f"{pre}/share/fonts/TTF", f"{pre}/share/fonts"]
    cands += ["/usr/share/fonts/truetype/dejavu", "/usr/share/fonts"]
    return next((c for c in cands if os.path.isdir(c)), None)


def filtro_ass(ruta):
    f = f"ass=filename={escapar_ruta_filtro(ruta)}"
    fd = dir_fuentes()
    return f + (f":fontsdir={escapar_ruta_filtro(fd)}" if fd else "")


def tamano_video(video):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                        "stream=width,height", "-of", "csv=p=0:s=x", str(video)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffprobe falló con {video}:\n{r.stderr}")
    w, h = r.stdout.strip().split("x")[:2]
    return int(w), int(h)


def quemar(video, ass, salida):
    cmd = ["ffmpeg", "-y", "-i", str(video), "-vf", filtro_ass(ass), "-c:v", "libx264", "-preset", "medium",
           "-crf", "20", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart", str(salida)]
    r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if r.returncode != 0:
        sys.exit(f"ffmpeg falló ({r.returncode}):\n{r.stderr[-4000:]}")


def main():
    """Modo independiente: quemar subtítulos DESPUÉS de convertir a vertical/cuadrado.
    Lee la resolución del video con ffprobe y regenera el ASS a esa resolución."""
    ap = argparse.ArgumentParser(description="Quema subtítulos karaoke en un video ya terminado")
    ap.add_argument("--video", required=True, help="video de entrada (p. ej. salida de vertical.py)")
    ap.add_argument("--segmentos", help="NOMBRE_segmentos.json generado con --subtitulos palabra")
    ap.add_argument("--ass", help="usar un .ass existente tal cual (en vez de --segmentos)")
    ap.add_argument("--salida", required=True)
    ap.add_argument("--desfase", type=float, default=0.0, help="segundos a sumar a todos los tiempos")
    ap.add_argument("--sub-palabras", type=int, default=None)
    a = ap.parse_args()
    if a.ass:
        ass = a.ass
    elif a.segmentos:
        segs = json.loads(Path(a.segmentos).read_text(encoding="utf-8"))
        if not all("palabras" in s for s in segs):
            sys.exit("El JSON no trae 'palabras': genera el video con --subtitulos palabra")
        w, h = tamano_video(a.video)
        ass = str(Path(a.salida).with_suffix(".ass"))
        generar_ass([(s["inicio"] + a.desfase, s["palabras"]) for s in segs], ass, w, h, a.sub_palabras)
        print(f"ASS {w}x{h}: {ass}")
    else:
        sys.exit("Indica --segmentos o --ass")
    quemar(a.video, ass, a.salida)
    print(f"Listo: {a.salida}")


if __name__ == "__main__":
    main()


def cargar_o_guardar_cache(dir_cache, texto, voz, rate, palabras=None):
    """Cache de tiempos nombrado por hash del texto+voz: un guion editado no reutiliza tiempos viejos."""
    p = Path(dir_cache) / f"palabras_{hash_texto(texto, voz, rate)}.json"
    if palabras is not None:
        p.write_text(json.dumps(palabras, ensure_ascii=False), encoding="utf-8")
    elif p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return palabras
