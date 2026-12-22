"""Isolated bounded document/image decoder; executed only in a child process."""
import resource
import sys
import os
import io

resource.setrlimit(resource.RLIMIT_AS,(320*1024*1024,320*1024*1024))
resource.setrlimit(resource.RLIMIT_CPU,(8,9))
resource.setrlimit(resource.RLIMIT_FSIZE,(1024*1024,1024*1024))
resource.setrlimit(resource.RLIMIT_NOFILE,(32,32))
resource.setrlimit(resource.RLIMIT_CORE,(0,0))
# Avoid decoding untrusted files as the container root. When already
# non-root, leave the configured UID alone.
if os.geteuid()==0:
    os.setgroups([]);os.setgid(65534);os.setuid(65534)

if sys.argv[1]=='pdf':
    # poppler extracts text only (no JavaScript, no URL loading). 40 pages max.
    os.execvp('pdftotext',['pdftotext','-f','1','-l','40','-enc','UTF-8','-','-'])
elif sys.argv[1].startswith('pdf-page-'):
    page=int(sys.argv[1].removeprefix('pdf-page-'))
    if not 1<=page<=40:raise ValueError('PDF page outside limit')
    # One page only, bounded resolution and output, no temporary file or URL.
    os.execvp('pdftoppm',['pdftoppm','-f',str(page),'-l',str(page),'-scale-to','640','-singlefile','-jpeg','-jpegopt','quality=80','-'])
else:
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS=12_000_000
    inp=sys.stdin.buffer.read(4*1024*1024+1)
    with Image.open(io.BytesIO(inp),formats=['JPEG','PNG','GIF','WEBP','PCX']) as im:
        if im.width*im.height>12_000_000:
            raise ValueError('Image dimensions too large')
        im=ImageOps.exif_transpose(im)
        # Transparent diagrams/glyphs must not become black-on-black.
        if im.mode in ('RGBA','LA') or 'transparency' in im.info:
            rgba=im.convert('RGBA')
            matte=Image.new('RGBA',rgba.size,'white')
            matte.alpha_composite(rgba)
            im=matte.convert('RGB')
        else: im=im.convert('RGB')
        small=sys.argv[1].startswith('image-tiny')
        huge=sys.argv[1].startswith('image-huge')
        codec=sys.argv[1].rsplit('-',1)[-1]
        if codec == 'webp':
            from webp_codec import encode_webp
            web = sys.argv[1] in ('image-web-webp','image-web-huge-webp')
            large = 'huge' in sys.argv[1]
            limit = 3000 if small else 48000 if large else 20000 if web else 12000
            boxes = ((80,60),(64,48),(48,36)) if small else (
                ((640,480),(560,420),(480,360),(400,300),(320,240)) if web and large else
                ((320,240),(280,210),(240,180)) if web or large else ((160,120),(120,90),(100,75)))
            for box in boxes:
                im.thumbnail(box,Image.Resampling.LANCZOS)
                payload = encode_webp(im,limit)
                if payload is not None:
                    sys.stdout.buffer.write(payload)
                    sys.exit(0)
            raise ValueError('WebP frame too large')
        if codec in ('cga','sixel','rle'):
            box=(160,120) if small else (640,480) if codec=='sixel' and huge else (320,240)
            im.thumbnail(box,Image.Resampling.LANCZOS)
            im.save(sys.stdout.buffer,format='PNG');sys.exit(0)
        if codec not in ('gif','pcx','robot24','robot36','robot72'):codec='jpeg'
        # Only the negotiated low-data browser JPEG channel gets these
        # larger dimensions; keep all old native/retro codecs unchanged.
        if sys.argv[1] in ('image-web','image-web-huge'):
            large=sys.argv[1]=='image-web-huge'
            limit=48000 if large else 20000
            im.thumbnail((640,480) if large else (320,240),Image.Resampling.LANCZOS)
            for box in ((640,480),(560,420),(480,360),(400,300),(320,240)) if large else ((320,240),(280,210),(240,180)):
                im.thumbnail(box,Image.Resampling.LANCZOS)
                for quality in (82,72,62,50,40):
                    out=io.BytesIO()
                    im.save(out,format='JPEG',quality=quality,optimize=True)
                    if len(out.getvalue())<=limit:
                        sys.stdout.buffer.write(out.getvalue())
                        sys.exit(0)
            raise ValueError('Web frame too large')
        im.thumbnail((160,120) if small and codec.startswith("robot") else (80,60) if small else ((320,240) if huge else (160,120)))
        out=io.BytesIO()
        if codec=='jpeg': im.save(out,format='JPEG',quality=30 if small else (60 if huge else 45),optimize=True)
        else: im.quantize(colors=16 if small else (128 if huge else 64)).save(out,format='PCX' if codec=='pcx' else 'GIF')
        limit=3000 if small else (48000 if huge else 12000)
        if len(out.getvalue())>limit:
            out=io.BytesIO();im.thumbnail((48,36) if small else ((240,180) if huge else (100,75)))
            if codec=='jpeg': im.save(out,format='JPEG',quality=25 if small else (45 if huge else 35))
            else: im.quantize(colors=8 if small else (64 if huge else 32)).save(out,format='PCX' if codec=='pcx' else 'GIF')
        if len(out.getvalue())>limit and huge:
            out=io.BytesIO();im.thumbnail((200,150))
            if codec=='jpeg':im.save(out,format='JPEG',quality=35)
            else:im.quantize(colors=32).save(out,format='PCX' if codec=='pcx' else 'GIF')
        if len(out.getvalue())>limit:
            raise ValueError('Frame too large')
        sys.stdout.buffer.write(out.getvalue())
