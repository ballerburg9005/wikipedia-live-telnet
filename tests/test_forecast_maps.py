"""Model timeline, raster resolution, letter-only navigation and low-data JPEG."""
import asyncio,io,sys,unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import AsyncMock,patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"telnet-server"),str(ROOT/"tools")]
from PIL import Image,ImageDraw
import observatory as o
from weather_station import Place
from media_station import encode_station_picture,run_worker,frame_lines,wikimedia_detail_url
from picture_receiver import decode_frame_packet
from terminal import Terminal,Keyboard
import server

def fixture():
    # A moving narrow precipitation band; both frames have the same fixed
    # cloud/rain scale, west wind and one entirely missing location.
    rows=[]
    for i in range(o.MODEL_COLS*o.MODEL_ROWS):
        x=i%o.MODEL_COLS
        rows.append({"hourly":{"time":["2026-12-21T11:00","2026-12-21T12:00","2026-12-21T13:00"],
           "precipitation":[0,3 if x<3 else 0,3 if 3<=x<6 else 0],"cloud_cover":[60,85,60],"wind_speed_10m":[15]*3,"wind_direction_10m":[270]*3}})
    rows[0]={}
    return rows

class Wire:
    def __init__(self):self.data=bytearray()
    def write(self,data):self.data.extend(data)
    async def drain(self):pass
    def close(self):pass
    def is_closing(self):return False
    def get_extra_info(self,k,d=None):return d
def keys(data,line=False):
    r=asyncio.StreamReader();r.feed_data(data);r.feed_eof();k=Keyboard(r);k.line_mode=line;return k

class ForecastMaps(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.place=Place("Berlin, Germany",52.52,13.4)
        self.grid=o.forecast_grid(self.place,6)
        self.frames=o.parse_forecast_grid(fixture(),self.grid,datetime(2026,12,21,11,30,tzinfo=timezone.utc))
    def test_alignment_and_rain_motion_no_fake_missing(self):
        self.assertEqual(len(self.grid),45);self.assertEqual(len(self.frames),2)
        self.assertTrue(self.frames[0][0].endswith("12:00"));self.assertEqual(self.frames[0][1][0],(None,)*4)
        a,seen,n=o.compose_forecast(self.place,6,self.frames[0])
        b,_,_=o.compose_forecast(self.place,6,self.frames[1],False)
        self.assertEqual(seen,44);self.assertEqual(n,14)
        im=Image.open(io.BytesIO(a));im2=Image.open(io.BytesIO(b))
        self.assertEqual(im.size,(320,240));self.assertNotEqual(im.getpixel((75,150)),im2.getpixel((75,150)))
        self.assertTrue(o.rain_color(.01) is None);self.assertNotEqual(o.rain_color(.2),o.rain_color(3))
        self.assertEqual(o.compose_forecast(self.place,6,self.frames[0],False)[2],0)
    def test_hd_generated_frame_is_native_resolution(self):
        a,_,_=o.compose_forecast(self.place,6,self.frames[0],True,2)
        self.assertEqual(Image.open(io.BytesIO(a)).size,(640,480))
        jpeg=encode_station_picture(a,"jpeg","huge")
        self.assertIsNotNone(jpeg);self.assertLessEqual(len(jpeg),48000)
        self.assertEqual(Image.open(io.BytesIO(jpeg)).size,(640,480))
        self.assertEqual(decode_frame_packet("\r\n".join(frame_lines(jpeg)).encode())[1],jpeg)
        webp=encode_station_picture(a,"webp","huge")
        self.assertEqual(webp[12:16],b"VP8L")
        self.assertLess(len(webp),len(jpeg))
        self.assertEqual(Image.open(io.BytesIO(webp)).convert("RGB").tobytes(),Image.open(io.BytesIO(a)).convert("RGB").tobytes())
    async def test_native_explicit_send_vs_web_auto_follow(self):
        for inline,cmd,expected in [(False,b"F\rN\rU\rQ\r",1),(True,b"FNUQ",3)]:
            term=Terminal(Wire(),cols=40,rows=16,profile="ansi" if inline else "dumb")
            term.picture_mode="companion";term.picture_codec="jpeg";term.inline_pictures=inline
            with patch("observatory.forecast_grid_frames",new=AsyncMock(return_value=self.frames)),patch("server.observatory_send",new=AsyncMock()) as send:
                await server.show_model_map(term,keys(cmd,not inline),self.place,38,12)
            self.assertEqual(send.await_count,expected)
            self.assertIn(b"CLOUD / PRECIPITATION FORECAST",term.writer.data)
            self.assertIn(b"13:00",term.writer.data)
    async def test_picture_worker_web_hd_and_legacy_size(self):
        im=Image.new("RGB",(1024,768),"#213244");d=ImageDraw.Draw(im)
        for x in range(0,1024,30):d.line((x,0,1024-x,768),fill="#f7e9bc",width=2)
        buf=io.BytesIO();im.save(buf,"PNG")
        for kind,expect in [("image",(160,120)),("image-huge",(320,240)),("image-web",(320,240)),("image-web-huge",(640,480))]:
            data=await run_worker(buf.getvalue(),kind)
            self.assertEqual(Image.open(io.BytesIO(data)).size,expect)
            self.assertLessEqual(len(data),48000)
    def test_market_graph_hd_is_native_and_bounded(self):
        from stations import market_picture
        base=int(datetime(2026,12,10,tzinfo=timezone.utc).timestamp())
        meta={"symbol":"BTC-USD","currency":"USD","instrumentType":"CRYPTOCURRENCY","nic_interval":"1h"}
        data=[(meta,[(base+i*3600,100+i*.2+(i%7)) for i in range(153)])]
        jpg=market_picture(data,"week","huge","jpeg",True)
        self.assertIsNotNone(jpg)
        self.assertEqual(Image.open(io.BytesIO(jpg)).size,(640,480))
        for size in ("full","huge"):
            w=market_picture(data,"week",size,"webp",True)
            j=market_picture(data,"week",size,"jpeg",True)
            self.assertEqual(w[12:16],b"VP8L")
            self.assertLess(len(w),len(j))
            self.assertEqual(Image.open(io.BytesIO(w)).size,(640,480) if size=="huge" else (320,240))
        self.assertLessEqual(len(jpg),48000)
    def test_only_wikimedia_thumbnail_upgraded(self):
        url="https://upload.wikimedia.org/wikipedia/commons/thumb/a/ab/Foo.jpg/220px-Foo.jpg"
        self.assertTrue(wikimedia_detail_url(url,True).endswith("/960px-Foo.jpg"))
        foreign=url.replace("upload.wikimedia.org","example.org")
        self.assertEqual(wikimedia_detail_url(foreign,True),foreign)
if __name__=="__main__":unittest.main()
