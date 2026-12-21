# NIC 8-bit terminal clients (1.2.7)

Two experimental native applications, with no network, JPEG or SSTV decoder
required on the old CPU. They receive text and a packed monochrome bitmap over
a serial connection. No TCP stack is included; use a Telnet-aware Wi-Fi modem,
serial-to-Telnet bridge or an actual modem connected to a suitable gateway.

| File | System | Graphics destination |
| --- | --- | --- |
| [NIC.COM](bin/NIC.COM) | Z80 / CP/M 2.2 (TPA through at least 5300h) | numbered PBM files written to the current drive |
| [NIC64.PRG](bin/NIC64.PRG) | Commodore 64 | VIC-II 320×200 high-resolution bitmap; F1 returns to the text screen |

[SHA-256 checksums](bin/SHA256SUMS). Source and reproducible build recipe below.

## Connect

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
4. Choose the actual dimensions, `dumb` terminal, `ASCII`, and
   **`companion mono`** at the picture prompt (or type
   `:pictures companion mono` later).
5. Open an article; press `i` and select an image, then `t` (tiny),
   `f` (full) or `g` (huge). Market charts and PDF pages use the same channel.

The bitmap is consumed by the client, not printed as Base64 on the terminal.
The C64 client retains the latest verified picture in memory; toggle it with F1.
CP/M uses Ctrl-] then S to save the latest verified image, C to configure
again, Q to quit; any other key resumes. On C64 F3 exits; cursor keys send
j/k/h/l. Press Enter for ordinary text entry.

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
  utility first. Port I/O is eight-bit; this does not support memory-mapped
  UARTs on CP/M. Some systems route the modem through BIOS AUX instead;
  those need a machine-specific adapter or future BIOS backend.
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
only over the second port. The text machine stays on the article.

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

On Debian: install `cc65 sdcc make gcc python3 libz80ex-dev` and run
`make clean && make test && make all` in this directory.

- Shared C decoder: native host and actual 6502 instruction simulation
  (sim65), including all three sizes, corrupt CRC and frame recovery.
- Actual SDCC-produced CP/M COM: Z80Ex executes it with modelled raw serial
  ports and CP/M BDOS, configures the UART, verifies an incoming image and
  checks every byte of the PBM disk records.
- C64 PRG compiles with cc65. The real KERNAL RS232, cartridge timing,
  VIC-II output, physical serial wiring, and exact Osborne/Kaypro board
  I/O layouts have **not** been verified on physical hardware. The test
  suite does not emulate a full C64. These are experimental builds; report
  machine/model, adapter, baud and symptoms on GitHub.
