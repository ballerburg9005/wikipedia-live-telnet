; Separate real MDA and CGA I/O, no VGA/386 instructions.
; MDA text at B000, CGA graphics at B800. Only run with both cards installed.
dual_init:
    mov ax,7
    int 10h
    push cs
    pop ds
    call mda_clear
    mov si, boot_msg
    call cga_status
    ret

; Preserve caller registers, including ES and direction.
dual_text:
    push ax
    push bx
    push cx
    push dx
    push si
    push di
    push es
    call mda_char
    call mda_cursor
    pop es
    pop di
    pop si
    pop dx
    pop cx
    pop bx
    pop ax
    ret
mda_clear:
    push es
    mov ax,0b000h
    mov es,ax
    xor di,di
    mov ax,0720h
    mov cx,2000
    rep stosw
    pop es
    mov word [cursor],0
    ret
mda_cursor:
    mov bx,[cursor]
    mov dx,3b4h
    mov al,14
    out dx,al
    inc dx
    mov al,bh
    out dx,al
    dec dx
    mov al,15
    out dx,al
    inc dx
    mov al,bl
    out dx,al
    ret
mda_char:
    cmp byte [ansi_state],0
    jne ansi_char
    cmp al,27
    je ansi_escape
    cmp al,13
    je .cr
    cmp al,10
    je .lf
    cmp al,8
    je .bs
    cmp al,32
    jb .done
    cmp al,127
    jae .done
    mov bx,[cursor]
    shl bx,1
    mov dx,0b000h
    mov es,dx
    mov ah,7
    mov [es:bx],ax
    inc word [cursor]
    jmp .bounds
.cr:
    mov ax,[cursor]
    xor dx,dx
    mov bx,80
    div bx
    sub [cursor],dx
    ret
.lf:
    add word [cursor],80
    jmp .bounds
.bs:
    cmp word [cursor],0
    je .done
    dec word [cursor]
    ret
.bounds:
    cmp word [cursor],2000
    jb .done
    mov ax,0b000h
    mov es,ax
    push ds
    mov ds,ax
    mov si,160
    xor di,di
    mov cx,1920
    rep movsw
    mov ax,0720h
    mov cx,80
    rep stosw
    pop ds
    sub word [cursor],80
.done:
    ret
ansi_escape:
    mov byte [ansi_state],1
    ret
ansi_char:
    cmp byte [ansi_state],1
    jne .csi
    mov byte [ansi_state],0
    cmp al,'['
    jne .done
    mov byte [ansi_state],2
    mov word [ansi_first],0
    mov word [ansi_second],0
    ret
.csi:
    cmp al,'0'
    jb .finish
    cmp al,'9'
    ja .finish
    sub al,'0'
    xor ah,ah
    mov bx,ansi_first
    cmp byte [ansi_state],2
    je .num
    mov bx,ansi_second
.num:
    mov cx,ax
    mov ax,[bx]
    cmp ax,200
    ja .done
    mov dx,10
    mul dx
    add ax,cx
    mov [bx],ax
.done:
    ret
.finish:
    cmp al,';'
    jne .command
    mov byte [ansi_state],3
    ret
.command:
    mov byte [ansi_state],0
    cmp al,'J'
    jne .no_clear
    cmp word [ansi_first],2
    jne .done
    jmp mda_clear
.no_clear:
    mov bx,[ansi_first]
    or bx,bx
    jnz .n
    inc bx
.n:
    cmp al,'H'
    je .position
    cmp al,'f'
    je .position
    cmp al,'K'
    je .erase
    cmp al,'A'
    je .up
    cmp al,'B'
    je .down
    cmp al,'C'
    je .right
    cmp al,'D'
    je .left
    ret
.position:
    dec bx
    cmp bx,24
    jbe .row
    mov bx,24
.row:
    mov ax,bx
    mov bx,80
    mul bx
    mov bx,[ansi_second]
    or bx,bx
    jz .store
    dec bx
    cmp bx,79
    jbe .addcol
    mov bx,79
.addcol:
    add ax,bx
.store:
    mov [cursor],ax
    ret
.up:
    mov ax,bx
    mov bx,80
    mul bx
    jmp .subtract
