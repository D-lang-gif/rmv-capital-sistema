
exec(open("scripts/montar_timeline.py").read())
import copy

def tarjeta_capitulo(clave, ori):
    tit, sub = CAPS[clave]
    p = f"{T}cap_{clave}_{ori}.png"
    if not os.path.exists(p):
        W, H = (1080, 1920) if ori == "v" else (1920, 1080)
        lineas = [(SERIE.upper(), 40 if ori=="v" else 36, BLANCO, FONT_S, "SemiBold"), (tit, 104 if ori=="v" else 96, DORADO, FONT_T, "Bold")]
        if sub: lineas.append((sub, 66 if ori=="v" else 58, BLANCO, FONT_T, "Regular"))
        fondos = {"pro":"herencia","rot":"tamborileros","mae":"lluvia","c5":"danzante_luz","c6":"dorimen","c7":"plaza","c8":"maestro_nina","c9":"dragon","t2":"jaguar"}
        tarjeta(p, W, H, lineas, fondo_img=IMG[fondos[clave]])
    return p

def tarjeta_teaser(nombre, texto, ori):
    p = f"{T}teaser_{nombre}_{ori}.png"
    W, H = (1080, 1920) if ori == "v" else (1920, 1080)
    lineas = [(l, 70 if ori=="v" else 62, DORADO, FONT_T, "Bold") for l in texto.replace("\\N","\n").split("\n")]
    lineas.append(("La Muerte de Dorimen · El Danzante Legendario", 38 if ori=="v" else 34, BLANCO, FONT_S, "SemiBold"))
    lineas.append(("Instituto de Arte y Cultura General Gregorio García", 36 if ori=="v" else 32, BLANCO, FONT_S, "SemiBold"))
    tarjeta(p, W, H, lineas, fondo_img=IMG["plaza"], seed=2)
    return p

def bloques_maestro():
    out = []
    for k in MAESTRO:
        b = copy.deepcopy(BLOQUES[k])
        if k in ROT_MAESTRO:
            tit, sub = CAPS[ROT_MAESTRO[k]]
            b["rotulo"] = (tit, sub)
        out.append(b)
    return out

def bloques_clip(c, ori):
    arch, cap, vis, hv, bl, zv, zt = c
    out = []
    h = B(copy.deepcopy(vis), [hv], min_dur=3.2, gancho=True)
    tit, sub = CAPS[cap]
    h["rotulo"] = (tit, sub)
    out.append(h)
    if cap in ("pro","rot","mae","t2"):
        pass
    for k in bl:
        out.append(copy.deepcopy(BLOQUES[k]))
    tz = B(dict(tipo="tarjeta", nombre="teaser", img=tarjeta_teaser(arch, zt, ori)), [zv], min_dur=4.0)
    tz["sin_subs"] = True
    out.append(tz)
    return out

if __name__ == "__main__":
    tarjetas_previas()
    que = sys.argv[1] if len(sys.argv) > 1 else "todo"
    informe = {}
    if que in ("todo", "maestro"):
        for ori in ("v", "h"):
            bl = [resolver_tarjeta(b, ori) for b in bloques_maestro()]
            sal = "clips/10_temporada_1_completa_compilado_vertical.mp4" if ori == "v" else "clips/10_temporada_1_completa_compilado_horizontal.mp4"
            tot, marcas = construir("maestro", bl, ROT_MAESTRO, ori, sal)
            print("maestro", ori, round(tot,2), flush=True)
            if ori == "v":
                informe["maestro"] = dict(dur=tot, marcas=[(a,b,m["visual"]["nombre"], m["vo"]) for a,b,m in marcas])
    if que in ("todo", "clips"):
        informe["clips"] = {}
        for c in CLIPS:
            bl = [resolver_tarjeta(b, "v") for b in bloques_clip(c, "v")]
            sal = f"clips/{c[0]}.mp4"
            tot, marcas = construir(c[0], bl, None, "v", sal)
            print("clip", c[0], round(tot,2), flush=True)
            informe["clips"][c[0]] = dict(dur=tot, marcas=[(a,b,m["visual"]["nombre"], m["vo"]) for a,b,m in marcas])
    json.dump(informe, open(f"{T}informe_{que}.json","w"), ensure_ascii=False, indent=1)
