"""DSP regression: actual full-duplex 8 kHz waves through G.711, not string loopback."""
import audioop
import unittest
from modem import Modem

class RoundTrip(unittest.TestCase):
    def test_two_channels(self):
        for mode in ("bell103","v21"):
            for framing in ("8N1","7E1"):
                with self.subTest(mode=mode,framing=framing):
                    a=Modem(mode,answer=True,framing=framing);b=Modem(mode,answer=False,framing=framing)
                    def step(n):
                        for _ in range(n):
                            aa=a.send_audio();bb=b.send_audio()
                            b.receive_audio(audioop.ulaw2lin(audioop.lin2ulaw(aa,2),2))
                            a.receive_audio(audioop.ulaw2lin(audioop.lin2ulaw(bb,2),2))
                    try:
                        step(50);self.assertTrue(a.ready and b.ready)
                        left=b"NIC test\r\n0123456789";right=b"Osborne 1\r\n"
                        a.queue(left);b.queue(right)
                        step(100)
                        self.assertEqual(b.receive_bytes(),left)
                        self.assertEqual(a.receive_bytes(),right)
                    finally:a.close();b.close()
if __name__=="__main__":unittest.main()
