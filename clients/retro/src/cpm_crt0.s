.module cpm_crt0
.globl _main
.globl s__INITIALIZER,l__INITIALIZER,s__INITIALIZED
.area _HEADER (ABS)
.org 0x0100
    jp start
.area _CODE
start:
    ld sp,(0x0006)
    ld bc,#l__INITIALIZER
    ld a,b
    or c
    jr z, run
    ld hl,#s__INITIALIZER
    ld de,#s__INITIALIZED
    ldir
run:
    call _main
    jp 0
.area _INITIALIZER
.area _DATA
.area _INITIALIZED
.area _BSS
.area _HEAP
