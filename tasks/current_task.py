#!/usr/bin/env python3
"""Run the production Tala 3D pipeline on a remote Colab GPU and preserve its full log."""
from __future__ import annotations
import pathlib
import subprocess
import sys
from datetime import datetime, timezone

repo_url = "https://github.com/h776117073-eng/AI-Creative-Studio.git"
root = pathlib.Path("/content/AI-Creative-Studio")
if not (root / ".git").exists():
    root.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "clone", "--depth", "1", repo_url, str(root)], check=True)
else:
    subprocess.run(["git", "-C", str(root), "fetch", "origin", "main"], check=True)
    subprocess.run(["git", "-C", str(root), "reset", "--hard", "origin/main"], check=True)

task = root / "tasks" / "build_tala_character.py"
if not task.is_file():
    raise FileNotFoundError(task)

print("[tala-launcher] UTC:", datetime.now(timezone.utc).isoformat(), flush=True)
print("[tala-launcher] Python:", sys.version, flush=True)
print("[tala-launcher] Script:", task, flush=True)
gpu = subprocess.run(["nvidia-smi"], capture_output=True, text=True, check=False)
print("[tala-launcher] nvidia-smi:", (gpu.stdout or gpu.stderr or "unavailable")[-5000:], flush=True)

log_dir = pathlib.Path("/content/tala_character_work")
log_dir.mkdir(parents=True, exist_ok=True)
log_path = log_dir / "tala_launcher.log"
with log_path.open("w", encoding="utf-8") as stream:
    proc = subprocess.Popen(
        [sys.executable, "-u", str(task)],
        cwd=str(root),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )
    assert proc.stdout is not None
    for line in proc.stdout:
        print(line, end="", flush=True)
        stream.write(line)
        stream.flush()
    code = proc.wait()

print("[tala-launcher] Exit code:", code, flush=True)
print("[tala-launcher] Full task log:", log_path, flush=True)
if code:
    tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-220:]
    print("[tala-launcher] ===== FAILURE LOG TAIL =====", flush=True)
    print("\n".join(tail), flush=True)
    raise SystemExit(code)
print("[tala-launcher] Pipeline process exited successfully; release/QA still require verification.", flush=True)
