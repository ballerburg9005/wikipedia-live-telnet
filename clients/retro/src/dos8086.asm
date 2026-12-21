; Native 8086/8088 DOS serial terminal. No TCP/IP stack required.
; Use a Telnet-aware modem or tools/serial_bridge.py.
bits 16
cpu 8086
org 100h
start:
    push cs
    pop ds
%ifdef NIC_DUAL
    cld
    call dual_init
%endif
    mov si, title
    call puts
%ifdef NIC_DUAL
    ; /A selects COM1, 9600, no CTS for the browser boot disk.
    cmp word [81h], 2f20h
    jne .manual
    mov al,[83h]
    and al,0dfh
    cmp al,'A'
    jne .manual
    mov ax,40h
    mov es,ax
    mov ax,[es:0]
    or ax,ax
    jz invalid
    mov [port],ax
    mov word [divisor],12
    jmp .no_cts
.manual:
%endif
    mov si, choose_port
    call puts
    mov ah, 0
    int 16h
    cmp al, '1'
    jb invalid
    cmp al, '4'
    ja invalid
    sub al, '1'
    xor ah, ah
    shl ax, 1
    mov bx, ax
    push es
    mov ax, 40h
    mov es, ax
    mov ax, [es:bx]
    pop es
    or ax, ax
    jz invalid
    mov [port], ax
    mov si, choose_baud
    call puts
    mov ah, 0
    int 16h
    cmp al, '1'
    jb invalid
    cmp al, '7'
    ja invalid
    sub al, '1'
    xor ah, ah
    shl ax, 1
    mov bx, ax
    mov ax, [divisors+bx]
    mov [divisor], ax
    mov si, choose_flow
    call puts
    mov ah, 0
    int 16h
    cmp al, '2'
    jne .no_cts
    mov byte [cts], 1
.no_cts:
    ; Preserve UART configuration, even if DLAB was originally set.
    mov dx, [port]
    add dx, 3
    in al, dx
    mov [old_lcr], al
    and al, 7fh
    out dx, al
    sub dx, 2
    in al, dx
    mov [old_ier], al
    xor al, al
    out dx, al
    add dx, 3
    in al, dx
    mov [old_mcr], al
    mov al, 3
    out dx, al
    dec dx
    mov al, 80h
    out dx, al
    sub dx, 3
    in al, dx
    mov [old_dll], al
    mov ax, [divisor]
    out dx, al
    inc dx
    in al, dx
    mov [old_dlm], al
    mov ax, [divisor]
    mov al, ah
    out dx, al
    add dx, 2
    mov al, 3
    out dx, al
    mov si, ready
    call puts
.loop:
    ; A single character per pass, interleaved with keyboard polling.
    mov dx, [port]
    add dx, 5
    in al, dx
    test al, 1
    jz .keys
    sub dx, 5
    in al, dx
    call received
.keys:
%ifdef NIC_DUAL
    call dual_work
%endif
    mov ah, 1
    int 16h
    jz .loop
    xor ah, ah
    int 16h
    cmp al, 24
    je menu
    cmp al, 27
    je menu
    or al, al
    jnz .ascii
    ; BIOS extended keyboard: arrows are NIC paging/selection letters.
    cmp ah, 48h
    jne .down
    mov al, 'k'
    jmp .tx
.down:
    cmp ah, 50h
    jne .left
    mov al, 'j'
    jmp .tx
.left:
    cmp ah, 4bh
    jne .right
    mov al, 'h'
    jmp .tx
.right:
    cmp ah, 4dh
    jne .loop
    mov al, 'l'
    jmp .tx
.ascii:
    cmp al, 3
    je .tx
    cmp al, 8
    je .tx
    cmp al, 13
    je .tx
    cmp al, 32
    jb .loop
    cmp al, 127
    jae .loop
.tx:
    call send
    jmp .loop
menu:
    mov si, local_menu
    call puts
    xor ah, ah
    int 16h
    and al, 0dfh
    cmp al, 'Q'
    je exit
    cmp al, 'B'
    jne start.loop
    ; Send ESC (local menu is also usable without an Escape key).
    mov al, 27
    call send
    jmp start.loop

