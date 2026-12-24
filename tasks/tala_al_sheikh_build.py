#!/usr/bin/env python3
import argparse, base64, colorsys, io, json, math, time, zipfile
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

def despill_and_crop(img_rgba: Image.Image, pad_ratio: float = 0.04, max_side: int = 780):
    arr = np.array(img_rgba.convert('RGBA'), dtype=np.float32)
    alpha = arr[..., 3]
    alpha_clean = np.where(alpha < 10, 0.0, alpha)
    mask = alpha_clean > 20
    if not mask.any():
        return img_rgba, {'coverage': 0.0, 'empty': True}
    ys, xs = np.where(mask)
    y0, y1 = int(ys.min()), int(ys.max()) + 1
    x0, x1 = int(xs.min()), int(xs.max()) + 1
    h_orig, w_orig = arr.shape[:2]
    coverage = float(mask.sum()) / float(h_orig * w_orig)

    solid = (alpha_clean > 235).astype(np.float32)
    if solid.sum() > 50:
        rgb = arr[..., :3]
        solid_rgb = rgb * solid[..., None]
        w_img = Image.fromarray((solid * 255).astype(np.uint8), mode='L').filter(ImageFilter.GaussianBlur(radius=6))
        w_blur = np.array(w_img, dtype=np.float32) / 255.0
        rgb_blurs = []
        for c in range(3):
            ch_img = Image.fromarray(np.clip(solid_rgb[..., c], 0, 255).astype(np.uint8), mode='L').filter(ImageFilter.GaussianBlur(radius=6))
            rgb_blurs.append(np.array(ch_img, dtype=np.float32))
        est_rgb = np.stack(rgb_blurs, axis=-1) / np.maximum(w_blur[..., None], 1e-3)
        edge_zone = (alpha_clean > 10) & (alpha_clean < 240)
        blend = np.clip((240.0 - alpha_clean) / 230.0, 0.0, 0.75)
        for c in range(3):
            arr[..., c] = np.where(edge_zone, arr[..., c] * (1.0 - blend) + est_rgb[..., c] * blend, arr[..., c])

    arr[..., 3] = alpha_clean
    cropped = arr[y0:y1, x0:x1]
    ch, cw = cropped.shape[:2]
    pad = max(6, int(round(max(cw, ch) * pad_ratio)))
    canvas = np.zeros((ch + 2 * pad, cw + 2 * pad, 4), dtype=np.uint8)
    canvas[pad:pad + ch, pad:pad + cw] = np.clip(cropped, 0, 255).astype(np.uint8)
    out = Image.fromarray(canvas, mode='RGBA')
    mw, mh = out.size
    if max(mw, mh) > max_side:
        scale = max_side / float(max(mw, mh))
        out = out.resize((max(1, int(round(mw * scale))), max(1, int(round(mh * scale)))), Image.Resampling.LANCZOS)
    out_arr = np.array(out, dtype=np.float32)
    edge_px = (out_arr[..., 3] > 25) & (out_arr[..., 3] < 220)
    edge_frac = float(edge_px.sum()) / float(max(1, (out_arr[..., 3] > 20).sum()))
    return out, {'coverage': round(coverage, 4), 'edge_frac': round(edge_frac, 4), 'empty': False, 'size': list(out.size)}

