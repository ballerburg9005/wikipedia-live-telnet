# Market chart follow-up (not implemented)

- BTC-EUR vs NVDA: user reports monochrome graphics; verify the transmitted picture, decoder/palette and both distinct series colours (not just the source chart). Preserve mono compatibility only if explicitly selected.
- Comparison graph: long straight spans mixed with short squiggles look misleading, whereas standalone BTC looks normal. Inspect real hourly series, timestamp alignment and missing exchange-session data. Do not silently interpolate through market closures or connect across gaps; preserve actual UTC observations. Regression-test weekend/overnight gap behavior and comparisons of continuous crypto with equities.
- Format date-axis labels as DD.MM rather than MM-DD (e.g. 20.06); ensure labels do not overlap at narrow terminal widths.
- OCI SIP rule command failed because NSG_ID was not set. Determine the primary VNIC and actual attached NSG first; if none exists, use a dedicated attached NSG or carefully preserve existing security-list rules. Source CIDR should be the caller's public IPv4 /32. Lab remains loopback-only unless deliberately configured for authenticated, source-restricted remote testing.
