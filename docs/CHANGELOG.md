# NIC changelog

[README](../README.md) · [Test evidence](RETRO_TESTS.md)

## 1.2.28 — DOS Ethernet dual display and Substack
- NICNET.EXE links the official mTCP release with native C1 separate MDA/CGA support; existing packet-driver and MTCPCFG setups work without a modem. Published GPL corresponding sources, build recipe and CPU/network tests.
- Open Substack author URLs directly to their verified public newsletter RSS, honoring custom publication domains, dates and article links. No account or paid search required.
- Restored the PC-88 emulator assets omitted from the previous deployment; both emulator entry pages report unavailable assets rather than rendering blank screens.

## 1.2.27 — native retro hardware connectivity
- Explicit mTCP/compatible terminal graphics modes: Sixel and historical CompuServe RLE, sent natively over TCP Telnet without a modem or Base64 companion. No graphics escape codes unless explicitly enabled.
- Z80 CP/M Osborne 1 banked ACIA and CP/M 3 AUX serial backends; incremental bitmap Base64 decoding and lower-cost CRC on 8-bit CPUs.
- Offline physical serial test fixture for real cables/UARTs and known M1/CGA graphics. Native connection matrix distinguishes actual Ethernet, actual serial and emulator-only dial numbers.
- All fourteen custom binaries reproducibly rebuild; native CPU and modeled peripheral checks are not a physical-hardware certification.

## 1.2.26 — low-bandwidth navigation and emulator rendering
- Group rapid arrows and h/j/k/l movement on dumb, Osborne and redraw-only terminals; repaint once after roughly 400 ms of quiet (bounded to two seconds). Preserve Enter and other queued actions, and leave incremental ANSI/VT52 updates unchanged. Repeated buffered arrow sequences are also counted in line mode.
- Render the actual PCjs text framebuffer directly on the physical pixel grid, with stroke-preserving reduction when the monitor is narrower than its native raster. No browser-composited fractional second scaling; both IBM and Terminus character ROMs remain unchanged.
- Windows 1.01 lab: explicit serial mouse scale, stable movement accumulation, capture without a stale-coordinate jump, and relative fallback if pointer lock is unavailable. Link to the laboratory from both the main header and access directory.

## 1.2.25 — broader dated search fallback
- If an exact news search returns no matching records, retry with generic coverage qualifiers (such as "research" or "headlines") removed while retaining the actual subject. Use only dated, relevant results and identify the broader topic in the reader and AI evidence. No paid search or invented results.
- Reject oversized line-mode commands rather than executing a truncated count.

## 1.2.24 — counted navigation and emulator links
- Prefix h/j/k/l with a number for a single relative jump in text readers, article links, TOCs, image lists, search results and other selectors. Line mode also accepts repeated movement letters in one submitted command (jjjj + Enter); the terminating Enter is consumed. ANSI/VT52 same-page changes remain targeted.
- Market ranges now have immediate letter shortcuts d/v/b/m/s; the old 7/2/4/6 keys work with Enter so they cannot steal numeric movement prefixes.
- Both emulator entry pages redirect tracking/other query parameters to their canonical URL before PCjs loads, without enabling machine overrides. Add original Windows 1.01 Terminal instructions and counted-navigation tests.

## 1.2.23 — public wiki retrieval and legacy navigation
- Read public MediaWiki article APIs on Fandom and wiki.gg, including links, images and infobox facts; native site-restricted search and a bounded in-memory directory of reachable public wiki hosts; direct web failures identify HTTP, timeout or unsupported-content errors instead of saying the search returned no matches.
- Retain completed search-provider results when another provider stalls; support title-only results, prefer relevant lite-search results and require more complete coverage of multiword queries.
- Do not interpret repeated bare exit keys at the Wiki prompt as Wikipedia queries. Line-mode repeated q/w is one navigation command. Improve size and key-mode guidance, reserve footer space and verify navigation on short 20-, 40- and 80-column rendered screens.
- Existing incremental ANSI/VT52 selection refresh is preserved.

## 1.2.22 — Hacker News and feed reliability
- Native :hn front page, newest, Ask, Show, best, jobs and keyword search; read public comment threads and subthreads, shortcut c from linked articles.
- HN discussion fallback when the publisher page is blocked; no pretending the thread is the article.
- RSS safety checks distinguish actual XML declarations from HTML in CDATA (restores NASA news releases); real DTDs/entities remain blocked.
- Include METR research notes in the curated index and preserve stale feeds with a bounded retry delay after provider errors.

## 1.2.21 — actual observations in ASCII market charts
- Text market charts now use the same provider observations as picture charts: intraday hourly bars for 7/14/28-day ranges, five-minute session bars and daily bars for six months. Marks are actual samples, with no interpolated connectors or stale-price marks; overlapping samples share a cell. Comparisons retain both instruments' own samples and use A/B/*.

