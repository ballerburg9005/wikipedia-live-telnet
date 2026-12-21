# Operator and developer guide

[Back to the user guide](../README.md) · [Picture protocol](PICTURES.md) · [Security](SECURITY.md)

## Install and configure

Build from the repository root. The application is a Python 3.12 service
with a single Telnet listener, HTTPS retrieval, an in-process research agent
and resource-limited PDF/image decoding. No additional model container is
required. Compose is simplest:

```sh
# Optional, enter your own OpenRouter API key without saving it in source.
docker compose up --build -d
docker compose logs --tail=50 telnet-server
telnet 127.0.0.1 8023
```

The default host port is 8023. To listen on port 23:

```sh
TELNET_PORT=23 docker compose up --build -d
```

To offer an alternative port for networks blocking TCP 23, a Docker deployment can publish both `-p 23:23 -p 10023:23`. Allow TCP 10023 in the cloud firewall as well as the host firewall. Both ports connect to the same process.

Use a private copy of [server.cfg](../telnet-server/server.cfg) if you need
to change settings. Never commit real keys or copy them into a build context.
`OPENROUTER_API_KEY` in the environment takes precedence over the INI key.

### Changing the key on telnet.wiki.gd (Syburg)

The deployed Telnet container reads `/etc/wikipedia-telnet-server.cfg`,
mounted read-only as `/app/server.cfg`. The host file is owned by root
with mode `0600`. To update your OpenRouter key, edit the existing
`api_key` entry under `[ai]` (do not create a duplicate section):

```sh
sudo nano /etc/wikipedia-telnet-server.cfg
sudo chmod 600 /etc/wikipedia-telnet-server.cfg
sudo docker restart telnet-server
sudo docker logs --tail=20 telnet-server
```

Keep `model = openrouter/free` and use a `:free` synthesis route if the
intention is free-model-only usage. The current deployment imposes a
local ceiling of 1,000 model calls per rolling 24 hours and 20 per minute,
shared by all sessions. The provider may enforce a lower account or
model-specific limit. Raising the local ceiling cannot raise the
provider quota. If the existing account is upgraded, its existing API
key normally continues to work; no Telnet account or separate AI login
is required. Restart only after editing, and never post the key in an
issue or chat. The service loads its private config at startup.

For a new Compose deployment using this same path:

```sh
sudo test -e /etc/wikipedia-telnet-server.cfg || sudo install -m 600 telnet-server/server.cfg /etc/wikipedia-telnet-server.cfg
sudo nano /etc/wikipedia-telnet-server.cfg
sudo TELNET_CONFIG=/etc/wikipedia-telnet-server.cfg TELNET_PORT=23 docker compose up --build -d
```

The `install` command is only for a new deployment; do not overwrite an
existing configuration. Keep `TELNET_CONFIG` in the deployment environment
for subsequent Compose updates.

| Section | Setting | Purpose |
| --- | --- | --- |
| `[general]` | `port` | Internal TCP listener (23 in the container) |
| | `default_language` | Wikipedia language code |
| | `welcome_message` | Connection greeting |
| | `ai_activated` | Enable/disable the assistant |
| | `session_idle_seconds` | Native idle timeout (default 3600 seconds) |
| | `captcha_disabled` | Disable the simple access check for private deployments |
| | `system_text` | Optional additional assistant instructions |
| `[ai]` | `model` | OpenAI-compatible model ID; default `openrouter/free` |
| | `api_base` | OpenAI-compatible API base URL |
| | `api_key` | Optional private config-file key |
| | `answer_model` | Optional synthesis route; defaults to the free NVIDIA Nemotron Lightning route when using the free router |
| | `model_calls_per_day` | Rolling process-wide 24-hour budget (default 1,000; override with `AI_MODEL_CALLS_PER_DAY`) |
| | `model_calls_per_minute` | Rolling minute budget (default 20) |

Legacy `[ollama]` model, api_key and ollama_uri settings are read only for
migration. Obsolete auth tokens, WebSocket URI, host and port are not used.
Remove the old sidecar after confirming the replacement. The gateway does
not need port 50000.

### Standalone Docker example

For a public instance, maintain a private read-only configuration and
persistent data directory or volume. Drop unneeded capabilities, allowing
the media worker to switch away from root. The example below mirrors the
tested native ARM64 deployment's resource settings:

