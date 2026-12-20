# Picture channel and Robot36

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

Use the [live browser demo](https://syburg.my.to/telnet/) or its self-hosted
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

This is a simple application-level transfer, not a real Telnet binary or
SSTV negotiation option. The receiver bounds frames to 96,000 printable bytes (48,000 decoded bytes in huge mode), checks
the decoded byte count, JPEG framing and SHA-256, and rejects malformed
or incomplete pictures. The companion filters out only valid complete
frames, preserving other text and normal Telnet control bytes.

Base64 adds approximately one third to the payload before header and line
break overhead. Even 3,000 JPEG bytes thus take roughly 34 seconds over
a 1200-baud 8N1 serial link (120 characters per second); actual transfers
vary in size. Choose tiny images or stay with ASCII previews on slow links.

## Optional Robot36 SSTV

Robot36 is generated locally on the companion, never injected into the live
modem data connection. This allows a phone SSTV decoder, second computer,
or separate audio path to receive a 320×240 picture.

```sh
python3 -m pip install Pillow pysstv
python3 tools/rnet_proxy.py --robot36
```

When a picture arrives, the local monitor creates a WAV and exposes a
**Play Robot36 audio** button. Place a phone running an SSTV decoder near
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


## Browser picture channels (NIC 1.1.1)

Choose the picture channel before connecting. Robot 36 is the browser default;
J-92 / JPEG is available (J-92 is a station label, not a new codec). GIF uses actual indexed GIF,
PCX uses an 8-bit palette and run-length encoding, and None removes the
second monitor as well as enabling text-only transfer. Robot 36 sends an
indexed raster in a checksummed RNET-R36 envelope; the browser generates
a phase-continuous Robot36 SSTV signal in real time using Web Audio.
It plays automatically at 12% gain when permitted; adjust Sound before or during a session.
A phone or another computer running an SSTV decoder can listen to the
speaker, while the article remains on the first display. The on-screen
image is demodulated line by line from the local digital PCM signal, using
known Robot36 scan timing, with mild simulated receiver hiss added to the
actual PCM before playback and demodulation. This is not a microphone receiver. The
audio itself is not sent through Telnet, so a slow modem does not need
to carry PCM. Actual speaker-to-decoder reception depends on the audio setup.

In the illustration list, choose with j/k (or arrows) and press f (full), t (tiny), or g (huge) directly. Huge mode allows up to
320×240 pixels and 48,000 decoded bytes; actual dimensions depend on the source
and the compression budget. Enter still previews. For a manually configured terminal:
`:pictures companion gif`, `:pictures companion pcx`,
`:pictures companion robot36`, or `:pictures off`.
Both the browser and the local companion handle all four formats. Pillow is
needed to display PCX in the local companion; Pillow and PySSTV generate WAV
for its Robot36 channel. The RNET-R36 payload is a GIF raster, not audio.
A modified vintage receiver can decode the printable base64 payload locally. A capture log can be decoded to the corresponding
file extension using picture_receiver.py. Use the Line dropdown to simulate
300, 1200, 2400, 9600 or 19200 baud, including the printable frame overhead.
PDFs expose page rasters via i (first 40 pages); publicly accessible PMC
article records expose figures on demand.
