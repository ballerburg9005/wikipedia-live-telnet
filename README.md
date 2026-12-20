# Wikipedia Live Telnet / Research Network

A live, paginated Wikipedia browser and plain-text Internet gateway for vintage
computers and modern Telnet clients.

    telnet telnet.wiki.gd

The terminal only needs a serial or Telnet connection. HTTP, TLS, search,
Wikipedia and AI inference all run on the server.

## Run (one container, no Ollama sidecar)

    docker build -t wikipedia-live-telnet-server ./telnet-server
    export OPENROUTER_API_KEY="YOUR_KEY"
    docker run -d --name telnet-server --restart unless-stopped \
      -p 23:23 -e OPENROUTER_API_KEY \
      -v wiki-guestbook:/data wikipedia-live-telnet-server

Or run `docker compose up --build -d` (local port 8023 by default). The
configuration in `telnet-server/server.cfg` is a safe example. Mount your own
configuration read-only at `/app/server.cfg` if needed. Do not put a real API
key into the Docker build context or commit it. Wikipedia and `:web` do not
need an AI key. The old separate Ollama/WebSocket service is no longer needed.
Legacy `[ollama]` model, api_key and ollama_uri keys are read for migration,
but `[ai]` with model, api_key and api_base is preferred. Old auth tokens,
AI WebSocket URI, host and port settings are ignored.

To publish a multi-architecture image once logged into Docker Hub:

    docker buildx build --platform linux/arm64,linux/amd64,linux/arm/v7 --push \
      -t ballerburg9005/wikipedia-live-telnet-server ./telnet-server

The Dockerfile builds dependencies as wheels for the target architecture,
using a compiler only if a suitable binary wheel is missing. Native arm64 is
tested separately from the full multi-architecture registry build.

## Terminal setup

Select the actual visible screen size (e.g. 40x16, 52x24, 80x24). Known
Telnet terminal types can auto-suggest a profile, but you can always override it:

| Profile | Behaviour |
| --- | --- |
| dumb | No ANSI/DEC escape commands; newline-only page clearing. Safest starting point for unknown clients. |
| vt52 | DEC VT52 cursor and erase controls, not ANSI CSI. |
| ansi | VT100-compatible cursor and erase controls. |
| osborne | Safe plain-text redraw on unknown/Osborne hardware; if the Telnet client explicitly reports ANSI or VT52, use that compatible drawing protocol instead. No ambiguous Ctrl-Z/K/L commands. |
| ansi-redraw / vt52-redraw | Match the terminal erase protocol but disable targeted selection updates (diagnostic/fallback). |

Append `-line` to any profile (e.g. `dumb-line`) if the client sends a
whole line only after Enter. In this mode typing `l` and Enter advances one
page, instead of also accidentally activating the highlighted link.

Select ASCII, Latin-1, CP437 or UTF-8 independently. ASCII is the safe default.
The gateway uses byte-oriented Telnet I/O, normalizes CR-LF, CR-NUL and lone
CR/LF into one Enter, and handles VT52 and VT100 arrow sequences. Only known
terminal profiles can emit cursor sequences. On known cursor-capable terminals
bracket/arrow updates use absolute addresses and only transmit changed markers, even on narrow displays. Press r to redraw a page if a client gets out of sync. The page size
reserves room for wrapped command footers.

## Commands

- Type any topic at Wiki> to open the top Wikipedia result.
- `:find <query>`: choose from Wikipedia search results.
- `:web <query or public HTTP(S) URL>`: select web results, read pages, and
  follow links without calling a language model. News queries use RSS headlines; [feed] marks excerpts when full pages are unavailable. Enter opens links on a page,
  q returns to the prior page or result list, w returns to the main prompt.
- `:ai`: enter a research conversation; `:ai question` starts directly.
- `:term`: reconfigure the terminal without reconnecting.
- `:guestbook`: use the guestbook, stored persistently under /data by Docker.
- `:help`, `:quit`.

Article navigation: h/l previous/next page, j/k select links or TOC
rows, Enter follows a selected link, number + Enter jumps to a page or menu
item, t opens TOC, s searches within article, d/f navigate matches, q returns
a level, w returns to Wiki, a asks the research assistant about the article; i opens a representative picture.
During AI generation q cancels, c clears, w exits. The full response is
paginated on every terminal. Very long link labels remain readable plain text.

## Research assistant