```sh
docker build -t wikipedia-live-telnet-server:local ./telnet-server
docker run -d --name telnet-server --restart unless-stopped \
  --memory 512m --pids-limit 128 \
  --cap-drop ALL --cap-add SETUID --cap-add SETGID \
  --security-opt no-new-privileges \
  -p 23:23 \
  -v /etc/wikipedia-telnet-server.cfg:/app/server.cfg:ro \
  -v wiki-guestbook:/data \
  -e OPENROUTER_API_KEY \
  wikipedia-live-telnet-server:local
```

Mount only the config and guestbook data; do not mount Docker sockets or
unrelated host paths. Add firewall and egress limits appropriate to the
instance. Use a private network or SSH tunnel for non-public installations.
Telnet traffic itself remains plaintext.

### Publish a release image

Log in to Docker Hub on a trusted build host with permission to publish
the target repository. Use Buildx with a builder supporting the three
architectures:

```sh
git switch main
git pull --ff-only
docker buildx build --platform linux/arm64,linux/amd64,linux/arm/v7 \
  --push -t ballerburg9005/wikipedia-live-telnet-server ./telnet-server
```

For a native local build use `docker build` (or Buildx with `--load` for one
platform). The Dockerfile builds dependencies into wheels for the target
architecture, installing a compiler only when a binary wheel is not
available. CI builds are not registry releases: the workflow does not push
images or need Docker Hub credentials.

### Upgrade and rollback

1. Back up the configuration and guestbook volume. Keep the currently
   working image and container until the replacement is verified.
2. Build the new commit with a versioned tag, not an ambiguous latest tag.
3. Test a staged listener on a different local port, with distinct test data.
   Check login, `:help`, Wikipedia navigation, a web result, market toggles,
   and a small picture. If configured, test `a` while reading an article.
4. Stop the old container, preserve it under a backup name, and start the
   new container with the same config, persisted data, port, capabilities
   and restart policy. Do not run two producers against the same guestbook.
5. Verify the public service with a real Telnet connection. If startup or
   navigation fails, stop/remove the new container, restore the old name,
   and start the old container.

Never delete a working backup just because a new build completed.

## Browser demo (optional, separate from the Telnet image)

The demo is a real browser terminal connected to the existing local Telnet
service. It includes an ANSI text screen with 80×24, 52×24 and 40×16
profiles, plus an independent picture monitor. It does not grant browser
clients access to other TCP addresses or server files.

To run locally with the gateway listening on port 8023:

```sh
python3 -m pip install -r telnet-server/requirements.txt
python3 tools/web_demo.py --telnet-port 8023
```

