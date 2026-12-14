from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
from arabic_reshaper import reshape
from bidi.algorithm import get_display
import sys
out=Path(sys.argv[1])
img=Image.new("RGBA",(1920,1080),(0,0,0,0))
draw=ImageDraw.Draw(img)
candidates=["/usr/share/fonts/truetype/noto/NotoNaskhArabic-Regular.ttf",
 "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"]
font_path=next((p for p in candidates if Path(p).exists()),None)
if not font_path: raise FileNotFoundError("No Arabic-capable font found")
main=get_display(reshape("تزعّلك الحياة وترضيك تالا"))
sub=get_display(reshape("دفء اللحظة"))
font=ImageFont.truetype(font_path,76)
subfont=ImageFont.truetype(font_path,46)
draw.text((960,840),main,font=font,fill=(255,224,170,255),anchor="mm",stroke_width=3,stroke_fill=(67,35,18,220))
draw.text((960,925),sub,font=subfont,fill=(255,247,225,255),anchor="mm",stroke_width=2,stroke_fill=(67,35,18,190))
img.save(out)
print(out)
