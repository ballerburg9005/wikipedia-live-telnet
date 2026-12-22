"""Terminal capabilities and wire encoding, independent of application navigation."""
import asyncio
import codecs
import re
import textwrap
import unicodedata
from wcwidth import wcswidth

ENCODINGS = {"ascii": "ascii", "latin-1": "latin-1", "cp437": "cp437", "utf-8": "utf-8"}
PROFILES = ("dumb", "vt52", "ansi", "osborne", "ansi-redraw", "vt52-redraw")

def detect_profile(term):
    term = (term or "").lower()
    if term.startswith(("osborne", "tvi912", "tvi920")):
        return "osborne"
    if term.startswith("vt52"):
        return "vt52"
    if re.match(r"^(vt(100|102|220|320|420|520)|xterm|linux|screen|tmux|ansi|rxvt|urxvt|cygwin|putty)", term):
        return "ansi"
    return "dumb"

def printable(text, encoding="utf-8"):
    # Data is never allowed to inject terminal commands. Trusted control bytes
    # are emitted only via Terminal.control().
    text = "".join(c for c in text if c in "\r\n\t" or not unicodedata.category(c).startswith("C"))
    if encoding != "utf-8":
        replacements = {"’": "'", "‘": "'", "“": '"', "”": '"', "—": "-", "–": "-", "…": "..."}
        if encoding != "cp437":
            replacements["█"] = "*"
        scientific = dict(zip("αβγδεζηθικλμνξοπρστυφχψω", ("alpha","beta","gamma","delta","epsilon","zeta","eta","theta","iota","kappa","lambda","mu","nu","xi","omicron","pi","rho","sigma","tau","upsilon","phi","chi","psi","omega")))
        scientific.update({c.upper(): v.capitalize() for c,v in scientific.items()})
        scientific.update({"µ":"u","±":"+/-","×":"x","−":"-","°":" deg","≤":"<=","≥":">=","≠":"!=","≈":"~","→":"->","←":"<-","′":"'","″":"\"","⁻":"-","⁺":"+","∙":"*","·":"*","ﬁ":"fi","ﬂ":"fl","�":"[?]","ø":"o","Ø":"O"})
        text = text.translate(str.maketrans(replacements))
        # Keep representable characters (including CP437); strip accents
        # for unsupported Latin letters, and replace other characters.
        out = []
        for c in text:
            try:
                c.encode(encoding)
                out.append(c)
            except UnicodeEncodeError:
                out.append(scientific.get(c) or unicodedata.normalize("NFKD", c).encode(encoding, "ignore").decode(encoding) or "?")
        text = "".join(out)
    return text

