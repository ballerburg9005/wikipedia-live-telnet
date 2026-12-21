import asyncio
import argparse
import hashlib
import io
import math
import random
import sys
import unittest
from array import array
from pathlib import Path
from unittest.mock import AsyncMock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from PIL import Image
from split_link import frame_wire, bridge_session, PictureDispatcher, SerialGraphics
from sstv_output import AudioOutput, robot_mode, attenuate
from sstv_receiver import Receiver, m1_payload
from sstv_tx import RATE, MODES, encode_rgb, sample_count
from picture_receiver import decode_frame_packet, decode_mono, MAX_FRAME
from packet_bridge import make_server
from rnet_proxy import FrameFilter


def gif():
    buf=io.BytesIO()
    Image.new("RGB",(80,60),"red").save(buf,format="GIF")
    return buf.getvalue()


class Writer:
    def __init__(self):
        self.data=bytearray()
    def write(self,data):
        self.data.extend(data)
    async def drain(self):
        pass


class AudioStub:
    def __init__(self):
        self.started=asyncio.Event()
        self.release=asyncio.Event()
        self.frames=[]
    def describe(self,codec):
        return robot_mode(codec)+" on separate audio"
    async def send(self,codec,payload):
        self.frames.append((codec,payload))
        self.started.set()
        await self.release.wait()


class SplitTests(unittest.IsolatedAsyncioTestCase):
    async def test_text_continues_during_audio(self):
        source=asyncio.StreamReader()
        terminal=asyncio.StreamReader()
        wire=Writer()
        displayed=bytearray()
        output=AudioStub()

        async def show(data):
            displayed.extend(data)

        session=asyncio.create_task(bridge_session(source,wire,lambda:terminal.read(1024),show,output))
        try:
            frame=frame_wire("robot36",gif(),17)
            for i in range(0,len(frame),7):
                source.feed_data(frame[i:i+7])
                await asyncio.sleep(0)
            await asyncio.wait_for(output.started.wait(),1)
            terminal.feed_data(b"j\r")
            source.feed_data(b"Next article\r\n")
            await asyncio.sleep(.02)
            self.assertEqual(wire.data,b"j\r")
            self.assertIn(b"Next article",displayed)
            self.assertNotIn(b"BEGIN RNET",displayed)
            self.assertNotIn(b"END RNET",displayed)
            self.assertIn(b"Robot36 on separate audio queued",displayed)
            self.assertEqual(output.frames,[("robot36",gif())])
            self.assertFalse(output.release.is_set())
            # Queue exactly one new image, and reject the next while playing.
            source.feed_data(frame+frame)
            await asyncio.sleep(.02)
            self.assertIn(b"Graphics busy; request again",displayed)
            self.assertEqual(len(output.frames),1)
            output.release.set()
            await asyncio.sleep(.02)
            self.assertEqual(len(output.frames),2)
        finally:
            source.feed_eof()
            await asyncio.wait_for(session,1)

    async def test_graphics_failure_is_not_text_disconnect(self):
        source=asyncio.StreamReader()
        terminal=asyncio.StreamReader()
        writer=Writer()
        data=bytearray()
        audio=AudioStub()
        audio.send=AsyncMock(side_effect=OSError("test device disconnected"))
        async def show(part):data.extend(part)
        session=asyncio.create_task(bridge_session(source,writer,lambda:terminal.read(1024),show,audio))
        try:
            with self.assertLogs("nic.split", "ERROR"):
                source.feed_data(frame_wire("robot36",gif()))
                await asyncio.sleep(.02)
            terminal.feed_data(b"h")
            source.feed_data(b"Page 2")
            await asyncio.sleep(.02)
            self.assertEqual(writer.data,b"h")
            self.assertIn(b"Page 2",data)
            self.assertFalse(session.done())
        finally:
            source.feed_eof()
            await asyncio.wait_for(session,1)

    async def test_partial_frame_timeout_recovers_prompt(self):
        source=asyncio.StreamReader()
        terminal=asyncio.StreamReader()
        writer=Writer()
        data=bytearray()
        async def show(part):data.extend(part)
        session=asyncio.create_task(bridge_session(source,writer,lambda:terminal.read(1024),show,AudioStub(),frame_timeout=.01))
        try:
            source.feed_data(frame_wire("robot36",gif())[:100])
            await asyncio.sleep(.03)
            source.feed_data(b"Wiki> ")
            await asyncio.sleep(.02)
            self.assertEqual(data,b"[Incomplete picture dropped]Wiki> ")
        finally:
            source.feed_eof()
            await asyncio.wait_for(session,1)

    def test_bad_frame_never_sent_to_radio(self):
        payload=gif()
        corrupt=frame_wire("robot36",payload).replace(hashlib.sha256(payload).hexdigest().encode(), b"0"*64)
        filt=FrameFilter(typed=True,notice=b"",drop_invalid=True)
        visible,pics=filt.feed(b"Before"+corrupt+b"After")
        self.assertEqual(pics,[])
        self.assertIn(b"[Invalid picture dropped]",visible)
        self.assertNotIn(b"BEGIN RNET",visible)
        self.assertTrue(visible.endswith(b"After"))

    def test_oversized_frame_stays_off_text_channel(self):
        frame=frame_wire("robot36",gif())
        header=frame.split(b"\r\n")[0]+b"\r\n"
        filt=FrameFilter(typed=True,notice=b"",drop_invalid=True)
        visible,pics=filt.feed(header+b"A"*MAX_FRAME)
        self.assertEqual(visible,b"[Invalid picture dropped]")
        self.assertEqual(pics,[])
        visible,pics=filt.feed(b"A"*2000+b"END RNET-R")
        self.assertEqual(visible,b"")
        visible,pics=filt.feed(b"36\r\nWiki> ")
        self.assertEqual(visible,b"\r\nWiki> ")
        self.assertEqual(pics,[])

    async def test_actual_tcp_to_telnet_relay(self):
        try:
            import telnetlib3
        except ImportError:
            self.skipTest("telnetlib3 missing")
        output=AudioStub()
        async def shell(reader,writer):
            writer.write(b"Wiki> ")
            if await reader.read(1)==b"f":
                writer.write(frame_wire("robot36",gif()))
                await writer.drain()
                if await reader.read(1)==b"j":
                    writer.write(b"Next page\r\n")
                    await writer.drain()
                await reader.read(1)
            writer.close()
        upstream=await telnetlib3.create_server(host="127.0.0.1",port=0,encoding=False,shell=shell)
        args=argparse.Namespace(host="127.0.0.1",port=upstream.sockets[0].getsockname()[1],
                                cols=40,rows=16,listen_port=0)
        relay=await make_server(args,output)
        try:
            r,w=await asyncio.open_connection("127.0.0.1",relay.sockets[0].getsockname()[1])
            try:
                self.assertEqual(await asyncio.wait_for(r.readuntil(b"Wiki> "),10),b"Wiki> ")
                w.write(b"f");await w.drain()
                await asyncio.wait_for(output.started.wait(),3)
                w.write(b"j");await w.drain()
                data=await asyncio.wait_for(r.readuntil(b"Next page\r\n"),3)
                self.assertIn(b"queued",data)
                self.assertNotIn(b"BEGIN RNET",data)
                self.assertFalse(output.release.is_set())
                output.release.set()
                w.write(b"q");await w.drain()
            finally:
                w.close();await w.wait_closed()
        finally:
            relay.close();upstream.close()
            await relay.wait_closed();await upstream.wait_closed()

    async def test_second_uart_unchanged(self):
        send=AsyncMock()
        output=SerialGraphics(send)
        payload=m1_payload(Image.new("L",(80,50),0),"tiny")
        await output.send("mono",payload)
        self.assertEqual(decode_frame_packet(send.call_args.args[0]),("mono",payload))
        with self.assertRaises(ValueError):output.describe("robot36")

    async def test_audio_is_real_pcm_and_correct_mode(self):
        player=AsyncMock()
        audio=AudioOutput("plug:test", .2, player=player)
        await audio.send("robot24",gif())
        dev, pcm, timeout=player.call_args.args
        self.assertEqual(dev,"plug:test")
        self.assertEqual(len(pcm),sample_count("Robot36")*2)
        self.assertGreater(timeout,36)
        self.assertEqual(robot_mode("robot24",True),"Robot24")
        self.assertEqual(robot_mode("robot72"),"Robot72")


