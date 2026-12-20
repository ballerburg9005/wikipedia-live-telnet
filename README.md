# Wikipedia Live Telnet

**WIKI TELNET NIC 1.2.4**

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
| `:doi 10.1371/journal.pone.0087974`, `:oa paper title` | Find open-access versions of a paper |
| `:pdf https://arxiv.org/pdf/1706.03762` | Extract text from a public PDF |
| `:market NVDA`, `:market BTC in EUR`, `:market BTC vs gold` | ASCII and image charts |
| `:quotes` | Choose a market symbol |
| `:library` | Search original knowledge collections |
| `:archive Osborne`, `:archive https://example.com` | Internet Archive books and Wayback captures |
| `:wiby modem` | Search the small web |
| `:learn AGI` | Study station: tutorials, research, preprints, news |
| `:wire` | Live network and science dispatches |
| `:board`, `:exchange`, `:comics` | Bulletin network, classified exchanges, and comics |
| `:kiwix computer science` | Optional offline archive catalog |
| `:ai What is a Turing machine?` | Ask the research assistant |
| `:image URL` | Monochrome image preview |
| `:pictures companion` | Enable the separate picture channel |
| `:history`, `:again` | Select or repeat a recent command |
| `:term` | Reconfigure terminal |
| `:home`, `:help`, `:morehelp pictures`, `:guestbook`, `:quit` | Console controls and manual |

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
available. Web and literature browsing do not consume model calls. Normal AI questions use one grounded synthesis call; explicitly ask for in-depth research to enable an additional bounded public-source tool round. The default free answer model is NVIDIA Nemotron Lightning with an alternate free routing attempt when a single model provider fails. The account-level free allowance is enforced by OpenRouter.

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
graphics monitor progressively demodulates the server-transmitted audio wave,
including mild simulated receiver noise.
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
second monitor. At the graphics login prompt, choose `companion jpeg` (or `companion robot36`
for the SSTV picture channel). At the Wiki prompt, change the format using
`:pictures companion [jpeg|gif|pcx|robot36]`. In the picture list or preview,
`f`, `t`, and `g` send full, tiny, and huge images. The proxy verifies the transfer,
extracts it from the text stream, displays the image and keeps the terminal
readable. See [Picture protocol and SSTV](docs/PICTURES.md)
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
deployment persists guestbook and board data in a named volume. Set
`TELNET_CONFIG` to the absolute path of a private configuration file to
keep secrets outside the repository. The live instance at telnet.wiki.gd
uses `/etc/wikipedia-telnet-server.cfg`; see the operator guide for key
rotation and account-wide request limits.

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

## NIC 1.2.1 stations

- The web terminal opens at **9600 baud** (8N1), adjustable before connecting.
- In the Robot picture channel, `t` selects Robot24 (~24 seconds), `f`
  Robot36 (~36 seconds), and `g` Robot72 (~72 seconds, full chroma). The
  browser demodulates the actual PCM waveform; terminal data is paused
  while the voice channel is active. The raw Telnet frames remain printable,
  checksummed RNET payloads. The companion handles the new R24/R72 tags.
- The concise `:help` includes the explicit picture format switch:
  `:pictures companion [jpeg|gif|pcx|robot36]`; `:pictures off`
  disables transfers. `:morehelp` provides the detailed command manual.
- Market observations: `:market BTC in EUR`, `:market BTC vs gold`, or
  `:market BTC-USD`. Use d/7/2/4/6 for periods; f/t/g sends a colored
  chart over the picture channel. Comparisons normalize to the first
  shared observation and never imply equivalent currencies.
- Feeds: open original URLs, retry, or use the available publisher feed,
  related coverage, or archive. Not every publisher can be accessed by an
  automated text browser. Paywalls and interactive consent are not bypassed.
- `:board` and `:exchange`: global, regional, country and local aggregate
  views. For example `:exchange DE:rhine-ruhr` is an area classified board;
  `:exchange DE` aggregates the country's local and country boards.
  Post announcements and ordinary offers. Obvious spam and private contact details are rejected; only suspicious affiliate/link-spam candidates are sent to the AI. Ordinary trades are not AI-gated. The board does not require a human moderation queue. Exchange ads indicate an offer,
  wanted item and proposed public meeting place. Do not enter private
  addresses, personal identifiers or account information. No transactions
  or payments are processed by the service.