Open [http://127.0.0.1:8786](http://127.0.0.1:8786). The bridge binds
exclusively to loopback. It configures ANSI/ASCII on the selected screen,
leaves the real access check for the user, and negotiates the selected
picture channel during login. It verifies WebP/JPEG/GIF/PCX and Robot frames.
In Robot mode (the browser default), the bridge converts the checked
raster to PCM and streams the signal in real time; the browser decodes
that audio progressively. Text navigation is paused during transmission.
The browser defaults to 9600 baud; direct Telnet users select their own
terminal and graphics mode. See [the picture protocol](PICTURES.md).

For public hosting, run the bridge on a separate loopback port, include
your exact HTTPS origin with `--origin https://your-host.example`, and
proxy a dedicated path with WebSocket upgrades. Example nginx location
inside a TLS server block:

```nginx
location = /telnet { return 308 /telnet/; }
location ^~ /telnet/ {
    proxy_pass http://127.0.0.1:8786/;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_set_header Host $host;
    proxy_set_header Origin $http_origin;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_buffering off;
    proxy_read_timeout 240s;
}
```

Use a valid certificate on the reverse proxy. Keep the backend loopback
only. The browser demo exposes no generic forwarding endpoint: it always
connects to the configured local Telnet port. It has exact origin checks,
four simultaneous sessions globally, two per IP, input size/rate limits,
and 45-minute input-idle / four-hour total session limits (shorter during configuration). Its in-memory
pictures are session-local. For additional public hardening apply
reverse-proxy connection and request limits. HTTPS protects the browser
hop but does not make a direct external Telnet session encrypted.

## Retrieval and model behaviour

- The assistant is an integrated, read-only retrieval service. It can
  request at most one follow-up research round (up to two read/search
  operations), with bounded source sizes, citations and validated output.
  Document conversations start with the open document and do not always
  conduct an outside search.
- `openrouter/free` is a moving pool of free models, not a guarantee of
  access or answer quality. The configured synthesis model is optional;
  the service retries invalid answers within its local model-call budget.
  There is no paid fallback. Provider 429 responses trigger a cooldown
  using Retry-After when provided. Actual excerpts stay usable even when
  the provider is unavailable. See [OpenRouter FAQ](https://openrouter.ai/docs/faq).
- Search may fail because of changed provider markup, rate limits, consent,
  bot challenges, JavaScript or login requirements. News previews and
  related coverage are labeled, not presented as a full original article.
- Public URLs are restricted by scheme, ports and DNS-resolved addresses;
  redirect, response-size and duration caps apply. Model output is text,
  not trusted terminal controls. There are no shell or filesystem tools.
  Keep extra network-level egress controls in place when hosting publicly.
- PDFs are limited to 8 MiB, 40 pages and 100,000 text characters. Poppler
  and Pillow run in a separate resource-limited worker. No OCR is
  implemented; extraction/reflow cannot recover every mathematical glyph
  or table. DOI discovery checks Europe PMC, OpenAlex, Semantic Scholar, and Crossref
  in parallel. Set `OPENALEX_API_KEY` for larger quotas, and optional
  `UNPAYWALL_EMAIL` to enable Unpaywall with your own contact address.
  `:oa title` searches open-access literature. Publisher PDF links from
  Crossref are explicitly labeled as potentially restricted.
- The arithmetic CAPTCHA only impedes simple random-input or copy-and-paste
  bots; it is not a security boundary. It allows two attempts.

## Development and verification

Create a feature branch and open a pull request. Keep historical terminal
behaviour intact: paginate everything that reads as a page, preserve q/w
and Enter semantics, normalize CR/LF, avoid escape codes on unknown
hardware, and keep low-byte targeted updates on known capable displays.
Never make modern-terminal improvements mandatory on untested legacy hardware.

```sh
# Debian / Ubuntu: sudo apt-get install poppler-utils
python3 -m pip install -r telnet-server/requirements.txt -r tests/requirements.txt
python3 -m unittest discover -s tests -v
node --test tests/test_web_terminal.js
```

The Python suite uses local TCP Telnet, offline retrieval fixtures, a mocked
or local provider, pyte VT100 screens, emulated VT52 address conversion,
plain Osborne output, low-baud selection byte budgets, web bridge routing,
and real media decoding. Node tests cover the browser's screen buffer,
fragmented ANSI cursor instructions, scrolling and marker changes. Neither
native CI nor QEMU CPU emulation is a full Windows 1 or physical Osborne
hardware emulator. Separate live tests with original Windows 1.01 Terminal
and DEC VT100 firmware are recorded in [RETRO_TESTS.md](RETRO_TESTS.md).
A crude 1200-baud receive-throughput check is:

```sh
stdbuf -o0 telnet telnet.wiki.gd | pv -qL 120
```

The latter is only a throughput demonstration (not a faithful two-way
modem or screen emulator). Osborne reference: [Osborne 1 Technical Manual
(1982), section 10.2.1](https://www.esocop.org/docs/Osborne1TechnicalManual.pdf).

### Source layout

| File | Responsibility |
| --- | --- |
| `telnet-server/terminal.py`, `console.py` | Terminal capabilities, character input and history |
| `telnet-server/server.py` | Shell, pagination, menus and session state |
| `telnet-server/wiki_service.py` | Async MediaWiki pages and image lists |
| `telnet-server/retrieval.py`, `knowledge.py` | Bounded web, RSS and scientific-literature retrieval |
| `telnet-server/research.py` | In-process model client, document context and source fallback |
| `telnet-server/stations.py` | Archive search, comics and market charts |
| `telnet-server/weather_station.py` | Named-city geocoding and forecast |
| `telnet-server/asmr_station.py` | Channel feed, caption previews and source chapters |
| `telnet-server/board.py`, `donations.py` | Local boards and encrypted donor-key vault |
| `telnet-server/media_station.py`, `media_worker.py` | Public image/PDF extraction and reduction |
| `tools/rnet_proxy.py`, `picture_receiver.py` | Local picture companion, verified capture and optional SSTV audio |
| `tools/web_demo.py`, `tools/web_demo/` | Optional WebSocket bridge and browser client |
| `tests/`, `.github/workflows/` | Regression tests and multi-platform container CI |

## Boards and geographic hints

The gateway persists board/Exchange posts and re-encoded attachments in
`/data/board.db`. The usual data volume must survive container replacement.
Only plausible affiliate/link spam is sent to the AI classifier; images have no manual moderation queue. Ordinary posts and trades pass local format/privacy/obvious spam checks without spending model calls.
Optional operator deletion/inspection is available through
`tools/board_admin.py`. Never publish private information in board messages.

An optional DB-IP City Lite MMDB at `/data/geo.mmdb` supplies approximate
geographic board suggestions. Keep it up to date (CC BY 4.0, DB-IP attribution).
Do not forward or store raw visitor addresses in the board. The web bridge
passes only a coarse board preference to the gateway. Without the database,
users may select a country or area manually. Metro catchments collect legacy neighbouring city posts; when no metro match exists the geo database's subdivision is suggested.

`AI_MODEL_CALLS_PER_DAY` sets the local request ceiling (upstream account
limits still apply). Configure only free model routes if using a free
deployment; the system does not automatically make paid model requests.
The SIP voice line is an optional separate lab, not a component of the
production Telnet gateway.

## Optional dial-in

The [dial-in lab](../tools/sip/README.md) runs Asterisk and a separate
resource-limited SpanDSP bridge on a private Docker network. Bell 103
and V.21 both use actual 300-baud full-duplex audio (8N1 by default).
Keep the modem's AudioSocket ports private and keep the existing SIP
lab on loopback or a trusted test network. Do not mount the AI key,
guestbook database or Docker socket into the modem container.


## External data sources

`CLOUDFLARE_RADAR_TOKEN` (Radar Read) and `RELIEFWEB_APPNAME` (approved appname)
are optional. Without them the gateway reads public Georgia Tech IODA and
GDACS data. Cloudflare Status is distinct from global Internet outages.
NOAA SWPC and AuroraWatch UK supply the space-weather station.

### Optional donation vault

Create a private separate directory (0700), master file (32 random bytes, 0400),
and mount the master read-only. Mount the same private directory read-write
into the gateway and HTTPS web demo. Set both containers' environment to
`NIC_DONOR_DB=/donations/keys.sqlite3` and
`NIC_DONOR_MASTER_FILE=/run/nic-donor-master`. Keep the DB and master outside
source control, separate from other service data; protect or omit backups.
If disabled, :donate reports unavailable. In the HTTPS browser terminal,
:donate opens private local masked entry, :donate remove revokes a receipt,
and :donate status reports availability. The browser sends the secret only
to the dedicated HTTPS JSON endpoint, never upstream as Telnet input.
Raw native Telnet clients receive instructions, not a credential field.
The HTTPS proxy must restrict Origin and strip untrusted forwarding headers.
The vault verifies exact $0 credit limit (including BYOK usage), current free
quota, and expiry using the provider's metadata endpoint. Inference is limited
to free routes. AES-GCM encrypts the stored credential; only a hash of the
removal receipt is stored. Recheck every six hours, stop on revoked/changed
keys or account cooldown, and honor individual provider quota. Each question
uses a single key. Separate consenting account holders may contribute; never
create accounts to evade rate limits. The operator must protect both the
master and encrypted database; revocation at OpenRouter remains authoritative.

### External authenticated SIP test

SIP UDP 5068 and RTP UDP 15000–15007 may be opened in an attached OCI NSG
for trusted test callers, preferably restricted by source CIDR. No AudioSocket
port is exposed. With an OCI public IP mapped onto a private interface, bind
the Docker ports to that interface and configure PJSIP external media and
signalling addresses, correct local networks, NAT traversal, strong unique
credentials, constrained dialplan, timeout and concurrent call limits. For
public ingress add rate limiting and monitor abuse; do not allow anonymous
registration or outbound calling. See the SIP lab manual.


## Authorized caption files

Caption retrieval uses the official YouTube public feed, publicly exposed
caption tracks and the normal public transcript control. If YouTube declines
a transcript request, the reader displays genuine timestamped creator chapter
notes if available. Chapters are not subtitles. No sign-in bypass or
video/audio downloading is attempted.

For caption files you own or have permission to redistribute, set
`ASMR_CAPTION_DIR=/asmr-captions` and mount an operator-controlled directory
read-only at that path. Use the exact eleven-character video ID and a
`.vtt` or `.srt` extension, e.g. `abcdefghijk.vtt`. Files must be regular
files below 512 KiB; the reader displays up to 400 cues or 5,000 words.
These files take precedence over public previews. Do not mount subscriber
credentials, cookies, or arbitrary user uploads here.

Open public PDFs are held in a memory-only LRU for page rendering: a maximum
of four files, 16 MiB total, and a ten-minute retention window. This avoids
re-downloading the same source for each original page image.
