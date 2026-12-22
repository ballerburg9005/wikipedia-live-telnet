import asyncio
import re
import sys
import telnetlib3
from wiki_service import WikiService, DisambiguationError, WikiError
from research import ResearchService, ProviderError, load_config as load_ai_config
from terminal import Terminal, Keyboard, read_key, navigation_step, navigation_burst, detect_profile, printable, ENCODINGS, PROFILES
from wcwidth import wcswidth
from console import History, read_command_line, stray_navigation
from knowledge import FEEDS, route_query
import textwrap
import os
import uuid
import configparser
import sqlite3
import secrets
import ipaddress
from collections import Counter
import time
import aiohttp
from stations import ARCHIVE_TOPICS, LIBRARY_COLLECTIONS, library_search, catalog, archive_search, market_data, chart_lines, symbol_for, market_query, market_hint, quote_label, MARKET_MENU, MARKET_SYMBOLS
from media_station import picture, frame_lines, preview_lines
from stations import market_symbols, comparison_lines, market_picture, observation_lines
import board
from datetime import datetime
from urllib.parse import quote
from version import NIC_VERSION, NIC_BANNER

# ------------- CONFIG AND UTILS ----------------

CONFIG_PATH = os.environ.get("SERVER_CONFIG_PATH", "server.cfg")

def load_config(path=CONFIG_PATH):
    config = configparser.ConfigParser(interpolation=None)
    config.read(path)
    debug_str = config.get("general", "debug", fallback="false").lower()
    debug_mode = (debug_str == "true" or debug_str == "1")
    port = config.getint("general", "port", fallback=8023)
    default_language = config.get("general", "default_language", fallback="en")
    raw_welcome = config.get("general", "welcome_message", fallback=NIC_BANNER).replace("\\r\\n", "\r\n").replace("\\n", "\r\n")
    ai_activated_str = config.get("general", "ai_activated", fallback="true").lower()
    ai_activated = (ai_activated_str == "true" or ai_activated_str == "1")
    captcha_disabled_str = config.get("general", "captcha_disabled", fallback="false").lower()
    captcha_disabled = (captcha_disabled_str == "true" or captcha_disabled_str == "1")
    ai_config = load_ai_config(path)
    return {
        "DEBUG": debug_mode,
        "PORT": port,
        "LANG": default_language,
        "WELCOME_MSG": re.sub(r"WIKI TELNET NIC(?: [0-9.]+)?",NIC_BANNER,raw_welcome.replace("Telnet Live Wikipedia with AI assistant",NIC_BANNER).replace("PUBLIC RESEARCH NETWORK",NIC_BANNER)),
        "MODEL": ai_config["MODEL_NAME"],
        "AI_ACTIVATED": ai_activated,
        "CAPTCHA_DISABLED": captcha_disabled,
        "IDLE_SECONDS": max(600, config.getint("general", "session_idle_seconds", fallback=3600)),
        "RESEARCH": ResearchService(ai_config)
    }

def telnet_debug_print(conf, *args, **kwargs):
    if conf["DEBUG"]:
        print("[DEBUG]", *args, **kwargs)

CONF = None

def get_welcome_logo():
    return CONF["WELCOME_MSG"]

def telnet_fix_newlines(text):
    return re.sub(r'(?<!\r)\n', '\r\n', text)

# --------------------- I/O HELPER FUNCTIONS ---------------------

class DraftCancelled(Exception):
    pass

async def read_line_custom(writer, reader, echo=True, cancellable=False):
    buffer = []
    while True:
        ch = await reader.read(1)
        if not ch:
            raise EOFError()
        if ch in ("\r", "\n"):
            if echo:
                writer.write("\r\n")
                await writer.drain()
            value="".join(buffer)
            if cancellable and value.strip().casefold()==":cancel":
                raise DraftCancelled()
            return value
        if cancellable and ch=="\x03":
            raise DraftCancelled()
        if ch=="\x15":
            if buffer:
                if echo:
                    writer.control("\b \b" * len(buffer))
                    await writer.drain()
                buffer.clear()
        elif ch in ("\x08", "\x7f"):
            if buffer:
                buffer.pop()
                if echo:
                    writer.control("\b \b")
                    await writer.drain()
        elif ch == "\x1b":
            # Bare ESC cancels a draft, but cursor keys remain harmless.
            try:
                next_ch = await asyncio.wait_for(reader.read(1), 0.35)
                if next_ch in ("[", "O"):
                    suffix=await asyncio.wait_for(reader.read(1),0.35)
                    if cancellable and not suffix:raise DraftCancelled()
                elif cancellable and next_ch not in ("A","B","C","D","H","F"):
                    if next_ch:reader.pending=next_ch+reader.pending
                    raise DraftCancelled()
            except asyncio.TimeoutError:
                if cancellable:raise DraftCancelled()
        elif ch.isprintable() and len(buffer) < 2048:
            buffer.append(ch)
            if echo:
                writer.write(ch)
                await writer.drain()

TOC_GO_TO_ARTICLE_START = -999
SPINNER_CHARS = ["|", "/", "-", "\\"]
SPIN_INTERVAL = 0.25

async def paginate(lines, writer, reader, page_size, is_guestbook=False, enter_label="input", state=None, extra_keys=None, extra_hint=""):
    if not writer or writer.is_closing():
        return False
    total_lines = len(lines)
    if total_lines == 0:
        try:
            writer.write("No content.\r\n")
            await writer.drain()
        except (BrokenPipeError, ConnectionError):
            return False
        return False
    total_pages = (total_lines + page_size - 1) // page_size
    page_index = min(total_pages-1, max(0, state.get("page",0))) if state is not None else 0
    digit_buffer = ""
    need_reprint = True
    while True:
        if need_reprint:
            if state is not None:
                state["page"]=page_index
            try:
                writer.clear()
                start = page_index * page_size
                end = min(start + page_size, total_lines)
                for line in lines[start:end]:
                    writer.write(line + "\r\n")
                if state is not None:
                    await send_pending_picture(writer,reader,state)
                writer.footer(f"Page {page_index+1}/{total_pages} h/l:page Enter:{enter_label} q/w:exit r:redraw {extra_hint} {digit_buffer}" if not extra_hint else f"Page {page_index+1}/{total_pages} h/l Enter:{enter_label} q/w r {extra_hint} {digit_buffer}")
                await writer.drain()
            except (BrokenPipeError, ConnectionError):
                return False
            need_reprint = False
        key = await read_key(reader, counted=True)
        if not key:
            return False
        if extra_keys and key in extra_keys and not key.isdecimal():
            writer.finish_line()
            await writer.drain()
            return extra_keys[key]
        if key in ("\x08","\x7f","\x15") and digit_buffer:
            digit_buffer="" if key=="\x15" else digit_buffer[:-1]
            need_reprint=True
            continue
        if key.isascii() and key.isdecimal():
            if len(digit_buffer) + len(key) <= 6:
                digit_buffer += key
                writer.write(key)
                await writer.drain()
            continue
        if key in ("\r", "\n"):
            if digit_buffer and extra_keys and digit_buffer in extra_keys:
                writer.finish_line()
                await writer.drain()
                return extra_keys[digit_buffer]
            if digit_buffer:
                try:
                    new_page = int(digit_buffer) - 1
                    if 0 <= new_page < total_pages:
                        page_index = new_page
                        digit_buffer = ""
                        need_reprint = True
                    else:
                        digit_buffer = ""
                        need_reprint = True
                except ValueError:
                    digit_buffer = ""
                    need_reprint = True
            elif is_guestbook:
                writer.finish_line()
                await writer.drain()
                return "input"
            else:
                writer.finish_line()
                await writer.drain()
                return "query"
            continue
        key, count = navigation_step(key, digit_buffer)
        if key == "r":
            digit_buffer = ""
            need_reprint = True
        elif count is not None:
            moves = await navigation_burst(reader, writer, key, count)
            new_page = (page_index + sum(n if direction in ("l", "j") else -n for direction,n in moves)) % total_pages
            need_reprint = new_page != page_index or bool(digit_buffer)
            digit_buffer = ""
            page_index = new_page
        elif key == "q":
            writer.finish_line()
            await writer.drain()
            return False
        elif key == "w":
            writer.finish_line()
            await writer.drain()
            return True

# --------------------- WIKI HELPER FUNCTIONS ---------------------

def extract_toc_and_lines(content):
    lines = content.splitlines()
    toc = []
    for idx, line in enumerate(lines):
        m = re.match(r'^(={2,})([^=].*?)(={2,})\s*$', line.strip())
        if m:
            toc.append((m.group(2).strip(), idx))
    return toc, lines

def remove_wiki_markup(text):
    return re.sub(
        r'\[\[([^|\]]+)(?:\|([^\]]+))?\]\]',
        lambda m: m.group(2) if m.group(2) else m.group(1),
        text
    )

def wrap_content(content, line_width, links):
    """Wrap articles without breaking a selectable [link] across lines.

    Long titles that cannot fit as a bracketed link remain readable plain
    text. Matching is case insensitive, longest first, at word boundaries.
    """
    width = max(1, line_width)
    valid = sorted({link for link in links if 1 < len(link) <= width - 2},
                   key=lambda link: (-len(link), link))
    pattern = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(link) for link in valid) + r")(?!\w)", re.I) if valid else None
    content = re.sub(r"\[\d+\]", "", content)
    lines = []
    for paragraph in content.splitlines():
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        linked = pattern.sub(lambda match: "[" + match.group(0) + "]", paragraph) if pattern else paragraph
        # Bracket groups may contain spaces; keep adjacent punctuation with
        # the group rather than changing ordinary prose ("[title].").
        atoms = re.findall(r"(?:\[[^\[\]\n]+\]|[^\s\[]|\[)+", linked)
        line = ""
        for atom in atoms:
            if len(atom) > width:
                if line:
                    lines.append(line)
                    line = ""
                while len(atom) > width:
                    lines.append(atom[:width])
                    atom = atom[width:]
            if not atom:
                continue
            if not line:
                line = atom
            elif len(line) + 1 + len(atom) <= width:
                line += " " + atom
            else:
                lines.append(line)
                line = atom
        if line:
            lines.append(line)
        if lines and lines[-1] != "":
            lines.append("")
    if lines and not lines[-1]:
        lines.pop()
    return lines

def wrap_block_of_text(lines_list, width, encoding=None):
    out = []
    for line in lines_list:
        if encoding:
            line=printable(line,encoding)
        if not line.strip():
            out.append("")
            continue
        wrapped = textwrap.fill(line, width=width).splitlines()
        out.extend(wrapped)
    while out and not out[-1].strip():
        out.pop()
    return out

# --------------------- CONFIGURE TERMINAL ---------------------

PICTURE_FORMATS=("jpeg","webp","gif","pcx","robot36","mono","cga","sixel","rle") # mono: legacy receiver compatibility only

def picture_choice(value):
    """Explicit capability declaration: never infer graphics support from TERM."""
    parts=value.lower().split()
    if not parts or len(parts)>2:return None
    if len(parts)==1 and parts[0] in PICTURE_FORMATS:return "companion",parts[0]
    mode="off" if parts[0] in ("none","off") else parts[0]
    codec=parts[1] if len(parts)==2 else "jpeg"
    if mode not in ("off","companion","capture") or codec not in PICTURE_FORMATS or (codec in ("sixel","rle") and mode!="companion"):return None
    return mode,codec

def picture_status(writer):
    return "Picture transfer: "+writer.picture_mode+(" / "+writer.picture_codec if writer.picture_mode!="off" else "")

async def configure_terminal(writer, reader, conf):
    writer.write(f"{get_welcome_logo()}\r\n")
    if conf["AI_ACTIVATED"]:
        writer.write(f"AI model: {conf['MODEL']}\r\n")
    writer.write("Software wikipedia-live-telnet:\r\nhttps://github.com/ballerburg9005/wikipedia-live-telnet\r\n\r\n")
    writer.write("========Configure your terminal========\r\n")
    try:
        default_cols = int(writer.get_extra_info("cols", 80) or 80)
        default_rows = int(writer.get_extra_info("rows", 24) or 24)
    except (TypeError, ValueError):
        default_cols, default_rows = 80, 24
    if not (20 <= default_cols <= 240 and 8 <= default_rows <= 100):
        default_cols, default_rows = 80, 24
    writer.write("Use visible text columns/rows, not the window dimensions.\r\n"
                 f"Terminal size (cols x rows) [{default_cols}x{default_rows}]: ")
    await writer.drain()
    size_input = (await read_line_custom(writer, reader)).strip()
    try:
        cols, rows = map(int, size_input.lower().replace("x", " ").split()) if size_input else (default_cols, default_rows)
        if not (20 <= cols <= 240 and 8 <= rows <= 100):
            raise ValueError()
    except ValueError:
        cols, rows = default_cols, default_rows
        writer.write(f"Invalid size; using {cols}x{rows}.\r\n")
    default_profile = writer.profile if writer.profile != "dumb" else detect_profile(writer.get_extra_info("TERM", ""))
    if writer.line_mode:default_profile+="-line"
    writer.write(f"Terminal type (dumb/vt52/ansi/osborne/ansi-redraw/vt52-redraw; -line for Enter) [{default_profile}]: ")
    await writer.drain()
    profile = (await read_line_custom(writer, reader)).strip().lower() or default_profile
    line_mode = profile.endswith("-line")
    if line_mode:
        profile = profile[:-5]
    if profile not in PROFILES:
        writer.write("Unknown terminal type; using dumb.\r\n")
        profile = "dumb"
    detected = detect_profile(writer.get_extra_info("TERM", ""))
    if profile == "osborne":
        # Unknown hardware: NEVER send ambiguous C0 cursor movement codes.
        # A known ANSI/VT52 client can still use the compact address protocol.
        if detected in ("ansi", "vt52"):
            profile = detected
            writer.write(f"Osborne selected; client reports {detected}, using compatible cursor addressing.\r\n")
        else:
            writer.write("Osborne safe mode: plain text redraw, no cursor controls.\r\n")
    writer.write("Character set (ASCII/Latin-1/CP437/UTF-8) [ASCII]: ")
    await writer.drain()
    enc = ENCODINGS.get((await read_line_custom(writer, reader)).strip().lower(), "ascii")
    writer.cols, writer.rows, writer.profile, writer.encoding = cols, rows, profile, enc
    reader.set_encoding(enc)
    reader.line_mode = writer.line_mode = line_mode
    reader.nav_pending = ""
    default_graphics="none" if writer.picture_mode=="off" else writer.picture_mode+" "+writer.picture_codec
    writer.write("\r\nGraphics: none (text only), companion FORMAT (decoder),\r\n"
                 "capture FORMAT (save terminal log). Formats: webp/jpeg/gif/pcx/robot36/cga.\r\n"
                 "Native mTCP: sixel or rle (single-screen graphics).\r\n"
                 f"Graphics channel [{default_graphics}]: ")
    await writer.drain()
    choice=picture_choice((await read_line_custom(writer,reader)).strip() or default_graphics)
    if choice is None:
        writer.write("Unknown graphics channel; text only.\r\n")
        choice=("off","jpeg")
    writer.picture_mode,writer.picture_codec=choice
    term_name=str(writer.get_extra_info("TERM", "")).upper()
    writer.inline_pictures=term_name in ("ANSI-NIC-WEB","ANSI-NIC-WEB-LOW","ANSI-NIC-DOS")
    writer.hd_pictures=term_name=="ANSI-NIC-WEB-LOW"
    writer.write(picture_status(writer)+"\r\n")
    writer.write("\r\nCommands: :help :morehelp :web :ai :term :quit\r\n")
    writer.write(f"Article wrapping: {writer.width}, page_size: {writer.body_rows}\r\n"
                 "Read: h/l page, j/k select, Enter open, q back, w Wiki, r redraw.\r\nCount first: 4j selects 4 down; 3l advances 3 pages.\r\n"
                 +("Line mode: jjjj or 4j, then Enter; Enter again opens.\r\n" if line_mode else "If keys require Enter, use :term and choose a -line type.\r\n")
                 +"\r\n")
    await writer.drain()
    return enc, writer.width, writer.body_rows

