import os, io, json, zipfile
import numpy as np
from PIL import Image, ImageFilter, ImageDraw
from rembg import remove, new_session

def despill_and_crop(img_rgba, max_side=780, pad_ratio=0.04):
    arr = np.array(img_rgba, dtype=np.float32)
    alpha = arr[:, :, 3] / 255.0
    rgb = arr[:, :, :3]
    # Gentle edge despill
    fg_mask = (alpha > 0.85).astype(np.uint8) * 255
    fg_img = Image.fromarray(fg_mask, mode="L").filter(ImageFilter.GaussianBlur(radius=3))
    fg_w = (np.array(fg_img, dtype=np.float32) / 255.0)[:, :, None]
    edge = ((alpha > 0.03) & (alpha < 0.85))[:, :, None]
    blurred_rgb = np.array(Image.fromarray(arr[:, :, :3].astype(np.uint8)).filter(ImageFilter.GaussianBlur(radius=4)), dtype=np.float32)
    clean_rgb = np.where(edge, fg_w * rgb + (1.0 - fg_w) * blurred_rgb, rgb)
    out = np.dstack([np.clip(clean_rgb, 0, 255), arr[:, :, 3]]).astype(np.uint8)
    out_img = Image.fromarray(out, mode="RGBA")
    bbox = out_img.split()[3].point(lambda a: 255 if a > 20 else 0).getbbox()
    if bbox:
        cropped = out_img.crop(bbox)
    else:
        return None, 0.0
    cw, ch = cropped.size
    pad = int(max(cw, ch) * pad_ratio) + 4
    canvas = Image.new("RGBA", (cw + 2 * pad, ch + 2 * pad), (0, 0, 0, 0))
    canvas.paste(cropped, (pad, pad))
    if max(canvas.size) > max_side:
        scale = max_side / max(canvas.size)
        canvas = canvas.resize((max(1, int(canvas.width * scale)), max(1, int(canvas.height * scale))), Image.Resampling.LANCZOS)
    ca = np.array(canvas)[:, :, 3]
    cov_in_crop = float((ca > 128).mean())
    return canvas, cov_in_crop

def main():
    os.makedirs("repair_out", exist_ok=True)
    with zipfile.ZipFile("in.zip") as zf:
        zf.extractall("repair_in")
    files = sorted([f for f in os.listdir("repair_in") if f.endswith(".webp")])
    models = ["birefnet-general-lite", "isnet-general-use", "u2net"]
    sessions = {}
    for m in models:
        try:
            sessions[m] = new_session(m)
            print("Loaded model:", m)
        except Exception as e:
            print("Failed to load", m, e)

    report = {}
    # Make a comparison strip for every item across all models
    rows = []
    for fn in files:
        im = Image.open(os.path.join("repair_in", fn)).convert("RGB")
        ow, oh = im.size
        buf = io.BytesIO()
        im.save(buf, format="PNG")
        raw = buf.getvalue()
        report[fn] = {}
        row_imgs = [("orig", im)]
        for m, sess in sessions.items():
            try:
                res = remove(raw, session=sess, alpha_matting=False, post_process_mask=True)
                rgba = Image.open(io.BytesIO(res)).convert("RGBA")
                orig_cov = float((np.array(rgba)[:, :, 3] > 128).mean())
                # Border check (too much background kept?)
                a = np.array(rgba)[:, :, 3] > 128
                border_cov = float(np.concatenate([a[0,:], a[-1,:], a[:,0], a[:,-1]]).mean())
                cut, crop_cov = despill_and_crop(rgba)
                if cut is not None:
                    out_fn = f"{os.path.splitext(fn)[0]}__{m}.webp"
                    cut.save(os.path.join("repair_out", out_fn), format="WEBP", quality=82, method=4)
                    report[fn][m] = {
                        "orig_size": [ow, oh],
                        "cut_size": list(cut.size),
                        "orig_cov": round(orig_cov, 4),
                        "crop_cov": round(crop_cov, 4),
                        "border_cov": round(border_cov, 4),
                        "file": out_fn,
                    }
                    print(f"{fn} | {m}: orig_cov={orig_cov:.3f} crop_cov={crop_cov:.3f} border={border_cov:.3f} size={cut.size}")
                    row_imgs.append((m, cut))
            except Exception as e:
                print(f"ERR {fn} {m}: {e}")
        rows.append((fn, row_imgs))

    # Build comparison grid (rows=files, cols=orig + models)
    cell = 300
    cols = 1 + len(sessions)
    sheet = Image.new("RGB", (cols * cell, len(rows) * cell), (18, 8, 6))
    draw = ImageDraw.Draw(sheet)
    for r_idx, (fn, r_imgs) in enumerate(rows):
        for c_idx, (label, im_obj) in enumerate(r_imgs):
            x0, y0 = c_idx * cell, r_idx * cell
            bg = Image.new("RGB", (cell, cell), (18, 8, 6))
            if im_obj.mode == "RGBA":
                tmp = im_obj.copy()
                tmp.thumbnail((cell - 20, cell - 40), Image.Resampling.LANCZOS)
                bg.paste(tmp, ((cell - tmp.width)//2, (cell - tmp.height)//2 + 12), tmp)
            else:
                tmp = im_obj.copy()
                tmp.thumbnail((cell - 20, cell - 40), Image.Resampling.LANCZOS)
                bg.paste(tmp, ((cell - tmp.width)//2, (cell - tmp.height)//2 + 12))
            sheet.paste(bg, (x0, y0))
            draw.text((x0 + 8, y0 + 6), f"{fn} | {label}", fill=(235, 190, 120))
    sheet.save("repair_out/compare_5.jpg", quality=90)
    with open("repair_out/repair_report.json", "w") as f:
        json.dump(report, f, indent=2)
    print("DONE repair_out!")

if __name__ == "__main__":
    main()
