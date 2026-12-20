import base64,binascii,hashlib,struct,sys
def frame(w,h,corrupt=False):
    data=bytes([0xaa,0x55])*(w*h//16)
    hdr=struct.pack(">2sHH",b"M1",w,h)
    crc=binascii.crc_hqx(hdr+data,65535)^int(corrupt)
    packet=hdr+struct.pack(">H",crc)+data
    enc=base64.b64encode(packet)
    return b"BEGIN RNET-M1 %d %s\r\n"%(len(packet),hashlib.sha256(packet).hexdigest().encode())+b"\r\n".join(enc[i:i+32] for i in range(0,len(enc),32))+b"\r\nEND RNET-M1\r\n"
sys.stdout.buffer.write(frame(80,50) if "--cpm" in sys.argv else b"x"+frame(80,50)+frame(160,100,True)+frame(160,100)+frame(320,200)+b"x")
