# NIC station manual

[Start here](../README.md) · [Graphics](PICTURES.md) · [Operator guide](OPERATIONS.md)

All commands below are entered at the `Wiki>` prompt. Enter any plain topic
name for Wikipedia. Enter colon commands to select another station. The
browser screen itself accepts keyboard input; click or tap it first.

## Reference, research and news

| Command | Function |
| --- | --- |
| `Osborne 1` | Open an article by topic |
| `:find Turing machine` | Choose from Wikipedia search results |
| `:web AI evaluations` | Search the web |
| `:web https://example.com/` | Open a public web address directly |
| `:wiby modem` | Search smaller, older and independent sites |
| `:news AGI` | Search reported developments |
| `:brief` | Quick research and news dispatches |
| `:feeds` | Browse the curated source index |
| `:hn`, `:hn new`, `:hn ask`, `:hn show`, `:hn best`, `:hn jobs` | Hacker News lists |
| `:hn search retrocomputing` | Search public Hacker News submissions |
| `:feed URL` | Open RSS, Atom, JSON Feed or advertised publisher feed |
| `:wire` | Network, research and observational dispatches |
| `:outages` | Internet disruption measurements from IODA or configured Radar API |
| `:incidents` | Cloudflare service incidents |
| `:disasters` | GDACS or configured ReliefWeb reports |
| `:solar`, `:aurora`, `:spacealerts` | NOAA and AuroraWatch UK observations/alerts |

Direct `:web` URLs use readable public HTML and supported native APIs.
Fandom and wiki.gg article URLs use their public MediaWiki parse API when
available. Search a particular wiki with e.g.
`:web site:good-pizza-great-pizza.fandom.com Iris`. After a successful visit,
its public hostname is temporarily indexed for site-name keyword queries.
A failed public URL reports its connection/HTTP/content failure;
a search excerpt is not a retrieved article. Search providers run within
bounded time budgets, so a failed provider does not erase completed results.
Sites requiring a login, disallowing the server, or returning only JavaScript
may still be unavailable.

When an exact news search produces no matches, NIC may retry without generic
coverage qualifiers such as "research" or "headlines", preserving the named
subject. Results are dated and identified as broader-topic coverage, not
exact research matches. Search remains entirely free; publisher access
restrictions and rate limits may still prevent full-text retrieval.

Hacker News is available both in the general search results and through its own `:hn` station. Enter opens the submitted URL, and c opens its HN discussion when available. Threads retain commenter names, reply depth, public timestamps and links; the text view is bounded, and selected comments can be opened as subthreads. If a submitted article cannot be opened, the terminal labels the discussion instead of claiming to have read the original. HN comments are user opinions, not independently verified reporting.

The curated index includes Hacker News, METR, LifeArchitect, Quanta, Nature,
EarthSky, Reclaim The Net, Steve Hsu, NASA and other sources. Search works
through a combination of providers, public feeds and a relevance index.
The gateway reads accessible publisher text and places a publication date
above it when the source provides one. If the original is inaccessible,
it may show a labeled feed excerpt, matching related coverage or an archive
link. An excerpt is **not** the complete article. Follow a public original
URL or try another query; login, paywall and consent controls are not bypassed.

Network disruption measurements do not establish the cause or extent of an
outage. Cloudflare's own service incidents are separate from global outage
monitoring. External services and feeds may be delayed or temporarily unavailable.

## Science and the library

| Command | Function |
| --- | --- |
| `:science quantum error correction`, `:papers topic` | Search literature across indexes |
| `:pubmed artemisinin` | PubMed citation and abstract searches |
| `:arxiv physics` | Preprint search |
| `:paper 30853893` | PMID, PMCID or arXiv identifier |
| `:doi 10.1371/journal.pone.0087974` | DOI lookup and accessible copies |
| `:oa paper title` | Search open-access literature |
| `:pdf https://arxiv.org/pdf/1706.03762` | Text extraction and original page images |
| `:learn AGI` | Study menu, with research, evaluations, preprints and other resources |
| `:library` | Browse original reference collections |
| `:archive Osborne` | Internet Archive books |
| `:archive https://example.com` | Wayback snapshots |
| `:kiwix computer science` | Optional archive catalog and available hosted text |

Literature lookup combines PubMed/Europe PMC, arXiv, Crossref and additional
open-access indexes. `:doi` does not bypass paywalls. Some records provide
only abstracts or bibliographic metadata. PDF text is reflowed without an
LLM, to avoid changing numerical values and chemical notation. Older
character sets receive transliterations; UTF-8 keeps supported Unicode.
Scanned PDFs have no OCR. Tables, figures and equations can be incomplete.
Press i for PDF page images or figures from accessible PMC articles.

