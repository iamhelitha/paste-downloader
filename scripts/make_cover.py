"""Render docs/images/cover.png (1280x640) from the app screenshot.

Run scripts/make_screenshots.py first.  Windows only (uses Segoe UI).
"""
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

repo = Path(__file__).resolve().parent.parent
img_dir = repo / "docs" / "images"
W, H = 1280, 640
S = 2  # supersample for smooth edges

BG, BG2 = (24, 24, 37), (30, 30, 46)
FG, SUB = (205, 214, 244), (166, 173, 200)
ACCENT, BLUE, GREEN, RED = (203, 166, 247), (137, 180, 250), (166, 227, 161), (243, 139, 168)
SURFACE = (49, 50, 68)

F = "C:/Windows/Fonts/"
def font(name, size):
    return ImageFont.truetype(F + name, size * S)

im = Image.new("RGB", (W * S, H * S), BG)
d = ImageDraw.Draw(im)

# vertical gradient background
for y in range(H * S):
    t = y / (H * S)
    c = tuple(int(BG[i] + (BG2[i] - BG[i]) * t) for i in range(3))
    d.line([(0, y), (W * S, y)], fill=c)

# soft colour glows
glow = Image.new("RGB", im.size, (0, 0, 0))
gd = ImageDraw.Draw(glow)
gd.ellipse([700 * S, -150 * S, 1400 * S, 500 * S], fill=(70, 50, 110))
gd.ellipse([-250 * S, 380 * S, 450 * S, 900 * S], fill=(30, 60, 100))
glow = glow.filter(ImageFilter.GaussianBlur(160 * S))
im = ImageChops.add(im, glow)
d = ImageDraw.Draw(im)

# ── left: text ──
x0 = 72 * S
d.rounded_rectangle([x0, 150 * S, x0 + 56 * S, 156 * S], 3 * S, fill=ACCENT)
d.text((x0, 172 * S), "Paste", font=font("segoeuib.ttf", 64), fill=FG)
d.text((x0, 244 * S), "Downloader", font=font("segoeuib.ttf", 64), fill=ACCENT)
tag = font("segoeui.ttf", 22)
d.text((x0, 338 * S), "Decrypt a PrivateBin paste and download", font=tag, fill=SUB)
d.text((x0, 368 * S), "every link in it, with one click.", font=tag, fill=SUB)

chips = [("AES-256-GCM", BLUE), ("Resumable", GREEN), ("Speed + ETA", ACCENT), ("Windows .exe", RED)]
cf = font("seguisb.ttf", 16)
cx, cy = x0, 430 * S
for label, col in chips:
    tw = d.textlength(label, font=cf)
    w = tw + 28 * S
    if cx + w > 620 * S:
        cx, cy = x0, cy + 46 * S
    d.rounded_rectangle([cx, cy, cx + w, cy + 34 * S], 17 * S,
                        fill=tuple(int(c * 0.22 + BG[i] * 0.78) for i, c in enumerate(col)),
                        outline=col, width=S)
    d.text((cx + 14 * S, cy + 6 * S), label, font=cf, fill=col)
    cx += w + 10 * S

# ── right: framed screenshot ──
shot = Image.open(img_dir / "screenshot-downloading.png").convert("RGB")
scale = 1.08
sw, sh = int(shot.width * scale * S), int(shot.height * scale * S)
shot = shot.resize((sw, sh), Image.LANCZOS)
bar = 34 * S
fw, fh = sw, sh + bar
fx, fy = W * S - fw - 64 * S, (H * S - fh) // 2 + 6 * S
r = 14 * S

# shadow
sh_layer = Image.new("L", im.size, 0)
ImageDraw.Draw(sh_layer).rounded_rectangle(
    [fx + 10 * S, fy + 24 * S, fx + fw + 10 * S, fy + fh + 24 * S], r, fill=170)
sh_layer = sh_layer.filter(ImageFilter.GaussianBlur(28 * S))
im.paste((5, 5, 12), mask=sh_layer)

frame = Image.new("RGB", (fw, fh), SURFACE)
fd = ImageDraw.Draw(frame)
tf = font("segoeui.ttf", 13)
fd.text((14 * S, 8 * S), "Paste Downloader", font=tf, fill=SUB)
# Windows-style caption buttons: minimise, maximise, close
by = 17 * S
bx = fw - 30 * S
fd.line([bx - 6 * S, by - 6 * S, bx + 6 * S, by + 6 * S], fill=SUB, width=S)
fd.line([bx - 6 * S, by + 6 * S, bx + 6 * S, by - 6 * S], fill=SUB, width=S)
bx -= 46 * S
fd.rectangle([bx - 5 * S, by - 5 * S, bx + 5 * S, by + 5 * S], outline=SUB, width=S)
bx -= 46 * S
fd.line([bx - 6 * S, by, bx + 6 * S, by], fill=SUB, width=S)
frame.paste(shot, (0, bar))
mask = Image.new("L", (fw, fh), 0)
ImageDraw.Draw(mask).rounded_rectangle([0, 0, fw - 1, fh - 1], r, fill=255)
im.paste(frame, (fx, fy), mask)
ImageDraw.Draw(im).rounded_rectangle(
    [fx, fy, fx + fw - 1, fy + fh - 1], r, outline=(88, 91, 112), width=S)

im = im.resize((W, H), Image.LANCZOS)
im.save(img_dir / "cover.png", optimize=True)
print("saved", img_dir / "cover.png")
