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
