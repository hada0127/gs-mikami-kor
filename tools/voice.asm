; Preview subtitle runtime. Loaded with its cues into super CD-RAM bank $7F
; and called with MPR6 = $7F. Carry set: start, carry clear: VBlank tick.
;
; Cue header: start.w end.w next.w, BAT tile offset ($00/$80), VRAM high
; byte ($10/$18), tile count, three rows of (first column, tile count).
; Then 8-byte 1bpp tiles, a blank one first, then each row span in order.
; The list ends with start = $FFFF.
; Band: BAT rows 27-29, columns 4-27, palette 15. Consecutive cues
; alternate between tiles $100 (VRAM $1000) and $180 (VRAM $1800), so the
; next cue is uploaded a few tiles per frame while the current one shows.

ptr = $00                ; borrowed zero-page pointer, saved on the stack
bat = $06C4              ; row 27, column 4
chunk = 6                ; tiles uploaded per frame ahead of time

    bcs start

; The interrupted PC is at S+10/S+11: trampoline return, MPR6, BIOS
; return, Y, X, A, P. VRAM and VCE are written only when the main
; thread was waiting for VBlank at $E3C1/$E3C4.
tick:
    inc count
    bne counted
    inc count+1
counted:
    tsx
    lda $210B,x
    cmp #$E3
    bne done
    lda $210A,x
    cmp #$C1
    beq safe
    cmp #$C4
    bne done
safe:
    lda ptr
    pha
    lda ptr+1
    pha
    jsr update
    pla
    sta ptr+1
    pla
    sta ptr
done:
    rts

start:
    php
    sei
    stz count
    stz count+1
    stz shown+1
    stz pending+1
    lda #lo(cues)
    sta cue
    lda #hi(cues)
    sta cue+1
    lda #lo(irq)
    sta $2208
    lda #hi(irq)
    sta $2209
    smb4 $F5
    plp
    rts

; Skip finished cues. A cue that becomes current is completed and drawn at
; once. While it stays, odd frames redraw the band (the game clears BAT rows
; between slides) and even frames preload the next cue. Without a current
; cue the band is cleared once and the upcoming cue is preloaded.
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
    jsr palette
    lda count
    lsr
    bcs cells
    ldy #4
    lda (ptr),y
    tax
    iny
    lda (ptr),y
    sta ptr+1
    stx ptr
    bra ahead
fresh:
    ldx #255
    jsr upload           ; normally complete already
    lda ptr
    sta shown
    lda ptr+1
    sta shown+1
    jsr palette
    bra cells
idle:
    lda shown+1
    beq ahead
    stz shown+1
    lda #lo(empty)
    sta ptr
    lda #hi(empty)
    sta ptr+1
    bra cells
ahead:
    lda (ptr)
    ldy #1
    and (ptr),y          ; start = $FFFF ends the list
    inc
    beq quit
    ldx #chunk
    jmp upload
quit:
    rts

palette:
    lda #$F1
    sta $0402
    stz $0403
    lda #$FF
    sta $0404
    lda #$01
    sta $0405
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
    st2 #$F1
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
sent: .db 0
quota: .db 0
blank: .db 0
tile: .db 0
first: .db 0
last: .db 0
empty: .ds 15
cues:
