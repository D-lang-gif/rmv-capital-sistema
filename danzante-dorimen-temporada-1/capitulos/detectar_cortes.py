import subprocess,numpy as np,sys,json
for p in sys.argv[1:]:
 raw=subprocess.check_output(["ffmpeg","-v","error","-i",p,"-vf","scale=72:128","-f","rawvideo","-pix_fmt","rgb24","-"])
 a=np.frombuffer(raw,np.uint8).reshape(-1,128,72,3).astype(float)
 d=np.abs(a[1:]-a[:-1]).mean(axis=(1,2,3))
 print(p,len(a)/24)
 print([(round((int(i)+1)/24,3),round(float(d[i]),1)) for i in sorted(np.argsort(d)[-8:])])
