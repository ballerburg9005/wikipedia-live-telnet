import asyncio
import re
import sys
import telnetlib3
from wiki_service import WikiService, DisambiguationError, WikiError
from terminal import Terminal, Keyboard, read_key, detect_profile, printable, ENCODINGS, PROFILES
import textwrap
import os
import json
import uuid
import ssl
import websockets
from urllib.parse import urlparse
import configparser
import sqlite3
from datetime import datetime

# ------------- CONFIG AND UTILS ----------------

CONFIG_PATH = os.environ.get("SERVER_CONFIG_PATH", "server.cfg")

def load_config(path=CONFIG_PATH):
    config = configparser.ConfigParser(interpolation=None)
    config.read(path)
    debug_str = config.get("general", "debug", fallback="false").lower()
    debug_mode = (debug_str == "true" or debug_str == "1")
    port = config.getint("general", "port", fallback=8023)
    default_language = config.get("general", "default_language", fallback="en")
    ai_websocket_uri = config.get("general", "ai_websocket_uri", fallback="wss://127.0.0.1:50000/ai")
    raw_welcome = config.get("general", "welcome_message", fallback="=== Wikipedia Telnet Gateway ===").replace("\\r\\n", "\r\n").replace("\\n", "\r\n")
    ai_activated_str = config.get("general", "ai_activated", fallback="true").lower()
    ai_activated = (ai_activated_str == "true" or ai_activated_str == "1")
    captcha_disabled_str = config.get("general", "captcha_disabled", fallback="false").lower()
    captcha_disabled = (captcha_disabled_str == "true" or captcha_disabled_str == "1")
    model = config.get("ollama", "model", fallback="openrouter/free")
    auth_token = os.environ.get("MULTIVAC_AUTH_TOKEN") or config.get("ollama", "auth_token", fallback="")
    ai_verify_tls = config.getboolean("general", "ai_verify_tls", fallback=True)
    return {
        "DEBUG": debug_mode,
        "PORT": port,
        "LANG": default_language,
        "AI_URI": ai_websocket_uri,
        "WELCOME_MSG": raw_welcome,
        "MODEL": model,
        "AI_ACTIVATED": ai_activated,
        "CAPTCHA_DISABLED": captcha_disabled,
        "AUTH_TOKEN": auth_token,
        "AI_VERIFY_TLS": ai_verify_tls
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

async def read_line_custom(writer, reader):
    buffer = []
    while True:
        ch = await reader.read(1)
        if not ch:
            raise EOFError()
        if ch in ("\r", "\n"):
            writer.write("\r\n")
            await writer.drain()
            return "".join(buffer)
        if ch in ("\x08", "\x7f"):
            if buffer:
                buffer.pop()
                writer.control("\b \b")
                await writer.drain()
        elif ch == "\x1b":
            # Ignore cursor keys while typing; bound the sequence read.
            try:
                next_ch = await asyncio.wait_for(reader.read(1), 0.5)
                if next_ch in ("[", "O"):
                    await asyncio.wait_for(reader.read(1), 0.5)
            except asyncio.TimeoutError:
                pass
        elif ch.isprintable() and len(buffer) < 2048:
            buffer.append(ch)
            writer.write(ch)
            await writer.drain()

TOC_GO_TO_ARTICLE_START = -999
SPINNER_CHARS = ["|", "/", "-", "\\"]
SPIN_INTERVAL = 0.25

async def paginate(lines, writer, reader, page_size, is_guestbook=False):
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
    page_index = 0
    digit_buffer = ""
    need_reprint = True
    while True:
        if need_reprint:
            try:
                writer.clear()
                start = page_index * page_size
                end = min(start + page_size, total_lines)
                for line in lines[start:end]:
                    writer.write(line + "\r\n")
                writer.footer(f"Page {page_index+1}/{total_pages} h/l:page Enter:input q/w:exit {digit_buffer}")
                await writer.drain()
            except (BrokenPipeError, ConnectionError):
                return False
            need_reprint = False
        key = await read_key(reader)
        if not key:
            return False
        if key.isdigit():
            if len(digit_buffer) < 6:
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
            elif is_guestbook:
                return "input"
            else:
                return "query"
            continue
        if key in ("l", "j"):
            if total_pages > 1:
                page_index = (page_index + 1) % total_pages
                digit_buffer = ""
                need_reprint = True
        elif key in ("h", "k"):
            if total_pages > 1:
                page_index = (page_index - 1) % total_pages
                digit_buffer = ""
                need_reprint = True
        elif key == "q":
            return False
        elif key == "w":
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

def linkify_preserving_case(content, links):
    valid_links = sorted({l for l in links if len(l) > 1}, key=lambda l: (-len(l), l))
    if not valid_links:
        return content, {}
    pattern = r'(?<!\w)(' + r'|'.join(re.escape(lnk) for lnk in valid_links) + r')(?!\w)'
    placeholders = {}
    idx = 0
    def replacement(m):
        nonlocal idx
        matched = m.group(0)
        placeholder = f"{{PLCH{idx}}}"
        placeholders[placeholder] = f"[{matched}]"
        idx += 1
        return placeholder
    new_content = re.sub(pattern, replacement, content, flags=re.IGNORECASE)
    return new_content, placeholders

def final_wrap_after_injection(lines, line_width):
    final_text = "\n".join(lines)
    wrapped2 = []
    paras = final_text.split("\n\n")
    for p in paras:
        p = p.strip()
        if p:
            wrapped_seg = textwrap.fill(p, width=line_width).splitlines()
            wrapped2.extend(wrapped_seg)
            wrapped2.append("")
    if wrapped2 and wrapped2[-1] == "":
        wrapped2.pop()
    return wrapped2

def wrap_content(content, line_width, links):
    content, placeholders = linkify_preserving_case(content, links)
    content = re.sub(r'\[\d+\]', '', content)
    paras = content.split("\n\n") if "\n\n" in content else content.split("\n")
    lines = []
    for para in paras:
        para = para.strip()
        if para:
            wrapped = textwrap.fill(para, width=line_width).splitlines()
            lines.extend(wrapped)
            lines.append("")
    if lines and lines[-1] == "":
        lines.pop()
    for i in range(len(lines)):
        for placeholder, bracket_text in placeholders.items():
            lines[i] = lines[i].replace(placeholder, bracket_text)
    lines = final_wrap_after_injection(lines, line_width)
    return lines

def wrap_block_of_text(lines_list, width):
    out = []
    for line in lines_list:
        if not line.strip():
            out.append("")
            continue
        wrapped = textwrap.fill(line, width=width).splitlines()
        out.extend(wrapped)
    while out and not out[-1].strip():
        out.pop()
    return out

# --------------------- CONFIGURE TERMINAL ---------------------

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
    writer.write(f"Terminal size (cols x rows) [{default_cols}x{default_rows}]: ")
    await writer.drain()
    size_input = (await read_line_custom(writer, reader)).strip()
    try:
        cols, rows = map(int, size_input.lower().replace("x", " ").split()) if size_input else (default_cols, default_rows)
        if not (20 <= cols <= 240 and 8 <= rows <= 100):
            raise ValueError()
    except ValueError:
        cols, rows = default_cols, default_rows
        writer.write(f"Invalid size; using {cols}x{rows}.\r\n")
    default_profile = detect_profile(writer.get_extra_info("TERM", ""))
    writer.write(f"Terminal type (dumb/vt52/ansi) [{default_profile}]: ")
    await writer.drain()
    profile = (await read_line_custom(writer, reader)).strip().lower() or default_profile
    if profile not in PROFILES:
        writer.write("Unknown terminal type; using dumb.\r\n")
        profile = "dumb"
    writer.write("Character set (ASCII/Latin-1/CP437/UTF-8) [ASCII]: ")
    await writer.drain()
    enc = ENCODINGS.get((await read_line_custom(writer, reader)).strip().lower(), "ascii")
    writer.cols, writer.rows, writer.profile, writer.encoding = cols, rows, profile, enc
    reader.set_encoding(enc)
    writer.write("\r\nCommands: :ai, :wiki, :web, :guestbook, :help, :quit.\r\n")
    writer.write(f"Article wrapping: {writer.width}, page_size: {writer.body_rows}\r\n\r\n")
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
    links = [l for l in (page.links if page else []) if len(l) > 1]
    link_positions = []

    def find_links_in_lines():
        nonlocal link_positions
        link_positions.clear()
        full_text = "\n".join(wrapped_lines)
        for link in links:
            rgx = re.compile(r'\[' + re.escape(link) + r'\]', re.IGNORECASE)
            for m in rgx.finditer(full_text):
                start_line = full_text[:m.start()].count("\n")
                line_start = full_text.rfind("\n", 0, m.start()) + 1 if start_line > 0 else 0
                link_positions.append((start_line, m.start() - line_start, m.end() - line_start, link))
        link_positions.sort()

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

    async def update_link_selection(old_idx, new_idx, page_idx):
        nonlocal need_reprint
        if not writer.can_position or writer.width < 78 or search_state.term or total_pages > 9999:
            need_reprint = True
            return
        page_links = get_page_links(page_idx)
        total_lines_on_page = min(page_size, total_lines - page_idx * page_size)
        try:
            if old_idx is not None and 0 <= old_idx < len(page_links):
                old_pos = page_links[old_idx]
                old_line = wrapped_lines[old_pos[0]]
                writer.up(total_lines_on_page + 1 - (old_pos[0] - page_idx * page_size))
                writer.erase_line()
                writer.write(old_line)
                writer.down(total_lines_on_page + 1 - (old_pos[0] - page_idx * page_size))
                writer.control("\r")
            if new_idx is not None and 0 <= new_idx < len(page_links):
                new_pos = page_links[new_idx]
                new_line = wrapped_lines[new_pos[0]]
                writer.up(total_lines_on_page + 1 - (new_pos[0] - page_idx * page_size))
                writer.erase_line()
                line_before = new_line[:(new_pos[1])]
                line_mid = new_line[new_pos[1]:(new_pos[2])]
                line_after = new_line[new_pos[2]:]
                line_mid = "<" + line_mid[1:-1] + ">"
                writer.write(line_before + line_mid + line_after)
                writer.down(total_lines_on_page + 1 - (new_pos[0] - page_idx * page_size))
                writer.control("\r")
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
                writer.footer(f"Page {page_index+1}/{total_pages} h/l:page j/k:link t:TOC q/w:exit s/d/f:find"
                              f"{' a:AI' if conf['AI_ACTIVATED'] else ''} {digit_buffer}")
                await writer.drain()
            except (BrokenPipeError, ConnectionError):
                return False
            need_reprint = False

        key = await read_key(reader)
        if not key:
            return False

        if key.isdigit():
            if len(digit_buffer) < 6:
                digit_buffer += key
                writer.write(key)
                await writer.drain()
            continue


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
                    writer.write("Loading\r")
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

        elif key == "l":
            if total_pages > 1:
                page_index = (page_index + 1) % total_pages
                selected_link = None
                need_reprint = True
                digit_buffer = ""

        elif key == "h":
            if total_pages > 1:
                page_index = (page_index - 1) % total_pages
                selected_link = None
                need_reprint = True
                digit_buffer = ""

        elif key == "j" and page_links:
            old_sel = selected_link
            if selected_link is None:
                selected_link = 0
            elif selected_link < len(page_links) - 1:
                selected_link += 1
            else:
                selected_link = None
            if old_sel != selected_link:
                await update_link_selection(old_sel, selected_link, page_index)

        elif key == "k" and page_links:
            old_sel = selected_link
            if selected_link is None:
                selected_link = len(page_links) - 1
            elif selected_link > 0:
                selected_link -= 1
            else:
                selected_link = None
            if old_sel != selected_link:
                await update_link_selection(old_sel, selected_link, page_index)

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
                new_page_idx = len(preceding_wrapped) // page_size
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

        elif key == "a" and conf["AI_ACTIVATED"]:
            article_text = page.content if page else "\n".join(wrapped_lines)
            if await show_ai_conversation_overlay(conf, writer, reader, article_text, page_index, user_id, line_width, page_size, previous_mode="wiki"):
                return True
            need_reprint = True

    return False

# --------------------- AI CONVERSATION OVERLAY ---------------------

async def stream_ai_with_spinner_and_interrupts(
    conf, question, article_context, article_page,
    user_id, conversation_history, writer, reader, max_width=80, browse_only=False
):
    """Structured status events never become chat text or terminal escapes."""
    payload = {
        "protocol_version": 2,
        "mode": "browse" if browse_only else "answer",
        "user_id": user_id,
        "conversation": [{"speaker": speaker, "text": text[:2000]}
                         for _, speaker, text in conversation_history[-12:]],
        "context": article_context[:12000],
        "page_index": article_page,
        "new_question": question[:1000],
        "auth_token": conf["AUTH_TOKEN"],
    }
    parts = []
    canceled = False
    superquit = False
    cleared = False
    uri = conf["AI_URI"]
    # Only send the TLS option to a wss endpoint. For private Docker networks
    # ws is supported; for remote connections verify trust by default.
    options = {"open_timeout": 10, "close_timeout": 2, "max_size": 65536}
    if urlparse(uri).scheme == "wss":
        context = ssl.create_default_context()
        if not conf.get("AI_VERIFY_TLS", True):
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
        options["ssl"] = context

    async def receive():
        preview_rows = 1
        preview_col = len('MULTIVAC> ')
        preview_limit = max(1, writer.rows - 4)
        try:
            writer.write("Web> " if browse_only else "MULTIVAC> ")
            await writer.drain()
            async with websockets.connect(uri, **options) as ws:
                await ws.send(json.dumps(payload))
                while True:
                    try:
                        raw = await asyncio.wait_for(ws.recv(), 60)
                    except websockets.exceptions.ConnectionClosedOK:
                        break
                    try:
                        event = json.loads(raw)
                    except (ValueError, TypeError):
                        # Old sidecar compatibility: treat text as data, never
                        # replay its old ESC-c reset hack.
                        event = {"type": "delta", "text": str(raw).replace("\x1bc", "")}
                    if not isinstance(event, dict):
                        continue
                    kind, text = event.get("type"), event.get("text", "")
                    if not isinstance(text, str):
                        continue
                    if kind == "done":
                        break
                    if kind == "status":
                        # Legacy terminals cannot erase a spinner position;
                        # provide one short status line per state.
                        writer.write("\r\n" + text[:max_width] + "\r\n")
                        await writer.drain()
                        preview_rows += 2
                        preview_col = 0
                        continue
                    if kind not in ("delta", "error"):
                        continue
                    if kind == "error":
                        text = "\n[" + text + "]\n"
                    remaining = 16000 - sum(map(len, parts))
                    if remaining <= 0:
                        break
                    parts.append(text[:remaining])
                    # Stream a small preview on modern 80-column screens;
                    # always present the complete answer in the existing pager.
                    if writer.can_position and writer.width >= 78 and preview_rows < preview_limit:
                        preview = []
                        for ch in printable(text, writer.encoding).replace("\r\n", "\n").replace("\r", "\n"):
                            if preview_rows >= preview_limit:
                                break
                            if ch == "\n" or preview_col >= max_width:
                                preview.append("\r\n")
                                preview_rows += 1
                                preview_col = 0
                                if ch == "\n":
                                    continue
                            preview.append(ch)
                            preview_col += 1
                        writer.write("".join(preview))
                        await writer.drain()
        except (OSError, asyncio.TimeoutError, websockets.exceptions.WebSocketException, ValueError):
            parts.append("\n[MULTIVAC is unavailable. Please try again.]")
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
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED, timeout=65)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
    final_text = "" if cleared else "".join(parts)
    if not final_text and not canceled:
        final_text = "[MULTIVAC timed out. Please try again.]"
    return final_text, canceled, superquit