The Kiwix station indexes archives and can point to related live projects;
it does not require the terminal to download ZIM files.

## Reading controls

| Key | Context |
| --- | --- |
| h / l, Left / Right | Previous / next page |
| j / k, Down / Up | Move menu or link selection |
| Enter | Open selection, open links or take the footer's action |
| Number then Enter | Select numbered result or jump to page |
| Number then h/j/k/l | Relative jump (e.g. 4j or 3l), one update |
| Repeated movement letters then Enter | Line mode only: jjjj moves four entries with one redraw |
| Rapid movement presses | Dumb, Osborne and redraw-only profiles group a burst of arrows/hjkl into one repaint after a brief pause; Enter and other actions are preserved. |
| t | Wikipedia table of contents |
| s, then d / f | Find text and jump between matches in Wikipedia |
| i | List images or preview the current still |
| f / t / g | Send selected image (full/tiny/huge) when offered |
| a | Ask about the current document |
| q / w | Back one level / Wiki prompt |
| r | Redraw current display |

The same letter can have a different action in another station. For example,
t means table of contents while reading Wikipedia and tiny picture in an
image-transfer menu. The footer is authoritative.

For a cursor-capable character-mode terminal, Up/Down recall prior commands,
Tab completes commands, Left/Right edits, Ctrl-A/E jumps to the line ends and
Ctrl-U clears input. History is session-local (up to 50 entries). On a plain
terminal use `:history` or `:again`. `:term` reconfigures your session,
`:home` or `:help` prints the directory, and `:morehelp` opens detailed
station help (for example `:morehelp pictures`). `:quit` disconnects.

## Research assistant

Try `:ai what is new this week in AGI?` or press a in a document. In a
document session, the current document provides the starting context and
follow-ups remain anchored to it. Explicitly ask for outside research if needed.
Normal research questions use a grounded synthesis call; explicitly request
in-depth research for a bounded additional source-tool round.

| Key | Action |
| --- | --- |
| Enter | Ask follow-up |
| b | Conversation transcript |
| s | Cited sources, if present |
| q / w | Back / exit |
| c | Cancel generation |

Answers depend on external free-model availability and can contain errors.
When inference fails or reaches a limit, the reader retains labeled evidence
extracts. Regular Wikipedia, scientific searches, market data and feeds
do not spend model calls. Conversations are session-local.

### Voluntary free-inference contribution