.down:
    mov ax,bx
    mov bx,80
    mul bx
    jmp .add
.right:
    mov ax,bx
.add:
    add ax,[cursor]
    cmp ax,1999
    jbe .store
    mov ax,1999
    jmp .store
.left:
    mov ax,bx
.subtract:
    mov bx,[cursor]
    sub bx,ax
    jnc .subok
    xor bx,bx
.subok:
    mov [cursor],bx
    ret
.erase:
    mov ax,[cursor]
    xor dx,dx
    mov bx,80
    div bx
    mov cx,80
    sub cx,dx
    mov di,[cursor]
    shl di,1
    mov ax,0b000h
    mov es,ax
    mov ax,0720h
    rep stosw
    ret

; CGA controller: program only color board, never BIOS active screen.
; 6845 register values for 80x25 and 320x200 modes.
cga_program:
    push ax
    push bx
    push cx
    push dx
    push si
    mov dx,3d8h
    xor al,al
    out dx,al
    mov dx,3d4h
    xor bx,bx
    mov cx,16
.reg:
    mov al,bl
    out dx,al
    inc dx
    lodsb
    out dx,al
    dec dx
    inc bx
    loop .reg
    pop si
    pop dx
    pop cx
    pop bx
    pop ax
    mov dx,3d8h
    out dx,al
    inc dx
    mov al,30h
    out dx,al
    ret
cga_status:
    ; SI points to a resident, NUL-terminated status string.
    push si
    mov si,cga_text_regs
    mov al,29h
    call cga_program
    pop si
    mov ax,0b800h
    mov es,ax
    xor di,di
    mov cx,80
.msg:
    lodsb
    test al,al
    jz .blank
    mov ah,0fh
    stosw
    loop .msg
    jmp .rest
.blank:
    mov ax,0720h
    rep stosw
.rest:
    mov word [clear_pos],160
    ret
; Clear the unused rows in short bursts between serial polls.
dual_work:
    push ax
    push bx
    push cx
    push dx
    push si
    push di
    push es
    cmp byte [work_state],1
    je .decode
    cmp byte [work_state],2
    je .draw
    mov di,[clear_pos]
    cmp di,4000
    jae .done
    mov ax,0b800h
    mov es,ax
    mov ax,0720h
    mov cx,20
    rep stosw
    mov [clear_pos],di
    jmp .done
.decode:
    call decode_one
    jmp .done
.draw:
    call draw_one
.done:
    pop es
    pop di
    pop si
    pop dx
    pop cx
    pop bx
    pop ax
    ret

; Printable frame recognizer. Partial prefix is replayed as text on mismatch.
dual_rx:
    push ax
    push bx
    push cx
    push dx
    push si
    push di
    push es
    cmp byte [rx_state],1
    je header_byte
    cmp byte [rx_state],2
    je base64_byte
    cmp byte [rx_state],3
    je footer_byte
    xor bx,bx
    mov bl,[prefix_pos]
    cmp al,[prefix+bx]
    jne .mismatch
    inc bl
    cmp bl,prefix_len
    jb .prefix
    mov byte [rx_state],1
    mov byte [header_pos],0
    mov byte [prefix_pos],0
    mov word [frame_len],0
    jmp rx_return
.prefix:
    mov [prefix_pos],bl
    jmp rx_return
.mismatch:
    mov byte [prefix_pos],0
    push ax
    mov cx,bx
    mov si,prefix
    jcxz .replaydone
.replay:
    lodsb
    call dual_text
    loop .replay
.replaydone:
    pop ax
    cmp al,'B'
    jne .plain
    mov byte [prefix_pos],1
    jmp rx_return
.plain:
    call dual_text
    jmp rx_return
header_byte:
    cmp byte [header_pos],0
    jne .digest
    cmp al,' '
    je .space
    cmp al,'0'
    jb rx_fail
    cmp al,'9'
    ja rx_fail
    sub al,'0'
    xor ah,ah
    mov bx,ax
    mov ax,[frame_len]
    cmp ax,1600
    ja rx_fail
    mov cx,10
    mul cx
    add ax,bx
    cmp ax,16006
    ja rx_fail
    mov [frame_len],ax
    jmp rx_return
.space:
    cmp word [frame_len],7
    jb rx_fail
    mov byte [header_pos],1
    jmp rx_return
.digest:
    cmp byte [header_pos],65
    jae .end
    cmp al,'0'
    jb rx_fail
    cmp al,'9'
    jbe .ok
    cmp al,'a'
    jb rx_fail
    cmp al,'f'
    ja rx_fail
.ok:
    inc byte [header_pos]
    jmp rx_return
.end:
    cmp al,13
    je rx_return
    cmp al,10
    jne rx_fail
    mov byte [rx_state],2
    mov byte [work_state],0
    mov word [frame_pos],0
    mov byte [b64_bits],0
    mov word [b64_acc],0
    mov word [b64_count],0
    mov ax,[frame_len]
    add ax,2
    xor dx,dx
    mov bx,3
    div bx
    shl ax,1
    shl ax,1
    mov [b64_expected],ax
    mov si,rx_msg
    call cga_status
    jmp rx_return
base64_byte:
    cmp al,13
    je rx_return
    cmp al,10
    je rx_return
    cmp al,'='
    je .pad
    cmp al,'A'
    jb .symbols
    cmp al,'Z'
    ja .lower
    sub al,'A'
    jmp .bits
.lower:
    cmp al,'a'
    jb rx_fail
    cmp al,'z'
    ja rx_fail
    sub al,'a'-26
    jmp .bits
.symbols:
    cmp al,'0'
    jb .punct
    cmp al,'9'
    ja rx_fail
    sub al,'0'-52
    jmp .bits
.punct:
    cmp al,'+'
    jne .slash
    mov al,62
    jmp .bits
.slash:
    cmp al,'/'
    jne rx_fail
    mov al,63
.bits:
    xor ah,ah
    mov bx,[b64_acc]
    mov cl,6
    shl bx,cl
    or bx,ax
    mov [b64_acc],bx
    add byte [b64_bits],6
    cmp byte [b64_bits],8
    jb .count
    sub byte [b64_bits],8
    mov cl,[b64_bits]
    shr bx,cl
    mov di,[frame_pos]
    cmp di,[frame_len]
    jae rx_fail
    mov [frame_buf+di],bl
    inc word [frame_pos]
    jmp .count
.pad:
    mov ax,[frame_pos]
    cmp ax,[frame_len]
    jne rx_fail
.count:
    inc word [b64_count]
    mov ax,[b64_count]
    cmp ax,[b64_expected]
    jb rx_return
    mov ax,[frame_pos]
    cmp ax,[frame_len]
    jne rx_fail
    mov byte [rx_state],3
    mov byte [footer_pos],0
    jmp rx_return
footer_byte:
    cmp byte [footer_pos],0
    jne .match
    cmp al,13
    je rx_return
    cmp al,10
    je rx_return
.match:
    xor bx,bx
    mov bl,[footer_pos]
    cmp al,[footer+bx]
    jne rx_fail
    inc byte [footer_pos]
    cmp byte [footer_pos],footer_len
    jb rx_return
    mov byte [rx_state],0
    call decode_init
    jmp rx_return
rx_fail:
    mov byte [rx_state],0
    mov byte [prefix_pos],0
    mov byte [work_state],0
    mov si,error_msg
    call cga_status
rx_return:
    pop es
    pop di
    pop si
    pop dx
    pop cx
    pop bx
    pop ax
    ret

decode_init:
    cmp word [frame_buf],3143h
    jne decode_bad
    mov al,[frame_buf+2]
    mov bx,16000
    cmp al,1
    je .size
    mov bx,4000
    cmp al,2
    je .size
    mov bx,1000
    cmp al,4
    jne decode_bad
.size:
    mov [raw_len],bx
    mov [pic_scale],al
    cmp byte [frame_buf+3],1
    ja decode_bad
    mov word [crc],0ffffh
    mov si,frame_buf
    mov cx,4
.initcrc:
    lodsb
    push cx
    call crc_byte
    pop cx
    loop .initcrc
    mov word [decode_pos],6
    mov word [raw_pos],0
    mov byte [run_left],0
    mov byte [run_repeat],0
    mov byte [work_state],1
    ret
