# Next hands-on acceptance tests

[User guide](USER_GUIDE.md) · [Hardware test history](RETRO_TESTS.md)

- Browser: connect at default 9600 baud, type directly into CRT, solve check.
  Verify help returns to prompt and no separate command input shows.
- Read `Osborne 1`. Open images with i, select and send t/f/g. Check
  Robot24/36/72 timing, live line-by-line decoding, and text suspension.
- Native: ANSI 80x24, Osborne 52x24, VT52 40x16, and dumb-line 40x16.
  Check j/k, h/l, Enter, r, q/w and prompt newlines.
- Markets: `:market BTC vs NVDA`, `:market NVDA`, periods 7, d, 2, 4, 6.
  Check date ticks, colored traces, dashed last quotes during intraday
  closures and continuous daily-close plots across ordinary weekends.
- Research: `:web artefin pubmed`, `:pubmed`, `:wire`, `:feeds`,
  article-anchored a/AI, and direct PDF reading.
- `:asmr ear`: genuine captions when reachable, otherwise clearly marked
  creator chapter notes or unavailable. No invented dialogue.
- `:board` and `:exchange`: regional chooser and ordinary draft navigation;
  avoid creating dummy public posts.
- Optional hardware: SIP authenticated Bell 103 / V.21 data call and a
  separate Robot36 voice call. Verify actual ATA and terminal; do not treat
  software loopback as proof of physical hardware compatibility.
- Report client/emulator, profile, dimensions, baud, exact command and
  screenshot or last visible line.
