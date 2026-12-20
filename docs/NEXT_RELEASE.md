# NIC 1.2.3 release checklist

- Publication date headers, compact web input, market comparison fixes.
- NOAA, AuroraWatch, Cloudflare Status, IODA and GDACS native readers.
  Optional Cloudflare Radar Read API token and approved ReliefWeb appname.
- Dedicated HTTPS contribution vault for free OpenRouter requests.
  Test with mocked donor credentials; no real user key required.
- Authenticated SIP ingress and host bindings, separate private AudioSocket
  ports. Actual Bell 103 software call passed login, access check and a
  Wikipedia menu (2,645 RTP packets). External SIP/ATA and physical vintage
  hardware tests remain essential. No PSTN number or SSTV insertion into
  an active modem carrier.
- Run all Python and Node tests before promoting. Do not mount real
  credentials during fixture tests. See OPERATIONS.md and tools/sip/README.md.