class Terminal:
    def __init__(self, writer, profile="dumb", encoding="ascii", cols=80, rows=24):
        self.writer = writer
        self.profile = profile
        self.encoding = encoding
        self.cols = cols
        self.rows = rows
        self.footer_col = 0
        self.footer_lines = 1
        self.line_mode = False
        self.line_open = False
        self.picture_mode = "off"
        self.picture_codec = "jpeg"
        # Explicit browser transport capability, not a graphics opt-in.
        self.inline_pictures = False
        self.hd_pictures = False

    @property
    def can_position(self):
        return self.profile == "ansi" or (self.profile == "vt52" and self.rows <= 95 and self.cols <= 95)

    @property
    def width(self):
        return self.cols - 2

    @property
    def body_rows(self):
        # Reserve a blank + wrapped command footer on 40-column devices.
        longest = "Page 99999/99999 h/l:page j/k:link t:TOC q/w:exit s/d/f:find r:redraw a:AI i:image 999999"
        return max(1, self.rows - max(4 if self.width < 40 else 2, 1 + len(textwrap.wrap(longest, self.width))))

    def is_closing(self):
        return self.writer.is_closing()

    def get_extra_info(self, name, default=None):
        return self.writer.get_extra_info(name, default)

    def control(self, sequence):
        self.writer.write(sequence.encode("ascii"))

    def write(self, text):
        text = printable(text, self.encoding)
        text = re.sub(r"(?<!\r)\n", "\r\n", text)
        self.writer.write(text.encode(self.encoding, "replace"))
        if text:
            self.line_open = not text.endswith("\n")

    def finish_line(self):
        """Leave a prompt/footer without joining it to the next screen."""
        if self.line_open:
            self.write("\r\n")

    async def drain(self):
        await self.writer.drain()

    def close(self):
        self.writer.close()

    def clear(self):
        self.line_open = False
        if self.profile in ("ansi", "ansi-redraw"):
            self.control("\x1b[2J\x1b[H")
        elif self.profile in ("vt52", "vt52-redraw"):
            self.control("\x1bH\x1bJ")
        else:
            # No cursor addressing, erase sequence, or form feed assumed.
            self.control("\r\n" * self.rows)

    def erase_line(self):
        if self.profile in ("ansi", "ansi-redraw"):
            self.control("\r\x1b[K")
        elif self.profile in ("vt52", "vt52-redraw"):
            self.control("\r\x1bK")
        else:
            self.control("\r\n")

    def up(self, count=1):
        if self.profile in ("ansi", "ansi-redraw"):
            self.control(f"\x1b[{count}A")
        elif self.profile in ("vt52", "vt52-redraw"):
            self.control("\x1bA" * count)

    def down(self, count=1):
        if self.profile in ("ansi", "ansi-redraw"):
            self.control(f"\x1b[{count}B")
        elif self.profile in ("vt52", "vt52-redraw"):
            self.control("\x1bB" * count)

    def right(self, count):
        if count <= 0:
            return
        if self.profile in ("ansi", "ansi-redraw"):
            self.control(f"\x1b[{count}C")
        elif self.profile in ("vt52", "vt52-redraw"):
            self.control("\x1bC" * count)

    def footer(self, text):
        lines = textwrap.wrap(text, self.width, drop_whitespace=True) or [""]
        self.write("\r\n" + "\r\n".join(lines) + " ")
        self.footer_col = max(0, wcswidth(printable(lines[-1] + " ", self.encoding)))
        self.footer_lines = len(lines)

    def goto(self, row, col):
        """Zero-based screen coordinates, independent of the previous cursor."""
        if not (0 <= row < self.rows and 0 <= col < self.cols):
            raise ValueError("Cursor outside screen")
        if self.profile == "ansi":
            self.control(f"\x1b[{row+1};{col+1}H")
        elif self.profile == "vt52":
            self.control("\x1bY" + chr(row+32) + chr(col+32))

    def restore_footer_cursor(self, body_count, digits=""):
        self.goto(body_count + self.footer_lines, self.footer_col + len(digits))

    def erase_navigation_digits(self, body_count, digits):
        """Clear an echoed count if the footer is still safely addressable."""
        if not digits:
            return True
        if not self.can_position or self.footer_col + len(digits) >= self.cols:
            return False
        self.restore_footer_cursor(body_count)
        self.write(" " * len(digits))
        self.restore_footer_cursor(body_count)
        return True

    def cell_width(self, text):
        return wcswidth(printable(text, self.encoding))

    def truncate(self, text):
        text = printable(text, self.encoding)
        while text and wcswidth(text) > self.width:
            text = text[:-1]
        return text


