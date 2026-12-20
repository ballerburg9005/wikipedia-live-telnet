"""Convert SDCC Intel HEX to CP/M transient program at 0100h."""
import sys
from pathlib import Path
mem = {}
for line in Path(sys.argv[1]).read_text().splitlines():
    raw = bytes.fromhex(line[1:])
    if sum(raw) & 255:
        raise ValueError("Invalid checksum")
    count, addr, kind = raw[0], int.from_bytes(raw[1:3], "big"), raw[3]
    if kind == 1:
        break
    if kind != 0:
        raise ValueError("Unsupported HEX address type")
    for offset, byte in enumerate(raw[4:4+count]):
        mem[addr+offset] = byte
assert min(mem) == 0x100
assert max(mem) < 0x3000
Path(sys.argv[2]).write_bytes(bytes(mem.get(i, 0) for i in range(0x100, max(mem)+1)))
