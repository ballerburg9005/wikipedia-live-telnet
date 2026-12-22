"""Explicit public PDF and opt-in picture transfer; never mix binary with telnet."""
import asyncio
import base64
import hashlib
import io
import os
import re
import sys
import time
from collections import OrderedDict
from pathlib import Path
from urllib.parse import urlsplit, urljoin, urlunsplit, unquote
import aiohttp
from bs4 import BeautifulSoup
from retrieval import Source, validate_url, web_session

_slots=asyncio.Semaphore(1) # one decoder fits the 512 MiB live container budget
PDF_MAX=8*1024*1024
IMAGE_MAX=4*1024*1024
WORKER=str(Path(__file__).with_name('media_worker.py'))
# Retain the already downloaded public PDF for its page-image reader. Bounded
# shared LRU; no cookies, credentials, disk persistence or unlimited downloads.
_pdf_cache=OrderedDict()
_PDF_CACHE_BYTES=16*1024*1024
_PDF_CACHE_TTL=600

def remember_pdf(url,data):
    if len(data)>PDF_MAX:return
    _pdf_cache.pop(url,None)
    _pdf_cache[url]=(time.monotonic(),data)
    for key,(stamp,_) in list(_pdf_cache.items()):
        if time.monotonic()-stamp>_PDF_CACHE_TTL:_pdf_cache.pop(key,None)
    while len(_pdf_cache)>4 or sum(len(v[1]) for v in _pdf_cache.values())>_PDF_CACHE_BYTES:
        _pdf_cache.popitem(last=False)

async def pdf_bytes(url):
    hit=_pdf_cache.get(url)
    if hit and time.monotonic()-hit[0]<_PDF_CACHE_TTL:
        _pdf_cache.move_to_end(url)
        return hit[1],url
    data,final=await download(url,'pdf')
    remember_pdf(final,data)
    return data,final


async def download(url,kind):
    maximum=PDF_MAX if kind=='pdf' else IMAGE_MAX
    async with web_session() as session:
        for _ in range(4):
            validate_url(url)
            async with session.get(url,allow_redirects=False,timeout=aiohttp.ClientTimeout(total=15)) as r:
                if r.status in (301,302,303,307,308):
                    url=urljoin(str(r.url),r.headers.get('Location','')); continue
                r.raise_for_status()
                if r.content_length is not None and r.content_length>maximum:
                    raise ValueError('File exceeds size limit')
                c=r.content_type
                if kind=='pdf' and c not in ('application/pdf','application/octet-stream') or kind=='image' and c not in ('image/jpeg','image/png','image/gif','image/webp','application/octet-stream'):
                    raise ValueError('Unsupported public file type')
                data=bytearray()
                async for chunk in r.content.iter_chunked(32768):
                    data.extend(chunk)
                    if len(data)>maximum: raise ValueError('File exceeds size limit')
                if kind=='pdf' and not data[:1024].lstrip().startswith(b'%PDF-'):
                    raise ValueError('Not a PDF')
                return bytes(data),str(r.url)
    raise ValueError('Too many redirects')

async def run_worker(data,kind):
    proc=await asyncio.create_subprocess_exec(sys.executable,WORKER,kind,stdin=asyncio.subprocess.PIPE,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.DEVNULL,env={"PATH":os.defpath+":/usr/local/bin","LANG":"C.UTF-8","HOME":"/tmp"})
    async def consume():
        async def feed():
            try:
                proc.stdin.write(data); await proc.stdin.drain()
            except (BrokenPipeError,ConnectionResetError): pass
            finally: proc.stdin.close()
        task=asyncio.create_task(feed())
        try:
            output=await proc.stdout.read(256*1024+1)
            if len(output)>256*1024: raise ValueError('Decoder output too large')
            # StreamReader.read(n) may return partial data, not EOF.
            while chunk:=await proc.stdout.read(16384):
                output+=chunk
                if len(output)>256*1024: raise ValueError('Decoder output too large')
            await task
            if await proc.wait()!=0: raise ValueError('Decoder could not read file')
            return output
        finally:
            if not task.done(): task.cancel()
    try:
        return await asyncio.wait_for(consume(),15)
    finally:
        if proc.returncode is None:
            proc.kill(); await proc.wait()

