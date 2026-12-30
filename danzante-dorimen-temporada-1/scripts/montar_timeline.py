
exec(open("scripts/montar_base.py").read())

# ---------- subtítulos originales (transcripción revisada) ----------
ORIG = {
 "roto": [(2.2,3.6,"¡Viva la música!"),(3.7,5.4,"Roto no significa muerto."),(5.45,6.5,"Ellos son mis amigos."),
          (6.86,9.2,"Aquí el suelo es duro,\\Npero el corazón es blando."),(10.0,12.5,"Ese tambor roto, el mío suena fuerte."),
          (12.6,15.2,"No tienes que demostrar nada, solo baila."),(15.26,16.1,"¿Y si no puedo?")],
 "c56": [(0.0,1.4,"Recuerda quién eres."),(1.78,3.55,"Baila para recordar."),(3.84,5.9,"Dorimen, enséñanos a recordar."),
         (6.18,8.1,"¡Tengo miedo! ¡Tengo miedo!"),(8.48,9.6,"¡Bailaremos juntos!")],
 "c7": [(2.22,4.95,"Esta ciudad ahora tiene guardianes."),(5.16,7.4,"No tenemos miedo, bailaremos juntos.")],
 "c89": [(0.0,2.8,"Tengo miedo. No estás solo."),(6.2,7.0,"¡Dorimen!")],
 "resumen": [(0.0,4.1,"El danzante legendario despertó su poder,\\Nderrotando a la oscuridad."),(4.32,6.05,"Pero una nueva amenaza comienza."),
             (6.2,9.1,"Con la muerte del viejo,\\Nbuscará venganza.")],
}

CROP_HER = "crop=1080:608:0:656"

def V(nombre, src, ss, t, audio="orig", vol=1.0, modo="h", crop=None):
    return dict(tipo="video", nombre=nombre, src=src, ss=ss, t=t, modo=modo, audio=audio, vol=vol, crop=crop)
def S(nombre, img):
    return dict(tipo="still", nombre=nombre, img=IMG[img])
def C(nombre, clave):
    return dict(tipo="tarjeta", nombre=nombre, clave=clave)

# ---------- bloques de la historia (compartidos por el maestro y los clips) ----------
def B(visual, vo=None, min_dur=0.0, rotulo=None, gancho=False):
    return dict(visual=visual, vo=vo or [], min_dur=min_dur, rotulo=rotulo, gancho=gancho)

BLOQUES = {
 "hook": B(S("jaguar","jaguar"), ["hook"], gancho=True),
 "pro_titulo": B(S("plaza","plaza"), ["p1"], rotulo=("LA MUERTE DE DORIMEN", "El Danzante Legendario · Temporada 1")),
 "pro_ejido": B(S("ejido","ejido"), ["p2"]),
 "pro_herencia": B(V("herencia","herencia",0,7.2,audio="bajo",vol=0.35,crop=CROP_HER), ["p3"]),
 "pro_maestro": B(S("herencia_fija","herencia"), ["p4","p5"]),
 "rot_tambor": B(S("tamborileros_f","tamborileros"), ["r1"]),
 "rot_video": B(V("tamborileros","tamborileros",0,6.04,audio="bajo",vol=0.3,modo="nativo")),
 "rot_clip": B(V("roto","roto",0,20.0)),
 "rot_cierre": B(S("danzante_luz","danzante_luz"), ["r2"]),
 "mae_lluvia": B(S("lluvia","lluvia"), ["m1","m2","m3"]),
 "mae_lluvia2": B(S("lluvia2","lluvia"), ["m4"]),
 "c5_clip": B(V("c5","c56",0,3.0)),
 "c5_danza": B(S("danzante_luz2","danzante_luz"), ["c5a"]),
 "c5_prueba": B(S("chichen","chichen"), ["c5b","c5c"]),
 "c6_clip": B(V("c6","c56",5.2,3.18)),
 "c6_dorimen": B(S("dorimen","dorimen"), ["c6a","c6b"]),
 "c6_dragon": B(S("dragon_lobos","dragon_lobos"), ["c6c"]),
 "c7_inicio": B(V("c7a","c56",8.38,1.66)),
 "c7_plaza": B(S("plaza2","plaza"), ["c7a"]),
 "c7_clip": B(V("c7","c7",0,10.0)),
 "c7_amigos": B(S("maestro_nina","maestro_nina"), ["c7b","c7c"]),
 "c8_clip": B(V("c8","c89",0,5.8)),
 "c8_promesa": B(S("maestro_nina2","maestro_nina"), ["c8a","c8b","c8c","c8d"]),
 "c9_dorimen": B(S("ataque","ataque"), ["c9a","c9b"]),
 "c9_nino": B(S("jaguar_callejon","jaguar_callejon"), ["c9c"]),
 "c9_clip": B(V("c9","c89",5.8,2.75)),
 "c9_dragon": B(S("dragon","dragon"), ["c9d"]),
 "c9_fe": B(S("plaza3","plaza"), ["c9e"]),
 "t2_clip": B(V("resumen","resumen",0,10.0)),
 "t2_cierre": B(S("jaguar2","jaguar"), ["t2a","t2b","t2c"]),
 "final": B(C("final","final"), ["fin"], min_dur=9.0),
}

