"""Regressions from actual reader feedback (December 2026)."""
import io
import sys
import unittest
from datetime import datetime, timezone, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'telnet-server'),str(ROOT/'tools')]
from test_gateway import Wire,keyboard
from terminal import Terminal,printable
from media_station import reflow_pdf_page,preview_lines
from wiki_service import article_images
from stations import chart_lines
from retrieval import Source
import research,server

class ReaderTests(unittest.IsolatedAsyncioTestCase):
    async def test_footer_exit_newline(self):
        for profile in ('ansi','vt52','dumb'):
            for key in (b'q',b'w',b'\r\n',b'f'):
                wire=Wire(); term=Terminal(wire,profile=profile)
                await server.paginate(['Example'],term,keyboard(key),20,extra_keys={'f':'frame'},extra_hint='f:send')
                term.write('Wiki> ')
                self.assertTrue(wire.data.endswith(b'\r\nWiki> '),wire.data)
    async def test_selection_exit_newline(self):
        wire=Wire();term=Terminal(wire,profile='ansi')
        self.assertEqual(await server.select_option(['first','second'],term,keyboard(b'1\r\n'),20,'Test'),1)
        term.write('Loading...')
        self.assertTrue(wire.data.endswith(b'\r\nLoading...'))
    def test_week_uses_seven_trading_sessions(self):
        first=datetime(2026,12,7,tzinfo=timezone.utc)
        points=[(int((first+timedelta(days=i)).timestamp()),100+i) for i in range(12) if (first+timedelta(days=i)).weekday()<5]
        text='\n'.join(chart_lines({'symbol':'NVDA','instrumentType':'EQUITY'},points,'week',78,20))
        self.assertIn('LAST 7 TRADING SESSIONS',text);self.assertIn('(7 pts)',text)
        self.assertIn('10.12',text);self.assertIn('18.12',text)
        points=[(int((first+timedelta(days=i)).timestamp()),100+i) for i in range(14)]
        text='\n'.join(chart_lines({'symbol':'BTC-USD','instrumentType':'CRYPTOCURRENCY'},points,'week',78,20))
        self.assertIn('7 CALENDAR DAYS',text);self.assertIn('(7 pts)',text)
        self.assertIn('14.12',text);self.assertIn('20.12',text)
    def test_pdf_reflow(self):
        body='Sinomed Pharmaceutical Co., Ltd.) and placed on a column in a ratio of 1:10 of\nsum-silica gel, and\nthen eluted with extraction gasoline.\n\nHPLC analysis\nAn HPLC analysis of the mixture of lactones from fraction 101 showed the\npresence of three main components, 11,13β-dihydrokaratanolide (2).\n\nCompound  Yield\n4         28 mg'
        actual=reflow_pdf_page(body)
        self.assertIn('sum-silica gel, and then eluted',actual)
        self.assertIn('HPLC analysis\nAn HPLC analysis',actual)
        self.assertIn('showed the presence',actual)
        self.assertIn('Compound  Yield\n4         28 mg',actual)
        self.assertIn('11,13beta-dihydrokaratanolide',printable(actual,'ascii'))
        self.assertIn('11,13β-dihydrokaratanolide',printable(actual,'utf-8'))
        self.assertEqual(printable('5 ± 1 µg, 37°C; x ≤ 5','ascii'),'5 +/- 1 ug, 37 degC; x <= 5')
    def test_images_grouped_and_labeled(self):
        html='<div class="mw-parser-output"><figure><img width=200 height=150 src="//thumb.wikimedia.org/wikipedia/commons/thumb/a/a1/Pirate.svg/200px-Pirate.svg.png?utm_source=en.wikipedia.org"><figcaption>Jolly Roger</figcaption></figure><h2>History</h2><figure><img src="//upload.wikimedia.org/wikipedia/commons/thumb/b/b2/Flag.jpg/220px-Flag.jpg" width=220 height=140><figcaption>A historical flag</figcaption></figure><div class="navbox"><img src="//upload.wikimedia.org/wikipedia/commons/a/a3/X.jpg"></div><img src="https://example.org/file.jpg"><img src="//upload.wikimedia.org/wikipedia/commons/thumb/a/a1/Pirate.svg/400px-Pirate.svg.png" width=400 height=300></div>'
        items=article_images(html)
        self.assertEqual([(im.section,im.caption) for im in items],[('Introduction','Jolly Roger'),('History','A historical flag')])
        self.assertTrue(items[0].url.endswith('.svg.png'));self.assertIn('thumb.wikimedia.org',items[0].url)
    async def test_picture_default_off_and_companion_returns(self):
        from PIL import Image
        b=io.BytesIO();Image.new('RGB',(160,100),'black').save(b,format='JPEG');jpeg=b.getvalue()
        self.assertGreaterEqual(len(preview_lines(jpeg,64,18)),14)
        wire=Wire();term=Terminal(wire)
        with patch('server.picture',new=AsyncMock(return_value=jpeg)) as pic:
            await server.show_picture(term,keyboard(b''),'https://example.org/image',78,20,send=True)
            pic.assert_not_awaited();self.assertNotIn(b'BEGIN RNET-JPEG',wire.data)
            await server.show_picture(term,keyboard(b'fq'),'https://example.org/image',78,20,label='Jolly Roger')
            self.assertNotIn(b'BEGIN RNET-JPEG',wire.data);self.assertIn(b'Jolly Roger',wire.data)
            term.picture_mode='companion'
            await server.show_picture(term,keyboard(b'f'),'https://example.org/image',78,20,label='Jolly Roger')
            self.assertIn(b'END RNET-JPEG',wire.data);self.assertNotIn(b'Enter:back ',wire.data.split(b'END RNET-JPEG')[1])
    async def test_document_ai_anchors_and_no_search_on_rate_limit(self):
        config=research.load_config('/nonexistent');config['API_KEY']='fake'
        service=research.ResearchService(config);research.MODEL_CALLS.clear()
        events=[]
        async def emit(k,t=''):events.append((k,t))
        async def stream(*args,**kwargs):
            raise research.RateLimitedError('90')
            yield ''
        data={'new_question':'What is this?', 'article_title':'Jolly Roger','article_url':'https://en.wikipedia.org/wiki/Jolly_Roger','context':'The Jolly Roger is a pirate flag. It was flown by pirates.', 'article_passage':'The pirate flag.'}
        with patch.object(research,'retrieve_evidence',new=AsyncMock(return_value=[])) as web,patch.object(research,'stream_model',side_effect=stream) as model:
            await service.answer(data,emit)
            web.assert_not_awaited();self.assertIsNone(model.call_args.kwargs['tools'])
        result='\n'.join(t for _,t in events)
        self.assertIn('Reading current document',result);self.assertIn('The Jolly Roger is a pirate flag',result);self.assertIn(data['article_url'],result)