def extract_palette(img_rgba: Image.Image):
    small = img_rgba.copy()
    small.thumbnail((140, 140), Image.Resampling.BILINEAR)
    arr = np.array(small, dtype=np.uint8)
    fg = arr[arr[..., 3] > 200][:, :3]
    if len(fg) < 20:
        return {'accent': '#BE823B', 'glow': '#E2A85D', 'bgDeep': '#120705', 'bgMid': '#4D1309', 'swatches': ['#BE823B', '#E2A85D', '#8C4A1C', '#F4D092', '#4D1309']}
    fg_img = Image.fromarray(fg.reshape(1, -1, 3), mode='RGB').quantize(colors=8, method=Image.Quantize.MEDIANCUT)
    pal = fg_img.getpalette() or []
    counts = sorted(fg_img.getcolors() or [], key=lambda x: x[0], reverse=True)
    candidates = []
    for cnt, idx in counts:
        r, g, b = pal[idx*3], pal[idx*3+1], pal[idx*3+2]
        h, s, v = colorsys.rgb_to_hsv(r/255.0, g/255.0, b/255.0)
        score = (cnt / len(fg)) * (0.4 + 1.8 * s) * (0.4 + 0.9 * v)
        candidates.append((score, h, s, v, r, g, b))
    candidates.sort(key=lambda x: x[0], reverse=True)
    def hsv_hex(h, s, v):
        rr, gg, bb = colorsys.hsv_to_rgb(h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))
        return '#%02X%02X%02X' % (int(round(rr*255)), int(round(gg*255)), int(round(bb*255)))
    def rgb_hex(r, g, b):
        return '#%02X%02X%02X' % (int(r), int(g), int(b))
    top = candidates[0]
    h0, s0, v0 = top[1], top[2], top[3]
    if s0 < 0.14:
        accent = hsv_hex(h0, max(0.28, s0 * 1.4), max(0.62, min(0.84, v0)))
        glow = hsv_hex(h0, 0.25, 0.90)
        bg_mid = '#3D1810' if v0 > 0.5 else '#26120D'
        bg_deep = '#110806'
    else:
        accent = hsv_hex(h0, max(0.42, min(0.88, s0 * 1.08)), max(0.60, min(0.88, v0 * 1.05)))
        glow = hsv_hex(h0, max(0.32, min(0.75, s0 * 0.85)), 0.94)
        bg_mid = hsv_hex(h0, max(0.48, min(0.82, s0 * 0.95)), 0.28)
        bg_deep = hsv_hex(h0, max(0.45, min(0.80, s0 * 0.90)), 0.08)
    swatches = [rgb_hex(c[4], c[5], c[6]) for c in candidates[:5]]
    while len(swatches) < 5:
        swatches.append(accent)
    return {'accent': accent, 'glow': glow, 'bgDeep': bg_deep, 'bgMid': bg_mid, 'swatches': swatches}

def run_shard(args):
    from rembg import new_session, remove
    in_dir = Path(args.input_dir)
    out_dir = Path(args.out_dir)
    cut_dir = out_dir / 'cutouts'
    cut_dir.mkdir(parents=True, exist_ok=True)
    with open(in_dir / 'tala_flat_118.json', encoding='utf-8') as f:
        flat = json.load(f)
    my_items = [it for i, it in enumerate(flat) if (i % args.total_shards) == args.shard]
    print(f'[Shard {args.shard}/{args.total_shards}] Processing {len(my_items)} items with model={args.model}', flush=True)
    t0 = time.time()
    session = new_session(args.model)
    print(f'[Shard {args.shard}] Model loaded in {time.time()-t0:.1f}s', flush=True)
    stats = []
    for k, it in enumerate(my_items, 1):
        src = in_dir / 'images' / it['safe_name']
        dst = cut_dir / it['safe_name']
        ts = time.time()
        try:
            raw_bytes = src.read_bytes()
            cut_bytes = remove(
                raw_bytes,
                session=session,
                alpha_matting=True,
                alpha_matting_foreground_threshold=240,
                alpha_matting_background_threshold=12,
                alpha_matting_erode_size=8,
                post_process_mask=True,
            )
            img_rgba = Image.open(io.BytesIO(cut_bytes)).convert('RGBA')
        except Exception as e:
            print(f'  alpha_matting fallback on {it["safe_name"]}: {e}', flush=True)
            img_in = Image.open(src).convert('RGBA')
            img_rgba = remove(img_in, session=session, post_process_mask=True)
        cleaned, metrics = despill_and_crop(img_rgba, pad_ratio=0.04, max_side=780)
        if metrics.get('empty'):
            img_in = Image.open(src).convert('RGBA')
            img_rgba2 = remove(img_in, session=session, post_process_mask=False)
            cleaned, metrics = despill_and_crop(img_rgba2, pad_ratio=0.04, max_side=780)
        cleaned.save(dst, format='WEBP', quality=82, method=4)
        pal = extract_palette(cleaned)
        metrics.update({
            'global_idx': it['global_idx'],
            'safe_name': it['safe_name'],
            'filename': it['filename'],
            'name': it['name'],
            'price': it['price'],
            'section_idx': it['section_idx'],
            'palette': pal,
            'webp_bytes': dst.stat().st_size,
            'elapsed_s': round(time.time() - ts, 2),
        })
        stats.append(metrics)
        print(f'  [{k:02d}/{len(my_items)}] {it["safe_name"]} cov={metrics.get("coverage")} sz={metrics["webp_bytes"]//1024}KB ({metrics["elapsed_s"]}s)', flush=True)
    with open(out_dir / f'shard_{args.shard}_stats.json', 'w', encoding='utf-8') as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)
    print(f'[Shard {args.shard}] DONE in {time.time()-t0:.1f}s!', flush=True)

