"""Small, resumable WebSocket transport for the low-data browser only.

A random bearer token lives in browser/server memory, never in the URL or
persistent storage. Sequence numbers make replay of partial ANSI output safe.
No command is automatically repeated after a disconnect.
"""
import asyncio
import json
import secrets
from collections import deque
from types import SimpleNamespace
from aiohttp import WSMsgType

WINDOW = 128 * 1024
RESUME_SECONDS = 90
SEND_TIMEOUT = 5


class CompactLink:
    def __init__(self):
        self.token = secrets.token_urlsafe(32)
        self.seq = self.acked = self.buffered = 0
        self.pending = deque()
        self.input = asyncio.Queue(maxsize=64)
        self.lock = asyncio.Lock()
        self.ws = None
        self.expiry = None
        self.closed = False
        self.prepared = True

    def _ack(self, seq):
        if not self.acked <= seq <= self.seq:
            raise ValueError("Invalid acknowledgement")
        self.acked = seq
        while self.pending and self.pending[0][0] <= seq:
            _, frame = self.pending.popleft()
            self.buffered -= len(frame)

    def _expire(self):
        if self.expiry:
            self.expiry.cancel()
        self.expiry = asyncio.get_running_loop().call_later(
            RESUME_SECONDS, lambda: asyncio.create_task(self.close()))

    async def _detach(self, ws):
        if self.ws is ws:
            self.ws = None
            if not self.closed:
                self._expire()
        if not ws.closed:
            await ws.close()

    async def _send(self, kind, value):
        async with self.lock:
            if self.closed:
                raise ConnectionError("Session closed")
            self.seq += 1
            frame = kind + self.seq.to_bytes(4, "big") + value
            self.pending.append((self.seq, frame))
            self.buffered += len(frame)
            if self.buffered > WINDOW:
                # Never drop part of an ANSI sequence or picture silently.
                raise ConnectionError("Replay window exhausted")
            ws = self.ws
            if ws:
                try:
                    await asyncio.wait_for(ws.send_bytes(frame), SEND_TIMEOUT)
                except (OSError, RuntimeError, asyncio.TimeoutError):
                    await self._detach(ws)

    async def send_json(self, data):
        if data.get("type") == "output":
            await self._send(b"T", data["text"].encode("ascii", "replace"))
        else:
            await self._send(b"J", json.dumps(data, separators=(",", ":")).encode())

    async def send_bytes(self, data):
        await self._send(b"P", bytes(data))

    async def receive(self):
        return await self.input.get()

    async def attach(self, ws, last, resumed=False):
        async with self.lock:
            if self.closed or not self.acked <= last <= self.seq:
                await ws.close(code=1008, message=b"Session unavailable")
                return
            if self.ws is not None:
                await ws.close(code=1012, message=b"Previous link still closing")
                return
            self._ack(last)
            if self.expiry:
                self.expiry.cancel()
                self.expiry = None
            self.ws = ws
            try:
                await asyncio.wait_for(ws.send_json({"type": "resumed" if resumed else "session",
                                                     "token": self.token}), SEND_TIMEOUT)
                for _, frame in self.pending:
                    await asyncio.wait_for(ws.send_bytes(frame), SEND_TIMEOUT)
            except (OSError, RuntimeError, asyncio.TimeoutError):
                await self._detach(ws)
                return
        try:
            async for msg in ws:
                if msg.type == WSMsgType.BINARY and len(msg.data) == 5 and msg.data[:1] == b"A":
                    async with self.lock:
                        self._ack(int.from_bytes(msg.data[1:], "big"))
                elif msg.type == WSMsgType.TEXT:
                    if msg.data == "\x00QUIT":
                        await self.close()
                        return
                    try:
                        self.input.put_nowait(msg)
                    except asyncio.QueueFull:
                        await self.close(code=1008, message=b"Input queue full")
                        return
        except (ValueError, OSError, RuntimeError):
            await self.close(code=1008, message=b"Invalid session data")
        finally:
            async with self.lock:
                await self._detach(ws)

    async def close(self, code=1000, message=b"Session ended"):
        # No lock required to wake the session reader even if a send is stuck.
        if self.closed:
            return
        self.closed = True
        if self.expiry:
            self.expiry.cancel()
            self.expiry = None
        self.pending.clear()
        self.buffered = 0
        while not self.input.empty():
            self.input.get_nowait()
        self.input.put_nowait(SimpleNamespace(type=WSMsgType.CLOSED))
        if self.ws and not self.ws.closed:
            await self.ws.close(code=code, message=message)
