import os, sys, subprocess, json, requests, torch, traceback
from pathlib import Path
from PIL import Image

subprocess.run([sys.executable, "-m", "pip", "install", "-q", "diffusers", "transformers", "accelerate", "safetensors", "imageio", "imageio-ffmpeg", "requests"], check=True)
from diffusers import StableVideoDiffusionPipeline
from diffusers.utils import export_to_video

MANIFEST = [{"idx": 0, "id": "16OQ9ZOfzbvCrD62WgSO3etefE65U23X_", "name": "V60"}, {"idx": 1, "id": "1XQVjj8lzrW0Mjc33ezYTXdfKXgJROePp", "name": "آيس تشك كراميل ماكياتو"}, {"idx": 2, "id": "1M0atZJXkx9JWZcUa52Z3k5gVPfO58ic8", "name": "آيس تشك وايت موكا"}, {"idx": 3, "id": "1nWuIR9Cht7jL8nOMQtrrlFJIJS24JDoI", "name": "أصابع دجاج مقرمش"}, {"idx": 4, "id": "1NPKJixZgSVQSxSWckJReaAVIGk6zP5Uv", "name": "أمريكانو"}, {"idx": 5, "id": "1wuaJQ6Ga4U3lcCXuZwFwcckKleqgTaAC", "name": "إسبانيش لاتيه"}, {"idx": 6, "id": "18Ffdxlro0hDbrqnBco27S5gUe_mfjFVf", "name": "اندومي"}, {"idx": 7, "id": "1dy5K0MzL7dm0pER2yCwFgU0O75J7wXva", "name": "برجر تورنيد"}, {"idx": 8, "id": "1Oo1Fn-6T9rWGYZoxpHGUdWDCpaMUsEmG", "name": "برجر دجاج عادي"}, {"idx": 9, "id": "1NrTD_qgJnGPa0PQgERA7eqTGz7bTL807", "name": "برجر شكن"}, {"idx": 10, "id": "1bY_5-Wc7-3hSmRlkGrGeWgFtftAe0WdN", "name": "برجر كلوز"}, {"idx": 11, "id": "1M3p8eQ0M0oKCG4JUiLL08EZy__b00W1b", "name": "برجر لحم"}, {"idx": 12, "id": "1X-M1VVSUm0FeG6B0jVQpnkvTsO0esoen", "name": "بلاك كوفي"}, {"idx": 13, "id": "1xJxtW_pv_1o5LfgrOlDQgMMyO96J-Z-X", "name": "بيتزا باربيكيو صغير"}, {"idx": 14, "id": "1z_eJ4WXpPzJy7L67H-a7C_lgDLEJqYEI", "name": "بيتزا باربيكيو كبير"}, {"idx": 15, "id": "1ZjdIVFOIjP4Rm0bimKZX6-olnNVtez4x", "name": "بيتزا تالا كبير"}, {"idx": 16, "id": "197VKJdd-8rpu4Sn0JqPS4zfkQyPunTdt", "name": "بيتزا ثري تشيز جبن صغير"}, {"idx": 17, "id": "1aorTuFGSh0pL4_2B0tu3PXXaM6gir8Ra", "name": "بيتزا ثري تشيز جبن كبير"}, {"idx": 18, "id": "1ztsMDrJEZD0mS5oel18SGTbq6VqxxPy0", "name": "بيتزا ثري تشيز خضار صغير"}, {"idx": 19, "id": "1kTTRFjIAtmTYEMMTz-EsUsqQgYIxlhuN", "name": "بيتزا ثري تشيز خضار كبير"}, {"idx": 20, "id": "1_yTwAhO8EB58VTkBeDlq2620-FADo-_Z", "name": "بيتزا خضار صغير"}, {"idx": 21, "id": "10GgjJYbUziVbskyBrnfDUlnP3yfWxFuX", "name": "بيتزا خضار كبير"}, {"idx": 22, "id": "169ryfny_R59JZKBNvbO_RFsAHrVxCRC_", "name": "بيتزا دجاج الرانش صغير"}, {"idx": 23, "id": "1EgdfwhbPzXPbpwIvFlxMfpIP6FhZtPEd", "name": "بيتزا دجاج الرانش كبير"}, {"idx": 24, "id": "1fF4ikW68IM_90asdMg_clhflfmwhn56z", "name": "بيتزا دجاج سوبر سوبريم صغير"}, {"idx": 25, "id": "1YdVv7w6t36rb53gpoMPabI-MeMAwZoVb", "name": "بيتزا دجاج سوبر سوبريم كبير"}, {"idx": 26, "id": "13Az_z6Q37ldM6UY6S3d4ghWGy4LP78iV", "name": "بيتزا دجاج مكسيكي صغير"}, {"idx": 27, "id": "1nOvmPojU82mAJyfI8gUeMmLJPUXRxbX6", "name": "بيتزا دجاج مكسيكي كبير"}, {"idx": 28, "id": "1xETkt8c2u5dDu-7ECQtU_4_5syK_AiIY", "name": "بيتزا مارجريتا صغير"}, {"idx": 29, "id": "1zAPKFZlNRj2lGDO7mfpARvMMS4f1wT40", "name": "بيتزا مارجريتا كبير"}, {"idx": 30, "id": "1AJFxEtxZwZssyk-1Q_Ga3Gii_LEAqbuQ", "name": "بيتزا هوت إن سبايسي خضار صغير"}, {"idx": 31, "id": "188LgO_mNSEA76hKjXJF-QNXZGZIMZJ4v", "name": "بيتزا هوت إن سبايسي خضار كبير"}, {"idx": 32, "id": "1NL6rSdMvRCsRtf4ew4pD2J6zobPVz3x3", "name": "بيستاشيو لاتيه"}, {"idx": 33, "id": "1GdZFfreFzOdxwm3gJhZ3--WkNjMb7soi", "name": "توفي"}, {"idx": 34, "id": "1p6q_JCSfE1luPDaIV8TTFi1514wpYOt2", "name": "زنجر مكسيكي تورتيلا"}, {"idx": 35, "id": "1R-1wAWyhvT2yn__qlxst0CgqwV3gfbmG", "name": "زنجر مكسيكي موكا"}, {"idx": 36, "id": "12k98g-5veLcXbf7vYlAOw8yDgcMFdUCK", "name": "سلاش توت أزرق"}, {"idx": 37, "id": "1nAD831xkyxUc37FoJr3kHDaEz-P5iRy_", "name": "سلاش خوخ"}, {"idx": 38, "id": "1euCuNxczqzGWp24SXPPeVdsYGNetAyJs", "name": "سلاش فراولة"}, {"idx": 39, "id": "1-U7DB2WpiSLpHf-45rZspOUUZEURx058", "name": "سلاش كيوي"}, {"idx": 40, "id": "13NFqdGn5ZVTVcu006NcSNRv5vFTsTFBp", "name": "سلطة الريسو"}, {"idx": 41, "id": "1yQdshbc4XKwDwCeqBT2n__PANCUYvl9h", "name": "شاي بالحليب"}, {"idx": 42, "id": "18qTyaxdGWlVY2XKPET2hv68_okDd5YCv", "name": "شاي خوخ سلاش"}, {"idx": 43, "id": "1EqOwYefsLZ_PEw0Hd4j7BUF-L-ALiS-j", "name": "شاي خوخ طاقة تالا"}, {"idx": 44, "id": "1n2CL5QYR3Sr4sNd93z4U_1gB9lKgsN5O", "name": "شاي خوخ"}, {"idx": 45, "id": "16DECkW4tZvS4t2YufQWRrlY5LcCm8BgL", "name": "شاي عادي"}, {"idx": 46, "id": "16TxWN0k83VQhr_bhB24SHRSlE_F1c9vs", "name": "شبس تالا"}, {"idx": 47, "id": "1yzATXuFhEY7AaUx5mbf4OWtGHnCE72nz", "name": "شبس حلزوني بالجبن"}, {"idx": 48, "id": "1-_nCo73UZquMFv8gishGBfx-nmVOhR4L", "name": "شبس حلزوني"}, {"idx": 49, "id": "1QKTUvYCm9EDd_wyDEpnYoo-yMzS7g1B_", "name": "شبس كرسبي بالجبن"}, {"idx": 50, "id": "1VoecNMwLeJorsEpJbKclbklFD3BC0qc4", "name": "شكن فرايز صغير"}, {"idx": 51, "id": "1QEucotKDbqVSRyEVSvkbFyie9iuIxarJ", "name": "شكن فرايز كبير"}, {"idx": 52, "id": "1-88jz5RevwLvfKCD_oMWFrwZrokJtHf8", "name": "صن شاين تفاح"}, {"idx": 53, "id": "1t5NgXNwyyBAaoeTWTsnPvC4AvZl2gS6b", "name": "صن شاين توت أزرق"}, {"idx": 54, "id": "1yOlzr0ZUPcxuJsE9yg-7ma4H0x6oVmgT", "name": "صن شاين خوخ"}, {"idx": 55, "id": "1lJ73qMvQg0RpNWb8DbumF5dE7oY8lsJW", "name": "صن شاين غازي"}, {"idx": 56, "id": "18IDPUsbzwTSe7Rgl8eWZs9g4f5VbnDFc", "name": "صن شاين فراولة"}, {"idx": 57, "id": "1iZlzgvoXQjrOYzIA56jdYcQkdwfX-lCh", "name": "صوص اسباني"}, {"idx": 58, "id": "1QnA6iU7NKgTL_Ity3W4cmhM-oHJuZPSx", "name": "صوص الثوم"}, {"idx": 59, "id": "15xp4C9ifKv1GmRPypQ3_OpaRMfFtC1se", "name": "صوص تالا"}, {"idx": 60, "id": "1SWfpRSGvtAHQrtf4mFuWHK6aCuVQiuPQ", "name": "صوص جبن كريمي"}, {"idx": 61, "id": "1xOyn9bgSiyrdtuPjpbxnTNs1ML5mXEww", "name": "صوص مايونيز"}, {"idx": 62, "id": "1-XBh_2ZREFtelHrtpo5xkzcLEz9qUAFG", "name": "عصير فراولة بالحليب"}, {"idx": 63, "id": "1TJWqzI-VjS3HKzD72FQ5uTVVxjh32o0O", "name": "عصير مانجو بالحليب"}, {"idx": 64, "id": "1spVkdm0QGTBX-R5XYY4iwsQ2_6OfocPH", "name": "فاهيتا مكسيكي"}, {"idx": 65, "id": "1TJHo_lc7Dq67f7TpvH40mrFIstw4rCWw", "name": "فاهيتا موكا"}, {"idx": 66, "id": "1a3GqFEQRNh0kd0Q3GNG9yipmvGXuOqcH", "name": "فرابتشينو تالا سيجنتشر"}, {"idx": 67, "id": "135StS-Zj8Ssn5obuWhPXaOC6GAfi002U", "name": "فرابتشينو توفي"}, {"idx": 68, "id": "18NNbNMLAqRoFeHW2PHNFJvUuTYOV7iMF", "name": "فرابتشينو شوكولاتة"}, {"idx": 69, "id": "1mCZ8ycU2v9TKYchASh08EJh4eKF0Himp", "name": "فرابتشينو عادي"}, {"idx": 70, "id": "1DYT4Ebl01dYWrLQK6t1CyHChK6Yn88q1", "name": "فرابتشينو فانيليا"}, {"idx": 71, "id": "1lZCylfHa5O7H9N5zmq0nHodCZBxKypU9", "name": "فرابتشينو كراميل"}, {"idx": 72, "id": "12SWg8XcmBnbsi8JtTW_ao2zQ_wihKQ8a", "name": "فرابتشينو نوتيلا"}, {"idx": 73, "id": "1S6shYLrQFZd8OF8rwrN8_ODkRz7B_W54", "name": "فطائر تالا مع الجبن"}, {"idx": 74, "id": "1WnOZb6StdW7QqQ6rbfjpEV012RqhGwAC", "name": "فطائر خضار عادي"}, {"idx": 75, "id": "1Fl42wndOT80nKp3EuqWzR0L7_n3CMQcS", "name": "فطائر دجاج مع الجبن والخضار"}, {"idx": 76, "id": "1R2uxWe5e32s1gd7NHKpGsdpotHJ8U85H", "name": "كابتشينو بالحليب"}, {"idx": 77, "id": "1DjwDUQjsDPCC4zs0ntIHXMwP9YpzYZX5", "name": "كابتشينو تالا"}, {"idx": 78, "id": "1LFhVwU9VWyLfgedZGh8xyAiL78vjnAoQ", "name": "كابتشينو ساخن توفي"}, {"idx": 79, "id": "1PelNGrAY92XlLaTGOMlmYW0LCm4iO-sP", "name": "كابتشينو ساخن كراميل"}, {"idx": 80, "id": "1fDYCIS1I6bUznQxXWchs2fYXp83AhKox", "name": "كابتشينو عادي"}, {"idx": 81, "id": "10oQwbRWelEnsK_dQRD2K54kCrVMkwMK-", "name": "كاراباو شراب طاقة"}, {"idx": 82, "id": "1OmZEYFmkOknKDZ2BdAmOW_ydscVNDcFW", "name": "كراميل"}, {"idx": 83, "id": "1ECsTEBdsDlxowd-vV13Swjh63qA7cefx", "name": "كرسبي بطاطس"}, {"idx": 84, "id": "1__iiLcQnRkzhePk2hInJuo0VPsyNQ_V8", "name": "كرسبي رول دجاج"}, {"idx": 85, "id": "11q--j-qLYFkusNNCfy840KaIfzVZ0Oe5", "name": "كرسبي سترپس"}, {"idx": 86, "id": "1sCfzeQ2mM0A-6qyD-AanpY7sgAJ6UIVT", "name": "كرسبي ميني دجاج"}, {"idx": 87, "id": "1kqKp5UIWaOwZlIz0GMOALEo8IB8q2S-F", "name": "كريب أصابع دجاج"}, {"idx": 88, "id": "1WXMf821MECclkQpxps7uOWhKXYlV-hBC", "name": "كريزي برجر"}, {"idx": 89, "id": "1cA66rwZJ0Ps0BihBj_mL3ACifPt3xq-5", "name": "كندر بيانو"}, {"idx": 90, "id": "1_3nDgKvsUvKRyWKKWq34NWf9DylrgNuq", "name": "كود رد"}, {"idx": 91, "id": "109hRcbDCaGxYOaYs628lKIm0qJJ89EyW", "name": "لاتيه أوريو"}, {"idx": 92, "id": "1oKjyk5hoOVEjbqQ0wXKN8eWwSPW3FQpa", "name": "لاتيه بندق"}, {"idx": 93, "id": "1qJbQQxkcScCgbi0ydeDxP53MRuJ9Gjbn", "name": "لاتيه توفي"}, {"idx": 94, "id": "1kCaob0BjyQB16GzXudM1hs11qMs-dVHH", "name": "لاتيه عادي"}, {"idx": 95, "id": "19YlgYgUzz9ic4Hlk2r2NCArzKgXjAtkD", "name": "لاتيه فانيليا"}, {"idx": 96, "id": "1w1svpPKVghVjn_2VR1hNNZibcbbZX8Eo", "name": "لاتيه كراميل"}, {"idx": 97, "id": "1EK3lpTp9FKUGT0nb_1XNM0TkmX-qVEYv", "name": "لاتيه لوتس"}, {"idx": 98, "id": "11eu3-NHNKzWWJEdTKm1CwQZeOvbOFESw", "name": "لاتيه نوتيلا"}, {"idx": 99, "id": "1LVwBcTn-jvNSfm9NeOBp9Oq4WHiV-gYH", "name": "ليفت أب شراب طاقة"}, {"idx": 100, "id": "1IL1zaE4QdcKq9gxz8i2or3G43VATsYho", "name": "ماء"}, {"idx": 101, "id": "1VxDOJS9wcBIjBL-sfaky7zM4iXLyu80P", "name": "مشروب عادي"}, {"idx": 102, "id": "1KEsikgUbpEZRm6BtEKxZpuRxdFK8a-qi", "name": "مشروب فيفا"}, {"idx": 103, "id": "1emclqjXBVZ_JAYbzT5OiYvSM21DU4JnU", "name": "مشروب كركديه"}, {"idx": 104, "id": "1SLmgqjwBKTGd15lh8XS4VYp65Q06NRPg", "name": "مشروب كنزا"}, {"idx": 105, "id": "1a3lFv61PxpLdtb1Co1vpnKH_iXQH_k4l", "name": "ملك شيك عادي"}, {"idx": 106, "id": "1JadykqVHFbOQLIOcmpaOhp1bmG-6iWyY", "name": "ملك شيك فانيليا"}, {"idx": 107, "id": "1b82jzp4Ke1Ho2qqPHKo8MnR_-2fG0T90", "name": "ملك شيك فراولة"}, {"idx": 108, "id": "16s3AbWpTA9UZWRwMY90QjrdNdnOqj8v9", "name": "ملك شيك نوتيلا"}, {"idx": 109, "id": "1WbXgS1ft-LU3ElgulkZxrysTVP_ZeD2u", "name": "موهيتو بلوبيري توت أزرق"}, {"idx": 110, "id": "1NfqAcxyWhKToSrkQwL62k849xXVUFmLj", "name": "موهيتو فراولة"}, {"idx": 111, "id": "1IKKTSjcDEytJosSL_nzoQSQVdGYVbUh3", "name": "نسكافيه بالحليب"}, {"idx": 112, "id": "1vf1Z7WagPoQKpb4KupbVv87Mg-ykZUoe", "name": "نسكافيه توفي"}, {"idx": 113, "id": "1ihrZagPgCXzAOPBhV9EEo8g3-meGEOLM", "name": "نسكافيه كراميل"}, {"idx": 114, "id": "1Ky52rPVy-fVmO_MiLAPiXj5Er7kM0OaM", "name": "نفر شيبس"}, {"idx": 115, "id": "1T-1ll-zS_lch7vRP9XCOXXge-w1PnaWc", "name": "وايت موكا"}, {"idx": 116, "id": "1p-1oeK-n9slVgD7AnpjtwOxg11rThTAE", "name": "وجبة برجر شكن"}]

