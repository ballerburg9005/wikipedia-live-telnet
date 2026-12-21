#!/usr/bin/env python3
"""Experimental real-audio Robot SSTV -> monochrome PNG or vintage M1 UART.

No original raster, shared timing metadata or connection to a Telnet server.
Recognizes the VIS header in arbitrary 24 kHz mono PCM, tracks line sync,
and reconstructs luminance. For full colour use a dedicated SSTV app.
"""
import argparse
import binascii
import logging
import math
import queue
import struct
import subprocess
import sys
import threading
import wave
from array import array
from functools import lru_cache
from pathlib import Path

from sstv_tx import RATE, MODES
from split_link import frame_wire

LOG = logging.getLogger("nic.sstv_rx")
MS = RATE // 1000
VIS = {params[-1]: name for name, params in MODES.items()}


@lru_cache(maxsize=32)
def basis(freq, n):
    return [(math.cos(2*math.pi*freq*i/RATE), math.sin(2*math.pi*freq*i/RATE)) for i in range(n)]


def score(buf, start, n, freq):
    """Normalized tone energy, insensitive to level and initial phase."""
    if start < 0 or start+n > len(buf):
        return 0
    data = buf[start:start+n]
    mean = sum(data)/n
    re = im = energy = 0.
    for sample, (c, s) in zip(data, basis(freq, n)):
        v = sample-mean
        re += v*c
        im += v*s
        energy += v*v
    return (re*re+im*im)/(n*energy) if energy > n*16 else 0.


def vis_at(buf, start):
    # A full 300 ms start/data/parity/stop sequence, not a random 1200 Hz
    # modem tone. Check the preceding calibration leader as well.
    if score(buf, start-40*MS, 20*MS, 1900) < .32:
        return None
    if score(buf, start+8*MS, 14*MS, 1200) < .32:
        return None
    if score(buf, start+278*MS, 14*MS, 1200) < .32:
        return None
    vis = parity = 0
    for bit in range(8):
        offset = start+(30*(bit+1)+7)*MS
        one = score(buf, offset, 16*MS, 1100)
        zero = score(buf, offset, 16*MS, 1300)
        if max(one, zero) < .30 or abs(one-zero) < .15:
            return None
        value = int(one > zero)
        parity ^= value
        if bit < 7:
            vis |= value << bit
    return VIS.get(vis) if parity == 0 else None


def sync_start(buf, predicted):
    # Search around the expected sync end, not the picture's pixel values.
    # This re-locks each line rather than accumulating clock error for a
    # 36/72 second picture. First line follows the VIS stop tone directly.
    best = (-1., predicted)
    for offset in range(-5*MS, 5*MS+1, 3):
        end = predicted+offset+9*MS
        a = score(buf, end-6*MS, 6*MS, 1200)
        # Locate both sides of the actual sync/porch transition. The fixed
        # 1500 Hz porch follows the sync irrespective of image content.
        b = score(buf, end, 3*MS, 1500)
        c = score(buf, end, 3*MS, 1200)
        rank = a+b-c
        if rank > best[0]:
            best = rank, predicted+offset
    return best[1], best[0] > .45


def luma_row(buf, start, width, duration):
    start += 12*MS
    end = start+duration*MS
    result = bytearray(width)
    for x in range(width):
        a = start+round(x*(end-start)/width)
        b = start+round((x+1)*(end-start)/width)
        # Phase-independent recurrence for a sinusoid. Uses only audio,
        # not encoder coefficients/timing within an individual pixel.
        num = den = 0
        for i in range(max(a+1, 1), min(b-1, len(buf)-1)):
            v = buf[i]
            num += v*(buf[i-1]+buf[i+1])
            den += 2*v*v
        frequency = math.acos(max(-1., min(1., num/den)))*RATE/(2*math.pi) if den else 1500
        y = (frequency-1500)*255/800
        result[x] = max(0, min(255, round((y-16)*255/219)))
    return result