def reflow_pdf_page(page):
    """Conservative paragraph reflow; no model and no semantic rewriting.

    Preserve headings, blank paragraphs, list starts, apparent tabular lines,
    and printed hyphens. Missing glyphs remain unknown, never guessed.
    """
    page=page.replace("\r\n","\n").replace("\r","\n").replace("\u00ad","").replace("\u00a0"," ")
    out=[]
    paragraph=[]
    def flush():
        if paragraph:
            out.append(" ".join(paragraph))
            paragraph.clear()
    def structural(line, previous):
        if re.match(r"^(?:[-*•]\s|\(?\d{1,3}[.)]\s|(?:Table|Figure|Scheme)\s+\d)",line,re.I): return True
        if re.search(r"\S[ \t]{2,}\S",line) or "\t" in line: return True
        if len(line)<=65 and not re.search(r"[.!?;,]$",line):
            # Short headings are typically title case or isolated after a
            # sentence; avoid mistaking a lowercase wrapped fragment for one.
            words=line.split()
            if line.isupper() or (len(words)<=5 and line[0].isupper() and
                    (not previous or previous.endswith((".","!","?")))):
                return True
        return False
    for raw in page.splitlines():
        line=raw.strip()
        if not line:
            flush()
            if out and out[-1]!="":out.append("")
            continue
        previous=paragraph[-1] if paragraph else (out[-1] if out else "")
        if structural(line,previous):
            flush();out.append(line)
        else:
            # Retain real compound hyphens, but remove a layout-only space
            # between the hyphen and continuation of a word.
            if paragraph and paragraph[-1].endswith("-") and line[0].islower():
                paragraph[-1]+=line
            else:paragraph.append(line)
    flush()
    return "\n".join(out).strip()

async def read_pdf(url):
    if _slots.locked(): return []
    try:
        async with _slots:
            data,final=await pdf_bytes(url)
            raw=await run_worker(data,'pdf')
        text=raw.decode('utf-8','replace')
        pages=[]
        parts=text.split('\f')
        if parts and not parts[-1].strip():parts.pop()
        page_images=[(f"PDF page {i} / original layout",f"pdf-page:{i}:{final}") for i in range(1,min(40,len(parts))+1)]
        for i,part in enumerate(parts,1):
            part=reflow_pdf_page(part)
            if part: pages.append(f'--- PDF PAGE {i} ---\n'+part)
        if not pages: return [Source('PDF: no extractable text',final,'Scanned or encrypted PDF. OCR is not available. Press i for page images, when available.',kind='paper',images=page_images)]
        body='\n\n'.join(pages)
        return [Source('Document / PDF',final,'Text extraction (first 40 pages; paragraph reflow; press i for original page images).\n\n'+body[:100000]+('\n[Text limit reached]' if len(body)>100000 else ''),kind='paper',images=page_images)]

    except (aiohttp.ClientError,asyncio.TimeoutError,OSError,ValueError):
        return []

def wikimedia_detail_url(url,huge=False):
    """Use a larger Wikimedia thumbnail only on its fixed public host."""
    p=urlsplit(url)
    if p.scheme!="https" or p.hostname not in ("upload.wikimedia.org","thumb.wikimedia.org") or not p.path.startswith("/wikipedia/") or "/thumb/" not in p.path:
        return url
    base,name=p.path.rsplit("/",1)
    match=re.match(r"^(\d+)px-(.+)$",name)
    target=960 if huge else 500
    if not match or int(match[1])>=target:return url
    return urlunsplit((p.scheme,p.netloc,base+"/"+str(target)+"px-"+match[2],p.query,""))

async def picture(url,tiny=False,codec="jpeg",huge=False,detailed=False,web_hd=False):
    try:
        await asyncio.wait_for(_slots.acquire(),8)
    except asyncio.TimeoutError:
        return None
    try:
        page=re.fullmatch(r'pdf-page:(\d{1,2}):(https?://.+)',url)
        if page:
            number=int(page[1])
            if not 1<=number<=40:return None
            data,_=await pdf_bytes(page[2])
            data=await run_worker(data,'pdf-page-'+str(number))
        else:
            detail=wikimedia_detail_url(url,huge) if web_hd and not tiny and codec in ("jpeg","webp") else url
            try:data,_=await download(detail,'image')
            except (aiohttp.ClientError,asyncio.TimeoutError,OSError,ValueError):
                if detail==url:raise
                data,_=await download(url,'image')
        if web_hd and not tiny and codec in ("jpeg","webp"):
            return await run_worker(data,("image-web-huge" if huge else "image-web")+("-webp" if codec=="webp" else ""))
        kind='image-tiny' if tiny else ('image-huge' if huge or ((page or detailed) and codec.startswith('robot')) else 'image')
        return await run_worker(data,kind+('-'+codec if codec!='jpeg' else ''))
    except (aiohttp.ClientError,asyncio.TimeoutError,OSError,ValueError): return None
    finally:_slots.release()