; One raw byte or one packet per idle iteration.
decode_one:
    mov di,[raw_pos]
    cmp di,[raw_len]
    je .finish
    mov si,[decode_pos]
    cmp byte [frame_buf+3],0
    je .literal
    cmp byte [run_left],0
    jne .run
    cmp si,[frame_len]
    jae decode_bad
    mov al,[frame_buf+si]
    inc si
    mov ah,al
    and al,127
    inc al
    mov [run_left],al
    and ah,80h
    mov [run_repeat],ah
    jz .run
    cmp si,[frame_len]
    jae decode_bad
    mov al,[frame_buf+si]
    inc si
    mov [repeat_value],al
.run:
    dec byte [run_left]
    cmp byte [run_repeat],0
    je .literal
    mov al,[repeat_value]
    jmp .emit
.literal:
    cmp si,[frame_len]
    jae decode_bad
    mov al,[frame_buf+si]
    inc si
.emit:
    mov [decode_pos],si
    mov [raw_buf+di],al
    inc word [raw_pos]
    call crc_byte
    ret
.finish:
    mov ax,[decode_pos]
    cmp ax,[frame_len]
    jne decode_bad
    cmp byte [run_left],0
    jne decode_bad
    mov ax,[crc]
    xchg al,ah
    cmp ax,[frame_buf+4]
    jne decode_bad
    mov si,cga_gfx_regs
    mov al,0ah
    call cga_program
    mov word [clear_pos],4000
    mov byte [work_state],2
    mov word [draw_row],0
    mov word [draw_y],0
    mov word [draw_x],0
    mov word [draw_dst],0
    mov ax,80
    div byte [pic_scale]
    xor ah,ah
    mov [draw_width],ax
    ret
decode_bad:
    mov byte [work_state],0
    mov si,error_msg
    call cga_status
    ret
crc_byte:
    mov bx,[crc]
    xor bh,al
    mov cx,8
.bit:
    shl bx,1
    jnc .next
    xor bx,1021h
.next:
    loop .bit
    mov [crc],bx
    ret

draw_one:
    mov si,[draw_row]
    add si,[draw_x]
    xor bx,bx
    mov bl,[raw_buf+si]
    mov ax,0b800h
    mov es,ax
    mov di,[draw_dst]
    cmp byte [pic_scale],1
    jne .two
    mov al,bl
    stosb
    jmp .next
.two:
    cmp byte [pic_scale],2
    jne .four
    shl bx,1
    mov ax,[expand2+bx]
    stosw
    jmp .next
.four:
    shl bx,1
    shl bx,1
    mov ax,[expand4+bx]
    stosw
    mov ax,[expand4+bx+2]
    stosw
.next:
    mov [draw_dst],di
    inc word [draw_x]
    mov ax,[draw_x]
    cmp ax,[draw_width]
    jb .end
    mov word [draw_x],0
    inc word [draw_y]
    mov ax,[draw_y]
    cmp ax,200
    jae .done
    div byte [pic_scale]
    or ah,ah
    jnz .same
    mov ax,[draw_width]
    add [draw_row],ax
.same:
    mov ax,[draw_y]
    mov bx,ax
    and bx,1
    shr ax,1
    mov cx,80
    mul cx
    or bx,bx
    jz .bank
    add ax,2000h
.bank:
    mov [draw_dst],ax
.end:
    ret
.done:
    mov byte [work_state],0
    ret