def make_checker(w, h, sq=14):
    arr = np.zeros((h, w, 3), dtype=np.uint8)
    ys, xs = np.indices((h, w))
    grid = ((xs // sq) + (ys // sq)) % 2
    arr[grid == 0] = (232, 232, 232)
    arr[grid == 1] = (182, 182, 182)
    return Image.fromarray(arr, mode='RGB')

def generate_qa_sheets(items, cut_dir: Path, out_dir: Path):
    cols, rows = 5, 6
    per_sheet = cols * rows
    cell_w, cell_h, pad, header_h = 340, 210, 12, 44
    sheets = []
    for s_idx in range(math.ceil(len(items) / per_sheet)):
        chunk = items[s_idx*per_sheet:(s_idx+1)*per_sheet]
        W = pad + cols * (cell_w + pad)
        H = header_h + pad + rows * (cell_h + pad)
        canvas = Image.new('RGB', (W, H), (22, 16, 14))
        draw = ImageDraw.Draw(canvas)
        draw.text((pad, 12), f'TALA COFFEE - QA Sheet {s_idx+1}/4 (Items {chunk[0]["global_idx"]}..{chunk[-1]["global_idx"]}) | Dark #120806 vs Checkerboard', fill=(240, 200, 140))
        for k, it in enumerate(chunk):
            r, c = divmod(k, cols)
            x0 = pad + c * (cell_w + pad)
            y0 = header_h + pad + r * (cell_h + pad)
            half = (cell_w - 4) // 2
            box_h = cell_h - 24
            cut = Image.open(cut_dir / it['safe_name']).convert('RGBA')
            cut_thumb = cut.copy()
            cut_thumb.thumbnail((half - 8, box_h - 8), Image.Resampling.LANCZOS)
            dx = (half - cut_thumb.width) // 2
            dy = (box_h - cut_thumb.height) // 2
            dark = Image.new('RGB', (half, box_h), (18, 8, 6))
            dark.paste(cut_thumb, (dx, dy), cut_thumb)
            canvas.paste(dark, (x0, y0))
            chk = make_checker(half, box_h, sq=12)
            chk.paste(cut_thumb, (dx, dy), cut_thumb)
            canvas.paste(chk, (x0 + half + 4, y0))
            cov = it.get('coverage', 0.0)
            flag = ' [CHK]' if (cov < 0.08 or cov > 0.90 or it.get('empty')) else ''
            lbl = f'#{it["global_idx"]:03d} cov={cov*100:.0f}%{flag}'
            draw.text((x0 + 4, y0 + box_h + 4), lbl, fill=(255, 110, 90) if flag else (210, 195, 180))
        sp = out_dir / f'QA_Sheet_{s_idx+1}.jpg'
        canvas.save(sp, format='JPEG', quality=88, optimize=True)
        sheets.append(str(sp))
        print(f'Saved {sp.name} ({sp.stat().st_size//1024}KB)', flush=True)
    return sheets

def run_merge(args):
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    cut_dir = Path(args.cut_dir)
    with open(args.meta, encoding='utf-8') as f:
        sections = json.load(f)
    stats_by_idx = {}
    for sp in sorted(Path(args.stats_dir).glob('shard_*_stats.json')):
        for row in json.load(open(sp, encoding='utf-8')):
            stats_by_idx[row['global_idx']] = row
    all_items, embedded_sections, flagged = [], [], []
    g_idx = 0
    for sec in sections:
        new_items = []
        for it in sec['items']:
            g_idx += 1
            safe = f'{g_idx:03d}.webp'
            p = cut_dir / safe
            if not p.exists():
                raise FileNotFoundError(f'Missing cutout: {p}')
            b64 = base64.b64encode(p.read_bytes()).decode('ascii')
            st = stats_by_idx.get(g_idx, {})
            pal = st.get('palette') or extract_palette(Image.open(p).convert('RGBA'))
            new_items.append({'name': it['name'], 'price': it['price'], 'img': f'data:image/webp;base64,{b64}', 'palette': pal})
            meta_row = {'global_idx': g_idx, 'safe_name': safe, 'name': it['name'], 'price': it['price'], 'coverage': st.get('coverage', 0.0), 'edge_frac': st.get('edge_frac', 0.0), 'empty': st.get('empty', False), 'webp_bytes': p.stat().st_size, 'palette': pal}
            all_items.append(meta_row)
            if meta_row['empty'] or meta_row['coverage'] < 0.08 or meta_row['coverage'] > 0.90:
                flagged.append(meta_row)
        embedded_sections.append({'emoji': sec['emoji'], 'title': sec['title'], 'items': new_items})
    sheets = generate_qa_sheets(all_items, cut_dir, out_dir)
    report = {'total_sections': len(embedded_sections), 'total_products': len(all_items), 'flagged_count': len(flagged), 'flagged': [{'idx': x['global_idx'], 'name': x['name'], 'cov': x['coverage']} for x in flagged], 'total_cutout_bytes': sum(x['webp_bytes'] for x in all_items), 'sheets': [Path(s).name for s in sheets]}
    (out_dir / 'qa_report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    tpl = Path(args.template).read_text(encoding='utf-8')
    html = tpl.replace('__SECTIONS_JSON__', json.dumps(embedded_sections, ensure_ascii=False, separators=(',', ':')))
    html_path = out_dir / 'الشيخ.html'
    html_path.write_text(html, encoding='utf-8')
    print(f'BUILT الشيخ.html: {html_path.stat().st_size/1024/1024:.2f} MB | {len(embedded_sections)} sections | {len(all_items)} items | flagged={len(flagged)}', flush=True)
    zpath = out_dir / 'cutouts_118_arabic.zip'
    with zipfile.ZipFile(zpath, 'w', compression=zipfile.ZIP_STORED) as zf:
        for it in all_items:
            zf.write(cut_dir / it['safe_name'], f'{it["name"]}.webp')
    print(f'SAVED {zpath.name}: {zpath.stat().st_size/1024/1024:.2f} MB', flush=True)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--mode', choices=['shard', 'merge'], required=True)
    ap.add_argument('--shard', type=int, default=0)
    ap.add_argument('--total-shards', type=int, default=4)
    ap.add_argument('--model', default='isnet-general-use')
    ap.add_argument('--input-dir', default='in')
    ap.add_argument('--out-dir', default='out')
    ap.add_argument('--cut-dir', default='merged_cutouts')
    ap.add_argument('--stats-dir', default='merged_stats')
    ap.add_argument('--meta', default='in/tala_parsed_sections.json')
    ap.add_argument('--template', default='tasks/tala_al_sheikh_template.html')
    args = ap.parse_args()
    if args.mode == 'shard':
        run_shard(args)
    else:
        run_merge(args)

if __name__ == '__main__':
    main()
