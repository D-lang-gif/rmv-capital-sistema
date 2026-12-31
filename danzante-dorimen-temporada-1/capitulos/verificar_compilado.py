import subprocess,json,io,os
from PIL import Image,ImageDraw,ImageFont
import numpy as np
B="/workspace/danzante-dorimen-temporada-1"
os.chdir(B)
F=B+"/clips/10_temporada_1_completa_compilado_vertical.mp4"
tl=json.load(open("capitulos/compilado/timeline.json"))
def frame(f,t):
 raw=subprocess.check_output(["ffmpeg","-v","error","-ss",str(t),"-i",f,"-frames:v","1","-vf","scale=270:480","-f","image2pipe","-vcodec","png","-"])
 return Image.open(io.BytesIO(raw)).convert("RGB")
items=[]
for i,p in enumerate(tl["parts"]):
 off=1.0
 if i==9:off=3.0
 t=p["start"]+off
 a=frame(F,t); b=frame(B+"/"+p["file"],off)
 diff=np.abs(np.asarray(a,float)-np.asarray(b,float)).mean()
 label="Cierre" if i==9 else f"Capítulo {i+1}"
 items.append((a,f"{label} · {int(t//60)}:{t%60:04.1f}"))
 print(label,round(t,2),"diff",round(float(diff),2))
 # middle frame
 if i<9:
  off=p["dur"]*.62;t=p["start"]+off
  a=frame(F,t);items.append((a,f"{label} · {int(t//60)}:{t%60:04.1f}"))
cols=5;rows=(len(items)+cols-1)//cols
sheet=Image.new("RGB",(cols*270,rows*510),(15,10,22))
d=ImageDraw.Draw(sheet)
font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",18)
for j,(im,l) in enumerate(items):
 x=(j%cols)*270;y=(j//cols)*510
 sheet.paste(im,(x,y+30));d.text((x+6,y+5),l,font=font,fill="white")
sheet.save(B+"/previews/compilado_hoja_contacto.jpg",quality=90)