## 1.2.20 — 1981 default PC and improved reduced pictures
- PC-88 defaults to the 1981 MDA/CGA character ROMs and 1200 bps. Existing user selections are remembered.
- CGA t sends 160x100 instead of 80x50, including photos, charts and generated maps. It has a quarter of full-frame raw pixels, with native 2x expansion. Legacy 80x50 decoding remains supported.

## 1.2.19 — authentic dual-display PC laboratory
- Identical 4:3 cabinets, small margins, crisp device-pixel-aligned character cells, and selectable matched or period character-generator ROMs.
- Removed the browser-decoded WebP alternate receiver from PC-88. All pictures pass through the emulated COM1 and DOS CGA decoder; selectable 300–9600 bps rates configure the guest UART and line pacing. WebP remains available on the regular web terminal.

## 1.2.18 — compact results and clearer dual displays

- Search and science lists reserve a right-hand date column (MM/YY, /p for papers; year only when that is all the index supplies). Unknown dates stay blank.
- Broader web/news pool, sparse-result reference/news fallback and publisher-section article extraction; inaccessible publishers remain explicitly labeled as excerpts, not full articles.
- PC-88 dual-display link in the main header, padded CRTs, shorter/brighter MDA text and optional scanlines (off by default), genuine 8x14 Terminus glyphs and device-pixel-aligned MDA rendering. Native CGA full frames now use 320×200. Select high-color WebP before dialing for a browser-decoded alternate receiver, still clocked at 9600 bps (not native CGA).

## 1.2.17 — MDA + CGA dual-display PC laboratory

- Native 8086 NICDUAL.COM independently drives MDA ANSI text and CGA 320×200 4-color graphics; compact C1 packed raster, RLE, CRC and receive status.
- Browser runs the actual DOS executable inside PCjs with GLaBIOS, FreeDOS, 8250 serial modem, 360 KB boot disk and 9600 bps. Separate from the normal web terminal.

## 1.2.16 — native serial clients and receive indication

- Add self-contained compiled DOS, Intel 8080 CP/M, Apple II/IIe, Atari, Commodore 128/SwiftLink/Plus/4 and Oric Atmos serial terminal variants. Original C64 and Z80 clients retained; on 6502 targets the legacy wire decoder uses numeric ASCII constants independent of PETSCII/ATASCII charmaps.
- Graphics terminal shows receiving as soon as the frame header arrives, before decoding; corrupt and incomplete frames clear receive status.

## 1.2.15 — adaptive WebP color graphics

- Low data defaults to WebP: lossless generated graphics when they fit the same byte budgets, lossy compression for photographs and large frames. JPEG remains selectable; native retro modes and SSTV are unchanged.
- M1 is removed from normal menus and login hints; the existing 8-bit receiver protocol remains available by explicit legacy command.
- Checked WebP frames work with the browser, capture and split-link receivers.

## 1.2.14 — optional low-data baud simulation

- Low data retains its Direct/JPEG default but accepts every simulated line speed, without losing compact transport or changing graphics mode. Compact pacing batches smaller serial bursts to reduce frame overhead.

## 1.2.13 — hourly weather maps and instant mobile pictures

- Model-based hourly precipitation and cloud maps for the next 24 hours with optional wind-flow arrows, separate from observed radar.
- Low data defaults to immediate clean JPEG, with larger 320x240 normal and 640x480 huge source images and native high-resolution forecast maps. Robot-family SSTV remains selectable; Retro line keeps its SSTV default.

## 1.2.12 — low-data mobile terminal

- Optional compact WebSocket transport with byte counters and in-memory replay for brief connection losses. No commands are replayed.
- Low-data SSTV sends the verified small raster and synthesizes/decode signals locally. Retro line keeps server-originated live PCM, baud simulation, and native retro formats.
- Installable, offline-cached public application shell; no terminal data or contributions are cached.

## 1.2.11 — graphics monitor and reading during SSTV

- Numbered research terminal and simulated GRX/80 graphics ROM monitor,
  with the supported raster/SSTV formats and current receive mode.
- Browser companion renders the article body before transmitting a
  picture; navigation footer returns after the voice signal. Native
  capture/companion clients retain their original framing and menus.
- Clear contribution instructions, current OpenRouter free-tier quotas,
  a locally visible dedicated key, and / cancellation without Escape.
- Improved touch keyboard handling, retaining h/j/k/l, numeric selection
  and plain terminal line-mode navigation.

## 1.2.10 — native Singularity Index reader

- Public CSV exports for trend comparisons, unchanged indicators, current-year estimates and OpenRouter monthly tokens.
- Search reviewed indicators, access original sources, and browse through the existing keyboard-only reader.

## 1.2.9 — security and availability

- Bound raw Telnet admission and input, including incomplete negotiation; avoid retaining closed protocol objects.
- Harden public URL checks and block IPv6 transition destinations.
- Limit and deduplicate guestbook submissions and bound the read window.
- Refresh the image-decoding dependency and packaging tools.
- Document alternate TCP port 10023 where the operator publishes it.

## 1.2.8 — observatory and keyboard compatibility

