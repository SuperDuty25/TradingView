"""Genera los iconos PNG de la PWA (requiere Pillow, solo para desarrollo)."""
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent / "static" / "icons"
ROOT.mkdir(parents=True, exist_ok=True)


def make(size: int) -> Image.Image:
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, s - 1, s - 1), radius=int(s * 0.22), fill="#0b1b19")
    d.rounded_rectangle((int(s * 0.03), int(s * 0.03), int(s * 0.97), int(s * 0.97)), radius=int(s * 0.20), outline="#1d5148", width=max(2, int(s * 0.012)))
    # Tres velas: roja, verde, verde; un pequeño rombo de liquidez arriba.
    for cx, top, body, bottom, color in [
        (0.28, 0.34, 0.30, 0.74, "#fb7185"),
        (0.50, 0.22, 0.42, 0.72, "#34d6ad"),
        (0.72, 0.31, 0.27, 0.64, "#68e4c3"),
    ]:
        x = int(s * cx); wick = max(3, int(s * 0.018))
        d.rounded_rectangle((x - wick // 2, int(s * top), x + wick // 2, int(s * bottom)), radius=wick // 2, fill=color)
        bw = int(s * 0.105)
        d.rounded_rectangle((x - bw // 2, int(s * top) + int(s * 0.06), x + bw // 2, int(s * top) + int(s * body)), radius=int(s * 0.018), fill=color)
    diamond = int(s * 0.045)
    cx, cy = int(s * 0.72), int(s * 0.235)
    d.polygon([(cx, cy - diamond), (cx + diamond, cy), (cx, cy + diamond), (cx - diamond, cy)], fill="#f6d365")
    return img.resize((size, size), Image.Resampling.LANCZOS)


if __name__ == "__main__":
    for n in (180, 192, 512):
        make(n).save(ROOT / f"icon-{n}.png")
    print("icons written", ROOT)