token = os.environ.get("GH_TOKEN", "")
repo = "h776117073-eng/AI-Creative-Studio"
headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
tag = "tala-videos-all"

r = requests.get(f"https://api.github.com/repos/{repo}/releases/tags/{tag}", headers=headers)
if r.status_code == 200:
    rel = r.json()
else:
    cr = requests.post(f"https://api.github.com/repos/{repo}/releases", headers=headers, json={
        "tag_name": tag,
        "name": "Tala All Styled Videos (Full HD)",
        "prerelease": True
    })
    rel = cr.json()

upload_url = rel["upload_url"].split("{")[0]
existing = {a["name"] for a in rel.get("assets", [])}
print(f"Release ready. Already uploaded: {len(existing)}/{len(MANIFEST)}", flush=True)

pipe = StableVideoDiffusionPipeline.from_pretrained(
    "stabilityai/stable-video-diffusion-img2vid-xt",
    torch_dtype=torch.float16,
    variant="fp16"
)
pipe.enable_model_cpu_offload()

work = Path("tala_vid_work")
work.mkdir(exist_ok=True)

for item in MANIFEST:
    idx = item["idx"]
    fid = item["id"]
    name = item["name"]
    asset_name = f"vid_{idx:03d}.mp4"
    if asset_name in existing:
        continue

    img_path = work / f"in_{idx:03d}.jpg"
    raw_mp4 = work / f"raw_{idx:03d}.mp4"
    hd_mp4 = work / asset_name

    try:
        dl_url = f"https://drive.google.com/uc?id={fid}&export=download"
        resp = requests.get(dl_url, timeout=30)
        resp.raise_for_status()
        img_path.write_bytes(resp.content)

        image = Image.open(img_path).convert("RGB").resize((576, 1024), Image.LANCZOS)
        generator = torch.manual_seed(42 + idx)
        frames = pipe(
            image,
            decode_chunk_size=4,
            generator=generator,
            motion_bucket_id=85,
            noise_aug_strength=0.02,
            num_frames=25,
            num_inference_steps=25,
        ).frames[0]

        export_to_video(frames, str(raw_mp4), fps=8)
        subprocess.run([
            "ffmpeg", "-y", "-i", str(raw_mp4),
            "-vf", "minterpolate=fps=24:mi_mode=blend,scale=1080:1920:flags=lanczos",
            "-c:v", "libx264", "-crf", "17", "-preset", "medium", "-pix_fmt", "yuv420p",
            str(hd_mp4)
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        with open(hd_mp4, "rb") as f:
            ur = requests.post(
                f"{upload_url}?name={asset_name}",
                headers={"Authorization": f"Bearer {token}", "Content-Type": "video/mp4"},
                data=f.read(),
                timeout=60
            )
        if ur.status_code in (200, 201):
            print(f"OK [{idx+1}/{len(MANIFEST)}] {asset_name} ({name})", flush=True)
        else:
            print(f"ERR_UPLOAD [{idx+1}] {ur.status_code} {ur.text[:200]}", flush=True)
    except Exception as e:
        print(f"ERR_ITEM [{idx+1}] {name}: {e}", flush=True)
        traceback.print_exc()
    finally:
        for p in (img_path, raw_mp4, hd_mp4):
            if p.exists():
                p.unlink()

print("ALL_VIDEOS_BATCH_DONE", flush=True)
