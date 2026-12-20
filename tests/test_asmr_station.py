import json
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"telnet-server"))
import asmr_station as a
import server
from terminal import Terminal
from test_gateway import Wire,keyboard

ID="abcdefghijk"
VIDEO=a.Video(ID,"Quiet test","2026-12-20T12:00:00Z")

class ASMR(unittest.IsolatedAsyncioTestCase):
    def test_feed_validates_channel_and_ids(self):
        def entry(channel, ident, title):
            return f"<entry><yt:channelId>{channel}</yt:channelId><yt:videoId>{ident}</yt:videoId><title>{title}</title><published>2026-12-20</published></entry>"
        raw='<feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">'+entry(a.CHANNEL_ID,ID,"Test title")+entry("unrelated",ID,"bad")+entry(a.CHANNEL_ID,"bad","bad")+'</feed>'
        result=a.parse_video_feed(raw)
        self.assertEqual(len(result),1)
        self.assertEqual(result[0].thumbnail,"https://i.ytimg.com/vi/abcdefghijk/hqdefault.jpg")
        with self.assertRaises(ValueError):a.parse_video_feed("<!DOCTYPE feed><feed/>")
    def test_only_exposed_public_track(self):
        track={"baseUrl":"https://www.youtube.com/api/timedtext?v="+ID,"languageCode":"en","kind":"asr"}
        player={"playabilityStatus":{"status":"OK"},"videoDetails":{"videoId":ID},
                "captions":{"playerCaptionsTracklistRenderer":{"captionTracks":[track]}}}
        encode=lambda p:"<script>var ytInitialPlayerResponse = "+json.dumps(p)+";</script>"
        self.assertEqual(a.exposed_caption_track(encode(player),ID),(track,""))
        player["playabilityStatus"]["status"]="LOGIN_REQUIRED"
        self.assertIsNone(a.exposed_caption_track(encode(player),ID)[0])
        player["playabilityStatus"]["status"]="OK"
        track["baseUrl"]="https://169.254.169.254/api/timedtext?v="+ID
        self.assertIsNone(a.exposed_caption_track(encode(player),ID)[0])
    def test_timestamped_bounded_excerpt(self):
        text="<transcript><text start='1.5'>soft tap</text><text start='2'>soft tap</text><text start='65'>"+("hello "*40)+"</text></transcript>"
        sample=a.caption_excerpt(text)
        self.assertEqual(sample[0],"[00:01] soft tap")
        self.assertTrue(sample[1].startswith("[01:05] "))
        self.assertEqual(sum(len(x.split())-1 for x in sample),25)
        self.assertEqual(a.caption_excerpt("<!DOCTYPE a><a/>"),[])
        self.assertEqual(a.caption_excerpt('{"events":[{"tStartMs":12000,"segs":[{"utf8":"[tap]"}]}]}'),["[00:12] [tap]"])
    async def test_unavailable_is_not_faked(self):
        with patch("asmr_station.captions",new=AsyncMock(return_value=("Captions unavailable.",[]))):
            card=await a.video_card(VIDEO)
        self.assertIn("Captions unavailable.",card)
        self.assertIn("(Station-generated text, not video dialogue.)",card)
        self.assertIn(VIDEO.url,card)
    async def test_vintage_reader_thumbnail_and_back(self):
        wire=Wire();term=Terminal(wire,profile="osborne",cols=52,rows=24)
        term.picture_mode="companion"
        with patch("asmr_station.videos",new=AsyncMock(return_value=[VIDEO])),patch(
            "asmr_station.video_card",new=AsyncMock(return_value=["Quiet test","Caption unavailable."])),patch(
            "server.show_picture",new=AsyncMock(return_value=False)) as pic:
            await server.show_asmr(term,keyboard(b"\rfqw"),"",50,20)
        self.assertIn(b"Quiet test",wire.data)
        self.assertEqual(pic.call_args.args[2],VIDEO.thumbnail)
        self.assertTrue(pic.call_args.kwargs["send"])
