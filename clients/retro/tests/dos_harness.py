"""Run NICDOS.COM in real-mode x86 Unicorn with modelled BIOS and 8250."""
import sys
from pathlib import Path
from unicorn import Uc, UC_ARCH_X86, UC_MODE_16, UC_HOOK_INTR, UC_HOOK_INSN
from unicorn.x86_const import (UC_X86_REG_AX, UC_X86_REG_BX, UC_X86_REG_CS,
    UC_X86_REG_DS, UC_X86_REG_SS, UC_X86_REG_SP, UC_X86_REG_IP,
    UC_X86_REG_EFLAGS, UC_X86_INS_IN, UC_X86_INS_OUT)


def run(path, setup=b"131"):
    cpu=Uc(UC_ARCH_X86, UC_MODE_16)
    cpu.mem_map(0,0x100000)
    cpu.mem_write(0x400,b"\xf8\x03") # BIOS COM1 base
    cpu.mem_write(0x10100,Path(path).read_bytes())
    for reg,value in [(UC_X86_REG_CS,0x1000),(UC_X86_REG_DS,0x1000),
                      (UC_X86_REG_SS,0x1000),(UC_X86_REG_SP,0xfffe),
                      (UC_X86_REG_IP,0x100)]:
        cpu.reg_write(reg,value)
    keys=list(setup)
    incoming=list(b"HELLO FROM NIC\r\n")
    sent=bytearray();screen=bytearray();exitcode=[]
    initial=[12,0,0,0x1b,8,0,0,0]
    uart=initial[:];initial_ier=1;ier=initial_ier
    ready=False;launched=False;quit_sent=False;divisors=[]
    def interrupt(c,n,_):
        nonlocal ready,launched,quit_sent
        ax=c.reg_read(UC_X86_REG_AX);ah=ax>>8;al=ax&255
        if n==0x10 and ah==0x0f:
            c.reg_write(UC_X86_REG_AX,0x5003)
            c.reg_write(UC_X86_REG_BX,0)
        elif n==0x10 and ah==0x0e:
            screen.append(al)
            if b"local menu." in screen:ready=True
        elif n==0x16:
            if ready and not launched:keys.extend(b"Wiki\r");launched=True
            if ready and launched and not keys and not incoming and sent==b"Wiki\r" and not quit_sent:
                keys.extend([24,ord("Q")]);quit_sent=True
            flags=c.reg_read(UC_X86_REG_EFLAGS)
            if ah==1:
                c.reg_write(UC_X86_REG_EFLAGS,(flags&~0x40) if keys else (flags|0x40))
                if keys:c.reg_write(UC_X86_REG_AX,keys[0])
            elif ah==0:
                assert keys,"BIOS blocking key read with no input"
                c.reg_write(UC_X86_REG_AX,keys.pop(0))
            else:raise AssertionError(("Keyboard call",ah))
        elif n==0x21 and ah==0x4c:
            exitcode.append(al);c.emu_stop()
        else:raise AssertionError(("Unexpected interrupt",n,ax))
    def port_in(c,port,size,_):
        reg=port-0x3f8
        assert size==1 and 0<=reg<8
        if reg==5:return 0x20|(1 if ready and incoming else 0)
        if reg==6:return 0x10
        if reg==0 and not uart[3]&0x80:return incoming.pop(0) if ready and incoming else 0
        if reg==1 and not uart[3]&0x80:return ier
        return uart[reg]
    def port_out(c,port,size,value,_):
        nonlocal ier
        reg=port-0x3f8
        assert size==1 and 0<=reg<8
        if reg==0 and not uart[3]&0x80:sent.append(value)
        elif reg==1 and not uart[3]&0x80:ier=value
        else:
            uart[reg]=value
            if reg==3 and value==3:divisors.append(uart[0]+256*uart[1])
    cpu.hook_add(UC_HOOK_INTR,interrupt)
    cpu.hook_add(UC_HOOK_INSN,port_in,None,1,0,UC_X86_INS_IN)
    cpu.hook_add(UC_HOOK_INSN,port_out,None,1,0,UC_X86_INS_OUT)
    cpu.emu_start(0x10100,0x20000,count=2000000)
    if setup==b"131":
        assert exitcode==[0] and sent==b"Wiki\r", (exitcode,sent)
        assert b"HELLO FROM NIC" in screen
        assert 96 in divisors,divisors
        assert uart[:5]==initial[:5] and ier==initial_ier,(uart,ier)
        print("PASS real-mode DOS binary / 1200 baud / bidirectional UART / restored registers")
    else:
        assert exitcode==[1] and not sent
        print("PASS missing COM port refused")


if __name__=="__main__":
    run(sys.argv[1]);run(sys.argv[1],b"4")