SERIE = "La Muerte de Dorimen · El Danzante Legendario"
TARJETAS = {
 "final": [("TEMPORADA 1 COMPLETA", 92, DORADO, FONT_T, "Bold"),
           ("Todos los derechos reservados", 50, BLANCO, FONT_S, "SemiBold"),
           ("Instituto de Arte y Cultura General Gregorio García", 54, BLANCO, FONT_S, "Bold"),
           ("Sigue la historia · Comenta · Comparte", 52, DORADO, FONT_S, "Bold"),
           ("¡Que viva la danza!", 66, ROJO, FONT_T, "Bold")],
}
CAPS = {
 "pro": ("PRÓLOGO", "La herencia del tambor"),
 "rot": ("EL TAMBOR ROTO", None),
 "mae": ("LA PARTIDA DEL MAESTRO", None),
 "c5": ("CAPÍTULO 5", "El Despertar y la Prueba"),
 "c6": ("CAPÍTULO 6", "El Canto del Nagual"),
 "c7": ("CAPÍTULO 7", "El Corazón de la Ciudad"),
 "c8": ("CAPÍTULO 8", "El Corazón y la Promesa"),
 "c9": ("CAPÍTULO 9", "La Muerte de Dorimen"),
 "t2": ("RESUMEN DE LA TEMPORADA 1", "Avance · Temporada 2: El Inicio"),
}

MAESTRO = ["hook","pro_titulo","pro_ejido","pro_herencia","pro_maestro","rot_tambor","rot_video","rot_clip","rot_cierre",
           "mae_lluvia","mae_lluvia2","c5_clip","c5_danza","c5_prueba","c6_clip","c6_dorimen","c6_dragon","c7_inicio","c7_plaza",
           "c7_clip","c7_amigos","c8_clip","c8_promesa","c9_dorimen","c9_nino","c9_clip","c9_dragon","c9_fe","t2_clip","t2_cierre","final"]
# rótulos de capítulo dentro del maestro (bloque -> capítulo)
ROT_MAESTRO = {"pro_ejido":"pro","rot_tambor":"rot","mae_lluvia":"mae","c5_clip":"c5","c6_clip":"c6","c7_inicio":"c7","c8_clip":"c8","c9_dorimen":"c9","t2_clip":"t2"}

