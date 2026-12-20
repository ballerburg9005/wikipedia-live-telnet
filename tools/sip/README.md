# NIC audio line laboratory

This is a **voice-only test extension**, not a working dial-up modem gateway.
It uses authenticated SIP and G.711 (PCMU/PCMA). It plays real SSTV signal
audio through the phone line, so an analogue telephone adapter (ATA),
speaker/microphone or receiver attached to a second computer can decode it.
No ordinary Telnet client needs to interpret audio.

Use an existing supported Asterisk installation on an isolated LAN or VPN.
Generate WAV files with:

```sh
python3 tools/sip/make_audio.py ./nic-audio
# Optional custom picture:
python3 tools/sip/make_audio.py ./nic-audio --image image.png
```

Install the three WAV files in the server's Asterisk sounds directory, under
`nic/`. Add the example PJSIP and extension sections to your lab server;
replace the password, retain the loopback binding until ready to test, and
allow SIP and the chosen RTP range only from the test client on a trusted
network. There are no outbound calls, dialplan escape routes, PSTN trunks or
anonymous callers. Register softphone account 2600, dial 24, 36 or 72 and
listen to its SSTV waveform. Disable silence suppression or noise processing
on the ATA/softphone; keep G.711 enabled.

A true hardware modem session requires a modem/virtual modem and a data bridge
(AT commands, carrier negotiation, serial DTE flow control, error handling).
SSTV transmission would switch from modem carrier to voice and require
carrier renegotiation. This cannot be done by sending WAV bytes into a Telnet
socket. The web demo simulates that switch; the phone test extension does not
yet automate a live Wikipedia session. Test equipment is required to verify
whether a particular modem and ATA work together.

## Optional isolated Docker lab

Build the separately maintained Ubuntu/Asterisk voice lab (not part of
the multiarch Telnet image):

```sh
docker build -t nic-sip-lab tools/sip
```

Generate WAVs as above. Make a private copy of `pjsip.conf.example` and
replace the placeholder with a random password; keep the directory
private. Use the example extension and RTP configurations. A host-network
test container with the provided loopback-only transport uses local port
5068; do not make that transport Internet-facing without a properly
configured private network, access controls and hardware tests. Asterisk
can authenticate a test softphone independently of the visitor's Telnet
access check.

The separate Syburg test deployment binds published SIP and RTP ports
only to localhost. It has no telephone number, PSTN trunk, public access
or live Wikipedia-to-modem transport. The authenticated lab smoke test
`smoke.py` received G.711 PCMU packets and detected the 1900 Hz SSTV leader.
It does not print the private SIP password.
