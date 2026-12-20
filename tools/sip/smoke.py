"""Loopback-only SIP digest + PCMU/RTP playback smoke test for the fixed lab."""
import argparse,hashlib,math,re,secrets,socket,struct,time
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument("config",type=Path);a=p.parse_args()
password=re.search(r"(?m)^password=(.+)$",a.config.read_text())[1].strip()
dest=("127.0.0.1",5068)
sip=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);sip.bind(("127.0.0.1",0));sip.settimeout(8)
rtp=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);rtp.bind(("127.0.0.1",0));rtp.settimeout(5)
sport,rport=sip.getsockname()[1],rtp.getsockname()[1]
uri="sip:24@127.0.0.1:5068";tag=secrets.token_hex(8);cid=secrets.token_hex(12)+"@localhost"
branch=lambda:"z9hG4bK"+secrets.token_hex(8)
fromhdr=f'<sip:2600@127.0.0.1>;tag={tag}'
tohdr="<"+uri+">"
contact=f"<sip:2600@127.0.0.1:{sport}>"
sdp=f"v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\ns=NIC test\r\nc=IN IP4 127.0.0.1\r\nt=0 0\r\nm=audio {rport} RTP/AVP 0\r\na=rtpmap:0 PCMU/8000\r\na=recvonly\r\n"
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
def ulaw(x):
    y=(~x)&255;v=((y&15)<<3)+132;v=(v<<((y>>4)&7))-132
    return -v if y&128 else v
samples=[];packets=0;stop=time.monotonic()+4
while time.monotonic()<stop:
    raw=rtp.recv(2048)
    if len(raw)<12 or raw[0]>>6!=2 or raw[1]&127!=0:continue
    h=12+4*(raw[0]&15);samples.extend(ulaw(x) for x in raw[h:]);packets+=1
# Asterisk's first second is silence. SSTV leader has strong 1900 Hz energy.
crossings=0;found=False
for i in range(0,len(samples)-800,160):
    block=samples[i:i+800]
    if max(map(abs,block))<500:continue
    crossings=sum(x<0<=y for x,y in zip(block,block[1:]))
    if 185<=crossings<=195:found=True;break
req("BYE",3,branch(),to=to,target=remote)
assert packets>50 and found, f"No recognizable 1900 Hz SSTV leader; packets={packets}"
print(f"Authenticated SIP call received {packets} PCMU RTP packets; 1900 Hz SSTV leader verified.")
