from pathlib import Path
p=Path("/workspace/danzante-dorimen-temporada-1/capitulos/montar_cap.py")
s=p.read_text()
marker=" frames=math.ceil(dur*FPS); dur=frames/FPS"
assert marker in s
new=''' if last and lines and dur-need>0.3:
  extra=dur-need
  # Place the closing "Continuará" near the end of the chapter.
  if len(lines)>1:
   shift0=extra*.45
   for li in range(1,len(lines)-1):
    lines[li]["at"]+=shift0
   lines[-1]["at"]+=extra
  else:
   lines[0]["at"]=0.12
'''
p.write_text(s.replace(marker,new+marker,1))
