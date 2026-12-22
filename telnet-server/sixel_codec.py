"""Bounded monochrome DEC Sixel for mTCP Telnet and compatible terminals.

mTCP uses BIOS mode 6 (640x200). It supports only the core sixel bytes,
band advance and repeat sequences; no palettes or raster attributes.
"""
import io
from itertools import groupby

from PIL import Image, ImageOps

SIZES = {"tiny": (160, 72), "frame": (320, 144), "full": (320, 144), "huge": (640, 192)}

def raster_pixels(data, w, h, pixel_aspect):
    # Preserve the physical aspect, not the square-pixel raster aspect.
    with Image.open(io.BytesIO(data)) as original:
        rgb = original.convert("RGB")
        aspect = rgb.width / rgb.height * pixel_aspect
        iw = min(w, max(1, round(h * aspect)))
        ih = min(h, max(1, round(iw / aspect)))
        gray = ImageOps.grayscale(rgb.resize((iw, ih), Image.Resampling.LANCZOS))
        # Black background with bright detail on CGA; preserve the
        # contrast of a predominantly light document by inverting it.
        if gray.resize((1, 1)).getpixel((0, 0)) > 160:
            gray = ImageOps.invert(gray)
        mono = gray.convert("1")
        canvas = Image.new("1", (w, h))
        canvas.paste(mono, ((w-iw)//2, (h-ih)//2))
        return canvas

def sixel_pixels(data, size="full"):
    # The CGA 640x200 raster has tall pixels on a 4:3 monitor.
    return raster_pixels(data, *SIZES[size], 2.4)

def sixel_payload(data, size="full"):
    image = sixel_pixels(data, size)
    w, h = image.size
    px = image.load()
    # mTCP initializes its first-band bit mask to zero, then sets it
    # correctly on '-'. Reserve that blank first band. At most 198 lines
    # including the blank band, avoiding mTCP's graphics scrolling.
    out = ["\x1bPq?-"]
    for y in range(0, h, 6):
        band = [chr(63 + sum((1 << bit) for bit in range(6)
                    if y+bit < h and px[x,y+bit])) for x in range(w)]
        for char, run in groupby(band):
            count = sum(1 for _ in run)
            out.append("!" + str(count) + char if count >= 4 else char * count)
        if y+6 < h:
            out.append("-")
    out.append("\x1b\\")
    return "".join(out)


def rle_payload(data, size="full"):
    """1980s CompuServe RLE: ESC GH/GM, alternating black/white
    run counts plus 32, ESC GN. Each run is bounded to 94 pixels."""
    small = size=="tiny"
    w,h=(128,96) if small else (256,192)
    image=raster_pixels(data,w,h,1.2)
    out=["\x1bG"+("M" if small else "H")]
    color=0 # first run must be black; zero-length runs flip the color.
    for value,run in groupby(image.get_flattened_data()):
        n=sum(1 for _ in run)
        if bool(value)!=bool(color):
            out.append(" ")
        while n>94:
            out.extend(("~"," "))
            n-=94
        out.append(chr(32+n))
        color=0 if value else 1
    out.append("\x1bGN")
    return "".join(out)
