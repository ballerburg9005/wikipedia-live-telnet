import json
import unittest
from unittest.mock import patch, AsyncMock
from retrieval import Source, substack_profile, substack_publications, substack_entries, retrieve

def profile(**changes):
    p={"id":123,"handle":"writer","primaryPublication":{
        "author_id":123,"name":"A newsletter","custom_domain":"example.org","subdomain":"writer"}}
    p.update(changes)
    return '<script type="application/json" id="preloads-json">'+json.dumps({"profile":p})+'</script><footer>Terms of service</footer>'
RSS='''<?xml version="1.0"?><rss version="2.0"><channel><title>A newsletter</title>
<item><title>First actual article</title><link>https://example.org/p/one</link><description>Published actual excerpt</description><pubDate>Mon, 21 Dec 2026 10:00:00 GMT</pubDate></item>
<item><title>Second actual article</title><link>https://example.org/p/two</link><description>Another actual excerpt</description></item></channel></rss>'''
URL="https://substack.com/@writer"

class Substack(unittest.IsolatedAsyncioTestCase):
    def test_publication_is_owned(self):
        self.assertTrue(substack_profile(URL+"/posts"))
        self.assertFalse(substack_profile("https://substack.com.example.org/@writer"))
        self.assertEqual(substack_publications(profile(),URL),[
            ("A newsletter","https://example.org/feed"),("A newsletter","https://writer.substack.com/feed")])
        self.assertFalse(substack_publications(profile(handle="someone"),URL))
        self.assertFalse(substack_publications(profile(primaryPublication={"author_id":999}),URL))
        self.assertFalse(substack_publications(profile(id=None),URL))
    async def test_real_entries_not_footer(self):
        with patch("retrieval.fetch",new_callable=AsyncMock) as fetch:
            fetch.side_effect=[(profile(),URL),(RSS,"https://example.org/feed")]
            records=await retrieve(URL,report_failure=True)
        self.assertEqual([x.title for x in records],["First actual article","Second actual article"])
        self.assertEqual(records[0].url,"https://example.org/p/one")
        self.assertTrue(records[0].snippet_only)
        self.assertTrue(records[0].published)
        self.assertNotIn("Terms of service",records[0].text)
    async def test_no_publication(self):
        result=await substack_entries(None,Source(URL,URL,""),profile(primaryPublication=None),URL)
        self.assertEqual(result[0].kind,"unavailable")
    async def test_custom_domain_homepage(self):
        raw='<html><title>A newsletter</title><link rel="alternate" type="application/rss+xml" href="/feed"><script type="application/json" id="preloads-json">{"pub":{}}</script>substackcdn.com</html>'
        source=Source("https://example.org/","https://example.org/","")
        with patch("retrieval.fetch",new_callable=AsyncMock,return_value=(RSS,"https://example.org/feed")):
            result=await substack_entries(None,source,raw,source.url)
        self.assertEqual(len(result),2)
