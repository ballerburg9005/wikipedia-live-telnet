# NICNET — native DOS Ethernet dual-display Telnet

[Download NICNET.EXE](../bin/NICNET.EXE) · [SHA-256](SHA256SUMS) ·
[Upstream corresponding source](mtcp-2026-10-10-source.tar.gz).

NICNET is a modified GPL-3.0 mTCP Telnet (2026-10-10, commit
`7632b7fd176aace0e6a88d2ce3be449f966764ba`). It is a real 16-bit
8086/8088 DOS MZ executable, not a simulator or serial modem. The original
mTCP TCP/IP, DNS, Telnet negotiation, ANSI terminal and packet driver code
are linked into it. No separate TCP TSR or fictional dial number.

## Use on an existing mTCP system

Load the DOS packet driver for your Ethernet adapter (e.g. ISA NE2000,
3Com, Xircom parallel Ethernet) and use your existing mTCP configuration.
A DOS packet-driver-compatible SLIP/PPP connection can also use the same
interface; hardware-specific driver and modem setup is not included.
See [mTCP's documentation](https://www.brutman.com/mTCP/) for drivers,
DHCP, and static IP configuration. Example:

```dos
REM Example only: use your card's actual interrupt and IO address.
NE2000 0x60 3 0x300
SET MTCPCFG=C:\MTCP\MTCP.CFG
DHCP
MODE MONO
NICNET -dual TELNET.WIKI.GD 23
```

The configuration must use the packet driver's interrupt (e.g.
`PACKETINT 0x60`). For an alternate port use explicit Telnet negotiation:

```dos
NICNET -dual -sessiontype telnet TELNET.WIKI.GD 10023
```

Select 80x25, ANSI, ASCII and `companion cga`. Open a picture with i,
then f/t/g; t is reduced 160x100, f/g native 320x200. Screen 1 is the MDA
text console; Screen 2 receives actual four-color CGA pixels. Both use a
single TCP connection. The C1 frame parser suppresses the printable
payload and checks geometry, length and CRC before touching graphics RAM.
For a single-monitor computer omit `-dual`; use stock mTCP Sixel/RLE on a
compatible active color display or graphics none.

## Hardware cautions

Dual mode requires two genuinely independent cards: MDA-compatible text
(including compatible Hercules text mode) as primary, and an independent
CGA-compatible board at B800/3D4–3DA. It checks primary 80x25 MDA mode,
CGA retrace and CGA memory before enabling graphics. Do not assume one
EGA/VGA card or two outputs on a modern card provide independent adapters.
The second screen is overwritten; on exit it shows a closed-session text
status. Actual board-specific compatibility and available conventional DOS
RAM remain to be verified on physical machines; 512 KB or more is a good
starting point. For COM ports use [NICDUAL.COM](../bin/NICDUAL.COM) instead.

## Rebuild and tests

The source archive includes the exact upstream mTCP Telnet and library
sources used by this build, with its GPL license. The NIC source additions
and patch/build script are alongside this README. Open Watcom v2 snapshot
2026-11-01 is used (ARM64 Linux `arml64` or x86-64 Linux `binl64`).
[Compiler release](https://github.com/open-watcom/open-watcom-v2/releases/tag/2026-11-01-Build).

```sh
sha256sum -c SHA256SUMS
mkdir -p mtcp-upstream
tar xzf mtcp-2026-10-10-source.tar.gz -C mtcp-upstream --strip-components=1
export WATCOM=/opt/watcom
export INCLUDE="$WATCOM/h"
export PATH="$WATCOM/binl64:$PATH" # on ARM64 use $WATCOM/arml64
python3 build.py mtcp-upstream --output ../bin/NICNET.EXE
python3 test_wire.py
```

The standalone hardware fixture uses the same source and Watcom compiler
options; it executes actual 16-bit instructions with modeled CGA I/O:

```sh
mkdir -p hwtest
cd hwtest
FLAGS="-0 -ml -bt=dos -oh -ok -ot -s -oa -ei -zp2 -zpw -we -ob -ol+ -oi+"
wpp ../hardware_test.cpp $FLAGS -i=.. -fo=hardware_test.obj
wpp ../nicwire.cpp $FLAGS -i=.. -fo=nicwire.obj
wpp ../nicvideo.cpp -0 -ml -bt=dos -od -s -we -i=.. -fo=nicvideo.obj
wlink system dos option map option stack=4096 name hardware.exe file hardware_test.obj,nicvideo.obj,nicwire.obj
python3 ../test_hardware.py hardware.exe # requires Unicorn 2.0.1
```

The independent QEMU network test takes a bootable FreeDOS floppy, the
compiled NICNET.EXE, and a Crynwr NE2000.COM DOS packet driver. It uses
real FreeDOS / ISA NE2000 / TCP / Telnet and a private local test peer; it
does not contact the public NIC. See `qemu_network_test.py`.

Verified in December 2026: real FreeDOS packet-driver TCP, Telnet
negotiation, ANSI display and keyboard, single-adapter safety refusal;
the separately compiled 8086 device test verifies C1 raw and compressed
frames at every scale, exact CGA VRAM, MDA memory preserved and absent CGA
rejection. A combined physical MDA+CGA+Ethernet session has NOT yet been
tested. No physical-hardware certification is claimed.
