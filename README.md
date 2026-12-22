# Wikipedia Live Telnet
**WIKI TELNET NIC 1.2.28 — Network Information Center**

An information network for vintage computers, DIY terminals, serial bridges and
modern Telnet clients. Explore encyclopedias, scientific literature, research
dispatches, market data and archives through an ordinary text terminal. The
gateway handles modern HTTP, TLS and data APIs, leaving the terminal to do what
it was built for: display characters.

## Connect

| Interface | Address |
| --- | --- |
| Browser terminal + graphics monitor | **[telnet.wiki.gd](https://telnet.wiki.gd/)** |
| CGA + MDA dual screen DOS version | **[telnet.wiki.gd/dual](https://telnet.wiki.gd/dual)** |
| Windows 1.01 Terminal test | **[telnet.wiki.gd/win1](https://telnet.wiki.gd/win1)** |
| Raw Telnet | `telnet telnet.wiki.gd 23` (alternative: `telnet telnet.wiki.gd 10023`) |
| SIP audio laboratory | `telnet.wiki.gd:5068` (UDP, credentials required; [setup](tools/sip/README.md)) |

### Native serial clients (8080, Z80, 6502 and 8086)

[Download all compiled clients and read the hardware guide](clients/retro/README.md).
The native lineup includes CP/M (8080 and Z80), DOS (8086/8088), C64,
C128, Plus/4, Apple II/IIe, Atari 8-bit and Oric Atmos. The original C64
client displays bitmaps directly; compatible builds can save the optional
legacy packed bitmap as a PBM file. Text-only machines can use a separate
SSTV or digital graphics terminal via the serial relay.
None of these serial binaries requires a vintage TCP stack; they require a
compatible serial adapter/modem or the provided serial-to-Telnet relay.
They are experimental hardware builds. The Z80 binary also includes
specific Osborne 1 and CP/M 3 AUX serial backends.

**Already networked DOS?** Use your normal packet driver and mTCP.
[Download NICNET.EXE](clients/retro/bin/NICNET.EXE) — a native mTCP-derived
Telnet with simultaneous MDA text and CGA pictures using your ordinary
mTCP configuration. Run `NICNET -dual TELNET.WIKI.GD 23` on a genuine
dual-adapter PC. [Ethernet setup and test notes](clients/retro/mtcp/README.md).
For single-screen DOS, stock mTCP supports Sixel (recent release) and
CompuServe RLE. NICDUAL.COM is still the separate serial option. No
imaginary modem is needed on physical Ethernet hardware.

### AI indicators

Use `:index` to browse the Singularity Index public datasets, or `:index tokens` for monthly OpenRouter observations. Search specific indicators with `:index <topic>`. The original data sources and publisher caveats remain linked.

### Observatory

- `:weather NY`: forecast, wind direction/gusts, current model conditions. Press `i` for radar, `u` for wind, or `m` for forecast maps.
- `:radar Madrid, Spain`: RainViewer precipitation observations; `p/n` older/newer frame, `z` scale, `m` forecast maps.
- `:forecast Berlin`: next 24 hours of modeled cloud cover, hourly precipitation and wind arrows; `p/n` time, `z` scale, `u` arrows.
- `:wind Madrid` or `:windy Madrid`: hourly Open-Meteo wind and gusts, precipitation chart and `m` regional wind field; direct Windy map URL.
- `:solar`: NOAA GOES measurements plus NOAA SUVI and NASA SDO solar disk imagery. Press `i` for the image list.
- All graphics support `f/t/g` if enabled and a text preview otherwise. No arrow keys required. [Observatory details](docs/OBSERVATORY.md).

### Browser

Choose the screen size, graphics channel and line speed before connecting.
**Retro line** defaults to **9600 baud / Robot36 SSTV**. **Low data** (phone default) defaults to Direct and adaptive WebP; all line speeds remain selectable for modem simulation. Choose Direct on a genuinely slow connection to avoid additional artificial delays. Optional Display & capture
settings below the screens change phosphor color, toggle scanlines, and save
the current text or received image locally. Click **Connect**, then
click or tap directly on the terminal screen and answer the arithmetic check.
There is no separate command input box. Type an article name or a station
command at `Wiki>`.

### Native terminal

```sh
telnet telnet.wiki.gd
```

At login, choose the actual screen size, terminal profile and character set.
For an unfamiliar machine, including Windows 1.x Terminal, start with
`dumb`, `ASCII`, graphics `none`. Use `ansi` for a known VT100-compatible
client, or `vt52` for a VT52. Append `-line` if keys are buffered until Enter.

No account is needed for ordinary browsing. Telnet is plaintext: use the
HTTPS browser terminal's private `:donate` mode for voluntary API-key
contributions. Never paste a key into raw native Telnet.

## Station directory

| Try at the prompt | Station |
| --- | --- |
| `Osborne 1`, `:random` | Wikipedia; any article or surprise article |
| `:web quantum computing` | Search the web, or enter a public URL |
| `:brief`, `:feeds`, `:wire` | News, curated feeds, research and network dispatches |
| `:hn`, `:hn new`, `:hn ask`, `:hn search topic` | Hacker News stories, original articles and native discussion reader |
| `:science quantum error correction` | Scientific literature, PubMed and open research |
| `:pubmed artemisinin`, `:arxiv physics` | Dedicated literature databases |
| `:doi 10.1371/journal.pone.0087974` | Find accessible paper versions |
| `:pdf https://arxiv.org/pdf/1706.03762` | Read a public PDF; press i for page images |
| `:learn AGI`, `:library`, `:archive Osborne` | Study, research collections and archives |
| `:market BTC in EUR`, `:market BTC vs gold` | Market observations and comparative charts; o displays raw data |
| `:weather Berlin`, `:solar`, `:aurora` | Local forecast and space-weather stations |
| `:ai What is a Turing machine?` | Research assistant; press a inside a document for context |
| `:board`, `:exchange` | Bulletin and classified exchange boards |
| `:comics`, `:asmr` | Webcomics and an ASMR video still/text station |
| `:packet` | [Packet-radio and low-speed line-mode profile](docs/PACKET_RADIO.md) |
| `:donate` | In-terminal HTTPS-only free-key contribution mode |
| `:help`, `:morehelp` | Command directory and detailed manual |

**[Complete command reference and reading guide](docs/USER_GUIDE.md)**

### Navigation

| Key | Action |
| --- | --- |
| h / l or Left / Right | Previous / next page |
| j / k or Down / Up | Move selection |
| Enter | Open selected item or take the displayed action |
| q / w | Back / return to the prompt |
| r | Redraw |
| p / n | Previous/next search result within a web/feed reader |
| i / a | Images / ask about the current document when available |

Counted navigation works in each reader and list: **4j** moves four
entries down, **3k** moves three up, and **5l** advances five pages.
Numbers followed by Enter still select an absolute item or page.
On a terminal set to `dumb-line`, type `jjjj` or `4j` then Enter
for one redraw; another Enter opens the selected item. On `dumb`,
`osborne` and redraw-only terminals, quick successive j/k/h/l or arrow presses
are grouped into one repaint after a short pause. ANSI/VT52 terminals with
cursor addressing keep immediate targeted updates.
The footer lists the keys available on each screen. On cursor-capable
terminals, Up/Down recall prompt history and Tab completes commands.
On plain-text terminals, use `:history` or `:again`.
`:help` prints the directory and immediately returns to the prompt.

![Original DEC VT100 firmware displaying a NIC illustration menu](docs/retro/vt100.png)

*Original DEC VT100 firmware emulation. See [the compatibility report](docs/RETRO_TESTS.md) for the exact test setup and limitations.*

## Graphics terminal

The second monitor receives illustrations, PDF pages, graphs
and comic stills. In the web terminal, open `Osborne 1`, press i, select an
illustration and press t, f or g. On a PDF page list, Enter sends the
selected page directly when a graphics channel is enabled. With Robot SSTV, the actual audio signal
is transmitted and decoded progressively while text input pauses.

| Key | Robot mode | Scan size | Transmission |
| --- | --- | --- | --- |
| t | Robot24 | 160 × 120 | ~25 s |
| f | Robot36 | 320 × 240 | ~37 s |
| g | Robot72 | 320 × 240 | ~73 s |

In Low data WebP or JPEG, f sends up to 320x240 and g up to 640x480 for supported source images, PDF pages, forecast maps and market graphs (48 KB maximum). Click pictures to enlarge them. JPEG, GIF, PCX and SSTV remain available. M1 remains a legacy-only receiver protocol (not a menu item). Choose **None** to hide the graphics
monitor. Ordinary Telnet terminals default to text only and support
monochrome previews; they do not have to understand image data.

For a separate monitor on a modern computer or Raspberry Pi:

```sh
python3 tools/rnet_proxy.py
telnet 127.0.0.1 2323
```

Open [127.0.0.1:2324](http://127.0.0.1:2324) on the graphics display.
Choose `companion jpeg` or `companion robot36` at the native login, or switch
with `:pictures companion robot36` at the prompt. The companion intercepts
checksummed picture frames without printing their base64 in the terminal.
See the [picture protocol and serial integration guide](docs/PICTURES.md).

For a real radio or serial station, the [split-channel SSTV relay and
second-computer receiver](docs/SPLIT_SSTV.md) intercept pictures before
the slow text link and transmit actual SSTV on a separate audio path.
A phone can decode the signal directly, or a separate Pi/PC can demodulate
it into M1 for the CP/M or C64 serial display. Text remains active during
transmission; no SSTV tones are injected into an ordinary data modem.

## Dial-in and vintage hardware

The optional SIP laboratory uses actual Bell 103 and V.21 modem tones
through G.711 and Asterisk, not a simulated connection. It also offers
separate SSTV audio test calls. There is no public telephone number or
PSTN trunk. Ask the operator for SIP credentials.

The live gateway has been exercised on original Windows 1.01 Terminal,
DEC VT100 firmware and DOS Kermit in emulation; the tests were conducted
on earlier releases. Modern regression tests cover ANSI, VT52, Osborne
safe mode, narrow displays and line-mode input. Physical Osborne hardware,
the exact 86Box Windows configuration and an external ATA/modem connection
still need validation.

- [Hardware compatibility and test evidence](docs/RETRO_TESTS.md)
- [SIP connection and hardware setup](tools/sip/README.md)
- [Quick acceptance test checklist](docs/NEXT_RELEASE.md)

## Self-host

One gateway container handles ordinary Wikipedia, web, feed and literature
browsing without an API key. There is no Ollama container or GPU requirement.

```sh
git clone https://github.com/ballerburg9005/wikipedia-live-telnet.git
cd wikipedia-live-telnet
docker compose up --build -d
telnet 127.0.0.1 8023
```

Set `TELNET_PORT=23` to use the standard port. For AI, supply your own
OpenRouter key locally in the environment or a private `TELNET_CONFIG`
file; do not commit it. The optional HTTPS browser bridge and SIP lab
run separately.

The [operator guide](docs/OPERATIONS.md) covers configuration,
multiarchitecture builds (AMD64, ARM64 and ARMv7), deployment, data
persistence, HTTPS, API limits, graphics and regression tests.

## Project notes

- [Changelog](docs/CHANGELOG.md)
- [Original demonstration video (older interface)](https://github.com/user-attachments/assets/06e80101-9ac3-493f-93f4-ce9fd2995af7)
- [Report an issue](https://github.com/ballerburg9005/wikipedia-live-telnet/issues)

For a display problem, include the client, hardware or emulator, profile,
screen dimensions, character set, command and last visible line.
GPLv3. Contributions welcome.


**Dual-display PC laboratory:** [boot PC-88, an emulated IBM PC 5150 with MDA+CGA and FreeDOS](https://telnet.wiki.gd/dual) or [download NICDUAL.COM](clients/retro/bin/NICDUAL.COM). All images traverse the emulated serial adapter at the selected 300–9600 bps rate (default 1200, with historical era labels) and are decoded by the real-mode DOS client into CGA video memory. Choose matched Terminus-derived character ROMs or period IBM MDA/CGA glyph reconstructions (default) before dialing. Use t for an economical 160x100 frame or f/g for full 320x200. Toggle CRT scanlines independently. WebP is available on the separate regular browser terminal, not the DOS laboratory.

<img width="1904" height="758" alt="1797902036" src="https://github.com/user-attachments/assets/c07f2152-bae5-49b9-a6ab-1c83382f34bf" />

<img width="1903" height="761" alt="1797902004" src="https://github.com/user-attachments/assets/2a5c37e0-5041-4e97-a0e3-0edbef0c07fc" />

**Windows 1.01 laboratory (1985):** [boot the actual Windows Terminal guest](https://telnet.wiki.gd/win1), configure COM1, and dial `ATDT5550100`. Unlike the DOS lab, this modem bridge does not supply NIC terminal settings automatically. Original IBM ROMs and the PC DOS / Windows disk are fetched by the browser from the PCjs preservation archive; this repository does not contain those files.

<img width="1236" height="818" alt="1797937319" src="https://github.com/user-attachments/assets/65c462d7-29f6-4f04-9e1e-d21b8df36536" />
