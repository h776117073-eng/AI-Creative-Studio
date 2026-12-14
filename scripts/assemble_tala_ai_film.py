import argparse, json, subprocess
from pathlib import Path
import cv2
import imageio_ffmpeg
from PIL import Image, ImageDraw

ap=argparse.ArgumentParser()
ap.add_argument("--scenes",nargs=5,required=True)
ap.add_argument("--audio",required=True)
ap.add_argument("--title-overlay",required=True)
ap.add_argument("--output",required=True)
ap.add_argument("--preview",required=True)
ap.add_argument("--probe",required=True)
args=ap.parse_args()
scenes=[Path(x).resolve() for x in args.scenes]
audio=Path(args.audio).resolve()
title=Path(args.title_overlay).resolve()
out=Path(args.output).resolve()
preview=Path(args.preview).resolve()
probe_path=Path(args.probe).resolve()
for p in scenes+[audio,title]:
    if not p.exists(): raise FileNotFoundError(p)
ffmpeg=imageio_ffmpeg.get_ffmpeg_exe()
silent=out.with_name("tala_ai_silent.mp4")
concat=out.with_name("tala_ai_concat.txt")
concat.write_text("\\n".join("file '"+str(p)+"'" for p in scenes)+"\\n",encoding="utf-8")
cmd=[ffmpeg,"-y","-f","concat","-safe","0","-i",str(concat),"-an","-c:v","libx264","-crf","17","-preset","medium","-pix_fmt","yuv420p",str(silent)]
p=subprocess.run(cmd,capture_output=True,text=True)
if p.returncode: raise RuntimeError("Silent film assembly failed: "+(p.stderr or "")[-5000:])
cmd=[ffmpeg,"-y","-i",str(silent),"-i",str(title),"-i",str(audio),"-filter_complex","[0:v][1:v]overlay=0:0:enable='gte(t,16)'[v]","-map","[v]","-map","2:a","-t","20","-c:v","libx264","-crf","17","-preset","medium","-pix_fmt","yuv420p","-c:a","aac","-b:a","192k","-shortest",str(out)]
p=subprocess.run(cmd,capture_output=True,text=True)
if p.returncode: raise RuntimeError("Final film mux failed: "+(p.stderr or "")[-5000:])
cap=cv2.VideoCapture(str(out))
if not cap.isOpened(): raise RuntimeError("Final film cannot be decoded")
fps=float(cap.get(cv2.CAP_PROP_FPS)); count=int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
w=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)); h=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
duration=count/fps if fps else 0
samples=[]
for sec in [2,6,10,14,18]:
    cap.set(cv2.CAP_PROP_POS_MSEC,sec*1000)
    ok,frame=cap.read()
    if not ok: raise RuntimeError(f"Final preview frame {sec}s could not be decoded")
    rgb=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)
    samples.append((Image.fromarray(rgb).resize((316,178),Image.Resampling.LANCZOS),f"{sec:02d}s"))
cap.release()
sheet=Image.new("RGB",(960,390),(42,28,18)); draw=ImageDraw.Draw(sheet)
for i,(im,label) in enumerate(samples):
    x=(i%3)*320+2; y=(i//3)*195+2
    sheet.paste(im,(x,y)); draw.text((x+6,y+180),label,fill=(255,224,170))
sheet.save(preview,quality=92)
report={"status":"PASS","file":str(out),"bytes":out.stat().st_size,"duration_seconds":duration,"fps":fps,"frames":count,"width":w,"height":h,"audio_source":str(audio),"scene_files":[str(x) for x in scenes]}
probe_path.write_text(json.dumps(report,indent=2),encoding="utf-8")
if not (19.0 <= duration <= 20.5): raise RuntimeError(f"Final film duration out of range: {duration}")
if (w,h)!=(1920,1080) or abs(fps-24)>0.1: raise RuntimeError(f"Final film format invalid: {w}x{h} @ {fps}")
print(json.dumps(report))
