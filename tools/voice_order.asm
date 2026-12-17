; Order ADPCM subtitles in bank $7F. A = segment index on start (carry set).
; VBlank tick (carry clear) anchors to ADPCM status $180C bit 3.
; Cue format matches voice.asm, with one tile buffer at $300-$347.

ptr = $00
bat = $06c4

    bcs start

tick:
    lda $180c
    and #8
    beq silent
    lda state
    bne running
    lda #1
    sta state
    stz count
    stz count+1
    stz shown+1
    lda #lo(cues)
    sta cue
    lda #hi(cues)
    sta cue+1
    bra gate
running:
    cmp #1
    bne gate
    inc count
    bne gate
    inc count+1
    bra gate
silent:
    lda state
    cmp #1
    bne gate
    lda #2
    sta state
gate:
    ; The interrupted PC is S+10/S+11 in the resident IRQ trampoline.
    ; Touch VDC/VCE only while the main thread waits at the BIOS VBlank PC.
    tsx
    lda $210b,x
    cmp #$e3
    bne done
    lda $210a,x
    cmp #$c1
    beq safe
    cmp #$c4
    bne done
safe:
    lda ptr
    pha
    lda ptr+1
    pha
    lda state
    cmp #2
    beq finish
    cmp #1
    bne restore_ptr
    jsr update
    bra restore_ptr
finish:
    jsr unborrow
    rmb4 $f5
restore_ptr:
    pla
    sta ptr+1
    pla
    sta ptr
done:
    rts

start:
    php
    sei
    sta mode
    stz state
    stz borrowed
    lda #$e3
    sta bathigh
    lda #$e0
    sta palbase
    lda mode
    cmp #3
    bcc intro
    lda #$f3
    sta bathigh
    lda #$f0
    sta palbase
intro:
    lda #lo(irq)
    sta $2208
    lda #hi(irq)
    sta $2209
    smb4 $f5
    plp
    rts

update:
    lda cue
    sta ptr
    lda cue+1
    sta ptr+1
seek:
    ldy #2
    lda count
    cmp (ptr),y
    iny
    lda count+1
    sbc (ptr),y
    bcc found
    iny
    lda (ptr),y
    tax
    iny
    lda (ptr),y
    sta ptr+1
    stx ptr
    bra seek
found:
    lda ptr
    sta cue
    lda ptr+1
    sta cue+1
    lda count
    cmp (ptr)
    lda count+1
    ldy #1
    sbc (ptr),y
    bcc idle
    lda ptr
    cmp shown
    bne fresh
    lda ptr+1
    cmp shown+1
    bne fresh
    rts
fresh:
    lda borrowed
    bne borrowed_already
    jsr borrow
borrowed_already:
    ldx #255
    jsr upload
    lda ptr
    sta shown
    lda ptr+1
    sta shown+1
    jmp cells
idle:
    jsr unborrow
    stz shown+1
    rts

; Save original BAT words and the two palette entries before drawing.
borrow:
    lda #1
    sta borrowed
    lda palbase
    sta $0402
    stz $0403
    lda $0404
    sta oldpal
    lda $0405
    sta oldpal+1
    lda $0404
    sta oldpal+2
    lda $0405
    sta oldpal+3
    lda palbase
    sta $0402
    stz $0403
    stz $0404
    stz $0405
    lda #$ff
    sta $0404
    lda #1
    sta $0405
    lda #lo(bat)
    sta row
    lda #hi(bat)
    sta row+1
    clx
readrow:
    st0 #1
    lda row
    sta !$0002
    lda row+1
    sta !$0003
    st0 #2
    ldy #24
readcell:
    lda !$0002
    sta saved,x
    inx
    lda !$0003
    sta saved,x
    inx
    dey
    bne readcell
    lda row
    clc
    adc #64
    sta row
    bcc readnext
    inc row+1
readnext:
    cpx #144
    bne readrow
    rts

unborrow:
    lda borrowed
    beq restored
    stz borrowed
    lda #lo(bat)
    sta row
    lda #hi(bat)
    sta row+1
    clx
writerow:
    st0 #0
    lda row
    sta !$0002
    lda row+1
    sta !$0003
    st0 #2
    ldy #24
writecell:
    lda saved,x
    sta !$0002
    inx
    lda saved,x
    sta !$0003
    inx
    dey
    bne writecell
    lda row
    clc
    adc #64
    sta row
    bcc writenext
    inc row+1
writenext:
    cpx #144
    bne writerow
    lda palbase
    sta $0402
    stz $0403
    lda oldpal
    sta $0404
    lda oldpal+1
    sta $0405
    lda oldpal+2
    sta $0404
    lda oldpal+3
    sta $0405
restored:
    rts

; Write the 3 x 24 BAT cells: data tiles inside each row span, else blank.
cells:
    ldy #6
    lda (ptr),y
    sta blank
    inc
    sta tile
    lda #lo(bat)
    sta row
    lda #hi(bat)
    sta row+1
    ldy #9
cellrow:
    st0 #0
    lda row
    sta !$0002
    lda row+1
    sta !$0003
    st0 #2
    lda (ptr),y
    sta first
    iny
    clc
    adc (ptr),y
    sta last
    iny
    clx
cell:
    lda blank
    cpx first
    bcc put
    cpx last
    bcs put
    lda tile
    inc tile
put:
    sta !$0002
    lda bathigh
    sta !$0003
    inx
    cpx #24
    bne cell
    lda row
    clc
    adc #64
    sta row
    bcc rowdone
    inc row+1
rowdone:
    cpy #15
    bne cellrow
    rts

; Upload at most X more tiles of the cue at ptr to its VRAM buffer.
upload:
    stx quota
    lda ptr
    cmp pending
    bne restart
    lda ptr+1
    cmp pending+1
    beq resume
restart:
    lda ptr
    sta pending
    clc
    adc #15
    sta source+1
    lda ptr+1
    sta pending+1
    adc #0
    sta source+2
    stz sent
    stz vram
    ldy #7
    lda (ptr),y
    sta vram+1
resume:
    st0 #0
    lda vram
    sta !$0002
    lda vram+1
    sta !$0003
    st0 #2
next:
    ldy #8
    lda sent
    cmp (ptr),y
    bcs finished
    lda quota
    beq finished
    dec quota
    clx
line:
source:
    lda !$FFFF,x
    sta !$0002
    st2 #0
    inx
    cpx #8
    bne line
    ldx #8
upper:
    st1 #0
    st2 #0
    dex
    bne upper
    lda source+1
    clc
    adc #8
    sta source+1
    bcc moved
    inc source+2
moved:
    lda vram
    clc
    adc #16
    sta vram
    bcc placed
    inc vram+1
placed:
    inc sent
    bra next
finished:
    rts

count: .dw 0
cue: .dw 0
pending: .dw 0
vram: .dw 0
row: .dw 0
shown: .dw 0
state: .db 0
mode: .db 0
borrowed: .db 0
bathigh: .db 0
palbase: .db 0
oldpal: .ds 4
sent: .db 0
quota: .db 0
blank: .db 0
tile: .db 0
first: .db 0
last: .db 0
saved: .ds 144
cues:
