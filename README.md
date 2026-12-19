# Wikipedia Live Telnet / MULTIVAC

A paginated, live Wikipedia browser and general-purpose, text-only Internet
gateway for vintage computers, including pre-DOS CP/M machines and modern
Telnet clients. The original hosted service is:

    telnet telnet.wiki.gd

**This development branch is experimental; it is not the deployed service.**
It is based on the original `testing` branch. It keeps the existing
article, table-of-contents, link, guestbook and AI navigation while separating
transport/encoding, Wikipedia I/O, web retrieval and model inference.

## Try the development build

Requires Python 3.12 or Docker Compose. No GPU is needed with OpenRouter.
Copy or edit the included configurations before exposing anything publicly.

    export MULTIVAC_AUTH_TOKEN="$(openssl rand -hex 32)"
    export OPENROUTER_API_KEY="YOUR_KEY"
    docker compose up --build
    telnet localhost 8023

The AI service is only reachable within the Compose network. To test on an
isolated LAN using port 23, set `TELNET_PORT=23`. To run Wikipedia alone,
set `ai_activated = false` in `telnet-server/server.cfg` and run only the
Telnet container. The server requires no OpenRouter key for Wikipedia or
`:web` but the web sidecar requires its shared authentication token.

For standalone processes, install the two requirements files and run
`server.py` and `ollama_ai_server.py` from their respective directories.
Set `SERVER_CONFIG_PATH` to override each configuration path. Both services
must agree on the shared token, WebSocket address and TLS configuration.
Do not publish the AI WebSocket or disable certificate verification across
an untrusted network. The old automatic Ollama installer has intentionally
been removed from the sidecar; point `ollama_uri` at a separately managed
OpenAI-compatible Ollama endpoint if desired.

## Terminal setup

Select your actual terminal size (e.g. 40x16, 52x24, 80x24). Known Telnet
terminal types may auto-suggest a profile, but the choice is always overridable.

| Profile | Behaviour |
| --- | --- |
| dumb | No ANSI/DEC escape commands; newline-only page clearing and redraws, even when changing the selected link. Safest starting point for unknown clients and CP/M. |
| vt52 | DEC VT52 cursor and erase commands; never ANSI CSI. |
| ansi | VT100-compatible cursor and erase commands, with in-place link/TOC selection on wide screens. |

Select ASCII, Latin-1, CP437, or UTF-8 independently. ASCII is the safe default.
The gateway works with byte-oriented Telnet I/O and normalizes CR-LF, CR-NUL,
and lone CR/LF to a single Enter. Unknown terminal type defaults to dumb.
The service accepts both application-mode VT100 and VT52 arrow sequences.
A single Escape does not block waiting for a full sequence.

**Navigation:** h/l previous/next page, j/k select links or TOC rows,
Enter follows selection, number + Enter jumps, t opens TOC, s searches the
article, d/f navigate matches, q returns a level, w returns to the Wiki prompt.
a opens MULTIVAC with article context. :guestbook opens the guestbook.
:quit disconnects. During AI generation q cancels, c clears, w exits.
On very narrow terminals the command footer wraps and body rows are reserved.
Modern wide terminals retain cursor-based selection updates; legacy clients
use full-page redraws rather than unsupported escapes. On wider monitors only the two link brackets or menu arrow are updated, preserving low-bandwidth navigation. Link labels that cannot fit within a line remain readable as unlinked text in this first rewrite.

## Web and MULTIVAC

- `:web Osborne computer history` retrieves paginated search result excerpts.
- `:web https://example.org/` retrieves the page's readable text.
- `:ai` switches to AI question mode. Type a question.
- Press a during a Wikipedia article for a contextual AI conversation.

The sidecar retrieves web evidence before calling a model, rather than trusting
it to emit magic XML search tags. It sends structured status, text, error and
completion messages to the Telnet frontend. The UI never replays model-provided
terminal escape sequences. :web uses **no AI model calls**.
If the AI provider fails, retrieved sources/excerpts remain available. Source
URLs are appended to answers so claims are inspectable.

Default model: `openrouter/free`. You may set a particular supported free
model in `[ollama] model`. No paid fallback is enabled by default. Free model
availability, rate limits, latency and correctness are not guaranteed. Local,
process-memory soft limits default to 50 calls per rolling 24h and 20/minute
(configurable); provider limits still apply. Free OpenRouter accounts currently
have small daily caps; see https://openrouter.ai/docs/faq. Only administrators,
not Telnet users, can configure the provider/model.

The search engine is currently DuckDuckGo HTML, so site layout changes or
anti-bot responses may prevent results. JS-only and login-protected sites
are not supported. Retrieval uses bounded response sizes, timeouts, limited
redirects, public HTTP(S) URLs only, and DNS address validation inside the
connection resolver. No public-user access to shell commands, filesystem tools,
private IP addresses, or provider secrets is intended. Keep network-level
egress controls and rate limiting as additional defenses in production.

For the initial rewrite, a deterministic retrieve-then-answer pipeline was
chosen instead of running a coding-agent CLI per public Telnet session. It uses
one model call per question at most. A future plug-in can use Pi's agent-core
with only read-only search and fetch tools; do not expose OpenCode's coding tools
or execute commands from untrusted pages.

## Tests

    python -m pip install -r telnet-server/requirements.txt -r ollama-server/requirements.txt
    python -m unittest discover -s tests -v

The tests use real local TCP sockets and Telnet negotiation in dumb, VT52,
and ANSI profiles, with offline Wikipedia fixtures. They also cover control
sequences, byte encoding, CRLF/CR-NUL, arrow keys, page/TOC navigation, links,
provider failure, source-only web mode, a real local AI WebSocket round trip, atomic link wrapping, minimal ANSI bracket updates and URL restrictions. No live key is
required for tests.

Real Windows 1.01/86Box, Osborne, C64 and modern terminal client testing is
still required. Try 40x16 and 52x24, a slow modem (300/1200 baud), article link
selection, history, TOC, internal find, AI interruption, and ASCII/CP437 glyphs.
The smoke tests are not a claim of complete terminal-emulator fidelity.
Do not deploy this branch over the existing service until these are verified.

## Architecture

- `telnet-server/terminal.py`: physical terminal profiles, byte encoding, wire
  newline normalization, input key decoding.
- `telnet-server/wiki_service.py`: async HTTPS MediaWiki API with timeouts
  and bounded link continuation. No more synchronous Wikipedia library in
  the server event loop.
- `telnet-server/server.py`: the preserved navigation flows, now using those
  components and a single consolidated AI overlay.
- `ollama-server/retrieval.py`: bounded, public read-only web retrieval.
- `ollama-server/ollama_ai_server.py`: structured conversation, streaming
  OpenAI-compatible API, per-process quota, disconnect cancellation, source
  fallback, and optional TLS for remote use.

## License

GPLv3. Original project: https://github.com/ballerburg9005/wikipedia-live-telnet
