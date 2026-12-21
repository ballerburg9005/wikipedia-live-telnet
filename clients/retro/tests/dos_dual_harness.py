"""Execute the 8086 dual-display binary, inspect actual adapter RAM/ports."""
import base64,binascii,hashlib,sys
from collections import deque
from pathlib import Path
from unicorn import Uc, UC_ARCH_X86, UC_MODE_16, UC_HOOK_INTR, UC_HOOK_INSN
from unicorn.x86_const import (UC_X86_REG_AX,UC_X86_REG_BX,UC_X86_REG_CS,UC_X86_REG_DS,
    UC_X86_REG_SS,UC_X86_REG_SP,UC_X86_REG_IP,UC_X86_REG_EFLAGS,UC_X86_INS_IN,UC_X86_INS_OUT)
def fixture(scale,flag,corrupt=False):
    w=80//scale;h=200//scale
    if flag:
        raw=b"".join(bytes([0x55 if y%2==0 else 0xaa])*w for y in range(h))
        body=b"".join(bytes([0x80|w-1,raw[y*w]]) for y in range(h))
    else:
        raw=bytes((i%256 for i in range(w*h)));body=raw
    head=b"C1"+bytes([scale,flag]);crc=binascii.crc_hqx(raw,binascii.crc_hqx(head,0xffff))
    payload=head+(crc^int(corrupt)).to_bytes(2,"big")+body
    encoded=base64.b64encode(payload)
    wire=b"BEGIN RNET-CGA "+str(len(payload)).encode()+b" "+hashlib.sha256(payload).hexdigest().encode()+b"\r\n"
    wire+=b"\r\n".join(encoded[i:i+64] for i in range(0,len(encoded),64))+b"\r\nEND RNET-CGA\r\n"
    expected=bytearray(16384)
    for y in range(200):
        row=raw[(y//scale)*w:(y//scale+1)*w]
        pixels=[(v>>s)&3 for v in row for s in (6,4,2,0)]
        pixels=[v for v in pixels for _ in range(scale)]
        addr=(y%2)*8192+(y//2)*80
        expected[addr:addr+80]=bytes((a<<6)|(b<<4)|(c<<2)|d for a,b,c,d in zip(pixels[::4],pixels[1::4],pixels[2::4],pixels[3::4]))
    return wire,expected

def run(filename,scale,flag,corrupt=False):
    cpu=Uc(UC_ARCH_X86,UC_MODE_16);cpu.mem_map(0,0x100000)
    cpu.mem_write(0x400,b"\xf8\x03");cpu.mem_write(0x10080,b"\x03 /A\r")
    cpu.mem_write(0x10100,Path(filename).read_bytes())
    for reg,val in [(UC_X86_REG_CS,0x1000),(UC_X86_REG_DS,0x1000),(UC_X86_REG_SS,0x1000),(UC_X86_REG_SP,0xfffe),(UC_X86_REG_IP,0x100)]:cpu.reg_write(reg,val)
    wire,expected=fixture(scale,flag,corrupt)
    incoming=deque(b"\x1b[2J\x1b[HNIC RESEARCH\r\n"+wire+b"\x1b[3;1HARTICLE PRESERVED")
    initial=[12,0,0,0x1b,8,0,0,0];uart=initial[:];ier=1;ready=False
    seen_rx=False;complete=False;ports={};sent=bytearray();keys=deque();exited=False
    def text(addr,n=2000):return bytes(cpu.mem_read(addr,n*2))[::2]
    def irq(c,n,_):
        nonlocal seen_rx,complete,exited
        ax=c.reg_read(UC_X86_REG_AX);ah=ax>>8
        if n==0x10 and ax==7:return
        if n==0x21 and ah==0x4c:exited=True;c.emu_stop();return
        if n!=0x16:raise AssertionError((n,ax))
        if ports.get(0x3d8)==0x29 and b"RECEIVING C1 FRAME" in text(0xb8000,80):seen_rx=True
        if not incoming and not keys and not complete:
            if corrupt:
                if b"INVALID FRAME" in text(0xb8000,80):complete=True
            elif ports.get(0x3d8)==0x0a:
                video=cpu.mem_read(0xb8000,16384)
                if video[:8000]==expected[:8000] and video[8192:16192]==expected[8192:16192]:complete=True
            if complete:
                assert b"NIC RESEARCH" in text(0xb0000)
                assert b"ARTICLE PRESERVED" in text(0xb0000)
                keys.extend([24,ord("Q")])
        flags=c.reg_read(UC_X86_REG_EFLAGS)
        if ah==1:
            c.reg_write(UC_X86_REG_EFLAGS,(flags&~0x40) if keys else flags|0x40)
            if keys:c.reg_write(UC_X86_REG_AX,keys[0])
        else:
            assert keys;c.reg_write(UC_X86_REG_AX,keys.popleft())
    def pin(c,p,s,_):
        assert s==1
        if 0x3f8<=p<0x400:
            r=p-0x3f8
            if r==5:return 0x20|(1 if ready and incoming else 0)
            if r==6:return 0x10
            if r==0 and not uart[3]&0x80:return incoming.popleft() if ready and incoming else 0
            if r==1 and not uart[3]&0x80:return ier
            return uart[r]
        return 0
    def pout(c,p,s,v,_):
        nonlocal ier,ready
        ports[p]=v
        if 0x3f8<=p<0x400:
            r=p-0x3f8
            if r==0 and not uart[3]&0x80:sent.append(v)
            elif r==1 and not uart[3]&0x80:ier=v
            else:
                uart[r]=v
                if r==3 and v==3:ready=True
    cpu.hook_add(UC_HOOK_INTR,irq)
    cpu.hook_add(UC_HOOK_INSN,pin,None,1,0,UC_X86_INS_IN)
    cpu.hook_add(UC_HOOK_INSN,pout,None,1,0,UC_X86_INS_OUT)
    cpu.emu_start(0x10100,0x30000,count=12000000)
    assert exited and complete and seen_rx,(exited,complete,seen_rx,len(incoming),ports.get(0x3d8),text(0xb8000,80))
    print("PASS",scale,"RLE" if flag else "raw","CRC rejected" if corrupt else "CGA banks / MDA article intact / receive status")
if __name__=="__main__":
    for scale,flag,bad in [(4,1,False),(2,0,False),(1,1,False),(1,0,False),(4,1,True)]:run(sys.argv[1],scale,flag,bad)