# --------------------- ARTICLE SEARCH FUNCTIONS ---------------------

class ArticleSearchState:
    def __init__(self):
        self.term = None
        self.matches = []
        self.match_index = 0

def find_all_matches_in_wrapped(wrapped_lines, term):
    matches = []
    regex = re.compile(re.escape(term), re.IGNORECASE)
    for i, line in enumerate(wrapped_lines):
        for m in regex.finditer(line):
            matches.append((i, m.start(), m.end()))
    return matches

def highlight_line(line, term):
    regex = re.compile(re.escape(term), re.IGNORECASE)
    def replacer(m):
        return f"█{m.group(0)}█"
    return regex.sub(replacer, line)

async def do_article_search(writer, reader, search_state, wrapped_lines):
    if not writer or writer.is_closing():
        return
    try:
        writer.write("\r\n=== Internal Article Search ===\r\nSearch for: ")
        await writer.drain()
    except (BrokenPipeError, ConnectionError):
        return
    srch = await read_line_custom(writer, reader)
    srch = srch.strip()
    if not srch:
        try:
            writer.write("No search term given.\r\n")
            await writer.drain()
        except (BrokenPipeError, ConnectionError):
            return
        return
    search_state.term = srch
    search_state.matches = find_all_matches_in_wrapped(wrapped_lines, srch)
    search_state.match_index = 0
    if not search_state.matches:
        try:
            writer.write("No matches found.\r\n")
            await writer.drain()
        except (BrokenPipeError, ConnectionError):
            return
        search_state.term = None
    else:
        try:
            writer.write(f"Found {len(search_state.matches)} matches.\r\n")
            await writer.drain()
        except (BrokenPipeError, ConnectionError):
            return

async def jump_to_next_match(search_state, total_pages, page_size, current_page):
    if not search_state.term or not search_state.matches:
        return None
    total_matches = len(search_state.matches)
    current_line = current_page * page_size
    start_idx = 0
    for i, (line_idx, _, _) in enumerate(search_state.matches):
        if line_idx >= current_line:
            start_idx = i
            break
    search_state.match_index = start_idx - 1
    for _ in range(total_matches):
        search_state.match_index = (search_state.match_index + 1) % total_matches
        line_idx, _, _ = search_state.matches[search_state.match_index]
        page_idx = line_idx // page_size
        if page_idx != current_page:
            return page_idx
    return None

async def jump_to_prev_match(search_state, total_pages, page_size, current_page):
    if not search_state.term or not search_state.matches:
        return None
    total_matches = len(search_state.matches)
    current_line = current_page * page_size
    start_idx = total_matches - 1
    for i, (line_idx, _, _) in enumerate(reversed(search_state.matches)):
        if line_idx < current_line:
            start_idx = total_matches - 1 - i
            break
    search_state.match_index = start_idx + 1
    for _ in range(total_matches):
        search_state.match_index = (search_state.match_index - 1) % total_matches
        line_idx, _, _ = search_state.matches[search_state.match_index]
        page_idx = line_idx // page_size
        if page_idx != current_page:
            return page_idx
    return None

async def loading_dots(writer):
    if not writer or writer.is_closing():
        return
    dots = ""
    try:
        while True:
            try:
                dots += "."
                if not writer.can_position:
                    return
                writer.write(f"\rLoading{dots[-3:]}\r")
                await writer.drain()
            except (BrokenPipeError, ConnectionError):
                return
            await asyncio.sleep(0.3)
    except asyncio.CancelledError:
        pass

# --------------------- PAGINATE ARTICLE ---------------------

async def paginate_article(
    conf,
    wrapped_lines, writer, reader,
    page_size, line_width,
    raw_lines, toc,
    initial_page=0,
    page_title=None, article=None, depth=0
):
    if not writer or writer.is_closing():
        return False
    user_id = str(uuid.uuid4())
    total_lines = len(wrapped_lines)
    if total_lines == 0:
        try:
            writer.write("Article is empty.\r\n")
            await writer.drain()
        except (BrokenPipeError, ConnectionError):
            return False
        return False
    total_pages = (total_lines + page_size - 1) // page_size
    page_index = min(max(initial_page, 0), total_pages - 1)
    search_state = ArticleSearchState()
    need_reprint = True
    keep_going = True
    digit_buffer = ""

    page = article
    article_pictures = None
    picture_state = {}
    links = [l for l in (page.links if page else []) if len(l) > 1]
    link_positions = []

    def find_links_in_lines():
        # Inspect each displayed line once instead of rescanning the full
        # article for every link. Wrapped titles never create phantom links.
        by_label = {link.casefold(): link for link in links}
        for line_number, line in enumerate(wrapped_lines):
            for match in re.finditer(r"\[([^\[\]]+)\]", line):
                target = by_label.get(match.group(1).casefold())
                if target:
                    link_positions.append((line_number, match.start(), match.end(), target))

    find_links_in_lines()

    def get_page_links(page_idx):
        start = page_idx * page_size
        end = min(start + page_size, total_lines)
        return [lp for lp in link_positions if start <= lp[0] < end]

    def highlight_lines_with_links(page_lines, page_idx, sel_link_idx):
        page_links = get_page_links(page_idx)
        out_lines = page_lines[:]
        for i, (line_idx, start, end, link) in enumerate(page_links):
            local_idx = line_idx - (page_idx * page_size)
            if 0 <= local_idx < len(out_lines):
                line = out_lines[local_idx]
                if i == sel_link_idx:
                    out_lines[local_idx] = line[:start] + "<" + line[start+1:end-1] + ">" + line[end:]
                else:
                    out_lines[local_idx] = line
        if search_state.term:
            for i, line in enumerate(out_lines):
                highlighted = highlight_line(line, search_state.term)
                out_lines[i] = highlighted if len(printable(highlighted, writer.encoding)) <= line_width else re.sub(re.escape(search_state.term), lambda m: m.group(0).upper(), line, flags=re.I)
        return out_lines

    async def update_link_selection(old_idx, new_idx, page_idx, digits=""):
        nonlocal need_reprint
        if not writer.can_position or search_state.term or total_pages > 9999:
            need_reprint = True
            return
        page_links = get_page_links(page_idx)
        total_lines_on_page = min(page_size, total_lines - page_idx * page_size)
        # Do not address a screen that may have wrapped unexpectedly.
        visible = wrapped_lines[page_idx * page_size:page_idx * page_size + total_lines_on_page]
        if any(not 0 <= writer.cell_width(line) <= writer.width for line in visible):
            need_reprint = True
            return
        positions = []
        for index, left, right in ((old_idx, "[", "]"), (new_idx, "<", ">")):
            if index is None or not 0 <= index < len(page_links):
                continue
            line_idx, start, end, _ = page_links[index]
            line = wrapped_lines[line_idx]
            offset = writer.cell_width(line[:start])
            span = writer.cell_width(line[start+1:end-1])
            if offset < 0 or span < 0 or offset + span + 1 >= writer.width:
                need_reprint = True
                return
            positions.append((line_idx - page_idx * page_size, offset, span, left, right))
        try:
            if not writer.erase_navigation_digits(total_lines_on_page, digits):
                need_reprint = True
                return
            for row, offset, span, left, right in positions:
                writer.goto(row, offset)
                writer.write(left)
                writer.goto(row, offset + span + 1)
                writer.write(right)
            writer.restore_footer_cursor(total_lines_on_page)
            await writer.drain()
        except (BrokenPipeError, ConnectionError):
            return

    selected_link = None

    while keep_going:
        if need_reprint:
            try:
                writer.clear()
                start = page_index * page_size
                end = min(start + page_size, total_lines)
                page_lines = wrapped_lines[start:end]
                page_lines = highlight_lines_with_links(page_lines, page_index, selected_link)
                for line in page_lines:
                    writer.write(line + "\r\n")
                await send_pending_picture(writer,reader,picture_state)
                writer.footer((f"Page {page_index+1}/{total_pages} h/l j/k q/w r t s/d/f" if writer.width<30 else
                               f"Page {page_index+1}/{total_pages} h/l:page j/k:link t:TOC q/w:exit s/d/f:find r:redraw")
                              + f"{' a:AI' if conf['AI_ACTIVATED'] else ''} i:image {digit_buffer}")
                await writer.drain()
            except (BrokenPipeError, ConnectionError):
                return False
            need_reprint = False

        key = await read_key(reader, counted=True)
        if not key:
            return False

        if key in ("\x08","\x7f","\x15") and digit_buffer:
            digit_buffer="" if key=="\x15" else digit_buffer[:-1]
            need_reprint=True
            continue
        if key.isascii() and key.isdecimal():
            if len(digit_buffer) + len(key) <= 6:
                digit_buffer += key
                writer.write(key)
                await writer.drain()
            continue


        key, count = navigation_step(key, digit_buffer)
        page_links = get_page_links(page_index)

        if key in ("\r", "\n"):
            if digit_buffer:
                try:
                    new_page = int(digit_buffer) - 1
                    if 0 <= new_page < total_pages:
                        page_index = new_page
                        selected_link = None
                        digit_buffer = ""
                        need_reprint = True
                    else:
                        digit_buffer = ""
                        need_reprint = True
                except ValueError:
                    digit_buffer = ""
                    need_reprint = True
            elif selected_link is not None and selected_link < len(page_links) and page:
                link_title = page_links[selected_link][3]
                if depth >= 32:
                    writer.write("\r\nLink history full; press q to go back.\r\n")
                    await writer.drain()
                    continue
                try:
                    writer.clear()
                    writer.write("Loading...\r\n" if not writer.can_position else "Loading\r")
                    await writer.drain()
                except (BrokenPipeError, ConnectionError):
                    return False
                loading_task = asyncio.create_task(loading_dots(writer))
                try:
                    new_page = await asyncio.wait_for(WikiService(conf["LANG"]).page(link_title), 25)
                except (WikiError, asyncio.TimeoutError):
                    loading_task.cancel()
                    try:
                        await loading_task
                    except asyncio.CancelledError:
                        pass
                    try:
                        writer.erase_line()
                        writer.write("Failed to load link.\r\n")
                        await writer.drain()
                    except (BrokenPipeError, ConnectionError):
                        return False
                    need_reprint = True
                    continue
                new_content = remove_wiki_markup(new_page.content)
                new_content = re.sub(r'\n\s+', '\n', new_content)
                sub_links = [l for l in new_page.links if len(l) > 1]
                new_wrapped = wrap_content(new_content, line_width, sub_links)
                new_toc, new_raw = extract_toc_and_lines(new_content)
                loading_task.cancel()
                try:
                    await loading_task
                except asyncio.CancelledError:
                    pass
                try:
                    writer.erase_line()
                    await writer.drain()
                except (BrokenPipeError, ConnectionError):
                    return False
                if await paginate_article(conf, new_wrapped, writer, reader, page_size, line_width, new_raw, new_toc, page_title=link_title, article=new_page, depth=depth+1):
                    return True
                need_reprint = True
            elif total_pages > 1:
                page_index = (page_index + 1) % total_pages
                selected_link = None
                need_reprint = True
            continue

        elif key == "r":
            digit_buffer = ""
            need_reprint = True

        elif count is not None:
            digits, digit_buffer = digit_buffer, ""
            old_page, old_sel = page_index, selected_link
            moves = await navigation_burst(reader, writer, key, count)
            for direction, n in moves:
                if direction in ("h", "l"):
                    new_page = (page_index + (n if direction == "l" else -n)) % total_pages
                    if new_page != page_index:
                        page_index = new_page
                        selected_link = None
                else:
                    page_links = get_page_links(page_index)
                    if page_links:
                        # Preserve the existing cycle: unselected, link 0 ... N-1.
                        new_sel = ((0 if selected_link is None else selected_link + 1)
                                   + (n if direction == "j" else -n)) % (len(page_links) + 1)
                        selected_link = new_sel - 1 if new_sel else None
            if page_index != old_page:
                need_reprint = True
            elif old_sel != selected_link or digits:
                await update_link_selection(old_sel, selected_link, page_index, digits)

        elif key == "t" and toc:
            toc_opts = [header for header, _ in toc]
            sel = await select_option(toc_opts, writer, reader, page_size, "(hjkl=nav, t=exit-TOC, q(w)=exit): ", page_index, is_toc=True)
            if sel == "superquit":
                return True
            if sel == TOC_GO_TO_ARTICLE_START:
                page_index = 0
                need_reprint = True
            elif sel is not None and isinstance(sel, int):
                chapter_raw = toc[sel][1]
                preceding_text = "\n".join(raw_lines[:chapter_raw])
                preceding_text = remove_wiki_markup(preceding_text)
                preceding_wrapped = wrap_content(preceding_text, line_width, links)
                new_page_idx = (len(preceding_wrapped) + bool(preceding_wrapped)) // page_size
                if new_page_idx >= total_pages:
                    new_page_idx = total_pages - 1
                page_index = new_page_idx
                need_reprint = True
            try:
                writer.clear()
                await writer.drain()
            except (BrokenPipeError, ConnectionError):
                return False
            selected_link = None
            digit_buffer = ""
            need_reprint = True

        elif key == "q":
            keep_going = False

        elif key == "w":
            return True

        elif key == "s":
            search_state.term = None
            search_state.matches = []
            search_state.match_index = 0
            await do_article_search(writer, reader, search_state, wrapped_lines)
            need_reprint = True
            selected_link = None

        elif key == "d" and search_state.term:
            new_pg = await jump_to_next_match(search_state, total_pages, page_size, page_index)
            if new_pg is not None:
                page_index = new_pg
                need_reprint = True
            selected_link = None

        elif key == "f" and search_state.term:
            new_pg = await jump_to_prev_match(search_state, total_pages, page_size, page_index)
            if new_pg is not None:
                page_index = new_pg
                need_reprint = True
            selected_link = None

        elif key == "i" and page_title:
            writer.finish_line()
            if article_pictures is None:
                writer.write("Loading article illustrations...\r\n"); await writer.drain()
                try:
                    article_pictures=await WikiService(conf['LANG']).images(page_title)
                except (WikiError,ValueError,AttributeError):
                    article_pictures=[]
            images=article_pictures
            if images:
                choice=await select_option([f"{im.section[:22]}: {im.caption}" for im in images],writer,reader,page_size,"Article illustrations", action_keys=("f","t","g") if writer.picture_mode!="off" else ())
                if choice=="superquit": return True
                if isinstance(choice,(int,tuple)):
                    action,idx=choice if isinstance(choice,tuple) else ("",choice)
                    im=images[idx]
                    if await show_picture(writer,reader,im.url,line_width,page_size,send=bool(action),tiny=action=="t",huge=action=="g",label=im.caption,section=im.section,deferred=picture_state):return True
            else:
                if await paginate(["No article illustrations available."],writer,reader,page_size,enter_label="back") is True:return True
            need_reprint=True
        elif key == "a" and conf["AI_ACTIVATED"]:
            article_text = page.content if page else "\n".join(wrapped_lines)
            url="https://"+conf["LANG"]+".wikipedia.org/wiki/"+quote((page_title or "Article").replace(" ","_"),safe="")
            passage="\n".join(wrapped_lines[page_index*page_size:(page_index+1)*page_size])
            if await show_ai_conversation_overlay(conf, writer, reader, article_text, page_index, user_id, line_width, page_size, previous_mode="wiki",article_title=page_title,article_url=url,article_passage=passage):
                return True
            need_reprint = True

    return False