cga_text_regs db 71h,50h,5ah,0ah,1fh,6,19h,1ch,2,7,6,7,0,0,0,0
cga_gfx_regs db 38h,28h,2dh,0ah,7fh,6,64h,70h,2,1,6,7,0,0,0,0
boot_msg db "NIC / CGA DISPLAY  320 x 200   RNET-CGA   STANDBY",0
rx_msg db "NIC / CGA DISPLAY  RECEIVING C1 FRAME ...",0
error_msg db "NIC / CGA DISPLAY  INVALID FRAME - REQUEST AGAIN",0
prefix db "BEGIN RNET-CGA "
prefix_len equ $-prefix
footer db "END RNET-CGA"
footer_len equ $-footer
cursor dw 0
ansi_state db 0
ansi_first dw 0
ansi_second dw 0
prefix_pos db 0
rx_state db 0
header_pos db 0
frame_len dw 0
frame_pos dw 0
b64_bits db 0
b64_acc dw 0
b64_count dw 0
b64_expected dw 0
footer_pos db 0
clear_pos dw 4000
work_state db 0
crc dw 0
pic_scale db 0
raw_len dw 0
raw_pos dw 0
decode_pos dw 0
run_left db 0
run_repeat db 0
repeat_value db 0
draw_width dw 0
draw_row dw 0
draw_y dw 0
draw_x dw 0
draw_dst dw 0
expand2:
    db 0,0
    db 0,5
    db 0,10
    db 0,15
    db 0,80
    db 0,85
    db 0,90
    db 0,95
    db 0,160
    db 0,165
    db 0,170
    db 0,175
    db 0,240
    db 0,245
    db 0,250
    db 0,255
    db 5,0
    db 5,5
    db 5,10
    db 5,15
    db 5,80
    db 5,85
    db 5,90
    db 5,95
    db 5,160
    db 5,165
    db 5,170
    db 5,175
    db 5,240
    db 5,245
    db 5,250
    db 5,255
    db 10,0
    db 10,5
    db 10,10
    db 10,15
    db 10,80
    db 10,85
    db 10,90
    db 10,95
    db 10,160
    db 10,165
    db 10,170
    db 10,175
    db 10,240
    db 10,245
    db 10,250
    db 10,255
    db 15,0
    db 15,5
    db 15,10
    db 15,15
    db 15,80
    db 15,85
    db 15,90
    db 15,95
    db 15,160
    db 15,165
    db 15,170
    db 15,175
    db 15,240
    db 15,245
    db 15,250
    db 15,255
    db 80,0
    db 80,5
    db 80,10
    db 80,15
    db 80,80
    db 80,85
    db 80,90
    db 80,95
    db 80,160
    db 80,165
    db 80,170
    db 80,175
    db 80,240
    db 80,245
    db 80,250
    db 80,255
    db 85,0
    db 85,5
    db 85,10
    db 85,15
    db 85,80
    db 85,85
    db 85,90
    db 85,95
    db 85,160
    db 85,165
    db 85,170
    db 85,175
    db 85,240
    db 85,245
    db 85,250
    db 85,255
    db 90,0
    db 90,5
    db 90,10
    db 90,15
    db 90,80
    db 90,85
    db 90,90
    db 90,95
    db 90,160
    db 90,165
    db 90,170
    db 90,175
    db 90,240
    db 90,245
    db 90,250
    db 90,255
    db 95,0
    db 95,5
    db 95,10
    db 95,15
    db 95,80
    db 95,85
    db 95,90
    db 95,95
    db 95,160
    db 95,165
    db 95,170
    db 95,175
    db 95,240
    db 95,245
    db 95,250
    db 95,255
    db 160,0
    db 160,5
    db 160,10
    db 160,15
    db 160,80
    db 160,85
    db 160,90
    db 160,95
    db 160,160
    db 160,165
    db 160,170
    db 160,175
    db 160,240
    db 160,245
    db 160,250
    db 160,255
    db 165,0
    db 165,5
    db 165,10
    db 165,15
    db 165,80
    db 165,85
    db 165,90
    db 165,95
    db 165,160
    db 165,165
    db 165,170
    db 165,175
    db 165,240
    db 165,245
    db 165,250
    db 165,255
    db 170,0
    db 170,5
    db 170,10
    db 170,15
    db 170,80
    db 170,85
    db 170,90
    db 170,95
    db 170,160
    db 170,165
    db 170,170
    db 170,175
    db 170,240
    db 170,245
    db 170,250
    db 170,255
    db 175,0
    db 175,5
    db 175,10
    db 175,15
    db 175,80
    db 175,85
    db 175,90
    db 175,95
    db 175,160
    db 175,165
    db 175,170
    db 175,175
    db 175,240
    db 175,245
    db 175,250
    db 175,255
    db 240,0
    db 240,5
    db 240,10
    db 240,15
    db 240,80
    db 240,85
    db 240,90
    db 240,95
    db 240,160
    db 240,165
    db 240,170
    db 240,175
    db 240,240
    db 240,245
    db 240,250
    db 240,255
    db 245,0
    db 245,5
    db 245,10
    db 245,15
    db 245,80
    db 245,85
    db 245,90
    db 245,95
    db 245,160
    db 245,165
    db 245,170
    db 245,175
    db 245,240
    db 245,245
    db 245,250
    db 245,255
    db 250,0
    db 250,5
    db 250,10
    db 250,15
    db 250,80
    db 250,85
    db 250,90
    db 250,95
    db 250,160
    db 250,165
    db 250,170
    db 250,175
    db 250,240
    db 250,245
    db 250,250
    db 250,255
    db 255,0
    db 255,5
    db 255,10
    db 255,15
    db 255,80
    db 255,85
    db 255,90
    db 255,95
    db 255,160
    db 255,165
    db 255,170
    db 255,175
    db 255,240
    db 255,245
    db 255,250
    db 255,255
