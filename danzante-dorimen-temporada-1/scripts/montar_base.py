#!/usr/bin/env python3
"""Montaje de 'El Danzante Legendario — Temporada 1' (vertical 1080x1920 y horizontal 1920x1080).
Usa el motor de Raúl:
 - motor_vertical/vertical.py: reencuadre horizontal -> vertical con fondo difuminado (se aplica su mismo filtro).
 - Motor de Video Raíces (copia Pulso): subtitulos_palabra.py (voces con tiempos por palabra) y la base
   de tambora/sonajas de su función musica(), ampliada aquí con un fondo armónico de suspenso.
Uso: python3 scripts/montar.py
"""
import json, math, os, subprocess, sys, wave
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W_DIR = "/workspace/danzante-dorimen-temporada-1"
os.chdir(W_DIR)
F = "fuentes/"
SRC = {
 "herencia": F+"c864990c91aba0a2d3465e0f44d5ddeab1f8a61425be774f70e99382e7f279c7.mp4",
 "roto": F+"aa626fe9eb2a3c89650219ff333d51b1316129902eb14e23c914945ecc7a823a.mp4",
 "tamborileros": F+"f8f0d81ae4c35bbdde78b9b3f7e1b039a8a688886472c235e9e3ca32fcda7639.mp4",
 "c56": F+"cfdcd0cd88155fa829032b28a36d57d84bc354d43c0c6e811d987f2c9904a07b.mp4",
 "c7": F+"f47d0c3301542fd90e21ba97c2c2295cb50944c49535d9cd58cc85e590e649f9.mp4",
 "c89": F+"687ae71e0ac0a2bea3dde48486b466830f97cb0b779770833143cccf290b15a2.mp4",
 "resumen": F+"14b7c2b846f121b8317c488539ca4b4c1b8b2b7f262f7489207a9b282e62fbea.mp4",
}
IMG = {
 "plaza": F+"66ca375db886d3620ba6bb49eb5eae88b0ffc7407ddcb47414efb68c2968d167.jpg",
 "lluvia": F+"acb5acf27760856b6a4ddfe0be6247638d3a78965e631dbf4c4f0d1004f696dc.jpg",
 "ejido": F+"ecce4a1bbe3d577d99ff7e42d21ad1bc506907d4945c4f5996d621ad49ad511a.jpg",
 "piramide": "trabajo/piramide.jpg",
 "chichen": F+"956f529f4c801c9afd9236ffafdeafffa36ddfcc2b1633a5ef1482cb772bc762.jpg",
 "jaguar": "trabajo/jaguar.jpg", "dorimen": "trabajo/dorimen.jpg", "dragon": "trabajo/dragon.jpg",
 "tamborileros": "trabajo/tamborileros.jpg", "herencia": "trabajo/herencia.jpg", "ataque": "trabajo/ataque.jpg",
 "danzante_luz": "trabajo/danzante_luz.jpg", "maestro_nina": "trabajo/maestro_nina.jpg",
 "jaguar_callejon": "trabajo/jaguar_callejon.jpg", "dragon_lobos": "trabajo/dragon_lobos.jpg",
 "nino_tambor": "trabajo/nino_tambor.jpg",
}
VOCES = json.load(open("voces/voces.json"))
FPS = 30
T = "trabajo/"

def run(cmd):
    r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    if r.returncode: sys.exit("FALLÓ: " + " ".join(map(str, cmd)) + "\n" + r.stderr[-3000:])

def probe(p):
    return float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",p]).strip())

# ---------- tarjetas ----------
FONT_T = "/usr/share/fonts/truetype/sand-box/google/Cinzel/Cinzel-VariableFont_wght.ttf"
FONT_S = "/usr/share/fonts/truetype/sand-box/google/Montserrat/Montserrat-VariableFont_wght.ttf"
def font(path, size, weight="Bold"):
    f = ImageFont.truetype(path, size)
    try: f.set_variation_by_name(weight)
    except Exception: pass
    return f

