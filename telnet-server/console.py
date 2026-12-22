"""Session-local bounded history and a capability-gated command line editor."""
import asyncio
import re
from wcwidth import wcswidth
from terminal import printable

COMMANDS = (":web",":index",":news",":hn",":feed",":feeds",":pubmed",":science",":papers",":arxiv",":paper",":learn",
            ":market",":quotes",":weather",":radar",":forecast",":wind",":windy",":random",":archive",":library",":kiwix",":brief",":image",":pictures",":frame",":tinyframe",":hugeframe",":pdf",":doi",":oa",":find",":wiki",":ai",":donate",":home",":history",":again",":term",":packet",":guestbook",":board",":exchange",":wire",":solar",":aurora",":spacealerts",":outages",":incidents",":disasters",":situation",":wiby",":comics",":asmr",":morehelp",":help",":quit")

def stray_navigation(value):
    """Ignore queued reader commands at Wiki>, not topics or :find Q."""
    return bool(re.fullmatch(r"(?:[qw]+|[0-9]{1,6}[hjkl]|([hjkl])\1+)",value.strip(),re.I))

class History:
    def __init__(self, limit=50):
        self.entries=[]
        self.limit=limit

    def add(self, value):
        value=value.strip()
        if not value or re.search(r"sk-or-v1-[0-9a-f]{24,}",value,re.I) or value.lower() in (":history",":again"):
            return
        if self.entries and self.entries[-1]==value:
            return
        self.entries.append(value[:2048])
        del self.entries[:-self.limit]

    def complete(self, prefix):
        matches=[v for v in reversed(self.entries) if v.casefold().startswith(prefix.casefold()) and v!=prefix]
        if prefix.startswith(":") and " " not in prefix:
            commands=[c+" " for c in COMMANDS if c.startswith(prefix.lower())]
            if len(commands)==1:
                return commands[0]
            if commands:
                # Extend only the common portion if ambiguous.
                import os
                common=os.path.commonprefix(commands)
                if len(common)>len(prefix):
                    return common
        return matches[0] if matches else prefix

async def escape_key(reader):
    """Read one bounded VT52/CSI/SS3 escape key; swallow unknown sequences."""
    try:
        first=await asyncio.wait_for(reader.read(1),.35)
        if first not in ("[","O"):
            return {"A":"up","B":"down","C":"right","D":"left","H":"home","F":"end"}.get(first,"ignore")
        seq=""
        for _ in range(12):
            ch=await asyncio.wait_for(reader.read(1),.35)
            if not ch:
                break
            seq+=ch
            if "@"<=ch<="~":
                break
        return {"A":"up","B":"down","C":"right","D":"left","H":"home","F":"end","1~":"home","4~":"end","7~":"home","8~":"end","3~":"delete"}.get(seq,"ignore")
    except asyncio.TimeoutError:
        return "ignore"

async def read_command_line(writer,reader,prompt,history,fallback):
    if writer.line_mode or not writer.can_position:
        return await fallback(writer,reader)
    buf=[]
    cursor=0
    hist_idx=len(history.entries)
    saved=""
    view_start=0
    def cells(text):
        return max(0,wcswidth(printable(text,writer.encoding)))
    shown_capacity=max(3,writer.cols-cells(prompt)-2)
    def redraw():
        nonlocal view_start
        # Keep the cursor inside a single physical line. Long commands scroll
        # horizontally; never wrap into a vintage terminal's previous rows.
        if cursor<view_start:
            view_start=cursor
        while view_start<cursor and cells("".join(buf[view_start:cursor]))>shown_capacity-1:
            view_start+=1
        end=view_start
        while end<len(buf) and cells("".join(buf[view_start:end+1]))<=shown_capacity:
            end+=1
        visible="".join(buf[view_start:end])
        writer.erase_line()
        writer.write(prompt+visible)
        writer.control("\r")
        writer.right(cells(prompt)+cells("".join(buf[view_start:cursor])))
    while True:
        ch=await reader.read(1)
        if not ch:
            raise EOFError()
        if ch in ("\r","\n"):
            writer.write("\r\n")
            await writer.drain()
            return "".join(buf)
        key=await escape_key(reader) if ch=="\x1b" else None
        if key=="up" or key=="down":
            if key=="up" and hist_idx>0:
                if hist_idx==len(history.entries):
                    saved="".join(buf)
                hist_idx-=1
            elif key=="down" and hist_idx<len(history.entries):
                hist_idx+=1
            else:
                continue
            buf=list(history.entries[hist_idx] if hist_idx<len(history.entries) else saved)
            cursor=len(buf); view_start=0
            redraw()
        elif ch=="\t":
            new=history.complete("".join(buf))
            if new=="".join(buf):
                continue
            buf=list(new[:2048]);cursor=len(buf);view_start=0;redraw()
        elif key=="left":
            if cursor>0:
                cursor-=1;redraw()
        elif key=="right":
            if cursor<len(buf):
                cursor+=1;redraw()
        elif key=="home" or ch=="\x01":
            cursor=0;redraw()
        elif key=="end" or ch=="\x05":
            cursor=len(buf);redraw()
        elif key=="delete":
            if cursor<len(buf):
                del buf[cursor];redraw()
        elif ch in ("\x08","\x7f"):
            if cursor>0:
                cursor-=1;del buf[cursor];redraw()
        elif ch=="\x15":
            buf=[];cursor=0;view_start=0;redraw()
        elif ch.isprintable() and len(buf)<2048:
            at_end=cursor==len(buf)
            buf.insert(cursor,ch);cursor+=1
            if at_end and view_start==0 and cells("".join(buf))<=shown_capacity:
                writer.write(ch)
            else:
                redraw()
        else:
            continue
        await writer.drain()
