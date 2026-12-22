# NIC native retro terminal clients

Experimental native applications for 8-bit and 16-bit systems. No network, JPEG
or SSTV decoder is required on the old CPU. All receive ASCII text; selected
clients also receive the legacy packed monochrome bitmap over a serial connection. No TCP stack is included in the serial programs; use a Telnet-aware Wi-Fi modem,
serial-to-Telnet bridge or an actual modem connected to a suitable gateway.

| File | System | Graphics destination |
| --- | --- | --- |
| [NIC.COM](bin/NIC.COM) | Z80 / CP/M 2.2 or 3 (TPA through at least 5300h; Osborne mode requires 6200h) | numbered PBM files written to the current drive |
| [NIC64.PRG](bin/NIC64.PRG) | Commodore 64 | VIC-II 320×200 high-resolution bitmap; F1 returns to the text screen |

| [NIC8080.COM](bin/NIC8080.COM) | Intel 8080 / CP/M | Text; independent graphics receiver |
| [NICDOS.COM](bin/NICDOS.COM) | 8086/8088 IBM-compatible DOS | Text; independent graphics receiver |
| [NICNET.EXE](bin/NICNET.EXE) | IBM-compatible DOS, existing mTCP packet-driver network, MDA+CGA | Native CGA on separate monitor with `-dual`; [Ethernet setup](mtcp/README.md) |
| [NICDUAL.COM](bin/NICDUAL.COM) | IBM-compatible DOS 8086/8088, separate MDA+CGA | Native 320×200 four-color CGA, MDA text |
| [NIC64SL.PRG](bin/NIC64SL.PRG) | C64 with SwiftLink | PBM disk capture |
| [NIC128.PRG](bin/NIC128.PRG) | C128 with SwiftLink | PBM disk capture |
| [NIC12880.PRG](bin/NIC12880.PRG) | C128, 80-column VDC, SwiftLink | PBM disk capture |
| [NICPLUS4.PRG](bin/NICPLUS4.PRG) | Commodore Plus/4 | PBM disk capture |
| [NICAPPLE.AS](bin/NICAPPLE.AS) | Apple II / II+ / compatible II series | PBM disk capture |
| [NICIIE.AS](bin/NICIIE.AS) | Enhanced Apple IIe | PBM disk capture |
| [NICATARI.XEX](bin/NICATARI.XEX) | Atari 8-bit, standard R: driver | PBM disk capture |
| [NICATARIX.XEX](bin/NICATARIX.XEX) | Atari XL/XE, XL R: driver | PBM disk capture |
| [NICATMOS.TAP](bin/NICATMOS.TAP) | Oric Atmos with ACIA | Text; independent graphics receiver |

[Serial SHA-256 checksums](bin/SHA256SUMS) · [NICNET checksums](mtcp/SHA256SUMS). Source and reproducible build recipe below.

## Choose the actual connection hardware

The NIC is a standard TCP Telnet server on **telnet.wiki.gd:23** (also
port **10023**). There is no required proprietary or hypothetical modem.
The serial binaries in this repository speak the terminal-side byte stream;
they do **not** contain an Ethernet driver or a TCP/IP library.