def fondo_tarjeta(w, h, seed=0):
    rng = np.random.default_rng(seed)
    y = np.linspace(0,1,h)[:,None]; x = np.linspace(0,1,w)[None,:]
    a = np.array((18,10,22)); b = np.array((120,52,22))
    g = np.clip(0.15 + 0.85*(1-np.abs(y-0.62)*1.4) * (0.7+0.3*x), 0, 1)[...,None]
    img = Image.fromarray((a*(1-g)+b*g).astype(np.uint8))
    d = ImageDraw.Draw(img, "RGBA")
    cols = [(220,40,60),(40,140,90),(240,190,40),(60,90,200),(230,110,30)]
    paso = int(w/9)
    for i in range(0, w, paso):  # papel picado (motivo del motor)
        c = cols[(i//paso) % 5]
        d.polygon([(i,0),(i+paso-8,0),(i+paso-8,int(paso*0.55)),(i+paso//2-4,int(paso*0.8)),(i,int(paso*0.55))], fill=c+(190,))
    return img

def envolver(d, texto, f, maxw):
    out, cur = [], ""
    for p in texto.split():
        t = (cur+" "+p).strip()
        if d.textlength(t, font=f) <= maxw: cur = t
        else: out.append(cur); cur = p
    if cur: out.append(cur)
    return out

def tarjeta(path, w, h, lineas, fondo_img=None, seed=0):
    """lineas: lista de (texto, tamaño, color, fuente)"""
    if fondo_img:
        im = Image.open(fondo_img).convert("RGB")
        s = max(w/im.width, h/im.height); im = im.resize((int(im.width*s)+1, int(im.height*s)+1))
        l = (im.width-w)//2; t = (im.height-h)//2
        img = im.crop((l,t,l+w,t+h)).filter(ImageFilter.GaussianBlur(6))
        img = Image.blend(img, Image.new("RGB",(w,h),(10,6,12)), 0.55)
    else:
        img = fondo_tarjeta(w, h, seed)
    d = ImageDraw.Draw(img, "RGBA")
    fs = [font(fn, sz, wt) for (_, sz, _, fn, wt) in lineas]
    altos = [int(sz*1.3) for (_, sz, _, _, _) in lineas]
    bloques = [envolver(d, tx, f, w*0.86) for (tx, *_), f in zip(lineas, fs)]
    total = sum(a*len(b) for a, b in zip(altos, bloques)) + 30*len(lineas)
    y = (h - total)/2 + (40 if h > w else 0)
    d.rectangle([0, y-40, w, y+total+30], fill=(0,0,0,90))
    for (tx, sz, col, fn, wt), f, a, bl in zip(lineas, fs, altos, bloques):
        for ln in bl:
            d.text((w/2+3, y+3), ln, font=f, fill=(0,0,0,200), anchor="ma")
            d.text((w/2, y), ln, font=f, fill=col, anchor="ma"); y += a
        y += 30
    img.save(path)

DORADO = (255, 214, 110); BLANCO = (255, 248, 235); ROJO = (255, 90, 70)

# ---------- segmentos visuales ----------
def vf_vertical_motor(extra_frente=""):
    # mismo filtro que motor_vertical/vertical.py (fondo difuminado), con el frente un poco arriba para dejar sitio a subtítulos
    return (f"[0:v]{extra_frente}split=2[a][b];"
            f"[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=30:3,eq=brightness=-0.18[fondo];"
            f"[b]scale=1080:-2[frente];"
            f"[fondo][frente]overlay=(W-w)/2:(H-h)/2-90,setsar=1")

def seg_video(nombre, src, ss, t, modo, audio="orig", vol=1.0, crop=None, out_tag=""):
    return dict(tipo="video", nombre=nombre, src=src, ss=ss, t=t, modo=modo, audio=audio, vol=vol, crop=crop)

def render_seg(s, idx, ori):
    out = f"{T}seg_{ori}_{idx:03d}.mp4"
    vert = ori == "v"
    W, H = (1080, 1920) if vert else (1920, 1080)
    dur = s["dur"]
    if s["tipo"] == "video":
        src = SRC[s["src"]]
        pre = (s["crop"] + ",") if s.get("crop") else ""
        if vert:
            if s["modo"] == "nativo":  # video vertical: cubrir 1080x1920
                fc = f"[0:v]{pre}scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1"
            else:
                fc = vf_vertical_motor(pre)
        else:
            if s["modo"] == "nativo":
                fc = f"[0:v]{pre}split=2[a][b];[a]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=30:3,eq=brightness=-0.18[f];[b]{pre}scale=-2:1080[g];[f][g]overlay=(W-w)/2:(H-h)/2,setsar=1"
            else:
                fc = f"[0:v]{pre}scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,setsar=1"
        fc += f",fps={FPS},tpad=stop_mode=clone:stop_duration=2,trim=duration={dur:.3f},setpts=PTS-STARTPTS,format=yuv420p[v]"
        run(["ffmpeg","-y","-v","error","-ss",f"{s['ss']:.3f}","-t",f"{s['t']:.3f}","-i",src,"-filter_complex",fc,"-map","[v]","-an",
             "-c:v","libx264","-preset","veryfast","-crf","17",out])
    else:
        img = s["img"]
        n = int(round(dur*FPS))
        zin = idx % 2 == 0
        z = f"min(1.0+0.10*on/{n},1.10)" if zin else f"max(1.10-0.10*on/{n},1.0)"
        if s["tipo"] == "tarjeta":
            run(["ffmpeg","-y","-v","error","-loop","1","-i",img,"-vf",f"scale={W}:{H},fps={FPS},trim=duration={dur:.3f},setsar=1,format=yuv420p",
                 "-c:v","libx264","-preset","veryfast","-crf","17",out])
        elif vert and Image.open(img).height > Image.open(img).width:
            kb = (f"scale=-2:3840,crop=iw:3840,zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s=1080x1920:fps={FPS},setsar=1")
            fc = f"[0:v]{kb},format=yuv420p[v]"
            run(["ffmpeg","-y","-v","error","-i",img,"-filter_complex",fc,"-map","[v]","-t",f"{dur:.3f}","-c:v","libx264","-preset","veryfast","-crf","17",out])
        elif (not vert) and Image.open(img).height > Image.open(img).width:
            fc = (f"[0:v]split=2[a][b];[a]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,boxblur=30:3,eq=brightness=-0.18[f];"
                  f"[b]scale=-2:2160,zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s=730x1080:fps={FPS}[g];[f][g]overlay=(W-w)/2:(H-h)/2,setsar=1,format=yuv420p[v]")
            run(["ffmpeg","-y","-v","error","-i",img,"-filter_complex",fc,"-map","[v]","-t",f"{dur:.3f}","-c:v","libx264","-preset","veryfast","-crf","17",out])
        elif vert:
            # Ken Burns sobre el cuadro 16:9 y luego el reencuadre vertical del motor (fondo difuminado)
            kb = (f"scale=2880:1620:force_original_aspect_ratio=increase,crop=2880:1620,"
                  f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s=1280x720:fps={FPS},setsar=1[kb];[kb]")
            fc = vf_vertical_motor_kb(kb) + ",format=yuv420p[v]"
            run(["ffmpeg","-y","-v","error","-i",img,"-filter_complex",fc,"-map","[v]","-t",f"{dur:.3f}",
                 "-c:v","libx264","-preset","veryfast","-crf","17",out])
        else:
            fc = (f"[0:v]scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,"
                  f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={n}:s=1920x1080:fps={FPS},setsar=1,format=yuv420p[v]")
            run(["ffmpeg","-y","-v","error","-i",img,"-filter_complex",fc,"-map","[v]","-t",f"{dur:.3f}",
                 "-c:v","libx264","-preset","veryfast","-crf","17",out])
    return out

def vf_vertical_motor_kb(kb):
    return (f"[0:v]{kb}split=2[a][b];"
            f"[a]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,boxblur=30:3,eq=brightness=-0.18[fondo];"
            f"[b]scale=1080:-2[frente];"
            f"[fondo][frente]overlay=(W-w)/2:(H-h)/2-90,setsar=1")

# ---------- rótulos superiores ----------
def rotulo_png(path, ori, titulo, sub=None, color=DORADO):
    W, H = (1080, 1920) if ori == "v" else (1920, 1080)
    img = Image.new("RGBA", (W, H), (0,0,0,0)); d = ImageDraw.Draw(img)
    if ori == "v":
        y0, ft, fsub = 250, font(FONT_T, 74, "Bold"), font(FONT_S, 50, "SemiBold")
    else:
        y0, ft, fsub = 40, font(FONT_T, 60, "Bold"), font(FONT_S, 40, "SemiBold")
    lineas = envolver(d, titulo, ft, W*0.88)
    alto = len(lineas)*92 + (64 if sub else 0)
    d.rounded_rectangle([50, y0-26, W-50, y0+alto+18], radius=28, fill=(0,0,0,135))
    y = y0
    for ln in lineas:
        d.text((W/2+3, y+3), ln, font=ft, fill=(0,0,0,220), anchor="ma")
        d.text((W/2, y), ln, font=ft, fill=color, anchor="ma"); y += 92
    if sub:
        d.text((W/2, y+6), sub, font=fsub, fill=BLANCO, anchor="ma")
    img.save(path)

# ---------- audio ----------
SR = 44100
def leer_wav(p):
    w = wave.open(p); a = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(np.float32)/32768
    if w.getnchannels() > 1: a = a.reshape(-1, w.getnchannels()).mean(1)
    sr = w.getframerate()
    if sr != SR:
        a = np.interp(np.arange(0, len(a), sr/SR), np.arange(len(a)), a).astype(np.float32)
    return a

def extraer(src, ss, t, out):
    run(["ffmpeg","-y","-v","error","-ss",f"{ss:.3f}","-t",f"{t:.3f}","-i",src,"-vn","-ac","1","-ar",str(SR),out])
    return leer_wav(out)

def norm(a, pico=0.89):
    m = np.max(np.abs(a)) + 1e-9
    return a / m * pico

_cache = {}
def voz(k):
    if k not in _cache: _cache[k] = norm(leer_wav(f"voces/{k}.wav"), 0.85)
    return _cache[k]

def musica(total, tension=None, sr=SR):
    """Tambora y sonajas con la base del Motor de Video Raíces (musica), más un fondo armónico propio libre de derechos."""
    n = int(total*sr); t = np.arange(n)/sr; out = np.zeros(n); rng = np.random.default_rng(7)
    bpm = 96; beat = 60/bpm
    def hit(t0, f0, amp, decay):
        i = int(t0*sr); L = min(int(sr*0.6), n-i)
        if L <= 0: return
        tt = np.arange(L)/sr; f = f0*(1+1.5*np.exp(-tt*30))
        out[i:i+L] += amp*np.sin(2*np.pi*np.cumsum(f)/sr)*np.exp(-tt*decay)
        out[i:i+L] += amp*0.25*rng.standard_normal(L)*np.exp(-tt*60)
    def rattle(t0, amp):
        i = int(t0*sr); L = min(int(sr*0.09), n-i)
        if L <= 0: return
        nz = rng.standard_normal(L); nz = np.diff(np.concatenate([[0], nz]))
        out[i:i+L] += amp*nz*np.exp(-np.arange(L)/sr*45)
    patt = [1.0, 0, 0.6, 0.5, 1.0, 0, 0.7, 0]
    k = 0; tb = 0.0
    while tb < total:
        a = patt[k % 8]
        if a: hit(tb, 62 if k % 4 == 0 else 85, 0.9*a, 9)
        rattle(tb, 0.18); rattle(tb+beat/4, 0.10)
        k += 1; tb += beat/2
    perc = out / (np.max(np.abs(out)) + 1e-9)
    # fondo armónico: acordes menores lentos (Re menor, Si bemol, Sol menor, La)
    pad = np.zeros(n)
    acordes = [(146.83,174.61,220.0),(116.54,146.83,174.61),(98.0,116.54,146.83),(110.0,138.59,164.81)]
    largo = 6.0
    for j, t0 in enumerate(np.arange(0, total, largo)):
        ac = acordes[j % 4]
        i0 = int(t0*sr); L = min(int((largo+1.5)*sr), n-i0); tt = np.arange(L)/sr
        env = np.minimum(1, tt/1.5) * np.minimum(1, (L/sr-tt)/1.5)
        for f in ac:
            for det in (0.997, 1.003):
                pad[i0:i0+L] += np.sin(2*np.pi*f*det*tt + f) * env / 6
            pad[i0:i0+L] += 0.25*np.sin(2*np.pi*f/2*tt) * env / 6
    pad /= np.max(np.abs(pad)) + 1e-9
    # intensidad de percusión según tensión: suave por defecto, sube en suspenso/clímax
    inten = np.full(n, 0.35)
    if tension:
        for (a, b, v) in tension:
            inten[int(a*sr):int(b*sr)] = v
    mix = 0.55*pad + 0.45*perc*inten
    env = np.ones(n); env[t < 1.0] *= t[t < 1.0]
    fo = total-3.0; m = t >= fo; env[m] *= np.clip(1-(t[m]-fo)/3.0, 0, 1)
    return mix*env

def escribir_wav(path, a):
    a = np.clip(a, -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(SR); w.writeframes((a*32767).astype(np.int16).tobytes())

# ---------- subtítulos ----------
def ass_t(x):
    x = max(0.0, x); cs = int(round(x*100))
    return f"{cs//360000}:{cs//6000%60:02d}:{cs//100%60:02d}.{cs%100:02d}"

def agrupar_palabras(palabras, max_pal=4, max_car=26):
    grupos, cur = [], []
    for p in palabras:
        if cur and (len(cur) >= max_pal or sum(len(q["palabra"])+1 for q in cur) + len(p["palabra"]) > max_car or p["ini"] - cur[-1]["fin"] > 0.6):
            grupos.append(cur); cur = []
        cur.append(p)
        if p["palabra"].rstrip()[-1:] in ".!?…:" and len(cur) >= 2:
            grupos.append(cur); cur = []
    if cur: grupos.append(cur)
    return grupos

def escribir_ass(path, eventos, ori):
    """eventos: lista de (inicio, fin, texto, estilo) o (inicio, palabras, 'voz')"""
    W, H = (1080, 1920) if ori == "v" else (1920, 1080)
    size = 84 if ori == "v" else 66
    mv = 400 if ori == "v" else 70
    cab = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Voz,Montserrat,{size},&H0037AFD4,&H00FFFFFF,&H00101010,&H96000000,-1,0,0,0,100,100,0,0,1,6,3,2,90,90,{mv},1
Style: Orig,Montserrat,{size},&H00FFFFFF,&H00FFFFFF,&H00101010,&H96000000,-1,0,0,0,100,100,0,0,1,6,3,2,90,90,{mv},1
Style: Gancho,Montserrat,{size+8},&H00FFFFFF,&H00FFFFFF,&H00101010,&H96000000,-1,0,0,0,100,100,0,0,1,7,3,2,80,80,{mv},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    ev = []
    for e in eventos:
        if e[0] == "voz":
            _, t0, palabras, estilo = e
            grupos = agrupar_palabras(palabras)
            for gi, g in enumerate(grupos):
                ini = t0 + g[0]["ini"]; fin = t0 + g[-1]["fin"] + 0.35
                if gi+1 < len(grupos): fin = min(fin, t0 + grupos[gi+1][0]["ini"])
                partes, cursor = [], g[0]["ini"]
                for p in g:
                    hueco = int(round((p["ini"] - cursor)*100))
                    if hueco > 0: partes.append(f"{{\\k{hueco}}}")
                    partes.append(f"{{\\kf{max(1,int(round((p['fin']-p['ini'])*100)))}}}{p['palabra'].strip()} ")
                    cursor = p["fin"]
                ev.append(f"Dialogue: 0,{ass_t(ini)},{ass_t(fin)},{estilo},,0,0,0,,{''.join(partes).rstrip()}")
        else:
            _, ini, fin, texto, estilo = e
            ev.append(f"Dialogue: 0,{ass_t(ini)},{ass_t(fin)},{estilo},,0,0,0,,{texto}")
    open(path, "w", encoding="utf-8").write(cab + "\n".join(ev) + "\n")
