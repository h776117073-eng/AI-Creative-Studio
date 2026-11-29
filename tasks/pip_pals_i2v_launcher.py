#!/usr/bin/env python3
"""Bootstrap the versioned reference-first Pip & Pals pipeline into isolated Colab."""
from pathlib import Path
import urllib.request, base64, zipfile, io, runpy

ROOT = Path.cwd()
BASE_URL = (
    "https://raw.githubusercontent.com/h776117073-eng/AI-Creative-Studio/"
    "feat/pip-pals-farmyard-colab-20261129/assets/pip_pals_refs/"
)
print("PIP_PALS_BUNDLE_DOWNLOAD_START", flush=True)
chunks = []
for i in range(7):
    url = BASE_URL + f"bundle.part{i:02d}.txt"
    req = urllib.request.Request(url, headers={"User-Agent": "pip-pals-colab"})
    with urllib.request.urlopen(req, timeout=180) as response:
        piece = response.read().decode("ascii").strip()
    expected = 8000 if i < 6 else 3596
    if len(piece) != expected:
        raise RuntimeError(f"Bundle part {i:02d} length mismatch: {len(piece)} != {expected}")
    chunks.append(piece)
payload = base64.b64decode("".join(chunks), validate=True)
print("PIP_PALS_BUNDLE_BASE64_RECONSTRUCTED", len(payload), flush=True)
with zipfile.ZipFile(io.BytesIO(payload)) as archive:
    for member in archive.infolist():
        target = (ROOT / member.filename).resolve()
        if ROOT.resolve() not in target.parents:
            raise RuntimeError("Unsafe bundle member path: " + member.filename)
    archive.extractall(ROOT)
print("PIP_PALS_BUNDLE_READY", len(payload), flush=True)
runpy.run_path(str(ROOT / "tasks/pip_pals_reference_image2video.py"), run_name="__main__")
