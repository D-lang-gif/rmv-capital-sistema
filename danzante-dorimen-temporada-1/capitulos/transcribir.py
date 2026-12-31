import subprocess,numpy as np,sys
from faster_whisper import WhisperModel
m=WhisperModel("small",device="cpu",compute_type="int8",local_files_only=True)
for F in sys.argv[1:]:
    raw=subprocess.check_output(["ffmpeg","-v","error","-i",F,"-ac","1","-ar","16000","-f","f32le","-"])
    a=np.frombuffer(raw,np.float32)
    segs,_=m.transcribe(a,language="es",beam_size=3)
    print("==",F.split("/")[-1])
    for s in segs:print(f"{s.start:.1f}-{s.end:.1f}: {s.text}")
