import subprocess,sys,json
from PIL import Image,ImageDraw,ImageFont
F=sys.argv[1]; out=sys.argv[2]; tl=sys.argv[3] if len(sys.argv)>3 else None
d=float(subprocess.check_output(["ffprobe","-v","error","-show_entries","format=duration","-of","csv=p=0",F]).decode())
times=[0.6,2.6]
if tl:
    T=json.load(open(tl))["scenes"]
    for s in T:
        times.append(s["start"]+min(1.2,s["dur"]/3))
        times.append(s["start"]+s["dur"]*0.7)
else:
    n=int(d//4)
    times+= [4*i+2 for i in range(1,n+1)]
times.append(d-0.8)
times=sorted(set(round(t,1) for t in times if 0<=t<d))
cols=6; rows=(len(times)+cols-1)//cols
c=Image.new("RGB",(270*cols,480*rows),(20,20,20))
font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",20)
for i,t in enumerate(times):
    p=f"/tmp/h_{i}.jpg"
    subprocess.run(["ffmpeg","-y","-v","error","-ss",str(t),"-i",F,"-map","0:v:0","-frames:v","1","-vf","scale=270:480",p],check=True)
    x=(i%cols)*270;y=(i//cols)*480
    c.paste(Image.open(p),(x,y))
    ImageDraw.Draw(c).text((x+6,y+6),f"{t:.1f} s",font=font,fill="white",stroke_width=2,stroke_fill="black")
c.save(out,quality=90)
