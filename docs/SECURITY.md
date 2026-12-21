# NIC security and deployment checklist

NIC is an anonymous research gateway with optional public boards. Raw Telnet
is intentionally compatible with old machines and does **not** encrypt
traffic. Use the HTTPS browser terminal for credential donation, never paste a
credential into raw Telnet, SIP or packet radio. Public boards are public data.

## Application controls

- TCP admission is limited before option negotiation (32 simultaneous clients,
  eight per IPv4 source or IPv6 /64), including slow or incomplete connections.
  Input allows large normal pastes but limits sustained floods and oversized
  partial option negotiations. The ordinary long idle timeout is unchanged.
- The browser gateway has its own global/per-IP session caps and input pacing,
  a fixed upstream, allowed origins, bounded message sizes and strict CSP.
- Arbitrary URL retrieval is public HTTP(S) only, at standard ports, with
  private/reserved addresses and unsafe DNS answers rejected. Redirects are
  separately checked. External web text never becomes raw terminal controls.
- AI research tools retrieve public information only; there are no shell,
  file-writing or arbitrary execution tools. Keep operator and contributed
  keys subject to provider and application spending/rate limits.
- PDF and image decoding has size, time and memory limits and a separate
  unprivileged worker. Avoid accepting new file types without review.
- Board and guestbook writes have server-side length, duplicate, storage and
  posting limits, and parameterized database queries.
- Donor credentials are verified against the provider and encrypted at rest.
  Protect the master key separately, and do not give users a main account key.

## Deploy defensively

Use current, patched base images and dependencies. Docker's published ports
are not necessarily filtered by ordinary host INPUT rules; configure the cloud
firewall and Docker's forwarding policy as well.

The NIC public app should use a dedicated bridge network. Block new
connections from that bridge to host-local services, cloud metadata/link-local,
private address ranges, other containers and private VPN networks. Permit
public DNS and web access, and test that the fixed local web/SIP gateways can
still initiate connections to the NIC. Persist firewall rules across reboot
and Docker restart; do not make blanket changes to a shared server's other
services.

Keep the application root filesystem read-only, with bounded tmpfs for
temporary files, explicit private writable data mounts, no Docker socket or
host-root mounts, no privileged mode, dropped capabilities, no-new-privileges,
memory/PID limits and bounded log rotation. The decoder needs SETUID/SETGID to
drop privileges when the gateway runs as container root. A future improvement
is to use a distinct fetch/decoder service without credential access.

The HTTPS reverse proxy should preserve the trusted client IP, refuse unknown
origins and provide a valid certificate, HSTS and suitable browser headers.
SIP is an optional authenticated UDP experiment: retain narrowly scoped
signalling/RTP limits, no PSTN outbound calling, and bounded simultaneous calls.

Keep the server configuration, vault files and their backups private.
Use encrypted or access-controlled off-host backups and test recovery. Reboot
after required kernel security updates during a planned maintenance window.

## Regression checks

Run the Python suite with the same dependencies as the deployed image and
the browser tests with Node 22 and Python 3 installed:

    python -m unittest discover -s tests -v
    node --test tests/test_web_terminal.js

Also smoke-test normal Telnet and the alternative port, the HTTPS browser
login, public Wikipedia and PDF/photo retrieval, and the SIP modem's private
connection to the NIC. Check dependency advisories regularly. A passing test
suite or audit is not proof of absence of vulnerabilities.
