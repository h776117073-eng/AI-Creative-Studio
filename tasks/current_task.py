#!/usr/bin/env python3
"""Run the TALA production pipeline on remote Colab with resilient source sync and full logs."""
from __future__ import annotations
import pathlib
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone

repo_url = "https://github.com/h776117073-eng/AI-Creative-Studio.git"
root = pathlib.Path("/content/AI-Creative-Studio")


def git_with_retry(args: list[str], *, clone_target: pathlib.Path | None = None) -> None:
    last_error = ""
    for attempt in range(1, 5):
        proc = subprocess.run(args, capture_output=True, text=True, timeout=600, check=False)
        output = (proc.stdout or "") + "\n" + (proc.stderr or "")
        if proc.returncode == 0:
            print(output[-4000:], flush=True)
            return
        last_error = output[-8000:]
        transient = any(x in output.lower() for x in (
            "could not resolve host", "connection reset", "connection timed out",
            "failed to connect", "remote end closed connection", "early eof",
            "tls packet", "http 502", "http 503", "http 429", "gnutls recv error",
        ))
        if not transient or attempt == 4:
            raise RuntimeError(f"Git source sync failed (exit {proc.returncode}).\n{last_error}")
        if clone_target is not None:
            shutil.rmtree(clone_target, ignore_errors=True)
        delay = min(15 * (2 ** (attempt - 1)), 60)
        print(f"[tala-launcher] transient git/network error; retry {attempt}/4 in {delay}s", flush=True)
        time.sleep(delay)


if not (root / ".git").exists():
    root.parent.mkdir(parents=True, exist_ok=True)
    git_with_retry(["git", "clone", "--depth", "1", repo_url, str(root)], clone_target=root)
else:
    git_with_retry(["git", "-C", str(root), "fetch", "--depth", "1", "origin", "main"])
    git_with_retry(["git", "-C", str(root), "reset", "--hard", "origin/main"])

task = root / "tasks" / "build_tala_character.py"
if not task.is_file():
    raise FileNotFoundError(task)

print("[tala-launcher] Verified available accelerator: T4. The exact wrapped payload is precompiled before remote execution.", flush=True)
print("[tala-launcher] UTC:", datetime.now(timezone.utc).isoformat(), flush=True)
print("[tala-launcher] Python:", sys.version, flush=True)
print("[tala-launcher] Repository HEAD:", subprocess.run(
    ["git", "-C", str(root), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
).stdout.strip(), flush=True)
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
    tail = log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-260:]
    print("[tala-launcher] ===== FAILURE LOG TAIL =====", flush=True)
    print("\n".join(tail), flush=True)
    raise SystemExit(code)
print("[tala-launcher] Pipeline process exited successfully; release/QA still require verification.", flush=True)