async def tiny_picture(jpeg,codec="jpeg"):
    if _slots.locked():return None
    try:
        async with _slots:return await run_worker(jpeg,'image-tiny'+('-'+codec if codec!='jpeg' else ''))
    except (OSError,ValueError,asyncio.TimeoutError):return None

def image_links(html,base):
    soup=BeautifulSoup(html,'html.parser'); out=[]; seen=set()
    root=soup.find('article') or soup.find('main') or soup
    for img in root.find_all('img')[:90]:
        src=img.get('data-src') or img.get('src')
        if not src: continue
        url=urljoin(base,src)
        try: validate_url(url)
        except (ValueError,TypeError): continue
        if url in seen or urlsplit(url).path.lower().endswith('.svg') or any(x in url.lower() for x in ('logo','avatar','pixel','spacer')): continue
        seen.add(url);out.append(((img.get('alt') or unquote(urlsplit(url).path.rsplit('/',1)[-1]) or 'Picture')[:90],url))
        if len(out)>=8: break
    return out

def frame_lines(jpeg,width=64,codec="jpeg"):
    """Printable, checksummed frame; fixed-width base64 lines, no terminal escapes."""
    data=base64.b64encode(jpeg).decode('ascii'); width=max(12,min(64,width))
    tag={'jpeg':'JPEG','webp':'WEBP','gif':'GIF','pcx':'PCX','robot24':'R24','robot36':'R36','robot72':'R72','mono':'M1','cga':'CGA'}[codec]
    return ['BEGIN RNET-'+tag+' '+str(len(jpeg))+' '+hashlib.sha256(jpeg).hexdigest()]+[data[i:i+width] for i in range(0,len(data),width)]+['END RNET-'+tag]

def preview_lines(jpeg,width,height):
    from PIL import Image, ImageOps
    with Image.open(io.BytesIO(jpeg)) as im:
        im=ImageOps.autocontrast(im.convert('L'))
        # Fit actual image aspect ratio to a 2:1 character cell, without
        # first discarding half the available preview rows.
        cols=max(1,min(64,width)); rows=max(1,min(18,height))
        factor=min(cols/im.width,2*rows/im.height)
        im=im.resize((max(1,round(im.width*factor)),max(1,round(im.height*factor/2))),Image.Resampling.LANCZOS)
        chars=' .:-=+*#%@'
        return [''.join(chars[im.getpixel((x,y))*9//255] for x in range(im.width)) for y in range(im.height)]

async def uploaded_picture(data,codec="jpeg",size="full"):
    # Never trust a client raster in the gateway process.
    if not 4<=len(data)<=16000 or _slots.locked():return None
    kind="image-tiny" if size=="tiny" else "image-huge" if size=="huge" else "image"
    try:
        async with _slots:return await run_worker(data,kind+("-"+codec if codec!="jpeg" else ""))
    except (OSError,ValueError,asyncio.TimeoutError):return None


def encode_station_picture(data,codec="jpeg",size="full"):
    """Keep generated map/chart labels legible at the native scan resolution.

    Only used for our 320x240 rasters, not arbitrary uploaded files. For M1,
    pass the PNG intact to the packed-monochrome encoder, avoiding a needless
    JPEG round trip.
    """
    from PIL import Image
    if codec not in ("jpeg","webp","gif","pcx","mono","cga","sixel","rle","robot24","robot36","robot72") or size not in ("tiny","full","huge"):
        return None
    if not 4<=len(data)<=1024*1024:return None
    with Image.open(io.BytesIO(data),formats=["PNG"]) as source:
        if source.size!=(320,240) and not (source.size==(640,480) and codec in ("jpeg","webp","sixel") and size=="huge"):return None
        if codec in ("mono","cga","sixel","rle"):return data
        im=source.convert("RGB")
    if size=="tiny":
        im=im.resize((160,120) if codec=="robot24" else (80,60),Image.Resampling.LANCZOS)
    limit=48000 if size=="huge" else 20000 if size=="full" else 10000 if codec=="robot24" else 5000
    if codec=="webp":
        from webp_codec import encode_webp
        return encode_webp(im,limit,graphics=True)
    levels=(85,70,55,40) if codec=="jpeg" else (128,96,64,32,16,8)
    for level in levels:
        out=io.BytesIO()
        if codec=="jpeg":im.save(out,format="JPEG",quality=level,optimize=True)
        else:
            im.quantize(colors=level,dither=Image.Dither.NONE).save(out,format="PCX" if codec=="pcx" else "GIF")
        value=out.getvalue()
        if len(value)<=limit:return value
    return value if len(value)<=48000 else None

async def station_picture(data,codec="jpeg",size="full"):
    try:return await asyncio.to_thread(encode_station_picture,data,codec,size)
    except (ValueError,OSError):return None
