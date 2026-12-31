import asyncio,json,sys,subprocess,os
sys.path.insert(0,"/workspace/danzante-dorimen-temporada-1/scripts")
import subtitulos_palabra as sp
os.chdir("/workspace/danzante-dorimen-temporada-1/capitulos")
V={
"N":("es-MX-JorgeNeural","-6%","-6Hz"),
"O":("es-MX-JorgeNeural","+4%","+32Hz"),
"M":("es-MX-JorgeNeural","-12%","-18Hz"),
"D":("es-MX-JorgeNeural","-12%","-40Hz"),
"A":("es-MX-DaliaNeural","+4%","+22Hz"),
"G":("es-MX-JorgeNeural","-14%","-26Hz"),
}
S=json.load(open("lineas_caps.json"))
async def one(cap,s,i,rol,txt):
 voz,rate,pitch=V[rol]; sp.PITCH=pitch
 k=f"c{cap}_{s}_{i}"; mp3=k+".mp3"; wav=k+".wav"
 raw=await sp.tts_con_palabras(txt,voz,mp3,rate=rate)
 af="aresample=44100"
 if rol=="D": af="aecho=0.8:0.7:70|120:0.22|0.12,bass=g=4:f=120,aresample=44100"
 if rol=="G": af="aecho=0.8:0.8:90|180:0.3|0.18,bass=g=3:f=150,aresample=44100"
 if rol=="M" and cap in ("5",): af="aecho=0.8:0.6:120:0.25,aresample=44100"
 subprocess.run(["ffmpeg","-y","-v","error","-i",mp3,"-af",af,"-ac","1","-ar","44100",wav],check=True)
 d=sp.duracion_audio(wav)
 words=sp.alinear_puntuacion(txt,raw)
 return dict(rol=rol,texto=txt,dur=d,wav=wav,palabras=words or sp.tiempos_palabras(txt,wav))
async def main():
 out={}
 for cap,scenes in S.items():
  out[cap]={}
  for s,lines in scenes.items():
   res=await asyncio.gather(*[one(cap,s,i,r,t) for i,(r,t) in enumerate(lines)])
   out[cap][s]=list(res)
  tot=sum(x["dur"] for l in out[cap].values() for x in l)
  print("CAP",cap,"voz total",round(tot,1),{s:round(sum(x["dur"] for x in l),1) for s,l in out[cap].items()},flush=True)
 json.dump(out,open("voces_caps.json","w"),ensure_ascii=False,indent=1)
asyncio.run(main())
