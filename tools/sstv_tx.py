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
CHUNK_SAMPLES = RATE // 5  # 200 ms, bounded network jitter buffer


def encode_rgb(rgb, seed=None, noise=.0015):
    """Encode exactly 320x240 RGB bytes, with optional deterministic hiss."""
    if len(rgb) != 320 * 240 * 3:
        raise ValueError("Robot36 needs a 320x240 RGB image")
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
        end = min(SAMPLES, math.floor(elapsed * RATE / 1000 + .5))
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
        v = (8 >> bit) & 1
        parity ^= v
        tone(1100 if v else 1300, 30)
    tone(1100 if parity else 1300, 30)
    tone(1200, 30)
    for y in range(240):
        tone(1200, 9)
        tone(1500, 3)
        for x in range(320):
            i = (y * 320 + x) * 3
            r, g, b = rgb[i:i + 3]
            tone(frequency(16 + .257*r + .504*g + .098*b), 88/320)
        even = y % 2 == 0
        tone(1500 if even else 2300, 4.5)
        tone(1900, 1.5)
        for x in range(160):
            i = ((y & ~1) * 320 + x * 2) * 3
            j = i + 320 * 3
            r, g, b = [(rgb[i+k]+rgb[i+3+k]+rgb[j+k]+rgb[j+3+k])/4 for k in range(3)]
            value = 128 + .439*r - .368*g - .071*b if even else 128 - .148*r - .291*g + .439*b
            tone(frequency(value), 44/160)
    if len(pcm) != SAMPLES:
        raise ValueError("Unexpected Robot36 signal length")
    if sys.byteorder != "little":
        pcm.byteswap()
    return pcm.tobytes()


def encode_frame(raster):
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
        frame = ImageOps.pad(src, (320, 240), Image.Resampling.BILINEAR, color=color)
        return encode_rgb(frame.tobytes())
