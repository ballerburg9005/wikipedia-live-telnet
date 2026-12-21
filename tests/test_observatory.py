import asyncio
import io
import json
import sys
import time
import unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import AsyncMock,patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"telnet-server"),str(ROOT/"tools")]
from PIL import Image
import observatory as o
import weather_station as w
import server
from terminal import Terminal,Keyboard,read_key
from stations import observation_ticks,market_picture,chart_lines,period_points,comparison_series,solar_status

def keys(data,line=False):
    r=asyncio.StreamReader();r.feed_data(data);r.feed_eof()
    k=Keyboard(r);k.line_mode=line;return k
class Wire:
    def __init__(self):self.data=bytearray()
    def write(self,data):self.data.extend(data)
    async def drain(self):pass
    def close(self):pass
    def is_closing(self):return False
    def get_extra_info(self,k,d=None):return d

def png(color):
    data=io.BytesIO();Image.new("RGBA",(256,256),color).save(data,"PNG");return data.getvalue()

def doc():
    times=[f"2026-12-21T{i:02}:00" for i in range(24)]
    return {"timezone":"UTC","current":{"time":times[0],"temperature_2m":5,"wind_speed_10m":10,"wind_direction_10m":270,"wind_gusts_10m":20},"daily":{},
            "hourly":{"time":times,"wind_speed_10m":[10+i for i in range(24)],"wind_gusts_10m":[20+i for i in range(24)],"wind_direction_10m":[270]*24,"precipitation":[0,1]*12}}