async def show_ai_conversation_overlay(
    conf, writer, reader, article_text, article_page,
    user_id, line_width, page_size, is_top_level=False,
    initial_question=None, previous_mode="wiki"
):
    if not writer or writer.is_closing():
        return False
    conversation = []
    question = initial_question
    while True:
        if question is None:
            writer.clear()
            writer.write("=== MULTIVAC AI ===\r\nType a question; q:back w:wiki\r\nYou> ")
            await writer.drain()
            question = (await read_line_custom(writer, reader)).strip()
        if question == "q":
            return False
        if question == "w":
            return True
        if not question:
            if not conversation:
                question = None
                continue
        else:
            text, canceled, superquit = await stream_ai_with_spinner_and_interrupts(
                conf, question, article_text, article_page, user_id, conversation, writer, reader, line_width
            )
            if superquit:
                return True
            conversation.append((datetime.now().timestamp(), "You", question))
            conversation.append((datetime.now().timestamp(), "AI", text + (" [Canceled]" if canceled else "")))
            # Bound history memory for a public service. Keep the familiar
            # newest-first paginated conversation view.
            conversation = conversation[-24:]
        lines = []
        for _, speaker, text in sorted(conversation, key=lambda x: x[0], reverse=True):
            lines.extend([f"{'You' if speaker == 'You' else 'MULTIVAC'}> {text}", ""])
        result = await paginate(wrap_block_of_text(lines, line_width), writer, reader, page_size)
        if result != "query":
            return bool(result)
        question = None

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
    try:
        conn = sqlite3.connect(os.environ.get("GUESTBOOK_DB", "guestbook.db"), timeout=3)
        c = conn.cursor()
        date = datetime.now().strftime("%Y-%m-%d %H:%M")
        c.execute("INSERT INTO entries (date, name, comment) VALUES (?, ?, ?)", (date, name, comment))
        conn.commit()
        conn.close()
    except sqlite3.Error as e:
        print(f"[ERROR] Guestbook entry add failed: {e}")

