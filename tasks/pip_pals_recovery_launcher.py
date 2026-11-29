#!/usr/bin/env python3
"""Recover the committed partial ZIP in isolated Colab, patch the image stage for T4, run v2."""
from pathlib import Path
import urllib.request, base64, struct, zlib, binascii, json, os, re, runpy, py_compile

ROOT = Path.cwd()
BASE = ("https://raw.githubusercontent.com/h776117073-eng/AI-Creative-Studio/"
        "feat/pip-pals-farmyard-colab-20261129/assets/pip_pals_refs/")
print("PIP_PALS_RECOVERY_START", flush=True)

# The first nine legacy ZIP chunks are already committed. Recover complete local
# ZIP members from their local headers, even though the final central directory
# chunk was never uploaded.
parts = []
for i in range(9):
    req = urllib.request.Request(BASE + f"bundle.part{i:02d}.txt",
                                 headers={"User-Agent": "pip-pals-colab"})
    with urllib.request.urlopen(req, timeout=120) as response:
        chunk = response.read().decode("ascii").strip()
    if len(chunk) != 8000:
        raise RuntimeError(f"Legacy ZIP chunk {i:02d} has unexpected length {len(chunk)}")
    parts.append(chunk)
raw = base64.b64decode("".join(parts), validate=True)
print("LEGACY_ZIP_PREFIX_BYTES", len(raw), flush=True)

def recover_local_entries(blob, root):
    pos, recovered, errors = 0, [], []
    while pos + 30 <= len(blob):
        sig = struct.unpack_from("<I", blob, pos)[0]
        if sig != 0x04034B50:
            break
        fields = struct.unpack_from("<IHHHHHIIIHH", blob, pos)
        _, version, flags, method, mtime, mdate, crc, csize, usize, nlen, elen = fields
        name_start = pos + 30
        name_end = name_start + nlen
        data_start = name_end + elen
        if flags & 0x08:
            errors.append("data-descriptor entry: " + str(blob[name_start:name_end]))
            break
        data_end = data_start + csize
        if data_end > len(blob):
            break
        name = blob[name_start:name_end].decode("utf-8" if flags & 0x800 else "cp437")
        comp = blob[data_start:data_end]
        try:
            if method == 0:
                payload = comp
            elif method == 8:
                payload = zlib.decompress(comp, -15)
            else:
                raise RuntimeError(f"unsupported compression method {method}")
            if len(payload) != usize:
                raise RuntimeError(f"size mismatch {len(payload)} != {usize}")
            if (binascii.crc32(payload) & 0xffffffff) != crc:
                raise RuntimeError("CRC mismatch")
            target = (root / name).resolve()
            if root.resolve() not in target.parents:
                raise RuntimeError("unsafe member path")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(payload)
            recovered.append({"name": name, "bytes": len(payload)})
            print("RECOVERED", name, len(payload), flush=True)
        except Exception as exc:
            errors.append(name + ": " + repr(exc))
            break
        pos = data_end
    return recovered, errors, pos

recovered, recovery_errors, offset = recover_local_entries(raw, ROOT)
needed = [
    "tasks/pip_pals_reference_image2video.py",
    "prompts/pip_pals_scenes_v2.json",
    "assets/pip_pals_refs/farmyard_master.jpg",
    "assets/pip_pals_refs/character_board.jpg",
]
missing = [p for p in needed if not (ROOT / p).is_file()]
report = {
    "prefix_bytes": len(raw), "entries_recovered": recovered,
    "errors": recovery_errors, "last_offset": offset, "missing": missing
}
(ROOT / "output/pip_pals_ref_i2v").mkdir(parents=True, exist_ok=True)
(ROOT / "output/pip_pals_ref_i2v/recovery_report.json").write_text(
    json.dumps(report, indent=2), encoding="utf-8")
print("RECOVERY_REPORT", json.dumps(report), flush=True)
if missing:
    raise RuntimeError("The partial ZIP prefix did not contain all required files: " + ", ".join(missing))

# Reuse the original 6-scene brief, but reduce the still-image stage from SDXL
# to SD 1.5 before the T4 is asked to load any weights.
task = ROOT / needed[0]
source = task.read_text(encoding="utf-8")
source = source.replace("StableDiffusionXLPipeline", "StableDiffusionPipeline")
source = source.replace("StableDiffusionXLImg2ImgPipeline", "StableDiffusionImg2ImgPipeline")
source = source.replace("ip-adapter-plus_sdxl_vit-h.bin", "ip-adapter-plus_sd15.bin")
source = source.replace("ip-adapter_sdxl.bin", "ip-adapter-plus_sd15.bin")
source = re.sub(
    r'from_pretrained\((["\'])([^"\']*(?:sdxl|xl-base)[^"\']*)\1',
    'from_pretrained("Lykon/dreamshaper-8"',
    source, count=1, flags=re.IGNORECASE
)
source = source.replace("height=1024", "height=672").replace("width=576", "width=384")
source = source.replace("height: 1024", "height: 672").replace("width: 576", "width: 384")
# LTX 2B uses its official T5 text_encoder component.
source = re.sub(
    r'T5EncoderModel\.from_pretrained\([^\n]+\)',
    'T5EncoderModel.from_pretrained("Lightricks/LTX-Video", subfolder="text_encoder", '
    'torch_dtype=torch.float16, low_cpu_mem_usage=True)',
    source, count=1
)
task.write_text(source, encoding="utf-8")
py_compile.compile(str(task), doraise=True)
print("LOW_MEMORY_SD15_AND_OFFICIAL_LTX_ENCODER_PATCHED", flush=True)
runpy.run_path(str(task), run_name="__main__")
