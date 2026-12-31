from pathlib import Path
p=Path("/workspace/danzante-dorimen-temporada-1/capitulos")
src=(p/"voces_caps.py").read_text().split("async def main():")[0]
exec(src)
async def fix():
 txt="Entonces, Dorimen se convirtió en un enorme jaguar negro y cayó sobre la plaza."
 S["8"]["d"][0][1]=txt
 v=json.load(open("voces_caps.json"))
 v["8"]["d"][0]=await one("8","d",0,"N",txt)
 json.dump(v,open("voces_caps.json","w"),ensure_ascii=False,indent=1)
 json.dump(S,open("lineas_caps.json","w"),ensure_ascii=False,indent=2)
 print(v["8"]["d"][0]["texto"],v["8"]["d"][0]["dur"])
asyncio.run(fix())

# Report minimum duration of each remaining scene after trimming silence.
import runpy, sys
code=Path(p/"montar_cap.py").read_text()
prefix=code.split("timeline=[]; t=0.0")[0]
for cap in ["7","8","9"]:
 sys.argv=["x",str(p/"cfg_cap6.json")]
 g={"__name__":"x"}
 exec(prefix,g)
 vv=json.load(open(p/"voces_caps.json"))[cap]
 total=0
 for i,(k,ls) in enumerate(vv.items()):
  ds=[len(g["trim"](x)[0])/g["SR"] for x in ls]
  tail=.7 if i==len(vv)-1 else .2
  need=(.03 if i==0 else .12)+sum(ds)+.16*(len(ds)-1)+tail
  total+=need
  print(cap,k,round(need,2),end=" | ")
 print("TOTAL",round(total,2))
