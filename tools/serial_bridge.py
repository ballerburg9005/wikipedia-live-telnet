#!/usr/bin/env python3
"""Connect an ASCII serial terminal to NIC, optionally divert M1 frames to another UART."""
import argparse
import asyncio
import base64
import hashlib
import sys
from rnet_proxy import FrameFilter

def frame_wire(codec, payload, width=64):
    tags={"mono":"M1","jpeg":"JPEG","gif":"GIF","pcx":"PCX","robot24":"R24","robot36":"R36","robot72":"R72"}
    tag=tags[codec].encode()
    encoded=base64.b64encode(payload)
    lines=[b"BEGIN RNET-"+tag+b" %d "%len(payload)+hashlib.sha256(payload).hexdigest().encode()]
    lines.extend(encoded[i:i+width] for i in range(0,len(encoded),width))
    return b"\r\n".join(lines+[b"END RNET-"+tag,b""])

async def run(args):
    import serial
    import telnetlib3
    from contextlib import ExitStack
    with ExitStack() as stack:
        def port(device, baud, rtscts, xonxoff):
            return stack.enter_context(serial.Serial(device,baud,timeout=0.1,write_timeout=20,
                rtscts=rtscts,xonxoff=xonxoff))
        tty=port(args.device,args.baud,args.rtscts,args.xonxoff)
        gfx=port(args.graphics_device,args.graphics_baud,args.graphics_rtscts,args.graphics_xonxoff) if args.graphics_device else None
        reader,writer=await telnetlib3.open_connection(args.host,args.port,encoding=False,
            cols=args.cols,rows=args.rows,term="dumb",connect_minwait=0.1,connect_maxwait=2)
        queue=asyncio.Queue(maxsize=1)
        filt=FrameFilter(typed=True)
        async def write_serial(dev,data):
            # Chunking lets a slow port use flow control without a single huge write timeout.
            for start in range(0,len(data),128):
                chunk=data[start:start+128]
                n=await asyncio.to_thread(dev.write,chunk)
                if n!=len(chunk):raise IOError("Short serial write")
            await asyncio.to_thread(dev.flush)
        async def upstream():
            while True:
                data=await asyncio.to_thread(tty.read,256)
                if data:
                    writer.write(data)
                    await writer.drain()
        async def downstream():
            while True:
                data=await reader.read(1024)
                if not data:
                    if gfx:
                        tail=filt.flush()
                        if tail:await write_serial(tty,tail)
                    return
                if not gfx:
                    await write_serial(tty,data)
                    continue
                for kind,value in filt.feed_events(data):
                    if kind=="text":await write_serial(tty,value)
                    else:
                        codec,payload=value
                        if codec!="mono":
                            await write_serial(tty,b"\r\n[Select :pictures companion mono for the second port]\r\n")
                            continue
                        try:queue.put_nowait(frame_wire(codec,payload))
                        except asyncio.QueueFull:
                            await write_serial(tty,b"\r\n[Graphics queue busy; request picture again]\r\n")
        async def graphics():
            while True:
                data=await queue.get()
                await write_serial(gfx,data)
        tasks=[asyncio.create_task(upstream()),asyncio.create_task(downstream())]
        if gfx:tasks.append(asyncio.create_task(graphics()))
        try:
            done,_=await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
            for task in done:task.result()
        finally:
            for task in tasks:task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
            writer.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--device",required=True);p.add_argument("--baud",type=int,default=1200)
    p.add_argument("--graphics-device");p.add_argument("--graphics-baud",type=int,default=1200)
    p.add_argument("--host",default="telnet.wiki.gd");p.add_argument("--port",type=int,default=23)
    p.add_argument("--cols",type=int,default=80);p.add_argument("--rows",type=int,default=24)
    for flag in ("rtscts","xonxoff","graphics-rtscts","graphics-xonxoff"):p.add_argument("--"+flag,action="store_true")
    args=p.parse_args()
    if args.device==args.graphics_device:p.error("Use two different serial devices")
    try:asyncio.run(run(args))
    except KeyboardInterrupt:pass
    except (OSError,ValueError) as exc:sys.exit(str(exc))

if __name__=="__main__":main()
