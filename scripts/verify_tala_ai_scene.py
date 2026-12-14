import argparse, json, subprocess, tempfile
from pathlib import Path
import numpy as np
from PIL import Image
ap=argparse.ArgumentParser()
ap.add_argument("--video",required=True)
ap.add_argument("--report",required=True)
ap.add_argument("--qa",required=True)
args=ap.parse_args()
p=Path(args.video)
if not p.exists() or p.stat().st_size < 100_000: raise SystemExit("FAIL: missing or suspiciously small video")
probe=subprocess.run(["ffprobe","-v","error","-show_entries","format=duration:stream=codec_name,width,height,r_frame_rate,nb_frames","-of","json",str(p)],capture_output=True,text=True,check=True)
data=json.loads(probe.stdout)
stream=next(s for s in data.get("streams",[]) if s.get("codec_name")=="h264")
duration=float(data["format"]["duration"])
fps_num,fps_den=map(int,stream["r_frame_rate"].split("/"))
fps=fps_num/fps_den
frames=int(stream.get("nb_frames") or 0)
if not (3.7 <= duration <= 4.3): raise SystemExit(f"FAIL: duration {duration:.3f}s")
if int(stream["width"])!=1920 or int(stream["height"])!=1080: raise SystemExit("FAIL: wrong resolution")
if abs(fps-24)>0.1: raise SystemExit(f"FAIL: wrong fps {fps}")
if frames and frames<88: raise SystemExit(f"FAIL: too few frames {frames}")
samples=[]
with tempfile.TemporaryDirectory() as td:
    for i,t in enumerate([0.5,1.5,2.5,3.5]):
        out=Path(td)/f"f{i}.png"
        subprocess.run(["ffmpeg","-y","-ss",str(t),"-i",str(p),"-frames:v","1",str(out)],capture_output=True,check=True)
        a=np.asarray(Image.open(out).convert("L").resize((128,72)),dtype=np.float32)
        samples.append(float(a.mean()))
if min(samples)<3: raise SystemExit("FAIL: one or more sampled frames are nearly black")
qa=json.loads(Path(args.qa).read_text(encoding="utf-8"))
motion=float(qa.get("motion_mean",0.0))
if motion < 0.02: raise SystemExit(f"FAIL: generated motion too low ({motion:.4f})")
report={"status":"PASS","file":str(p),"bytes":p.stat().st_size,"duration_seconds":duration,"fps":fps,"frames":frames,"width":1920,"height":1080,"sample_luma":samples,"motion_mean":motion}
Path(args.report).write_text(json.dumps(report,indent=2),encoding="utf-8")
print(json.dumps(report))
