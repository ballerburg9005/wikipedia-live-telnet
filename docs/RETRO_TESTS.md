# Vintage terminal compatibility

Live test: 20 December 2026, NIC 1.1.1 (server code `73551c0`).
This supplements the automated screen-model regression suite. No physical
machine or 86Box instance was used for these tests; the operating system
and original firmware themselves ran in hardware emulators.

## NIC 1.2.8 (21 December 2026)

- 147 Python and 13 browser/Node tests passed on the ARM64 candidate.
- Actual live-source test: RainViewer radar for Duisburg (no missing radar
  or coverage tiles), Open-Meteo wind and gusts, all 15 regional wind samples,
  all five NASA/NOAA solar image endpoints, and 50 observed STLD price bars.
- A real Telnet connection using 52x24, dumb-line, ASCII, M1 and **only
  uppercase letters, digits and Enter** completed the access check and
  weather radar/full frame, wind field/tiny frame, solar image selection,
  market range 7/full frame, Wikipedia search/TOC/next page and exit.
  Picture sizes, CRC and SHA-256 verified; no keyboard arrows used.
- Single-security trading-time charts connect actual bars; timestamped
  observations remain available via o. No synthetic overnight values.
- The reported NO CARRIER is from the emulated modem, not a received
  NIC screen. Both localhost and the public hostname responded on port
  23 on Syburg, including a non-negotiating client that received its banner
  after four seconds. This does not independently establish external
  ISP/86Box connectivity at the reporter's earlier attempt.

## NIC 1.2.7 native clients (20 December 2026)

- 138 Python tests and 13 browser/Node tests passed on the ARM64 server
  candidate, including the three M1 resolutions, SHA/CRC validation,
  fragmented frames, serial-relay framing and browser pixel decoding.
- Shared C decoder executed on host and sim65 (6502 instruction simulation);
  all three geometries, corruption rejection and recovery passed.
- The actual Z80 CP/M binary executed in Z80Ex, with emulated port I/O
  and BDOS calls. Custom UART setup, incoming frame and every PBM pixel
  written to disk records passed.
- The C64 binary compiled. Full C64 hardware/KERNAL and physical wiring
  remain untested; sim65 tests the shared decoder, not a full C64.
  See [native client guide](../clients/retro/README.md).

## NIC 1.2.1 recheck (20 December 2026)

- All 100 Python tests passed inside the deployed ARM64 image, including
  the plain-text, Osborne safe-mode and VT52/ANSI screen regressions.
  All nine browser/Robot receive tests also passed.
- The original DEC VT100 firmware was rerun against the live 1.2.1 service:
  login, table of contents, article paging, illustration selection and
  return to the command prompt passed. The selection change used 24 bytes.
- The Windows 1.01 PCjs test was attempted twice. In both attempts the
  guest Terminal application remained at its own “There is no phone
  number in the Phone Settings” confirmation dialog and sent no guest
  serial input. The gateway did send its login prompt. This is an
  inconclusive test-harness result, not a new successful guest test or
  a reproduction of issue #2. The previous successful 1.1.1 test is
  recorded below. Use `dumb` with ASCII and graphics `none` on Windows
  1.x; use `dumb-line` if the client buffers keys until Enter.
- Physical Windows-era machines, the 86Box reporter's exact setup,
  and the Osborne 1 have not been retested.

## Results