class Keyboard:
    """Decode negotiated bytes explicitly; collapse CRLF and CR-NUL to one Enter."""
    def __init__(self, reader, encoding="ascii"):
        self.reader = reader
        self.set_encoding(encoding)
        self.after_cr = False
        self.pending = ""
        self.line_mode = False
        self.nav_pending = ""
        self.nav_event = None

    def set_encoding(self, encoding):
        self.decoder = codecs.getincrementaldecoder(encoding)(errors="replace")

    async def read(self, count=1):
        # All navigation reads are single-character events, even on UTF-8.
        if count != 1:
            raise ValueError("Keyboard supports read(1) only")
        while True:
            if self.pending:
                ch, self.pending = self.pending[0], self.pending[1:]
            else:
                raw = await self.reader.read(1)
                if not raw:
                    return ""
                decoded = self.decoder.decode(raw)
                if not decoded:
                    continue
                ch, self.pending = decoded[0], decoded[1:]
            if self.after_cr:
                self.after_cr = False
                if ch in ("\n", "\0"):
                    continue
            if ch == "\r":
                self.after_cr = True
                return "\n"
            if ch == "\0":
                continue
            return ch

    async def read_navigation(self, immediate_digits=(), *, counted=False):
        if not self.line_mode:
            return await self.read(1)
        if self.nav_pending:
            value, self.nav_pending = self.nav_pending[0], self.nav_pending[1:]
            return value
        # Line-mode clients send all commands followed by Enter. Consume that
        # Enter for letters; retain it only for numeric selection/empty Enter.
        buf = []
        overflow = 0
        while True:
            ch = await self.read(1)
            if not ch:
                return ""
            if ch == "\n":
                break
            if ch in ("\x08", "\x7f"):
                if overflow:
                    overflow -= 1
                elif buf:
                    buf.pop()
            elif len(buf) < (128 if counted else 16):
                buf.append(ch)
            elif counted:
                overflow += 1
        if overflow:
            return "\x1b"
        value = "".join(buf).strip()
        if not value:
            return "\n"
        if counted:
            # One submitted movement command, one render. Do not enqueue
            # individual keystrokes or let the terminating Enter open an item.
            lower = value.lower()
            if re.fullmatch(r"[0-9]{1,6}[hjkl]", lower):
                return lower
            if re.fullmatch(r"([hjkl])\1{1,127}", lower):
                return str(len(lower)) + lower[0]
            # Some legacy terminal programs buffer arrow sequences until
            # Enter as well. A run of identical arrows is one counted step.
            arrow = re.fullmatch(r"(\x1b(?:\[|O)?[ABCD])\1*", value)
            if arrow:
                token = arrow[1]
                return str(len(value)//len(token)) + {"A":"k", "B":"j", "C":"l", "D":"h"}[token[-1]]
            if value.isascii() and value.isdecimal():
                if len(value)>6:
                    return "\x1b"
                self.nav_pending = "\n"
                return value
        if value.isascii() and value.isdecimal():
            # A market range shortcut such as 7+Enter must not leave a
            # second Enter that exits the newly opened screen. Multi-digit
            # page numbers still work, even if they contain shortcut digits.
            if value in immediate_digits:return value
            if immediate_digits and len(value)>1:
                self.nav_pending="\n"
                return value
            self.nav_pending = value[1:] + "\n"
            return value[0]
        if value.startswith("\x1b"):
            return {"\x1bA": "k", "\x1bB": "j", "\x1bC": "l", "\x1bD": "h",
                    "\x1b[A": "k", "\x1b[B": "j", "\x1b[C": "l", "\x1b[D": "h", "\x1bOA":"k", "\x1bOB":"j", "\x1bOC":"l", "\x1bOD":"h"}.get(value, "\x1b")
        if value and set(value.lower()) <= {"q","w"}:
            # Treat a repeated/mixed exit command as one navigation event.
            return "w" if "w" in value.lower() else "q"
        return value[0].lower() if len(value) == 1 else "\x1b"

async def read_key(reader, immediate_digits=(), *, counted=False):
    if reader.nav_event is not None:
        key, reader.nav_event = reader.nav_event, None
        return key
    key = await reader.read_navigation(immediate_digits, counted=counted)
    return await decode_navigation_key(reader, key)


async def decode_navigation_key(reader, key):
    if reader.line_mode or key != "\x1b":
        return key.lower() if key.isascii() and key.isalpha() else key
    # VT52 sends ESC A/B/C/D; VT100 sends ESC [ A/B/C/D (or ESC O).
    # A lone/incomplete ESC must not hang a vintage client.
    try:
        suffix = await asyncio.wait_for(reader.read(1), 0.5)
        if suffix in ("[", "O"):
            suffix = await asyncio.wait_for(reader.read(1), 0.5)
    except asyncio.TimeoutError:
        return "\x1b"
    return {"A": "k", "B": "j", "C": "l", "D": "h"}.get(suffix, "\x1b")


def navigation_step(key, digits=""):
    """Return (direction, count) for a movement, otherwise (key, None).
    Raw-mode digits are accumulated by the reader; line-mode counts arrive as
    one event. Absolute numbers followed by Enter still select a page/item.
    """
    if key in ("h", "j", "k", "l"):
        return key, int(digits) if digits else 1
    match = re.fullmatch(r"([0-9]{1,6})([hjkl])", key)
    if match:
        return match[2], int(match[1])
    return key, None


NAVIGATION_SETTLE = 0.4
NAVIGATION_MAX_BURST = 2.0

async def navigation_burst(reader, writer, key, count):
    """Coalesce consecutive movement events before a costly full repaint.

    Keep order (page changes and selection changes are not interchangeable).
    The first non-movement key is retained for the next navigation iteration;
    it is never consumed as a movement, and Enter still opens the final item.
    Raw-mode digit prefixes and line-mode submissions remain separate commands.
    """
    moves = [(key, count)]
    if writer.can_position or reader.line_mode:
        return moves
    loop = asyncio.get_running_loop()
    deadline = loop.time() + NAVIGATION_MAX_BURST
    while len(moves) < 256:
        wait = min(NAVIGATION_SETTLE, deadline-loop.time())
        if wait <= 0:
            break
        try:
            # Time out only while waiting for the FIRST byte. Once an ESC
            # arrives, decode the complete arrow with the normal timeout.
            raw = await asyncio.wait_for(reader.read_navigation(counted=True), wait)
        except asyncio.TimeoutError:
            break
        next_key = await decode_navigation_key(reader, raw)
        direction, n = navigation_step(next_key)
        if n is None:
            reader.nav_event = next_key
            break
        moves.append((direction,n))
    return moves
