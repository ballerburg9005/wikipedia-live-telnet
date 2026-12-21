"""Bounded adaptive WebP encoding; exact color for generated flat graphics."""
from io import BytesIO


def encode_webp(image, limit, *, graphics=False):
    """Use lossless WebP when suitable; otherwise fit lossy WebP to the budget.

    At a fixed raster size, generated charts prefer a completely lossless
    encode, even if a lossy one would be slightly smaller. Photos use the
    lossless candidate only when it is at least as compact as the lossy one.
    """
    image = image.convert("RGB")
    def encode(**kwargs):
        out = BytesIO()
        image.save(out, format="WEBP", method=3, **kwargs)
        return out.getvalue()
    exact = encode(lossless=True, quality=75)
    if graphics and len(exact) <= limit:
        return exact
    for quality in (82, 72, 62, 50, 40, 30, 20):
        lossy = encode(quality=quality)
        if len(lossy) <= limit:
            return exact if len(exact) <= len(lossy) else lossy
    return exact if len(exact) <= limit else None
