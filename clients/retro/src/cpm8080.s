; Native Intel 8080 / CP/M 2.2 ASCII terminal.
; Uses only 8080 instructions (assembled with Z80 assembler syntax).
; No Z80 register pairs or relative branches. Configure serial externally
; then enter data/status ports and masks. Ctrl-X menu.
.module nic8080
.area _HEADER (ABS)
.org 0x0100
start:
    ld hl,(0x0006)
    ld sp,hl
    ld hl,#title
    call puts
    ld hl,#data_prompt
    call puts
    call gethex
    ld (rx_byte+1),a
    ld (tx_byte+1),a
    ld hl,#status_prompt
    call puts
    call gethex
    ld (rx_stat+1),a
    ld (tx_stat+1),a
    ld hl,#rx_prompt
    call puts
    call gethex
    ld (rx_mask+1),a
    ld (rx_cmp+1),a
    ld hl,#tx_prompt
    call puts
    call gethex
    ld (tx_mask+1),a
    ld (tx_cmp+1),a
    ld hl,#rx_inv_prompt
    call puts
    call gethex
    ld (rx_inv+1),a
    ld hl,#tx_inv_prompt
    call puts
    call gethex
    ld (tx_inv+1),a
    ld hl,#ready
    call puts
mainloop:
rx_stat:
    in a,(0)
rx_inv:
    xor #0
rx_mask:
    and #0
rx_cmp:
    cp #0
    jp nz,keyboard
rx_byte:
    in a,(0)
    call received
keyboard:
    call key
    or a
    jp z,mainloop
    cp #24
    jp z,menu
    cp #27
    jp z,menu
    cp #3
    jp z,send_key
    cp #8
    jp z,send_key
    cp #13
    jp z,send_key
    cp #32
    jp c,mainloop
    cp #127
    jp nc,mainloop
send_key:
    call send
    jp mainloop
menu:
    ld hl,#menu_text
    call puts
    call waitkey
    and #0xdf
    cp #81
    jp z,0
    cp #66
    jp nz,mainloop
    ld a,#27
    call send
    jp mainloop

received:
    cp #8
    jp z,putc
    cp #10
    jp z,putc
    cp #13
    jp z,putc
    cp #32
    ret c
    cp #127
    ret nc
    jp putc
send:
    ld (outchar),a
    ld hl,#0xffff
send_wait:
tx_stat:
    in a,(0)
tx_inv:
    xor #0
tx_mask:
    and #0
tx_cmp:
    cp #0
    jp z,send_now
    dec hl
    ld a,h
    or l
    jp nz,send_wait
    ld hl,#tx_error
    jp puts
send_now:
    ld a,(outchar)
tx_byte:
    out (0),a
    ret

; bdos 2, preserve non-A registers
putc:
    push bc
    push de
    push hl
    ld e,a
    ld c,#2
    call 5
    pop hl
    pop de
    pop bc
    ret
puts:
    ld a,(hl)
    or a
    ret z
    call putc
    inc hl
    jp puts
key:
    push bc
    push de
    push hl
    ld c,#6
    ld e,#0xff
    call 5
    pop hl
    pop de
    pop bc
    ret
waitkey:
    call key
    or a
    jp z,waitkey
    ret
; Read precisely two hex digits then CR. Echo digits locally.
gethex:
    call digit
    add a,a
    add a,a
    add a,a
    add a,a
    ld b,a
    call digit
    or b
    ld b,a
wait_cr:
    call waitkey
    cp #13
    jp nz,wait_cr
    ld a,#13
    call putc
    ld a,#10
    call putc
    ld a,b
    ret
digit:
    call waitkey
    ld d,a
    cp #48
    jp c,digit
    cp #58
    jp c,decimal
    and #0xdf
    cp #65
    jp c,digit
    cp #71
    jp nc,digit
    sub #55
    jp digit_ok
decimal:
    sub #48
digit_ok:
    push af
    ld a,d
    call putc
    pop af
    ret
title: .ascii "WIKI TELNET NIC / INTEL 8080"
    .db 13,10
    .ascii "Configure UART externally (8N1), enter two hex digits + Enter."
    .db 13,10,0
data_prompt: .asciz "Data port: "
status_prompt: .asciz "Status port: "
rx_prompt: .asciz "RX ready mask: "
tx_prompt: .asciz "TX ready mask: "
rx_inv_prompt: .asciz "RX invert mask (00 if high): "
tx_inv_prompt: .asciz "TX invert mask (00 if high): "
ready: .ascii "Use dumb ASCII, graphics none. Ctrl-X or Esc: local menu."
    .db 13,10,0
menu_text: .db 13,10
    .ascii "LOCAL Q quit / B send Escape / other resume"
    .db 13,10,0
tx_error: .db 13,10
    .ascii "TX timeout"
    .db 13,10,0
outchar: .db 0
