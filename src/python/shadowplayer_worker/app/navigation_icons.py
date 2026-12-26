"""Vector artwork for the six desktop navigation buttons."""

from PIL import Image, ImageDraw, ImageTk

from shadowplayer_worker.app.desktop_theme import COLORS

# OpenAI-Codex_SourceCode01
PATHS = {
    "home": (
        ((3, 11), (12, 4), (21, 11)),
        ((6, 9), (6, 20), (18, 20), (18, 9)),
        ((10, 20), (10, 15), (14, 15), (14, 20)),
    ),
    "monitor": (
        ((3, 5), (21, 5), (21, 17), (3, 17), (3, 5)),
        ((12, 17), (12, 21)),
        ((8, 21), (16, 21)),
    ),
    "teach": (
        ((6, 16), (15, 7), (18, 10), (9, 19), (6, 19), (6, 16)),
        ((13, 9), (16, 12)),
    ),
    "imitate": (
        ((4, 14), (8, 10), (12, 13), (17, 8)),
        ((7, 18), (11, 14), (15, 17), (20, 12)),
    ),
    "ai_assist": (
        ((4, 5), (20, 5), (20, 16), (11, 16), (6, 20), (6, 16), (4, 16), (4, 5)),
        ((12, 7), (13, 9.5), (16, 10.5), (13, 11.5), (12, 14),
         (11, 11.5), (8, 10.5), (11, 9.5), (12, 7)),
    ),
    "learning_data": (
        ((7, 4), (15, 4), (20, 9), (20, 20), (7, 20), (7, 4)),
        ((15, 4), (15, 9), (20, 9)),
        ((10, 12), (17, 12)),
        ((10, 16), (17, 16)),
    ),
}


def icon_size(scale):
    """Return the square artwork size in screen pixels."""
    return min(80, max(15, round(20 * scale)))


def image_width(size):
    """Include the transparent gap between the artwork and the caption."""
    return size + round(size / 5)


def _draw_mask(page, size):
    # Rasterize the same paths at each size, with rounded joins and end caps.
    supersample = 4
    unit = size * supersample / 24
    radius = round(unit)
    canvas_size = size * supersample
    with Image.new("L", (canvas_size, canvas_size)) as canvas:
        draw = ImageDraw.Draw(canvas)
        for path in PATHS[page]:
            points = [(round(x * unit), round(y * unit)) for x, y in path]
            draw.line(points, fill=255, width=2 * radius)
            for x, y in points:
                draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=255)
        with canvas.resize((size, size), Image.Resampling.LANCZOS) as artwork:
            mask = Image.new("L", (image_width(size), size))
            mask.paste(artwork, (0, 0))
            return mask


def make_navigation_images(master, page, size):
    """Return the normal and disabled images for a native ttk button."""
    images = []
    with _draw_mask(page, size) as mask:
        for state in ("text", "disabled"):
            with Image.new("RGBA", mask.size, COLORS[state]) as raster:
                raster.putalpha(mask)
                images.append(ImageTk.PhotoImage(raster, master=master))
    return tuple(images)
