#!/usr/bin/env python3
"""Batch generator for Tala Cafe Menu Book images on Google Colab (T4 FP16 2-stage)."""
import gc
import io
import json
import os
import pathlib
import time
import urllib.error
import urllib.request

import torch
from diffusers import Flux2KleinPipeline
from PIL import Image, ImageDraw, ImageStat

REPO = "h776117073-eng/AI-Creative-Studio"
RELEASE_TAG = "tala-book-v1"
MODEL_ID = "black-forest-labs/FLUX.2-klein-4b"
MAX_RUNTIME_SEC = int(os.environ.get("MAX_RUNTIME_SEC", "6400"))

ROOT = pathlib.Path(__file__).resolve().parent
PROMPTS_PATH = ROOT / "tala_menu_compact.json"
OUT_DIR = pathlib.Path("/tmp/tala_book_out")
OUT_DIR.mkdir(parents=True, exist_ok=True)

ANGLES = [
    "three-quarter close-up composition",
    "45-degree editorial overhead-angled composition",
    "eye-level hero cafe composition",
]


def build_prompt(it):
    ang = ANGLES[(it["num"] - 1) % len(ANGLES)]
    is_drink = it["group"] == "02_المشروبات"
    surface = "sophisticated dark espresso-brown walnut cafe table" if is_drink else "sophisticated dark espresso-brown walnut cafe setting"
    accent = "a single subtle antique-gold coaster accent" if is_drink else "a single subtle antique-gold fork accent"
    return (
        f"Premium luxury commercial food photography of {it['desc']}, "
        f"{surface}, {accent}, professional soft directional studio lighting, "
        f"natural realistic textures, appetizing authentic appearance, refined editorial restaurant photography, "
        f"{ang}, sharp detailed subject, shallow depth of field, clean negative space, "
        f"no people, no text, no typography, no logos, no watermark, no artificial plastic appearance."
    )


def gh_request(url, method="GET", data=None, content_type="application/json"):
    token = os.environ["GH_TOKEN"]
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "colab-tala-book",
    }
    if content_type and data is not None:
        headers["Content-Type"] = content_type
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_or_create_release():
    try:
        return gh_request(f"https://api.github.com/repos/{REPO}/releases/tags/{RELEASE_TAG}")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        payload = json.dumps({
            "tag_name": RELEASE_TAG,
            "name": "Tala Book Images v1",
            "body": "Colab FLUX.2-klein-4b generated images for Tala Cafe menu book",
            "draft": False,
            "prerelease": True,
        }).encode("utf-8")
        return gh_request(f"https://api.github.com/repos/{REPO}/releases", method="POST", data=payload)


def list_release_assets(release_id):
    assets = {}
    page = 1
    while True:
        batch = gh_request(f"https://api.github.com/repos/{REPO}/releases/{release_id}/assets?per_page=100&page={page}")
        if not batch:
            break
        for a in batch:
            assets[a["name"]] = a
        if len(batch) < 100:
            break
        page += 1
    return assets


def upload_release_asset(upload_url_tmpl, name, file_bytes, content_type="image/png", existing_assets=None):
    if existing_assets and name in existing_assets:
        asset_id = existing_assets[name]["id"]
        token = os.environ["GH_TOKEN"]
        req = urllib.request.Request(
            f"https://api.github.com/repos/{REPO}/releases/assets/{asset_id}",
            headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json", "User-Agent": "colab-tala-book"},
            method="DELETE",
        )
        urllib.request.urlopen(req, timeout=60).read()
    upload_url = upload_url_tmpl.split("{")[0] + f"?name={name}"
    return gh_request(upload_url, method="POST", data=file_bytes, content_type=content_type)


