# Wikipedia Live Telnet / MULTIVAC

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

    docker buildx build --platform linux/arm64,linux/amd64,linux/armhf --push \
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
- `:ai`: enter MULTIVAC question mode; `:wiki` returns to Wiki.
- `:term`: reconfigure the terminal without reconnecting.
- `:guestbook`: use the guestbook, stored persistently under /data by Docker.
- `:help`, `:quit`.

Article navigation: h/l previous/next page, j/k select links or TOC
rows, Enter follows a selected link, number + Enter jumps to a page or menu
item, t opens TOC, s searches within article, d/f navigate matches, q returns
a level, w returns to Wiki, a asks MULTIVAC about the article.
During AI generation q cancels, c clears, w exits. The full response is
paginated on every terminal. Very long link labels remain readable plain text.

## MULTIVAC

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

    python -m pip install -r telnet-server/requirements.txt -r tests/requirements.txt
    python -m unittest discover -s tests -v

The suite uses real local TCP Telnet connections, offline Wikipedia/search
fixtures, in-process MULTIVAC and provider-failure tests, and pyte VT100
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
- `multivac.py`: integrated free-model client, structured events, evidence and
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
- MULTIVAC's bounded research tools also support actual literature searches.

Literature metadata is not medical advice and a preprint is not necessarily
peer-reviewed. The gateway does not bypass subscriptions, logins, access
controls, or consent challenges. A headline/excerpt and related coverage are
labeled as such when the original publisher cannot be read.