# --------------------- AI CONVERSATION OVERLAY ---------------------

async def stream_ai_with_spinner_and_interrupts(
    conf, question, article_context, article_page,
    user_id, conversation_history, writer, reader, max_width=80, *, article_title=None, article_url=None, article_passage=""
):
    """In-process typed events. There is no second server or WebSocket port."""
    payload = {
        "conversation": [{"speaker": speaker, "text": text[:2000]}
                         for _, speaker, text in conversation_history[-12:]],
        "context": article_context[:400000],
        "new_question": question[:1000],
        "article_title": article_title or "", "article_url": article_url or "",
        "article_passage": article_passage,
    }
    parts = []
    chars = 0
    canceled = superquit = cleared = False
    async def emit(kind, text=""):
        nonlocal chars
        if kind=="status":
            writer.write(text[:max_width]+"\r\n")
            await writer.drain()
            return
        if kind=="error":text="\n["+text+"]\n"
        elif kind!="delta":return
        text=text[:max(0,16000-chars)]
        chars+=len(text)
        parts.append(text)
        # Render the final paginated answer exactly once on every profile.
        # Avoid duplicated preview bytes on low-speed links.

    async def receive():
        try:
            writer.finish_line()
            writer.write("Working... c:cancel w:exit\r\n")
            await writer.drain()
            await asyncio.wait_for(conf["RESEARCH"].answer(payload, emit), 100)
        except (OSError, asyncio.TimeoutError, ValueError, ProviderError):
            parts.append("\n[Research assistant is unavailable. Please try again.]")
        finally:
            if not writer.is_closing():
                writer.write("\r\n")
                await writer.drain()

    async def interrupt():
        nonlocal canceled, superquit, cleared
        while True:
            ch = await read_key(reader)
            if not ch or ch in ("q", "w", "c"):
                canceled = True
                superquit = ch == "w" or not ch
                cleared = ch == "c"
                return

    tasks = [asyncio.create_task(receive()), asyncio.create_task(interrupt())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED, timeout=105)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    final_text = "" if cleared else "".join(parts)
    if not final_text and not canceled:
        final_text = "[Research assistant timed out. Please try again.]"
    return final_text, canceled, superquit

async def browse_web(conf, writer, reader, query, line_width, page_size):
    """Read-only results browser; fetch selected articles, keep result cursor."""
    mode, term = route_query(query)
    if mode is None and (symbol:=market_query(query)):
        return await show_market(writer,reader,symbol,line_width,page_size)
    status = {"pdf":"Extracting public PDF...", "doi":"Looking for accessible paper records...", "pubmed":"Searching PubMed...", "science":"Searching science indexes...", "oa":"Searching open-access literature...",
              "arxiv":"Searching arXiv...", "feed":"Loading feed...", "paper":"Loading paper...",
              "fulltext":"Loading open-access full text...", "news":"Searching news...", "singularity":"Loading Singularity Index...", "hn":"Loading Hacker News..."}.get(mode,"Searching web...")
    writer.finish_line()
    writer.write(status+"\r\n")
    await writer.drain()
    hint=market_hint(query) if mode is None and not query.startswith(":") else None
    quote_task=asyncio.create_task(market_data(hint,"week")) if hint else None
    try:
        sources = await conf["RESEARCH"].search(query)
    except ProviderError as exc:
        writer.write(str(exc)+"\r\n")
        await writer.drain()
        sources=[]
    quote_data=await quote_task if quote_task else None
    # An asset chart remains discoverable even if the quote service is temporarily down.
    if not sources and not hint:
        if query.strip().lower().startswith(("https://","http://")):
            writer.write("Could not retrieve this URL. It may be blocked, unavailable or unsupported.\r\n")
        elif mode in ("pubmed","science","oa","arxiv","paper","arxiv-id"):
            writer.write("No matching records returned (or index unavailable). Try fewer terms.\r\n")
        else:
            writer.write("No matching records returned. Try fewer search terms, :library or a direct URL.\r\n")
        await writer.drain()
        return False
    direct = (query.strip().startswith(("https://","http://")) or mode in ("paper","fulltext","arxiv-id","pdf","doi","singularity")) and len(sources)==1
    selected=0
    opened={}
    adjacent=False
    while True:
        if not direct and not adjacent:
            labels=[s.title for s in sources]
            suffixes=[source_list_suffix(s) for s in sources]
            if hint:
                labels.insert(0,quote_label(hint,quote_data));suffixes.insert(0,"")
            selected=await select_option(labels,writer,reader,page_size,"Results",initial_index=selected,suffixes=suffixes)
            if selected=="superquit":
                return True
            if selected is None:
                return False
        adjacent=False
        if hint and selected==0:
            if await show_market(writer,reader,hint,line_width,page_size): return True
            continue
        source_index=selected-(1 if hint else 0)
        if source_index not in opened:
            source=sources[source_index]
            if source.snippet_only and hasattr(conf["RESEARCH"],"open_source"):
                writer.write("\r\nOpening publisher page...\r\n")
                await writer.drain()
                topic=source.related_query
                source=await conf["RESEARCH"].open_source(source)
                if topic:
                    from retrieval import mark_related
                    mark_related(source,topic)
                # Lazy publisher metadata becomes visible on returning to the list.
                if source.published and source.url==sources[source_index].url:
                    sources[source_index].published=source.published
            opened[source_index]=source
        result=await browse_source(conf,writer,reader,opened[source_index],line_width,page_size,siblings=len(sources)>1)
        if result is True:return True
        if result in ("previous-result","next-result"):
            selected=(source_index+(1 if result=="next-result" else -1))%len(sources)+(1 if hint else 0)
            adjacent=True
            continue
        if direct:return False

async def browse_source(conf, writer, reader, source, width, page_size, depth=0,siblings=False):
    from knowledge import paper_pmcid, pmc_figures
    from hn_station import discussion_link
    pmcid=paper_pmcid(source)
    discussion=discussion_link(source)
    tried_figures=False
    state={}
    selected=0
    while True:
        # Publication comes first, even when the publisher put it in a footer.
        from retrieval import dated_contents
        date,body=dated_contents(source)
        header=[source.title]+(["Published: "+date] if date else [])
        if source.publisher and "Publisher:" not in source.text:header.append("Publisher: "+source.publisher)
        parts=header+[""]+body+["","Source URL:",source.url] if source.kind in ("feed","paper") or source.snippet_only else header+[source.url,""]+body
        lines=wrap_block_of_text(parts,width,writer.encoding)
        images=getattr(source,"images",[])
        keys={"p":"previous-result","n":"next-result"} if siblings else {}
        if images or (pmcid and not tried_figures):keys["i"]="image"
        if conf.get("AI_ACTIVATED"):keys["a"]="ai"
        if discussion and depth<8:keys["c"]="hn-comments"
        result=await paginate(lines,writer,reader,page_size,enter_label="links" if source.links else "back",state=state,extra_keys=keys,extra_hint=" ".join(k for k in ("p/n:result" if siblings else "", "i:pic" if "i" in keys else "", "a:AI" if "a" in keys else "", "c:comments" if "c" in keys else "") if k))
        if result in ("previous-result","next-result"):return result
        if result=="hn-comments":
            writer.write("Loading Hacker News discussion...\r\n");await writer.drain()
            try:records=await conf["RESEARCH"].search(discussion)
            except ProviderError:records=[]
            if records and await browse_source(conf,writer,reader,records[0],width,page_size,depth+1):return True
            if not records:
                writer.write("Discussion unavailable.\r\n");await writer.drain()
            continue
        if result=="ai":
            passage="\n".join(lines[state.get("page",0)*page_size:(state.get("page",0)+1)*page_size])
            if await show_ai_conversation_overlay(conf,writer,reader,source.text,state.get("page",0),str(uuid.uuid4()),width,page_size,article_title=source.title,article_url=source.url,article_passage=passage):return True
            continue
        if result=="image":
            if not images and pmcid and not tried_figures:
                tried_figures=True
                writer.write("Loading PMC article figures...\r\n");await writer.drain()
                images=source.images=await pmc_figures(pmcid)
            if not images:
                writer.write("No accessible article figures. Try the full-text or PDF link.\r\n");await writer.drain();continue
            pdf_pages=all(url.startswith("pdf-page:") for _,url in images)
            image_index=state.get("image_index",0)
            while True:
                direct_pdf=pdf_pages and writer.picture_mode!="off"
                choice=await select_option([label for label,_ in images],writer,reader,page_size,"PDF pages" if pdf_pages else "Images", initial_index=image_index, action_keys=("f","t","g") if writer.picture_mode!="off" else (), action_enter="send" if direct_pdf else "preview")
                if choice=="superquit": return True
                if not isinstance(choice,(int,tuple)):break
                action,idx=choice if isinstance(choice,tuple) else ("f" if direct_pdf else "",choice)
                image_index=state["image_index"]=idx
                if await show_picture(writer,reader,images[idx][1],width,page_size,send=bool(action),tiny=action=="t",huge=action=="g",label=images[idx][0],detailed=(images[idx][1].startswith(("https://sdo.gsfc.nasa.gov/","https://services.swpc.noaa.gov/images/"))),deferred=state): return True
                # The browser returns to the article itself during the scan.
                # Native PDF readers retain their original page-menu flow.
                if "_picture" in state or not pdf_pages:break
            continue
        if result is True:
            return True
        if result!="query" or not source.links:
            return False
        if depth>=8:
            writer.write("Link history full. Use q to go back.\r\n")
            await writer.drain()
            continue
        choice=await select_option([label for label,_ in source.links],writer,reader,page_size,"Web links",initial_index=selected)
        if choice=="superquit":
            return True
        if choice is None:
            continue
        selected=choice
        url=source.links[selected][1]
        writer.write("Loading page...\r\n")
        await writer.drain()
        try:
            children=await conf["RESEARCH"].search(url)
        except ProviderError:
            children=[]
        if not children:
            writer.write("Page unavailable.\r\n")
            await writer.drain()
            continue
        if len(children)>1:
            active=0
            while True:
                active=await select_sources(children,writer,reader,page_size,"Linked records",initial_index=active)
                if active=="superquit": return True
                if not isinstance(active,int): break
                if await browse_source(conf,writer,reader,children[active],width,page_size,depth+1): return True
        else:
            child=children[0]
            if child.snippet_only and hasattr(conf["RESEARCH"],"open_source"):
                child=await conf["RESEARCH"].open_source(child)
            if await browse_source(conf,writer,reader,child,width,page_size,depth+1):return True

HOME_LINES=[
    NIC_BANNER,
    "----------------------------------",
    "REFERENCE  Wikipedia topic  :random",
    "DISPATCH   :brief  :news  :hn  :feeds  :wire",
    "SCIENCE    :science  :pubmed  :arxiv  :index",
    "DOCUMENTS  :paper  :doi  :oa  :pdf",
    "LIBRARY    :library  :archive  :learn",
    "MARKETS    :market  :quotes",
    "OBSERVATORY :weather :radar :forecast :wind :solar :aurora",
    "NETWORK    :web  :wiby  :ai  :pictures  :donate",
    "COMMUNITY  :board  :exchange  :comics  :asmr",
    "CONSOLE    :term  :packet  :history  :morehelp  :quit",
]
LEARN_TOPICS=["AGI","Physics","Chemistry","Biology","Astronomy","Mathematics","Earth science","Computer science","Scientific method","Statistics","History of science"]

async def show_home(writer):
    lines=HOME_LINES[:]
    if writer.can_position and not writer.line_mode:
        lines.append("Up/Down history, Tab complete; Left/Right edit")
    else:
        lines.append("Use :history or :again for earlier commands")
    for line in wrap_block_of_text(lines,writer.width):
        writer.write(line+"\r\n")
    await writer.drain()

def answer_sources(reply):
    """Extract the final numbered source list for read-only navigation."""
    from retrieval import validate_url
    footer=reply.rpartition("\n\nSources:\n")
    if not footer[1]:return []
    links=[];seen=set()
    for line in footer[2].splitlines()[:8]:
        match=re.fullmatch(r"\[(\d+)\] (.{1,400}) — (https?://[^\s]{1,1500})",line)
        if not match:continue
        url=match[3]
        try:validate_url(url)
        except (ValueError,TypeError):continue
        if url not in seen:
            seen.add(url);links.append((match[2],url))
    return links


async def show_ai_conversation_overlay(
    conf, writer, reader, article_text, article_page,
    user_id, line_width, page_size, is_top_level=False,
    initial_question=None, previous_mode="wiki", *, article_title=None, article_url=None, article_passage=""
):
    """Conversation follows the latest answer; transcript is optional."""
    conversation=[]
    history=History()
    question=initial_question
    while not writer.is_closing():
        if question is None:
            writer.clear()
            writer.write("RESEARCH ASSISTANT\r\n")
            if article_title:
                for line in wrap_block_of_text(["Reading: "+article_title],line_width,writer.encoding):
                    writer.write(line+"\r\n")
                writer.write("Ask about this document (or request web research).\r\n")
            writer.write("Enter a question or follow-up. q:back w:exit\r\nYou> ")
            await writer.drain()
            question=(await read_command_line(writer,reader,"You> ",history,read_line_custom)).strip()
        if question.lower() in ("q",":quit",":back"):
            return False
        if question.lower() in ("w",":wiki"):
            return True
        if not question:
            question=None; continue
        if re.search(r"sk-or-v1-[0-9a-f]{24,}",question,re.I):
            writer.write("Do not paste credentials over Telnet. Use the HTTPS NIC page.\r\n");await writer.drain();question=None;continue
        history.add(question)
        reply,canceled,superquit=await stream_ai_with_spinner_and_interrupts(conf,question,article_text,article_page,user_id,conversation,writer,reader,line_width,article_title=article_title,article_url=article_url,article_passage=article_passage)
        if superquit: return True
        reply+=(" [Canceled]" if canceled else "")
        conversation.extend([(datetime.now().timestamp(),"You",question),(datetime.now().timestamp(),"AI",reply)])
        conversation=conversation[-24:]
        lines=wrap_block_of_text((["Document: "+article_title,""] if article_title else [])+["You: "+question,"",*("AI: "+reply).splitlines()],line_width,writer.encoding)
        state={}
        links=answer_sources(reply)
        keys={"b":"transcript"}
        if links:keys["s"]="sources"
        while True:
            result=await paginate(lines,writer,reader,page_size,enter_label="ask",state=state,extra_keys=keys,extra_hint="b:chat"+(" s:src" if links else ""))
            if result=="sources":
                selected=await select_option([label for label,_ in links],writer,reader,page_size,"Research sources")
                if selected=="superquit":return True
                if isinstance(selected,int) and await browse_web(conf,writer,reader,links[selected][1],line_width,page_size):return True
                continue
            if result=="transcript":
                transcript=[]
                for _,speaker,txt in conversation: transcript.extend([*(speaker+": "+txt).splitlines(),""])
                reviewed=await paginate(wrap_block_of_text(transcript,line_width),writer,reader,page_size,enter_label="back")
                if reviewed is True: return True
                continue
            if result=="query": question=None; break
            return bool(result)
    return False

# --------------------- GUESTBOOK FUNCTIONS ---------------------

def init_guestbook_db():
    try:
        conn = sqlite3.connect(os.environ.get("GUESTBOOK_DB", "guestbook.db"), timeout=3)
        c = conn.cursor()
        c.execute('''CREATE TABLE IF NOT EXISTS entries (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            name TEXT NOT NULL,
            comment TEXT NOT NULL
        )''')
        conn.commit()
        conn.close()
    except sqlite3.Error as e:
        print(f"[ERROR] Guestbook DB init failed: {e}")