The integrated read-only retrieval layer extracts topic keywords from questions, checks multiple search engines in parallel, uses Bing News and Google News RSS for recent topics, rejects irrelevant/generic redirects, deduplicates results and retrieves independent Wikipedia evidence for evergreen topics. The OpenAI-compatible model can optionally request one follow-up research round (up to two read-only search/read tools), then answer with stable source citations. It supplies article evidence from
throughout a long article and includes source URLs in answers. Model/provider
failure falls back to evidence excerpts. :web never calls the model.

Default model: `openrouter/free`. This is a moving pool of free models,
not a guarantee of availability or answer quality. For final synthesis after tool calls, the default answer model is `google/gemma-4-31b-it:free` (configurable via `answer_model`); an invalid answer is retried once via the configured model route. Administrators may pin another supported model. No paid model fallback is configured. Local
process-memory soft limits (each tool follow-up counts as another model call) default to 50 calls per rolling 24h and 20/minute;
provider limits still apply. See https://openrouter.ai/docs/faq.
The entire AI path runs in-process; no port 50000 or separate container.

If all regular search engines return no relevant results, non-news searches offer labeled Wikipedia extracts and external links as a fallback. Direct URL loads remain independent of search.

Search provider HTML changes, bot challenges, JS-rendered/login-protected
sites or network failures may limit results. Retrieval restricts public
HTTP(S) URLs, ports, DNS-resolved addresses, redirect count, response size
and duration; it does not offer shell tools or arbitrary filesystem access.
For public hosting, use additional network-level egress controls and rate
limits. No model output gains terminal control capabilities.

## Tests

    # On Debian/Ubuntu: sudo apt-get install poppler-utils
    python -m pip install -r telnet-server/requirements.txt -r tests/requirements.txt
    python -m unittest discover -s tests -v

The suite uses real local TCP Telnet connections, offline Wikipedia/search
fixtures, in-process research assistant and provider-failure tests, and pyte VT100
screen emulation. VT52 cursor addressing is translated into the same screen model; Osborne safe mode is tested directly without any translation to assert no-scrollback display contents. It tests
40x16, 52x24 and 80x24 displays, unsupported escapes, line-mode navigation,
CRLF/CR-NUL, byte encodings, page/TOC/article/web link navigation, mismatched urxvt/Osborne profiles, manual redraw, search relevance, news feed parsing, tool-call limits, cancellation
and the low-baud byte budget for in-place updates. This is not full Windows 1.01,
86Box or Osborne hardware emulation. Real machines and their communications
software still warrant testing.

Osborne profile reference: Osborne 1 Technical Manual (1982), section 10.2.1:
https://www.esocop.org/docs/Osborne1TechnicalManual.pdf

## Architecture

- `terminal.py`: physical terminal profiles, encoding, and keyboard input.
- `wiki_service.py`: bounded asynchronous HTTPS MediaWiki API.
- `server.py`: Telnet shell, pagination and navigation.
- `retrieval.py`: bounded public read-only web retrieval and page links.
- `research.py`: integrated free-model client, structured events, evidence and
  failure fallback.

GPLv3. Original project: https://github.com/ballerburg9005/wikipedia-live-telnet

### Internet, news and scientific literature

The terminal now has a compact command landing screen (`:home`) and a
session-local, 50-command history. On cursor-capable character-mode ANSI
and VT52 terminals, Up/Down recall commands, Tab completes commands or a
history prefix, Left/Right edit, Ctrl-A/E move to the beginning/end and
Ctrl-U clears. Long commands scroll on a single physical line. On plain-text
and line-mode clients, `:history` selects a previous command and `:again`
repeats it. History is not shared with other users or written to disk.

- `:news AGI` or `:web AGI news`: news results. Selecting a feed headline attempts
  a readable publisher page, matching publisher-native RSS entry, or clearly
  identified related reporting, rather than treating a Google consent page as
  an article. Not all publisher sites provide readable text.
- `:feeds`: curated science and news RSS/Atom feeds; `:feed <URL>` opens a public
  feed and selects stories. Feed-provided article text is usable when a website
  blocks retrieval. Returning to results or links preserves the selection.
- `:pubmed artefin`, `:web artefin pubmed`, `:web pubmed artefin`: direct
  NCBI PubMed records (Europe PMC fallback) with authors, abstracts, PMID, DOI and
  open-access full-text links where available.
