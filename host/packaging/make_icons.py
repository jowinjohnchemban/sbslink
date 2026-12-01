"""Regenerate the raster logo files from the same geometry as docs/assets/logo.svg.

    pip install pillow
    python packaging/make_icons.py        # from host/

Writes:
  docs/assets/logo.png          512 px, README / social preview
  host/sbslink/assets/icon.png  64 px, GUI window and taskbar icon
  host/packaging/sbslink.ico    16-256 px, Windows executable icon

The mark: a battery pack with its BMS chip inside, and the two SMBus lines
(clock, data) running from connector pads straight to the chip: talking to the
BMS.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

HOST = Path(__file__).resolve().parent.parent
ROOT = HOST.parent

# Palette: each colour means something.
#   emerald = the battery pack (and "SBS"), sky = communication (and "Link"),
#   amber = the BMS chip, deep navy = background.
BG_TOP, BG_BOTTOM = (21, 34, 62), (8, 15, 33)       # #15223E -> #080F21
GREEN = (52, 211, 153)                               # #34D399 emerald-400
SKY = (56, 189, 248)                                 # #38BDF8 sky-400
AMBER = (251, 191, 36)                               # #FBBF24 amber-400
EDGE = (255, 255, 255, 28)                           # faint tile highlight
INK, MUTED, SUBTLE = (241, 245, 249), (203, 213, 225), (148, 163, 184)
CARD_BG = (3, 7, 18)                                 # #030712

# Geometry in a 256 x 256 box (mirrored in logo.svg)
TILE_RADIUS = 56
BODY = (96, 72, 212, 184)          # battery outline, centred on the stroke
BODY_RADIUS, STROKE = 20, 12
TERMINAL = (218, 108, 232, 148)
CHIP = (138, 100, 190, 156)        # BMS IC body
CHIP_PINS_X = (151, 164, 177)      # pins on top and bottom edges
PIN_LEN, PIN_W = 11, 7
TRACES = [  # connector pad -> into the chip's left edge
    # SMBC: drawn as a clock square wave, the cue for "digital communication"
    [(40, 114), (54, 114), (54, 96), (70, 96), (70, 114), (86, 114), (86, 96), (110, 96), (110, 114), (138, 114)],
    # SMBD: data line
    [(40, 142), (138, 142)],
]
TAGLINE = "Talk to any smart battery's BMS"
PAD_R, TRACE_W = 12, 8


def draw(size: int) -> Image.Image:
    s = 8 * size / 256  # supersample, then downscale for smooth edges
    big = round(256 * s)

    grad = Image.new("RGBA", (1, 256))
    for y in range(256):
        t = y / 255
        grad.putpixel((0, y), tuple(round(a + (b - a) * t) for a, b in zip(BG_TOP, BG_BOTTOM)) + (255,))
    grad = grad.resize((big, big))
    mask = Image.new("L", (big, big), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, big - 1, big - 1], radius=round(TILE_RADIUS * s), fill=255)
    img = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    img.paste(grad, (0, 0), mask)
    if size >= 48:  # faint inner edge so the tile separates from dark backgrounds
        edge = Image.new("RGBA", (big, big), (0, 0, 0, 0))
        e = round(1.5 * s)
        ImageDraw.Draw(edge).rounded_rectangle([e, e, big - 1 - e, big - 1 - e], radius=round(TILE_RADIUS * s) - e,
                                               outline=EDGE, width=round(2 * s))
        img = Image.alpha_composite(img, edge)
    d = ImageDraw.Draw(img)

    def p(x, y):
        return round(x * s), round(y * s)

    def dot(x, y, r, color):
        cx, cy = p(x, y)
        rr = round(r * s)
        d.ellipse([cx - rr, cy - rr, cx + rr, cy + rr], fill=color)

    def line(points, width, color):
        d.line([p(*q) for q in points], fill=color, width=round(width * s), joint="curve")
        for q in (points[0], points[-1]):
            dot(*q, width / 2, color)

    # battery body: outer filled rounded rect, inner cut-out
    x0, y0, x1, y1 = BODY
    h = STROKE / 2
    d.rounded_rectangle([*p(x0 - h, y0 - h), *p(x1 + h, y1 + h)], radius=round((BODY_RADIUS + h) * s), fill=GREEN)
    inner = Image.new("L", (big, big), 0)
    ImageDraw.Draw(inner).rounded_rectangle([*p(x0 + h, y0 + h), *p(x1 - h, y1 - h)],
                                            radius=round((BODY_RADIUS - h) * s), fill=255)
    img.paste(grad, (0, 0), inner)
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([*p(*TERMINAL[:2]), *p(*TERMINAL[2:])], radius=round(4 * s), fill=GREEN)

    # BMS chip with pins
    for x in CHIP_PINS_X:
        for y0p, y1p in ((CHIP[1] - PIN_LEN, CHIP[1]), (CHIP[3], CHIP[3] + PIN_LEN)):
            d.rounded_rectangle([*p(x - PIN_W / 2, y0p), *p(x + PIN_W / 2, y1p)], radius=round(2 * s), fill=AMBER)
    d.rounded_rectangle([*p(*CHIP[:2]), *p(*CHIP[2:])], radius=round(7 * s), fill=AMBER)

    # SMBus lines from the connector pads into the chip, crossing the pack wall
    for pts in TRACES:
        line(pts, TRACE_W, SKY)
        dot(*pts[0], PAD_R, SKY)
        dot(*pts[0], PAD_R - 5, BG_BOTTOM)
    return img.resize((size, size), Image.LANCZOS)


def _font(size: int, bold: bool):
    from PIL import ImageFont

    names = (["segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf"] if bold
             else ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"])
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


def social_preview() -> Image.Image:
    """1280x640 card for GitHub's social preview (Settings -> Social preview)."""
    w, h = 1280, 640
    img = Image.new("RGBA", (w, h), CARD_BG + (255,))
    icon = draw(360)
    img.alpha_composite(icon, (110, (h - 360) // 2))
    d = ImageDraw.Draw(img)
    x, y = 530, 268            # title baseline; block is centred on the icon
    big = _font(150, bold=True)
    d.text((x, y), "SBS", font=big, fill=GREEN, anchor="ls")
    d.text((x + d.textlength("SBS", font=big), y), "Link", font=big, fill=SKY, anchor="ls")
    d.text((x + 4, y + 78), TAGLINE, font=_font(46, bold=False), fill=INK, anchor="ls")
    small = _font(34, bold=False)
    d.text((x + 4, y + 142), "Read · diagnose · log · service", font=small, fill=MUTED, anchor="ls")
    d.text((x + 4, y + 190), "PC  →  ESP32  →  SMBus  →  BMS", font=small, fill=SUBTLE, anchor="ls")
    return img.convert("RGB")


def main() -> None:
    social_preview().save(ROOT / "docs" / "assets" / "social-preview.png", optimize=True)
    out_png = ROOT / "docs" / "assets" / "logo.png"
    out_icon = HOST / "sbslink" / "assets" / "icon.png"
    out_ico = HOST / "packaging" / "sbslink.ico"
    for f in (out_png, out_icon):
        f.parent.mkdir(parents=True, exist_ok=True)
    draw(512).save(out_png, optimize=True)
    draw(64).save(out_icon, optimize=True)
    draw(256).save(out_ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    for f in (out_png, out_icon, out_ico):
        print(f.relative_to(ROOT), f.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
