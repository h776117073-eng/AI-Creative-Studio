import argparse, subprocess
from pathlib import Path
import imageio_ffmpeg

ap = argparse.ArgumentParser()
ap.add_argument("--video", required=True)
ap.add_argument("--target-frames", type=int, default=96)
ap.add_argument("--fps", type=int, default=24)
args = ap.parse_args()

video = Path(args.video)
if not video.exists() or video.stat().st_size < 100_000:
    raise SystemExit("Repair refused: input video is missing or too small.")

ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
tmp = video.with_name(video.stem + "_duration_repaired.mp4")
vf = (
    "tpad=stop_mode=clone:stop_duration=2.0,"
    f"fps={args.fps},trim=end_frame={args.target_frames},"
    f"setpts=N/({args.fps}*TB)"
)
cmd = [
    ffmpeg, "-y", "-i", str(video), "-vf", vf,
    "-frames:v", str(args.target_frames), "-an",
    "-c:v", "libx264", "-crf", "17", "-preset", "medium",
    "-pix_fmt", "yuv420p", "-r", str(args.fps), str(tmp)
]
p = subprocess.run(cmd, capture_output=True, text=True)
if p.returncode:
    raise SystemExit("FFmpeg duration repair failed: " + (p.stderr or p.stdout)[-3000:])
if not tmp.exists() or tmp.stat().st_size < 100_000:
    raise SystemExit("Repair output is missing or too small.")
tmp.replace(video)
probe = subprocess.run([ffmpeg, "-hide_banner", "-i", str(video), "-f", "null", "-"], capture_output=True, text=True)
summary = probe.stderr
if f"frame=  {args.target_frames}" not in summary and f"frame= {args.target_frames}" not in summary:
    # FFmpeg's final progress line can use varying whitespace; parse it robustly.
    import re
    matches = re.findall(r"frame=\s*(\d+)", summary)
    if not matches or int(matches[-1]) != args.target_frames:
        raise SystemExit("Repair verification failed: expected exactly " + str(args.target_frames) + " frames. " + summary[-1200:])
print("PASS: repaired", video, "to", args.target_frames, "frames at", args.fps, "fps.")
