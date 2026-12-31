import os, sys, json, glob, subprocess, runpy, asyncio, math
import numpy as np
from PIL import Image, ImageDraw

B="/workspace/danzante-dorimen-temporada-1"
os.chdir(B)
sys.path.insert(0,B+"/scripts")
import subtitulos_palabra as sp
m=runpy.run_path(B+"/scripts/montar_base.py",run_name="montaje")
C=B+"/capitulos/compilado/"
os.makedirs(C,exist_ok=True)

def run(cmd):
 r=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
 if r.returncode: raise RuntimeError(" ".join(cmd)+"\n"+r.stderr[-4000:])
 return r.stdout

txt="Sigue la historia del Danzante Legendario, comenta qué escena te gustó más y compártela con tu familia. ¡Que viva la danza!"
sp.PITCH="-6Hz"
if not os.path.exists(C+"cierre.wav"):
 asyncio.run(sp.tts_con_palabras(txt,"es-MX-JorgeNeural",C+"cierre.mp3",rate="-6%"))
 run(["ffmpeg","-y","-v","error","-i",C+"cierre.mp3","-af","silenceremove=start_periods=1:start_threshold=-50dB,areverse,silenceremove=start_periods=1:start_threshold=-50dB,areverse","-ac","1","-ar","44100",C+"cierre.wav"])
voice=m["leer_wav"](C+"cierre.wav")
vd=len(voice)/44100
dur=math.ceil((vd+1.5)*30)/30

run(["ffmpeg","-y","-v","error","-ss","6.2","-i",B+"/capitulos/escenas/c9de.mp4","-frames:v","1",C+"fondo.jpg"])
W,H=1080,1920
bg=Image.open(C+"fondo.jpg").convert("RGB").resize((W,H),Image.LANCZOS)
im=Image.blend(bg,Image.new("RGB",(W,H),(15,8,24)),.62)
d=ImageDraw.Draw(im,"RGBA")
cols=[(220,40,60),(40,140,90),(240,190,40),(60,90,200),(230,110,30)]
step=W//9
for i in range(0,W,step):
 c=cols[(i//step)%5]
 d.polygon([(i,0),(i+step-8,0),(i+step-8,75),(i+step//2,110),(i,75)],fill=c+(230,))
gold=(255,214,110); white=(255,248,235)

def block(y,text,size,color,weight="Bold",gap=1.25):
 f=m["font"](m["FONT_S"],size,weight)
 for ln in m["envolver"](d,text,f,900):
  d.text((W/2+3,y+3),ln,font=f,fill=(0,0,0,220),anchor="ma")
  d.text((W/2,y),ln,font=f,fill=color,anchor="ma")
  y+=int(size*gap)
 return y

y=block(240,"La Muerte de Dorimen",62,white,"ExtraBold")
y=block(y,"El Danzante Legendario",52,gold)
d.line((290,y+35,790,y+35),fill=gold+(220,),width=4)
y=block(y+95,"Temporada 1 Completa",86,gold,"ExtraBold",1.18)
y=block(y+45,"- Todos los derechos reservados -",42,white,"SemiBold")
y=block(y+25,"Instituto de Arte y Cultura General Gregorio García",50,white,"Bold")

top=y+110
d.rounded_rectangle((80,top,1000,top+500),radius=36,fill=(15,10,22,220),outline=gold+(235,),width=4)
y=block(top+45,"¡Síguenos!",72,gold,"ExtraBold")
y=block(y+20,"Comenta qué escena te gustó más y compártela con tu familia.",45,white,"SemiBold")
y=block(y+30,"¡Que viva la danza!",60,gold,"ExtraBold")
if y>top+500 or top+500>1800: raise RuntimeError(f"End card overflow: {y}, {top}")
im.save(C+"cierre.png")

SR=44100
n=int(dur*SR)
mix=np.zeros(n,np.float32)
v=voice.copy()
act=v[np.abs(v)>.01]
v*=.16/(np.sqrt(np.mean(act**2))+1e-9)
start=int(.4*SR)
mix[start:start+len(v)]+=v[:n-start]
music=m["musica"](dur,tension=[(0,dur,.45)]).astype(np.float32)[:n]
mix[:len(music)]+=music*.13
pk=np.max(np.abs(mix))
if pk>.95:mix*=.95/pk
mix[-int(.5*SR):]*=np.linspace(0,1,int(.5*SR))
m["escribir_wav"](C+"cierre_mezcla.wav",mix)
run(["ffmpeg","-y","-v","error","-loop","1","-framerate","30","-i",C+"cierre.png","-i",C+"cierre_mezcla.wav",
 "-vf",f"fade=t=in:st=0:d=0.3,fade=t=out:st={dur-.5}:d=0.5,format=yuv420p",
 "-af","loudnorm=I=-15:TP=-1.5:LRA=11,aresample=48000",
 "-c:v","libx264","-preset","veryfast","-crf","18","-r","30","-c:a","aac","-b:a","192k","-ac","2",
 "-t",str(dur),C+"cierre.mp4"])

caps=sorted(glob.glob(B+"/clips/capitulo_0[1-9]_*.mp4"))
assert len(caps)==9,caps
files=caps+[C+"cierre.mp4"]
cmd=["ffmpeg","-y","-v","error"]
flt=[]
times=[];t=0
for i,f in enumerate(files):
 cmd += ["-i",f]
 fd=float(run(["ffprobe","-v","error","-select_streams","v:0","-show_entries","stream=duration","-of","csv=p=0",f]).strip())
 times.append(dict(file=os.path.relpath(f,B),start=t,dur=fd));t+=fd
 flt += [f"[{i}:v]setpts=PTS-STARTPTS,fps=30,scale=1080:1920,setsar=1,format=yuv420p[v{i}]",
         f"[{i}:a]aresample=48000,asetpts=PTS-STARTPTS,apad,atrim=duration={fd:.6f}[a{i}]"]
flt.append("".join(f"[v{i}][a{i}]" for i in range(len(files)))+f"concat=n={len(files)}:v=1:a=1[v][a]")
out=B+"/clips/10_temporada_1_completa_compilado_vertical.mp4"
cmd += ["-filter_complex",";".join(flt),"-map","[v]","-map","[a]",
 "-c:v","libx264","-preset","veryfast","-b:v","2050k","-maxrate","2600k","-bufsize","5200k",
 "-pix_fmt","yuv420p","-r","30","-c:a","aac","-b:a","160k","-ac","2","-movflags","+faststart",out]
run(cmd)
json.dump(dict(total=t,parts=times),open(C+"timeline.json","w"),ensure_ascii=False,indent=2)
print("TOTAL",t,"bytes",os.path.getsize(out))