; Drop unsupported controls: this is a dumb ASCII terminal.
received:
%ifdef NIC_DUAL
    jmp dual_rx
%endif
    cmp al, 8
    je putc
    cmp al, 13
    je putc
    cmp al, 10
    je putc
    cmp al, 32
    jb .done
    cmp al, 127
    jae .done
    jmp putc
.done:
    ret

; Hardware CTS optional, THRE always checked; bounded wait.
; RX is serviced while waiting so slow modem output needn't corrupt input.
send:
    mov [outchar], al
    mov cx, 0ffffh
.wait:
    mov dx, [port]
    add dx, 5
    in al, dx
    test al, 1
    jz .txcheck
    push cx
    sub dx, 5
    in al, dx
    call received
    pop cx
.txcheck:
    mov dx, [port]
    add dx, 5
    in al, dx
    test al, 20h
    jz .again
    cmp byte [cts], 0
    je .send
    inc dx
    in al, dx
    test al, 10h
    jz .again
.send:
    mov dx, [port]
    mov al, [outchar]
    out dx, al
    ret
.again:
    loop .wait
    mov si, tx_error
    call puts
    ret
; BIOS teletype uses active page, preserving registers.
putc:
%ifdef NIC_DUAL
    jmp dual_text
%endif
    push ax
    push bx
    push cx
    push dx
    push si
    push di
    push bp
    push ax
    mov ah, 0fh
    int 10h
    pop ax
    mov ah, 0eh
    mov bl, 7
    int 10h
    pop bp
    pop di
    pop si
    pop dx
    pop cx
    pop bx
    pop ax
    ret
puts:
    lodsb
    or al, al
    jz .done
    call putc
    jmp puts
.done:
    ret
exit:
    mov dx, [port]
    add dx, 3
    mov al, 80h
    out dx, al
    sub dx, 3
    mov al, [old_dll]
    out dx, al
    inc dx
    mov al, [old_dlm]
    out dx, al
    add dx, 2
    mov al, [old_lcr]
    and al, 7fh
    out dx, al
    sub dx, 2
    mov al, [old_ier]
    out dx, al
    add dx, 3
    mov al, [old_mcr]
    out dx, al
    dec dx
    mov al, [old_lcr]
    out dx, al
    mov ax, 4c00h
    int 21h
invalid:
    mov si, bad_port
    call puts
    mov ax, 4c01h
    int 21h
%ifdef NIC_DUAL
title db 13,10,"WIKI TELNET NIC / MDA + CGA",13,10,0
%else
title db 13,10,"WIKI TELNET NIC / IBM PC SERIAL",13,10,0
%endif
choose_port db "BIOS COM port 1-4: ",0
choose_baud db 13,10,"1=300 2=600 3=1200 4=2400 5=4800 6=9600 7=19200: ",0
choose_flow db 13,10,"Flow: 1=none 2=CTS transmit: ",0
%ifdef NIC_DUAL
ready db 13,10,"80x25 ANSI ASCII / companion cga.",13,10,"Dial modem or wait for serial bridge. Ctrl-X or Esc: local menu.",13,10,0
%else
ready db 13,10,"Use actual screen size, dumb ASCII, graphics none.",13,10,"Dial modem or wait for serial bridge. Ctrl-X or Esc: local menu.",13,10,0
%endif
local_menu db 13,10,"LOCAL: Q quit, B send Escape, other resume",13,10,0
tx_error db 13,10,"[Serial TX busy; retry key]",13,10,0
bad_port db 13,10,"Invalid selection / COM not installed.",13,10,0
divisors dw 384,192,96,48,24,12,6
port dw 0
divisor dw 0
cts db 0
outchar db 0
old_lcr db 0
old_ier db 0
old_mcr db 0
old_dll db 0
old_dlm db 0

%ifdef NIC_DUAL
%include "../src/dual_video.inc"
%endif