- Optional picture uploads: prepare a bounded JPEG using
  `python3 tools/board_image.py image.png`, paste the base64 when composing
  a post, and finish with an empty line. The image is re-encoded in the
  isolated media worker, stripping metadata; it appears with the post.
  Open the post, press i, then f/t/g to send it. There is no human approval
  queue. The spam classifier checks suspicious text, not the pixels.
- Optional local IP geography: mount a DB-IP City Lite MMDB at
  `/data/geo.mmdb` (or set `BOARD_GEO_DB`). The location is only an
  approximate board suggestion. The app does not save raw user IPs in the
  board; choosing a board makes that location part of a public post.
  IP geolocation data by [DB-IP](https://db-ip.com), CC BY 4.0.
  Missing data falls back to manually selecting a country or area.
- [SIP voice-line lab](tools/sip/README.md): authentic SSTV WAV files and
  authenticated local test extensions for actual voice hardware. The separate 1.2.2 modem bridge supports 300-baud data.

## NIC 1.2.4

- `:asmr` lists recent Rapunzel ASMR uploads from the official channel feed.
  `:asmr ear` filters that list. Select a video for a short timestamped preview
  of captions if the unauthed public player exposes them. Press i to preview
  the thumbnail, f/t/g to send it, p/n for another video. If YouTube restricts
  the captions, the station shows an original text-mode ASMR interlude,
  explicitly labeled as not the creator's dialogue. No media downloading,
  paid API, access bypass or AI inference is used.

## NIC 1.2.3

- Publication dates are placed above articles when the publisher actually provides one.
- `:wire` includes `:outages` (IODA, or Cloudflare Radar with a configured API token),
  `:incidents` (Cloudflare service status), `:disasters` (GDACS, or ReliefWeb
  with approved appname), `:solar` (NOAA), `:aurora` (AuroraWatch UK) and
  `:spacealerts`. Automated measurements are not confirmed outages.
- Comparison charts retain each instrument's actual timestamps, leave gaps on
  closed sessions, and distinguish the series in color. Date ticks use DD.MM.
- The web terminal accepts keyboard input without the redundant navigation bar.
- Optional voluntary free-inference contributions via the HTTPS browser page.
  `:donate` provides instructions. Only dedicated zero-credit inference keys
  are eligible. No credential entry over Telnet; no paid-model fallback.
- Authenticated SIP test endpoint: `telnet.wiki.gd:5068` (UDP/G.711),
  103 Bell 103, 21 V.21, 24/36/72 SSTV. Ask the operator for access.
  No public telephone number. See the [dial-in lab](tools/sip/README.md).

## NIC 1.2.2 retrieval and dial-in

- `:oa paper title` searches open-access literature indexes. `:oa DOI`
  or `:doi DOI` checks Europe PMC, OpenAlex, Semantic Scholar, optional
  Unpaywall, and Crossref in parallel, with accessible PDF/repository
  links first. The gateway does not bypass paywalls or require a paid
  model to retrieve a paper.
- `:feed URL` accepts RSS, Atom, JSON Feed, and publisher homepages that
  advertise a feed. Native feed paragraphs and links are retained.
  If publisher retrieval fails, the reader offers original links,
  matching alternate coverage, and an archive link where appropriate.
  Excerpts remain clearly labeled.
- [Private 300-baud dial-in lab](tools/sip/README.md): actual Bell 103
  and V.21 audio modulation through Asterisk, separately from the public
  Telnet/Web gateway. Physical modem/ATA interoperability still needs
  validation. Robot SSTV voice test extensions remain available on
  separate calls.

- Area boards group neighbouring cities into practical catchments (for
  example, Duisburg, Essen, Oberhausen and Düsseldorf share Rhine-Ruhr).
  Legacy city posts remain readable through the area. Elsewhere the
  geo database's state/province is suggested instead of a city. Normal
  barter/cash offers and casual announcements bypass AI classification.
- The compact ASCII market graph includes ticks along both axes and
  distinct connected A/B line characters. Short-period HQ graphs use
  actual intraday observations where available (hourly history, five-minute
  daily session); six-month charts use daily observations. No invented
  spline or interpolated market prices are presented as actual readings.
- `:comics` browses the xkcd archive by number, previous/next, or random
  and includes the native SMBC feed; `:memes` remains a compatibility alias.
  `i` previews and `f/t/g` transmit the current comic picture.