No AI-service account is required to browse. To contribute, connect via
[the HTTPS browser terminal](https://telnet.wiki.gd/) and type `:donate`
at Wiki>. AI research uses donated free requests when the main allowance
is exhausted. OpenRouter currently offers 50 free-model requests per day,
or 1,000 per day after a one-time $10 credit purchase (account-wide, limits
may change). The private local entry displays the dedicated key while
typing, so keep the screen private; it asks for explicit confirmation.
No key is sent to the Telnet service or included in Save text screen.
Use Enter to continue, and q or / to cancel the instructions;
a single / cancels key or receipt entry without needing Escape. Use a dedicated
OpenRouter inference key from https://openrouter.ai/settings/keys with
a credit limit of exactly $0, including BYOK usage. Choose your own
expiry (or no expiry). Do not use a primary key or create accounts to
evade provider quotas. The credential is encrypted at rest but the
operator controls the vault. Save the removal receipt; `:donate remove`
opens private receipt entry. Revoke at OpenRouter at any time.

Native Telnet clients only receive instructions; do not enter credentials
over an unencrypted Telnet or radio link. `:donate status` reports availability.


## Weather and observations

`:weather Berlin` (or any city, optionally with country) opens a location
chooser followed by current modeled conditions and a seven-day forecast.
The location is explicitly chosen; no precise address is inferred. Data comes
from Open-Meteo and is forecast data, not official severe-weather warnings.
`:solar` and `:aurora` cover space weather. `:random` retrieves a random
article directly from Wikipedia.

## Market wire

Examples:

```text
:market gold
:market BTC in EUR
:market BTC-EUR vs NVDA
:market BTC vs gold
:quotes
```

An exact asset query such as `:web bitcoin` also offers a market chart.
The data comes from Yahoo Finance's unofficial public chart endpoint, may
be delayed, and can be missing. Metals are futures rather than spot quotes.

| Key | Period |
| --- | --- |
| d | Latest observed day/session, with five-minute samples where available |
| v or 7 + Enter | Last seven trading sessions; calendar days for crypto |
| b or 2 + Enter | 14 calendar days |
| m or 4 + Enter | 28 calendar days |
| s or 6 + Enter | Six months |
| f / t / g | Transmit full, tiny or huge picture chart |
| o | Inspect dated provider observations and historical-series URLs |

ASCII charts use the same actual observations as the HQ graphics: five-minute bars for the latest session, hourly bars for 7/14/28-day ranges, and daily bars for six months where available. Each plotted star (or A/B marker, with * for overlap in comparisons) represents one or more real observations mapped to the character grid; no connectors or repeated stale quotes are plotted in ASCII. Multiple samples can be in the same character cell. A single exchange-traded security uses trading time: consecutive actual bars are equally spaced and unobserved (including market-closed) hours are omitted. Tick labels are actual observed dates, not interpolated timestamps. Press o to inspect the exact provider times and values. Comparisons normalize each instrument at its
first common time bucket and retain each asset's timestamps. The picture charts can show thin dashed last quotes during exchange closures or missing
intervals; solid strokes connect observations. In comparisons, daily-close picture plots connect adjacent
trading sessions across ordinary weekends and holiday weekends, without adding
any synthetic daily observations. Longer missing intervals remain distinct. The two colored traces survive SSTV encoding;
dates are DD.MM. Comparisons show percentage changes in the quoted currencies,
not equivalent currency values. The station does not place trades.

## Community boards and exchanges

`:board` opens a board chooser. `:exchange` opens classified exchanges
with the same regional structure. Examples: `:board global`, `:board EU`,
`:board DE`, `:exchange DE:rhine-ruhr`. Neighbouring cities are grouped
into practical metro areas, with country/province fallback. Larger regions
aggregate smaller boards. An optional approximate IP geolocation database
suggests an area; you can choose a different area manually.

Drafts can be discarded at every field, including during image upload,
with Escape (Ctrl+[), Ctrl+C or `:cancel`. Empty required fields cancel.
The final preview requires an explicit y to publish; Enter alone cancels.

Post announcements, or describe an offered and wanted item, a proposed
public meeting place and details. Posts and attachments are visible to other
readers; do not publish personal contact details, private addresses or
account information. Only suspicious spam is sent to the AI classifier.
Ordinary posts do not wait for human approval. The service does not handle
transactions or payments.

Optional picture attachments: from the project directory, prepare a bounded
JPEG with `python3 tools/board_image.py image.png`, paste the base64 during
composition when prompted, then finish with an empty line. The isolated
worker re-encodes the image. When reading a post press i, then f/t/g.
`:guestbook` opens the older guestbook.

## Comics and ASMR

`:comics` opens xkcd, Saturday Morning Breakfast Cereal, Qwantz / Dinosaur
Comics, CommitStrip, Extra Ordinary and Bug Martini. Use `:comics qwantz`,
`:comics commitstrip`, etc.; p/n cycles the publisher's recent strip feed.
`:comics 123` opens an xkcd number; `:comics random` chooses a strip.
Use p/n for previous/next, z for a random xkcd, i for the picture preview,
and f/t/g for transfer.

`:asmr` lists recent Rapunzel ASMR uploads from the official YouTube
channel feed; `:asmr ear` filters this list. Select a video, use p/n to
change video, i for its thumbnail, and f/t/g to transmit it. Public caption
previews are displayed only if the normal YouTube player or transcript
interface returns them. Video thumbnails and timestamps come from the
actual source; captions are never generated or invented. When captions
are inaccessible, the station can show publisher-provided chapter notes,
explicitly identified as chapters rather than spoken dialogue.

YouTube may expose the Show transcript button but refuse the actual
transcript from a hosting IP. If the video provides captions in your own
browser, open the original video and use **Show transcript** in its
description. Video/audio streams are not downloaded by the NIC. Operators may also supply
licensed or otherwise authorized VTT/SRT caption files using the
[caption directory](OPERATIONS.md#authorized-caption-files).

## Browser display and capture

The collapsed Display & capture section below the two screens provides green,
amber or white phosphor, scanline selection, and local downloads of the current
text screen or completed picture. No browsing history is saved by this feature.
In the web/feed result reader p/n changes articles directly without revisiting
the result menu. In public PDF page menus, Enter sends the current page if
graphics are enabled; f/t/g explicitly select the transmission size.

## Packet radio

`:packet` configures a native 40x16 ASCII line-mode terminal with graphics
off; `:packet 60x20` is a larger option. See the [packet guide](PACKET_RADIO.md)
for relay topology and efficient navigation.

## Connection and terminal troubleshooting

- Retro line defaults to 9600 baud and Robot SSTV; Low data defaults to
  Direct and WebP. Both have selectable baud rates before connecting.
  Click or tap the terminal screen to type; there is no separate input bar.
- During SSTV transmission the browser discards navigation keys until the
  carrier returns. Robot24/36/72 take about 25/37/73 seconds.
- Browser sessions have a 45-minute input-idle limit after configuration and
  a four-hour overall maximum. Direct Telnet defaults to one hour idle.
  Network failures may disconnect sooner.
- The arithmetic check is deliberately simple, with two attempts. It is not
  authentication or strong bot protection.
- Use `:term` to choose actual screen dimensions and a safe profile. If an
  ANSI/VT52 selection blanks the screen, try r, the corresponding
  `-redraw` profile, or `dumb`. Unsupported Osborne hardware remains
  plain-text unless its client negotiates ANSI or VT52 addressing.
- If the navigation footer is missing, use the actual visible text grid at
  login or in `:term` (try 80x16 or 40x12 for a small window); do not enter
  the pixel dimensions. On Windows 1.x or unknown clients try `dumb-line`,
  then Enter after each command. If keys are sent immediately, choose
  `dumb` instead. Use `4j` to move down four entries, `4k` to move up,
  or `3l` / `3h` to advance/return three pages, with only one redraw.
  In line mode, `jjjj` + Enter is equivalent to `4j` + Enter; use a
  separate Enter to open. In raw mode each single movement letter is
  independent. Numeric selection (`12` + Enter) is unchanged.
  `r` redraws the page. At the `Wiki>` prompt,
  q/w and repeated combinations are ignored rather than searched; use
  `:find Q` or `:find W` if you want those letters as article topics.
- ASCII is safest on unknown hardware. Latin-1, CP437 and UTF-8 are
  available for appropriate terminals. Use `-line` if the client only sends
  input on Enter. See the [vintage hardware report](RETRO_TESTS.md).

## Observatory

See [weather, wind, radar and solar images](OBSERVATORY.md). On arrowless terminals, use h/l paging, j/k selection, digits + Enter, q back and w exit. Uppercase navigation letters also work. In line mode terminate each command with Enter. Use :history or :again instead of arrow-key recall.

### Low-data mobile client

At [telnet.wiki.gd](https://telnet.wiki.gd/), select **Low data** (automatically
selected on phones) for compact binary terminal frames and an
RX/TX payload counter. Direct is the default, but all simulated baud rates are
selectable before connecting. For an actual slow link, use Direct to avoid
adding artificial delays. Choose WebP for compressed color pictures or None for text only. Robot
36 in this profile receives the same small verified GIF raster and generates
Robot 24/36/72 audio locally, then decodes that audio line-by-line. Choose
**Retro line** instead for the original server-generated audio stream. WebP, JPEG, GIF, PCX and no pictures remain available.

The public application shell can be installed from the browser's Add to Home
Screen/Install menu and cached for offline startup. Live research still needs
a connection to the NIC. No article, command, credential or donation is
persisted by the cache. Low-data sessions can reconnect after a brief
connection failure (up to 90 seconds server-side) with the same terminal
state, as long as this tab is still alive and the bounded replay window fits.
The client never retries a typed command; if it was interrupted, check the
visible screen before submitting it again. A reload or long disconnect starts
a new session. The byte counter measures WebSocket application payloads,
excluding HTTP, TLS and packet-radio overhead.

### Forecast maps

Type `:forecast city, country` or press **m** from `:radar` or `:weather`.
The hourly model maps show cloud fraction (gray) and hourly precipitation
(color, mm water equivalent), plus 10 m wind arrows pointing downwind. These
are coarse Open-Meteo forecasts, not extrapolated radar or official
warnings. Gray hatching denotes unavailable data. **p/n** change the valid
forecast hour, **z** changes map scale, **u** toggles the wind overlay, and
**i** previews the graphic. **f/t/g** send full/tiny/huge frames. On a
browser with an instant raster codec, subsequent timeline/scale/overlay
steps refresh the graphics monitor automatically after the first send.
Classic terminals, capture clients and SSTV retain explicit sends.
Low data defaults to adaptive WebP for immediate pictures; JPEG is still selectable. Select SSTV manually
for locally generated audio or switch to Retro line for live server PCM.
