import os, sys, json, subprocess, runpy, math
import numpy as np
from PIL import Image, ImageDraw

B="/workspace/danzante-dorimen-temporada-1"
os.chdir(B)
sys.path.insert(0,B+"/scripts")
m=runpy.run_path(B+"/scripts/montar_base.py",run_name="montaje")
SR=44100; FPS=30
CFG=json.load(open(sys.argv[1]))
CAP=CFG["cap"]
C=B+f"/capitulos/cap{CAP}/"
os.makedirs(C,exist_ok=True)
V=json.load(open(B+"/capitulos/voces_caps.json"))[CAP]

def run(cmd):
 r=subprocess.run(cmd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
 if r.returncode: raise RuntimeError(" ".join(cmd)+"\n"+r.stderr[-4000:])
 return r.stdout

def trim(x):
 a=m["leer_wav"](B+"/capitulos/"+x["wav"]).copy()
 win=441; n=len(a)//win
 rms=np.sqrt(np.mean(a[:n*win].reshape(n,win)**2,axis=1)+1e-12)
 active=np.where(rms>max(0.008,rms.max()*0.045))[0]
 st=max(0,(active[0]-3)*win); en=min(len(a),(active[-1]+12)*win)
 a=a[st:en]
 fade=min(400,len(a)//2)
 a[:fade]*=np.linspace(0,1,fade); a[-fade:]*=np.linspace(1,0,fade)
 act=a[np.abs(a)>0.015]
 a*=0.16/(np.sqrt(np.mean(act**2))+1e-9)
 pk=np.max(np.abs(a))
 if pk>.92:a*=.92/pk
 off=st/SR; dur=len(a)/SR
 words=[]
 for p in x["palabras"]:
  ini=max(0,min(dur,p["ini"]-off)); fin=max(ini+.05,min(dur,p["fin"]-off))
  words.append(dict(palabra=p["palabra"],ini=ini,fin=fin))
 return a,words

timeline=[]; t=0.0
scenes=CFG["scenes"]
for si,sc in enumerate(scenes):
 key=sc["key"]; first= si==0; last= si==len(scenes)-1
 cur=.03 if first else .12
 lines=[]
 for x in V[key]:
  a,words=trim(x)
  lines.append(dict(rol=x["rol"],texto=x["texto"],at=cur,a=a,words=words))
  cur+=len(a)/SR+.16
 tail=.7 if last else .2
 need=cur-.16+tail
 src=B+"/capitulos/escenas/"+sc["file"]
 sd=m["probe"](src)
 ss=sc.get("ss",0.0); to=sc.get("to",sd-0.04)
 avail=to-ss
 speed=1.0  # output seconds per source second
 if need>avail:
  speed=min(need/avail,1.3)
 dur=max(need,avail*speed)
 if dur>avail*speed: speed=dur/avail
 if last and lines and dur-need>0.3:
  extra=dur-need
  # Place the closing "Continuará" near the end of the chapter.
  if len(lines)>1:
   shift0=extra*.45
   for li in range(1,len(lines)-1):
    lines[li]["at"]+=shift0
   lines[-1]["at"]+=extra
  else:
   lines[0]["at"]=0.12
 frames=math.ceil(dur*FPS); dur=frames/FPS
 timeline.append(dict(key=key,file=sc["file"],src=src,ss=ss,to=to,speed=dur/avail,start=t,dur=dur,frames=frames,lines=lines,last=last))
 t+=dur
total=t
print("TOTAL",round(total,3))
for s in timeline: print(s["key"],round(s["start"],2),round(s["dur"],2),"speed",round(s["speed"],2))

voice=np.zeros(int((total+1)*SR),np.float32)
sfx=np.zeros_like(voice)
events=[]
colors={"N":"&H00FFFFFF","D":"&H00A0B0FF","M":"&H006ED6FF","O":"&H00E8F080","A":"&H00D0A0FF","G":"&H0080FFB0"}
for s in timeline:
 for l in s["lines"]:
  at=s["start"]+l["at"]; i=int(at*SR)
  voice[i:i+len(l["a"])]+=l["a"]
  groups=m["agrupar_palabras"](l["words"],max_pal=4,max_car=25)
  for gi,g in enumerate(groups):
   ini=at+g[0]["ini"]; fin=at+g[-1]["fin"]+.22
   if gi+1<len(groups):fin=at+groups[gi+1][0]["ini"]
   else:fin=min(max(fin,at+len(l["a"])/SR),s["start"]+s["dur"])
   text=" ".join(p["palabra"].strip() for p in g)
   events.append(('sub',ini,fin,'{'+chr(92)+'c'+colors[l['rol']]+'&}'+text,'Voz'))
events=[(e[0],e[1],min(e[2],events[k+1][1]) if k+1<len(events) else e[2],e[3],e[4]) for k,e in enumerate(events)]
assp=C+f"cap{CAP}.ass"
m["escribir_ass"](assp,events,"v")

def add(at,a):
 i=int(at*SR); n=min(len(a),len(sfx)-i)
 if n>0:sfx[i:i+n]+=a[:n]
rng=np.random.default_rng(12+int(CAP))
def boom(vol=.35,length=.9):
 tt=np.arange(int(length*SR))/SR
 return vol*(np.sin(2*np.pi*np.cumsum(48+70*np.exp(-tt*12))/SR)*np.exp(-tt*5))
def whoosh(vol=.12,length=1.0):
 tt=np.arange(int(length*SR))/SR
 nz=np.convolve(rng.standard_normal(len(tt)),np.ones(12)/12,mode="same")
 return vol*3*nz*np.sin(np.pi*tt/length)**2
def rain(dur,vol=.05):
 n=int(dur*SR); nz=rng.standard_normal(n)
 nz=np.convolve(nz,np.ones(4)/4,mode="same")
 return vol*nz
add(0,boom(.4))
for s in timeline[1:]: add(s["start"]-.2,whoosh(.08,.6))
if CFG.get("rain"):
 s0=timeline[0]; add(0,rain(s0["dur"]+timeline[1]["dur"]*.5))

tension=[(a,b,v) for a,b,v in CFG.get("tension",[])]
music=m["musica"](total+1,tension=[(x*total if x<=1 else x, y*total if y<=1 else y, v) for x,y,v in tension] or None).astype(np.float32)[:len(voice)]
block=441; nb=len(voice)//block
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
def card(path,title,sub,color,top=115,is_title=False):
 im=Image.new("RGBA",(W,H),(0,0,0,0));d=ImageDraw.Draw(im)
 size=76
 while True:
  ft=m["font"](m["FONT_S"],size,"ExtraBold")
  if d.textlength(title,font=ft)<W-150 or size<36:break
  size-=2
 fs=m["font"](m["FONT_S"],43,"Bold")
 while d.textlength(sub,font=fs)>W-150 and fs.size>28:
  fs=m["font"](m["FONT_S"],fs.size-2,"Bold")
 lines=[sub,title] if is_title else [title,sub]
 fonts=[fs,ft] if is_title else [ft,fs]
 width=min(W-60,max(d.textlength(lines[j],font=fonts[j]) for j in range(2))+90)
 x0=(W-width)/2
 d.rounded_rectangle([x0,top,W-x0,top+190],radius=28,fill=(15,10,22,205),outline=(*color,235),width=3)
 d.text((W/2,top+20),lines[0],font=fonts[0],fill=(*color,255) if is_title else (*color,255),anchor="ma")
 d.text((W/2,top+78) if is_title else (W/2,top+119),lines[1],font=fonts[1],fill=(255,248,235,255),anchor="ma")
 im.save(path)

for idx,s in enumerate(timeline):
 vf=f"[0:v]trim=start={s['ss']}:end={s['to']},setpts=(PTS-STARTPTS)*{s['speed']:.6f},scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920,fps=30,setsar=1[v0]"
 cmd=["ffmpeg","-y","-v","error","-i",s["src"]]
 last="v0"
 local=[]
 if idx==0:
  local.append(("titulo",CFG["titulo"],"CAPÍTULO "+str(int(CAP)),(255,214,110),0,1.95,True))
 for ov in CFG.get("overlays",{}).get(s["key"],[]):
  local.append((ov["id"],ov["nombre"],ov["papel"],tuple(ov.get("color",[255,214,110])),ov.get("a",.2),ov.get("b",4.3),False))
 if s["last"]:
  end=s["lines"][-1]["at"]
  fin=CFG.get("final",["CONTINUARÁ","Capítulo "+str(int(CAP)+1)])
  local.append(("final",fin[0],fin[1],(255,214,110),CFG.get("final_at",end),s["dur"],CFG.get("final_title",False)))
 for j,(fn,title,sub,col,a,b,is_t) in enumerate(local):
  p=C+f"{fn}_{idx}.png"
  card(p,title,sub,col,115,is_t)
  cmd += ["-loop","1","-i",p]
  vf += f";[{last}][{j+1}:v]overlay=0:0:enable='gte(t,{a})*lt(t,{b})':shortest=1[v{j+1}]"
  last=f"v{j+1}"
 if s["last"]:
  vf+=f";[{last}]fade=t=out:st={s['dur']-.4:.3f}:d=0.4[vend]";last="vend"
 if idx==0:
  vf+=f";[{last}]fade=t=in:st=0:d=0.25[vin]";last="vin"
 out=C+f"seg_{idx}.mp4"
 cmd += ["-filter_complex",vf,"-map",f"[{last}]","-an","-frames:v",str(s["frames"]),
         "-c:v","libx264","-preset","veryfast","-crf","18","-pix_fmt","yuv420p","-r","30",out]
 run(cmd)

with open(C+"lista.txt","w") as f:
 for idx in range(len(timeline)):
  f.write("file '"+C+f"seg_{idx}.mp4'"+chr(10))
os.makedirs(B+"/clips",exist_ok=True)
final=B+"/clips/"+CFG["salida"]
run(["ffmpeg","-y","-v","error","-f","concat","-safe","0","-i",C+"lista.txt","-i",C+"mezcla.wav",
 "-map","0:v:0","-map","1:a:0","-vf","ass=filename="+assp,
 "-af","loudnorm=I=-15:TP=-1.5:LRA=11,aresample=48000",
 "-c:v","libx264","-preset","medium","-crf","21","-maxrate","6000k","-bufsize","12000k",
 "-pix_fmt","yuv420p","-r","30","-c:a","aac","-b:a","192k","-ac","2",
 "-t",str(total),"-movflags","+faststart",final])
json.dump(dict(total=total,scenes=[dict(key=s["key"],file=s["file"],start=s["start"],dur=s["dur"],
 lines=[dict(rol=l["rol"],texto=l["texto"],at=l["at"],dur=len(l["a"])/SR) for l in s["lines"]]) for s in timeline]),
 open(C+"timeline.json","w"),ensure_ascii=False,indent=2)
print(final)
