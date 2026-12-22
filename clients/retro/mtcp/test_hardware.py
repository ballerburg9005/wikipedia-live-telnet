#!/usr/bin/env python3
"""Load a Watcom MZ real-mode DOS program and verify the actual CGA I/O/RAM."""
from pathlib import Path
import struct
import re
import sys
from unicorn import Uc, UC_ARCH_X86, UC_MODE_16, UC_HOOK_INTR, UC_HOOK_INSN, UC_HOOK_MEM_READ, UC_HOOK_MEM_WRITE, UC_HOOK_CODE
from unicorn.x86_const import (UC_X86_REG_AX,UC_X86_REG_BX,UC_X86_REG_CX,UC_X86_REG_DX,
    UC_X86_REG_CS,UC_X86_REG_DS,UC_X86_REG_ES,UC_X86_REG_SS,UC_X86_REG_SP,UC_X86_REG_IP,
    UC_X86_REG_EFLAGS,UC_X86_INS_IN,UC_X86_INS_OUT)

def run(filename,present):
    data=Path(filename).read_bytes()
    sig,last,pages,relocs,header,minmem,maxmem,ss,sp,checksum,ip,cs,roff,overlay=struct.unpack_from("<14H",data)
    assert sig==0x5a4d and not overlay
    load=0;psp=0x1000
    size=(pages-1)*512+(last or 512)
    body=bytearray(data[header*16:size])
    for i in range(relocs):
        off,seg=struct.unpack_from("<HH",data,roff+i*4)
        ix=seg*16+off
        val=struct.unpack_from("<H",body,ix)[0]
        struct.pack_into("<H",body,ix,(val+load)&0xffff)
    cpu=Uc(UC_ARCH_X86,UC_MODE_16)
    cpu.mem_map(0,0x100000)
    cpu.mem_write(load*16,bytes(body))
    cpu.mem_write(psp*16,b"\xcd\x20"+struct.pack("<H",0x9000))
    cpu.mem_write(psp*16+0x2c,struct.pack("<H",0x1800))
    cpu.mem_write(psp*16+0x80,b"\x00\r")
    cpu.mem_write(0x18000,b"PATH=A:\\\x00\x00\x01\x00A:\\NICTEST.EXE\x00")
    sentinel=b"M\x07"*2000
    cpu.mem_write(0xb0000,sentinel)
    for reg,value in ((UC_X86_REG_CS,load+cs),(UC_X86_REG_IP,ip),(UC_X86_REG_SS,load+ss),
                      (UC_X86_REG_SP,sp),(UC_X86_REG_DS,psp),(UC_X86_REG_ES,psp)):
        cpu.reg_write(reg,value)
    graphs=[];status=[];outports=[];probe_trace=[];flip=0;reads=0;exitcode=None;nextseg=0x9000
    def irq(c,n,_):
        nonlocal exitcode,nextseg
        ax=c.reg_read(UC_X86_REG_AX);ah=ax>>8;al=ax&255
        flags=c.reg_read(UC_X86_REG_EFLAGS)
        c.reg_write(UC_X86_REG_EFLAGS,flags&~1)
        if n==0x20:exitcode=0;c.emu_stop();return
        if n!=0x21:raise AssertionError(("interrupt",hex(n),hex(ax)))
        if ah==0x30:c.reg_write(UC_X86_REG_AX,0x0005) # DOS 5.0
        elif ah==0x35:c.reg_write(UC_X86_REG_ES,0);c.reg_write(UC_X86_REG_BX,0)
        elif ah==0x25:pass
        elif ah in (0x4a,0x49,0x1a,0x2e):pass
        elif ah==0x48:
            # Small allocation support for standard DOS startup.
            amount=c.reg_read(UC_X86_REG_BX)
            if nextseg+amount>=0xa000:
                c.reg_write(UC_X86_REG_AX,8);c.reg_write(UC_X86_REG_BX,0x9fff-nextseg);c.reg_write(UC_X86_REG_EFLAGS,flags|1)
            else:c.reg_write(UC_X86_REG_AX,nextseg);nextseg+=amount
        elif ah==0x44:c.reg_write(UC_X86_REG_DX,0x80)
        elif ah==0x62:c.reg_write(UC_X86_REG_BX,psp)
        elif ah==0x51:c.reg_write(UC_X86_REG_BX,psp)
        elif ah==0x3e:pass
        elif ah==0x4c:exitcode=al;c.emu_stop()
        else:raise AssertionError(("DOS",hex(ax)))
    def pin(c,p,s,_):
        nonlocal flip,reads
        reads+=1
        assert p==0x3da and s==1,(hex(p),s)
        flip^=8
        return flip if present else 0xff
    def pout(c,p,s,v,_):
        assert s==1 and p in (0x3d4,0x3d5,0x3d8,0x3d9),(hex(p),s)
        outports.append((p,v))
        if p==0x3d8 and v==0x0a:graphs.append(bytes(cpu.mem_read(0xb8000,16384)))
        if p==0x3d8 and v==0x29:status.append(bytes(cpu.mem_read(0xb8000,160))[::2])
    def memtrace(c,access,address,size,value,_):
        if len(probe_trace)<20:probe_trace.append((access,hex(address),size,hex(value),bytes(c.mem_read(address,size)).hex()))
    cpu.hook_add(UC_HOOK_MEM_READ|UC_HOOK_MEM_WRITE,memtrace,None,0xb8000,0xb8001)
    cpu.hook_add(UC_HOOK_INTR,irq)
    cpu.hook_add(UC_HOOK_INSN,pin,None,1,0,UC_X86_INS_IN)
    cpu.hook_add(UC_HOOK_INSN,pout,None,1,0,UC_X86_INS_OUT)
    # Enter the compiled C++ fixture directly. The EXE's DOS CRT depends on
    # a real DOS memory manager and interrupt vectors; this is a device test,
    # not a DOS implementation. QEMU separately boots the real program/CRT.
    mapfile=Path(filename).with_suffix(".map").read_text()
    m=re.search(r"^([0-9a-f]+):([0-9a-f]+)\s+main_\s*$",mapfile,re.M|re.I)
    d=re.search(r"^DGROUP\s+([0-9a-f]+):0000",mapfile,re.M|re.I)
    assert m and d
    cs,ip=(int(x,16) for x in m.groups())
    ds=load+int(d[1],16)
    # Large model uses far return; install a minimal DOS exit trampoline.
    stack=(load+ss)*16+sp-4
    cpu.mem_write(stack,struct.pack("<HH",0xf000,0))
    cpu.mem_write(0xf000,b"\xb4\x4c\xcd\x21")
    for reg,value in ((UC_X86_REG_CS,load+cs),(UC_X86_REG_IP,ip),
                      (UC_X86_REG_DS,ds),(UC_X86_REG_ES,ds),
                      (UC_X86_REG_SS,ds),(UC_X86_REG_SP,((load+ss-ds)*16+sp)-4)):
        cpu.reg_write(reg,value)
    # Unicorn 2.0.1 x86/16 RETF incorrectly resumes the current IP when
    # CS is unchanged. Model the architectural far return explicitly.
    # This is solely a CPU-emulator workaround, not a graphics shortcut.
    pending=[]
    def far_return(c,address,size,_):
        opcode=bytes(c.mem_read(address,1))[0]
        if opcode not in (0xcb,0xca):return
        sp=c.reg_read(UC_X86_REG_SP)
        ss=c.reg_read(UC_X86_REG_SS)
        new_ip,new_cs=struct.unpack("<HH",c.mem_read(ss*16+sp,4))
        extra=struct.unpack("<H",c.mem_read(address+1,2))[0] if opcode==0xca else 0
        pending.append((new_ip,new_cs,(sp+4+extra)&0xffff))
        c.emu_stop()
    # Restrict hooks to candidate instruction addresses in the image.
    for off,b in enumerate(body[:int(d[1],16)*16]):
        if b in (0xcb,0xca):cpu.hook_add(UC_HOOK_CODE,far_return,None,off,off)
    for _ in range(500000):
        cpu.emu_start(cpu.reg_read(UC_X86_REG_CS)*16+cpu.reg_read(UC_X86_REG_IP),
                      0xf0000,count=80000000)
        if not pending:break
        new_ip,new_cs,new_sp=pending.pop()
        cpu.reg_write(UC_X86_REG_SP,new_sp)
        cpu.reg_write(UC_X86_REG_CS,new_cs)
        cpu.reg_write(UC_X86_REG_IP,new_ip)
    assert bytes(cpu.mem_read(0xb0000,4000))==sentinel
    if not present:
        assert exitcode==5 and not outports,(exitcode,outports[:5])
        print("PASS compiled 8086 driver rejects missing CGA without I/O writes");return
    assert exitcode==0 and len(graphs)==6,(exitcode,len(graphs),reads,flip,outports[:5],bytes(cpu.mem_read(0xb8000,4)),probe_trace)
    for scale,video in zip((1,1,2,2,4,4),graphs):
        for y in range(200):
            b=0xe4 if (y//scale)&1 else 0x1b
            pixels=[(b>>s)&3 for s in (6,4,2,0)]*(80//scale)
            pixels=[p for p in pixels for _ in range(scale)]
            row=bytes((a<<6)|(b<<4)|(c<<2)|d for a,b,c,d in zip(pixels[::4],pixels[1::4],pixels[2::4],pixels[3::4]))
            pos=(y&1)*8192+(y>>1)*80
            assert video[pos:pos+80]==row,(scale,y)
    assert status[0].startswith(b"NIC NETWORK GRAPHICS / STANDBY")
    assert sum(b"RECEIVING C1 FRAME" in s for s in status)==7
    assert any(b"INVALID FRAME" in s for s in status)
    assert b"SESSION CLOSED" in status[-1]
    print("PASS compiled 8086 C1 parser, CGA controller and both VRAM banks, all scales/compressions, MDA untouched, receive/invalid/closed status")
if __name__=="__main__":
    run(sys.argv[1],True)
    run(sys.argv[1],False)
