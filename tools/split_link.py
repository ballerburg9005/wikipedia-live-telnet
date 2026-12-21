"""One text session, independent bounded graphics output.

The internet-facing side intercepts the complete image before a slow
serial/TNC link. Only compact status text goes to the terminal. Graphics
work is not awaited by either text direction.
"""
import asyncio
import base64
import hashlib
import logging

from rnet_proxy import FrameFilter

LOG = logging.getLogger("nic.split")
TAGS = {"mono": "M1", "cga": "CGA", "jpeg": "JPEG", "webp": "WEBP", "gif": "GIF", "pcx": "PCX",
        "robot24": "R24", "robot36": "R36", "robot72": "R72"}


def frame_wire(codec, payload, width=64):
    tag = TAGS[codec].encode()
    encoded = base64.b64encode(payload)
    lines = [b"BEGIN RNET-" + tag + b" %d " % len(payload) + hashlib.sha256(payload).hexdigest().encode()]
    lines.extend(encoded[i:i+width] for i in range(0, len(encoded), width))
    return b"\r\n".join(lines + [b"END RNET-" + tag, b""])


class SerialGraphics:
    def __init__(self, write):
        self.write = write

    def describe(self, codec):
        if codec != "mono":
            raise ValueError("Select companion mono for the second port")
        return "M1 on second serial port"

    async def send(self, codec, payload):
        self.describe(codec)
        await self.write(frame_wire(codec, payload))


class PictureDispatcher:
    """One running transfer + at most one waiting. Never interrupt a scan."""
    def __init__(self, output):
        self.output = output
        self.queue = asyncio.Queue(maxsize=1)

    def offer(self, codec, payload):
        try:
            description = self.output.describe(codec)
        except ValueError as exc:
            return ("[" + str(exc) + "]").encode("ascii")
        try:
            self.queue.put_nowait((codec, payload))
        except asyncio.QueueFull:
            return b"[Graphics busy; request again]"
        return ("[" + description + " queued]").encode("ascii")

    async def run(self):
        while True:
            codec, payload = await self.queue.get()
            try:
                LOG.info("Starting %s", self.output.describe(codec))
                await self.output.send(codec, payload)
                LOG.info("Graphics output complete")
            except Exception:
                # A disconnected speaker, failed converter or second UART
                # must not terminate the text modem session.
                LOG.exception("Graphics output failed; text link remains active")
            finally:
                self.queue.task_done()


async def bridge_session(reader, writer, read_terminal, write_terminal, output=None,
                         frame_timeout=15, suffix_timeout=.5):
    """Relay bytes on two tasks; third task owns graphics (if selected).

    read_terminal must block until data or EOF, not return b'' on UART idle.
    Terminal endpoints are raw text streams, not Telnet protocol endpoints.
    """
    dispatcher = PictureDispatcher(output) if output else None
    filt = FrameFilter(typed=True, notice=b"", drop_invalid=True)

    async def upload():
        while data := await read_terminal():
            writer.write(data)
            await writer.drain()

    async def download():
        while True:
            try:
                if dispatcher and (filt.pending or filt.in_frame):
                    data = await asyncio.wait_for(reader.read(4096),
                        frame_timeout if filt.in_frame else suffix_timeout)
                else:
                    data = await reader.read(4096)
            except asyncio.TimeoutError:
                tail = filt.flush()
                if tail:
                    await write_terminal(tail)
                continue
            if not data:
                if dispatcher:
                    tail = filt.flush()
                    if tail:
                        await write_terminal(tail)
                return
            if not dispatcher:
                await write_terminal(data)
                continue
            for kind, value in filt.feed_events(data):
                if kind == "text":
                    await write_terminal(value)
                else:
                    await write_terminal(dispatcher.offer(*value))

    tasks = [asyncio.create_task(upload()), asyncio.create_task(download())]
    graphics = asyncio.create_task(dispatcher.run()) if dispatcher else None
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks + ([graphics] if graphics else []):
            task.cancel()
        await asyncio.gather(*tasks, *([graphics] if graphics else []), return_exceptions=True)


async def open_nic(args):
    import telnetlib3
    return await asyncio.wait_for(telnetlib3.open_connection(
        args.host, args.port, encoding=False, cols=args.cols, rows=args.rows,
        term="dumb", connect_minwait=.1, connect_maxwait=2), 20)
