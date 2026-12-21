# NIC audio line laboratory

Separate, authenticated SIP experiments for the actual telephone voice
channel. No PSTN trunk, public phone number, outbound calls, or anonymous
SIP service is included. The Telnet server and its browser demo continue
to run independently of this lab.

## Connecting to the existing test lab

Use the operator-issued SIP username and password with the server
`telnet.wiki.gd:5068` (UDP). RTP uses 15000–15007 UDP. Choose G.711,
register, then dial one of the extensions below. No anonymous or PSTN
connection is provided. If you have not received credentials, contact the
operator. A software loopback connection passed; external ATA and actual
vintage modem compatibility remain unverified.

## Dial-in data, 300 baud

The modem bridge uses SpanDSP's Bell 103 and V.21 FSK demodulator and
modulator. Asterisk AudioSocket provides bidirectional 8 kHz 16-bit PCM.
The bridge converts received modem bytes to Telnet and sends the NIC's
text back as actual carrier tones. It does **not** substitute a simulated
browser terminal for modem data.

| Extension | Service |
| --- | --- |
| 103 | Bell 103, 300 baud, full duplex |
| 21 | V.21, 300 baud, full duplex |
| 24 | Robot24 voice test card |
| 36 | Robot36 voice test card |
| 72 | Robot72 voice test card |

The modem defaults to 8N1; a separate instance can use `--framing 7E1`.
Configure your real modem for the matching modulation and your serial
terminal for the same framing, no local echo, and no incompatible flow
control. Select **dumb**, ASCII and graphics **none** at the NIC's native
login. A 300-baud link conveys about 30 characters/second with start and
stop bits; full pages take tens of seconds. Use a smaller terminal size
when appropriate. Only one modem call is supported at a time; the
bridge connects to the configured NIC address and port, not arbitrary
destinations. It releases a call on prolonged loss of carrier.

For hardware testing, plug an analogue modem into an FXS ATA on a trusted
LAN/VPN. The ATA must support G.711 (PCMU/PCMA); disable voice activity
detection, aggressive echo suppression and other voice-only processing
where possible. Register the ATA to your private SIP account. Choose
Bell 103 or V.21 mode explicitly using the modem manual, then dial the
corresponding extension from its terminal software. Not every modem
or ATA supports these low-speed standards or passes modem audio cleanly.

This project does **not** yet have a public dial-in number. Do not expose
the lab or buy a trunk until the specific ATA/modem combination has been
tested. The SIP/RTP smoke client is a software modem and does not
establish physical-hardware interoperability.

## Voice SSTV

Generate WAV files for the fixed test-card extensions:

```sh
python3 tools/sip/make_audio.py ./nic-audio
# Optional custom picture:
python3 tools/sip/make_audio.py ./nic-audio --image image.png
```

Install the three WAV files in Asterisk's sounds directory under `nic/`.
Register the private softphone or ATA, dial 24, 36, or 72, and receive
actual SSTV on the analogue voice path or decode with an app/second
computer. The normal data extensions do **not** inject SSTV tones into
an active modem connection. A standard modem cannot transparently
continue its data carrier through such a transmission; voice and modem
data currently use separate calls. The browser voice-line simulation
does switch modes in its custom receiver.


For a paired receiver using a separate sound/voice path, the
[split SSTV station guide](../../docs/SPLIT_SSTV.md) describes the
Internet-side frame interception and standalone audio decoder.
It does not inject tones into the live AudioSocket modem call or
provide automatic SIP call pairing; the separate data/voice channels
must be established independently.

## Isolated Docker lab

Build the optional Asterisk and data bridge images separately from the
production Telnet image.

```sh
docker build -t nic-sip-lab tools/sip
docker build -f tools/sip/Dockerfile.modem -t nic-modem tools/sip
docker network create nic-dialin-lab
docker run -d --name nic-modem --network nic-dialin-lab \
  --restart unless-stopped --memory 128m --pids-limit 32 \
  --cap-drop ALL --security-opt no-new-privileges --read-only \
  --add-host host.docker.internal:host-gateway nic-modem \
  --listen 0.0.0.0 --telnet-host host.docker.internal --telnet-port 23
```

The modem bridge listens only on this Docker network; never publish
its AudioSocket ports. Use the example extension and RTP configurations.
Make a private copy of the PJSIP settings, replace the example password,
and use restricted file permissions. An Asterisk container attached to
`nic-dialin-lab` can resolve the modem service as `nic-modem`.
Bind SIP and RTP only to the loopback interface or a trusted test LAN;
an externally reachable PBX has materially different security requirements.
The Syburg lab binds UDP 5068 and RTP 15000–15007 to the OCI instance's
private interface and loopback. PJSIP advertises the mapped public address
for external callers. The NSG must allow inbound UDP on those ports.
Strong digest credentials are required, two voice calls maximum, with
per-source SIP/RTP rate limiting at the host. No port is published from
the modem container. Connect to `telnet.wiki.gd:5068` with G.711 and
credentials issued by the operator. Restrict source CIDRs where practical.

## Testing

`modem_test.py` exchanges actual bidirectional PCM with independently
configured originating and answering SpanDSP modems, passing the audio
through G.711 quantization. It covers both standards and both serial
framings. Run in the modem image:

```sh
docker run --rm --network none \
  -v "$PWD/tools/sip:/src:ro" --entrypoint python nic-modem /src/modem_test.py
```

`smoke.py` checks the authenticated voice test extension and validates
the received SSTV leader. `modem_smoke.py` is an authenticated SIP/RTP
caller whose modem decodes the gateway's actual serial login and sends
serial input back as audio. It takes a few minutes at 300 baud; use
the actual local media interface routable from the Asterisk container
(`--media-address`), not necessarily the SIP signalling loopback address.
The live Bell 103 software call through the external-facing host binding passed login, access check and the Osborne 1 Wikipedia menu through Asterisk G.711 (2,645 received RTP packets). This was a local call to the host interface, not a call from outside OCI. The full-duplex DSP tests covered both Bell 103 and V.21; physical hardware remains untested. Both scripts read the private test SIP password from a mounted config;
they do not print it.

Protocol reference: [Asterisk AudioSocket](https://docs.asterisk.org/Configuration/Channel-Drivers/AudioSocket/).
