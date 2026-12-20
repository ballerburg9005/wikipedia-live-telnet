"""300-baud full-duplex Bell 103 / V.21 modem using SpanDSP 0.0.6.

This module accepts and produces 8 kHz, signed 16-bit little-endian PCM.
It has no network code. The byte layer is 8N1 (or optional 7E1).
The caller and answerer occupy distinct frequency bands.
"""
import ctypes as C
from collections import deque
import sys

RATE=8000
FRAME=160
MODES={"bell103":((1070,1270),(2025,2225)),
       "v21":((1180,980),(1850,1650))}
GET_BIT=C.CFUNCTYPE(C.c_int,C.c_void_p)
PUT_BIT=C.CFUNCTYPE(None,C.c_void_p,C.c_int)
class Spec(C.Structure):
    _fields_=[("name",C.c_char_p),("freq_zero",C.c_int),("freq_one",C.c_int),
              ("tx_level",C.c_int),("min_level",C.c_int),("baud_rate",C.c_int)]

def load_spandsp():
    lib=C.CDLL("libspandsp.so.2")
    lib.fsk_tx_init.argtypes=[C.c_void_p,C.POINTER(Spec),GET_BIT,C.c_void_p]
    lib.fsk_rx_init.argtypes=[C.c_void_p,C.POINTER(Spec),C.c_int,PUT_BIT,C.c_void_p]
    lib.fsk_tx_init.restype=lib.fsk_rx_init.restype=C.c_void_p
    for f in (lib.fsk_tx,lib.fsk_rx):
        f.argtypes=[C.c_void_p,C.POINTER(C.c_int16),C.c_int]
        f.restype=C.c_int
    for f in (lib.fsk_tx_free,lib.fsk_rx_free):
        f.argtypes=[C.c_void_p];f.restype=C.c_int
    return lib

class Modem:
    def __init__(self,mode="bell103",answer=True,framing="8N1"):
        if mode not in MODES or framing not in ("8N1","7E1"):
            raise ValueError("Unsupported modem/framing")
        self.lib=load_spandsp()
        self.tx_bits=deque();self.rx_bytes=bytearray()
        self.rx_pos=-1;self.rx_byte=0;self.rx_parity=0
        self.framing=framing;self.data_bits=7 if framing=="7E1" else 8
        self.carrier=False;self.mark_run=0;self.ready=False;self.bad_frames=0
        self.tx_state=self.rx_state=None
        orig,ans=MODES[mode]
        tx,rx=(ans,orig) if answer else (orig,ans)
        self.tx_spec=Spec(b"NIC TX",*tx,-13,-35,30000)
        self.rx_spec=Spec(b"NIC RX",*rx,-13,-35,30000)
        self._get=GET_BIT(self._get_bit);self._put=PUT_BIT(self._put_bit)
        self.tx_state=self.lib.fsk_tx_init(None,C.byref(self.tx_spec),self._get,None)
        self.rx_state=self.lib.fsk_rx_init(None,C.byref(self.rx_spec),0,self._put,None)
        if not self.tx_state or not self.rx_state:
            self.close();raise RuntimeError("Cannot initialize SpanDSP")

    def close(self):
        if self.tx_state:self.lib.fsk_tx_free(self.tx_state);self.tx_state=None
        if self.rx_state:self.lib.fsk_rx_free(self.rx_state);self.rx_state=None

    def _get_bit(self,_):
        return self.tx_bits.popleft() if self.tx_bits else 1

    def queue(self,data):
        if len(self.tx_bits)+10*len(data)>80000:raise BufferError("Modem transmit queue full")
        for value in data:
            bits=[(value>>i)&1 for i in range(self.data_bits)]
            self.tx_bits.extend([0,*bits,*([sum(bits)&1] if self.framing=="7E1" else []),1])

    def _put_bit(self,_,bit):
        if bit<0:
            if bit==-2:self.carrier=True
            elif bit==-1:
                self.carrier=False;self.ready=False
            self.rx_pos=-1;self.mark_run=0
            return
        if not self.carrier:return
        if self.rx_pos<0:
            if bit==1:
                self.mark_run+=1
                if self.mark_run>=30:self.ready=True
            else:
                self.mark_run=0
                if self.ready:self.rx_pos=0;self.rx_byte=0;self.rx_parity=0
            return
        if self.rx_pos<self.data_bits:
            self.rx_byte|=bit<<self.rx_pos;self.rx_parity^=bit;self.rx_pos+=1
        elif self.framing=="7E1" and self.rx_pos==self.data_bits:
            if bit!=self.rx_parity:
                self.bad_frames+=1;self.rx_byte=-1
            self.rx_pos+=1
        else:
            if bit==1 and self.rx_byte>=0:
                if len(self.rx_bytes)<4096:self.rx_bytes.append(self.rx_byte)
            else:self.bad_frames+=1
            self.rx_pos=-1

    def send_audio(self,samples=FRAME):
        if not 1<=samples<=4096:raise ValueError("invalid PCM count")
        out=(C.c_int16*samples)()
        n=self.lib.fsk_tx(self.tx_state,out,samples)
        if n!=samples:raise RuntimeError("Short modem PCM block")
        raw=bytes(out)
        if sys.byteorder!="little":raise RuntimeError("Little-endian host required")
        return raw

    def receive_audio(self,pcm):
        if not pcm or len(pcm)%2 or len(pcm)>8192:raise ValueError("Invalid PCM block")
        amp=(C.c_int16*(len(pcm)//2)).from_buffer_copy(pcm)
        self.lib.fsk_rx(self.rx_state,amp,len(amp))

    def receive_bytes(self):
        out=bytes(self.rx_bytes);self.rx_bytes.clear();return out
