#!/usr/bin/env python3
"""No-cost Google Colab and Vertex AI readiness check for Pip & Pals.
Does not submit a video generation request, create a bucket, or mount Drive.
"""
from __future__ import annotations
import base64, datetime as dt, hashlib, importlib.util, json, os, platform, shutil, subprocess, sys, urllib.error, urllib.request
from pathlib import Path

OWNER = "h776117073-eng"
REPO = "AI-Creative-Studio"
BRANCH = "feat/pip-pals-farmyard-colab-20261129"
OUT = Path("output/pip_pals_preflight.json")

def command(args):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=15)
        return {"available": p.returncode == 0, "summary": (p.stdout or p.stderr).strip()[:700]}
    except Exception as e:
        return {"available": False, "summary": type(e).__name__}

def commit_report(path: Path):
    token = os.environ.get("GH_TOKEN", "").strip()
    if not token:
        return {"saved": False, "reason": "GH_TOKEN not forwarded to remote runtime"}
    payload = {
        "message": "chore(pip-pals): save Colab preflight report",
        "branch": BRANCH,
        "content": base64.b64encode(path.read_bytes()).decode("ascii"),
    }
    url = f"https://api.github.com/repos/{OWNER}/{REPO}/contents/runs/pip-pals/{path.name}"
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="PUT", headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "Content-Type": "application/json",
        "User-Agent": "pip-pals-colab-preflight"
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode())
        return {"saved": True, "commit": data.get("commit", {}).get("sha"), "path": data.get("content", {}).get("path")}
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:500]
        return {"saved": False, "http_status": e.code, "reason": body}
    except Exception as e:
        return {"saved": False, "reason": f"{type(e).__name__}: {e}"}

report = {
    "created_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
    "project": "Pip & Pals Playtime / Farmyard Freeze Dance!",
    "runtime": {
        "platform": platform.platform(), "python": platform.python_version(),
        "cpu_count": os.cpu_count(), "colab_gpu": os.environ.get("COLAB_GPU", "none"),
        "colab_release": os.environ.get("COLAB_RELEASE_TAG", "unknown"),
        "ram_gib": None, "disk_free_gib": None,
        "ffmpeg": shutil.which("ffmpeg"), "nvidia_smi": command(["nvidia-smi"]),
    },
    "packages": {name: importlib.util.find_spec(name) is not None for name in ("google.auth", "google.cloud.storage", "PIL", "cairosvg", "requests")},
    "vertex": {"model": "veo-3.1-generate-001", "region": "us-central1", "auth_ready": False, "project_id": None, "credential_class": None, "error": None},
    "storage": {"bucket_env_configured": bool(os.environ.get("PIP_PALS_GCS_BUCKET")), "bucket_created": False},
    "drive_mounted": False,
    "paid_generation_requests_sent": 0,
}
try:
    import shutil as _sh
    try:
        import psutil
        report["runtime"]["ram_gib"] = round(psutil.virtual_memory().total / 1024**3, 2)
        report["runtime"]["disk_free_gib"] = round(psutil.disk_usage("/").free / 1024**3, 2)
    except Exception:
        pass
    from google.auth import default as google_auth_default
    from google.auth.transport.requests import Request
    creds, project = google_auth_default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
    creds.refresh(Request())
    report["vertex"].update({
        "auth_ready": bool(getattr(creds, "valid", False)),
        "project_id": project or getattr(creds, "project_id", None) or os.environ.get("GOOGLE_CLOUD_PROJECT"),
        "credential_class": type(creds).__name__,
    })
except Exception as e:
    report["vertex"]["error"] = f"{type(e).__name__}: {str(e)[:600]}"

project_id = report["vertex"].get("project_id")
report["vertex"]["generation_ready"] = bool(report["vertex"]["auth_ready"] and project_id)
report["vertex"]["paid_generation_performed"] = False
OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
report["github_persistence"] = commit_report(OUT)
OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))
if not report["github_persistence"].get("saved"):
    print("WARNING: Preflight report remains in the GitHub Actions artifact only.")
    sys.exit(1)
print("PIP_PALS_PREFLIGHT_COMPLETE")