- RainViewer radar observations with historical frames, range control, coverage mask and Natural Earth geography.
- Open-Meteo hourly wind/gust/precipitation chart and 15-sample regional wind map; contextual Windy link.
- Actual NASA/NOAA solar disk imagery with independent image availability.
- Continuous trading-time axis for single exchange securities; comparisons retain common UTC times and distinguish held quotes.
- Uppercase navigation, correct line-mode market range shortcuts, editable numeric selections, bounded pre-login negotiation, graceful disconnects.
- Research Terminal label; 86Box phonebook and no-carrier troubleshooting.

## 1.2.7 — native 8-bit graphics channel

- M1 1-bit raster, 80×50 / 160×100 / 320×200, CRC-16 and SHA-256 framing.
- Downloadable Z80 CP/M COM (portable bitmap disk save) and C64 PRG
  (native bitmap display), configurable serial ports and baud.
- Serial-to-Telnet relay with optional independent graphics serial port.
- Native parser, sim65 and actual COM Z80Ex emulation tests.
- Browser and companion display support for M1; existing SSTV remains default.

## 1.2.6 — station navigation and capture

- Draft cancellation via Escape/Ctrl+[/Ctrl+C or :cancel and explicit
  publish confirmation, including attachments.
- Raw market observations (o), native named-city weather forecasts, random
  Wikipedia exploration, and direct p/n navigation between web results.
- Retain public PDFs briefly in a bounded in-memory cache; send selected
  PDF pages immediately on Enter, preserve page-menu position.
- Private browser-local :donate mode (no external page form); only HTTPS
  carries credentials. Add :packet line profile and packet-relay guide.
- Publisher feeds for Qwantz, CommitStrip, Extra Ordinary, and Bug Martini.
- Optional browser phosphor, scanline and local screen/image capture settings;
  no extra command box or monitor buttons.

## 1.2.5 — caption accuracy and exchange-calendar charts

- Read the real creator's timestamped chapter notes when public captions are
  unavailable; clearly distinguish chapter notes from spoken dialogue.
- Check normal public transcript controls where exposed, without authentication
  bypass. Remove the invented ASMR fallback text.
- Add operator-supplied authorized VTT/SRT captions.
- Daily closing prices now connect across ordinary weekends and holidays;
  intraday comparisons distinguish stale last quotes with dashed strokes.
- Consolidated the command manual, graphics and SIP documentation, operator
  guidance and the release acceptance checklist.

## 1.2.4 — CRT keyboard and ASMR station

- Type directly into the browser terminal. Removed the redundant command
  input box and kept an invisible keyboard capture surface for touch devices.
- Added the Rapunzel ASMR upload feed, actual thumbnails and caption previews
  when accessible.
- Native ARM64: 123 Python and 10 Node tests passed. Real desktop Chromium and
  touch-input emulation passed login, direct typing and ASMR reading; graphics
  reception passed. Recent upload fetch returned 15 videos.

## 1.2.3 — data stations and high-quality comparison plots

- Publisher publication dates move to the article header.
- Native NOAA, AuroraWatch, Cloudflare Status, IODA and GDACS readers, with
  optional Cloudflare Radar and ReliefWeb credentials.
- Comparison charts retain actual timestamps and show gaps during market
  closure. Reserved cyan/orange palette colors survive Robot36 compression;
  x-axis dates use DD.MM.
- Removed the redundant arrow/navigation button bar in the browser.
- Optional HTTPS-only zero-credit OpenRouter contribution vault.
- Authenticated SIP host bindings with NAT support and rate limits. Bell 103
  software call passed login, access check and article selection through
  2,645 G.711 RTP packets; outside-OCI and physical ATA testing pending.
- 118 Python and 9 Node tests passed; the live feed tests and actual
  two-color Robot36 chart demodulation passed.

## 1.2.2 — document retrieval and dial-in

- Open-access literature search and DOI lookup through multiple indexes.
- Public RSS, Atom, JSON Feed, publisher feed discovery and source fallback.
- Live 300-baud Bell 103/V.21 modem bridge using Asterisk and SpanDSP.
- Aggregate metro boards, preserving legacy city posts; ordinary exchanges
  bypass AI spam classification.
- Market tick labels, multiple-period comparisons and actual high-quality
  intraday plots.
- xkcd archive by number and random, previous/next; SMBC feed.

## 1.2.1 — two-display station

- Default 9600-baud browser line; true Robot24/36/72 PCM demodulation and
  input suspension during the audio signal.
- Login graphics selection, GIF/PCX/JPEG and printable checksummed frames.
- Regional boards and classified exchanges with optional re-encoded image
  attachments; optional approximate IP geolocation suggestions.
- Friendly command history, detailed help and low-byte cursor updates.
- Separate voice SSTV lab.

## Earlier compatibility work

The historical Windows 1.01, DEC VT100 firmware and DOS Kermit emulation
results are preserved in [RETRO_TESTS.md](RETRO_TESTS.md). They should not
be mistaken for fresh physical-hardware verification.
