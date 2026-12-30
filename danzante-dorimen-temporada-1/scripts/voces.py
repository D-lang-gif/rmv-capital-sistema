# Genera las voces (edge-tts) con tiempos por palabra usando el módulo de subtítulos del Motor de Video Raíces (copia Pulso).
import asyncio, json, sys, subprocess
sys.path.insert(0, "scripts")
import subtitulos_palabra as sp
V = {
 "N": dict(voz="es-MX-JorgeNeural", rate="-10%", pitch="-4Hz"),
 "O": dict(voz="es-MX-JorgeNeural", rate="+6%", pitch="+28Hz"),
 "A": dict(voz="es-MX-DaliaNeural", rate="+4%", pitch="+22Hz"),
 "M": dict(voz="es-MX-JorgeNeural", rate="-18%", pitch="-14Hz"),
 "D": dict(voz="es-MX-JorgeNeural", rate="-15%", pitch="-38Hz"),
}
L = json.load(open("scripts/lineas.json"))
async def main():
    out = {}
    for k, (rol, txt) in L.items():
        v = V[rol]; sp.PITCH = v["pitch"]; mp3 = f"voces/{k}.mp3"
        words = await sp.tts_con_palabras(txt, v["voz"], mp3, rate=v["rate"])
        wav = f"voces/{k}.wav"
        af = "aresample=44100,aformat=channel_layouts=mono"
        if rol == "D":
            af = "asetrate=44100*0.92,aresample=44100,atempo=1.087,aecho=0.8:0.6:60|110:0.35|0.18,lowpass=f=5000," + af
        # pitch via edge; apply pitch param separately
        subprocess.run(["ffmpeg","-y","-v","error","-i",mp3,"-af",af,"-ar","44100",wav],check=True)
        d = sp.duracion_audio(wav)
        out[k] = dict(rol=rol, texto=txt, dur=round(d,3), palabras=words)
        print(k, rol, round(d,2), txt[:60])
    json.dump(out, open("voces/voces.json","w"), ensure_ascii=False, indent=1)
asyncio.run(main())