def get_guestbook_entries():
    try:
        conn = sqlite3.connect(os.environ.get("GUESTBOOK_DB", "guestbook.db"), timeout=3)
        c = conn.cursor()
        c.execute("SELECT date, name, comment FROM entries ORDER BY id DESC")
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
    max_comment_len = line_width * (page_size * 2 // 3)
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
        key = await read_key(reader)
        if not key:
            return False
        if key.isdigit():
            if len(digit_buffer) < 6:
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
                        await asyncio.to_thread(add_guestbook_entry, name, comment)
                        try:
                            writer.write("Entry added!\r\n")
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
        if key in ("l", "j"):
            if total_pages > 1:
                page_index = (page_index + 1) % total_pages
                digit_buffer = ""
                need_reprint = True
        elif key in ("h", "k"):
            if total_pages > 1:
                page_index = (page_index - 1) % total_pages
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

async def top_level_wiki_search(conf, writer, reader, query, line_width, page_size):
    if not writer or writer.is_closing():
        return False
    try:
        writer.write(f"Searching for '{query}'...\r\n")
        await writer.drain()
    except (BrokenPipeError, ConnectionError):
        return False
    wiki = WikiService(conf["LANG"])
    try:
        results = await wiki.search(query)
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
                init_page = len(preceding_wrapped) // page_size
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

async def select_option(options, writer, reader, page_size, prompt, previous_page=None, is_toc=False):
    if not writer or writer.is_closing():
        return None
    selected = 0
    digit_buffer = ""
    display_options = ["[Start]"] + options if is_toc else options
    total = len(display_options)
    if not total:
        return None
    total_pages = (total + page_size - 1) // page_size
    page_index = 0
    need_reprint = True

    async def print_full_page(page_idx, sel_idx, digits):
        try:
            writer.clear()
            start = page_idx * page_size
            end = min(start + page_size, total)
            for i in range(start, end):
                arrow = "-> " if i == sel_idx else "   "
                writer.write(printable(f"{i}. {arrow}{display_options[i]}", writer.encoding)[:writer.width] + "\r\n")
            writer.footer(f"Page {page_idx+1}/{total_pages} h/l:page j/k:select Enter:go q/w:exit"
                          f"{' t:TOC' if is_toc else ''} {digits}")
            await writer.drain()
        except (BrokenPipeError, ConnectionError):
            return False
        return True

    async def update_selection_inplace(old_sel, new_sel):
        if not writer.can_position or writer.width < 78:
            return await print_full_page(page_index, new_sel, digit_buffer)
        line_count = min(page_size, total - page_index * page_size)
        for index, arrow in ((old_sel, "   "), (new_sel, "-> ")):
            distance = line_count + 1 - (index - page_index * page_size)
            writer.up(distance)
            writer.erase_line()
            writer.write(printable(f"{index}. {arrow}{display_options[index]}", writer.encoding)[:writer.width])
            writer.down(distance)
            writer.control("\r")
        await writer.drain()
        return True

    if not await print_full_page(page_index, selected, digit_buffer):
        return None

    while True:
        key = await read_key(reader)
        if not key:
            return None
        if key.isdigit():
            if len(digit_buffer) < 6:
                digit_buffer += key
                writer.write(key)
                await writer.drain()
            continue
        if key in ("\r", "\n"):
            if digit_buffer:
                try:
                    choice = int(digit_buffer)
                    if 0 <= choice <= total - 1:
                        return TOC_GO_TO_ARTICLE_START if is_toc and choice == 0 else (choice - 1 if is_toc else choice)
                    digit_buffer = ""
                except ValueError:
                    digit_buffer = ""
            else:
                return TOC_GO_TO_ARTICLE_START if is_toc and selected == 0 else (selected - 1 if is_toc else selected)
        if key == "q":
            try:
                writer.clear()
                writer.write("Ambiguous selection cancelled. Please be more specific.\r\n")
                await writer.drain()
            except (BrokenPipeError, ConnectionError):
                return None
            return None
        if key == "w":
            return "superquit"
        if key == "t" and is_toc:
            return TOC_GO_TO_ARTICLE_START
        if key == "k":
            old_sel = selected
            selected = (selected - 1) % total
            new_page = selected // page_size
            if new_page != page_index:
                page_index = new_page
                if not await print_full_page(page_index, selected, digit_buffer):
                    return None
            else:
                if not await update_selection_inplace(old_sel, selected):
                    return None
        elif key == "j":
            old_sel = selected
            selected = (selected + 1) % total
            new_page = selected // page_size
            if new_page != page_index:
                page_index = new_page
                if not await print_full_page(page_index, selected, digit_buffer):
                    return None
            else:
                if not await update_selection_inplace(old_sel, selected):
                    return None
        elif key == "l" and total_pages > 1:
            page_index = (page_index + 1) % total_pages
            selected = page_index * page_size
            if selected >= total:
                selected = total - 1
            if not await print_full_page(page_index, selected, digit_buffer):
                return None
        elif key == "h" and total_pages > 1:
            page_index = (page_index - 1) % total_pages
            selected = page_index * page_size
            if selected >= total:
                selected = total - 1
            if not await print_full_page(page_index, selected, digit_buffer):
                return None

# --------------------- SHELL ---------------------

async def shell(raw_reader, raw_writer):
    writer = Terminal(raw_writer)
    reader = Keyboard(raw_reader)
    try:
        await run_shell(reader, writer)
    except (EOFError, ConnectionError, BrokenPipeError):
        pass
    finally:
        writer.close()

async def run_shell(reader, writer):
    global CONF
    enc, article_width, page_size = await configure_terminal(writer, reader, CONF)
    if not writer or writer.is_closing():
        return

    if not CONF["CAPTCHA_DISABLED"]:
        try:
            writer.write("Captcha: Repeat the first spacecraft to land on another planet three times.\r\nAnswer: ")
            await writer.drain()
        except (BrokenPipeError, ConnectionError):
            return
        captcha_input = await read_line_custom(writer, reader)
        if captcha_input.lower().count("venera") != 3:
            try:
                writer.write("Access denied. Invalid response.\r\n")
                await writer.drain()
            except (BrokenPipeError, ConnectionError):
                pass
            return

    shell_mode = "wiki"

    try:
        while True:
            prompt = "Wiki> " if shell_mode == "wiki" else "AI> " if shell_mode == "ai" else "Guestbook> "
            if not writer or writer.is_closing():
                return
            try:
                writer.write(prompt)
                await writer.drain()
            except (BrokenPipeError, ConnectionError):
                return
            line = await read_line_custom(writer, reader)
            if line is None:
                return
            cmd = line.strip()
            if cmd == "":
                try:
                    if shell_mode == "wiki":
                        writer.write("(In Wiki mode, type text => search. :quit => exit)\r\n")
                        if CONF["AI_ACTIVATED"]:
                            writer.write("During article reading, press 'a' => AI overlay. :web <query or URL> browses without AI.\r\n")
                        writer.write("Use 's', 'd', or 'f' for internal search, 't' for TOC, q=exit, w=superquit.\r\n")
                    elif shell_mode == "ai":
                        if CONF["AI_ACTIVATED"]:
                            writer.write("(In AI mode, type text => conversation. :quit => exit)\r\n")
                        else:
                            writer.write("AI is disabled.\r\n")
                    else:
                        writer.write("(In Guestbook mode, view/add entries. Enter=new, q=exit, w=superquit)\r\n")
                    await writer.drain()
                except (BrokenPipeError, ConnectionError):
                    print("broken pipe?")
                    return
                continue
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
                elif c == ":ai":
                    if not CONF["AI_ACTIVATED"]:
                        try:
                            writer.write("[AI not available]\r\n")
                            await writer.drain()
                        except (BrokenPipeError, ConnectionError):
                            return
                    else:
                        shell_mode = "ai"
                        try:
                            writer.write("[Switched to AI mode]\r\n")
                            await writer.drain()
                        except (BrokenPipeError, ConnectionError):
                            return
                elif c == ":web":
                    if not CONF["AI_ACTIVATED"]:
                        writer.write("[Web service not available]\r\n")
                    else:
                        query = cmd.partition(" ")[2].strip()
                        if not query:
                            writer.write("Web search or URL: ")
                            await writer.drain()
                            query = (await read_line_custom(writer, reader)).strip()
                        if query:
                            result, canceled, superquit = await stream_ai_with_spinner_and_interrupts(
                                CONF, query, "", 0, str(uuid.uuid4()), [], writer, reader, article_width, browse_only=True)
                            if not superquit and result:
                                await paginate(wrap_block_of_text(result.splitlines(), article_width), writer, reader, page_size)
                    await writer.drain()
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
                    try:
                        if shell_mode == "wiki":
                            writer.write("(In Wiki mode, type text => search. :quit => exit)\r\n")
                            if CONF["AI_ACTIVATED"]:
                                writer.write("During article reading, press 'a' => AI overlay. :web <query or URL> browses without AI.\r\n")
                            writer.write("Use 's', 'd', or 'f' for internal search, 't' for TOC, q=exit, w=superquit.\r\n")
                        elif shell_mode == "ai":
                            if CONF["AI_ACTIVATED"]:
                                writer.write("(In AI mode, type text => conversation. :quit => exit)\r\n")
                            else:
                                writer.write("AI is disabled.\r\n")
                        else:
                            writer.write("(In Guestbook mode, view/add entries. Enter=new, q=exit, w=superquit)\r\n")
                        await writer.drain()
                    except (BrokenPipeError, ConnectionError):
                        return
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

# --------------------- MAIN ---------------------

def main():
    global CONF
    CONF = load_config()
    if CONF["DEBUG"]:
        print("[DEBUG] Configuration loaded")
    port = CONF["PORT"]
    async def serve():
        server = await telnetlib3.create_server(port=port, shell=shell, encoding=False, timeout=600)
        print(f"Telnet server running on port {port}")
        try:
            await asyncio.Future()
        finally:
            server.close()
            await server.wait_closed()
    try:
        asyncio.run(serve())
    except KeyboardInterrupt:
        pass

if __name__ == '__main__':
    main()
