import json
import sys
import unittest
import tempfile
import os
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
            card=await a.video_card(a.Video(ID,"Quiet test","2026-12-20",("[00:00] Introduction",)))
            empty=await a.video_card(VIDEO)
        self.assertIn("Captions unavailable.",card)
        self.assertIn("Source chapter notes (not spoken subtitles):",card)
        self.assertIn("[00:00] Introduction",card)
        self.assertIn("No accessible captions or publisher chapter notes.",empty)
        self.assertNotIn("Station-generated"," ".join(card))
        self.assertIn(VIDEO.url,card)
    def test_publisher_chapters(self):
        self.assertEqual(a.publisher_chapters("Intro sentence.\n0:00 Introduction\n12:35 - Tapping\n03:99 Invalid\n1:04:12 Outro"),
                         ("[0:00] Introduction","[12:35] Tapping","[1:04:12] Outro"))
    def test_exposed_transcript_control(self):
        control={"commandMetadata":{"webCommandMetadata":{"apiUrl":"/youtubei/v1/get_transcript"}},"getTranscriptEndpoint":{"params":"abc123=="}}
        payload={"currentVideoEndpoint":{"watchEndpoint":{"videoId":ID}},"contents":{"videoDescriptionTranscriptSectionRenderer":{"button":control}}}
        cfg={"INNERTUBE_API_KEY":"a"*32,"INNERTUBE_CONTEXT":{"client":{"clientName":"WEB","clientVersion":"2.20261220.00.00"}}}
        html=lambda: "var ytInitialData = "+json.dumps(payload)+";ytcfg.set("+json.dumps(cfg)+");"
        self.assertIsNotNone(a.exposed_transcript_request(html(),ID))
        self.assertIsNone(a.exposed_transcript_request(html(),"zyxwvutsrqp"))
        control["commandMetadata"]["webCommandMetadata"]["apiUrl"]="/other"
        self.assertIsNone(a.exposed_transcript_request(html(),ID))
        self.assertIsNone(a.exposed_transcript_request("<html>sign in</html>",ID))
    async def test_authorized_operator_captions(self):
        with tempfile.TemporaryDirectory() as d,patch.dict(os.environ,{"ASMR_CAPTION_DIR":d}):
            f=Path(d)/(ID+".srt")
            f.write_text("1\n00:00:02,000 --> 00:00:04,000\nGenuine imported caption.\n",encoding="utf-8")
            self.assertEqual(a.authorized_captions(VIDEO),["[00:02] Genuine imported caption."])
            card=await a.video_card(VIDEO)
            self.assertIn("Operator-supplied authorized captions:",card)
            self.assertIn("[00:02] Genuine imported caption.",card)
            f.unlink()
            f.symlink_to(Path(d)/"other.srt")
            (Path(d)/"other.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nWrong file\n")
            self.assertEqual(a.authorized_captions(VIDEO),[])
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
