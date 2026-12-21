import json
import unittest
from unittest.mock import patch
from hn_station import ROOT, hn_url, thread_url, parse_hn_list, parse_hn_thread, read_hn, discussion_link
from knowledge import route_query, open_source
from retrieval import Source, parse_feed
from source_index import parse_hn

STORY='<tr class="athing submission" id="123"><td><span class="titleline"><a href="https://example.org/article">Interesting article</a></span></td></tr><tr><td class="subtext"><span class="score">42 points</span><a href="user?id=writer">writer</a><span class="age" title="2026-12-21T12:30:00"></span><a href="item?id=123">8 comments</a></td></tr>'
COMMENT='<tr class="athing comtr" id="124"><td class="ind" indent="2"></td><td><span class="comhead"><a href="user?id=reader">reader</a><span class="age" title="2026-12-21T13:00:00"></span></span><div class="commtext">First paragraph.<p>Second paragraph. <a href="https://example.org/source">Source</a>.</p></div></td></tr>'
LIST='<table>'+STORY+'<tr><td><a class="morelink" href="?p=2">More</a></td></tr></table>'
THREAD='<title>Interesting article | Hacker News</title><table>'+STORY+COMMENT+'</table>'

class HackerNews(unittest.IsolatedAsyncioTestCase):
    def test_routes_and_safety(self):
        self.assertEqual(route_query(":hn ask"),("hn","ask"))
        self.assertEqual(route_query("news.ycombinator.com"),("hn",""))
        self.assertEqual(route_query(ROOT+"/item?id=123"),("hn",ROOT+"/item?id=123"))
        self.assertEqual(hn_url(ROOT+"/news?p=2&goto=evil"),ROOT+"/news?p=2")
        for u in (ROOT+"/vote?id=123",ROOT+"/item?id=../../etc/passwd","http://127.0.0.1/item?id=123","https://news.ycombinator.com.evil.example/item?id=123"):
            self.assertFalse(hn_url(u))

    def test_native_list_and_thread(self):
        items=parse_hn_list(LIST,ROOT+"/news")
        self.assertEqual(len(items),2)
        self.assertEqual(items[0].url,"https://example.org/article")
        self.assertEqual(discussion_link(items[0]),ROOT+"/item?id=123")
        self.assertIn("8 comments",items[0].text)
        self.assertTrue(items[0].published.startswith("2026-12-21"))
        self.assertEqual(items[1].links[0][1],ROOT+"/news?p=2")
        thread=parse_hn_thread(THREAD,ROOT+"/item?id=123")
        self.assertIn("reader",thread.text)
        self.assertIn("First paragraph.",thread.text)
        self.assertIn("Second paragraph.",thread.text)
        self.assertIn(("Comment by reader",ROOT+"/item?id=124"),thread.links)
        self.assertIn(("Open linked article","https://example.org/article"),thread.links)
        self.assertEqual(discussion_link(thread),"")
        self.assertTrue(thread.opened)

    async def test_native_navigation_and_search(self):
        async def fake(session,url,params=None):
            if url==ROOT+"/ask":return LIST,url
            if url==ROOT+"/item?id=123":return THREAD,url
            if url=="https://hn.algolia.com/api/v1/search":
                self.assertEqual(params["query"],"new")
                return '{"hits":[{"objectID":"123","title":"Test","url":"https://example.org/article"}]}',url
            raise AssertionError(url)
        with patch("hn_station.fetch",fake):
            self.assertEqual((await read_hn("ask"))[0].title,"Interesting article")
            self.assertIn("reader",(await read_hn(ROOT+"/item?id=123"))[0].text)
            self.assertEqual((await read_hn("search new"))[0].title,"Test")

    async def test_linked_article_fallback_is_actual_discussion(self):
        source=parse_hn_list(LIST,ROOT+"/news")[0]
        async def unavailable(*a,**kw):raise ValueError("unavailable")
        async def thread(session,url,params=None):return THREAD,url
        with patch("knowledge.fetch",unavailable),patch("hn_station.fetch",thread):
            page=await open_source(source)
        self.assertEqual(page.url,ROOT+"/item?id=123")
        self.assertIn("publisher page unavailable",page.text)
        self.assertIn("reader",page.text)

    def test_missing_hn_date_not_epoch(self):
        self.assertEqual(parse_hn('{"hits":[{"objectID":"123","title":"Test"}]}')[0].published,"")

    def test_nasa_cdata_not_an_xml_declaration(self):
        raw='<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><item><title>Space science</title><link>https://www.nasa.gov/test</link><content:encoded><![CDATA[<!DOCTYPE html><html><p>NASA space news.</p></html>]]></content:encoded></item></channel></rss>'
        self.assertEqual(parse_feed(raw)[0].title,"Space science")
        # A fake CDATA start inside a processing instruction cannot hide a DTD.
        danger='<?test <![CDATA[?><!DOCTYPE rss [<!ENTITY x "x">]><rss><channel><item><title>&x;</title><link>https://example.org/a</link></item></channel></rss>'
        self.assertEqual(parse_feed(danger),[])
        self.assertEqual(parse_feed('<!DOCTYPE rss SYSTEM "file:///etc/passwd"><rss/>'),[])