class Observatory(unittest.IsolatedAsyncioTestCase):
    def test_index_only_fixed_host_and_valid_paths(self):
        index={"host":o.RADAR_HOST,"radar":{"past":[{"time":100,"path":"/v2/radar/abc"},{"time":200,"path":"/v2/radar/def"},{"time":300,"path":"/v2/radar/../../foo"}]}}
        self.assertEqual(o.parse_radar_index(json.dumps(index)),[(200,"/v2/radar/def"),(100,"/v2/radar/abc")])
        index["host"]="https://example.com"
        with self.assertRaises(ValueError):o.parse_radar_index(json.dumps(index))
    def test_radar_compose_and_coverage(self):
        place=w.Place("Duisburg",51.43,6.76);z=6
        left,top,ww,hh=o.map_geometry(place,z)
        coords=[(x,y) for x in range(left//256,(left+ww-1)//256+1) for y in range(top//256,(top+hh-1)//256+1)]
        rows=[(xy,png((0,120,255,255)),png((0,0,0,0))) for xy in coords]
        raster,missing,coverage=o.compose_radar(place,z,(1797820800,"/v2/radar/test"),rows)
        im=Image.open(io.BytesIO(raster))
        self.assertEqual(im.size,(320,240));self.assertEqual((missing,coverage),(0,0))
        self.assertEqual(im.getpixel((40,60)),(0,120,255))
        self.assertTrue(any(r>180 and g>180 and b>180 for r,g,b in im.crop((150,115,171,135)).getdata()))
        self.assertIsNone(o.compose_radar(place,z,(1797820800,"/v2/radar/test"),[(xy,None,None) for xy in coords]))
        rows[0]=(rows[0][0],None,None)
        self.assertEqual(o.compose_radar(place,z,(1797820800,"/v2/radar/test"),rows)[1:],(1,1))
    def test_wind_field_and_chart(self):
        place=w.Place("Berlin",52.52,13.4);grid=o.wind_grid(place,6)
        self.assertEqual(len(grid),15);self.assertAlmostEqual(grid[7][2],52.52,places=1)
        rows=[{"current":{"time":"2026-12-21T02:00","wind_speed_10m":14,"wind_direction_10m":270}}]*15
        raw,t,n=o.render_wind_field(place,6,grid,rows);self.assertEqual(n,15)
        self.assertEqual(Image.open(io.BytesIO(raw)).size,(320,240))
        chart=o.wind_picture(place,doc());self.assertEqual(Image.open(io.BytesIO(chart)).size,(320,240))
        self.assertIn("W 10/20"," ".join(w.wind_lines(place,doc())))
        self.assertIn("windy.com",w.windy_url(place))
    def test_observatory_native_raster_dimensions(self):
        from media_station import encode_station_picture
        from retro_mono import mono_payload
        raw=o.wind_picture(w.Place("Berlin",52.52,13.4),doc())
        for size,codec,dim in (("tiny","robot24",(160,120)),("full","robot36",(320,240)),("full","jpeg",(320,240)),("huge","pcx",(320,240))):
            result=encode_station_picture(raw,codec,size)
            self.assertTrue(result)
            self.assertEqual(Image.open(io.BytesIO(result)).size,dim)
        self.assertEqual(len(mono_payload(encode_station_picture(raw,"mono","tiny"),"tiny")),508)
    def test_city_qualifier(self):
        raw=json.dumps({"results":[{"name":"Berlin","country":"Germany","country_code":"DE","latitude":52.52,"longitude":13.4},{"name":"Berlin","country":"United States","country_code":"US","latitude":4,"longitude":5}]})
        self.assertEqual(len(w.parse_places(raw,"Germany")),1)
        self.assertEqual(len(w.parse_places(raw,"US")),1)
    async def test_solar_images_even_when_data_api_unavailable(self):
        with patch("stations.fetch",new=AsyncMock(side_effect=asyncio.TimeoutError)):
            result=await solar_status()
        self.assertEqual(len(result),1)
        self.assertGreaterEqual(len(result[0].images),4)
        self.assertTrue(all(url.startswith("https://") for _,url in result[0].images))
    async def test_uppercase_no_arrows_and_line_shortcuts(self):
        k=keys(b"J\r7\rQ\r",True)
        self.assertEqual(await read_key(k),"j")
        self.assertEqual(await read_key(k,("7",)),"7")
        self.assertEqual(await read_key(k),"q")
        k=keys(b"12\r",True)
        self.assertEqual(await read_key(k,("2","7")),"12")
        self.assertEqual(await read_key(k,("2","7")),"\n")
        term=Terminal(Wire(),cols=40,rows=16,profile="dumb")
        self.assertEqual(await server.select_option(["one","two","three"],term,keys(b"J\r"),12,"menu"),1)
        self.assertEqual(await server.select_option(["one","two","three"],term,keys(b"12\x082\x08\r"),12,"menu"),1)
        self.assertEqual(await server.paginate(["one"],term,keys(b"7\rQ\r",True),12,extra_keys={"7":"week"}),"week")
        self.assertNotIn(b"\x1b",term.writer.data)
    async def test_weather_radar_and_wind_no_arrows(self):
        place=w.Place("Berlin, Germany",52.52,13.4)
        term=Terminal(Wire(),cols=40,rows=16,profile="dumb");term.picture_mode="companion";term.picture_codec="mono"
        radar=o.wind_picture(place,doc())
        with patch("weather_station.places",new=AsyncMock(return_value=[place])),patch("weather_station.forecast_document",new=AsyncMock(return_value=doc())),patch("observatory.radar_index",new=AsyncMock(return_value=[(1797820800,"/v2/radar/abc")])),patch("observatory.radar_map",new=AsyncMock(return_value=(radar,0,0))),patch("server.observatory_send",new=AsyncMock()) as send:
            await server.show_weather(term,keys(b"I FQ U TQQ".replace(b" ",b"")),"Berlin",38,12)
        self.assertEqual([x.args[-1] for x in send.await_args_list],["full","tiny"])
        self.assertIn(b"PRECIPITATION RADAR",term.writer.data)
        self.assertIn(b"WIND / PRECIPITATION",term.writer.data)
        self.assertNotIn(b"\x1b",term.writer.data)
    def test_single_stock_trading_axis_no_fake_observations(self):
        t=int(datetime(2026,12,10,14,tzinfo=timezone.utc).timestamp())
        points=[(t+day*86400+i*3600,100+day+i*.2) for day in (0,1,4,5,6,7,8) for i in range(7)]
        meta={"symbol":"STLD","currency":"USD","instrumentType":"EQUITY","nic_interval":"1h"}
        ticks=observation_ticks(points,5,"week")
        self.assertEqual(ticks[0],(0,"10.12"));self.assertEqual(ticks[-1],(1,"18.12"))
        self.assertEqual(period_points(meta,points,"week",intraday=True),points)
        raw=market_picture([(meta,points)],"week","full","gif")
        im=Image.open(io.BytesIO(raw)).convert("RGB")
        # No blank trading-session columns in the trace interior.
        for x in range(38,306):
            self.assertTrue(any(g>100 and g>r*1.12 and g>b*1.07 for r,g,b in (im.getpixel((x,y)) for y in range(29,220))),f"gap at {x}")
        self.assertIn("Trading-time axis"," ".join(chart_lines(meta,points,"week",78,24)))
        other={"symbol":"BTC-USD","instrumentType":"CRYPTOCURRENCY","nic_interval":"1h"}
        crypto=[(t+i*3600,100+i*.01) for i in range(200)]
        aa,bb=comparison_series((meta,points),(other,crypto),"week",intraday=True)
        self.assertGreater(len(bb),len(aa))

if __name__=="__main__":unittest.main()