class ReceiverTests(unittest.TestCase):
    def test_vis_and_image_from_unframed_noisy_audio(self):
        # The decoder sees only an audio waveform with arbitrary leading
        # silence and fragmented chunks, no source GIF or frame timing.
        for mode in ("Robot36","Robot72","Robot24"):
            with self.subTest(mode=mode):
                width,height,*_=MODES[mode]
                row=b"".join(bytes([v,v,v])*(width//4) for v in (0,85,170,255))
                pcm=attenuate(encode_rgb(row*height,seed=12,noise=.0015,mode=mode),.3)
                # Add a sample-clock mismatch of 0.1%: each line re-locks.
                data=array("h");data.frombytes(pcm)
                if sys.byteorder!="little":data.byteswap()
                if mode=="Robot36":
                    data=array("h",(data[min(len(data)-1,round(i/1.001))] for i in range(round(len(data)*1.001))))
                if sys.byteorder!="little":data.byteswap()
                audio=b"\0"*8716+data.tobytes()+b"\0"*4800
                receiver=Receiver()
                pictures=[]
                for i in range(0,len(audio),4093):
                    pictures.extend(receiver.feed(audio[i:i+4093]))
                self.assertEqual(len(pictures),1)
                detected,image=pictures[0]
                self.assertEqual(detected,mode)
                self.assertEqual(image.size,(width,height))
                for x,value in zip((width//8,width*3//8,width*5//8,width*7//8),(0,85,170,255)):
                    self.assertLess(abs(image.getpixel((x,height//2))-value),30)
                self.assertEqual(decode_mono(m1_payload(image,"full"))[:2],(160,100))

    def test_no_false_picture_from_constant_modem_tone(self):
        rx=Receiver()
        noise=array("h",(round(math.sin(i*2*math.pi*1200/RATE)*5000)
                          for i in range(24000*2)))
        self.assertEqual(rx.feed(noise.tobytes()),[])
        self.assertIsNone(rx.mode)

    def test_incomplete_scan_not_emitted(self):
        w,h,*_=MODES["Robot36"]
        pcm=encode_rgb(bytes([255,255,255])*w*h,mode="Robot36",noise=0)
        rx=Receiver()
        self.assertEqual(rx.feed(pcm[:len(pcm)//2]),[])


if __name__=="__main__":
    unittest.main()