| Emulator / guest | Server settings | Live interaction |
| --- | --- | --- |
| [PCjs IBM PC XT, 8088 / EGA, Windows 1.01](https://www.pcjs.org/software/pcx86/sys/windows/1.01/ega/) (original TERMINAL.EXE) | COM1, 1200 baud, 7E1; 80x20, dumb, ASCII, none | Login and access check, search for Osborne 1, select contents with j/k, open article, next page, return to Wiki prompt: PASS |
| [PCjs DEC VT100, 8080](https://www.pcjs.org/machines/dec/vt100/) (original VT100 firmware) | 9600 baud, 80x24, ansi, ASCII, none | Login, table of contents, j/k selection, article, next/previous page, illustration list, j/k, back and exit: PASS |
| DOSBox 0.74-3, [MS-DOS Kermit 3.14](https://www.kermitproject.org/mskermit.html) (1995) | VT102, 9600 baud (7N1), emulated Hayes modem; 80x24, ansi, ASCII, none | Dial, login, contents selection, article, next/previous page, illustration list, selection and exit: PASS |
| 86Box / original physical Osborne 1 | Not yet tested | No claim of compatibility beyond the documented safe profiles |

PCjs emulates the computer or terminal hardware. A test bridge strips Telnet
negotiation and connects the emulated UART to the live gateway in both
directions. Keyboard events go through the guest keyboard; characters sent
by the guest serial port are forwarded to the server. Received data goes
through the emulated serial interface, not a browser text renderer. The
VT100 was configured at 9600 baud and the Windows terminal's COM1 divisor
was 96 (1200 baud). Screenshots below show guest video output.

### Windows 1.01

![Windows 1.01 Terminal reading the Osborne 1 article](retro/windows-101.png)

This addresses the clear-screen problem discussed in [issue #2](https://github.com/ballerburg9005/wikipedia-live-telnet/issues/2).
In original Windows Terminal, start with these login values:

    Terminal size: 80x20
    Terminal type: dumb
    Character set: ASCII
    Graphics channel: none

Select the actual size of the visible terminal window; 80x20 was used for
the tested EGA configuration. In Terminal, use the appropriate serial port
and modem/serial bridge. The test used COM1 at 1200 baud and 7E1, with the
original connection dialog confirmed. At the `Wiki>` prompt, type
`Osborne 1`, press Enter, move through the contents with j/k, choose
[Start] with Enter, use l/h to page, and w to return to the prompt.

The dumb profile deliberately does not use destructive or unrecognized
cursor controls. It scrolls by sending CR-LF lines and redraws a selection
rather than attempting cursor positioning. This is less bandwidth-efficient
than ANSI or VT52 addressing, but avoids assuming unsupported commands.
Use `dumb-line` if a modem client buffers navigation until Enter. Do not
select ANSI merely because the machine is an IBM PC.

### DEC VT100

![Original VT100 firmware displaying a changed illustration selection](retro/vt100.png)

The incremental selection update from the real service contained 24 bytes:
two marker edits and a cursor restoration. Other entries remained visible.
The live plain-text search/navigation comparison also contained **zero ESC
bytes** throughout the login, search result, selection changes, pagination,
and exit. Its selection update was 306 bytes for the sampled ten-item list.
The exact byte counts depend on the terminal width, line count and menu.

### MS-DOS Kermit

![Kermit 3.14 in DOSBox reading the second article page](retro/dos-kermit.png)

The period DOS Kermit executable ran directly inside DOSBox. Configure
DOSBox serial1 as an emulated modem, then in Kermit:

    SET PORT 1
    SET SPEED 9600
    SET PARITY NONE
    SET FLOW-CONTROL NONE
    SET TERMINAL TYPE VT102
    CONNECT

At the modem prompt, type `ATNET1` (Telnet negotiation), then
`ATDTtelnet.wiki.gd:23`. In the isolated test lab the actual server was
reached through its host-local port, not through the public DNS route.
Kermit reported 9600 7N1; the virtual modem's CONNECT message reported
57600, so this is not a measured physical 9600-baud wire-speed test.

Regular regression suites were also rerun: 90 Python and 7 JavaScript
tests passed.

## Reproduce and report

Use the relevant emulator with a serial-to-Telnet modem or bridge, or a
physical terminal. The test endpoint is `telnet.wiki.gd:23`. For an
unsupported terminal start with dumb/ASCII/none; for known VT100 terminals
use ansi. Start with `Osborne 1`, `:find Osborne 1`, and `:help`, then
exercise j/k, h/l, Enter, r, q and w.

Report the emulator/ROM/OS and client version, modem/serial settings,
selected NIC profile, dimensions, character set, query, and last visible
line. A photo or screenshot of the stuck display is especially useful.
Full hardware tests are separate from CI; the report does not certify
other Windows versions, Osborne hardware, or all modem configurations.

## NIC 1.2.0 regression update (20 December 2026)

- 100 Python automated tests passed on the Syburg arm64 candidate.
- Nine JavaScript tests passed, including sample-by-sample Robot24,
  Robot36 and Robot72 decoding and checks on signal timing and color.
- Real network Telnet login, help/board menus, Wikipedia reader and
  navigation passed on ANSI 80×24, VT52 40×16, Osborne 52×24 and dumb-line
  40×16 profiles.
- Tests use actual terminal wire profiles, deterministic emulator/parser
  tests and provider integration. They do **not** substitute for running
  original Windows 1.x Terminal or operating a physical Osborne computer.
- Live TLS WebSocket at telnet.wiki.gd: Robot24 delivered 1,195,680 PCM
  bytes (125 chunks) over 24.91 seconds; input during SSTV was discarded
  and text navigation resumed after carrier restoration.
- Live provider checks retrieved market data, Wiby and Internet Archive
  records, Hacker News articles, METR entries and LifeArchitect posts.
  A live AGI news question returned a cited answer from the configured
  free AI route.
- The separate loopback-only voice lab accepted a SIP digest-authenticated
  call and delivered PCMU RTP containing the expected 1900 Hz SSTV leader.
  This confirms actual voice transport, not analogue hardware decoding.

## NIC 1.2.5 regression update (20 December 2026)

- 127 Python tests and 10 JavaScript tests passed on the ARM64 candidate.
- Regression tests cover real observation timestamps, cryptocurrency weekends,
  dashed exchange last quotes, and continuity of six-month daily-close plots
  across ordinary exchange weekends, while preserving longer missing periods.
- Caption parser tests cover public caption metadata, transcript-control
  validation, source chapter labels, bounded cue formatting and authorized
  operator VTT/SRT files, including rejection of symlinks.
- The previous 1.2.4 candidate passed real Chromium desktop and touch-mode
  login, direct terminal input, ASMR selection and thumbnail reception.
- Earlier authenticated Bell 103 software dial-in passed the NIC login,
  access check and Wikipedia menu (2,645 RTP packets). Neither a physical
  vintage modem/ATA call nor original Windows 1.x Terminal has been certified.
- Live Yahoo Finance provider check: BTC-USD/NVDA 7-day comparison had
  153 and 36 actual observations, respectively, and 5 held-price intervals.
  The NVDA six-month chart had 127 observed daily closes in one continuous
  trading-close trace. Both native 320×240 GIF graphics were visually checked.
- The reported ASMR video `2IsTGiXHJhg` has 38 genuine creator chapter notes. YouTube refused
  anonymous captions from the hosting IP; the notes appeared with caption
  unavailability clearly marked. No generated dialogue remained.

## NIC 1.2.6 regression update (20 December 2026)

- 137 Python and 12 JavaScript tests passed on the ARM64 candidate.
- Board tests verify a discarded draft never calls the moderation or
  publishing function, including cancellation during exchange fields and
  image upload; explicit affirmative confirmation is tested separately.
- PDF fixture tests render the actual page with Poppler, exercise an SSTV
  raster and verify one download is reused. Terminal tests exercise Enter
  and direct action selection while retaining the PDF page list.
- Tests cover raw market observations, named-city weather data, random
  Wikipedia selection, Qwantz publisher links and direct feed navigation.
- Browser tests cover the private contribution control split across
  output chunks, the absence of the web form, and local capture settings.
  No live donor API key was used in testing.
- `:packet` is a native compact ASCII line profile. Real AX.25
  radio links or physical TNCs have not yet been tested.
- Live provider verification: Open-Meteo returned a named-city forecast;
  Qwantz, CommitStrip, Extra Ordinary and Bug Martini returned actual strip
  images and each received a bounded native-resolution Robot raster.
  A public 15-page arXiv PDF rendered two original pages using one cache entry.
- Deployed HTTPS Chromium smoke passed at the default 9600 baud: Ctrl+[ draft
  cancellation, masked private contribution (dummy text only; verified no
  secret sent over WebSocket), raw market audit view, PDF Enter-to-send and
  complete live Robot36 waveform decoding. The screenshot showed the actual
  scanned paper page on the separate graphics terminal.
- 390px mobile viewport used 40x16 by default; no horizontal overflow.

Repeat the opt-in live browser smoke with Node.js 22+ and Chromium:

```sh
NIC_URL=https://telnet.wiki.gd/ node tools/smoke_browser.mjs
```

It uses a dedicated test session, consumes public provider data, and waits
for a complete Robot36 audio transfer. It does not publish an announcement
or submit a contribution. Set CHROMIUM or NIC_SMOKE_ARTIFACTS as needed.

## 86Box modem: NO CARRIER

The [follow-up to issue #2](https://github.com/ballerburg9005/wikipedia-live-telnet/issues/2#issuecomment-7896151095) shows the modem returning NO CARRIER before the NIC banner. This differs from the original in-terminal screen clearing problem. Use the 86Box modem phonebook, verify Telnet emulation and turn off country/area-code prefixes. Example entry for the number shown in the report:

    18005558971 telnet.wiki.gd:23

Or dial ATDTtelnet.wiki.gd:23 directly. On dialers accepting digits only, the current IPv4 address can be written as 141147039097 (verify DNS first). Check port 23 from the host with telnet/netcat. A blocked or unmapped dial leaves the server unable to display any login text. See [86Box networking documentation](https://86box.readthedocs.io/en/stable/hardware/network.html). At login select dumb, ASCII, none; or dumb-line if Enter is required after keys. The exact guest setup still needs a retest.


## NIC 1.2.17: IBM PC dual-display laboratory

- Real-mode Unicorn harness executed NICDUAL.COM for each CGA scale
  (80x50, 160x100, 320x200), raw and compressed payloads, and rejected a
  corrupt CRC. Checked both interleaved CGA VRAM banks, receive text and
  unchanged MDA article. Build and checksum passed.
- PCjs 2.32 in headless Chromium booted the 360 KB FreeDOS floppy with
  GLaBIOS, 4.77 MHz 8088, 512 KB RAM, MDA and CGA installed. The DOS
  client dialed the public NIC via the emulated Hayes modem at 9600 bps,
  answered an actual subtraction access check, opened `:market BTC` and
  requested a huge chart with g. Observed the CGA text receive indicator,
  then actual graphics mode 4 and nonzero bitmap VRAM; image appeared
  about 12 seconds after receive started. MDA market article remained
  visible. This validates the VM path, not physical serial timing.
- 29 selected Docker regression tests passed (CGA, existing image formats,
  compact link, web demo, inline reader, monochrome and stations).

## NIC 1.2.27 native hardware audit (22 December 2026)

- Rebuilt all 14 published native binaries from their checked-in assembly
  and C sources in the ARM64 retro toolchain. Before changes, every binary
  matched its published SHA-256 exactly; updated binaries have new checksums.
- Actual Z80 CP/M executable passed three separate Z80Ex runs: generic
  port I/O, Osborne bank-switched memory-mapped ACIA (including normal
  bank restoration before BDOS), and CP/M 3 AUX status/data calls. Each
  test exercised bidirectional characters and compared the PBM disk records.
- Native host and sim65 (6502 instructions) verified all three M1 image
  geometries, corrupt CRC recovery and reception before the Base64 line
  terminator. All platform-specific cc65 binaries compiled.
- Actual 8080-subset binary passed modelled serial I/O and exit. Actual
  DOS/8086 COM passed 1200-baud UART transmit/receive, missing COM refusal
  and register restore in Unicorn. The real NICDUAL.COM executed each
  CGA size/compression mode in the same CPU emulator: verified both CGA
  banks, preserved MDA text, and rejected a corrupt CRC.
- 225 Python regression tests passed, including Sixel and CompuServe RLE
  byte-to-raster reconstruction and native physical-test-frame integrity.
  The Sixel check models the mTCP decoder, not a complete mTCP DOS machine.
- The offline physical serial fixture is available to owners of genuine
  hardware. None of the modeled-peripheral tests certifies a particular
  physical UART, cable, modem, graphics-card revision or CP/M BIOS.
- On the deployed ARM64 1.2.27 server, actual TCP Telnet login and BTC
  chart requests produced a 1,395-character Sixel and a 2,769-character
  CompuServe RLE raster. Both Telnet ports and the web version were
  checked after the live update. This verifies emitted bytes, not a
  physical packet driver or display.


## NIC 1.2.28 — network dual display and restored emulator

- Open Watcom 2.0 native ARM64 compiler built a 121,348-byte DOS MZ
  target using 8086 instructions and pinned upstream mTCP sources.
- FreeDOS in QEMU using Crynwr's real ISA NE2000 packet driver connected
  to a private TCP peer, negotiated Telnet, displayed ANSI text, sent
  keyboard data and refused dual mode on a single-adapter color console.
- Separate Watcom-compiled 8086 fixture exercised all six C1 scale/raw/RLE
  combinations in Unicorn: CGA I/O, both VRAM banks, preserved MDA,
  receiving status, invalid CRC and lack-of-adapter failure. Physical
  dual-adapter network operation remains unverified.
- Restored the PCjs JavaScript, GLaBIOS ROM, FreeDOS disk and character
  ROMs to the live 1.2.27 demo after discovering missing deployment assets.
  Chromium loaded the live tracking-parameter URL, powered both video
  adapters and reached the native NICDUAL.COM modem prompt.
- Substack profile discovery tests check author identity, custom
  publication domains and real RSS entries; missing assets and feeds
  give explicit diagnostics instead of bogus pages.
