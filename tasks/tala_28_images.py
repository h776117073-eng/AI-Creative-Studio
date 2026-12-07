import os, sys, subprocess, json, requests, torch
from pathlib import Path

subprocess.run([sys.executable, "-m", "pip", "install", "-q", "diffusers", "transformers", "accelerate", "safetensors", "requests"], check=True)
from diffusers import AutoPipelineForText2Image

ITEMS = [["كندر بيانو", "tall clear glass of iced chocolate hazelnut wafer cappuccino topped with whipped cream and chocolate drizzle"], ["كراميل", "tall clear glass of iced caramel cappuccino with cold milk foam and golden caramel drizzle"], ["كابتشينو تالا", "tall clear glass of signature iced cappuccino with thick velvety foam and cocoa dusting"], ["كابتشينو عادي", "tall clear glass of classic iced cappuccino with cold foam and espresso swirl"], ["سلاش توت أزرق", "tall clear cup of vibrant icy blue blueberry slushie drink with crushed ice texture"], ["سلاش فراولة", "tall clear cup of vibrant red strawberry slushie drink with crushed ice and fresh strawberry"], ["سلاش خوخ", "tall clear cup of golden-orange peach slushie drink with crushed ice and peach slice"], ["سلاش كيوي", "tall clear cup of vibrant green kiwi slushie drink with crushed ice and fresh kiwi slice"], ["شاي خوخ سلاش", "tall clear cup of frozen peach iced tea slush with crushed ice and mint"], ["عصير فراولة بالحليب", "tall clear glass of creamy pink strawberry milk smoothie with fresh strawberries"], ["عصير مانجو بالحليب", "tall clear glass of creamy golden mango milk smoothie with fresh mango cubes"], ["مشروب كركديه", "tall clear glass of deep ruby-red iced hibiscus karkadeh tea with ice cubes"], ["مشروب عادي", "tall clear glass of refreshing chilled mixed berry fruit drink with ice cubes"], ["شاي خوخ طاقة تالا", "tall clear glass of sparkling peach energy iced tea with ice cubes and peach slice"], ["صن شاين تفاح", "tall clear glass of sparkling green apple sunshine mocktail with ice cubes and green apple slices"], ["صن شاين فراولة", "tall clear glass of sparkling ruby strawberry sunshine mocktail with ice cubes and fresh strawberry"], ["صن شاين غازي", "tall clear glass of vibrant citrus sparkling soda mocktail with lemon slices and ice cubes"], ["صن شاين توت أزرق", "tall clear glass of sparkling deep blue blueberry sunshine mocktail with blueberries and ice"], ["صن شاين خوخ", "tall clear glass of sparkling golden peach sunshine mocktail with peach slices and ice cubes"], ["موهيتو بلوبيري توت أزرق", "tall clear glass of iced blueberry mojito with whole blueberries, fresh mint leaves, and lime"], ["موهيتو فراولة", "tall clear glass of iced strawberry mojito with fresh sliced strawberries, mint leaves, and lime"], ["كود رد", "chilled dark red energy drink glass with ice cubes and glowing red-amber condensation droplets"], ["كاراباو شراب طاقة", "chilled golden-amber energy drink in sleek glass with ice cubes and sparkling bubbles"], ["ليفت أب شراب طاقة", "chilled bright citrus energy drink in clear glass with ice cubes and sparkling bubbles"], ["مشروب كنزا", "chilled sparkling cola drink in clear glass with ice cubes and fizzy bubbles"], ["مشروب فيفا", "chilled sparkling orange citrus soda in clear glass with ice cubes and condensation"], ["ماء", "crystal clear pure mineral water bottle and glass splash with ice-cold condensation droplets"]]

pipe = AutoPipelineForText2Image.from_pretrained(
    "stabilityai/sdxl-turbo",
    torch_dtype=torch.float16,
    variant="fp16"
).to("cuda")

out_dir = Path("tala_28_out")
out_dir.mkdir(exist_ok=True)
files = []

for idx, (name, desc) in enumerate(ITEMS):
    prompt = (
        f"Vertical 9:16 commercial studio beverage photography of {desc}, "
        "suspended and levitating in mid-air at the center of the frame, empty dark space beneath, no table, no surface, "
        "deep pure black studio background with warm amber golden rim glow, subtle mist and glowing golden droplets, "
        "shallow depth of field bokeh, ultra-sharp appetizing textures, no text, no logos, no watermarks"
    )
    img = pipe(
        prompt=prompt,
        num_inference_steps=4,
        guidance_scale=0.0,
        width=576,
        height=1024,
    ).images[0]
    fpath = out_dir / f"item_{idx:02d}.jpg"
    img.save(fpath, quality=95)
    files.append((name, str(fpath)))
    print(f"Generated {idx+1}/{len(ITEMS)}: {name}", flush=True)

token = os.environ.get("GH_TOKEN", "")
repo = "h776117073-eng/AI-Creative-Studio"
headers = {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"}
tag = "tala-styled-28"

# Delete existing release if any
r = requests.get(f"https://api.github.com/repos/{repo}/releases/tags/{tag}", headers=headers)
if r.status_code == 200:
    rid = r.json()["id"]
    requests.delete(f"https://api.github.com/repos/{repo}/releases/{rid}", headers=headers)

cr = requests.post(f"https://api.github.com/repos/{repo}/releases", headers=headers, json={
    "tag_name": tag,
    "name": "Tala Styled Images Batch",
    "prerelease": True
})
rel = cr.json()
upload_url = rel["upload_url"].split("{")[0]

manifest = []
for name, fpath in files:
    fname = Path(fpath).name
    with open(fpath, "rb") as f:
        ur = requests.post(
            f"{upload_url}?name={fname}",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "image/jpeg"},
            data=f.read()
        )
    dl = ur.json().get("browser_download_url")
    manifest.append({"name": name, "url": dl})
    print(f"Uploaded {fname} -> {dl}", flush=True)

print("MANIFEST_JSON:" + json.dumps(manifest, ensure_ascii=False), flush=True)
