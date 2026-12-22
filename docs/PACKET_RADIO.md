# Packet-radio and severely bandwidth-limited terminals

The NIC is a TCP Telnet host, not an RF transmitter or a packet node.
A TNC or software modem needs a gateway that exposes a bidirectional
byte stream to the NIC's TCP port 23. For example:

`terminal / radio TNC → AX.25 link → packet node / TCP relay → telnet.wiki.gd:23`

This can use a serial terminal attached to a gateway, a local packet
node with a TCP relay, or an IP-over-radio network. Your chosen radio
software, modem, and network determine how the stream is bridged. A
plain RF-only link without a reachable relay cannot get live Internet
content. No transmit hardware or RF relay is included here.

## Low-bandwidth profile

At the native login, select ASCII, a small screen (40x16 or 60x20),
`dumb-line`, and pictures **none**. If the connection is already
established, `:packet` sets 40x16 ASCII and line-buffered navigation,
or `:packet 60x20` chooses a larger screen. This avoids cursor commands
and picture traffic. `:term` restores normal settings.

- Use the **number + Enter** to open an item instead of repeatedly
  moving the cursor and reprinting the menu.
- h/l + Enter changes a page; 3l + Enter advances three pages; 4j or jjjj + Enter moves four entries with only one redraw. Press Enter separately to open, q + Enter returns, w + Enter exits the reader.
- Compact high-value data: `:weather`, `:brief`, `:wire`, `:market`,
  `:pubmed`, `:science`, `:board`, or a Wikipedia topic.
- At 300 baud with 8N1 asynchronous serial framing, about 30 characters
  per second is a useful ideal upper bound before protocol overhead.
  Packet retransmissions and half-duplex turnaround reduce it further.
- On a genuinely cursor-capable direct link, ANSI/VT52 use incremental
  selection updates; choose the appropriate capability instead of
  dumb-line when it works. Keep graphics off unless there is a separate
  channel and a compatible receiver.
- Do not send API keys or personal information over raw Telnet or radio.
  Observe the rules applicable to your radio service and location.

For RF-free testing, the browser can simulate 300, 1200, 2400 or 9600
baud and can disable graphics. This demonstrates transfer speed, not
AX.25 retransmission or actual RF. The separate [Bell 103/V.21 lab](../tools/sip/README.md)
sends real modem tones through SIP; it is not an AX.25 radio modem.
Actual on-air testing with TNCs and packet nodes is still outstanding.

For serial-connected equipment, the [native CP/M and C64 clients and serial bridge](../clients/retro/README.md) accept the optional M1 monochrome channel. Use tiny pictures on constrained links; text-only remains the best default for slow packet channels.

## Split text / SSTV gateway

A station at the Internet end can now use `tools/packet_bridge.py` as
a local connected-mode byte-stream relay. It intercepts NIC image frames
before the TNC, emits actual SSTV on a separate ALSA sound output, and
keeps the normal text stream active. The second receiving radio/audio
chain can feed a phone or the experimental audio-to-M1 serial adapter
for C64/CP/M. See the [complete split-channel diagram, setup and tests](SPLIT_SSTV.md).
No automatic RF keying or same-frequency modem interruption is implemented.

The HTTPS browser also has a **Low data** profile for phones on slow mobile
or IP-over-radio networks. It caches the public client code, sends compact
sequenced frames and recovers brief link interruptions. SSTV is synthesized
at the phone from the verified compact raster in this profile rather than
streaming raw PCM over the link. **Retro line**, physical Telnet/serial and
the split-channel SSTV bridge are unchanged. For very slow AX.25 links
without an IP stack, use the native terminal gateway instead of HTTPS.
