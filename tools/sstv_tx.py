"""Server-side Robot 36 voice-line signal; no raster reaches the browser.

The Telnet gateway feeds its verified RNET-R36 GIF to the originating
bridge. The bridge converts it to a 24 kHz, signed 16-bit mono waveform,
then sends timed PCM chunks over the simulated telephone voice channel.
No filesystem, microphone, or sound device is needed.
"""
from array import array
import math
import random
import sys

RATE = 24000
SAMPLES = 885840  # 910 ms VIS + 240 x 150 ms scan lines
MODES = {"Robot24": (160,120,200,88,44,4), "Robot36": (320,240,150,88,44,8), "Robot72": (320,240,300,138,69,12)}

def sample_count(mode):
    w,h,line,*_=MODES[mode]
    return round((910+h*line)*RATE/1000)

CHUNK_SAMPLES = RATE // 5  # 200 ms, bounded network jitter buffer


def encode_rgb(rgb, seed=None, noise=.0015, mode="Robot36"):
    """Encode exactly 320x240 RGB bytes, with optional deterministic hiss."""
    width,height,line,lum,chroma,vis=MODES[mode]
    count=sample_count(mode)
    if len(rgb) != width * height * 3:
        raise ValueError("Mismatched SSTV raster dimensions")
    pcm = array("h")
    phase = 0.0
    elapsed = 0.0
    tau = math.tau
    sin = math.sin
    rng = random.Random(seed)
    rand = rng.random

    def tone(hz, ms):
        nonlocal phase, elapsed
        elapsed += ms
        end = min(count, math.floor(elapsed * RATE / 1000 + .5))
        step = tau * hz / RATE
        append = pcm.append
        for _ in range(end - len(pcm)):
            # Apply noise to the transmitted waveform itself, not the image.
            value = .65 * sin(phase) + noise * (2 * rand() - 1) if noise else .65 * sin(phase)
            append(round(value * 32767))
            phase = (phase + step) % tau

    def frequency(value):
        return 1500 + 800 * max(0, min(255, value)) / 255

    tone(1900, 300)
    tone(1200, 10)
    tone(1900, 300)
    tone(1200, 30)
    parity = 0
    for bit in range(7):
        v = (vis >> bit) & 1
        parity ^= v
        tone(1100 if v else 1300, 30)
    tone(1100 if parity else 1300, 30)
    tone(1200, 30)
    for y in range(height):
        tone(1200, 9)
        tone(1500, 3)
        for x in range(width):
            i = (y * width + x) * 3
            r, g, b = rgb[i:i + 3]
            tone(frequency(16 + .257*r + .504*g + .098*b), lum/width)
        def component(red):
            tone(1500 if red else 2300, 4.5)
            tone(1900 if red or mode=="Robot36" else 1500, 1.5)
            for x in range(width//2):
                i = ((y & ~1 if mode=="Robot36" else y) * width + x * 2) * 3
                if mode=="Robot36":
                    j=i+width*3
                    r,g,b=[(rgb[i+k]+rgb[i+3+k]+rgb[j+k]+rgb[j+3+k])/4 for k in range(3)]
                else:
                    r,g,b=[(rgb[i+k]+rgb[i+3+k])/2 for k in range(3)]
                value=128+.439*r-.368*g-.071*b if red else 128-.148*r-.291*g+.439*b
                tone(frequency(value),chroma/(width//2))
        if mode=="Robot36": component(y%2==0)
        else:
            component(True)
            component(False)
    if len(pcm) != count:
        raise ValueError("Unexpected SSTV signal length")
    if sys.byteorder != "little":
        pcm.byteswap()
    return pcm.tobytes()


def encode_frame(raster, mode="Robot36"):
    """Decode only a bounded server-originated GIF, preserve aspect ratio."""
    from io import BytesIO
    from PIL import Image, ImageOps
    if not 4 <= len(raster) <= 48000:
        raise ValueError("Invalid Robot36 raster size")
    with Image.open(BytesIO(raster), formats=["GIF"]) as image:
        if not (1 <= image.width <= 320 and 1 <= image.height <= 240):
            raise ValueError("Invalid Robot36 raster dimensions")
        src = image.convert("RGB")
        # A neutral edge-colored matte avoids black stripes on light diagrams.
        edge = src.resize((2, 2), Image.Resampling.BOX)
        pixels = edge.tobytes()
        color = tuple(round(sum(pixels[k::3]) / 4) for k in range(3))
        frame = ImageOps.pad(src, MODES[mode][:2], Image.Resampling.BILINEAR, color=color)
        return encode_rgb(frame.tobytes(),mode=mode)