# clips de difusión: (archivo, capítulo, gancho_visual, gancho_voz, bloques, teaser_voz, teaser_texto)
CLIPS = [
 ("01_prologo_la_herencia_del_tambor", "pro", S("herencia_h","herencia"), "h1", ["pro_titulo","pro_ejido","pro_herencia","pro_maestro"], "z1", "Continúa en: El tambor roto"),
 ("02_el_tambor_roto", "rot", S("tamborileros_h","tamborileros"), "h2", ["rot_tambor","rot_video","rot_clip","rot_cierre"], "z2", "Continúa en: La partida del maestro"),
 ("03_la_partida_del_maestro", "mae", S("lluvia_h","lluvia"), "h3", ["mae_lluvia","mae_lluvia2"], "z3", "Continúa en el Capítulo 5:\\NEl Despertar y la Prueba"),
 ("04_capitulo_5_el_despertar_y_la_prueba", "c5", S("danzante_luz_h","danzante_luz"), "h4", ["c5_clip","c5_danza","c5_prueba"], "z4", "Continúa en el Capítulo 6:\\NEl Canto del Nagual"),
 ("05_capitulo_6_el_canto_del_nagual", "c6", S("dorimen_h","dorimen"), "h5", ["c6_clip","c6_dorimen","c6_dragon"], "z5", "Continúa en el Capítulo 7:\\NEl Corazón de la Ciudad"),
 ("06_capitulo_7_el_corazon_de_la_ciudad", "c7", S("jaguar_callejon_h","jaguar_callejon"), "h6", ["c7_inicio","c7_plaza","c7_clip","c7_amigos"], "z6", "Continúa en el Capítulo 8:\\NEl Corazón y la Promesa"),
 ("07_capitulo_8_el_corazon_y_la_promesa", "c8", S("maestro_nina_h","maestro_nina"), "h7", ["c8_clip","c8_promesa"], "z7", "Continúa en el Capítulo 9:\\NLa Muerte de Dorimen"),
 ("08_capitulo_9_la_muerte_de_dorimen", "c9", S("ataque_h","ataque"), "h8", ["c9_dorimen","c9_nino","c9_clip","c9_dragon","c9_fe"], "z8", "Continúa en el Resumen\\Nde la Temporada 1"),
 ("09_resumen_temporada_1_y_avance_temporada_2", "t2", S("jaguar_h","jaguar"), "h9", ["t2_clip","t2_cierre"], "z9", "Mira la Temporada 1 completa\\N y espera la Temporada 2: El Inicio"),
]

def dur_bloque(b):
    vis = b["visual"]
    base = vis["t"] if vis["tipo"] == "video" else 0.0
    voz_t = 0.4
    for k in b["vo"]: voz_t += VOCES[k]["dur"] + 0.45
    return max(base, voz_t + 0.3, b["min_dur"], 2.5)