def main():
    t_start = time.monotonic()
    items = json.loads(urllib.request.urlopen("https://raw.githubusercontent.com/h776117073-eng/AI-Creative-Studio/tala-book-images/tala_book/tala_menu_compact.json", timeout=60).read().decode("utf-8"))
    for it in items:
        it["prompt"] = build_prompt(it)
    print(f"Loaded {len(items)} menu items.", flush=True)

    rel = get_or_create_release()
    rel_id = rel["id"]
    upload_tmpl = rel["upload_url"]
    existing = list_release_assets(rel_id)
    print(f"Release {RELEASE_TAG} id={rel_id}, existing assets={len(existing)}", flush=True)

    metrics = {}
    if "tala_book_metrics.json" in existing:
        try:
            url = existing["tala_book_metrics.json"]["browser_download_url"]
            metrics = json.loads(urllib.request.urlopen(url, timeout=60).read().decode("utf-8"))
        except Exception as exc:
            print(f"Warning: could not load existing metrics: {exc}", flush=True)

    pending = [it for it in items if f"item_{it['num']:03d}.png" not in existing]
    print(f"Pending items to generate: {len(pending)} / {len(items)}", flush=True)
    if not pending:
        print("All 118 items already exist in release!", flush=True)
        return

    # Stage 1: Encode all pending prompts on GPU
    t1 = time.monotonic()
    pipe_txt = Flux2KleinPipeline.from_pretrained(MODEL_ID, transformer=None, vae=None, dtype=torch.float16).to("cuda")
    embeds = {}
    with torch.no_grad():
        for it in pending:
            pe, _ = pipe_txt.encode_prompt(prompt=it["prompt"], device="cuda")
            embeds[it["num"]] = pe.cpu()
    del pipe_txt
    gc.collect()
    torch.cuda.empty_cache()
    print(f"STAGE1_ENCODED={len(embeds)} in {time.monotonic() - t1:.2f}s", flush=True)

    # Stage 2: Load Transformer + VAE once and generate with per-image checkpointing
    t2 = time.monotonic()
    pipe_img = Flux2KleinPipeline.from_pretrained(MODEL_ID, text_encoder=None, tokenizer=None, dtype=torch.float16).to("cuda")
    print(f"STAGE2_LOADED in {time.monotonic() - t2:.2f}s", flush=True)

    thumb_paths = []
    for idx, it in enumerate(pending, 1):
        if time.monotonic() - t_start > MAX_RUNTIME_SEC:
            print(f"Approaching MAX_RUNTIME_SEC={MAX_RUNTIME_SEC}s, stopping cleanly at {idx-1}/{len(pending)}.", flush=True)
            break

        num = it["num"]
        asset_name = f"item_{num:03d}.png"
        out_path = OUT_DIR / asset_name
        seed = 2000 + num

        torch.cuda.reset_peak_memory_stats()
        tg = time.monotonic()
        with torch.no_grad():
            img = pipe_img(
                prompt_embeds=embeds[num].to("cuda"),
                height=1024,
                width=1024,
                guidance_scale=1.0,
                num_inference_steps=4,
                generator=torch.Generator(device="cuda").manual_seed(seed),
            ).images[0]
        gen_sec = time.monotonic() - tg
        peak_vram_mb = torch.cuda.max_memory_allocated() / (1024**2)

        img.save(out_path, format="PNG")
        file_bytes = out_path.read_bytes()
        with Image.open(out_path) as chk:
            chk.verify()
        with Image.open(out_path) as chk2:
            w, h = chk2.size
            st = ImageStat.Stat(chk2.convert("RGB"))
            mean_std = sum(st.stddev) / 3.0

        if w < 1024 or h < 1024 or mean_std < 8.0 or len(file_bytes) < 50000:
            print(f"WARN {asset_name}: integrity check failed (size={w}x{h}, std={mean_std:.1f}, bytes={len(file_bytes)})", flush=True)
            continue

        up = upload_release_asset(upload_tmpl, asset_name, file_bytes, "image/png", existing)
        dl_url = up.get("browser_download_url", "")
        metrics[str(num)] = {
            "num": num,
            "name": it["name"],
            "category": it["category"],
            "group": it["group"],
            "filename": it["filename"],
            "asset_name": asset_name,
            "release_url": dl_url,
            "width": w,
            "height": h,
            "file_bytes": len(file_bytes),
            "gen_sec": round(gen_sec, 2),
            "peak_vram_mb": round(peak_vram_mb, 1),
            "mean_std": round(mean_std, 2),
            "seed": seed,
            "model": MODEL_ID,
        }
        thumb_paths.append((num, out_path))
        print(f"[{idx}/{len(pending)}] {asset_name} ({it['name']}) gen={gen_sec:.2f}s vram={peak_vram_mb:.0f}MB bytes={len(file_bytes)}", flush=True)

        if idx % 10 == 0 or idx == len(pending):
            m_bytes = json.dumps(metrics, ensure_ascii=False, indent=2).encode("utf-8")
            upload_release_asset(upload_tmpl, "tala_book_metrics.json", m_bytes, "application/json", existing)
            existing = list_release_assets(rel_id)

    m_bytes = json.dumps(metrics, ensure_ascii=False, indent=2).encode("utf-8")
    upload_release_asset(upload_tmpl, "tala_book_metrics.json", m_bytes, "application/json", existing)

    if thumb_paths:
        cols = 10
        rows = (len(thumb_paths) + cols - 1) // cols
        cell = 200
        sheet = Image.new("RGB", (cols * cell, rows * cell), (30, 20, 15))
        draw = ImageDraw.Draw(sheet)
        for i, (num, p) in enumerate(thumb_paths):
            r, c = divmod(i, cols)
            im = Image.open(p).convert("RGB").resize((cell, cell), Image.Resampling.LANCZOS)
            sheet.paste(im, (c * cell, r * cell))
            draw.rectangle([c * cell, r * cell, c * cell + 46, r * cell + 20], fill=(0, 0, 0))
            draw.text((c * cell + 4, r * cell + 4), f"#{num:03d}", fill=(255, 220, 150))
        cs_buf = io.BytesIO()
        sheet.save(cs_buf, format="JPEG", quality=88)
        upload_release_asset(upload_tmpl, "tala_book_contact_sheet.jpg", cs_buf.getvalue(), "image/jpeg", existing)
        print("Uploaded tala_book_contact_sheet.jpg", flush=True)

    print(f"BATCH_DONE total_elapsed={time.monotonic() - t_start:.1f}s generated_total={len(metrics)}", flush=True)


if __name__ == "__main__":
    main()
