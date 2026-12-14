import argparse, json
from pathlib import Path
import cv2
import numpy as np

ap=argparse.ArgumentParser()
ap.add_argument("--video",required=True)
ap.add_argument("--report",required=True)
ap.add_argument("--qa",required=True)
args=ap.parse_args()
p=Path(args.video)
if not p.exists() or p.stat().st_size < 100_000: raise SystemExit("FAIL: missing or suspiciously small video")
cap=cv2.VideoCapture(str(p))
if not cap.isOpened(): raise SystemExit("FAIL: OpenCV cannot decode the video")
fps=float(cap.get(cv2.CAP_PROP_FPS)); frames=int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
width=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); height=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
duration=frames/fps if fps else 0
if not (3.7 <= duration <= 4.3): raise SystemExit(f"FAIL: duration {duration:.3f}s")
if width!=1920 or height!=1080: raise SystemExit(f"FAIL: wrong resolution {width}x{height}")
if abs(fps-24)>0.1: raise SystemExit(f"FAIL: wrong fps {fps}")
if frames<88: raise SystemExit(f"FAIL: too few frames {frames}")
sample_luma=[]
for sec in [0.5,1.5,2.5,3.5]:
    cap.set(cv2.CAP_PROP_POS_MSEC,sec*1000)
    ok,frame=cap.read()
    if not ok: raise SystemExit(f"FAIL: could not decode frame at {sec}s")
    gray=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
    sample_luma.append(float(gray.mean()))
cap.release()
if min(sample_luma)<10: raise SystemExit("FAIL: sampled frames are too dark")
qa=json.loads(Path(args.qa).read_text(encoding="utf-8"))
motion=float(qa.get("motion_mean",0.0))
if qa.get("status") != "PASS": raise SystemExit("FAIL: Colab scene QA did not pass")
if motion<0.01: raise SystemExit(f"FAIL: generated motion too low ({motion:.4f})")
report={"status":"PASS","file":str(p),"bytes":p.stat().st_size,"duration_seconds":duration,"fps":fps,"frames":frames,"width":width,"height":height,"sample_luma":sample_luma,"motion_mean":motion}
Path(args.report).write_text(json.dumps(report,indent=2),encoding="utf-8")
print(json.dumps(report))
