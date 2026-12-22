#!/usr/bin/env python3
"""Build a real 8086 DOS EXE using the pinned, GPL mTCP release.

Usage: WATCOM=/opt/watcom PATH=/opt/watcom/binl64:$PATH
       python3 build.py /path/to/mtcp-2026-10-10 --output ../bin/NICNET.EXE
The source may be a pinned git checkout or the distributed source archive
extracted into a directory. No edits to that source directory.
"""
import argparse
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

UPSTREAM = "7632b7fd176aace0e6a88d2ce3be449f966764ba"
HERE = Path(__file__).resolve().parent

def once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f"mTCP source mismatch: expected exactly one {old[:80]!r}")
    return source.replace(old,new,1)

def patch_telnet(source):
    source=once(source,'#include "keys.h"','#include "keys.h"\n#include "nicvideo.h"\n#include "nicwire.h"')
    source=once(source,'bool    RawOrTelnet = true;', 'static bool NicDual = false;\nbool    RawOrTelnet = true;')
    source=once(source,'static char CopyrightMsg2[] = "Version: " __DATE__ "\\r\\n\\r\\n";', 'static char CopyrightMsg2[] = "mTCP 2026-10-10 / NICNET 1.0\\r\\n\\r\\n";')
    # s is defined as a global in this translation unit. Declare the callback
    # after its definition (before main).
    source=once(source,'int main( int argc, char *argv[] ) {',
        '''// NIC adapter: original mTCP ANSI terminal and TCP stack stay intact.
static void nicText(const NicByte *data,NicWord len) {
  s.add((char *)data,len);
}
int main( int argc, char *argv[] ) {''')
    source=once(source,'  getCfgOpts( );','  getCfgOpts( );\n  if (NicDual) strcpy(TermType,"ANSI-NIC-DOS");')
    source=once(source,'''    shutdown( -1 );
  }


  #ifdef FILEXFER''','''    shutdown( -1 );
  }

  if (NicDual) {
    // Primary BIOS console must already be MDA 80x25. Never change its
    // mode or write to a second card unless the user explicitly opted in.
    if (s.getCardType()!=0 || s.terminalCols!=80 || s.terminalLines!=25 ||
        !nic_video_open()) {
      s.add((char *)"\\r\\nNIC dual mode requires a primary MDA text screen and detected independent CGA.\\r\\n");
      shutdown(-1);
    }
    nic_init(nicText,nic_video_picture,nic_video_status);
  }

  #ifdef FILEXFER''')
    source=once(source,'  "  -help                      Shows this help\\n",',
        '  "  -help                      Shows this help\\n",\n  "  -dual                      MDA text + independent CGA graphics\\n",')
    source=once(source,'    else if ( stricmp( argv[i], "-debug_telnet" ) == 0 ) {',
        '    else if ( stricmp( argv[i], "-dual" ) == 0 ) {\n      NicDual = true;\n    }\n    else if ( stricmp( argv[i], "-debug_telnet" ) == 0 ) {')
    source=once(source,'static void shutdown( int rc ) {','static void shutdown( int rc ) {\n  if (NicDual) nic_video_close();')
    # Telnet negotiation may interleave with data, but it never goes through
    # the ASCII C1 parser. ANSI ESC flushes prefix or aborts a truncated frame.
    source=once(source,'''      else if ( recvBuffer[i] == 27 ) {
        StreamState = ESC_SEEN;
      }''','''      else if ( recvBuffer[i] == 27 ) {
        if (NicDual) nic_interrupt();
        StreamState = ESC_SEEN;
      }''')
    source=once(source,'        s.add( (char *)(recvBuffer+i), bufLen );',
        '''        if (NicDual) nic_feed(recvBuffer+i,bufLen);
        else s.add( (char *)(recvBuffer+i), bufLen );''')
    # No stock one-screen graphics is ever requested in explicit dual mode;
    # reject it rather than switching the BIOS primary display.
    source=once(source,'      if ( s.graphicsAllowed( ) ) {','      if ( !NicDual && s.graphicsAllowed( ) ) {')
    source=once(source,"      if ( s.graphicsAllowed( ) && (recvBuffer[i] == 'H'",
        "      if ( !NicDual && s.graphicsAllowed( ) && (recvBuffer[i] == 'H'")
    return source

