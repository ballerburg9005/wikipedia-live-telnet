"""Opt-in, zero-credit OpenRouter donations. No secrets in Telnet or logs.

The master key is a separate, operator-provisioned 32-byte file. SQLite stores
only AES-GCM ciphertext and bounded quota bookkeeping, with mode-0600 files.
No management credentials, paid models, or arbitrary provider URLs are accepted.
"""
import asyncio
from contextlib import contextmanager
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import time
from datetime import datetime, timezone
from functools import lru_cache

import aiohttp

KEY_RE = re.compile(r"sk-or-v1-[0-9a-f]{64}", re.I)
RECEIPT_RE = re.compile(r"[A-Za-z0-9_-]{43}")
KEY_ENDPOINT = "https://openrouter.ai/api/v1/key"
CHAT_ENDPOINT = "https://openrouter.ai/api/v1/chat/completions"
MAX_KEYS = 48
CHECK_INTERVAL = 6 * 3600
RECHECK_RETRY = 15 * 60
MAX_PER_MINUTE = 12

class DonationError(Exception):
    """Fixed human-readable errors; never include vendor response/key."""

class RetryCheck(DonationError):
    pass

def day_of(now=None):
    return int(time.time() if now is None else now)//86400

def key_metadata(meta, now=None):
    """Require provider-confirmed exact zero credit and real free quota."""
    now = time.time() if now is None else now
    if not isinstance(meta,dict):raise DonationError("Key metadata unavailable.")
    zero=lambda value:type(value) in (int,float) and value==0
    if not zero(meta.get("limit")) or not zero(meta.get("limit_remaining")):
        raise DonationError("Set the key credit limit to exactly USD 0, not unlimited.")
    # Count BYOK usage against the zero limit as well. This prevents a donated
    # key from unintentionally drawing on the account's own model-provider key.
    if meta.get("include_byok_in_limit") is not True:
        raise DonationError("Enable counting BYOK usage toward this key's limit.")
    expiry=meta.get("expires_at")
    if expiry:
        try:
            date=datetime.fromisoformat(str(expiry).replace("Z","+00:00"))
            if date.tzinfo is None:date=date.replace(tzinfo=timezone.utc)
            if date.timestamp()<=now:raise DonationError("Key has expired.")
        except (ValueError,TypeError,OverflowError):raise DonationError("Key expiry could not be verified.") from None
    quota=meta.get("free_model_daily_requests") or {}
    if not isinstance(quota,dict) or type(quota.get("limit")) is not int or type(quota.get("remaining")) is not int:
        raise RetryCheck("OpenRouter did not report the free-request allowance.")
    limit,remaining=quota["limit"],quota["remaining"]
    if not 0<=remaining<=limit or not 1<=limit<=100000:
        raise RetryCheck("OpenRouter allowance could not be verified.")
    return min(limit,1000),min(remaining,1000)

async def check_key(key):
    if not isinstance(key,str) or not KEY_RE.fullmatch(key):
        raise DonationError("Use a new dedicated OpenRouter inference API key.")
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=9),trust_env=False) as session:
            async with session.get(KEY_ENDPOINT,headers={"Authorization":"Bearer "+key},allow_redirects=False) as response:
                if response.status in (401,403):raise DonationError("Key is invalid, disabled or revoked.")
                if response.status!=200:raise RetryCheck("OpenRouter is temporarily unavailable.")
                raw=bytearray()
                async for chunk in response.content.iter_chunked(8192):
                    raw.extend(chunk)
                    if len(raw)>32768:raise RetryCheck("Unexpected key metadata response.")
        return key_metadata(json.loads(raw).get("data"))
    except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,TypeError,AttributeError):
        raise RetryCheck("Key validation temporarily unavailable.") from None

