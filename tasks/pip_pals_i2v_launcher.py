import urllib.request,base64,zipfile,io,runpy
from pathlib import Path
R=Path.cwd(); U="https://raw.githubusercontent.com/h776117073-eng/AI-Creative-Studio/feat/pip-pals-farmyard-colab-20261129/assets/pip_pals_refs/"
p=[]
for i in range(7):
 q=urllib.request.Request(U+f"bundle.part{i:02d}.txt",headers={"User-Agent":"pip-pals-colab"})
 with urllib.request.urlopen(q,timeout=180) as f: x=f.read().decode("ascii").strip()
 assert len(x)==(8000 if i<6 else 3596); p.append(x)
b=base64.b64decode("".join(p),validate=True)
with zipfile.ZipFile(io.BytesIO(b)) as z:
 for n in z.namelist():
  t=(R/n).resolve(); assert R.resolve() in t.parents
 z.extractall(R)
t=R/"tasks/pip_pals_reference_image2video.py"; x=t.read_text()
a='T5EncoderModel.from_pretrained("PixArt-alpha/PixArt-XL-2-1024-MS", torch_dtype=torch.float16, low_cpu_mem_usage=True)'
c='T5EncoderModel.from_pretrained("Lightricks/LTX-Video", subfolder="text_encoder", torch_dtype=torch.float16, low_cpu_mem_usage=True)'
if a in x: x=x.replace(a,c,1)
assert c in x
compile(x,str(t),"exec"); t.write_text(x)
print("BUNDLE_OK",len(b),"OFFICIAL_TEXT_ENCODER_OK")
runpy.run_path(str(t),run_name="__main__")