- `:paper 30853893`, `:paper PMC6396024`: open a known paper. Enter opens
  the link menu; choose "Read open-access full text (PMC)" to retrieve the
  open-access article text (bounded to 24,000 characters).
- `:science quantum error correction` / `:papers ...`: search Europe PMC,
  arXiv and Crossref. `:arxiv quantum error correction` searches arXiv directly;
  preprints are labeled as such. `:learn` offers basic science topics.
- The research assistant’s bounded tools also support actual literature searches.

Literature metadata is not medical advice and a preprint is not necessarily
peer-reviewed. The gateway does not bypass subscriptions, logins, access
controls, or consent challenges. A headline/excerpt and related coverage are
labeled as such when the original publisher cannot be read.

## Research network stations

A fictional public-access research node inspired by late-1970s / 1980s
online information services. No actual government affiliation or claim of
classified access. Everything is fetched from public sources.

At `Wiki>`:

    :brief                       Research dispatch board (AI, science, space)
    :market gold                 Gold futures, last seven trading sessions
    :market BTC-USD              Bitcoin/USD
    :market NVDA                 Stock quote chart
    :quotes                      Choose a symbol from the market wire
    :archive                     Browse text collections and search within one
    :kiwix computer science      Search the live Kiwix OPDS catalog
    :doi 10.1371/journal.pone.0087974
    :pdf https://arxiv.org/pdf/1706.03762
    :ai What is a Turing machine?

Market displays use actual observations from Yahoo Finance's public chart
endpoint, not model output. The service is unofficial and may be unavailable,
delayed or rate-limited; market values are informational. `d` displays the
latest available trading session (UTC); `v` (or `7`) returns to the last seven
trading sessions (stocks, metals, indices), or seven UTC calendar days for crypto. Dotted lines connect actual
observations (asterisks). Holidays and weekends may have no observations; metals are
futures, not spot quotations. `:web gold price` and known ticker price searches
route directly to this station. Markets never place trades.

Kiwix catalogs are shallow queries, with a date and description; the server
never downloads enormous ZIM archives. When its hosted reader is accessible,
search inside selected collections. Kiwix may present an access-confirmation
screen. For supported Stack Exchange and Wikimedia collections we instead
query the original project's API when the hosted archive is unavailable;
these results are explicitly identified as **live**, not archived snapshots.
Stack Exchange questions include an answer-list link, with accepted and voted
answers fetched through the public API.
Other collections may be catalog-only until a permitted reader is available.

`:doi` looks for openly accessible versions via Europe PMC and OpenAlex, with
Crossref metadata as a fallback (optional `OPENALEX_API_KEY` for larger quotas).
It does not integrate unauthorized copies or bypass a publisher paywall.
`:pdf` extracts text from a publicly downloadable PDF, including arXiv PDF
links. Files are bounded to 8 MiB, 40 pages, 100,000 text characters, with a
separate resource-limited Poppler process. Scanned PDFs have no OCR yet.
Paragraphs are conservatively reflowed without AI; page separators and apparent tables are preserved. ASCII/CP437 clients get readable transliterations of unsupported scientific characters; UTF-8 retains extracted Unicode. Equations, tables and figures may be incomplete and missing glyphs are not guessed.

### Conversation controls

`:ai question` starts a chat immediately, or `:ai` prompts for the first
question. The latest answer opens at its beginning. `h/l` or Left/Right
navigate pages, `Enter` asks a follow-up in the same conversation, `b` shows
the chronological transcript, `q` returns to the previous view, `w` returns
to the main console. During generation `c` cancels and `w` exits. Questions
and transcript are session-local, not persistent. At a question prompt,
`q` or `:back` returns, and `w` or `:wiki` exits. ANSI and VT52 profiles
support local history and line editing. Press `a` in a Wikipedia article to
start a contextual research conversation (also available in web pages, papers
and PDFs). The selected document is source [1]; follow-ups stay anchored to it.
Ask explicitly for web research if broader evidence is desired. When the free
provider is unavailable, the assistant extracts from the same document.

### Pictures and a second monitor / SSTV

