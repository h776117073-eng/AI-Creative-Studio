#!/usr/bin/env python3
"""Recover the low-VRAM v4 ZIP prefix from GitHub's committed pieces, then run it."""
from pathlib import Path
import urllib.request, base64, struct, zlib, binascii, json, runpy, py_compile, re, os

ROOT = Path.cwd()
BASE = ("https://raw.githubusercontent.com/h776117073-eng/AI-Creative-Studio/"
        "feat/pip-pals-farmyard-colab-20261129/assets/pip_pals_refs/")
print("PIP_PALS_V4_RECOVERY_START", flush=True)

# 30 already committed parts cover the task, scene JSON and both reference images.
pieces = []
for i in range(30):
    req = urllib.request.Request(BASE + f"v4xpart{i:02d}.txt",
                                 headers={"User-Agent": "pip-pals-colab"})
    with urllib.request.urlopen(req, timeout=120) as resp:
        part = resp.read().decode("ascii").strip()
    if len(part) != 2000:
        raise RuntimeError(f"v4 bundle part {i:02d} length {len(part)} != 2000")
    pieces.append(part)
prefix = base64.b64decode("".join(pieces), validate=True)
print("V4_PREFIX_BYTES", len(prefix), flush=True)

def recover_zip_local_headers(data, root):
    pos, found, errors = 0, [], []
    while pos + 30 <= len(data):
        if struct.unpack_from("<I", data, pos)[0] != 0x04034B50:
            break
        vals = struct.unpack_from("<IHHHHHIIIHH", data, pos)
        _, version, flags, method, mtime, mdate, crc, csize, usize, nlen, elen = vals
        n0 = pos + 30
        n1 = n0 + nlen
        d0 = n1 + elen
        if flags & 0x08:
            errors.append("data descriptor blocks local-header recovery")
            break
        d1 = d0 + csize
        if d1 > len(data):
            break
        name = data[n0:n1].decode("utf-8" if flags & 0x800 else "cp437")
        comp = data[d0:d1]
        try:
            payload = comp if method == 0 else zlib.decompress(comp, -15) if method == 8 else None
            if payload is None:
                raise RuntimeError("unsupported ZIP compression " + str(method))
            if len(payload) != usize or (binascii.crc32(payload) & 0xffffffff) != crc:
                raise RuntimeError("size/CRC mismatch")
            target = (root / name).resolve()
            if root.resolve() not in target.parents:
                raise RuntimeError("unsafe member path")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload)
            found.append({"path": name, "bytes": len(payload)})
            print("V4_RECOVERED", name, len(payload), flush=True)
        except Exception as exc:
            errors.append(name + ": " + repr(exc))
            break
        pos = d1
    return found, errors, pos

found, errors, last_offset = recover_zip_local_headers(prefix, ROOT)
all_names = [x["path"] for x in found]
script_rel = next((p for p in all_names if p.endswith("pip_pals_reference_image2video.py")), None)
scene_rel = next((p for p in all_names if p.endswith("pip_pals_scenes_v2.json")), None)
board_rel = next((p for p in all_names if p.endswith("character_board.jpg")), None)
farm_rel = next((p for p in all_names if p.endswith("farmyard_master.jpg")), None)
report = {
    "prefix_bytes": len(prefix), "recovered": found, "errors": errors,
    "last_offset": last_offset, "script": script_rel, "scenes": scene_rel,
    "character_board": board_rel, "farmyard_reference": farm_rel
}
out = ROOT / "output/pip_pals_ref_i2v"
out.mkdir(parents=True, exist_ok=True)
(out / "v4_recovery_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
print("V4_RECOVERY_SUMMARY", json.dumps(report), flush=True)
if not all([script_rel, scene_rel, board_rel, farm_rel]):
    raise RuntimeError("Incomplete v4 ZIP prefix: one or more required files not recovered.")

# The source archive already uses SD 1.5 for the stills. Point T5 at the
# official Lightricks component, keep the six-scene image+text flow, and export 30fps.
task = ROOT / script_rel
source = task.read_text(encoding="utf-8")
old_encoder = 'T5EncoderModel.from_pretrained("PixArt-alpha/PixArt-XL-2-1024-MS", torch_dtype=torch.float16, low_cpu_mem_usage=True)'
new_encoder = 'T5EncoderModel.from_pretrained("Lightricks/LTX-Video", subfolder="text_encoder", torch_dtype=torch.float16, low_cpu_mem_usage=True)'
if old_encoder in source:
    source = source.replace(old_encoder, new_encoder, 1)
elif new_encoder not in source:
    source = re.sub(
        r'T5EncoderModel\.from_pretrained\([^\n]+\)',
        new_encoder, source, count=1
    )
if "fps=24" in source:
    source = source.replace("fps=24", "fps=30")
if "-r 24" in source:
    source = source.replace("-r 24", "-r 30")
task.write_text(source, encoding="utf-8")
py_compile.compile(str(task), doraise=True)
print("V4_PIPELINE_COMPILED_T5_COMPONENT_SET_30FPS", flush=True)
print("HOST_RAM_GB", round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1024**3, 2), flush=True)
runpy.run_path(str(task), run_name="__main__")
