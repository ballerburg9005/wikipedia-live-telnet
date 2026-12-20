# Next release — draft, not deployed

The live service is NIC 1.2.2 (commit b3bb4ac). This branch contains
candidate changes for article date headings, web input simplification,
GDACS and Cloudflare Status feeds, NOAA GOES/Kp and AuroraWatch UK.
Run the full Python and browser suites before promoting. These upstream
endpoints were checked from Syburg on December 20, 2026:
GDACS RSS, Cloudflare Status RSS, NOAA GOES latest and 7-day flares,
NOAA Kp and AuroraWatch UK status XML all returned HTTP 200.

ReliefWeb returned an empty HTTP 202 from its public RSS and HTTP 403
from its API without an approved appname. Request an appname at
https://apidoc.reliefweb.int/; use the approved API and retain GDACS
as fallback. Cloudflare Radar requires a Radar Read API token for
its global outages API. The replacement is Cloudflare's own service
incident feed, not global internet outage monitoring. A separate
Georgia Tech IODA outages feed is another candidate.

## Donated OpenRouter keys (design, not implemented)

Use only voluntary donations from independent account holders, with clear
consent to use a dedicated key for free inference on behalf of NIC users.
Do not collect management keys or keys from the plaintext Telnet client.
Add an HTTPS-only form; verify Origin, enforce request size/rate limits,
validate against GET https://openrouter.ai/api/v1/key with no redirects,
accept only a dedicated key with a verified USD 0 credit limit (not an
unlimited/null limit), explicitly disclose that the operator possesses
the key and the donor can revoke it at any time. No-expiry is optional;
an expiry is safer. Never log or display the credential. Store in a
restricted secret store, periodically recheck, and disable/revoke invalid
or changed keys. Only use openrouter/free or explicit :free model IDs,
with no paid fallback and no attempts to defeat provider account limits.
Use distinct consented donor allocations, local usage bookkeeping,
and cooldowns; no retry across credentials to bypass a provider 429.
Do not create multiple accounts to evade limits. Expose aggregate
status, never token identities. Test zero limits, invalid/revoked
credentials, no-secret logging, quota handling and form abuse before
deploying.

## Remote SIP test in OCI

Current Syburg lab is bound ONLY to 127.0.0.1:5068 UDP and
127.0.0.1:15000–15007 UDP. Opening OCI ports alone will not make it
reachable. Use an authenticated, source-restricted test (prefer a VPN).
The instance's NSG must be attached to its VNIC. Substitute its NSG OCID
and your ATA's public IPv4 /32. Add rules, never replace the entire
security list:

```sh
NSG_ID='ocid1.networksecuritygroup.oc1....'
CALLER_CIDR='YOUR_PUBLIC_IP/32'
oci network nsg rules add --nsg-id "$NSG_ID" --security-rules   "[{\"direction\":\"INGRESS\",\"protocol\":\"17\",\"source\":\"$CALLER_CIDR\",\"sourceType\":\"CIDR_BLOCK\",\"udpOptions\":{\"destinationPortRange\":{\"min\":5068,\"max\":5068}}},{\"direction\":\"INGRESS\",\"protocol\":\"17\",\"source\":\"$CALLER_CIDR\",\"sourceType\":\"CIDR_BLOCK\",\"udpOptions\":{\"destinationPortRange\":{\"min\":15000,\"max\":15007}}}]"
```

Also restrict the host/Docker firewall to the same caller IP. Recreate
the Asterisk container with those port mappings bound to the instance's
private interface (OCI maps the public IP to it), configure PJSIP
external_signaling_address, external_media_address and local_net for
the actual NAT topology, and use unique authenticated endpoint
credentials. Do not publish AudioSocket 9019/9021 or expose an anonymous
PBX. Check RTP connectivity first, then test Bell 103 extension 103 or
V.21 extension 21 with G.711 and one actual ATA/modem; 24/36/72 are
separate voice SSTV test cards. No public number or anonymous account
exists. Do not expose the current lab before correct NAT and firewall
setup is verified. See tools/sip/README.md.

Verify the public HTTPS page and native terminal after eventual rollout.