def normalize(src,dst):
    # mTCP 2026 source names and include directives assume a DOS/Windows
    # case-insensitive filesystem. Create a private normalized Linux tree.
    for p in src.rglob("*"):
        if not p.is_file():continue
        rel=Path(*[part.lower() for part in p.relative_to(src).parts])
        q=dst/rel
        q.parent.mkdir(parents=True,exist_ok=True)
        if p.suffix.lower() in (".h",".cpp",".cfg",".asm"):
            t=p.read_text(encoding="latin-1")
            t=re.sub(r'(#\s*include\s*["<])([^">]+)([">])',
                     lambda m:m[1]+m[2].lower()+m[3],t)
            q.write_text(t,encoding="latin-1")
        else:shutil.copyfile(p,q)

def build(upstream,output):
    if (upstream/".git").exists():
        rev=subprocess.check_output(["git","-C",str(upstream),"rev-parse","HEAD"],text=True).strip()
        if rev!=UPSTREAM:raise ValueError("use exact upstream release "+UPSTREAM)
    for name in ("WATCOM",):
        if not os.environ.get(name):raise ValueError("set "+name+" and put the native compiler tools on PATH")
    with tempfile.TemporaryDirectory(prefix="nicnet-") as directory:
        root=Path(directory)
        normalize(upstream/"src",root/"src")
        src=root/"src"; app=src/"apps"/"telnet"; lib=src/"tcplib"
        p=app/"telnet.cpp";p.write_text(patch_telnet(p.read_text(encoding="latin-1")),encoding="latin-1")
        for f in ("nicwire.h","nicwire.cpp","nicvideo.h","nicvideo.cpp"):shutil.copyfile(HERE/f,app/f)
        obj=root/"obj";obj.mkdir()
        # The original mTCP release targets a large-model 8086 executable.
        # Keep upstream optimization/options and all stock terminal features.
        flags=["-0","-ml","-bt=dos",'-DCFG_H="telnet.cfg"','-oh','-ok','-ot','-s','-oa',
               '-ei','-zp2','-zpw','-we','-ob','-ol+','-oi+',
               '-DFILEXFER','-DRLE_GRAPHICS','-DTELNET_UNICODE','-DSIXEL_GRAPHICS']
        includes=["-i="+str(x) for x in (app,src/"tcpinc",src/"include")]
        objects=[]
        for name in ("packet","arp","eth","ip","tcp","tcpsockm","udp","utils","dns","timer","trace","unicode","telnet","telnetsc","keys","ymodem","nicwire","nicvideo"):
            file=(app/(name+".cpp")) if (app/(name+".cpp")).exists() else (lib/(name+".cpp"))
            target=obj/(name+".obj")
            # A 2026 Watcom optimizer miscompiled the volatile VRAM
            # read-after-write probe with aggressive optimization. Keep
            # all actual device I/O in the unoptimized translation unit.
            options=flags if name!="nicvideo" else ["-0","-ml","-bt=dos","-od","-s","-we"]
            subprocess.run(["wpp",str(file),*options,*includes,"-fo="+str(target)],cwd=obj,check=True)
            objects.append(target)
        asm=obj/"ipasm.obj"
        subprocess.run(["wasm","-0","-ml","-fo="+str(asm),str(lib/"ipasm.asm")],cwd=obj,check=True)
        objects.append(asm)
        response=obj/"link.lnk"
        response.write_text("system dos\noption map\noption eliminate\noption stack=4096\nname nicnet.exe\n"+"\n".join("file "+p.name for p in objects)+"\n")
        subprocess.run(["wlink","@"+str(response)],cwd=obj,check=True)
        output.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(obj/"nicnet.exe",output)
        shutil.copyfile(obj/"nicnet.map",output.with_suffix(".map"))
        print("Built",output,output.stat().st_size,"bytes")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream",type=Path)
    parser.add_argument("--output",type=Path,default=HERE.parent/"bin"/"NICNET.EXE")
    args=parser.parse_args()
    build(args.upstream.resolve(),args.output.resolve())

if __name__=="__main__":main()
