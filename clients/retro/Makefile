.PHONY: all clean
all: bin/NIC.COM bin/NIC64.PRG
build:
	mkdir -p build bin
bin/NIC.COM: src/cpm.c src/cpm_crt0.s src/wire.c src/wire.h ihx_to_com.py | build
	cd build && sdasz80 -o crt0.rel ../src/cpm_crt0.s
	cd build && sdcc -mz80 --opt-code-size -c ../src/wire.c
	cd build && sdcc -mz80 --opt-code-size -c ../src/cpm.c
	cd build && sdcc -mz80 --no-std-crt0 --code-loc 0x0103 --data-loc 0x3000 crt0.rel cpm.rel wire.rel -o nic.ihx
	python3 ihx_to_com.py build/nic.ihx $@
bin/NIC64.PRG: src/c64.c src/wire.c src/wire.h | build
	cd build && cl65 -t c64 -O -o ../$@ ../src/c64.c ../src/wire.c
clean:
	rm -rf build
.PHONY: test
test: all
	python3 tests/fixture.py > build/frames.txt
	python3 tests/fixture.py --cpm > build/cpm-frame.txt
	cc -Wall -Wextra -Werror -I src src/wire.c tests/check_wire.c -o build/check_wire
	build/check_wire < build/frames.txt
	cd build && cl65 -t sim6502 -O -I ../src ../src/wire.c ../tests/check_wire.c -o check6502
	sim65 build/check6502 < build/frames.txt
	cc tests/cpm_harness.c -lz80ex -o build/cpm_harness
	build/cpm_harness bin/NIC.COM build/cpm-frame.txt
	build/cpm_harness bin/NIC.COM build/cpm-frame.txt --osborne
	build/cpm_harness bin/NIC.COM build/cpm-frame.txt --aux

# Native, standalone serial variants. Each embeds its cc65 serial driver;
# there is no disk-time dependency on a separate .ser module.
MORE65 = bin/NIC128.PRG bin/NIC64SL.PRG bin/NICPLUS4.PRG bin/NICAPPLE.AS bin/NICIIE.AS bin/NICATARI.XEX bin/NICATARIX.XEX bin/NICATMOS.TAP
all: $(MORE65)
define serial65
bin/$(1): src/serial65.c src/wire.c src/wire.h | build
	cd build && cl65 -t $(2) -D $(3) -O -o ../$$@ ../src/serial65.c ../src/wire.c
endef
$(eval $(call serial65,NIC128.PRG,c128,NIC_C128))
$(eval $(call serial65,NIC64SL.PRG,c64,NIC_C64))
$(eval $(call serial65,NICPLUS4.PRG,plus4,NIC_PLUS4))
$(eval $(call serial65,NICAPPLE.AS,apple2,NIC_APPLE))
$(eval $(call serial65,NICIIE.AS,apple2enh,NIC_APPLE))
$(eval $(call serial65,NICATARI.XEX,atari,NIC_ATARI))
$(eval $(call serial65,NICATARIX.XEX,atarixl,NIC_ATARI))
$(eval $(call serial65,NICATMOS.TAP,atmos,NIC_ATMOS))

all: bin/NICDOS.COM
bin/NICDOS.COM: src/dos8086.asm | build
	nasm -f bin -o $@ $<

all: bin/NIC8080.COM
bin/NIC8080.COM: src/cpm8080.s ihx_to_com.py | build
	cd build && sdasz80 -o nic8080.rel ../src/cpm8080.s
	cd build && sdldz80 -i nic8080.ihx nic8080.rel
	python3 ihx_to_com.py build/nic8080.ihx $@

# Explicit 80-column VDC entry point; use only with an 80-column display.
all: bin/NIC12880.PRG
bin/NIC12880.PRG: src/serial65.c src/wire.c src/wire.h | build
	cd build && cl65 -t c128 -D NIC_C128 -D NIC_80COL -O -o ../$@ ../src/serial65.c ../src/wire.c

.PHONY: test-8080 test-dos
test: test-8080
test-8080: bin/NIC8080.COM | build
	cc tests/cpm8080_harness.c -lz80ex -o build/cpm8080_harness
	build/cpm8080_harness bin/NIC8080.COM
test-dos: bin/NICDOS.COM
	python3 tests/dos_harness.py bin/NICDOS.COM

.PHONY: checksums
checksums: all
	cd bin && sha256sum *.COM *.PRG *.AS *.XEX *.TAP > SHA256SUMS

all: bin/NICDUAL.COM
bin/NICDUAL.COM: src/dos8086.asm src/dual_video.inc | build
	cd build && nasm -DNIC_DUAL=1 -f bin -o ../$@ ../src/dos8086.asm

.PHONY: test-dual
test-dual: bin/NICDUAL.COM
	python3 tests/dos_dual_harness.py bin/NICDUAL.COM
