#!/bin/sh
# Build the PCjs DOS lab assets from pinned upstream sources; no proprietary ROMs.
# Dependencies: curl, unzip, mtools, Python 3, sha256sum.
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
out="$root/tools/web_demo/dual_assets"
client="$root/clients/retro/bin/NICDUAL.COM"
test -f "$client"
mkdir -p "$out"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT HUP INT TERM
cd "$work"
fetch() {
  curl --fail --location --retry 2 --max-time 180 "$1" -o "$2"
  printf '%s  %s\n' "$3" "$2" | sha256sum -c -
}
pcjs=https://raw.githubusercontent.com/jeffpar/pcjs/717ab3a393121fb56ba54a6266c7f7133d4d1322
fetch "$pcjs/machines/pcx86/releases/2.32/pcx86-uncompiled.js" pcx86.js 6a8c24e140f6f401b3b3152ada09ac7bd5d946b40c24ea1cd134fed6caf6e036
fetch "$pcjs/LICENSE.txt" pcjs-license.txt 515a42b2797c14eb4daf655f47e6dafe7d3b4d8250310a2c12065b9e70bc13f6
fetch https://github.com/640-KB/GLaBIOS/releases/download/v0.8.0/GLABIOS_0.8.0_8P.ROM bios.rom 5c24b2bc5918ac366a82783c5338de370849ed60725e729036f60b7680d29205
fetch https://www.ibiblio.org/pub/micro/pc-stuff/freedos/files/distributions/1.4/FD14-FloppyEdition.zip freedos.zip 45b1fa7c52dd996c3bfa5e352ffcd410781b952a6ad629f15a4c9ec4bbaefc5a
fetch https://raw.githubusercontent.com/dhepper/font8x8/8e279d2d864e79128e96188a6b9526cfa3fbfef9/font8x8_basic.h font.h 49d8df366296b203ca3211bc0672cf2a762135bf12710735b6292756b19dffd5
fetch https://deb.debian.org/debian/pool/main/x/xfonts-terminus/xfonts-terminus_4.48.orig.tar.gz terminus.tar.gz 3e82ba0d9ab5d795414161e5b28de42bf7a09448155ddfac4bf60d40679f3990
tar xzf terminus.tar.gz xfonts-terminus-4.48.orig/ter-u14n.bdf xfonts-terminus-4.48.orig/OFL.TXT
python3 "$root/tools/build_dual_font.py" font.h xfonts-terminus-4.48.orig/ter-u14n.bdf font-1218.json
cp xfonts-terminus-4.48.orig/OFL.TXT terminus-license.txt
fetch https://int10h.org/oldschool-pc-fonts/download/oldschool_pc_font_pack_v2.2_win.zip fontpack.zip ec0aad90d3eed2d468009bd0b9baa89f8ff5e68c3d1346db7de8528ec2fa2933
python3 "$root/tools/build_period_fonts.py" fontpack.zip xfonts-terminus-4.48.orig/ter-u14n.bdf "$out"
python3 - <<'PY'
import json,pathlib
pathlib.Path('bios.json').write_text(json.dumps({'bytes':list(pathlib.Path('bios.rom').read_bytes())},separators=(',',':')))
PY
unzip -q freedos.zip 720k/x86BOOT.img
mcopy -i 720k/x86BOOT.img ::KERNEL.SYS KERNEL.SYS
mcopy -i 720k/x86BOOT.img ::FREEDOS/BIN/COMMAND.COM COMMAND.COM
dd if=/dev/zero of=boot.img bs=1024 count=360 2>/dev/null
dd if=720k/x86BOOT.img of=bootsect.bin bs=512 count=1 2>/dev/null
mformat -i boot.img -f 360 -B bootsect.bin -v NICDOS ::
cp "$client" NICDUAL.COM
mcopy -i boot.img KERNEL.SYS COMMAND.COM NICDUAL.COM ::
printf 'FILES=12\r\nBUFFERS=8\r\nSHELL=COMMAND.COM /P=FDAUTO.BAT\r\n' > FDCONFIG.SYS
printf '@ECHO OFF\r\nNICDUAL.COM /A\r\n' > FDAUTO.BAT
mcopy -i boot.img FDCONFIG.SYS FDAUTO.BAT ::
# A second boot disk invokes the actual DOS serial setup menu. The browser
# sends the selected configuration as ordinary emulated keystrokes.
cp boot.img boot-select.img
printf '@ECHO OFF\r\nNICDUAL.COM\r\n' > FDAUTO.BAT
mcopy -o -i boot-select.img FDAUTO.BAT ::
cp pcx86.js pcjs-license.txt bios.json font-1218.json boot.img boot-select.img terminus-license.txt "$out/"
cp "$root/docs/DUAL_PC_SOURCES.txt" "$out/sources.txt"
printf 'Installed PCjs + BIOS + FreeDOS dual-display assets in %s\n' "$out"