def _private_file(path,create=False):
    """Reject symlinks, non-regular files, wrong owner and broad permissions."""
    path=Path(path)
    if create:
        try:
            fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
            os.close(fd)
        except FileExistsError:pass
    st=path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.geteuid() or st.st_mode&0o077:
        raise PermissionError("Donation vault requires owner-only files.")

class Vault:
    def __init__(self,db,master):
        from Crypto.Cipher import AES
        self.aes=AES
        self.db=Path(db)
        d=self.db.parent.lstat()
        if not stat.S_ISDIR(d.st_mode) or d.st_uid!=os.geteuid() or d.st_mode&0o077:
            raise PermissionError("Donation directory must be owner-only.")
        _private_file(master)
        fd=os.open(master,os.O_RDONLY|os.O_NOFOLLOW)
        with os.fdopen(fd,"rb") as f:self.master=f.read(33)
        if len(self.master)!=32:raise ValueError("Invalid vault master key.")
        _private_file(self.db,create=True)
        with self.connect() as c:
            c.execute("""CREATE TABLE IF NOT EXISTS donations(
                id TEXT PRIMARY KEY, encrypted BLOB NOT NULL,
                receipt TEXT NOT NULL UNIQUE, checked REAL NOT NULL,
                day INTEGER NOT NULL, quota INTEGER NOT NULL, remaining INTEGER NOT NULL,
                window INTEGER NOT NULL DEFAULT 0, minute_count INTEGER NOT NULL DEFAULT 0,
                cooldown REAL NOT NULL DEFAULT 0, last_used REAL NOT NULL DEFAULT 0,
                next_check REAL NOT NULL)""")

    @contextmanager
    def connect(self):
        c=sqlite3.connect(str(self.db),timeout=3)
        try:
            c.execute("PRAGMA secure_delete=ON")
            with c:yield c
        finally:c.close()

    def digest(self,label,value):
        return hmac.new(self.master,(label+"\0"+value).encode("ascii"),hashlib.sha256).hexdigest()

    def seal(self,key,ident):
        cipher=self.aes.new(self.master,self.aes.MODE_GCM,nonce=secrets.token_bytes(12))
        cipher.update(("NIC donor v1 "+ident).encode("ascii"))
        cipher_text,tag=cipher.encrypt_and_digest(key.encode("ascii"))
        return cipher.nonce+tag+cipher_text

    def unseal(self,blob,ident):
        cipher=self.aes.new(self.master,self.aes.MODE_GCM,nonce=blob[:12])
        cipher.update(("NIC donor v1 "+ident).encode("ascii"))
        key=cipher.decrypt_and_verify(blob[28:],blob[12:28]).decode("ascii")
        if not KEY_RE.fullmatch(key):raise ValueError("Invalid vault entry.")
        return key

    def add_verified(self,key,quota,remaining):
        if not KEY_RE.fullmatch(key):raise DonationError("Invalid inference key.")
        ident=self.digest("key",key)
        receipt=secrets.token_urlsafe(32)
        now=time.time()
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            if c.execute("SELECT 1 FROM donations WHERE id=?",(ident,)).fetchone():
                raise DonationError("This key is already registered. Revoke it at OpenRouter if needed.")
            if c.execute("SELECT COUNT(*) FROM donations").fetchone()[0]>=MAX_KEYS:
                raise DonationError("Donation pool is full.")
            c.execute("INSERT INTO donations(id,encrypted,receipt,checked,day,quota,remaining,next_check) VALUES(?,?,?,?,?,?,?,?)",
                      (ident,self.seal(key,ident),self.digest("receipt",receipt),now,day_of(now),quota,remaining,now+CHECK_INTERVAL))
        return receipt

    def revoke(self,receipt):
        if not isinstance(receipt,str) or not RECEIPT_RE.fullmatch(receipt):return False
        with self.connect() as c:
            return c.execute("DELETE FROM donations WHERE receipt=?",(self.digest("receipt",receipt),)).rowcount==1

    def reserve(self,ident=None,now=None):
        """Atomically reserve one free request from a fresh, consented key."""
        now=time.time() if now is None else now;window=int(now)//60
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            q="""SELECT id,encrypted,window,minute_count FROM donations
                 WHERE checked>=? AND day=? AND cooldown<=? AND remaining>0
                 AND (window<>? OR minute_count<?)"""
            args=[now-CHECK_INTERVAL,day_of(now),now,window,MAX_PER_MINUTE]
            if ident:q+=" AND id=?";args.append(ident)
            row=c.execute(q+" ORDER BY last_used,id LIMIT 1",args).fetchone()
            if not row:return None
            try:key=self.unseal(row[1],row[0])
            except (ValueError,TypeError,UnicodeError):
                c.execute("DELETE FROM donations WHERE id=?",(row[0],));return None
            c.execute("UPDATE donations SET remaining=remaining-1,window=?,minute_count=?,last_used=? WHERE id=?",
                      (window,row[3]+1 if row[2]==window else 1,now,row[0]))
            return row[0],key

    def cooldown(self,ident,seconds):
        now=time.time()
        with self.connect() as c:
            c.execute("UPDATE donations SET cooldown=MAX(cooldown,?),next_check=MIN(next_check,?) WHERE id=?",
                      (now+min(max(seconds,15),86400),now+min(max(seconds,15),CHECK_INTERVAL),ident))

    def remove(self,ident):
        with self.connect() as c:c.execute("DELETE FROM donations WHERE id=?",(ident,))

    def due(self,now=None):
        now=time.time() if now is None else now
        with self.connect() as c:
            rows=c.execute("SELECT id,encrypted FROM donations WHERE next_check<=? OR day<>? ORDER BY next_check LIMIT ?",
                           (now,day_of(now),MAX_KEYS)).fetchall()
        return rows

    def refreshed(self,ident,quota,remaining):
        now=time.time();day=day_of(now)
        with self.connect() as c:
            c.execute("""UPDATE donations SET checked=?, quota=?,
                remaining=CASE WHEN day=? THEN MIN(remaining,?) ELSE ? END,
                day=?,next_check=? WHERE id=?""",
                (now,quota,day,remaining,remaining,day,now+CHECK_INTERVAL,ident))

    def defer(self,ident):
        with self.connect() as c:
            # Do not keep using a key that could no longer be verified.
            c.execute("UPDATE donations SET checked=0,next_check=?,cooldown=MAX(cooldown,?) WHERE id=?",
                      (time.time()+RECHECK_RETRY,time.time()+RECHECK_RETRY,ident))

    def status(self):
        now=time.time()
        with self.connect() as c:
            n,remaining=c.execute("SELECT COUNT(*),COALESCE(SUM(remaining),0) FROM donations WHERE checked>=? AND day=? AND cooldown<=? AND remaining>0",
                                  (now-CHECK_INTERVAL,day_of(now),now)).fetchone()
        return {"available_keys":n,"remaining":remaining}

@lru_cache(maxsize=4)
def _load_vault(db,master):
    return Vault(db,master)

def get_vault():
    db=os.environ.get("NIC_DONOR_DB");master=os.environ.get("NIC_DONOR_MASTER_FILE")
    if not db or not master:return None
    try:return _load_vault(db,master)
    except (OSError,ValueError,ImportError,sqlite3.Error):return None

async def refresh_loop(vault):
    """Verify metadata regularly, never emit keys or use a paid inference."""
    while True:
        try:
            for ident,blob in vault.due():
                try:
                    key=vault.unseal(blob,ident)
                    quota,remaining=await check_key(key)
                    vault.refreshed(ident,quota,remaining)
                except RetryCheck:vault.defer(ident)
                except (DonationError,ValueError,TypeError,UnicodeError):vault.remove(ident)
                await asyncio.sleep(.2)
        except (OSError,sqlite3.Error):pass
        await asyncio.sleep(10*60)
