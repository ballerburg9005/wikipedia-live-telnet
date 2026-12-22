#!/usr/bin/env python3
"""Offline physical UART acceptance fixture for the NIC binaries.

Run on the actual serial gateway, not inside a browser. This exercises the
real cable, UART and vintage binary without depending on network providers.
"""
import argparse
import base64
import binascii
import hashlib
import struct
import time

def fixture(codec):
    if codec=="mono":
        width,height=160,100
        pixels=bytes(sum(1<<(7-k) for k in range(8)
                         if ((x*8+k)//20+y//20)%2)
                     for y in range(height) for x in range(width//8))
        head=struct.pack(">2sHH",b"M1",width,height)
        tag="M1"
    elif codec=="cga":
        width,height=160,100
        # The real four-color CGA palette, vertical bars; horizontal
        # graduation on alternating bands exposes interleaved bank errors.
        pixels=bytes(sum((((x*4+k)//40+(y//10)%2)%4)<<(6-2*k)
                         for k in range(4))
                     for y in range(height) for x in range(width//4))
        head=b"C1\x02\x00"
        tag="CGA"
    else:
        raise ValueError("Unknown picture fixture")
    crc=binascii.crc_hqx(pixels,binascii.crc_hqx(head,0xffff))
    return tag,head+struct.pack(">H",crc)+pixels

def frame_wire(codec):
    tag,payload=fixture(codec)
    b64=base64.b64encode(payload)
    head=f"BEGIN RNET-{tag} {len(payload)} {hashlib.sha256(payload).hexdigest()}\r\n".encode("ascii")
    return head+b"\r\n".join(b64[i:i+32] for i in range(0,len(b64),32))+f"\r\nEND RNET-{tag}\r\n".encode("ascii")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device",required=True)
    parser.add_argument("--baud",type=int,default=300)
    parser.add_argument("--format",choices=("text","mono","cga"),default="text")
    parser.add_argument("--rtscts",action="store_true",help="Only if both ends use wired hardware flow control")
    args=parser.parse_args()
    import serial
    with serial.Serial(args.device,args.baud,timeout=.25,write_timeout=20,rtscts=args.rtscts) as port:
        def send(data):
            for i in range(0,len(data),32):
                if port.write(data[i:i+32])!=len(data[i:i+32]):
                    raise IOError("Short UART write")
                port.flush()
        input("Start the native terminal on the vintage machine, set matching 8N1, then press Enter here: ")
        port.reset_input_buffer()
        send(b"\r\nNIC native serial check\r\n0123456789 ABCDEFGHIJKLMNOPQRSTUVWXYZ\r\nType X on the vintage keyboard.\r\n")
        deadline=time.monotonic()+60
        while time.monotonic()<deadline:
            if port.read(1) in (b"X",b"x"):break
        else:
            raise SystemExit("No X received; check wiring, modem/flow control, baud and client setup.")
        print("PASS: physical UART keyboard return path.")
        send(b"Keyboard received.\r\n")
        if args.format!="text":
            print("Sending known picture at actual UART speed; inspect the vintage display/file.")
            send(frame_wire(args.format))
        send(b"\r\nEnd of native serial check.\r\n")
        print("Check both lines of text. Mono: 160x100 checkerboard; CGA: four vertical color bars with alternating horizontal bands. Save PBM if the client has that feature. A visible result must be verified by the operator.")

if __name__=="__main__":
    main()
