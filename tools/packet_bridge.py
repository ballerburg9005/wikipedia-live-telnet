#!/usr/bin/env python3
"""Loopback raw stream for a packet node; SSTV on a completely separate sound output."""
import argparse
import asyncio
import logging

from split_link import bridge_session, open_nic
from sstv_output import add_audio_args, audio_output

LOG = logging.getLogger("nic.packet")


async def make_server(args, output):
    active = False

    async def client(terminal_reader, terminal_writer):
        nonlocal active
        if active:
            terminal_writer.write(b"NIC relay busy.\r\n")
            await terminal_writer.drain()
            terminal_writer.close()
            return
        active = True
        writer = None
        try:
            reader, writer = await open_nic(args)

            async def write_terminal(data):
                terminal_writer.write(data)
                await terminal_writer.drain()

            await bridge_session(reader, writer,
                                 lambda: terminal_reader.read(1024), write_terminal, output)
        except (OSError, asyncio.TimeoutError):
            LOG.warning("Text connection closed or upstream unreachable")
        finally:
            if writer:
                writer.close()
            terminal_writer.close()
            active = False

    # A local packet node or TCP-to-serial relay must perform access
    # control and AX.25 processing; this is intentionally not a public port.
    return await asyncio.start_server(client, "127.0.0.1", args.listen_port)


async def run(args, output):
    server = await make_server(args, output)
    LOG.info("Raw text relay listening on 127.0.0.1:%d", args.listen_port)
    async with server:
        await server.serve_forever()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--listen-port", type=int, default=2325)
    p.add_argument("--host", default="telnet.wiki.gd")
    p.add_argument("--port", type=int, default=23)
    p.add_argument("--cols", type=int, default=40)
    p.add_argument("--rows", type=int, default=16)
    p.add_argument("--sstv-device", help="Independent ALSA device; omit for a plain byte relay")
    add_audio_args(p)
    args = p.parse_args()
    output = audio_output(args, p) if args.sstv_device else None
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        asyncio.run(run(args, output))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
