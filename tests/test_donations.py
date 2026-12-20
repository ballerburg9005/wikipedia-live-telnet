import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch, AsyncMock

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"telnet-server"),str(ROOT/"tools")]
import donations
from aiohttp.test_utils import TestClient,TestServer
from web_demo import Demo

def key(c="a"): return "sk-or-v1-"+c*64
def metadata(**changes):
    return dict(limit=0,limit_remaining=0,include_byok_in_limit=True,
                free_model_daily_requests={"limit":1000,"remaining":24},**changes)

class DonationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        d=Path(self.temp.name)
        master=d/"master";master.write_bytes(os.urandom(32));master.chmod(0o600)
        self.vault=donations.Vault(d/"keys.sqlite3",master)
    def test_credit_limit(self):
        base=metadata()
        self.assertEqual(donations.key_metadata(base),(1000,24))
        for bad in ({"limit":None},{"limit":1},{"limit_remaining":1},{"include_byok_in_limit":False},{"expires_at":"2000-01-01T00:00:00Z"}):
            with self.assertRaises(donations.DonationError):donations.key_metadata(dict(base,**bad))
        with self.assertRaises(donations.RetryCheck):donations.key_metadata(dict(base,free_model_daily_requests=None))
    def test_encrypted_revoke_budget(self):
        k=key()
        receipt=self.vault.add_verified(k,1000,2)
        self.assertNotIn(k.encode(),self.vault.db.read_bytes())
        self.assertNotIn(receipt.encode(),self.vault.db.read_bytes())
        with self.assertRaises(donations.DonationError):self.vault.add_verified(k,1000,2)
        self.assertEqual(self.vault.status(),{"available_keys":1,"remaining":2})
        ident,found=self.vault.reserve()
        self.assertEqual(found,k)
        self.assertEqual(self.vault.reserve(ident),(ident,k))
        self.assertIsNone(self.vault.reserve())
        self.assertFalse(self.vault.revoke("x"*43))
        self.assertTrue(self.vault.revoke(receipt))
    def test_minute_and_cooldown(self):
        self.vault.add_verified(key(),1000,80)
        now=time.time(); now=int(now)//60*60+2
        for i in range(donations.MAX_PER_MINUTE): self.assertIsNotNone(self.vault.reserve(now=now))
        self.assertIsNone(self.vault.reserve(now=now))
        self.assertIsNotNone(self.vault.reserve(now=now+60))
        self.assertIsNone(self.vault.reserve(now=now+86400))
    def test_provider_selection(self):
        import research
        cfg=research.load_config("/nonexistent")
        cfg.update(API_KEY="primary",CALLS_PER_DAY=0)
        self.vault.add_verified(key(),1000,2)
        with patch("research.donations.get_vault",return_value=self.vault),patch("research.allow_model_call",return_value=False):
            service=research.ResearchService(cfg)
            chosen=service.choose_model_config()
            self.assertEqual(chosen["API_KEY"],key())
            self.assertEqual(chosen["MODEL_NAME"],"openrouter/free")
            self.assertTrue(service.allow_extra(chosen))
            self.assertFalse(service.allow_extra(chosen))
            with self.assertRaises(research.ProviderError):service.choose_model_config()

class DonationWeb(unittest.IsolatedAsyncioTestCase):
    async def test_origin_consent_revoke(self):
        from unittest.mock import Mock
        vault=Mock()
        vault.status.return_value={"available_keys":1,"remaining":24}
        vault.add_verified.return_value="a"*43
        vault.revoke.return_value=True
        with patch("donations.get_vault",return_value=vault),patch("donations.check_key",new=AsyncMock(return_value=(1000,24))) as validate:
            async with TestClient(TestServer(Demo(["https://test.local"]).app())) as client:
                self.assertEqual((await (await client.get("/donations/status")).json())["enabled"],True)
                resp=await client.post("/donations/add",json={"key":key(),"consent":True},headers={"Origin":"http://test.local"})
                self.assertEqual(resp.status,403)
                headers={"Origin":"https://test.local"}
                resp=await client.post("/donations/add",json={"key":key(),"consent":False},headers=headers)
                self.assertEqual(resp.status,400);validate.assert_not_called()
                resp=await client.post("/donations/add",json={"key":key(),"consent":True},headers=headers)
                data=await resp.json()
                self.assertEqual(resp.status,200);self.assertNotIn(key(),str(data))
                resp=await client.post("/donations/revoke",json={"receipt":data["receipt"]},headers=headers)
                self.assertEqual(resp.status,200)
                resp=await client.post("/donations/add",json={"key":key(),"consent":True},headers=headers)
                self.assertEqual(resp.status,429)
