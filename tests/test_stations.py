import asyncio
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/'telnet-server'),str(ROOT/'tools')]
import server
from stations import catalog,archive_search,chart_lines,symbol_for,market_query,market_data,stack_answers
from media_station import frame_lines,run_worker,preview_lines,read_pdf,image_links,picture
from picture_receiver import decode_frame
from knowledge import route_query,doi_lookup
from terminal import Terminal
from test_gateway import Wire,keyboard

class StationTests(unittest.IsolatedAsyncioTestCase):
    def test_market_routing(self):
        self.assertEqual(symbol_for('gold'),'GC=F')
        self.assertEqual(market_query('gold price'),'GC=F')
        self.assertEqual(market_query('NVDA stock price'),'NVDA')
        self.assertIsNone(market_query('what is the price of progress'))
        self.assertIsNone(symbol_for('http://localhost'))
        data={'symbol':'NVDA','currency':'USD','shortName':'Test','instrumentType':'EQUITY'}
        for width in (18,38,50,78):
            lines=chart_lines(data,[(1797200000,50),(1797300000,52),(1797400000,51)],'week',width,12)
            self.assertTrue(all(len(x)<=width for x in lines)); self.assertIn('*',''.join(lines));self.assertIn('52.00', ''.join(lines))
        flat=chart_lines(data,[(1797200000,50)],'day',38,12);self.assertIn('*',''.join(flat))
    async def test_market_data_and_toggle(self):
        raw={'chart':{'result':[{'meta':{'symbol':'TEST','currency':'USD'},'timestamp':[1797200000,1797300000,1797400000],'indicators':{'quote':[{'close':[1,None,2]}]}}]}}
        with patch('stations.fetch',new=AsyncMock(return_value=(json.dumps(raw),'https://example.org'))):
            data=await market_data('TEST','week');self.assertEqual(len(data[1]),2)
        wire=Wire();term=Terminal(wire,cols=40,rows=16,profile='dumb')
        with patch('server.market_data',new=AsyncMock(return_value=data)) as f:
            await server.show_market(term,keyboard(b'dvq'),'TEST',38,12)
            self.assertEqual([a.args[1] for a in f.await_args_list],['week','day','week'])
            self.assertNotIn(b'\x1b',wire.data)
    async def test_catalog_public_api(self):
        xml='<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Computer Science</title><summary>Archive</summary><updated>2026-10-01</updated><tags>_ftindex:yes</tags><link type="text/html" href="https://browse.library.kiwix.org/content/cs.stackexchange.com_en_all_2026-10"/></entry><entry><title>Bad</title><link type="text/html" href="http://127.0.0.1/content/x"/></entry></feed>'
        with patch('stations.fetch',new=AsyncMock(return_value=(xml,'https://library.kiwix.org'))):
            result=await catalog('science');self.assertEqual(result[0][1],'cs.stackexchange.com_en_all_2026-10');self.assertEqual(len(result),1)
        with patch('stations.fetch',side_effect=[('<title>Access confirmation</title>','https://browse.library.kiwix.org/search'),(json.dumps({'items':[{'title':'Turing machine','link':'https://cs.stackexchange.com/questions/123','body':'<p>Body</p>'}]}),'https://api.stackexchange.com')]):
            res=await archive_search(result[0][1],'turing');self.assertIn('live, not the Kiwix snapshot',res[0].text);self.assertIn('Body',res[0].text);self.assertEqual(res[0].links[0][1],':seanswers cs 123')
        with patch('stations.fetch',new=AsyncMock(return_value=(json.dumps({'items':[{'answer_id':321,'is_accepted':True,'score':4,'body':'<p>Actual answer</p>','owner':{'display_name':'Researcher'}}]}),'https://api.stackexchange.com'))):
            answers=await stack_answers('cs 123');self.assertIn('Accepted',answers[0].title);self.assertIn('Actual answer',answers[0].text)
    async def test_access_check_easy_retries(self):
        wire=Wire();term=Terminal(wire)
        with patch('server.secrets.randbelow',side_effect=[2,3,0,5,2,1]):
            self.assertTrue(await server.access_check(term,keyboard(b'wrong\r\n101\r\n')))
        self.assertIn(b'105 - 4 = ',wire.data)
    async def test_chat_followup_transcript(self):
        wire=Wire();term=Terminal(wire,cols=80,rows=24,profile='dumb')
        with patch('server.stream_ai_with_spinner_and_interrupts',new=AsyncMock(side_effect=[('Answer one',False,False),('Answer two',False,False)])) as ai:
            result=await server.show_ai_conversation_overlay({},term,keyboard(b'\r\nfollow up\r\nbqq'),'',0,'x',78,20,initial_question='first')
        self.assertFalse(result);self.assertEqual(ai.await_args_list[1].args[1],'follow up');self.assertIn(b'Answer one',wire.data);self.assertIn(b'Answer two',wire.data)
    def test_pdf_and_doi_route(self):
        self.assertEqual(route_query('https://arxiv.org/pdf/1706.03762')[0],'pdf')
        self.assertEqual(route_query(':doi 10.1234/test'),('doi','10.1234/test'))
    async def test_pdf_extraction(self):
        stream=b'BT /F1 24 Tf 40 100 Td (Research terminal PDF) Tj ET'
        objs=[b'<< /Type /Catalog /Pages 2 0 R >>',b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',b'<< /Length '+str(len(stream)).encode()+b' >>\nstream\n'+stream+b'\nendstream']
        data=b'%PDF-1.4\n';offsets=[]
        for i,obj in enumerate(objs,1):
            offsets.append(len(data));data+=f'{i} 0 obj\n'.encode()+obj+b'\nendobj\n'
        xref=len(data);data+=b'xref\n0 6\n0000000000 65535 f \n'+b''.join(f'{off:010d} 00000 n \n'.encode() for off in offsets)+f'trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n'.encode()
        from media_station import _pdf_cache
        _pdf_cache.clear()
        with patch('media_station.download',new=AsyncMock(return_value=(data,'https://example.org/test.pdf'))) as download:
            results=await read_pdf('https://example.org/test.pdf')
            self.assertEqual(len(results[0].images),1)
            rendered=await picture(results[0].images[0][1],huge=True)
            self.assertIsNotNone(rendered)
            robot=await picture(results[0].images[0][1],codec="robot36")
            self.assertIsNotNone(robot)
            self.assertEqual(download.await_count,1)
            from PIL import Image
            with Image.open(io.BytesIO(robot)) as im:self.assertGreater(im.width,160)
            with Image.open(io.BytesIO(rendered)) as im:self.assertGreater(im.width,160)
        self.assertIn('Research terminal PDF',results[0].text)
    async def test_image_worker_roundtrip(self):
        from PIL import Image
        original=io.BytesIO();Image.new('RGB',(500,400),(20,70,200)).save(original,format='PNG')
        out=await run_worker(original.getvalue(),'image')
        frame='\r\n'.join(frame_lines(out,38));self.assertEqual(decode_frame(frame),out)
        with Image.open(io.BytesIO(out)) as im:self.assertLessEqual(im.width,160);self.assertLessEqual(im.height,120)
        self.assertTrue(preview_lines(out,38,12));self.assertLessEqual(len(out),12000)
        with self.assertRaises(ValueError):decode_frame(frame.replace('END RNET-JPEG','END BROKEN'))
    def test_images_public_only(self):
        self.assertEqual(image_links('<article><img src="http://127.0.0.1/x.jpg"><img alt="Star" src="/x.jpg"></article>','https://example.org'),[('Star','https://example.org/x.jpg')])