def construir(nombre, bloques, rotulos, ori, salida):
    """bloques: lista de dicts ya resueltos con 'rotulo' opcional"""
    segs = []; t = 0.0; audio_ev = []; subs = []; marcas = []
    for i, b in enumerate(bloques):
        d = dur_bloque(b)
        vis = dict(b["visual"]); vis["dur"] = d
        segs.append(vis)
        tv = t + 0.35
        for k in b["vo"]:
            audio_ev.append((tv, voz(k), 1.0))
            if not b.get("sin_subs") and not (vis["tipo"] == "tarjeta" and vis.get("clave") == "final"):
                subs.append(("voz", tv, VOCES[k]["palabras"], "Gancho" if b.get("gancho") else "Voz"))
            tv += VOCES[k]["dur"] + 0.45
        if vis["tipo"] == "video" and vis["audio"] != "mudo":
            a = extraer(SRC[vis["src"]], vis["ss"], vis["t"], f"{T}a_{nombre}_{i}.wav")
            if vis["audio"] == "bajo": a = a * vis["vol"]
            else: a = norm(a, 0.8)
            audio_ev.append((t, a, 1.0))
            if vis["audio"] == "orig" and vis["src"] != "resumen":  # el resumen ya trae subtítulos quemados
                for (c0, c1, tx) in ORIG.get(vis["src"], []):
                    s0 = max(c0, vis["ss"]); s1 = min(c1, vis["ss"] + vis["t"])
                    if s1 - s0 > 0.3: subs.append(("txt", t + s0 - vis["ss"], t + s1 - vis["ss"], tx, "Orig"))
        marcas.append((t, t+d, b))
        t += d
    total = t
    # video
    partes = []
    for i, s in enumerate(segs):
        partes.append(render_seg(s, i, ori))
    lista = f"{T}lista_{nombre}_{ori}.txt"
    open(lista,"w").write("".join(f"file '{os.path.abspath(p)}'\n" for p in partes))
    mudo = f"{T}mudo_{nombre}_{ori}.mp4"
    run(["ffmpeg","-y","-v","error","-f","concat","-safe","0","-i",lista,"-c","copy",mudo])
    # rótulos: se pegan sobre cada segmento antes de unir (más ligero que superponer en todo el video)
    for j, (a, bnd, b) in enumerate(marcas):
        if not b.get("rotulo"): continue
        tit, sub = b["rotulo"]
        p = f"{T}rot_{nombre}_{ori}_{j}.png"; rotulo_png(p, ori, tit, sub)
        tmp = partes[j] + ".rot.mp4"
        run(["ffmpeg","-y","-v","error","-i",partes[j],"-loop","1","-framerate",str(FPS),"-i",p,"-filter_complex","[0:v][1:v]overlay=0:0:shortest=1,format=yuv420p[v]","-map","[v]","-an","-c:v","libx264","-preset","veryfast","-crf","17",tmp])
        os.replace(tmp, partes[j])
    lista = f"{T}lista_{nombre}_{ori}.txt"
    open(lista,"w").write("".join(f"file '{os.path.abspath(p)}'\n" for p in partes))
    run(["ffmpeg","-y","-v","error","-f","concat","-safe","0","-i",lista,"-c","copy",mudo])
    entradas = ["-i", mudo]; filtros = []; prev = "[0:v]"
    ass = f"{T}subs_{nombre}_{ori}.ass"; escribir_ass(ass, subs, ori)
    sys.path.insert(0, "scripts"); import subtitulos_palabra as sp
    filtros.append(f"{prev}{sp.filtro_ass(ass)},format=yuv420p[v]")
    con_rot = f"{T}vid_{nombre}_{ori}.mp4"
    run(["ffmpeg","-y","-v","error",*entradas,"-filter_complex",";".join(filtros),"-map","[v]","-an","-c:v","libx264","-preset","medium","-crf","23","-maxrate","1050k","-bufsize","2100k",con_rot])
    # mezcla de audio
    n = int((total+0.2)*SR); mezcla = np.zeros(n); voz_mask = np.zeros(n)
    for (t0, a, g) in audio_ev:
        i = int(t0*SR); L = min(len(a), n-i)
        mezcla[i:i+L] += a[:L]*g
        voz_mask[i:i+L] = np.maximum(voz_mask[i:i+L], np.minimum(1, np.abs(a[:L])*8))
    tension = []
    mus = musica(total+0.2, tension)
    # bajar música cuando hay voz (suavizado)
    vm = np.convolve(voz_mask, np.ones(int(0.25*SR))/int(0.25*SR), mode="same")
    mus = mus * (0.20 - 0.11*np.clip(vm,0,1))
    mezcla = mezcla*0.95 + mus
    wav = f"{T}mix_{nombre}.wav"; escribir_wav(wav, mezcla)
    run(["ffmpeg","-y","-v","error","-i",con_rot,"-i",wav,"-map","0:v","-map","1:a","-c:v","copy","-af","loudnorm=I=-14:TP=-1.5:LRA=11",
         "-c:a","aac","-b:a","160k","-ar","44100","-shortest","-movflags","+faststart",salida])
    return total, marcas

def tarjetas_previas():
    for clave, lineas in TARJETAS.items():
        tarjeta(f"{T}tarjeta_{clave}_v.png", 1080, 1920, lineas, fondo_img=IMG["plaza"], seed=1)
        tarjeta(f"{T}tarjeta_{clave}_h.png", 1920, 1080, lineas, fondo_img=IMG["plaza"], seed=1)

def resolver_tarjeta(b, ori):
    b = dict(b); v = dict(b["visual"])
    if v["tipo"] == "tarjeta" and "clave" in v: v["img"] = f"{T}tarjeta_{v['clave']}_{ori}.png"
    b["visual"] = v
    return b