expand4:
    db 0,0,0,0
    db 0,0,0,85
    db 0,0,0,170
    db 0,0,0,255
    db 0,0,85,0
    db 0,0,85,85
    db 0,0,85,170
    db 0,0,85,255
    db 0,0,170,0
    db 0,0,170,85
    db 0,0,170,170
    db 0,0,170,255
    db 0,0,255,0
    db 0,0,255,85
    db 0,0,255,170
    db 0,0,255,255
    db 0,85,0,0
    db 0,85,0,85
    db 0,85,0,170
    db 0,85,0,255
    db 0,85,85,0
    db 0,85,85,85
    db 0,85,85,170
    db 0,85,85,255
    db 0,85,170,0
    db 0,85,170,85
    db 0,85,170,170
    db 0,85,170,255
    db 0,85,255,0
    db 0,85,255,85
    db 0,85,255,170
    db 0,85,255,255
    db 0,170,0,0
    db 0,170,0,85
    db 0,170,0,170
    db 0,170,0,255
    db 0,170,85,0
    db 0,170,85,85
    db 0,170,85,170
    db 0,170,85,255
    db 0,170,170,0
    db 0,170,170,85
    db 0,170,170,170
    db 0,170,170,255
    db 0,170,255,0
    db 0,170,255,85
    db 0,170,255,170
    db 0,170,255,255
    db 0,255,0,0
    db 0,255,0,85
    db 0,255,0,170
    db 0,255,0,255
    db 0,255,85,0
    db 0,255,85,85
    db 0,255,85,170
    db 0,255,85,255
    db 0,255,170,0
    db 0,255,170,85
    db 0,255,170,170
    db 0,255,170,255
    db 0,255,255,0
    db 0,255,255,85
    db 0,255,255,170
    db 0,255,255,255
    db 85,0,0,0
    db 85,0,0,85
    db 85,0,0,170
    db 85,0,0,255
    db 85,0,85,0
    db 85,0,85,85
    db 85,0,85,170
    db 85,0,85,255
    db 85,0,170,0
    db 85,0,170,85
    db 85,0,170,170
    db 85,0,170,255
    db 85,0,255,0
    db 85,0,255,85
    db 85,0,255,170
    db 85,0,255,255
    db 85,85,0,0
    db 85,85,0,85
    db 85,85,0,170
    db 85,85,0,255
    db 85,85,85,0
    db 85,85,85,85
    db 85,85,85,170
    db 85,85,85,255
    db 85,85,170,0
    db 85,85,170,85
    db 85,85,170,170
    db 85,85,170,255
    db 85,85,255,0
    db 85,85,255,85
    db 85,85,255,170
    db 85,85,255,255
    db 85,170,0,0
    db 85,170,0,85
    db 85,170,0,170
    db 85,170,0,255
    db 85,170,85,0
    db 85,170,85,85
    db 85,170,85,170
    db 85,170,85,255
    db 85,170,170,0
    db 85,170,170,85
    db 85,170,170,170
    db 85,170,170,255
    db 85,170,255,0
    db 85,170,255,85
    db 85,170,255,170
    db 85,170,255,255
    db 85,255,0,0
    db 85,255,0,85
    db 85,255,0,170
    db 85,255,0,255
    db 85,255,85,0
    db 85,255,85,85
    db 85,255,85,170
    db 85,255,85,255
    db 85,255,170,0
    db 85,255,170,85
    db 85,255,170,170
    db 85,255,170,255
    db 85,255,255,0
    db 85,255,255,85
    db 85,255,255,170
    db 85,255,255,255
    db 170,0,0,0
    db 170,0,0,85
    db 170,0,0,170
    db 170,0,0,255
    db 170,0,85,0
    db 170,0,85,85
    db 170,0,85,170
    db 170,0,85,255
    db 170,0,170,0
    db 170,0,170,85
    db 170,0,170,170
    db 170,0,170,255
    db 170,0,255,0
    db 170,0,255,85
    db 170,0,255,170
    db 170,0,255,255
    db 170,85,0,0
    db 170,85,0,85
    db 170,85,0,170
    db 170,85,0,255
    db 170,85,85,0
    db 170,85,85,85
    db 170,85,85,170
    db 170,85,85,255
    db 170,85,170,0
    db 170,85,170,85
    db 170,85,170,170
    db 170,85,170,255
    db 170,85,255,0
    db 170,85,255,85
    db 170,85,255,170
    db 170,85,255,255
    db 170,170,0,0
    db 170,170,0,85
    db 170,170,0,170
    db 170,170,0,255
    db 170,170,85,0
    db 170,170,85,85
    db 170,170,85,170
    db 170,170,85,255
    db 170,170,170,0
    db 170,170,170,85
    db 170,170,170,170
    db 170,170,170,255
    db 170,170,255,0
    db 170,170,255,85
    db 170,170,255,170
    db 170,170,255,255
    db 170,255,0,0
    db 170,255,0,85
    db 170,255,0,170
    db 170,255,0,255
    db 170,255,85,0
    db 170,255,85,85
    db 170,255,85,170
    db 170,255,85,255
    db 170,255,170,0
    db 170,255,170,85
    db 170,255,170,170
    db 170,255,170,255
    db 170,255,255,0
    db 170,255,255,85
    db 170,255,255,170
    db 170,255,255,255
    db 255,0,0,0
    db 255,0,0,85
    db 255,0,0,170
    db 255,0,0,255
    db 255,0,85,0
    db 255,0,85,85
    db 255,0,85,170
    db 255,0,85,255
    db 255,0,170,0
    db 255,0,170,85
    db 255,0,170,170
    db 255,0,170,255
    db 255,0,255,0
    db 255,0,255,85
    db 255,0,255,170
    db 255,0,255,255
    db 255,85,0,0
    db 255,85,0,85
    db 255,85,0,170
    db 255,85,0,255
    db 255,85,85,0
    db 255,85,85,85
    db 255,85,85,170
    db 255,85,85,255
    db 255,85,170,0
    db 255,85,170,85
    db 255,85,170,170
    db 255,85,170,255
    db 255,85,255,0
    db 255,85,255,85
    db 255,85,255,170
    db 255,85,255,255
    db 255,170,0,0
    db 255,170,0,85
    db 255,170,0,170
    db 255,170,0,255
    db 255,170,85,0
    db 255,170,85,85
    db 255,170,85,170
    db 255,170,85,255
    db 255,170,170,0
    db 255,170,170,85
    db 255,170,170,170
    db 255,170,170,255
    db 255,170,255,0
    db 255,170,255,85
    db 255,170,255,170
    db 255,170,255,255
    db 255,255,0,0
    db 255,255,0,85
    db 255,255,0,170
    db 255,255,0,255
    db 255,255,85,0
    db 255,255,85,85
    db 255,255,85,170
    db 255,255,85,255
    db 255,255,170,0
    db 255,255,170,85
    db 255,255,170,170
    db 255,255,170,255
    db 255,255,255,0
    db 255,255,255,85
    db 255,255,255,170
    db 255,255,255,255

section .bss
frame_buf resb 16006
raw_buf resb 16000
