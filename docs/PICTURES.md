# Picture channel and Robot SSTV

[Back to the user guide](../README.md) · [Operator guide](OPERATIONS.md)

The gateway allows extremely small pictures alongside research text. An
unmodified Telnet client always starts in text-only mode.

## Text-only mode

In an article, press `i` to list illustrations by section and caption.
Choose one to see a monochrome ASCII preview. Supported web pages also
offer a picture menu. The console command `:image <public URL>` opens a
specific public picture. No encoded picture transfer takes place unless you
enable a picture mode.

## Two-screen demonstration

Use the [live browser demo](https://telnet.wiki.gd/) or its self-hosted
equivalent. It is a real Telnet session plus an independent picture receiver.
There is no simulated article or prerecorded picture. The browser chooses
the ANSI profile and enables companion mode automatically.

For a separate actual terminal, use a modern computer as a gateway:

```sh
python3 tools/rnet_proxy.py
```

Open [http://127.0.0.1:2324](http://127.0.0.1:2324) in a browser and connect
your terminal client to `telnet 127.0.0.1 2323`. The proxy forwards to
telnet.wiki.gd:23 by default; `--host` and `--port` select another trusted
Telnet server. One local terminal session is supported. Both local
listeners bind only to loopback; no public picture port is opened.

At the native login, choose `companion jpeg` for the separate monitor or choose
`capture jpeg` to save a normal terminal receive log. Select GIF, PCX, or
Robot36 instead by changing the format. Enter at the graphics prompt defaults
to text-only. Your TERM string does not advertise an image decoder; a modified
client can answer this prompt automatically. At the Wiki prompt you can change
the choice with `:pictures companion`. Open a Wikipedia article,
press `i`, select the desired image, and choose one of:

- `f` — normal reduced JPEG (up to 160×120 pixels, 12,000 bytes).
- `t` — tiny reduced JPEG (up to 80×60 pixels, 3,000 bytes).
- `g` — huge reduced JPEG (up to 320×240 pixels, 48,000 bytes).

The latest verified picture appears on the companion monitor. You return
automatically to the same text page. `:frame URL` and `:tinyframe URL` can
transfer a specific public image directly. `:pictures off` disables
transfer again. The source original is bounded to 4 MiB.

A vintage machine connected through a serial-to-Telnet bridge can use this
arrangement with the separate modern companion monitor. The included
proxy is not itself a serial modem; the serial transport, client and
hardware adapter are separate components. An ESP32 client could also
parse the documented frames into a separate display, but no ESP32-native
decoder is included.

## Capture logs and the wire format

If using a normal terminal with receive logging, enable `:pictures capture`
explicitly instead. The terminal displays an ASCII transfer and waits for
Enter before returning. Save the receive log (scrollback may truncate it).

```sh
python3 tools/picture_receiver.py session.log picture.jpg
```

The printable format is:

```text
BEGIN RNET-JPEG <decoded-JPEG-byte-count> <64-hex-SHA256>
<line-wrapped base64 JPEG data>
END RNET-JPEG
```

Other formats use the same structure with `WEBP`, `GIF`, `PCX`, `M1`, `R24`, `R36`
or `R72` in place of `JPEG`; the Robot tags wrap a reduced GIF raster
for a companion or voice bridge. The command-line capture extractor
shown above is the JPEG extractor; the live companion accepts all the
formats. This is a simple application-level transfer, not a real Telnet
binary or SSTV negotiation option. The receiver bounds frames to 96,000 printable bytes (48,000 decoded bytes in huge mode), checks
the decoded byte count, JPEG framing and SHA-256, and rejects malformed
or incomplete pictures. The companion filters out only valid complete
frames, preserving other text and normal Telnet control bytes.

Base64 adds approximately one third to the payload before header and line
break overhead. Even 3,000 JPEG bytes thus take roughly 34 seconds over
a 1200-baud 8N1 serial link (120 characters per second); actual transfers
vary in size. Choose tiny images or stay with ASCII previews on slow links.

## Optional local-companion SSTV

For a direct Telnet session, SSTV audio is generated locally on the companion,
never injected into the live modem data connection. The browser voice-line
mode described below is different: its bridge streams actual audio. This allows a phone SSTV decoder, second computer,
or separate audio path to receive a 320×240 picture.

```sh
python3 -m pip install Pillow pysstv
python3 tools/rnet_proxy.py --robot36
```

When a picture arrives, the local monitor creates a WAV and exposes a
play-audio control. Explicit `companion robot36` mode also creates the
appropriate Robot24/36/72 WAV automatically for t/f/g; `--robot36` requests
Robot36 audio for ordinary JPEG/GIF pictures. Place a phone running an SSTV decoder near
the speaker or connect a separate audio input. Alternatively, convert a
capture file offline:

```sh
python3 tools/picture_receiver.py session.log picture.jpg --robot36 picture.wav
```

The receiver uses Pillow and PySSTV only for this optional audio feature.
Ordinary JPEG reception/display needs neither package on the local proxy.
Pictures and audio are held in memory and not retained after proxy exit.
Do not play SSTV tones into an active ordinary modem's data channel;
modems use their own modulation. The WAV generation and digital receive
path have been tested, but acoustic decoding on actual vintage hardware
still needs real-device validation.


## Browser voice-line picture channels

The Retro line profile defaults to 9600 baud and Robot SSTV. Low data
defaults to Direct and WebP, with the same optional simulated baud rates.
Digital frame pacing simulates the original printable serial framing even
when the browser receives compact binary data. The native Telnet login defaults to none unless the
client explicitly negotiates a graphics channel. Choose the channel at
login or set `:pictures companion [webp|jpeg|gif|pcx|robot36]`; `:pictures off`
disables both frame transfers and the need for a graphics receiver.

| Key | SSTV mode | Scan dimensions | Signal including VIS |
| --- | --- | --- | --- |
| t | Robot24 color | 160×120 | 24.91 s |
| f | Robot36 color | 320×240 | 36.91 s |
| g | Robot72 color | 320×240 | 72.91 s |

Full resolution and chroma depend on the reduced source picture. Robot72
uses both color components on every line. The station sends a bounded
GIF inside RNET-R24/R36/R72 checked frames to the browser bridge.
The bridge converts that raster into phase-continuous 24 kHz, signed
16-bit PCM, with mild noise applied to the signal itself. It **sends the
PCM over the WebSocket in real time**. The browser does not receive or
decode a copy of the raster; it demodulates each arriving scan line or
line pair, while playing the tones through its speakers at low gain.
For browser article, PDF, market and observatory readers, the current
page body is restored before the voice signal begins. The navigation
footer is withheld until the scan and audio tail finish, so the article
can be read during transmission without an extra full redraw. Text input
is suspended during the voice interval; keystrokes are discarded.
The gain slider affects only the speaker, not the digital receiver.

The ordinary Telnet version carries the printable GIF/JPEG/PCX raster
frames. The local companion can produce the corresponding WAV. That is
the normal way to connect a modified serial terminal or a second image
display; the physical modem does not automatically pass voice SSTV.

Native raster formats include WebP, JPEG, GIF, and PCX. M1 (1-bit packed bitmap) is now legacy-only for the existing C64 and CP/M receiver binaries. J-92 is a station label,
not a new codec. GIF uses actual indexed GIF, PCX uses an 8-bit palette
and RLE. The None option disables the graphics monitor. Huge mode
allows up to 320×240 picture pixels and 48,000 decoded bytes; actual
dimensions depend on the source and compression. Press i on a public
PDF to list page images; PubMed records with publicly accessible PMC
articles can list figures. Market charts and bulletin-board attachments
also support picture transfer.

The [optional SIP laboratory](../tools/sip/README.md) provides real
8 kHz voice-band SSTV signals for a separately authenticated Asterisk
endpoint. Separate Bell 103 and V.21 extensions carry 300-baud text data.
Voice mode and modem-data mode are distinct calls: SSTV is not inserted into
an active modem carrier. Software loopback was tested; analogue reception
on an ATA, phone or vintage modem still requires physical-device testing.

For PDFs, the selected page is sent on Enter when graphics are enabled.
Use f/t/g for explicit sizes; the page menu retains its selected row so
other pages can be transmitted without reopening the document.
The browser's optional Display & capture section downloads a completed
received image as PNG, including actual demodulated SSTV pixels.

## Native 8-bit clients

Select `companion mono` for packed monochrome pictures. See the [native hardware and protocol guide](../clients/retro/README.md) for CP/M and C64 binaries, wiring, serial settings and the dual-port relay.

## Separate physical SSTV channel

For a real serial terminal, connected-mode packet node, or independent
voice/audio path, use the [split-channel gateway and audio receiver](SPLIT_SSTV.md).
The Internet-side relay strips the verified frames before the data link,
generates actual SSTV on a dedicated sound device and keeps text flowing.
A second computer can receive the waveform through its audio input and
convert grayscale to M1 for the existing C64/CP/M serial clients.

The browser's **Low data** profile uses the station's verified raster to
generate actual Robot-family PCM locally, then applies the same live
demodulator as the voice channel. This saves the raw PCM network transfer
while allowing a second external SSTV decoder to listen to the phone.
Choose **Retro line** for server-originated PCM on the wire, or a native
companion/SIP/radio client for physical modem/serial experiments. The
local browser audio path is explicitly labeled LOCAL SSTV.

For **Low data + WebP or JPEG**, `f` sends up to 320x240 pixels / 20 KB and `g`
sends up to 640x480 / 48 KB for source illustrations and original PDF
pages; a smaller source is not upscaled. The server may reduce
quality or dimensions to keep the byte budget. Wikimedia thumbnails are
requested at larger sizes when available, falling back to the original.
Hourly forecast maps and market graphs are rendered directly at 640x480 for
this large WebP/JPEG option; the underlying model and market observation
resolution is unchanged. Observed radar tiles and some other generated
charts retain their original resolution. Click a received
raster in the browser to enlarge it without another download. All Retro line graphics retain CRT scanlines; Low data pictures
have no scanline filtering. Audio noise is only part of the Retro line SSTV signal.

WebP uses bounded adaptive compression: generated maps and charts are
encoded losslessly at the requested size when they fit the frame budget;
otherwise lossy WebP is used. Source photographs use the smaller suitable
lossless or lossy encoding. Each frame is independently decodable, with a
verified length and SHA-256 digest; no previous image is required. The
companion protocol tag is RNET-WEBP. JPEG remains available for older clients.

## Native TCP Telnet graphics

The DOS mTCP Telnet program uses a normal Ethernet packet driver and TCP
connection, without our serial gateway. Its native graphics-capable
versions can request `:pictures companion rle` (CompuServe, monochrome)
or `:pictures companion sixel` (October 2026 release or newer). These
transmit the actual respective terminal escape graphics protocols, not
RNET base64 frames. Wait for the image to complete and press a key
locally in mTCP to restore the text screen. Opt in only on a compatible
color display; text-only clients should keep graphics off. The NIC's
MDA+CGA serial dual-monitor binary uses C1 and a real COM port. The native [NICNET.EXE](../clients/retro/mtcp/README.md) mTCP variant also decodes C1 over an ordinary packet-driver TCP connection into independent CGA memory.
