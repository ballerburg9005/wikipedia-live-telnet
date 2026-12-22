#!/usr/bin/env python3
"""Real FreeDOS + NE2000 packet-driver TCP test. Run in an isolated container.

Arguments: a writable copy of a bootable FreeDOS floppy, NICNET.EXE,
and the matching Crynwr NE2000.COM. Requires qemu-system-i386 and mtools.
The test makes a private floppy copy; it does not contact the public server.
"""
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time

def main():
    floppy,binary,driver=map(Path,sys.argv[1:4])
    with tempfile.TemporaryDirectory(prefix="nicnet-qemu-") as work:
        root=Path(work)
        disk=root/"boot.img";shutil.copyfile(floppy,disk)
        def fat(command,*args):
            return subprocess.run([command,"-i",str(disk),*map(str,args)],
                                  check=True,capture_output=True)
        for old in ("NICDUAL.COM","FDAUTO.BAT"):
            subprocess.run(["mdel","-i",str(disk),"::"+old],capture_output=True)
        # FLoppy image from the existing FreeDOS laboratory uses FDAUTO.BAT.
        # Specify shell/startup explicitly for this isolated test disk.
        (root/"FDCONFIG.SYS").write_bytes(b"SHELL=A:\\COMMAND.COM A:\\ /P=A:\\FDAUTO.BAT\r\n")
        (root/"MTCP.CFG").write_bytes(b"PACKETINT 0x60\r\nIPADDR 10.0.2.15\r\nNETMASK 255.255.255.0\r\nGATEWAY 10.0.2.2\r\nNAMESERVER 10.0.2.3\r\n")
        server=socket.socket()
        server.bind(("127.0.0.1",0));server.listen(1)
        port=server.getsockname()[1]
        (root/"FDAUTO.BAT").write_bytes((
            "@echo off\r\nNE2000 0x60 3 0x300\r\nSET MTCPCFG=A:\\MTCP.CFG\r\n"
            f"NICNET -sessiontype telnet 10.0.2.2 {port}\r\n"
            f"NICNET -dual -sessiontype telnet 10.0.2.2 {port}\r\n"
            "IF ERRORLEVEL 1 ECHO REFUSED WRONG PRIMARY DISPLAY>A:\\RESULT.TXT\r\n"
            "ECHO QA DONE\r\nPAUSE\r\n").encode("ascii"))
        for path,name in ((binary,"NICNET.EXE"),(driver,"NE2000.COM"),(root/"FDCONFIG.SYS","FDCONFIG.SYS"),
                          (root/"MTCP.CFG","MTCP.CFG"),(root/"FDAUTO.BAT","FDAUTO.BAT")):
            fat("mcopy","-o",path,"::"+name)
        monitor=root/"qmp"
        qemu=subprocess.Popen(["qemu-system-i386","-M","isapc","-cpu","486","-m","16",
            "-display","none","-monitor","none","-qmp",f"unix:{monitor},server=on,wait=off",
            "-drive",f"if=floppy,format=raw,file={disk}","-boot","a","-no-reboot",
            "-netdev","user,id=n1","-device","ne2k_isa,netdev=n1,iobase=0x300,irq=3"],
            stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        try:
            qmp=socket.socket(socket.AF_UNIX)
            for i in range(100):
                try:qmp.connect(str(monitor));break
                except (FileNotFoundError,ConnectionRefusedError):time.sleep(.1)
            else:raise RuntimeError("QEMU monitor not ready")
            f=qmp.makefile("rwb",buffering=0)
            json.loads(f.readline())
            def cmd(name,arguments=None):
                f.write(json.dumps({"execute":name,**({"arguments":arguments} if arguments else {})}).encode()+b"\n")
                while True:
                    line=json.loads(f.readline())
                    if "error" in line:raise RuntimeError(line)
                    if "return" in line:return line["return"]
            cmd("qmp_capabilities")
            def human(command):return cmd("human-monitor-command",{"command-line":command})
            def screen():
                dest=root/"vram.bin"
                cmd("pmemsave",{"val":0xb8000,"size":4000,"filename":str(dest)})
                return dest.read_bytes()[::2]
            server.settimeout(45)
            try:conn,addr=server.accept()
            except socket.timeout:raise RuntimeError("No DOS TCP connection; VGA screen: "+repr(screen()))
            print("PASS actual FreeDOS and NE2000 packet-driver TCP connection")
            with conn:
                conn.settimeout(10)
                # Real Telnet options, plus ANSI clear and cursor positioning.
                conn.sendall(b"\xff\xfd\x18\xff\xfd\x1f\xff\xfb\x01\xff\xfb\x03"
                             b"\x1b[2J\x1b[HNICNET TCP QA\r\nPACKET DRIVER WORKS\r\n"
                             b"ENTER X\r\n")
                for i in range(40):
                    if b"PACKET DRIVER WORKS" in screen():break
                    time.sleep(.25)
                else:raise RuntimeError("Network input not painted: "+repr(screen()))
                human("sendkey x")
                human("sendkey ret")
                received=b""
                while b"x" not in received.lower():received+=conn.recv(1024)
                assert b"\xff\xfb\x18" in received or b"\xff\xfa\x18" in received,received
                print("PASS Telnet negotiation, ANSI DOS display, and physical keyboard path")
            # After normal exit, the same EXE must refuse -dual on this
            # one-adapter VGA guest. A second TCP connection is a failure.
            for i in range(40):
                if b"QA DONE" in screen():break
                time.sleep(.25)
            else:raise RuntimeError("Dual-mode refusal did not return to DOS: "+repr(screen()))
            cmd("quit")
            qemu.wait(timeout=10)
            result=fat("mtype","::RESULT.TXT").stdout
            assert b"REFUSED WRONG PRIMARY DISPLAY" in result,result
            print("PASS -dual refuses a single-adapter color BIOS console")
        finally:
            server.close()
            if qemu.poll() is None:qemu.terminate();qemu.wait(timeout=10)
            if qemu.returncode not in (0,-15):print(qemu.stderr.read().decode(errors="replace"))

if __name__=="__main__":main()
