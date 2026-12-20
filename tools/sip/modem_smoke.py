"""Authenticated, loopback-only modem call through G.711 and Asterisk."""
import argparse,audioop,hashlib,re,secrets,socket,struct,time
from modem import Modem
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument("config",type=Path);p.add_argument("--mode",choices=("bell103","v21"),default="bell103");p.add_argument("--media-address",default="127.0.0.1",help="Local interface routable from the SIP server");a=p.parse_args()
password=re.search(r"(?m)^password=(.+)$",a.config.read_text())[1].strip()
dest=("127.0.0.1",5068)
sip=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);sip.bind(("127.0.0.1",0));sip.settimeout(8)
rtp=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);rtp.bind((a.media_address,0));rtp.settimeout(5)
sport,rport=sip.getsockname()[1],rtp.getsockname()[1]
uri="sip:"+("103" if a.mode=="bell103" else "21")+"@127.0.0.1:5068";tag=secrets.token_hex(8);cid=secrets.token_hex(12)+"@localhost"
branch=lambda:"z9hG4bK"+secrets.token_hex(8)
fromhdr=f'<sip:2600@127.0.0.1>;tag={tag}'
tohdr="<"+uri+">"
contact=f"<sip:2600@127.0.0.1:{sport}>"
sdp=f"v=0\r\no=- 1 1 IN IP4 {a.media_address}\r\ns=NIC test\r\nc=IN IP4 {a.media_address}\r\nt=0 0\r\nm=audio {rport} RTP/AVP 0\r\na=rtpmap:0 PCMU/8000\r\na=sendrecv\r\n"
def req(method,cseq,b,to=tohdr,body="",auth="",target=uri):
    headers=[f"{method} {target} SIP/2.0",f"Via: SIP/2.0/UDP 127.0.0.1:{sport};branch={b};rport","Max-Forwards: 10",f"From: {fromhdr}",f"To: {to}",f"Call-ID: {cid}",f"CSeq: {cseq} {method}",f"Contact: {contact}"]
    if body:headers.append("Content-Type: application/sdp")
    if auth:headers.append("Authorization: "+auth)
    headers.append("Content-Length: "+str(len(body.encode())))
    sip.sendto(("\r\n".join(headers)+"\r\n\r\n"+body).encode(),dest)
def response(cseq):
    while True:
        data=sip.recv(16384).decode("utf-8","replace")
        if data.startswith("SIP/2.0") and re.search(rf"(?im)^CSeq: {cseq} INVITE\s*$",data):
            code=int(data.split()[1])
            if code>=200:return code,data
def header(text,name):
    return re.search(rf"(?im)^{name}: (.+)\r?$",text)[1].strip()
b=branch();req("INVITE",1,b,body=sdp);code,reply=response(1)
assert code==401,f"Expected SIP digest challenge, got {code}"
req("ACK",1,b,to=header(reply,"To"))
challenge=header(reply,"WWW-Authenticate")
params={k:v or x for k,v,x in re.findall(r'(\w+)=(?:"([^"]*)"|([^, ]+))',challenge)}
realm,nonce=params["realm"],params["nonce"];qop=params.get("qop","").split(",")[0];cnonce=secrets.token_hex(8)
md5=lambda x:hashlib.md5(x.encode()).hexdigest()
ha1=md5("2600:"+realm+":"+password);ha2=md5("INVITE:"+uri)
if qop:
    digest=md5(ha1+":"+nonce+":00000001:"+cnonce+":"+qop+":"+ha2)
else:digest=md5(ha1+":"+nonce+":"+ha2)
auth=f'Digest username="2600", realm="{realm}", nonce="{nonce}", uri="{uri}", response="{digest}", algorithm=MD5'
if qop:auth+=f', qop={qop}, nc=00000001, cnonce="{cnonce}"'
if params.get("opaque"):auth+=f', opaque="{params["opaque"]}"'
b=branch();req("INVITE",2,b,body=sdp,auth=auth);code,reply=response(2)
assert code==200,f"Authenticated SIP call failed: {code}"
to=header(reply,"To");remote=header(reply,"Contact").split("<")[-1].split(">")[0].split(";")[0]
req("ACK",2,branch(),to=to,target=remote)
# This is a genuine PCM modem on the calling side, not a TCP bypass.
remote_pcm=(re.search(r"(?m)^c=IN IP4 ([^\s]+)",reply)[1],int(re.search(r"(?m)^m=audio (\d+)",reply)[1]))
assert remote_pcm[1]>0, "SIP answer rejected the RTP stream"
rtp.setblocking(False)
m=Modem(a.mode,answer=False)
ssrc=secrets.randbits(32);seq=secrets.randbits(16);ts=0;buf=bytearray();packets=0
deadline=time.monotonic()
def cycle():
    global seq,ts,packets,deadline
    pcm=m.send_audio()
    rtp.sendto(struct.pack("!BBHII",0x80,0,seq,ts,ssrc)+audioop.lin2ulaw(pcm,2),remote_pcm)
    seq=(seq+1)&65535;ts=(ts+160)&0xffffffff
    while True:
        try:raw=rtp.recv(2048)
        except BlockingIOError:break
        if len(raw)<12 or raw[0]>>6!=2 or raw[1]&127!=0:continue
        h=12+4*(raw[0]&15)
        if raw[0]&0x10:
            if len(raw)<h+4:continue
            h+=4+4*int.from_bytes(raw[h+2:h+4],"big")
        if h>=len(raw):continue
        data=raw[h:]
        if raw[0]&0x20:data=data[:-data[-1]] if 0<data[-1]<=len(data) else b""
        if data:m.receive_audio(audioop.ulaw2lin(data,2));packets+=1
    buf.extend(m.receive_bytes())
    deadline+=.02
    time.sleep(max(0,deadline-time.monotonic()))
def expect(token,timeout=60):
    end=time.monotonic()+timeout
    while token not in buf and time.monotonic()<end:cycle()
    if token not in buf:raise RuntimeError("Missing "+repr(token)+"; tail="+repr(bytes(buf[-120:])))
def enter(text):m.queue(text+b"\r")
try:
    expect(b"Terminal size",40)
    print("Decoded real NIC login banner over "+a.mode,flush=True)
    expect(b"]: ");buf.clear();enter(b"80x24")
    expect(b"Terminal type");expect(b"]: ");buf.clear();enter(b"dumb")
    expect(b"Character set");expect(b"]: ");buf.clear();enter(b"ASCII")
    expect(b"Graphics channel");expect(b"]: ");buf.clear();enter(b"none")
    expect(b" = ");match=re.search(rb"Access check: (\d+) ([-+]) (\d+) =",buf)
    assert match,repr(buf[-100:])
    x,op,y=match.groups();buf.clear();enter(str(int(x)+int(y) if op==b"+" else int(x)-int(y)).encode())
    expect(b"Wiki> ");buf.clear();enter(b"Osborne 1")
    expect(b"Page 1/",90)
    print("Decoded Wikipedia menu over actual full-duplex G.711 modem call; packets="+str(packets),flush=True)
finally:
    req("BYE",3,branch(),to=to,target=remote)
    m.close();sip.close();rtp.close()