def add_guestbook_entry(name, comment):
    if not (1 <= len(name) <= 20 and 1 <= len(comment) <= 1200):
        return False
    if not board.precheck(name, comment):
        return False
    try:
        from contextlib import closing
        with closing(sqlite3.connect(os.environ.get("GUESTBOOK_DB", "guestbook.db"), timeout=3)) as conn:
            with conn:
                conn.execute("BEGIN IMMEDIATE")
                if conn.execute("SELECT COUNT(*) FROM entries").fetchone()[0] >= 10000:
                    return False
                if conn.execute("SELECT COUNT(*) FROM entries WHERE date>=datetime('now','localtime','-1 hour')").fetchone()[0] >= 30:
                    return False
                if conn.execute("SELECT 1 FROM entries WHERE name=? AND comment=? LIMIT 1", (name,comment)).fetchone():
                    return False
                date = datetime.now().strftime("%Y-%m-%d %H:%M")
                conn.execute("INSERT INTO entries (date, name, comment) VALUES (?, ?, ?)", (date, name, comment))
        return True
    except sqlite3.Error:
        return False

def get_guestbook_entries():
    try:
        conn = sqlite3.connect(os.environ.get("GUESTBOOK_DB", "guestbook.db"), timeout=3)
        c = conn.cursor()
        c.execute("SELECT date, name, comment FROM entries ORDER BY id DESC LIMIT 500")
        entries = c.fetchall()
        conn.close()
        return entries
    except sqlite3.Error as e:
        print(f"[ERROR] Guestbook fetch failed: {e}")
        return []

