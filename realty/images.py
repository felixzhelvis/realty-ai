from PIL import Image, ImageEnhance, ImageOps


def _auto_light(image: Image.Image, strength: int) -> Image.Image:
    """Bounded monotonic tone curve: no inpainting, removal, spatial edits or hard clipping."""
    if not strength:
        return image
    sample = image.copy()
    sample.thumbnail((512, 512), Image.Resampling.LANCZOS)
    hist = sample.convert("L").histogram()
    total = sum(hist)

    def percentile(fraction):
        cumulative = 0
        for level, count in enumerate(hist):
            cumulative += count
            if cumulative >= total * fraction:
                return level
        return 255

    middle, low, quartile = percentile(0.5), percentile(0.10), percentile(0.25)
    # A bright window/wall must not make a room's shadows even darker. Detect
    # low quartiles separately; apply a stronger lift there and taper toward highlights.
    dark = 0.45 * max(0, (110 - quartile) / 110) + 0.18 * max(0, (140 - middle) / 140)
    shadows = max(0, (95 - low) / 160)
    gamma = 1 - min(0.42, max(dark, shadows))
    highlight = min(0.045, max(0, (middle - 180) / 60 * 0.045))

    def tone(i):
        x = i / 255
        lift = (x**gamma - x) * (1 - x * x)
        restore = highlight * 4 * x**3 * (1 - x)
        return round(255 * (x + (lift - restore) * strength / 100))

    curve = [tone(i) for i in range(256)]
    # Do not map any non-endpoint to pure black/white.
    curve[1:255] = [max(1, min(254, value)) for value in curve[1:255]]
    return image.point(curve * 3)


import io

from fastapi import HTTPException


def decode(blob):
    try:
        with Image.open(io.BytesIO(blob), formats=["JPEG", "PNG", "WEBP"]) as p:
            if (
                p.width * p.height > 20000000
                or max(p.size) > 8500
                or getattr(p, "is_animated", False)
            ):
                raise ValueError
            mime = Image.MIME[p.format]
            out = ImageOps.exif_transpose(p).convert("RGB")
            out.info.clear()
            return out, mime
    except Exception:
        raise HTTPException(
            422, "Выберите JPG, PNG или WebP до 20 Мп без анимации."
        ) from None


def adjust(blob, params):
    im, _ = decode(blob)
    for key, lo, hi in [
        ("light", 40, 160),
        ("contrast", 40, 160),
        ("temperature", -70, 70),
        ("quality", 30, 98),
        ("width", 300, 4500),
        ("auto", 0, 100),
    ]:
        if type(params.get(key)) != int or not lo <= params[key] <= hi:
            raise HTTPException(422, "Проверьте параметры фотографии")
    im.thumbnail((params["width"], 4500), Image.Resampling.LANCZOS)
    im = _auto_light(im, params["auto"])
    t = params["temperature"] / 350
    im = im.point(
        [round(min(255, v * f)) for f in [1 + t, 1, 1 - t] for v in range(256)]
    )
    im = ImageEnhance.Contrast(
        ImageEnhance.Brightness(im).enhance(params["light"] / 100)
    ).enhance(params["contrast"] / 100)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=params["quality"], optimize=True)
    return buf.getvalue()


def mark_concept(blob):
    from PIL import ImageDraw, ImageFont

    im, _ = decode(blob)
    if min(im.size) < 160:
        raise ValueError
    size = max(12, im.width // 38)
    draw = ImageDraw.Draw(im)
    draw.rectangle((0, im.height - 2 * size, im.width, im.height), fill="#10291f")
    draw.text(
        (size // 2, im.height - size),
        "AI CONCEPT",
        anchor="lm",
        font=ImageFont.load_default(size=size),
        fill="white",
    )
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=94)
    return buf.getvalue()