class Receiver:
    """Bounded incremental PCM decoder; returns completed grayscale images."""
    def __init__(self):
        self.buf = array("h")
        self.tail = b""
        self.seek = 50*MS
        self.mode = None
        self.predicted = 0
        self.lines = []
        self.misses = 0

    def feed(self, pcm):
        pcm = self.tail+pcm
        self.tail = pcm[len(pcm)//2*2:]
        samples = array("h")
        samples.frombytes(pcm[:len(pcm)//2*2])
        if sys.byteorder != "little":
            samples.byteswap()
        self.buf.extend(samples)
        done = []
        while True:
            if self.mode is None:
                # Coarse scan in 5 ms increments. A real VIS start lasts
                # 30 ms; refine near the detected falling edge.
                while self.seek+300*MS <= len(self.buf):
                    mode = vis_at(self.buf, self.seek)
                    if mode:
                        start = self.seek
                        # Find the leader-to-start transition using tone
                        # energy on both sides; no pre-agreed frame offset.
                        candidates = range(max(50*MS, start-12*MS),
                                           min(start+12*MS, len(self.buf)-300*MS)+1, MS//2)
                        start = max(candidates, key=lambda p:
                            score(self.buf, p-8*MS, 8*MS, 1900)+
                            score(self.buf, p, 8*MS, 1200))
                        self.mode, self.predicted = mode, start+300*MS
                        self.lines, self.misses = [], 0
                        LOG.info("VIS detected: %s", mode)
                        break
                    self.seek += 5*MS
                if self.mode is None:
                    # Keep only enough history for the preceding leader.
                    trim = max(0, self.seek-60*MS)
                    del self.buf[:trim]
                    self.seek -= trim
                    break
            width, height, line, lum, *_ = MODES[self.mode]
            if len(self.buf) < self.predicted+(12+lum+6)*MS:
                break
            start, locked = sync_start(self.buf, self.predicted)
            if not locked:
                start = self.predicted
                self.misses += 1
            self.lines.append(bytes(luma_row(self.buf, start, width, lum)))
            self.predicted = start+line*MS
            if len(self.lines) == height:
                # Do not present arbitrary modem tones/noise as a picture.
                if self.misses <= height//8:
                    from PIL import Image
                    im = Image.frombytes("L", (width, height), b"".join(self.lines))
                    done.append((self.mode, im))
                    LOG.info("Received %s (%d missed line syncs)", self.mode, self.misses)
                else:
                    LOG.warning("Too many missed syncs; incomplete scan discarded")
                trim = min(len(self.buf), max(0, self.predicted-50*MS))
                del self.buf[:trim]
                self.mode, self.seek = None, 50*MS
                continue
            # Bound memory even for continuous audio streams.
            trim = min(len(self.buf), max(0, self.predicted-10*MS))
            del self.buf[:trim]
            self.predicted -= trim
        return done


def m1_payload(im, size="full"):
    from PIL import Image, ImageOps
    w, h = {"tiny": (80,50), "full": (160,100), "huge": (320,200)}[size]
    gray = ImageOps.pad(im.convert("L"), (w,h), method=Image.Resampling.LANCZOS, color=255)
    pixels = ImageOps.invert(gray).convert("1", dither=Image.Dither.FLOYDSTEINBERG).tobytes()
    header = struct.pack(">2sHH", b"M1", w, h)
    return header+struct.pack(">H", binascii.crc_hqx(pixels, binascii.crc_hqx(header, 0xffff)))+pixels


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--wav", type=Path, help="24 kHz 16-bit mono WAV capture")
    source.add_argument("--device", help="Dedicated ALSA input (arecord)")
    parser.add_argument("--png", type=Path, help="Write latest complete grayscale image")
    parser.add_argument("--serial-device", help="Optional serial output to NIC.COM / NIC64.PRG")
    parser.add_argument("--baud", type=int, default=1200)
    parser.add_argument("--size", choices=("tiny","full","huge"), default="full")
    parser.add_argument("--rtscts", action="store_true")
    args = parser.parse_args()
    if not (args.png or args.serial_device):
        parser.error("Choose --png and/or --serial-device")
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    serial_port = None
    tx = queue.Queue(maxsize=1)
    if args.serial_device:
        import serial
        serial_port = serial.Serial(args.serial_device, args.baud, write_timeout=20, rtscts=args.rtscts)
        def output():
            while True:
                data = tx.get()
                try:
                    if data is None:
                        return
                    for i in range(0,len(data),128):
                        chunk = data[i:i+128]
                        if serial_port.write(chunk) != len(chunk):
                            raise IOError("Short UART write")
                    serial_port.flush()
                except OSError:
                    LOG.exception("Graphics UART write failed")
                finally:
                    tx.task_done()
        threading.Thread(target=output, daemon=True).start()
    decoder = Receiver()
    count = 0
    def receive(pcm):
        nonlocal count
        for mode, im in decoder.feed(pcm):
            count += 1
            if args.png:
                im.save(args.png, format="PNG")
            if serial_port:
                try:
                    tx.put_nowait(frame_wire("mono", m1_payload(im, args.size)))
                except queue.Full:
                    LOG.warning("Second UART busy; new picture not forwarded")
    process = None
    try:
        if args.wav:
            with wave.open(str(args.wav), "rb") as wav:
                if (wav.getframerate(),wav.getsampwidth(),wav.getnchannels()) != (RATE,2,1):
                    parser.error("Expected 24 kHz signed 16-bit mono WAV")
                while data := wav.readframes(2048):
                    receive(data)
        else:
            process = subprocess.Popen(["arecord","-q","-D",args.device,"-t","raw",
                                         "-f","S16_LE","-r",str(RATE),"-c","1"],
                                        stdout=subprocess.PIPE)
            while data := process.stdout.read(4096):
                receive(data)
            if process.wait():
                raise OSError("ALSA capture failed")
    except KeyboardInterrupt:
        pass
    finally:
        if process and process.poll() is None:
            process.terminate()
            process.wait(timeout=5)
        if serial_port:
            tx.join()
            tx.put(None)
            tx.join()
            serial_port.close()
    if args.wav and count == 0:
        raise SystemExit("No complete SSTV scan detected")


if __name__ == "__main__":
    main()
