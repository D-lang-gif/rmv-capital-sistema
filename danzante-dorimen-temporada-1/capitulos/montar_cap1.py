import os, sys, json, subprocess, runpy, math, wave
import numpy as np
from PIL import Image, ImageDraw

B="/workspace/danzante-dorimen-temporada-1"
os.chdir(B)
sys.path.insert(0,B+"/scripts")
m=runpy.run_path(B+"/scripts/montar_base.py",run_name="montaje")
import subtitulos_palabra as sp
C=B+"/capitulo1/"
SR=44100; FPS=30
D=json.load(open(C+"voces.json"))
SC=[("1","01_dorimen"),("2","02_maestro"),("3a","03a_nino"),("3b","03b_entrega"),
    ("4a","04a_regreso"),("4b","04b_rompe"),("5","05_grieta"),("6","06_cierre")]

def run(cmd):
 r=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
 if r.returncode: raise RuntimeError(r.stderr[-4000:])
 return r.stdout

def trim(x):
 a=m["leer_wav"](x["wav"]).copy()
 win=441
 n=len(a)//win
 rms=np.sqrt(np.mean(a[:n*win].reshape(n,win)**2,axis=1)+1e-12)
 active=np.where(rms>max(0.008,rms.max()*0.045))[0]
 st=max(0,(active[0]-3)*win)
 en=min(len(a),(active[-1]+12)*win)
 a=a[st:en]
 fade=min(400,len(a)//2)
 a[:fade]*=np.linspace(0,1,fade); a[-fade:]*=np.linspace(1,0,fade)
 active_audio=a[np.abs(a)>0.015]
 level=np.sqrt(np.mean(active_audio**2))+1e-9
 a*=0.16/level
 peak=np.max(np.abs(a))
 if peak>.92:a*=.92/peak
 off=st/SR; dur=len(a)/SR
 words=[]
 for p in x["palabras"]:
  ini=max(0,min(dur,p["ini"]-off)); fin=max(ini+.05,min(dur,p["fin"]-off))
  words.append(dict(palabra=p["palabra"],ini=ini,fin=fin))
 return a,words

timeline=[]; t=0.0
for key,name in SC:
 cur=.03 if key=="1" else .12
 lines=[]
 for x in D[key]:
  # The drum visibly breaks about two seconds into scene 4b.
  if key=="4b" and len(lines)==1: cur=max(cur,2.8)
  a,words=trim(x)
  lines.append(dict(rol=x["rol"],texto=x["texto"],at=cur,a=a,words=words))
  cur+=len(a)/SR+.16
 tail=.65 if key=="6" else (1.35 if key=="4b" else .18)
 frames=math.ceil((cur-.16+tail)*FPS)
 dur=frames/FPS
 timeline.append(dict(key=key,name=name,start=t,dur=dur,frames=frames,lines=lines))
 t+=dur
total=t
print("TOTAL",round(total,3))
for s in timeline: print(s["key"],round(s["start"],2),round(s["dur"],2))

voice=np.zeros(int((total+1)*SR),np.float32)
sfx=np.zeros_like(voice)
events=[]
colors={"N":"&H00FFFFFF","D":"&H00A0B0FF","M":"&H006ED6FF","O":"&H00E8F080"}
# ASS colors are BGR. Narrator white, Dorimen red, master gold, boy light turquoise.

for s in timeline:
 for l in s["lines"]:
  at=s["start"]+l["at"]; i=int(at*SR)
  voice[i:i+len(l["a"])]+=l["a"]
  groups=m["agrupar_palabras"](l["words"],max_pal=4,max_car=25)
  for gi,g in enumerate(groups):
   ini=at+g[0]["ini"]
   fin=at+g[-1]["fin"]+.22
   if gi+1<len(groups):fin=at+groups[gi+1][0]["ini"]
   else:fin=min(max(fin,at+len(l["a"])/SR),s["start"]+s["dur"])
   text=" ".join(p["palabra"].strip() for p in g)
   events.append(('sub',ini,fin,'{'+chr(92)+'c'+colors[l['rol']]+'&}'+text,'Voz'))
events=[(e[0],e[1],min(e[2],events[k+1][1]) if k+1<len(events) else e[2],e[3],e[4]) for k,e in enumerate(events)]
print(events[:3])
m["escribir_ass"](C+"cap1.ass",events,"v")

def add(at,a):
 i=int(at*SR); n=min(len(a),len(sfx)-i)
 if n>0:sfx[i:i+n]+=a[:n]
rng=np.random.default_rng(12)
def boom(vol=.35,length=.9):
 tt=np.arange(int(length*SR))/SR
 return vol*(np.sin(2*np.pi*np.cumsum(48+70*np.exp(-tt*12))/SR)*np.exp(-tt*5))
def crack(vol=.28):
 tt=np.arange(int(.5*SR))/SR
 nz=rng.standard_normal(len(tt))
 return vol*(nz-np.concatenate([[0],nz[:-1]])*.7)*np.exp(-tt*13)
def whoosh(vol=.12,length=1.0):
 tt=np.arange(int(length*SR))/SR
 nz=np.convolve(rng.standard_normal(len(tt)),np.ones(12)/12,mode="same")
 return vol*3*nz*np.sin(np.pi*tt/length)**2

by={s["key"]:s for s in timeline}
add(0,boom(.4))
add(by["1"]["start"]+by["1"]["dur"]*.59,whoosh(.16,1.2))
add(by["4a"]["start"],whoosh(.12,1.1))
fr=by["4b"]["dur"]/6
add(by["4b"]["start"]+1.7*fr,whoosh(.15,.6))
add(by["4b"]["start"]+2.15*fr,crack())
add(by["4b"]["start"]+2.15*fr,boom(.3))
add(by["6"]["start"]+.4,whoosh(.14,1.5))

tension=[(by["1"]["start"],by["2"]["start"],.7),(by["4a"]["start"],total,.85)]
music=m["musica"](total+1,tension=tension).astype(np.float32)[:len(voice)]
# Smooth ducking under speech.
block=441
nb=len(voice)//block
env=np.sqrt(np.mean(voice[:nb*block].reshape(nb,block)**2,axis=1))
duck=np.where(env>.015,.52,1.0)
sm=np.empty_like(duck);v=1.
for i,z in enumerate(duck):
 v += (z-v)*(.35 if z<v else .06);sm[i]=v
duckfull=np.interp(np.arange(len(voice)),np.arange(nb)*block,sm)
mix=voice+music*.23*duckfull+sfx
mix=mix[:int(total*SR)]
mix[:int(.02*SR)]*=np.linspace(0,1,int(.02*SR))
pk=np.max(np.abs(mix))
if pk>.96:mix*=.96/pk
m["escribir_wav"](C+"mezcla.wav",mix)

W,H=1080,1920
def card(path,title,sub,color=(255,214,110),top=150):
 im=Image.new("RGBA",(W,H),(0,0,0,0));d=ImageDraw.Draw(im)
 size=76
 while True:
  ft=m["font"](m["FONT_S"],size,"ExtraBold")
  if d.textlength(title,font=ft)<W-150 or size<36:break
  size-=2
 fs=m["font"](m["FONT_S"],43,"Bold")
 lines=[sub,title] if path.endswith("titulo.png") else [title,sub]
 fonts=[fs,ft] if path.endswith("titulo.png") else [ft,fs]
 width=min(W-60,max(d.textlength(lines[j],font=fonts[j]) for j in range(2))+90)
 x0=(W-width)/2
 d.rounded_rectangle([x0,top,W-x0,top+190],radius=28,fill=(15,10,22,205),outline=(*color,235),width=3)
 if path.endswith("titulo.png"):
  d.text((W/2,top+20),sub,font=fs,fill=(*color,255),anchor="ma")
  d.text((W/2,top+78),title,font=ft,fill=(255,248,235,255),anchor="ma")
 else:
  d.text((W/2,top+22),title,font=ft,fill=(*color,255),anchor="ma")
  d.text((W/2,top+119),sub,font=fs,fill=(255,248,235,255),anchor="ma")
 im.save(path)

overlays={
"1":[("titulo.png","La leyenda y el tambor roto","CAPÍTULO 1",(255,214,110),0,1.95,115),
     ("dorimen.png","DORIMEN","El Nagual, el brujo jaguar",(255,115,95),2.0,5.7,115)],
"2":[("maestro.png","EL VIEJO MAESTRO","Guardián del tambor de Luján",(255,214,110),.2,4.5,115)],
"3a":[("nino.png","EL NIÑO DANZANTE","Heredero del tambor",(110,235,220),.1,4.5,850)],
"4a":[("nahual.png","JAGUAR NEGRO","Nahual al servicio de Dorimen",(255,115,95),.3,4.5,115)],
}
# Keep the boy's label above his head by placing it in the upper sky.
overlays["3a"]=[(*overlays["3a"][0][:6],115)]

for idx,s in enumerate(timeline):
 src=C+s["name"]+".mp4"
 sd=m["probe"](src)-.06
 ratio=s["dur"]/sd
 vf=f"[0:v]setpts=(PTS-STARTPTS)*{ratio:.6f},scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920,fps=30,setsar=1[v0]"
 cmd=["ffmpeg","-y","-v","error","-i",src]
 last="v0"
 local=list(overlays.get(s["key"],[]))
 if s["key"]=="6":
  end=s["lines"][-1]["at"]
  local.append(("final.png","CONTINUARÁ","Capítulo 2",(255,214,110),end,s["dur"],115))
 for j,(fn,title,sub,col,a,b,top) in enumerate(local):
  # Shorten long subtitle if needed by shrinking is handled below.
  card(C+fn,title,sub,col,top)
  cmd += ["-loop","1","-i",C+fn]
  vf += f";[{last}][{j+1}:v]overlay=0:0:enable='gte(t,{a})*lt(t,{b})':shortest=1[v{j+1}]"
  last=f"v{j+1}"
 if s["key"]=="6":
  vf+=f";[{last}]fade=t=out:st={s['dur']-.4:.3f}:d=0.4[vend]";last="vend"
 out=C+f"seg_{idx}.mp4"
 cmd += ["-filter_complex",vf,"-map",f"[{last}]","-an","-frames:v",str(s["frames"]),
         "-c:v","libx264","-preset","veryfast","-crf","18","-pix_fmt","yuv420p","-r","30",out]
 run(cmd)

with open(C+"lista.txt","w") as f:
 for idx in range(len(timeline)):f.write(f"file '{C}seg_{idx}.mp4'\n")

with open(C+"lista.txt","w") as f:
 for idx in range(len(timeline)):
  f.write("file '"+C+f"seg_{idx}.mp4'"+chr(10))

os.makedirs(B+"/clips",exist_ok=True)
final=B+"/clips/capitulo_01_la_leyenda_y_el_tambor_roto.mp4"
vf="ass=filename="+C+"cap1.ass"
run(["ffmpeg","-y","-v","error","-f","concat","-safe","0","-i",C+"lista.txt","-i",C+"mezcla.wav",
 "-map","0:v:0","-map","1:a:0","-vf",vf,
 "-af","loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000",
 "-c:v","libx264","-preset","medium","-crf","20","-maxrate","6000k","-bufsize","12000k",
 "-pix_fmt","yuv420p","-r","30","-c:a","aac","-b:a","192k","-ac","2",
 "-t",str(total),"-movflags","+faststart",final])
json.dump([dict(key=s["key"],name=s["name"],start=s["start"],dur=s["dur"],
 lines=[dict(rol=l["rol"],texto=l["texto"],at=l["at"],dur=len(l["a"])/SR) for l in s["lines"]]) for s in timeline],
 open(C+"timeline.json","w"),ensure_ascii=False,indent=2)
print(final)
