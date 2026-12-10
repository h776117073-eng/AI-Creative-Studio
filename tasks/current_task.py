#!/usr/bin/env python3
"""Run the current Tala-specific single-character reconstruction on Colab."""
import pathlib
import subprocess
import sys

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
print("[tala-launcher] Executing latest Tala pipeline:", task, flush=True)
subprocess.run([sys.executable, str(task)], cwd=str(root), check=True)
