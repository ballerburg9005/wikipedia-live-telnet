# Wikipedia Live Telnet

**WIKI TELNET NIC 1.1.1**

An Internet information service for vintage computers, homebrew terminals and
modern Telnet clients. Inspired by the academic information networks of
the late 1970s and 1980s: explore encyclopedias, scientific papers, news,
archives and markets from a text terminal, with optional AI assistance.

All HTTP, TLS, API calls and model inference happen at the gateway. Your
terminal only needs a Telnet connection or a serial-to-Telnet bridge.
Information comes from independent, real-world sources.

## Connect

- **[Live browser terminal + picture monitor](https://telnet.wiki.gd/)** — no installation required.
- **Direct Telnet:** `telnet telnet.wiki.gd` (port 23)
- [Original project demonstration (older interface)](https://github.com/user-attachments/assets/06e80101-9ac3-493f-93f4-ce9fd2995af7)

Choose your actual screen dimensions, character set and graphics channel, answer the small
arithmetic access check, then type a topic at `Wiki>`. The browser demo
configures its own ANSI screen and selected picture channel; you only answer the
access check.

> Telnet is not encrypted. Never enter passwords, private API keys or other
> confidential information. The hosted service and external data sources are
> provided on a best-effort basis.

## Terminal command guide

| Command | Station |
| --- | --- |
| `Osborne 1` | Wikipedia: search for any topic |
| `:find Turing machine` | Choose from Wikipedia results |
| `:web artificial intelligence` | Web search or read a public HTTP(S) URL |
| `:brief`, `:news AGI` | Research dispatch board and news search |
| `:feeds`, `:feed URL` | Curated science/news feeds or public RSS/Atom |
| `:science quantum error correction` | Search scientific literature |
| `:pubmed artefin` | PubMed citations, abstracts and accessible full text |
| `:arxiv physics`, `:learn` | Preprints or introductory science topics |
| `:paper 30853893` | Open a PMID, PMCID or arXiv record |
| `:doi 10.1371/journal.pone.0087974` | Find open-access versions of a paper |
| `:pdf https://arxiv.org/pdf/1706.03762` | Extract text from a public PDF |
| `:market NVDA`, `:market BTC-USD`, `:market gold` | ASCII market chart |
| `:quotes` | Choose a market symbol |
| `:library`, `:archive` | Search original knowledge collections |
| `:kiwix computer science` | Optional offline archive catalog |
| `:ai What is a Turing machine?` | Ask the research assistant |
| `:image URL` | Monochrome image preview |
| `:pictures companion` | Enable the separate picture channel |
| `:history`, `:again` | Select or repeat a recent command |
| `:term` | Reconfigure terminal |
| `:home`, `:help`, `:guestbook`, `:quit` | Console controls |

### Reading and navigation

| Key | Action |
| --- | --- |
| `h` / `l` or Left / Right | Previous / next page |
| `j` / `k` or Down / Up | Select links and menu entries |
| Enter | Follow a selection, open link list or take the displayed action |
| Number + Enter | Jump to a numbered page or menu entry |
| `t` | Article contents |
| `s`, then `d` / `f` | Find text in a Wikipedia article; next / previous match |
| `i` | Article pictures by section; select, then f/t/g to transmit directly |
| `a` | Ask AI about the open article, web page or document |
| `q` / `w` | Back one level / return to Wiki prompt |
| `r` | Redraw the current screen |

The footer shows the keys that apply to the current screen. On character-mode
ANSI and VT52 terminals, Up/Down recall command history, Tab completes
commands, Left/Right edit, Ctrl-A/E jump to the ends, and Ctrl-U clears.
Plain-text and line-mode terminals can use `:history` and `:again`.
History is session-local (50 commands).

### AI research assistant

Press **a** while reading to ask about that document. Source [1] is the
current document; follow-up questions remain anchored to it. Request
outside research explicitly if needed. Or use `:ai question` from the
console for an independent question.

Enter asks a follow-up, `b` opens the transcript, `s` opens cited sources,
`q` goes back and `w` exits to Wiki. During generation, `c` cancels.
Sessions are not written to disk. Free-model rate limits are expected;
when the provider fails, labeled extracts from relevant sources remain
available. Web and literature browsing do not consume model calls.

### Scientific and market data

Literature searches use PubMed, Europe PMC, arXiv and Crossref; results
include identifiers, abstracts and available open-access full-text links.
`:doi` finds legally accessible copies. Public PDFs are reflowed without AI
to avoid modifying chemical notation or numerical values. UTF-8 preserves
extracted Unicode; older encodings get readable transliterations. Scanned
PDFs have no OCR, and tables, figures and equations may be incomplete.

News and web search combines multiple search providers, publisher-native
feeds, the Wiby small-web index and a small relevant-source index with boosted matches. See source labels. Headline-only excerpts and related coverage are explicitly labeled.
The gateway does not bypass login, paywall or consent controls.

The browser allows 45 minutes idle after login (four-hour maximum connection);
network interruptions can still disconnect. Direct Telnet defaults to one hour idle.
The three-digit arithmetic gate is a basic nuisance-bot check, not strong authentication.

Market charts plot real available observations from Yahoo Finance's unofficial
public chart endpoint, not model-generated prices. Press `d` for the latest
session, `7` for seven trading sessions (seven UTC calendar days for crypto),
`2` for 14 days, `4` for 28 days, and `6` for six months. Exact asset-name
web searches such as `:web bitcoin` put a live quote/chart first. Asterisks mark observations; dotted lines connect them. Prices may
be delayed or incomplete; metals are futures, not spot prices. No trading.

Kiwix access uses its public catalog and hosted text search where available,
with explicitly labeled live-project fallbacks for supported Wikimedia and
Stack Exchange collections. No enormous offline ZIM download is required.

## Retro terminal setup

Set the actual visible screen dimensions (40×16, 52×24, 80×24, etc.).

| Profile | Use |
| --- | --- |
| `dumb` | Safest for unknown hardware and Windows 1.x Terminal: newline-only redraw, no cursor escapes |
| `osborne` | Safe plain-text Osborne profile; negotiated ANSI/VT52 clients use the compatible protocol |
| `vt52` | DEC VT52 cursor and erase controls |
| `ansi` | VT100-compatible cursor and erase controls |
| `ansi-redraw`, `vt52-redraw` | Disable targeted marker updates if a client has trouble with positioning |

Append `-line` to a profile if your client sends input only after Enter
(e.g. `dumb-line`). Select ASCII, Latin-1, CP437 or UTF-8 independently;
ASCII is safest for an unknown vintage terminal.

The renderer is paginated, independent of scrollback, reserves room for
wrapped navigation footers, normalizes CR-LF/CR-NUL and handles negotiated
arrow sequences. Known cursor-capable terminals update only changed
selection markers instead of resending the whole screen. Press `r` to
recover an out-of-sync display or use a redraw profile.

## Pictures on a separate monitor

Ordinary clients default to ASCII previews. At the native login, select
`none`, `companion jpeg|gif|pcx|robot36` (modified receiver), or
`capture jpeg|gif|pcx|robot36` (terminal receive log). No unsolicited binary image
data or audio is sent to a Telnet terminal.

The **[live browser demo](https://telnet.wiki.gd/)** has both screens
built in. Connect, open `Osborne 1`, press `i`, choose a picture and press
`f` (full), `t` (tiny) or `g` (huge). Robot36 is the browser default: the
station streams an actual Robot36 audio waveform over the simulated phone
line, and the graphics monitor progressively demodulates the arriving PCM.
Modem data and keyboard input pause during the 37-second voice transmission,
then resume automatically. Other picture formats use ordinary data mode.
Choose a different picture channel or simulated serial line rate before
connecting. Press `i` on a PDF for its original page layouts or on a PubMed/PMC
record with an accessible PMCID for article illustrations.

For your own Telnet client, run the companion on a modern PC or Raspberry Pi
from the repository root:

```sh
python3 tools/rnet_proxy.py
telnet 127.0.0.1 2323
```

Open [http://127.0.0.1:2324](http://127.0.0.1:2324) in a browser on the
second monitor. At the Wiki prompt, enable `:pictures companion`. In a
picture preview, `f` sends the normal reduced JPEG; `t` sends a tiny version.
The proxy verifies the transfer, extracts it from the text stream, displays
the image and keeps the terminal readable. See [Picture protocol and SSTV](docs/PICTURES.md)
for serial-bridge setups, capture logs and optional Robot36 audio.

## Self-host

One container. No Ollama service, GPU or AI WebSocket sidecar is required.
The Wikipedia, search, feed and literature features work without an API key.

```sh
git clone https://github.com/ballerburg9005/wikipedia-live-telnet.git
cd wikipedia-live-telnet
# Optional: set OPENROUTER_API_KEY securely in the environment.
docker compose up --build -d
telnet 127.0.0.1 8023
```

Set `TELNET_PORT=23` for the standard Telnet port. The local Compose
deployment persists guestbook data in a named volume.

See the **[operator and developer guide](docs/OPERATIONS.md)** for
configuration, Docker Hub builds (AMD64, ARM64 and ARMv7), deployment and
rollback, provider limits, browser-demo hosting, security and tests.

## Compatibility and project status

The automated regression suite covers real local TCP Telnet connections,
ANSI/VT52 screen models, Osborne safe mode, 40/52/80-column layouts,
line-mode input, low-baud byte budgets, source fetching, AI fallback and
picture frames. The container CI builds and smoke-tests AMD64, ARM64 and ARMv7.
The live service has also been tested with actual source APIs and the
separate companion receiver.

The separate [vintage hardware emulator report](docs/RETRO_TESTS.md) records
interactive tests of the live service on Windows 1.01 running on an IBM PC XT,
an original DEC VT100 firmware emulation, and MS-DOS Kermit on DOSBox.
The regular CI tests are
screen-model tests, not complete hardware emulators. Physical hardware and
the Osborne 1 remain welcome targets for testing. Please include client,
terminal profile, dimensions, character set and a short reproduction when
reporting a display issue.

GPLv3. Contributions and improvements welcome.
