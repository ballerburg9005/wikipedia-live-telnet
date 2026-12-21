#!/usr/bin/env python3
"""Real, independent SSTV sound output. Never writes audio to a data modem."""
import argparse
import asyncio
import shutil
import sys
import wave
from array import array
from pathlib import Path

from sstv_tx import MODES, RATE, encode_frame, encode_rgb, sample_count


def robot_mode(codec, native24=False):
    # The widely used Android Robot36 decoder supports Robot36 and Robot72,
    # not Robot24. A tiny source can still be sent as a full Robot36 scan.
    if codec == "robot24":
        return "Robot24" if native24 else "Robot36"
    if codec in ("robot36", "robot72"):
        return "Robot" + codec[-2:]
    raise ValueError("Select companion robot36 on the NIC")


def attenuate(pcm, gain):
    if not .01 <= gain <= 1:
        raise ValueError("Gain must be 0.01–1.0")
    samples = array("h")
    samples.frombytes(pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    result = array("h", (round(x * gain) for x in samples))
    if sys.byteorder != "little":
        result.byteswap()
    return result.tobytes()


def save_wave(path, pcm):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)


async def play_pcm(device, pcm, timeout):
    # Fixed executable and argument vector, no shell. A deliberately chosen
    # ALSA output is independent of the TNC's serial/data/audio device.
    process = await asyncio.create_subprocess_exec(
        "aplay", "-q", "-D", device, "-t", "raw", "-f", "S16_LE",
        "-c", "1", "-r", str(RATE), stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    try:
        await asyncio.wait_for(process.communicate(pcm), timeout)
        if process.returncode:
            raise OSError("ALSA playback failed; verify the dedicated device")
    finally:
        if process.returncode is None:
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()


class AudioOutput:
    def __init__(self, device, gain=.25, native24=False, player=play_pcm):
        if not .01 <= gain <= 1:
            raise ValueError("Gain must be 0.01–1.0")
        self.device, self.gain, self.native24, self.player = device, gain, native24, player

    def describe(self, codec):
        return robot_mode(codec, self.native24) + " on separate audio"

    async def send(self, codec, payload):
        mode = robot_mode(codec, self.native24)
        pcm = await asyncio.to_thread(lambda: attenuate(encode_frame(payload, mode), self.gain))
        await self.player(self.device, pcm, sample_count(mode) / RATE + 20)


def add_audio_args(parser):
    parser.add_argument("--sstv-gain", type=float, default=.25,
                        help="Audio amplitude (0.01–1, default 0.25)")
    parser.add_argument("--sstv-native24", action="store_true",
                        help="Use Robot24 for tiny images (requires compatible decoder)")


def audio_output(args, parser):
    try:
        import PIL  # Verify optional dependency before connecting.
    except ImportError:
        parser.error("Install Pillow for SSTV output")
    if not shutil.which("aplay"):
        parser.error("Install alsa-utils (aplay), then choose a separate ALSA sound device")
    try:
        return AudioOutput(args.sstv_device, args.sstv_gain, args.sstv_native24)
    except ValueError as exc:
        parser.error(str(exc))


def test_card(mode):
    from PIL import Image, ImageDraw
    w, h, *_ = MODES[mode]
    im = Image.new("RGB", (w, h), "black")
    draw = ImageDraw.Draw(im)
    for i, color in enumerate(("white", "yellow", "cyan", "green", "magenta", "red", "blue", "black")):
        draw.rectangle((i*w//8, 0, (i+1)*w//8-1, h//2-1), fill=color)
    draw.text((8, h//2+6), "WIKI TELNET NIC", fill="white")
    draw.text((8, h//2+24), mode + " / GRAPHICS TEST", fill="white")
    return encode_rgb(im.tobytes(), mode=mode, noise=0)


def main():
    parser = argparse.ArgumentParser(description="Generate/play an original SSTV calibration card before connecting to NIC.")
    parser.add_argument("--mode", choices=MODES, default="Robot36")
    parser.add_argument("--gain", type=float, default=.25)
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--device", help="Dedicated ALSA output, e.g. plughw:CARD=USB,DEV=0")
    output.add_argument("--wav", type=Path, help="Save a WAV file for an independent decoder")
    args = parser.parse_args()
    if args.device and not shutil.which("aplay"):
        parser.error("Install alsa-utils")
    if not .01 <= args.gain <= 1:
        parser.error("Gain must be 0.01–1.0")
    pcm = attenuate(test_card(args.mode), args.gain)
    if args.wav:
        save_wave(args.wav, pcm)
        print(f"Saved {args.wav} ({len(pcm)/2/RATE:.2f} seconds)")
    else:
        asyncio.run(play_pcm(args.device, pcm, len(pcm)/2/RATE+20))


if __name__ == "__main__":
    main()
