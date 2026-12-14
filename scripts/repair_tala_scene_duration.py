import argparse, json, subprocess, hashlib
from pathlib import Path
import cv2
import imageio_ffmpeg

ap=argparse.ArgumentParser()
ap.add_argument('--video', required=True)
ap.add_argument('--report', required=True)
a=ap.parse_args()
p=Path(a.video); tmp=p.with_name(p.stem+'.duration_repaired.mp4')
cap=cv2.VideoCapture(str(p))
fps=float(cap.get(cv2.CAP_PROP_FPS)); frames=int(cap.get(cv2.CAP_PROP_FRAME_COUNT)); cap.release()
duration=frames/fps if fps else 0
if abs(duration-4.0)<=0.04 and frames==96:
    method='already_exact_96_frames'
else:
    ff=imageio_ffmpeg.get_ffmpeg_exe()
    vf='tpad=stop_mode=clone:stop_duration=1.2,trim=duration=4,setpts=PTS-STARTPTS'
    cmd=[ff,'-y','-i',str(p),'-vf',vf,'-an','-c:v','libx264','-preset','veryfast','-crf','18','-pix_fmt','yuv420p','-r','24','-frames:v','96','-t','4','-movflags','+faststart',str(tmp)]
    q=subprocess.run(cmd,capture_output=True,text=True)
    if q.returncode: raise SystemExit('Duration repair failed: '+q.stderr[-3000:])
    chk=cv2.VideoCapture(str(tmp)); nf=int(chk.get(cv2.CAP_PROP_FRAME_COUNT)); fr=float(chk.get(cv2.CAP_PROP_FPS)); chk.release()
    if nf!=96 or abs(nf/fr-4.0)>0.02: raise SystemExit(f'Repaired clip still invalid: frames={nf}, fps={fr}')
    tmp.replace(p); method='clone_pad_final_frame_and_trim'
report={'source_duration_seconds':duration,'target_duration_seconds':4.0,'output_duration_seconds':4.0,'output_frames':96,'fps':24,'method':method,'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
Path(a.report).write_text(json.dumps(report,indent=2),encoding='utf-8')
print(json.dumps(report))