| What your vintage machine has | How to connect | Picture capability |
| --- | --- | --- |
| IBM PC/XT/AT or DOS compatible with Ethernet and DOS packet driver | [mTCP Telnet](https://www.brutman.com/mTCP/) | `sixel` (October 2026 or newer mTCP) or `rle`, monochrome on a CGA/EGA/VGA-compatible color display; no second-monitor support in stock mTCP |
| C64/C128, Apple II or Atari with a supported Ethernet adapter | [IP65 / Telnet65](https://cc65.github.io/ip65/) for its supported hardware | Normal Telnet text, graphics none (not the NIC custom serial binary) |
| Any system with an existing TCP/IP Telnet client | Connect using its normal hostname/port syntax | Text; only enable a graphics mode that the client actually implements |
| Serial-equipped system, including CP/M, C64, Apple II, Atari, DOS | Real RS-232/TTL interface with the appropriate level conversion, serial-to-Telnet bridge or Telnet-aware Wi-Fi modem | Native binaries below; normal software terminal also works in graphics-none mode |
| IBM PC with separate MDA + CGA and DOS packet driver | [NICNET.EXE](mtcp/README.md) | Text on MDA, color graphics on CGA over standard TCP |
| IBM PC with separate MDA + CGA | NICDUAL.COM on an actual COM port, coupled to a real serial-to-Telnet gateway | Text on MDA, color graphics on CGA |

### Direct DOS Ethernet (no modem)

Install the Ethernet card's DOS packet driver at its configured interrupt.
Use your existing mTCP configuration, or configure a new one with the
matching `PACKETINT` in the file pointed to by the `MTCPCFG` environment
variable. Run mTCP's DHCP client if your network uses DHCP, then:

```dos
DHCP
TELNET TELNET.WIKI.GD 23
```

Choose the actual text dimensions (usually 80x25), ANSI, ASCII, and
`sixel` or `rle` for a supported color display, otherwise `none`.
The NIC's Sixel stream uses monochrome mode-6-compatible graphics; RLE
is the historical CompuServe monochrome format (128x96/256x192). In mTCP,
wait for the image to complete, then press a key to return to the text
screen. The picture-specific command is `:pictures companion sixel`
or `:pictures companion rle`; `:pictures off` restores text-only mode.
Sixel requires a release with its Sixel implementation enabled (the October
2026 release restored it). RLE is the option for older mTCP graphics builds.
Neither mode is appropriate for MDA-only hardware or a plain terminal.
Our encoder is tested against the published formats and mTCP parser model;
we have not yet performed a physical DOS Ethernet session with those modes.

**For simultaneous MDA text and CGA graphics over Ethernet**, use
[**NICNET.EXE**](bin/NICNET.EXE), the mTCP-derived native program, with
exactly the same packet driver and configuration described above:

```dos
MODE MONO
NICNET -dual TELNET.WIKI.GD 23
```

Choose `companion cga`. This is a genuine single TCP connection; no
serial modem, adapter bridge or browser is needed. See [NICNET setup,
source, and compatibility tests](mtcp/README.md). NICDUAL.COM remains
the separate serial program. The `ATDT5550100` number is only the private
browser emulator gateway, never a real modem number.

## Connect via serial

1. Transfer the binary to the machine using your usual disk image, file
   transfer or SD-card workflow. The CP/M binary is a normal COM file (not an
   Intel HEX file); on the C64 use `LOAD "NIC64.PRG",8,1` then `RUN`.
2. Run the program and configure the serial hardware. Start at 300 or 1200
   baud, 8N1. The modem/bridge must use the same speed. Do not connect
   RS-232 voltages directly to TTL or C64 user-port pins: use the appropriate
   level converter and cable.
3. If using a Wi-Fi modem, dial the server as documented by the modem, e.g.
   `ATDTtelnet.wiki.gd:23` on a Telnet-aware modem. With the serial bridge
   below the server connects automatically.
4. Choose the actual dimensions, `dumb` terminal, `ASCII`, and graphics
   **none** for text-only use. For the legacy bitmap-capable clients explicitly
   enter `companion mono` (or `:pictures companion mono` later). This is
   a compatibility mode for the old binaries, not the recommended web codec.
   With an independent receiver choose the receiver's supported format instead.
5. Open an article; press `i` and select an image, then `t` (tiny),
   `f` (full) or `g` (huge). Market charts and PDF pages use the same channel.

The bitmap is consumed by the client, not printed as Base64 on the terminal.
The C64 client retains the latest verified picture in memory; toggle it with F1.
CP/M uses Ctrl-] then S to save the latest verified image, C to configure
again, Q to quit; any other key resumes. On C64 F3 exits; cursor keys send
j/k/h/l. Press Enter for ordinary text entry.

### Additional hardware builds

- **DOS:** run `NICDOS.COM`; select BIOS COM1–4, 300–19200 baud, 8N1, and
  optional CTS for transmit. No automatic receive flow control; start slow
  on a real PC/XT, especially with an unbuffered 8250. Ctrl-X or Escape opens
  the local menu; B sends Escape to the remote session, Q exits. The UART
  configuration is restored on exit.
- **8080 CP/M:** run `NIC8080.COM` on an actual 8080 or compatible Z80.
  Initialize the UART externally first; enter data/status port addresses,
  RX/TX ready masks and inversion masks as two-digit hex (see examples below).
  Ctrl-X/Escape, then B, sends Escape; Q exits.
- **C64 SwiftLink / C128:** use `LOAD "NIC64SL.PRG",8,1` or the matching
  128 filename, then `RUN`. Use the cc65-supported SwiftLink hardware and
  wired RTS/CTS. The C128 80-column binary switches to the VDC display;
  have the proper monitor connected. The original C64 binary remains the
  choice for its built-in VIC-II bitmap viewer or user-port serial adapter.
- **Plus/4:** load the PRG and run. Use the Plus/4 serial interface with
  suitable level conversion and RTS/CTS; this is not a C16 user-port build.
- **Apple II:** these are AppleSingle files, not raw binaries. Import with
  an AppleSingle-aware ProDOS disk-image tool, e.g.
  [AppleCommander](https://applecommander.github.io/), then BRUN the imported
  binary. Use an SSC-compatible interface; choose its slot (//c port is
  slot 2), and optional RTS/CTS. Use the enhanced build only on compatible
  hardware.
- **Atari:** load the XEX from a compatible DOS with the appropriate R:
  handler already installed (e.g. Atari 850 interface). Try the standard
  build first; the XL/XE-specific variant uses the XL serial driver.
- **Oric:** load the TAP on an Atmos with a supported ACIA adapter, using
  the normal tape loader (`CLOAD""`, then `RUN` if needed). Text only.

The new cc65 variants use embedded serial drivers, with no separate .ser
file. They offer 300–9600 baud; actual supported rates depend on the driver
and hardware. Except on Apple II, they require hardware flow control:
enable RTS/CTS on both endpoints. Ctrl-X or Escape opens the local menu;
S saves the latest verified bitmap to a numbered PBM on disk and exits
(Oric is text-only); Q exits. Navigate using h/j/k/l, particularly where
cursor keys are not available. These builds do not implement a native SSTV
demodulator; use a separate audio receiver or the gateway below.

### CP/M serial configuration

No machine-specific port addresses are assumed.

- 8250/16450-compatible: provide the base I/O port in hexadecimal and
  select the baud rate. The initialization assumes a **1.8432 MHz** UART
  clock and sets 8N1. It writes the UART registers, so select this only
  for a known compatible card/address.
- Custom / already configured: enter the data and status ports and the
  RX/TX ready masks and inversion masks as two-digit hex.
  Example for an already initialized 8251, if its data/status ports are
  10h/11h: `10 11 02 01 00 00`. Example for an initialized Z80 SIO
  channel with data/control ports 10h/11h: `10 11 01 04 00 00`.
  (These addresses are **examples**, not Osborne or Kaypro defaults.)
  Configure the USART/SIO clock and handshake with the machine-specific
  utility first. Custom port I/O is eight-bit.
- **Osborne 1:** choose option 3 in NIC.COM, only on the Osborne 1 with
  the documented bank-switched ACIA. Configure the serial line in the
  machine's SETUP utility first and use 300 or 1200 baud; this mode
  does not alter the ACIA configuration. The resident shim runs at
  6000h and requires the TPA/stack through 6200h or higher. Use the
  proper Osborne connector/level converter; do not assume the modem
  connector accepts RS-232 voltages. This backend has been exercised
  with a modeled Osborne banking/ACIA interface, not a physical Osborne.
- **CP/M 3 (Plus):** option 4 uses the standard BDOS AUXIN/AUXOUT
  readiness and data calls, so it avoids machine-specific I/O maps.
  Configure and map the actual serial device with CP/M 3's DEVICE utility
  first; the BIOS must implement the auxiliary status calls. The client
  rejects CP/M 2.2 for this mode, as its BDOS calls 7/8 are different.
  Tested using a modeled CP/M 3 BDOS. Use options 1/2 or your normal
  terminal software on other CP/M 2.2 machines.
- PBM uses the portable raw P4 layout. CP/M files are 128-byte records;
  the last record can contain padding after the bitmap. The client
  does not overwrite existing numbered images. View/convert a saved image
  using a PBM reader on a graphics-equipped computer.

### C64 serial configuration

- User-port option uses KERNAL device 2; 300/600/1200 baud. A real user-port
  RS-232 adapter with suitable level conversion is required. Start slow.
- ACIA at DE00 or DF00: choose only if your device really exposes
  6551-compatible data/status/command/control registers in that order.
  300–9600 settings assume a standard 1.8432 MHz UART clock; cartridges
  with twice the reference clock run at twice the indicated rate.
  This is polling, not a cartridge-specific interrupt driver.
- Native display uses VIC-II bank 3 with bitmap RAM at E000h and screen
  matrix at C000h. No REU needed. It assumes a normal standalone C64
  without an application occupying this RAM or cartridge mapping conflict.
  While constructing a picture or saving a disk file, pause input upstream
  if possible; these small clients have no background receive buffer of
  their own. Avoid navigating during such local operations.

## Two physical terminals, one Internet connection

Use a small Linux machine, Raspberry Pi or PC with two serial adapters.
Connect the text terminal to one adapter and an image-capable machine (running
one of the clients above) to the second. Configure appropriate levels and
independent serial speeds on both. The second machine waits in the terminal
client; it does not need to log in. The relay verifies the frame and sends it
only over the second port. The text machine stays on the article. Text-only recipients can use a separate image-capable machine or smartphone decoder.

```sh
python3 -m pip install telnetlib3 pyserial
python3 tools/serial_bridge.py --device /dev/ttyUSB0 --baud 1200 \
  --graphics-device /dev/ttyUSB1 --graphics-baud 1200 --cols 80 --rows 24
```

Omit the graphics port for a single serial-terminal connection. Add
`--rtscts` or `--xonxoff` only if the corresponding hardware/software
flow control is supported at both ends; separate graphics flags exist.
Select `companion mono` at server login. The relay negotiates Telnet for
the serial device, so the vintage software sees plain ASCII. Each graphics
frame is buffered before sending, with one pending image allowed; if the
graphics queue fills, request the dropped picture again. This is a digital
picture channel, not SSTV audio. Ordinary Telnet is plaintext.


## Two computers with an actual SSTV audio channel

The same binaries also work as receive-only graphics terminals, with
no Internet connection on the second vintage machine. The
[split-channel SSTV gateway](../../docs/SPLIT_SSTV.md) sends real audio
over an independent speaker/cable/radio path, while the first machine
continues to navigate the NIC over the data path. At the receiving end
`tools/sstv_receiver.py` demodulates the waveform into grayscale M1
and sends it to the second machine's serial port. No changes to the
COM/PRG files are needed.

## Physical hardware acceptance check

First validate the actual cable/adapter and client without relying on DNS,
Telnet negotiation or a remote image:

```sh
python3 -m pip install pyserial
python3 tools/native_serial_check.py --device /dev/ttyUSB0 --baud 300 --format text
# Bitmap receiver (e.g. C64 or Z80 CP/M):
python3 tools/native_serial_check.py --device /dev/ttyUSB0 --baud 300 --format mono
# Native dual-display DOS (match its configured baud):
python3 tools/native_serial_check.py --device /dev/ttyUSB0 --baud 1200 --format cga
```

Use a null-modem wiring arrangement appropriate to the serial adapter,
and start the client before sending. The fixture checks the real keyboard
return path and sends a known checkerboard or four-color test pattern.
Look at the hardware screen/saved PBM yourself; the tool cannot certify a
display it cannot see. If the fixture fails, do not debug Internet/Telnet
until the UART works. Then run the normal serial bridge and connect to the NIC.
With wired RTS/CTS support on both sides, use `--rtscts`. Do not enable
hardware flow control on an unconnected signal.

## M1 wire protocol

Printable ASCII framing, compatible with the existing RNET channel:

```text
BEGIN RNET-M1 <decimal payload length> <lowercase SHA-256 hex>
<base64, 12–64 characters per line>
END RNET-M1
```

Payload: bytes 0–1 ASCII M1; 2–3 unsigned width big endian; 4–5 unsigned
height big endian; 6–7 CRC-16/CCITT-FALSE big endian (poly 1021h, initial
FFFFh, no reflection or final xor; computed over bytes 0–5 followed by
bytes 8 onward). Remaining bits are row-major, most-significant bit first,
one means black. No padding between rows. The 8-bit clients check length,
geometry, CRC and header syntax (not SHA-256); the bridge/browser also check
the transport digest at the gateway.

| Key | Pixels | Payload | Approx. wire at 1200 baud (8N1) |
| --- | --- | ---: | ---: |
| t | 80×50 | 508 B | 7 sec |
| f | 160×100 | 2,008 B | 24 sec |
| g | 320×200 | 8,008 B | 93 sec |

These are ideal serial times, excluding download, terminal output, flow
control and rendering. At 300 baud multiply by four. No need to send
uncompressed audio or a JPEG decoder to the 8-bit CPU.

## Build and verification

On Debian: install `cc65 sdcc nasm make gcc python3 libz80ex-dev` and run
`make clean && make test && make checksums` in this directory. For the DOS
CPU test also install `python3-unicorn` and run `make test-dos`.

- Shared C decoder: native host and actual 6502 instruction simulation
  (sim65), including all three sizes, corrupt CRC and frame recovery.
- Actual SDCC-produced CP/M COM: Z80Ex executes it with modelled raw serial
  ports and CP/M BDOS, configures the UART, verifies an incoming image and
  checks every byte of the PBM disk records. Separate runs model the
  Osborne shadow ACIA and CP/M 3 AUX calls. The 6502 test also checks
  incremental Base64 reception before a line ends.
- The 8080-subset binary executes in Z80Ex with modelled raw serial ports
  and BDOS; the DOS binary executes in Unicorn x86 real mode with modelled
  BIOS and UART (transmit, receive, configuration and restore).
- All native cc65 platform variants compile; these have not been tested
  with their complete machine/peripheral emulators. C64 PRG compiles with cc65. The real KERNAL RS232, cartridge timing,
  VIC-II output, physical serial wiring, and exact Osborne/Kaypro board
  I/O layouts have **not** been verified on physical hardware. The test
  suite does not emulate a full C64. These are experimental builds; report
  machine/model, adapter, baud and symptoms on GitHub.

## IBM PC dual-monitor terminal (MDA + CGA)

[NICDUAL.COM](bin/NICDUAL.COM) is an 8086/8088 DOS serial program written
in assembler. It requires a real MDA-compatible text display and a separate
CGA-compatible adapter/monitor at the conventional addresses. **Do not run
it on a single-adapter machine.** Use MDA as the BIOS/DOS primary display,
e.g. `MODE MONO`, before starting. MDA is 80x25 text; CGA is a true
320x200, four-color RGBI bitmap, with a receive status before decoding.
No VGA, Hercules graphics, or 386 instructions needed.

1. Copy NICDUAL.COM to a DOS boot disk or hard drive. Run it; choose the
   COM port and baud (start at 1200 or 2400 on untested physical hardware).
   `NICDUAL.COM /A` uses COM1, 9600, 8N1 with no CTS.
2. Connect a Telnet-aware serial modem or `tools/serial_bridge.py` without
   a separate graphics port; choose 80x25, ANSI, ASCII, `companion cga`.
   Use h/j/k/l, Enter and the usual NIC keys. Ctrl-X then B sends Escape;
   Ctrl-X then Q exits.
3. Press i, select a picture and send with f/t/g. Tiny is 160x100 (four times the previous tiny pixel count). Full and huge are
   320x200, the genuine CGA resolution; native software scales tiny frames
   to fill the display. Text stays on MDA. Wired physical
   serial hardware and CGA timing remain experimental, especially at 9600.

[Boot the real PC in your browser](https://telnet.wiki.gd/dual). PCjs emulates
a 4.77 MHz 8088, separate MDA+CGA, 8250 COM1, 512 KB RAM, floppy, and Hayes
command modem. It boots FreeDOS/GLaBIOS and executes this very COM file.
Dial `ATDT5550100` (fictional local number; the fixed gateway connects only
to the NIC) or click Dial NIC. The emulator and gateway both use the selected rate (300, 1200, 2400, 4800 or 9600 bps; default 1200)
8N1. The emulator has a buffered serial implementation, so this is not a
claim that an unbuffered physical 8250 at 9600 works reliably. There is
no actual telephone charge or PSTN connection. The two emulated adapters load real character-generator ROM data: a matched Terminus-derived set (8x14 MDA and derived 8x8 CGA) or VileR's period IBM MDA/CGA reconstructions (default). The two cabinets have equal 4:3 viewing areas; the framebuffer presentation preserves crisp character cells and scanlines are optional. The IBM PC 5150 launched in 1981; the 9600 bps V.32 telephone modem standard dates to 1984. NICDUAL.COM is a modern executable developed specifically for the NIC, not an archived DOS application.

All graphics on the PC laboratory traverse the UART and are decoded by NICDUAL.COM into actual CGA video memory. Rate selection reboots the guest and enters its native COM port configuration menu; the guest itself sets the UART divisor. No browser-side WebP overlay or alternate graphics receiver is used. WebP remains available in the regular web terminal. No updated DOS binary is needed for full-resolution C1 frames.

C1 wire: `BEGIN RNET-CGA length sha256`, Base64, `END RNET-CGA`. Payload
starts with ASCII C1, scale 1/2/4, compression flag 0 raw or 1 PackBits-like,
big-endian CRC-16/CCITT-FALSE of the first four bytes plus raw packed
pixels. Four two-bit pixels per byte (MSB first), row-major. The four RGBI
colors are black, bright cyan, bright magenta, white. Compressed control
byte low 7 bits + 1 gives count; high bit selects a repeat of the next byte,
otherwise that many literal bytes. Native code validates CRC, dimensions,
length and payload; it expands bytes to the two hardware CGA banks.
Maximum raw picture is 16006 bytes; Base64 wire ~22 KB (~23 seconds at
9600), normally much smaller for charts. The reduced 160x100 frame is at most 4006 payload bytes (about 47 seconds at 1200 bps including Base64 framing), before compression; a full frame can take about three minutes. The decoder still supports legacy 80x50 frames.

Build: `make bin/NICDUAL.COM`, `make test-dual` (Unicorn models the
8086/8250 and checks actual MDA/CGA memory and controller writes). To build
the web lab, run `sh tools/build_dual_lab.sh` from the repository root.
Source and license details: [DUAL_PC_SOURCES.txt](../../docs/DUAL_PC_SOURCES.txt).
