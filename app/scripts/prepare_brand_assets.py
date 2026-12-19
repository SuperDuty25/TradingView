"""Prepara recursos web desde los logos originales de DesDiBot.

Los originales viven sin modificar en app/assets/brand/originals/.
Requiere Pillow solo en desarrollo: python scripts/prepare_brand_assets.py
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

APP = Path(__file__).resolve().parent.parent
SOURCE = APP / "assets" / "brand" / "originals"
OUT = APP / "static" / "brand"
ICONS = APP / "static" / "icons"
OUT.mkdir(parents=True, exist_ok=True)
ICONS.mkdir(parents=True, exist_ok=True)


def clean_transparency(image: Image.Image, threshold: int = 4) -> Image.Image:
    rgba = image.convert("RGBA")
    pixels = rgba.load()
    w, h = rgba.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = pixels[x, y]
            if a < threshold:
                pixels[x, y] = (0, 0, 0, 0)
            elif a < 245:
                # Color premultiplicado aproximado para evitar halos al reducir.
                pixels[x, y] = (r, g, b, a)
    return rgba


def alpha_box(image: Image.Image, threshold: int = 14):
    alpha = image.getchannel("A").point(lambda value: 255 if value >= threshold else 0)
    box = alpha.getbbox()
    if box is None:
        raise RuntimeError("La imagen no contiene píxeles visibles.")
    return box


def premultiplied_resize(image: Image.Image, size: tuple[int, int]) -> Image.Image:
    return image.convert("RGBa").resize(size, Image.Resampling.LANCZOS).convert("RGBA")


def prepare_wordmark(theme: str) -> Image.Image:
    source = clean_transparency(Image.open(SOURCE / f"desdibot-wordmark-{theme}.png"))
    box = alpha_box(source)
    src = source.crop(box)
    target_height = 128
    target_width = round(src.width * target_height / src.height)
    result = premultiplied_resize(src, (target_width, target_height))
    result.save(OUT / f"desdibot-wordmark-{theme}.png", optimize=True)
    print("wordmark", theme, "source", source.size, "alpha_box", box, "output", result.size)
    return result


def prepare_monogram(theme: str, size: int = 512) -> Image.Image:
    source = clean_transparency(Image.open(SOURCE / f"desdibot-monogram-{theme}.png"))
    box = alpha_box(source, 24)
    src = source.crop(box)
    side = max(src.width, src.height)
    canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
    canvas.paste(src, ((side - src.width) // 2, (side - src.height) // 2), src)
    result = premultiplied_resize(canvas, (size, size))
    result.save(OUT / f"desdibot-monogram-{theme}.png", optimize=True)
    print("monogram", theme, "source", source.size, "alpha_box", box, "output", result.size)
    return result


def favicon_from(monogram: Image.Image, path: Path, size: int = 64) -> None:
    # El monograma ocupa ~92% del cuadrado; transparente para adaptarse al navegador.
    inner = round(size * 0.92)
    icon = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    mark = premultiplied_resize(monogram, (inner, inner))
    offset = (size - inner) // 2
    icon.alpha_composite(mark, (offset, offset))
    icon.save(path, optimize=True)


def tile_icon(monogram: Image.Image, size: int) -> Image.Image:
    """Icono PWA opaco, con fondo de marca y monograma oscuro (blanco/turquesa)."""
    canvas = Image.new("RGBA", (size, size), "#0a1b17")
    # Degradado vertical sutil dentro de la paleta del logotipo.
    for y in range(size):
        t = y / max(1, size - 1)
        r = round(9 + t * 8); g = round(27 + t * 27); b = round(23 + t * 20)
        ImageDraw.Draw(canvas).line((0, y, size, y), fill=(r, g, b, 255))
    # Brillo radial muy suave en la esquina superior izquierda.
    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for radius in range(int(size * .7), 0, -max(1, size // 80)):
        alpha = round(14 * (1 - radius / (size * .7)))
        if alpha > 0:
            gd.ellipse((-radius // 2, -radius // 2, radius, radius), fill=(60, 207, 180, alpha))
    canvas = Image.alpha_composite(canvas, glow)
    inner = round(size * 0.72)
    mark = premultiplied_resize(monogram, (inner, inner))
    canvas.alpha_composite(mark, ((size - inner) // 2, (size - inner) // 2))
    return canvas.convert("RGB")


if __name__ == "__main__":
    light_word = prepare_wordmark("light")
    dark_word = prepare_wordmark("dark")
    light_mono = prepare_monogram("light")
    dark_mono = prepare_monogram("dark")
    favicon_from(light_mono, OUT / "favicon-light.png")
    favicon_from(dark_mono, OUT / "favicon-dark.png")
    # Favicon ICO de respaldo: fondo oscuro de marca, legible en pestañas claras y oscuras.
    fallback = tile_icon(dark_mono, 256)
    fallback.save(APP / "static" / "favicon.ico", format="ICO", sizes=[(16, 16), (32, 32), (48, 48), (64, 64)])
    for size, name in [(180, "icon-180.png"), (192, "icon-192.png"), (512, "icon-512.png")]:
        tile_icon(dark_mono, size).save(ICONS / name, optimize=True)
    # Hoja de control visual (no se sirve al navegador).
    preview = Image.new("RGB", (1200, 600), "#f1f7f4")
    light_half = Image.new("RGB", (600, 600), "#f5faf8")
    dark_half = Image.new("RGB", (600, 600), "#081712")
    preview.paste(light_half, (0, 0)); preview.paste(dark_half, (600, 0))
    lw = light_word.copy(); lw.thumbnail((520, 150), Image.Resampling.LANCZOS)
    dw = dark_word.copy(); dw.thumbnail((520, 150), Image.Resampling.LANCZOS)
    preview.paste(lw, (40, 45), lw); preview.paste(dw, (640, 45), dw)
    lm = light_mono.resize((160, 160), Image.Resampling.LANCZOS)
    dm = dark_mono.resize((160, 160), Image.Resampling.LANCZOS)
    preview.paste(lm, (70, 230), lm); preview.paste(dm, (870, 230), dm)
    for index, size in enumerate((20, 32, 48)):
        fi_l = Image.open(OUT / "favicon-light.png").resize((size, size), Image.Resampling.LANCZOS)
        fi_d = Image.open(OUT / "favicon-dark.png").resize((size, size), Image.Resampling.LANCZOS)
        preview.paste(fi_l, (320 + index * 65, 450 + (48 - size) // 2), fi_l)
        preview.paste(fi_d, (820 + index * 65, 450 + (48 - size) // 2), fi_d)
    preview.save(APP / "docs" / "brand-preview.png", optimize=True)
    print("brand assets ready in", OUT)