Ordinary Telnet never sends binary images or SSTV tones. Press `i` in a
Wikipedia article for a list of actual illustrations, labeled by section and caption; supported
web pages show `i:pic` to select a discovered picture. `:image <public URL>`
shows a monochrome ASCII preview. Ordinary clients default to picture transfer
**off**. At the Wiki prompt, set `:pictures companion` when using the companion
proxy, or `:pictures capture` when intentionally capturing a receive log. Then
press `f` to send a printable, checksummed JPEG frame, `t` for a tiny frame,
or use `:frame <URL>` directly. `:pictures off` disables transfer again. The source
image is bounded to 4 MiB and resized to at most 160x120. The reduced JPEG is
capped at 12,000 bytes, usually much smaller; base64 adds about one third.
The frame is ASCII only, but is **intentionally opt-in** because it can be slow
on a serial connection. A capture log is required; screen scrollback may
truncate it. Capture mode waits for Enter; companion mode automatically returns to the same reader page.

On a companion PC or Raspberry Pi, save the terminal receive log and run
this receiver from the repository root:

    python tools/picture_receiver.py session.log picture.jpg
    python -m pip install Pillow pysstv
    python tools/picture_receiver.py session.log picture.jpg --robot36 picture.wav

The receiver verifies frame length and SHA-256, then optionally produces a
320x240 Robot36 SSTV WAV. Play that file near a phone SSTV decoder or feed it
to a second computer's audio input. This is *local audio*, not audio sent
through a Telnet socket. The user can also display the JPEG on a second monitor.
No custom modem or phone-line hardware is required. For an ESP32 composite
video terminal the same framed ASCII can be parsed on a separate UART/Telnet
client and rendered separately; that hardware client is not included.
The optional SSTV conversion requires `pysstv` on the companion only,
not the gateway container. Do not send tones through a live modem data link:
modems expect their own modulation. For real serial equipment use a serial
Wi-Fi modem or Telnet-to-serial bridge with a separate audio path.

### Access check

The access check asks a randomized small addition or subtraction question
(two attempts). The answer is not printed, so a bot cannot simply copy the
prompt. It does not defeat determined automated solvers and is not a strong
security boundary.
`captcha_disabled=true` is still available for private deployments. Public
Telnet is not encrypted, so never enter secrets or confidential information.

### Automatic second monitor (no capture-log handling)

The optional companion runs on your own **modern computer or Raspberry Pi**,
not on the public gateway. It is a transparent, loopback-only Telnet proxy
that extracts verified picture frames and replaces the base64 payload in the
terminal with a short receipt; regular Telnet negotiation, input and screen
controls pass unchanged. The companion monitor automatically displays the
latest picture. No additional port is exposed on the public server.

From the repository root:

    python tools/rnet_proxy.py

Open `http://127.0.0.1:2324` on the second monitor and connect your preferred
terminal to `telnet 127.0.0.1 2323`. It forwards to telnet.wiki.gd:23. One local
terminal session at a time. For other hosts use `--host` and `--port`.
At the Wiki prompt enter `:pictures companion`. In a picture preview press
`f` for the normal JPEG or `t` for the tiny image
(max 80x60, 3,000 JPEG bytes). `:tinyframe <URL>` works directly, too.
A tiny image's base64 adds about a third to the byte count; no binary escape
protocol is needed. A normal Telnet client without the companion still works with ASCII previews;
only intentional `:pictures capture` mode displays raw frames for offline decoding.

For the SSTV demonstration, install the optional companion dependencies:

    python -m pip install Pillow pysstv
    python tools/rnet_proxy.py --robot36

The local picture monitor offers a Play Robot36 button once the audio is
ready. Put a phone with an SSTV decoder near a speaker or connect a separate
sound input to the receiver. This is not a raw modem or radio implementation;
no audio is carried by the Telnet session. No images or audio are retained
by the proxy after it exits. It binds exclusively to localhost and does not
serve files or accept remote commands. This companion is designed for a
modern host; ESP32-native image parsing remains a possible later extension.

### Free AI and multi-architecture checks

If the free provider sends a rate-limit response, the gateway respects its
Retry-After interval (or briefly cools down if none is supplied). During
cooldown, live public-source retrieval continues without consuming another
model call. Extracts are clearly labeled; there is no invented substitute
answer. Press `s` on an answer to open the numbered source menu and read
sources without using AI quota. No paid fallback is enabled.

The container-architecture GitHub Actions workflow builds each of amd64,
arm64 and arm/v7, loads each image into the test runner, then runs offline
TCP terminal and media decoder checks. The ARM jobs use QEMU CPU emulation;
this does not represent full vintage computer or Windows 1 hardware emulation.
The workflow does not push images or need Docker Hub credentials.
