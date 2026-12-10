"""Generate crisp 192x192 and 512x512 PNG PWA icons for StudySphere."""
from pathlib import Path
from PIL import Image, ImageDraw


OUT_DIR = Path(__file__).resolve().parent.parent / "static" / "images" / "icons"


def make_icon(size: int, dest: Path) -> None:
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Forest Sage vertical gradient background with rounded corners
    bg = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    bg_draw = ImageDraw.Draw(bg)
    top_rgb = (15, 118, 110)     # #0f766e deep teal-sage
    bot_rgb = (16, 185, 129)     # #10b981 emerald
    for y in range(s):
        t = y / max(1, s - 1)
        r = int(top_rgb[0] + (bot_rgb[0] - top_rgb[0]) * t)
        g = int(top_rgb[1] + (bot_rgb[1] - top_rgb[1]) * t)
        b = int(top_rgb[2] + (bot_rgb[2] - top_rgb[2]) * t)
        bg_draw.line([(0, y), (s, y)], fill=(r, g, b, 255))

    mask = Image.new("L", (s, s), 0)
    mask_draw = ImageDraw.Draw(mask)
    radius = int(s * 0.22)
    mask_draw.rounded_rectangle([0, 0, s - 1, s - 1], radius=radius, fill=255)
    img.paste(bg, (0, 0), mask)

    # Subtle inner glow ring
    draw = ImageDraw.Draw(img)
    pad = int(s * 0.06)
    draw.rounded_rectangle(
        [pad, pad, s - pad, s - pad],
        radius=int(radius * 0.82),
        outline=(255, 255, 255, 55),
        width=max(2, int(s * 0.012)),
    )

    # Warm gold sparkle dot (top-right)
    sx, sy, sr = int(s * 0.77), int(s * 0.23), int(s * 0.065)
    draw.ellipse([sx - sr, sy - sr, sx + sr, sy + sr], fill=(250, 204, 21, 245))

    # White graduation cap silhouette in center
    cx, cy = s // 2, int(s * 0.47)
    cap_top = [
        (cx, int(cy - s * 0.19)),
        (int(cx + s * 0.30), int(cy - s * 0.04)),
        (cx, int(cy + s * 0.11)),
        (int(cx - s * 0.30), int(cy - s * 0.04)),
    ]
    draw.polygon(cap_top, fill=(255, 255, 255, 250))

    # Cap base / crown
    base_left = int(cx - s * 0.18)
    base_right = int(cx + s * 0.18)
    base_top = int(cy + s * 0.04)
    base_bot = int(cy + s * 0.22)
    draw.pieslice(
        [base_left, base_top - int(s * 0.06), base_right, base_bot],
        start=0,
        end=180,
        fill=(236, 253, 245, 235),
    )
    draw.rectangle(
        [base_left, base_top, base_right, int(cy + s * 0.14)],
        fill=(236, 253, 245, 235),
    )

    # Tassel on right
    tx = int(cx + s * 0.25)
    draw.line(
        [(tx, int(cy - s * 0.01)), (tx, int(cy + s * 0.21))],
        fill=(250, 204, 21, 255),
        width=max(3, int(s * 0.024)),
    )
    tr = int(s * 0.032)
    draw.ellipse(
        [tx - tr, int(cy + s * 0.21) - tr, tx + tr, int(cy + s * 0.21) + tr],
        fill=(250, 204, 21, 255),
    )

    final = img.resize((size, size), Image.Resampling.LANCZOS)
    dest.parent.mkdir(parents=True, exist_ok=True)
    final.save(dest, format="PNG", optimize=True)


if __name__ == "__main__":
    make_icon(192, OUT_DIR / "icon-192.png")
    make_icon(512, OUT_DIR / "icon-512.png")
    print("Generated icon-192.png and icon-512.png successfully.")