async def show_guestbook(writer, reader, line_width, page_size):
    if not writer or writer.is_closing():
        return False
    await asyncio.to_thread(init_guestbook_db)
    entries = await asyncio.to_thread(get_guestbook_entries)
    max_comment_len = min(1200, line_width * (page_size * 2 // 3))
    lines_for_pagination = []
    for date, name, comment in entries:
        lines_for_pagination.append(f"{date} | {name}")
        wrapped_comment = textwrap.fill(comment, width=line_width).splitlines()
        lines_for_pagination.extend(wrapped_comment)
        lines_for_pagination.append("")
    total_lines = len(lines_for_pagination)
    total_pages = (total_lines + page_size - 1) // page_size if lines_for_pagination else 1
    page_index = 0
    digit_buffer = ""
    need_reprint = True
    while True:
        if need_reprint:
            try:
                writer.clear()
                start = page_index * page_size
                end = min(start + page_size, total_lines)
                for line in lines_for_pagination[start:end]:
                    writer.write(line + "\r\n")
                writer.footer(f"Page {page_index+1}/{total_pages} Enter:input h/l:page q/w:exit {digit_buffer}")
                await writer.drain()
            except (BrokenPipeError, ConnectionError):
                return False
            need_reprint = False
        key = await read_key(reader, counted=True)
        if not key:
            return False
        if key in ("\x08","\x7f","\x15") and digit_buffer:
            digit_buffer="" if key=="\x15" else digit_buffer[:-1]
            need_reprint=True
            continue
        if key.isascii() and key.isdecimal():
            if len(digit_buffer) + len(key) <= 6:
                digit_buffer += key
                writer.write(key)
                await writer.drain()
            continue
        if key in ("\r", "\n"):
            if digit_buffer:
                try:
                    new_page = int(digit_buffer) - 1
                    if 0 <= new_page < total_pages:
                        page_index = new_page
                        digit_buffer = ""
                        need_reprint = True
                    else:
                        digit_buffer = ""
                        need_reprint = True
                except ValueError:
                    digit_buffer = ""
                    need_reprint = True
            else:
                while True:
                    try:
                        writer.clear()
                        writer.write("=== New Guestbook Entry ===\r\nName (max 20 chars): ")
                        await writer.drain()
                    except (BrokenPipeError, ConnectionError):
                        return False
                    name = await read_line_custom(writer, reader)
                    name = name.strip()
                    if len(name) > 20:
                        try:
                            writer.write("Error: Name too long. Try again.\r\n")
                            await writer.drain()
                        except (BrokenPipeError, ConnectionError):
                            return False
                        await asyncio.sleep(1)
                        continue
                    try:
                        writer.write(f"Comment (max {max_comment_len} chars):\r\n")
                        await writer.drain()
                    except (BrokenPipeError, ConnectionError):
                        return False
                    comment = await read_line_custom(writer, reader)
                    comment = comment.strip()[:max_comment_len]
                    if name and comment:
                        added = await asyncio.to_thread(add_guestbook_entry, name, comment)
                        try:
                            writer.write("Entry added!\r\n" if added else "Entry rejected, duplicate, or posting limit reached.\r\n")
                            await writer.drain()
                        except (BrokenPipeError, ConnectionError):
                            return False
                        entries = await asyncio.to_thread(get_guestbook_entries)
                        lines_for_pagination = []
                        for date, name, comment in entries:
                            lines_for_pagination.append(f"{date} | {name}")
                            wrapped_comment = textwrap.fill(comment, width=line_width).splitlines()
                            lines_for_pagination.extend(wrapped_comment)
                            lines_for_pagination.append("")
                        total_lines = len(lines_for_pagination)
                        total_pages = (total_lines + page_size - 1) // page_size
                        page_index = 0
                    else:
                        try:
                            writer.write("Entry discarded (empty name or comment).\r\n")
                            await writer.drain()
                        except (BrokenPipeError, ConnectionError):
                            return False
                    await asyncio.sleep(1)
                    need_reprint = True
                    break
            continue
        key, count = navigation_step(key, digit_buffer)
        if count is not None:
            moves = await navigation_burst(reader, writer, key, count)
            new_page = (page_index + sum(n if direction in ("l", "j") else -n for direction,n in moves)) % max(1, total_pages)
            need_reprint = new_page != page_index or bool(digit_buffer)
            page_index = new_page
            digit_buffer = ""
        elif key == "r":
            digit_buffer = ""
            need_reprint = True
        elif key == "q":
            try:
                writer.write("\r\n")
                await writer.drain()
            except (BrokenPipeError, ConnectionError):
                return False
            return False
        elif key == "w":
            try:
                writer.write("\r\n")
                await writer.drain()
            except (BrokenPipeError, ConnectionError):
                return False
            return True

# --------------------- TOP LEVEL WIKI SEARCH ---------------------

async def top_level_wiki_search(conf, writer, reader, query, line_width, page_size, choose_result=False,random_article=False):
    if not writer or writer.is_closing():
        return False
    try:
        writer.write("Selecting a random article...\r\n" if random_article else f"Searching for '{query}'...\r\n")
        await writer.drain()
    except (BrokenPipeError, ConnectionError):
        return False
    wiki = WikiService(conf["LANG"])
    try:
        results = await wiki.random() if random_article else await wiki.search(query)
    except (WikiError, asyncio.TimeoutError):
        writer.write("Wikipedia search temporarily unavailable. Please try again.\r\n")
        await writer.drain()
        return False
    if not results:
        try:
            writer.write("No results found.\r\n\r\n")
            await writer.drain()
        except (BrokenPipeError, ConnectionError):
            return False
        return False
    if choose_result:
        selected = await select_option(results, writer, reader, page_size, "Wikipedia results")
        if selected == "superquit":
            return True
        if selected is None:
            return False
        page_title = results[selected]
    else:
        page_title = results[0]
    try:
        writer.write(f"\r\nRetrieving page: {page_title}\r\n")
        await writer.drain()
    except (BrokenPipeError, ConnectionError):
        return False
    try:
        try:
            page = await asyncio.wait_for(wiki.page(page_title), 25)
        except DisambiguationError as e:
            opts = [opt.strip() for opt in e.options]
            sel = await select_option(opts, writer, reader, page_size, "(h/l=prev/next, j/k=chapter, q(w)=exit): ", is_toc=False)
            if sel == "superquit":
                return True
            if sel is None:
                try:
                    writer.write("\r\nCancelled.\r\n")
                    await writer.drain()
                except (BrokenPipeError, ConnectionError):
                    return False
                return False
            page_title = opts[sel]
            try:
                writer.write(f"\r\nRetrieving page: {page_title}\r\n")
                await writer.drain()
            except (BrokenPipeError, ConnectionError):
                return False
            page = await asyncio.wait_for(wiki.page(page_title), 25)
        content = remove_wiki_markup(page.content)
        content = re.sub(r'\n\s+', '\n', content)
        safe_links = [l for l in page.links if len(l) > 1]
        toc, raw_lines = extract_toc_and_lines(content)
        wrapped = wrap_content(content, line_width, safe_links)
        init_page = 0
        if toc:
            toc_opts = [header for header, _ in toc]
            sel = await select_option(toc_opts, writer, reader, page_size, "(hjkl=nav, t=exit-TOC, q(w)=exit): ", init_page, is_toc=True)
            if sel == "superquit":
                return True
            if sel == TOC_GO_TO_ARTICLE_START:
                init_page = 0
            elif sel is not None and isinstance(sel, int):
                chapter_raw = toc[sel][1]
                preceding_text = "\n".join(raw_lines[:chapter_raw])
                preceding_text = remove_wiki_markup(preceding_text)
                preceding_wrapped = wrap_content(preceding_text, line_width, safe_links)
                init_page = (len(preceding_wrapped) + bool(preceding_wrapped)) // page_size
        if await paginate_article(conf, wrapped, writer, reader, page_size, line_width, raw_lines, toc, init_page, page_title, page):
            return True
        try:
            writer.write("\r\n--- End of Article ---\r\n")
            await writer.drain()
        except (BrokenPipeError, ConnectionError):
            return False
    except (WikiError, asyncio.TimeoutError, ValueError) as e:
        try:
            writer.write("Error retrieving article. Please try again.\r\n\r\n")
            await writer.drain()
        except (BrokenPipeError, ConnectionError):
            return False
    return False

# --------------------- SELECT OPTION ---------------------

def source_list_suffix(source):
    from retrieval import short_publication_date
    date=short_publication_date(getattr(source,"published","") or getattr(source,"date",""))
    if getattr(source,"kind","")=="paper":
        return date+"/p" if date else "p"
    return date


def result_row(writer,index,selected,title,suffix=""):
    """Reserve terminal cells for dates, after character-set conversion."""
    prefix=f"{index}. "+("-> " if selected else "   ")
    if not suffix or writer.width-writer.cell_width(prefix+suffix)<5:
        return writer.truncate(prefix+title)
    limit=writer.width-writer.cell_width(prefix+suffix)-1
    title=printable(title,writer.encoding)
    if writer.cell_width(title)>limit:
        while title and writer.cell_width(title)>limit-1:title=title[:-1]
        title=title.rstrip()+"~"
    return prefix+title+" "*(limit-writer.cell_width(title)+1)+suffix


async def select_sources(sources,writer,reader,page_size,prompt,**kwargs):
    return await select_option([s.title for s in sources],writer,reader,page_size,prompt,
                               suffixes=[source_list_suffix(s) for s in sources],**kwargs)


async def select_option(options, writer, reader, page_size, prompt, previous_page=None, is_toc=False, initial_index=0, action_keys=(), action_enter="preview", suffixes=None):
    if not writer or writer.is_closing():
        return None
    selected = 0
    digit_buffer = ""
    display_options = ["[Start]"] + options if is_toc else options
    total = len(display_options)
    if not total:
        return None
    total_pages = (total + page_size - 1) // page_size
    selected = min(total-1,max(0,initial_index))
    page_index = selected // page_size
    need_reprint = True

    async def print_full_page(page_idx, sel_idx, digits):
        try:
            writer.clear()
            start = page_idx * page_size
            end = min(start + page_size, total)
            for i in range(start, end):
                suffix=suffixes[i] if suffixes and not is_toc else ""
                writer.write(result_row(writer,i,i==sel_idx,display_options[i],suffix)+"\r\n")
            if action_keys:
                writer.footer(f"Page {page_idx+1}/{total_pages} q/w r h/l j/k f:send t:tiny g:huge Enter:{action_enter} {digits}")
            else:
                writer.footer(f"Page {page_idx+1}/{total_pages} h/l:page j/k:select Enter:go q/w:exit r:redraw"
                              f"{' t:TOC' if is_toc else ''} {digits}")
            await writer.drain()
        except (BrokenPipeError, ConnectionError):
            return False
        return True

    async def update_selection_inplace(old_sel, new_sel, digits=""):
        if not writer.can_position:
            return await print_full_page(page_index, new_sel, digit_buffer)
        line_count = min(page_size, total - page_index * page_size)
        if not writer.erase_navigation_digits(line_count, digits):
            return await print_full_page(page_index, new_sel, "")
        for index, arrow in ((old_sel, "  "), (new_sel, "->")):
            writer.goto(index - page_index * page_size, len(f"{index}. "))
            writer.write(arrow)
        writer.restore_footer_cursor(line_count)
        await writer.drain()
        return True

    if not await print_full_page(page_index, selected, digit_buffer):
        return None

    while True:
        key = await read_key(reader, counted=True)
        if not key:
            return None
        if key in ("\x08","\x7f","\x15") and digit_buffer:
            digit_buffer="" if key=="\x15" else digit_buffer[:-1]
            if not await print_full_page(page_index,selected,digit_buffer):return None
            continue
        if key.isascii() and key.isdecimal():
            if len(digit_buffer) + len(key) <= 6:
                digit_buffer += key
                writer.write(key)
                await writer.drain()
            continue
        if key in ("\r", "\n"):
            if digit_buffer:
                try:
                    choice = int(digit_buffer)
                    if 0 <= choice <= total - 1:
                        writer.finish_line()
                        await writer.drain()
                        return TOC_GO_TO_ARTICLE_START if is_toc and choice == 0 else (choice - 1 if is_toc else choice)
                    digit_buffer = ""
                except ValueError:
                    digit_buffer = ""
                if not await print_full_page(page_index,selected,digit_buffer):return None
                continue
            else:
                writer.finish_line()
                await writer.drain()
                return TOC_GO_TO_ARTICLE_START if is_toc and selected == 0 else (selected - 1 if is_toc else selected)
        if key in action_keys:
            if digit_buffer and not 0<=int(digit_buffer)<total:
                digit_buffer=""
                if not await print_full_page(page_index,selected,digit_buffer):return None
                continue
            choice=int(digit_buffer) if digit_buffer else selected
            writer.finish_line(); await writer.drain()
            return key, choice
        if key == "q":
            try:
                writer.clear()
                writer.write("Selection cancelled.\r\n")
                await writer.drain()
            except (BrokenPipeError, ConnectionError):
                return None
            return None
        if key == "w":
            writer.finish_line()
            await writer.drain()
            return "superquit"
        if key == "t" and is_toc:
            return TOC_GO_TO_ARTICLE_START
        key, count = navigation_step(key, digit_buffer)
        if key == "r":
            digit_buffer = ""
            if not await print_full_page(page_index, selected, digit_buffer):
                return None
        elif count is not None:
            digits, digit_buffer = digit_buffer, ""
            old_sel, old_page = selected, page_index
            moves = await navigation_burst(reader, writer, key, count)
            for direction, n in moves:
                if direction in ("j", "k"):
                    selected = (selected + (n if direction == "j" else -n)) % total
                    page_index = selected // page_size
                elif total_pages > 1 and n:
                    previous_page = page_index
                    page_index = (page_index + (n if direction == "l" else -n)) % total_pages
                    if page_index != previous_page:
                        selected = page_index * page_size
            if page_index != old_page:
                if not await print_full_page(page_index, selected, ""):
                    return None
            elif selected != old_sel or digits:
                if not await update_selection_inplace(old_sel, selected, digits):
                    return None

# --------------------- SHELL ---------------------

async def shell(raw_reader, raw_writer):
    writer = Terminal(raw_writer)
    reader = Keyboard(raw_reader)
    try:
        await run_shell(reader, writer)
    except (EOFError, OSError, asyncio.TimeoutError):
        # Peer closed, modem dropped carrier, or TCP read timed out.
        pass
    finally:
        writer.close()

async def access_check(writer,reader):
    # The answer is not present in the question: defeats copy/paste bots,
    # not determined bots. No visual CAPTCHA or obscure trivia needed.
    for _ in range(2):
        a=secrets.randbelow(800)+100
        b=secrets.randbelow(18)+2
        subtract=bool(secrets.randbelow(2))
        if subtract:a,b=max(a,b),min(a,b)
        code=str(a-b if subtract else a+b)
        writer.write(f"Access check: {a} {'-' if subtract else '+'} {b} = ")
        await writer.drain()
        try:
            answer=await asyncio.wait_for(read_line_custom(writer,reader),120)
        except asyncio.TimeoutError:
            return False
        if secrets.compare_digest(answer.strip().encode(),code.encode()): return True
        writer.write("Incorrect answer.\r\n"); await writer.drain()
    writer.write("Access denied. Reconnect to try again.\r\n"); await writer.drain()
    return False

async def show_market(writer,reader,query,width,page_size):
    if not query:
        choice=await select_option(MARKET_MENU,writer,reader,page_size,"Market wire")
        if not isinstance(choice,int): return choice=="superquit"
        query=MARKET_SYMBOLS[choice]
        if not query:
            writer.write("Ticker symbol: "); await writer.drain()
            query=(await read_line_custom(writer,reader)).strip()
    symbols=market_symbols(query)
    if not symbols:
        writer.write("Use BTC, gold, BTC in EUR, or BTC vs gold.\r\n");await writer.drain();return False
    period="week";data=None;state={}
    while True:
        if data is None:
            writer.finish_line()
            writer.write("Retrieving market observations...\r\n");await writer.drain()
            data=await asyncio.gather(*(market_data(symbol,period) for symbol in symbols))
        valid=all(data)
        lines=(comparison_lines(*data,period,width,page_size) if len(data)==2 else chart_lines(*data[0],period,width,page_size)) if valid else ["Market data unavailable for "+", ".join(symbols),"Try another symbol or period."]
        keys={"d":"day","v":"week","b":"fortnight","m":"month","s":"halfyear","7":"week","2":"fortnight","4":"month","6":"halfyear"}
        if valid:keys["o"]="observations"
        if valid and writer.picture_mode!="off":keys.update({"f":"frame","t":"tiny","g":"huge"})
        result=await paginate(lines,writer,reader,page_size,enter_label="back",state=state,extra_keys=keys,extra_hint="d:day v:7d b:14d m:28d s:6mo"+(" o:data" if valid else "")+(" f/t/g:pic" if "f" in keys else ""))
        if result in ("day","week","fortnight","month","halfyear"):
            period=result;data=None;state={};continue
        if result=="observations":
            if await paginate(wrap_block_of_text(observation_lines(data,period,width),width,writer.encoding),writer,reader,page_size,enter_label="back") is True:return True
            continue
        if result in ("frame","tiny","huge"):
            codec=writer.picture_codec
            if codec=="robot36":codec={"frame":"robot36","tiny":"robot24","huge":"robot72"}[result]
            raster=await asyncio.to_thread(market_picture,data,period,result,codec,writer.hd_pictures)
            if raster:await send_picture_frame(writer,reader,raster,width,codec,size=result,deferred=state)
            continue
        return result is True

async def observatory_send(writer,reader,raw,width,size,deferred=None):
    from media_station import station_picture
    if writer.picture_mode=="off":return
    codec=writer.picture_codec
    if codec=="robot36":codec={"tiny":"robot24","full":"robot36","huge":"robot72"}[size]
    raster=await station_picture(raw,codec,size)
    if raster:await send_picture_frame(writer,reader,raster,width,codec,size=size,deferred=deferred)
    else:
        writer.write("Picture encoding unavailable.\r\n");await writer.drain()

def observatory_keys(writer):
    return {"i":"preview",**({"f":"full","t":"tiny","g":"huge"} if writer.picture_mode!="off" else {})}

async def show_observatory_preview(writer,reader,raw,width,page_size):
    return await paginate(["GRAPHICS / MONO PREVIEW",""]+preview_lines(raw,width,max(3,page_size-3)),writer,reader,page_size,enter_label="back") is True

async def show_model_map(writer,reader,place,width,page_size,z=6):
    from observatory import forecast_grid_frames,compose_forecast,RADAR_ZOOMS,MODEL_COLS,MODEL_ROWS
    frames=[];index=0;arrows=True;cached=None;state={};auto=None;target=None
    async def send_map(size):
        raw=cached[0]
        if size=="huge" and writer.hd_pictures and writer.picture_codec in ("jpeg","webp"):
            result=await asyncio.to_thread(compose_forecast,place,z,frames[index],arrows,2)
            if result:raw=result[0]
        await observatory_send(writer,reader,raw,width,size,deferred=state)
    while True:
        if not frames:
            writer.finish_line();writer.write("Retrieving hourly precipitation / cloud / wind forecast...\r\n");await writer.drain()
            frames=await forecast_grid_frames(place,z)
            if frames:
                if target:index=min(range(len(frames)),key=lambda i:abs((datetime.fromisoformat(frames[i][0])-datetime.fromisoformat(target)).total_seconds()))
                else:index=0
            else:
                result=await paginate(wrap_block_of_text([place.label,"MODEL MAP UNAVAILABLE","Forecast provider or local rate limit. Try another scale or return to radar."],width,writer.encoding),
                    writer,reader,page_size,enter_label="back",extra_keys={"z":"zoom"},extra_hint="z:scale")
                if result!="zoom":return result is True
                z=RADAR_ZOOMS[(RADAR_ZOOMS.index(z)+1)%len(RADAR_ZOOMS)];continue
        stamp=frames[index][0]
        if cached is None:
            cached=await asyncio.to_thread(compose_forecast,place,z,frames[index],arrows)
            if cached and auto:await send_map(auto)
        when=datetime.fromisoformat(stamp)
        lines=[place.label,"CLOUD / PRECIPITATION FORECAST",f"{when:%d.%m.%Y %H:%M} UTC  {index+1}/{len(frames)}",
               "Scale: "+{5:"wide",6:"regional",7:"local"}[z]+" / wind "+("on" if arrows else "off"),
               "Gray clouds; color: 1h precip (mm).","Wind arrows: flow toward, km/h." if arrows else "Wind overlay hidden.",
               "Model, not radar. Hatch: missing."]
        if cached:
            lines.append(f"Grid: {cached[1]}/{MODEL_COLS*MODEL_ROWS}; wind {cached[2]} arrows.")
        center=frames[index][1][(MODEL_COLS*MODEL_ROWS)//2]
        from weather_station import number,direction
        lines+=["Center: "+number(center[0],"mm",1)+" | "+number(center[1],"%")+" cloud",
                "Wind from "+direction(center[3])+" "+number(center[2]," km/h"),
                "Open-Meteo / Natural Earth."]
        keys={"p":"older","n":"newer","z":"zoom","u":"arrows",**(observatory_keys(writer) if cached else {})}
        hint="p/n:time z:scale u:wind"+(" i:preview" if cached and writer.picture_mode=="off" else " f/t/g:pic" if cached else "")
        result=await paginate(wrap_block_of_text(lines,width,writer.encoding),writer,reader,page_size,enter_label="back",state=state,extra_keys=keys,extra_hint=hint)
        if result in ("older","newer","zoom","arrows"):
            old=(index,z,arrows)
            if result=="older":index=max(0,index-1)
            elif result=="newer":index=min(len(frames)-1,index+1)
            elif result=="arrows":arrows=not arrows
            else:target=stamp;z=RADAR_ZOOMS[(RADAR_ZOOMS.index(z)+1)%len(RADAR_ZOOMS)];frames=[]
            if old!=(index,z,arrows):cached=None;state={}
            continue
        if cached and result=="preview":
            if await show_observatory_preview(writer,reader,cached[0],width,page_size):return True
            continue
        if cached and result in ("tiny","full","huge"):
            # Once requested, fast browser receivers follow subsequent
            # time steps. Native terminals and SSTV require each explicit send.
            if writer.inline_pictures and writer.picture_mode=="companion" and writer.picture_codec in ("jpeg","webp","gif","pcx","mono","cga"):auto=result
            await send_map(result);continue
        return result is True

async def show_radar(writer,reader,place,width,page_size):
    from observatory import radar_index,radar_map,RADAR_ZOOMS
    from datetime import timezone
    from weather_station import windy_url
    writer.finish_line();writer.write("Retrieving radar observations...\r\n");await writer.drain()
    frames=await radar_index()
    if not frames:
        writer.write("Radar provider unavailable. No current observation. Opening model forecast instead.\r\n");await writer.drain();return await show_model_map(writer,reader,place,width,page_size)
    index=0;z=6;image=None;state={};auto=None
    while True:
        stamp,path=frames[index]
        if image is None:
            image=await radar_map(place,z,frames[index])
            if image and auto:await observatory_send(writer,reader,image[0],width,auto,deferred=state)
            if not image:
                writer.write("Radar image unavailable for this area/frame; try another scale or time.\r\n");await writer.drain()
        date=datetime.fromtimestamp(stamp,timezone.utc)
        now=datetime.now(timezone.utc)
        age=max(0,int((now-date).total_seconds()/60))
        lines=[place.label,"PRECIPITATION RADAR / OBSERVED",f"Composite generated {date:%d.%m.%Y %H:%M} UTC",f"Frame {index+1}/{len(frames)} | age {age} min","Scale: "+{5:"wide",6:"regional",7:"local"}[z]]
        if age>30:lines.append("OLD FRAME - not current conditions.")
        if image:
            raw,missing,coverage_missing=image
            lines+=["Crosshair: selected place.","Colored echoes: precipitation signal.","Gray: missing data / coverage; blank is not proof of dry weather."]
            if missing or coverage_missing:lines.append(f"Unavailable tiles: radar {missing}, coverage {coverage_missing}.")
        else:lines.append("No radar image available.")
        lines+=["","RainViewer / Natural Earth","https://www.rainviewer.com/","Not a forecast or severe weather warning.","Windy map:",windy_url(place)]
        keys={"p":"older","n":"newer","z":"zoom","m":"forecast",**(observatory_keys(writer) if image else {})}
        hint="p/n:time z:scale m:fcst"+(" i:preview" if image else "")+(" f/t/g:pic" if image and writer.picture_mode!="off" else "")
        result=await paginate(wrap_block_of_text(lines,width,writer.encoding),writer,reader,page_size,enter_label="back",state=state,extra_keys=keys,extra_hint=hint)
        if result=="forecast":
            if await show_model_map(writer,reader,place,width,page_size,z):return True
            continue
        if result in ("older","newer","zoom"):
            old=(index,z)
            if result=="older":index=min(len(frames)-1,index+1)
            elif result=="newer":index=max(0,index-1)
            else:z=RADAR_ZOOMS[(RADAR_ZOOMS.index(z)+1)%len(RADAR_ZOOMS)]
            if old!=(index,z):image=None;state={}
            continue
        if image and result=="preview":
            if await show_observatory_preview(writer,reader,image[0],width,page_size):return True
            continue
        if image and result in ("tiny","full","huge"):
            if writer.inline_pictures and writer.picture_mode=="companion" and writer.picture_codec in ("jpeg","webp","gif","pcx","mono","cga"):auto=result
            await observatory_send(writer,reader,image[0],width,result,deferred=state);continue
        return result is True

async def show_wind_map(writer,reader,place,width,page_size):
    from observatory import wind_field
    from weather_station import windy_url
    writer.finish_line();writer.write("Retrieving model wind field...\r\n");await writer.drain()
    result=await wind_field(place)
    if not result:
        writer.write("Wind field unavailable.\r\n");await writer.drain();return False
    raw,stamp,seen=result;state={}
    lines=[place.label,"WIND FIELD / MODEL ESTIMATES",stamp.replace("T"," ")+" UTC",f"{seen}/15 model sample locations. Arrows point toward the direction of flow. Values in km/h at 10 m above ground.","Open-Meteo / Natural Earth","Not measured winds or a navigation forecast.","Windy map:",windy_url(place)]
    while True:
        action=await paginate(wrap_block_of_text(lines,width,writer.encoding),writer,reader,page_size,enter_label="back",state=state,
            extra_keys=observatory_keys(writer),extra_hint="i:preview"+(" f/t/g:pic" if writer.picture_mode!="off" else ""))
        if action=="preview":
            if await show_observatory_preview(writer,reader,raw,width,page_size):return True
            continue
        if action in ("tiny","full","huge"):
            await observatory_send(writer,reader,raw,width,action,deferred=state);continue
        return action is True

async def show_wind(writer,reader,place,doc,width,page_size):
    from weather_station import wind_lines
    from observatory import wind_picture
    lines=wind_lines(place,doc);state={};raw=None
    while True:
        result=await paginate(wrap_block_of_text(lines,width,writer.encoding),writer,reader,page_size,enter_label="back",state=state,
            extra_keys={**observatory_keys(writer),"m":"map"},extra_hint="i:preview m:map"+(" f/t/g:pic" if writer.picture_mode!="off" else ""))
        if result=="map":
            if await show_wind_map(writer,reader,place,width,page_size):return True
            continue
        if result not in ("preview","tiny","full","huge"):return result is True
        if raw is None:raw=await asyncio.to_thread(wind_picture,place,doc)
        if not raw:
            writer.write("No hourly wind data available for a chart.\r\n");await writer.drain();continue
        if result=="preview":
            if await show_observatory_preview(writer,reader,raw,width,page_size):return True
        else:await observatory_send(writer,reader,raw,width,result,deferred=state)

async def show_weather(writer,reader,query,width,page_size,mode="weather"):
    from weather_station import places,forecast_document,forecast_lines
    if not query:
        writer.write("Location name (city, country): ");await writer.drain()
        query=(await read_line_custom(writer,reader)).strip()
    if not query:return False
    writer.write("Locating weather station...\r\n");await writer.drain()
    choices=await places(query)
    if not choices:
        writer.write("No matching place or geocoding unavailable.\r\n");await writer.drain();return False
    selected=0
    if len(choices)>1:
        selected=await select_option([x.label for x in choices],writer,reader,page_size,"Weather locations")
        if not isinstance(selected,int):return selected=="superquit"
    place=choices[selected]
    if mode=="radar":return await show_radar(writer,reader,place,width,page_size)
    if mode=="forecast":return await show_model_map(writer,reader,place,width,page_size)
    writer.write("Retrieving forecast...\r\n");await writer.drain()
    doc=await forecast_document(place)
    lines=forecast_lines(place,doc)
    if not lines:
        writer.write("Forecast unavailable.\r\n");await writer.drain();return False
    if mode=="wind":return await show_wind(writer,reader,place,doc,width,page_size)
    state={}
    while True:
        result=await paginate(wrap_block_of_text(lines,width,writer.encoding),writer,reader,page_size,enter_label="back",state=state,
            extra_keys={"i":"radar","u":"wind","m":"forecast"},extra_hint="i:radar u:wind m:map")
        if result=="radar":
            if await show_radar(writer,reader,place,width,page_size):return True
            continue
        if result=="forecast":
            if await show_model_map(writer,reader,place,width,page_size):return True
            continue
        if result=="wind":
            if await show_wind(writer,reader,place,doc,width,page_size):return True
            continue
        return result is True

async def show_comics(conf,writer,reader,query,width,page_size):
    from stations import comic_search,comic_key,COMIC_FEEDS
    term=comic_key(query)
    if not term:
        choices=[("xkcd archive / latest","xkcd")]+[(name+" / recent strips",k) for k,(name,_) in COMIC_FEEDS.items()]+[("xkcd / random comic","random"),("xkcd / enter comic number","number")]
        selected=await select_option([x[0] for x in choices],writer,reader,page_size,"Picture & comic archives")
        if not isinstance(selected,int):return selected=="superquit"
        term=choices[selected][1]
        if term=="number":
            writer.write("xkcd number: ");await writer.drain();term=(await read_line_custom(writer,reader)).strip()
            if not term.isdigit():return False
    if term not in ("xkcd","latest","random",*COMIC_FEEDS) and not (term.isdigit() and len(term)<=6):
        writer.write("Use :comics, :comics 123, :comics random or :comics qwantz.\r\n");await writer.drain();return False
    async def load(q):
        try:return await asyncio.wait_for(comic_search(q),10)
        except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,TypeError,KeyError):return []
    # SMBC entries are a native publisher feed. Keep the last selected
    # comic and allow moving among the fetched strip list.
    feed=term in COMIC_FEEDS;items=await load(term if feed else "" if term in ("xkcd","latest","random") else term)
    if not items:
        writer.write("Comic source unavailable.\r\n");await writer.drain();return False
    index=0
    if feed:
        selection=await select_sources(items,writer,reader,page_size,COMIC_FEEDS[term][0]+" / recent comics")
        if not isinstance(selection,int):return selection=="superquit"
        index=selection
    else:
        latest=items[0]
        if term=="random":
            maximum=int(latest.url.rstrip("/").rsplit("/",1)[1])
            items=await load(str(secrets.randbelow(maximum)+1)) or items
    state={}
    while True:
        source=items[index]
        lines=wrap_block_of_text([source.title,"",*source.text.splitlines()],width,writer.encoding)
        keys={"p":"previous","n":"next","i":"picture"}
        if not feed:keys["z"]="random"
        if writer.picture_mode!="off":keys.update({"f":"frame","t":"tiny","g":"huge"})
        action=await paginate(lines,writer,reader,page_size,enter_label="back",state=state,
            extra_keys=keys,extra_hint="p/n:comic i:pic"+(" z:random" if not feed else "")+(" f/t/g:send" if "f" in keys else ""))
        if action in ("picture","frame","tiny","huge"):
            if source.images:
                if await show_picture(writer,reader,source.images[0][1],width,page_size,send=action!="picture",tiny=action=="tiny",huge=action=="huge",label=source.title,detailed=True,deferred=state):return True
            continue
        if action not in ("previous","next","random"):return action is True
        state={}
        if feed:
            index=(index+(1 if action=="previous" else -1))%len(items);continue
        current=int(source.url.rstrip("/").rsplit("/",1)[1])
        if action=="random":
            most_recent=await load("")
            if not most_recent:continue
            maximum=int(most_recent[0].url.rstrip("/").rsplit("/",1)[1]);target=secrets.randbelow(maximum)+1
        else:target=current+(-1 if action=="previous" else 1)
        if target==404:target+=(-1 if action=="previous" else 1)
        if target<1:continue
        next_items=await load(str(target))
        if next_items:items=next_items;index=0
        else:
            writer.write("No comic at that number.\r\n");await writer.drain()

async def show_asmr(writer,reader,query,width,page_size):
    """Video stills and caption previews use the existing reader and picture channel."""
    from asmr_station import videos,video_card,CHANNEL_NAME
    writer.finish_line()
    writer.write("Tuning ASMR station...\r\n");await writer.drain()
    try:items=await asyncio.wait_for(videos(query),10)
    except (aiohttp.ClientError,asyncio.TimeoutError,ValueError):items=[]
    if not items:
        writer.write("No matching recent videos, or channel feed unavailable. Try :asmr.\r\n")
        await writer.drain();return False
    index=0
    cards={}
    while True:
        choice=await select_sources(items,writer,reader,page_size,
            CHANNEL_NAME,initial_index=index,action_keys=("f","t","g") if writer.picture_mode!="off" else ())
        if choice=="superquit":return True
        if not isinstance(choice,(int,tuple)):return False
        action,index=choice if isinstance(choice,tuple) else ("",choice)
        video=items[index]
        state={}
        if action and await show_picture(writer,reader,video.thumbnail,width,page_size,send=True,
                tiny=action=="t",huge=action=="g",label=video.title,deferred=state):return True
        while True:
            video=items[index]
            if video.ident not in cards:
                writer.finish_line()
                writer.write("Checking public captions...\r\n");await writer.drain()
                cards[video.ident]=await video_card(video)
            keys={"p":"previous","n":"next","i":"picture"}
            if writer.picture_mode!="off":keys.update({"f":"frame","t":"tiny","g":"huge"})
            result=await paginate(wrap_block_of_text(cards[video.ident],width,writer.encoding),
                writer,reader,page_size,enter_label="back",state=state,extra_keys=keys,
                extra_hint="p/n:video i:pic"+(" f/t/g:send" if "f" in keys else ""))
            if result in ("picture","frame","tiny","huge"):
                if await show_picture(writer,reader,video.thumbnail,width,page_size,
                    send=result!="picture",tiny=result=="tiny",huge=result=="huge",label=video.title,deferred=state):return True
                continue
            if result in ("previous","next"):
                index=(index+(-1 if result=="previous" else 1))%len(items);state={};continue
            if result is True:return True
            break

async def show_library(conf,writer,reader,query,width,page_size):
    selected=0
    while True:
        choice=await select_option([x[0] for x in LIBRARY_COLLECTIONS],writer,reader,page_size,"Library services",initial_index=selected)
        if not isinstance(choice,int):return choice=="superquit"
        selected=choice
        term=query
        query=""
        if not term:
            writer.write("Search "+LIBRARY_COLLECTIONS[choice][0]+": ");await writer.drain()
            term=(await read_line_custom(writer,reader)).strip()
        if not term:continue
        writer.write("Searching original collection...\r\n");await writer.drain()
        try:sources=await asyncio.wait_for(library_search(LIBRARY_COLLECTIONS[choice][1],term),30)
        except (aiohttp.ClientError,asyncio.TimeoutError,ValueError,KeyError):sources=[]
        if not sources:
            writer.write("No records returned. Try a different query or :web.\r\n");await writer.drain();continue
        index=0
        while True:
            index=await select_sources(sources,writer,reader,page_size,"Library records",initial_index=index)
            if not isinstance(index,int):
                if index=="superquit":return True
                break
            if await browse_source(conf,writer,reader,sources[index],width,page_size):return True

async def show_archive(conf,writer,reader,query,width,page_size):
    if not query:
        choice=await select_option(ARCHIVE_TOPICS+["Search all collections"],writer,reader,page_size,"Archive collections")
        if not isinstance(choice,int): return choice=="superquit"
        query=ARCHIVE_TOPICS[choice] if choice<len(ARCHIVE_TOPICS) else ""
        if not query:
            writer.write("Catalog query: "); await writer.drain(); query=(await read_line_custom(writer,reader)).strip()
    writer.write("Connecting to Kiwix archive catalog...\r\n"); await writer.drain()
    try: books=await catalog(query)
    except (aiohttp.ClientError,asyncio.TimeoutError,ValueError): books=[]
    if not books:
        writer.write("No text collections returned. Try another catalog query.\r\n"); await writer.drain(); return False
    selected=0
    while True:
        choice=await select_option([b[0]+" ("+b[3]+")" for b in books],writer,reader,page_size,"Kiwix collections",initial_index=selected)
        if not isinstance(choice,int): return choice=="superquit"
        selected=choice;title,book,description,date=books[choice]
        writer.write(title+"\r\n"+description+"\r\nSearch inside collection (Enter for catalog info): "); await writer.drain()
        term=(await read_line_custom(writer,reader)).strip()
        if not term:
            if await paginate(wrap_block_of_text([title,description,"Snapshot: "+date,"https://browse.library.kiwix.org/content/"+book],width),writer,reader,page_size,enter_label="back") is True: return True
            continue
        try: sources=await archive_search(book,term)
        except (aiohttp.ClientError,asyncio.TimeoutError,ValueError): sources=[]
        if not sources:
            await paginate(wrap_block_of_text(["Archive content not available through the public text endpoint.","Kiwix may require interactive access confirmation. The catalog is still available.","Try :web, :science, or :learn for current sources."],width),writer,reader,page_size,enter_label="back")
            continue
        chosen=0
        while True:
            chosen=await select_sources(sources,writer,reader,page_size,"Archive records",initial_index=chosen)
            if not isinstance(chosen,int):
                if chosen=="superquit":return True
                break
            source=sources[chosen]
            if source.snippet_only:
                if await browse_web(conf,writer,reader,source.url,width,page_size): return True
            elif await browse_source(conf,writer,reader,source,width,page_size): return True

async def show_picture(writer,reader,url,width,page_size,send=False,tiny=False,label="",section="",huge=False,detailed=False,deferred=None):
    writer.finish_line()
    mode=writer.picture_mode
    if send and mode=="off":
        writer.write("Image transfer off. Use :pictures companion or :pictures capture first.\r\n")
        await writer.drain();return False
    writer.write("Receiving reduced picture...\r\n"); await writer.drain()
    codec=writer.picture_codec
    hd=writer.hd_pictures and codec in ("jpeg","webp")
    jpeg=await picture(url,tiny=tiny,**({"web_hd":True} if hd else {}),**({"codec":codec} if codec!="jpeg" else {}),**({"huge":True} if huge else {}),**({"detailed":True} if detailed else {}))
    if not jpeg:
        message=["Picture unavailable.", "The source may have refused the file, the decoder may be busy, or the image exceeds its size limit.", "Enter or q to try another page."]
        return await paginate(wrap_block_of_text(message,width,writer.encoding),writer,reader,page_size,enter_label="back") is True
    if not send:
        header=wrap_block_of_text(["PICTURE / MONO PREVIEW",*(["Section: "+section] if section else []),*([label] if label else [])],width,writer.encoding)
        note=wrap_block_of_text(["Transfer off. Enable :pictures companion at Wiki prompt." if mode=="off" else "Transfer: "+mode+" (f normal, t tiny, g huge)."],width)
        lines=header+[""]+preview_lines(jpeg,width,max(3,page_size-len(header)-len(note)-2))+[""]+note
        keys={"f":"frame","t":"tiny","g":"huge"} if mode!="off" else {}
        result=await paginate(lines,writer,reader,page_size,enter_label="back",extra_keys=keys,extra_hint="f:send t:tiny g:huge" if keys else "")
        if result not in ("frame","tiny","huge"):return result is True
        if result=="huge":
            jpeg=await picture(url,codec=codec,huge=True,**({"web_hd":True} if hd else {}))
            if not jpeg:
                writer.write("Huge picture unavailable.\r\n");await writer.drain();return False
        if result=="tiny":
            from media_station import tiny_picture
            jpeg=await tiny_picture(jpeg,**({"codec":codec} if codec!="jpeg" else {}))
            if not jpeg:
                writer.write("Tiny picture unavailable.\r\n");await writer.drain();return False
    if codec=="robot36":
        codec="robot24" if tiny or (not send and result=="tiny") else "robot72" if huge or (not send and result=="huge") else "robot36"
    size="tiny" if tiny or (not send and result=="tiny") else "huge" if huge or (not send and result=="huge") else "full"
    return await send_picture_frame(writer,reader,jpeg,width,codec,size=size,deferred=deferred)


async def send_pending_picture(writer,reader,state):
    """Emit the picture after the current page body, before its navigation footer."""
    pending=state.pop("_picture",None)
    if pending:
        raster,width,codec,size=pending
        await send_picture_frame(writer,reader,raster,width,codec,size=size,inline=True)


async def send_picture_frame(writer,reader,jpeg,width,codec,size="full",deferred=None,inline=False):
    mode=writer.picture_mode
    if codec in ("sixel","rle"):
        # Explicit opt-in; send only our generated, bounded DCS, never
        # escape sequences obtained from a remote webpage.
        if mode!="companion":return False
        from sixel_codec import sixel_payload,rle_payload
        try:payload=await asyncio.to_thread(sixel_payload if codec=="sixel" else rle_payload,jpeg,size)
        except (ValueError,OSError,KeyError):
            writer.write("Terminal graphics conversion failed.\r\n");await writer.drain();return False
        writer.finish_line()
        writer.write(f"Picture / {codec.upper()}. In mTCP, press a key after receipt to return to text.\r\n")
        writer.control(payload)
        await writer.drain()
        return False
    if deferred is not None and writer.inline_pictures and mode=="companion":
        deferred["_picture"]=(jpeg,width,codec,size)
        return False
    writer.finish_line()
    if codec=="cga":
        from cga_codec import cga_payload
        try:jpeg=await asyncio.to_thread(cga_payload,jpeg,size)
        except (ValueError,OSError):
            writer.write("CGA conversion failed.\r\n");await writer.drain();return False
    if codec=="mono":
        from retro_mono import mono_payload
        try:jpeg=await asyncio.to_thread(mono_payload,jpeg,size)
        except (ValueError,OSError):
            writer.write("Monochrome conversion failed.\r\n");await writer.drain();return False
    if inline:
        # The browser's FrameFilter strips the entire printable frame.
        # No diagnostic text or extra CRLF may disrupt the visible article.
        # The footer itself follows with its normal CRLF after the END tag.
        writer.control("\r\n".join(frame_lines(jpeg,min(64,width),codec)))
        await writer.drain()
        return False
    writer.write(f"Picture frame: {len(jpeg)} {codec.upper()} bytes.\r\n")
    for line in frame_lines(jpeg,min(64,width),codec):
        writer.write(line+"\r\n"); await writer.drain()
    if mode=="companion":
        # No Enter round trip: the proxy consumes the frame and the reader
        # restores the original page immediately.
        writer.write("Frame sent to companion.\r\n");await writer.drain()
    else:
        writer.write("Frame complete. Enter:back ");await writer.drain()
        await read_line_custom(writer,reader)
    return False

async def show_brief(conf,writer,reader,width,page_size):
    entries=[("AI / AGI research",":news artificial general intelligence"),("AI impact / Singularity Index",":index"),("Frontier science",":feed https://www.sciencedaily.com/rss/top/science.xml"),("AI preprints",":feed https://rss.arxiv.org/rss/cs.AI"),("Space dispatch",":feed https://www.nasa.gov/news-release/feed/"),("Mathematics and physics",":feed https://www.quantamagazine.org/feed/"),("Hacker News",":hn"),("Market wire",None)]
    selected=0
    while True:
        selected=await select_option([x[0] for x in entries],writer,reader,page_size,"Research dispatch",initial_index=selected)
        if not isinstance(selected,int):return selected=="superquit"
        query=entries[selected][1]
        if query:
            if await browse_web(conf,writer,reader,query,width,page_size): return True
        elif await show_market(writer,reader,"",width,page_size): return True

MORE_HELP={
    "web":"Search websites or enter a URL. Enter opens links, p/n changes search result, i lists pictures, a asks about the document. :wiby searches small/retro sites; :news searches dispatches.",
    "reader":"h/l previous/next page; j/k select; Enter opens; q back, w exit, r redraw. Prefix h/j/k/l with a count: 4j moves four entries, 3l moves three pages. In -line mode jjjj then Enter is the same as 4j then Enter; the next Enter opens. Number + Enter selects an item or page directly. Arrow keys work where supported. On terminals without cursor addressing, quick consecutive movement presses are grouped into one repaint.",
    "ai":":ai question opens the assistant. In a reader press a for context. Enter asks follow-ups, b transcript, s sources, q back, w exit. During generation c cancels. Say research in depth to request additional source tools.",
    "market":"Examples: :market BTC in EUR; :market BTC vs gold; :market NVDA. ASCII marks are actual provider bars: hourly on 7/14/28-day charts, daily over six months. Several bars may occupy one cell. Single stocks use trading time (observed bars only). A comparison starts in the first common time bucket, shows each asset's observed quoted-currency change and leaves gaps during missing sessions. d latest session, v seven days, b fourteen, m twenty-eight, s six months. The original 7/2/4/6 shortcuts also work followed by Enter. f/t/g sends a chart; o shows raw provider timestamped values.",
    "weather":"Use :weather city, country for the seven-day Open-Meteo forecast. i opens observed radar; u opens hourly wind/gusts/rain. :radar city is direct; p/n moves through past observations; z changes scale; m opens hourly cloud/precipitation forecasts with wind arrows. :forecast city opens these maps directly; p/n steps through 24 hours, u toggles wind, z changes scale. :wind or :windy city opens model wind data and a Windy map link; m opens the regional model wind field. i previews graphics, f/t/g sends images. :solar lists actual NASA/NOAA solar images (i), and :aurora provides space-weather data. No arrow keys required.",
    "index":"Use :index to browse Singularity Index. :index trends, hockey, flat, current, tokens or all opens the publisher CSV exports. :index <indicator> searches reviewed indicators. Data is reported as published; correlations do not prove causation.",
    "science":"Use :science topic, :pubmed topic, :arxiv topic, :paper PMID/PMCID/arXiv ID. :doi or :oa DOI searches open copies; :oa title searches open-access indexes; :pdf public URL extracts text, i lists pages.",
    "archive":"Use :archive search for Internet Archive books or :archive URL for Wayback snapshots. :library searches original research collections; :kiwix lists offline archives. :learn topic opens a research syllabus.",
    "hn":"Use :hn for the Hacker News front page; :hn new, :hn ask, :hn show, :hn best, :hn jobs, or :hn search topic. Enter opens the linked article; c opens the actual HN discussion. Enter in a thread opens links and comment subthreads. HN text is reader comments, not verified reporting.",
    "feeds":"Use :feeds to choose an index; :feed URL opens RSS, Atom, JSON Feed, or an advertised publisher feed. :brief opens dispatches;  :wire opens network and research dispatches; :outages, :incidents, :disasters, :solar, :aurora. Excerpts do not imply access to entire articles.",
    "pictures":"At login select none, companion or capture with webp/jpeg/gif/pcx/robot36/cga, or sixel/rle for native mTCP/compatible terminals. :pictures changes channel. i lists illustrations; f full (Robot36), t tiny (Robot24), g huge (Robot72). In the web demo the audio occupies the line until scan completion. Sixel and RLE are native terminal graphics; other codecs use framed raster data. Use a companion for audio. WebP supports compact lossless charts and photographic compression.",
    "board":"Read :board, :board global, :board EU, :board DE, or :board DE:rhine-ruhr. Neighbouring cities share an area board; country/region/global aggregate smaller boards. Posting reveals the area, not your IP. Posts are public. Only suspicious spam is sent to the AI classifier. No private information. :exchange is the classified exchange board; offer, seek, propose a public meeting venue. Optional JPEG attachments are reduced locally. Escape, Ctrl-C or :cancel discards any draft; publication requires final y confirmation.",
    "console":"Enter a Wikipedia topic; :find searches titles, :wiki switches back, :home menu. Up/Down history, Tab completion on supported terminals. :history or :again on plain terminals. :term reconfigure, :quit disconnect.",
    "donate":"Inside the HTTPS browser terminal, :donate opens private local key entry, :donate remove removes a contribution, :donate status checks availability. Help keep AI research available by contributing unused free requests. OpenRouter offers 50/day, or 1000/day after buying $10 in credits once (account-wide; limits may change). Only dedicated zero-credit inference keys are accepted. Raw Telnet must never carry credentials.",
    "packet":"Use :packet for 40x16 ASCII line-mode with graphics disabled, or :packet 60x20. Number + Enter selects; q/w + Enter exits, h/l + Enter changes page. 4j or jjjj + Enter moves four entries with one redraw; 3l + Enter advances three pages. Use :term to restore normal settings. An AX.25/TNC gateway or TCP relay is required; the NIC does not transmit RF.",
    "asmr":"Use :asmr for Rapunzel ASMR recent videos, or :asmr followed by a title fragment. Enter checks public captions; i previews the thumbnail, f/t/g transmits, p/n changes video. When captions are inaccessible the source's timestamped chapter notes are shown if available, not invented dialogue.",
    "comics":"Use :comics to choose xkcd, SMBC, Qwantz/Dinosaur Comics, CommitStrip, Extra Ordinary or Bug Martini. :comics 123 jumps to an xkcd comic, p/n previous/next, z random, i preview, f/t/g transmit. :guestbook opens the older guestbook."
}

async def show_morehelp(writer,reader,query,width,page_size):
    key=query.lower().lstrip(":")
    if key=="memes":key="comics"
    if key in ("radar","forecast","wind","windy","solar","aurora"):key="weather"
    if key in MORE_HELP:
        return await paginate(wrap_block_of_text([key.upper(),MORE_HELP[key]],width),writer,reader,page_size,enter_label="back")
    selected=0
    while True:
        names=list(MORE_HELP)
        selected=await select_option(names,writer,reader,page_size,"Command manual",initial_index=selected)
        if not isinstance(selected,int):return selected=="superquit"
        if await paginate(wrap_block_of_text([names[selected].upper(),MORE_HELP[names[selected]]],width),writer,reader,page_size,enter_label="back") is True:return True

async def show_learn(conf,writer,reader,topic,width,page_size):
    entries=[("Overview / reference",None),("Textbooks and tutorials",":library"),("Research papers",":science "+topic),("Preprints",":arxiv "+topic),("Web resources",topic+" tutorial"),("Latest developments",":news "+topic)]
    if topic.casefold() in ("agi","artificial general intelligence","asi","artificial superintelligence"):
        entries=[("Concepts: artificial general intelligence",None),("METR: evaluations and research",":feed https://metr.org/feed.xml"),("LifeArchitect: ASI indicators","https://lifearchitect.ai/asi/"),("Singularity Index: AI impact indicators",":index"),("Research: AI capability evaluations",":arxiv language model capability evaluation"),("AI safety research",":science AI safety evaluations"),("Latest reported developments",":news artificial general intelligence"),("Textbooks and tutorials",":library")]
    selected=0
    while True:
        selected=await select_option([x[0] for x in entries],writer,reader,page_size,"Study / "+topic,initial_index=selected)
        if not isinstance(selected,int):return selected=="superquit"
        query=entries[selected][1]
        if query is None:
            if await top_level_wiki_search(conf,writer,reader,"Artificial general intelligence" if topic.casefold()=="agi" else topic,width,page_size):return True
        elif query==":library":
            if await show_library(conf,writer,reader,topic,width,page_size):return True
        elif await browse_web(conf,writer,reader,query,width,page_size):return True

async def show_situation(conf,writer,reader,width,page_size):
    entries=[("Space sciences / NOAA bulletin",":spacealerts"),("Earthquakes / USGS latest",":feed https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/4.5_day.atom"),("Internet disruptions / Radar or IODA",":outages"),("AI capability research / METR",":feed https://metr.org/feed.xml"),("AI development indicators / LifeArchitect","https://lifearchitect.ai/asi/"),("Technology dispatch / HN",":feed https://news.ycombinator.com/rss"),("Radio and communications reference","amateur radio digital modes"),("Disaster updates / ReliefWeb or GDACS",":disasters"),("Cloudflare service incidents",":incidents"),("AuroraWatch UK",":aurora"),("Solar X-rays and Kp / NOAA",":solar")]
    selected=0
    while True:
        selected=await select_option([e[0] for e in entries],writer,reader,page_size,"Network wire / current sources",initial_index=selected)
        if not isinstance(selected,int):return selected=="superquit"
        if await browse_web(conf,writer,reader,entries[selected][1],width,page_size):return True

async def show_board(conf,writer,reader,query,width,page_size,exchange=False):
    key=board.board_key(query) if query else None
    if query and not key:
        writer.write("Use :board global, :board EU, :board US, or :board DE:rhine-ruhr.\r\n");await writer.drain();return False
    if not key:
        hint=getattr(writer,"board_hint","")
        if not hint:
            peer=writer.get_extra_info("peername")
            loc=await asyncio.to_thread(board.geo_hint,peer[0]) if peer else None
            if loc:hint=loc[0]+(":"+loc[1] if loc[1] else "")
        choices=[("Global (all messages)","global")]
        if hint:
            country=hint.split(":")[0].upper()
            for reg,countries in board.REGIONS.items():
                if country in countries:choices.append((reg+" (regional aggregate)","region:"+reg))
            choices.append((country+" (country aggregate)","country:"+country))
            if ":" in hint:choices.append(("Suggested area board: "+hint,"local:"+hint))
        choices.extend([("EU aggregate","region:EU"),("North America aggregate","region:NORTH-AMERICA"),("Choose country / area board",None)])
        selected=await select_option([x[0] for x in choices],writer,reader,page_size,"Bulletin network"+(" / Geo by DB-IP" if hint else ""))
        if not isinstance(selected,int):return selected=="superquit"
        key=choices[selected][1]
        if not key:
            writer.write("Country code or country:area (e.g. DE:rhine-ruhr): ");await writer.drain()
            key=board.board_key(await read_line_custom(writer,reader))
            if not key:return False
    if exchange:key="exchange:"+key
    async def write_post(parent=None):
        now=asyncio.get_running_loop().time()
        if now-getattr(writer,"board_last_submit",-1000)<45:
            writer.write("Please wait before another submission.\r\n");await writer.drain();return
        writer.write("Board: "+key+"\r\nEsc / Ctrl-C / :cancel to discard draft.\r\nTitle (empty cancels): ");await writer.drain()
        title=(await read_line_custom(writer,reader,cancellable=True)).strip()
        if not title:raise DraftCancelled()
        if exchange:
            fields=[]
            for prompt in ("Offering","Seeking in exchange","Proposed public meeting area or venue (no private address)","Details"):
                writer.write(prompt+": ");await writer.drain()
                value=(await read_line_custom(writer,reader,cancellable=True)).strip()
                if not value and prompt!="Details":raise DraftCancelled()
                fields.append(prompt+": "+value)
            body=" | ".join(fields)
            # Inspect the offered/wanted items, not innocent explanatory
            # text such as "no weapons" in the meeting instructions.
            if any(re.search(r"\b(?:firearms?|ammunition|explosives?|stolen goods|controlled substances?)\b",field,re.I) for field in fields[:2]):
                writer.write("Only lawful ordinary goods may be exchanged.\r\n");await writer.drain();return
        else:
            writer.write("Message (one line; empty cancels): ");await writer.drain()
            body=(await read_line_custom(writer,reader,cancellable=True)).strip()
            if not body:raise DraftCancelled()
        # No model call or public write until the draft has been confirmed.
        writer.write("Attach a picture? (y/N; base64 JPEG, max 12 KB): ");await writer.drain()
        answer=(await read_line_custom(writer,reader,cancellable=True)).strip().lower()
        jpeg=None
        if answer=="y":
            import base64,binascii
            from media_station import uploaded_picture
            writer.write("Paste base64 lines (64-128 characters), then blank line.\r\n");await writer.drain()
            chunks=[];total=0;bad=False
            for _ in range(260):
                part=(await read_line_custom(writer,reader,echo=False,cancellable=True)).strip()
                if not part:break
                total+=len(part)
                if total>16000 or not re.fullmatch(r"[A-Za-z0-9+/=]+",part):
                    bad=True
                if not bad:chunks.append(part)
            else:bad=True
            writer.write("Upload complete.\r\n");await writer.drain()
            if bad:chunks=[]
            try:
                raw=base64.b64decode("".join(chunks),validate=True)
                if raw.startswith(b"\xff\xd8") and raw.endswith(b"\xff\xd9"):
                    jpeg=await uploaded_picture(raw)
            except (ValueError,binascii.Error):pass
            if not jpeg:
                writer.write("Invalid or oversized image; draft has no picture.\r\n");await writer.drain()
        for line in wrap_block_of_text(["DRAFT / "+title,body,"Picture: "+("attached" if jpeg else "none")],width,writer.encoding):
            writer.write(line+"\r\n")
        writer.write("Publish this draft? (y/N): ");await writer.drain()
        if (await read_line_custom(writer,reader,cancellable=True)).strip().lower() not in ("y","yes"):
            raise DraftCancelled()
        writer.board_last_submit=asyncio.get_running_loop().time()
        writer.write("Checking submission...\r\n");await writer.drain()
        verdict=await board.moderate(conf["RESEARCH"].config,title,body,exchange=exchange)
        if verdict in ("accept","unavailable"):
            if verdict=="unavailable":
                writer.write("AI unavailable; basic spam checks passed.\r\n");await writer.drain()
            ok=await asyncio.to_thread(board.post,key,title,body,parent,jpeg)
            message=("Published with picture." if jpeg else "Published.") if ok else "Duplicate, board full or posting limit reached."
        elif verdict=="tone":message=board.RULE
        else:message="Moderation unavailable. Nothing published. Please try later."
        writer.write(message+"\r\n");await writer.drain()
    while True:
        try:posts=await asyncio.to_thread(board.list_posts,key)
        except sqlite3.Error:
            writer.write("Board unavailable.\r\n");await writer.drain();return False
        options=["Compose announcement"]+[f"#{x[0]} [{x[1]}] {x[3]}" for x in posts]
        selected=await select_option(options,writer,reader,page_size,"Board / "+key)
        if not isinstance(selected,int):return selected=="superquit"
        if selected==0:
            try:await write_post()
            except DraftCancelled:writer.finish_line();writer.write("Draft discarded.\r\n");await writer.drain()
            except sqlite3.Error:writer.write("Board unavailable.\r\n");await writer.drain()
            continue
        row=posts[selected-1]
        status=await asyncio.to_thread(board.attachment_status,row[0])
        lines=board.format_post(row)+(["Image: awaiting review"] if status=="pending" else ["Image: available"] if status=="approved" else [])
        keys={"p":"reply"}
        if status=="approved":keys["i"]="image"
        action=await paginate(wrap_block_of_text(lines,width,writer.encoding),writer,reader,page_size,enter_label="back",extra_keys=keys,extra_hint="p:reply"+(" i:image" if "i" in keys else ""))
        if action=="image":
            jpeg=await asyncio.to_thread(board.get_image,row[0])
            if jpeg:
                k=await paginate(preview_lines(jpeg,width,max(3,page_size-3)),writer,reader,page_size,enter_label="back",extra_keys={"f":"full","t":"tiny","g":"huge"} if writer.picture_mode!="off" else {},extra_hint="f/t/g:send" if writer.picture_mode!="off" else "")
                if k is True:return True
                if k in ("full","tiny","huge"):
                    from media_station import uploaded_picture
                    codec=writer.picture_codec
                    if codec=="robot36":codec={"full":"robot36","tiny":"robot24","huge":"robot72"}[k]
                    raster=await uploaded_picture(jpeg,codec,k)
                    if raster:await send_picture_frame(writer,reader,raster,width,codec,size=k)
            continue
        if action is True:return True
        if action=="reply":
            try:await write_post(row[0])
            except DraftCancelled:writer.finish_line();writer.write("Draft discarded.\r\n");await writer.drain()
            except sqlite3.Error:writer.write("Board unavailable.\r\n");await writer.drain()

async def run_shell(reader, writer):
    global CONF
    # Limit incomplete negotiations, not authenticated idle sessions. Five
    # minutes is generous even for a 300-baud terminal and a manual login.
    enc, article_width, page_size = await asyncio.wait_for(configure_terminal(writer, reader, CONF),300)
    if not writer or writer.is_closing():
        return

    if not CONF["CAPTCHA_DISABLED"]:
        if not await access_check(writer,reader): return

    shell_mode = "wiki"
    history=History()
    await show_home(writer)

    try:
        while True:
            prompt = "Wiki> " if shell_mode == "wiki" else "AI> " if shell_mode == "ai" else "Guestbook> "
            if not writer or writer.is_closing():
                return
            try:
                writer.finish_line()
                writer.write(prompt)
                await writer.drain()
            except (BrokenPipeError, ConnectionError):
                return
            line = await read_command_line(writer,reader,prompt,history,read_line_custom)
            if line is None:
                return
            cmd = line.strip()
            if cmd == "":
                await show_home(writer)
                continue
            if shell_mode=="wiki" and stray_navigation(cmd):
                writer.write("Already at Wiki>. Type a topic or :help.\r\n")
                await writer.drain()
                continue
            if cmd.lower() in (":history",":again"):
                if not history.entries:
                    writer.write("History is empty.\r\n")
                    await writer.drain()
                    continue
                if cmd.lower()==":again":
                    cmd=history.entries[-1]
                else:
                    entries=list(reversed(history.entries))
                    selected=await select_option(entries,writer,reader,page_size,"Command history")
                    if not isinstance(selected,int):
                        continue
                    cmd=entries[selected]
                writer.write("Running: "+cmd+"\r\n")
                await writer.drain()
            # Never forward a mistakenly pasted credential to Wikipedia or
            # model retrieval, nor retain it in session history.
            if re.search(r"sk-or-v1-[0-9a-f]{24,}",cmd,re.I):
                writer.write("Do not paste credentials over Telnet. Use https://telnet.wiki.gd/ to donate a dedicated key.\r\n")
                await writer.drain();continue
            history.add(cmd)
            if cmd.startswith(":"):
                parts = cmd.split()
                c = parts[0].lower()
                if c == ":quit":
                    try:
                        writer.write("Goodbye!\r\n")
                        await writer.drain()
                    except (BrokenPipeError, ConnectionError):
                        pass
                    break
                elif c == ":donate":
                    from donations import get_vault
                    vault=get_vault()
                    sub=cmd.partition(" ")[2].strip().lower()
                    if sub not in ("","remove","status"):
                        writer.write("Use :donate, :donate remove or :donate status.\r\n");await writer.drain();continue
                    note="Keep AI research available: contribute unused free OpenRouter requests. 50/day, or 1000/day after buying $10 in credits once (account-wide). Open https://telnet.wiki.gd/ and type :donate in its HTTPS terminal. Never paste a key into raw Telnet."
                    if vault:
                        try:
                            info=vault.status();note+="\r\nAvailable contributions: "+str(info["available_keys"])+"; verified local free-request balance: "+str(info["remaining"])+"."
                        except (OSError,ValueError,sqlite3.Error):pass
                    else:note="Contribution service is currently unavailable.\r\n"+note
                    writer.write(note+"\r\n")
                    # An application-only OSC control carries no credentials.
                    # Terminal.write strips ESC/BEL from all retrieved content.
                    # The HTTPS web client alone consumes this marker locally.
                    if vault and writer.profile in ("ansi","ansi-redraw") and sub!="status":
                        writer.control("\x1b]NIC-DONATE:"+("REMOVE" if sub=="remove" else "ADD")+"\x07")
                    await writer.drain()
                elif c == ":ai":
                    if not CONF["AI_ACTIVATED"]:
                        writer.write("[Research assistant not available]\r\n")
                        await writer.drain()
                    else:
                        await show_ai_conversation_overlay(CONF,writer,reader,"",0,"terminal",article_width,page_size,is_top_level=True,initial_question=cmd.partition(" ")[2].strip() or None)
                        shell_mode="wiki"
                elif c in (":market",":quotes",":maket"):
                    await show_market(writer,reader,cmd.partition(" ")[2].strip(),article_width,page_size)
                elif c in (":weather",":radar",":forecast",":wind",":windy"):
                    await show_weather(writer,reader,cmd.partition(" ")[2].strip(),article_width,page_size,mode={"weather":"weather","radar":"radar","forecast":"forecast","wind":"wind","windy":"wind"}[c[1:]])
                elif c==":random":
                    await top_level_wiki_search(CONF,writer,reader,"",article_width,page_size,random_article=True)
                elif c==":library":
                    await show_library(CONF,writer,reader,cmd.partition(" ")[2].strip(),article_width,page_size)
                elif c==":kiwix":
                    await show_archive(CONF,writer,reader,cmd.partition(" ")[2].strip(),article_width,page_size)
                elif c==":pictures":
                    choice=picture_choice(cmd.partition(" ")[2])
                    if choice:
                        writer.picture_mode,writer.picture_codec=choice
                        writer.write(picture_status(writer)+"\r\n")
                    else:
                        writer.write(picture_status(writer)+"\r\nUsage: :pictures off | companion [webp|jpeg|gif|pcx|robot36|cga|sixel|rle] | capture [format]\r\n")
                    await writer.drain()
                elif c in (":image",":frame",":tinyframe",":hugeframe"):
                    url=cmd.partition(" ")[2].strip()
                    if not url:
                        writer.write("Public JPEG/PNG/GIF/WebP URL: "); await writer.drain()
                        url=(await read_line_custom(writer,reader)).strip()
                    if url: await show_picture(writer,reader,url,article_width,page_size,send=c in (":frame",":tinyframe",":hugeframe"),tiny=c==":tinyframe",huge=c==":hugeframe")
                elif c in (":aurora",":solar",":spacealerts",":incidents",":outages",":disasters"):
                    await browse_web(CONF,writer,reader,c,article_width,page_size)
                elif c in (":index",":singularity"):
                    await browse_web(CONF,writer,reader,cmd,article_width,page_size)
                elif c==":brief":
                    await show_brief(CONF,writer,reader,article_width,page_size)
                elif c in (":situation",":wire"):
                    await show_situation(CONF,writer,reader,article_width,page_size)
                elif c in (":board",":exchange"):
                    await show_board(CONF,writer,reader,cmd.partition(" ")[2].strip(),article_width,page_size,exchange=c==":exchange")
                elif c==":boardloc":
                    # Browser bridge supplies only a coarse optional preference, never an IP.
                    loc=cmd.partition(" ")[2].strip()
                    if board.board_key(loc):writer.board_hint=loc
                elif c==":asmr":
                    await show_asmr(writer,reader,cmd.partition(" ")[2].strip(),article_width,page_size)
                elif c in (":comics",":memes"):
                    await show_comics(CONF,writer,reader,cmd.partition(" ")[2].strip(),article_width,page_size)
                elif c in (":archive",":wiby"):
                    term=cmd.partition(" ")[2].strip()
                    if not term:
                        writer.write(("Archive query or website URL" if c==":archive" else "Small-web query")+": ");await writer.drain()
                        term=(await read_line_custom(writer,reader)).strip()
                    if term:await browse_web(CONF,writer,reader,c+(" "+term if term else ""),article_width,page_size)
                elif c in (":web",":news",":pubmed",":science",":papers",":arxiv",":paper",":feed",":pdf",":doi",":oa"):
                    query = cmd.partition(" ")[2].strip()
                    mode, term = route_query(query) if c==":web" else (None,query)
                    if not query or (mode in ("pubmed","arxiv") and not term):
                        request={"pubmed":"PubMed literature query", "arxiv":"arXiv query"}.get(mode,
                            {":web":"Web search or URL",":news":"News topic",":pubmed":"PubMed literature query",":science":"Science literature query",":papers":"Science literature query",":arxiv":"arXiv query",":paper":"PMID, PMCID or arXiv ID",":feed":"RSS/Atom URL",":pdf":"Public PDF URL",":doi":"DOI",":oa":"DOI or research paper title"}[c])
                        writer.write(request+": ")
                        await writer.drain()
                        entered=(await read_line_custom(writer, reader)).strip()
                        query=(mode+" "+entered) if mode in ("pubmed","arxiv") else entered
                    if query:
                        full=query if c==":web" else c+" "+query
                        history.add(":web "+query if c==":web" else full)
                        await browse_web(CONF,writer,reader,full,article_width,page_size)
                elif c==":hn":
                    await browse_web(CONF,writer,reader,cmd,article_width,page_size)
                elif c==":feeds":
                    chosen=0
                    while True:
                        chosen=await select_option([label for label,_ in FEEDS],writer,reader,page_size,"Science and news feeds",initial_index=chosen)
                        if not isinstance(chosen,int):
                            break
                        if await browse_web(CONF,writer,reader,":hn" if FEEDS[chosen][0]=="Hacker News" else FEEDS[chosen][1] if FEEDS[chosen][1].endswith("/asi/") else ":feed "+FEEDS[chosen][1],article_width,page_size):
                            break
                elif c==":learn":
                    query=cmd.partition(" ")[2].strip()
                    if not query:
                        chosen=await select_option(LEARN_TOPICS,writer,reader,page_size,"Learn")
                        if isinstance(chosen,int):
                            query=LEARN_TOPICS[chosen]
                    if query:
                        await show_learn(CONF,writer,reader,query,article_width,page_size)
                elif c==":home":
                    await show_home(writer)
                elif c == ":find":
                    query = cmd.partition(" ")[2].strip()
                    if query:
                        await top_level_wiki_search(CONF, writer, reader, query, article_width, page_size, choose_result=True)
                    else:
                        writer.write("Usage: :find <Wikipedia query>\r\n")
                        await writer.drain()
                elif c==":packet":
                    spec=cmd.partition(" ")[2].strip()
                    if spec and not re.fullmatch(r"(?:[4-8]\d)x(?:1[2-9]|2[0-4])",spec):
                        writer.write("Use :packet or :packet 40x16 (40-89 cols, 12-24 rows). :term restores normal settings.\r\n");await writer.drain();continue
                    cols,rows=map(int,(spec or "40x16").split("x"))
                    writer.cols,writer.rows=cols,rows
                    writer.profile="dumb";writer.line_mode=reader.line_mode=True
                    writer.encoding=enc="ascii";reader.set_encoding("ascii")
                    writer.picture_mode="off"
                    article_width,page_size=writer.width,writer.body_rows
                    writer.write("PACKET / ASCII line mode; graphics off.\r\nNumber + Enter opens; 4j or jjjj + Enter jumps 4. q + Enter backs out.\r\n:term restores normal settings.\r\n")
                    await writer.drain()
                elif c == ":term":
                    enc, article_width, page_size = await configure_terminal(writer, reader, CONF)
                elif c == ":wiki":
                    shell_mode = "wiki"
                    try:
                        writer.write("[Switched to Wiki mode]\r\n")
                        await writer.drain()
                    except (BrokenPipeError, ConnectionError):
                        return
                elif c == ":guestbook":
                    if await show_guestbook(writer, reader, article_width, page_size):
                        continue
                    shell_mode = "wiki"
                elif c == ":help":
                    writer.finish_line()
                    for line in wrap_block_of_text(HOME_LINES+["",":pictures companion [webp|jpeg|gif|pcx|robot36|cga|sixel|rle]; off disables frames.",":morehelp pictures for graphics instructions.", "No arrows: h/l page, j/k select; 4j or 3l jumps with one redraw. Enter open, q back, w exit. Use :history or :again."],article_width):
                        writer.write(line+"\r\n")
                    await writer.drain()
                elif c==":morehelp":
                    await show_morehelp(writer,reader,cmd.partition(" ")[2].strip(),article_width,page_size)
                else:
                    try:
                        writer.write("[Unknown command]\r\n")
                        await writer.drain()
                    except (BrokenPipeError, ConnectionError):
                        return
                continue
            if shell_mode == "wiki":
                await top_level_wiki_search(CONF, writer, reader, cmd, article_width, page_size)
            elif shell_mode == "ai" and CONF["AI_ACTIVATED"]:
                user_id = "top-level-ai-user"
                if await show_ai_conversation_overlay(CONF, writer, reader, "", 0, user_id, article_width, page_size, is_top_level=True, initial_question=cmd, previous_mode=shell_mode):
                    shell_mode = "wiki"
                    continue
    finally:
        writer.close()

# --------------------- ADMISSION CONTROL ---------------------

class BoundedTelnetServer(telnetlib3.TelnetServer):
    """Bound TCP sessions before negotiation, including stalled clients."""
    active = set()
    per_ip = Counter()
    MAX_SESSIONS = 32
    MAX_PER_IP = 8
    INPUT_BURST = 65536
    INPUT_RATE = 8192

    def connection_made(self, transport):
        self.admitted = False
        peer = transport.get_extra_info("peername")
        try:
            address = ipaddress.ip_address(peer[0])
            if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
                address = address.ipv4_mapped
            # Group clients in a v6 /64; rotating addresses cannot bypass the cap.
            key = str(ipaddress.ip_network((address, 64), strict=False)) if address.version == 6 else str(address)
        except (ValueError, TypeError, IndexError):
            key = "unknown"
        if len(self.active) >= self.MAX_SESSIONS or self.per_ip[key] >= self.MAX_PER_IP:
            self._waiter_connected.cancel()
            transport.write(b"Station busy. Try again later.\r\n")
            transport.close()
            return
        self.admitted = True
        self.peer_key = key
        self.active.add(self)
        self.per_ip[key] += 1
        self.input_tokens = self.INPUT_BURST
        self.input_stamp = time.monotonic()
        try:
            super().connection_made(transport)
        except Exception:
            transport.close()
            raise

    def data_received(self, data):
        if not self.admitted:
            return
        now = time.monotonic()
        self.input_tokens = min(self.INPUT_BURST, self.input_tokens + (now-self.input_stamp)*self.INPUT_RATE)
        self.input_stamp = now
        if len(data) > self.input_tokens:
            if self._transport:
                self._transport.close()
            return
        self.input_tokens -= len(data)
        super().data_received(data)
        # A partial Telnet option must never grow without bound.
        if len(getattr(self.writer, "_sb_buffer", ())) > 8192:
            if self._transport:
                self._transport.close()

    def connection_lost(self, exc):
        if not getattr(self, "admitted", False):
            return
        self.admitted = False
        self.active.discard(self)
        self.per_ip[self.peer_key] -= 1
        if self.per_ip[self.peer_key] <= 0:
            del self.per_ip[self.peer_key]
        super().connection_lost(exc)

# --------------------- MAIN ---------------------

def main():
    global CONF
    CONF = load_config()
    if CONF["DEBUG"]:
        print("[DEBUG] Configuration loaded")
    port = CONF["PORT"]
    async def serve():
        # Use the asyncio listener directly: telnetlib3 2.6.1's convenience
        # wrapper retains every connected protocol in an unconsumed queue.
        server = await asyncio.get_running_loop().create_server(
            lambda: BoundedTelnetServer(shell=shell, encoding=False, timeout=CONF["IDLE_SECONDS"], limit=32768),
            port=port, host=None)
        print(f"Telnet server running on port {port}")
        from donations import get_vault,refresh_loop
        vault=get_vault()
        checks=asyncio.create_task(refresh_loop(vault)) if vault else None
        try:
            await asyncio.Future()
        finally:
            if checks:
                checks.cancel()
                await asyncio.gather(checks,return_exceptions=True)
            server.close()
            for protocol in tuple(BoundedTelnetServer.active):
                if protocol._transport:
                    protocol._transport.close()
            await server.wait_closed()
    try:
        asyncio.run(serve())
    except KeyboardInterrupt:
        pass

if __name__ == '__main__':
    main()
