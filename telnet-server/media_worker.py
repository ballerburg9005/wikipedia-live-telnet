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
else:
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS=12_000_000
    inp=sys.stdin.buffer.read(4*1024*1024+1)
    with Image.open(io.BytesIO(inp),formats=['JPEG','PNG','GIF','WEBP']) as im:
        if im.width*im.height>12_000_000:
            raise ValueError('Image dimensions too large')
        im=ImageOps.exif_transpose(im).convert('RGB')
        im.thumbnail((160,120))
        out=io.BytesIO()
        im.save(out,format='JPEG',quality=45,optimize=True)
        if len(out.getvalue())>12000:
            out=io.BytesIO();im.thumbnail((100,75));im.save(out,format='JPEG',quality=35)
        if len(out.getvalue())>12000:
            raise ValueError('Frame too large')
        sys.stdout.buffer.write(out.getvalue())
