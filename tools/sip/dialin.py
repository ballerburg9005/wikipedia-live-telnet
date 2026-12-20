"""Private AudioSocket to Telnet bridge. One concurrent 300-baud modem call.

The only destination is the configured NIC gateway. No SIP/RTP ports,
dial-out, shell or arbitrary TCP proxy are provided by this process.
"""
import argparse
import asyncio
import contextlib
import logging
import struct
from modem import Modem,FRAME

LOG=logging.getLogger("nic.dialin")
MAX_FRAME=8192

async def packet(reader):
    h=await asyncio.wait_for(reader.readexactly(3),20)
    kind,length=struct.unpack("!BH",h)
    if length>MAX_FRAME or (kind==0x10 and (not length or length%2)):
        raise ValueError("Invalid AudioSocket payload")
    return kind,await asyncio.wait_for(reader.readexactly(length),5)

async def send(writer,kind,data=b""):
    writer.write(struct.pack("!BH",kind,len(data))+data)
    await asyncio.wait_for(writer.drain(),3)

class Dialin:
    def __init__(self,host,port,framing="8N1"):
        self.host=host;self.port=port;self.framing=framing;self.busy=False

    async def call(self,reader,writer,mode):
        if self.busy:
            writer.close();await writer.wait_closed();return
        self.busy=True
        modem=None;tasks=[];tw=None
        try:
            kind,data=await packet(reader)
            if kind!=0x01 or len(data)!=16:raise ValueError("Expected AudioSocket UUID")
            modem=Modem(mode,answer=True,framing=self.framing)
            rx_ready=asyncio.Event()
            disconnect=asyncio.Event()
            async def audio_in():
                while True:
                    kind,data=await packet(reader)
                    if kind==0x00:return
                    if kind==0x10:
                        modem.receive_audio(data)
                        if modem.ready:rx_ready.set()
                    elif kind==0xff:return
                    elif kind!=0x03:raise ValueError("Unexpected AudioSocket frame")
            async def audio_out():
                loop=asyncio.get_running_loop();deadline=loop.time()
                while True:
                    await send(writer,0x10,modem.send_audio(FRAME))
                    deadline+=.02
                    now=loop.time()
                    if deadline<now-.06:deadline=now
                    await asyncio.sleep(max(0,deadline-now))
            tasks=[asyncio.create_task(audio_in()),asyncio.create_task(audio_out())]
            ready_task=asyncio.create_task(rx_ready.wait());tasks.append(ready_task)
            done,_=await asyncio.wait(tasks,timeout=35,return_when=asyncio.FIRST_COMPLETED)
            if ready_task not in done or any(t.done() for t in tasks[:2]):return
            # Give a real originating modem time to assert CONNECT / DCD.
            await asyncio.sleep(.8)
            import telnetlib3
            tr,tw=await telnetlib3.open_connection(self.host,self.port,encoding=False,
                term="dumb",cols=80,rows=24,connect_minwait=.1,connect_maxwait=2)
            LOG.info("%s carrier established; NIC connected",mode)
            async def telnet_to_modem():
                while True:
                    if len(modem.tx_bits)>10000:await asyncio.sleep(.1);continue
                    data=await tr.read(256)
                    if not data:
                        # Drain the final prompt before dropping carrier.
                        for _ in range(600):
                            if not modem.tx_bits:break
                            await asyncio.sleep(.1)
                        return
                    modem.queue(data)
            async def modem_to_telnet():
                absent=0
                while True:
                    data=modem.receive_bytes()
                    if data:tw.write(data);await tw.drain()
                    absent=0 if modem.carrier else absent+1
                    if absent>=100:return # loss of carrier for two seconds
                    await asyncio.sleep(.02)
            tasks.extend([asyncio.create_task(telnet_to_modem()),asyncio.create_task(modem_to_telnet())])
            await asyncio.wait([t for t in tasks if not t.done()],timeout=3600,return_when=asyncio.FIRST_COMPLETED)
        except (OSError,ValueError,RuntimeError,asyncio.TimeoutError,asyncio.IncompleteReadError,BufferError) as e:
            LOG.info("Dial-in ended (%s)",type(e).__name__)
        finally:
            for t in tasks:t.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
            if modem:modem.close()
            if tw:tw.close()
            with contextlib.suppress(Exception):await send(writer,0x00)
            writer.close()
            with contextlib.suppress(Exception):await writer.wait_closed()
            self.busy=False
            LOG.info("Call released")

async def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--listen",default="127.0.0.1")
    p.add_argument("--bell-port",type=int,default=9019)
    p.add_argument("--v21-port",type=int,default=9021)
    p.add_argument("--telnet-host",default="127.0.0.1")
    p.add_argument("--telnet-port",type=int,default=23)
    p.add_argument("--framing",choices=("8N1","7E1"),default="8N1")
    a=p.parse_args()
    d=Dialin(a.telnet_host,a.telnet_port,a.framing)
    bell=await asyncio.start_server(lambda r,w:d.call(r,w,"bell103"),a.listen,a.bell_port,limit=16384)
    v21=await asyncio.start_server(lambda r,w:d.call(r,w,"v21"),a.listen,a.v21_port,limit=16384)
    LOG.info("Private modem endpoints ready")
    async with bell,v21:await asyncio.gather(bell.serve_forever(),v21.serve_forever())

if __name__=="__main__":
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(message)s")
    asyncio.run(main())
