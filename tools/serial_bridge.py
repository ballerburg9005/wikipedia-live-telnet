#!/usr/bin/env python3
"""ASCII serial-to-NIC relay with second serial graphics or independent SSTV audio."""
import argparse
import asyncio
import logging
import sys

from split_link import SerialGraphics, bridge_session, frame_wire, open_nic
from sstv_output import add_audio_args, audio_output


async def run(args, output=None):
    import serial
    from contextlib import ExitStack
    with ExitStack() as stack:
        def port(device, baud, rtscts, xonxoff):
            return stack.enter_context(serial.Serial(device, baud, timeout=.1, write_timeout=20,
                rtscts=rtscts, xonxoff=xonxoff))
        tty = port(args.device, args.baud, args.rtscts, args.xonxoff)

        async def write_serial(dev, data):
            for start in range(0, len(data), 128):
                chunk = data[start:start+128]
                if await asyncio.to_thread(dev.write, chunk) != len(chunk):
                    raise IOError("Short serial write")
            await asyncio.to_thread(dev.flush)

        async def read_terminal():
            while True:
                data = await asyncio.to_thread(tty.read, 256)
                if data:
                    return data

        if args.graphics_device:
            gfx = port(args.graphics_device, args.graphics_baud,
                       args.graphics_rtscts, args.graphics_xonxoff)
            output = SerialGraphics(lambda data: write_serial(gfx, data))
        reader, writer = await open_nic(args)
        try:
            await bridge_session(reader, writer, read_terminal,
                                 lambda data: write_serial(tty, data), output)
        finally:
            writer.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--device", required=True)
    p.add_argument("--baud", type=int, default=1200)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument("--graphics-device", help="Second UART for M1 bitmaps")
    mode.add_argument("--sstv-device", help="Separate ALSA output (never the packet/modem sound device)")
    p.add_argument("--graphics-baud", type=int, default=1200)
    p.add_argument("--host", default="telnet.wiki.gd")
    p.add_argument("--port", type=int, default=23)
    p.add_argument("--cols", type=int, default=80)
    p.add_argument("--rows", type=int, default=24)
    for flag in ("rtscts", "xonxoff", "graphics-rtscts", "graphics-xonxoff"):
        p.add_argument("--"+flag, action="store_true")
    add_audio_args(p)
    args = p.parse_args()
    if args.device == args.graphics_device:
        p.error("Use two different serial devices")
    output = audio_output(args, p) if args.sstv_device else None
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        asyncio.run(run(args, output))
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, ImportError) as exc:
        sys.exit(str(exc))


if __name__ == "__main__":
    main()
