; Called in place of the two-byte SJIS fetch at $53f4. FF commands stay original.
decode:
    cmp #$fe
    beq single
    cmp #$fd
    beq skip
    ldy $85
    pha
    tya
    and #$e0
    sta $fb
    pla
    cmp #$20
    bcc extended
    sec
    sbc #$20
    pha
    asl
    asl
    asl
    asl
    sta $fa
    pla
    lsr
    lsr
    lsr
    lsr
    ora #$10
    ora $fb
    sta $fb
    bra consume
extended:
    ora $fb
    sta $fb
    jsr advance
    lda ($84)
    sta $fa
consume:
    jsr advance
    jmp $5406
skip:
    jsr advance
    lda ($84)
    clc
    adc $84
    sta $84
    bcc single
    inc $85
single:
    jsr advance
    jmp $53ee
advance:
    inc $84
    bne advanced
    inc $85
advanced:
    rts

; $fa/$fb points into the mapped text bank. Text window is 25 x 4 tiles,
; stride 32 tiles. $9a:$9b holds the pattern base in VDC words.
draw:
    php
    sei
    ldx #$1f
clear:
    stz $3840,x
    dex
    bpl clear
    ldy #11
edge:
    lda ($fa),y
    sta $3855,y
    iny
    cpy #16
    bne edge
    cly
row:
    lda ($fa),y
    sta $3842,y
    ldx #3
unpack:
    asl $3864
    rol $3863
    rol $3862
    rol $3861
    rol $3860
    lda $3852,y
    rol
    sta $3852,y
    dex
    bne unpack
    lda $3852,y
    asl
    asl
    asl
    asl
    asl
    sta $3852,y
    lda $29a0
    and #4
    beq aligned
    ldx #4
shift:
    lda $3842,y
    lsr
    sta $3842,y
    lda $3852,y
    ror
    sta $3852,y
    dex
    bne shift
aligned:
    iny
    cpy #11
    bne row
    lda $29a1
    and #$10
    lsr
    lsr
    lsr
    sta $f9
    lda $29a0
    and #$f8
    asl
    rol $f9
    clc
    adc $9a
    sta $f8
    lda $f9
    adc $9b
    sta $f9
    stz $fc
    jsr tile
    inc $f9
    inc $f9
    jsr tile
    dec $f9
    dec $f9
    clc
    lda $f8
    adc #16
    sta $f8
    bcc right
    inc $f9
right:
    jsr tile
    inc $f9
    inc $f9
    jsr tile
    plp
    rts

tile:
    lda $f8
    ldx $f9
    jsr $e0ab
    tai $0002,$3800,32
    clx
    ldy $fc
pixels:
    lda $3840,y
    eor #$ff
    pha
    bbs0 $fe,one
    and $3800,x
    sta $3800,x
one:
    pla
    pha
    bbs1 $fe,two
    and $3801,x
    sta $3801,x
two:
    pla
    pha
    and $3810,x
    sta $3810,x
    pla
    and $3811,x
    sta $3811,x
    iny
    inx
    inx
    cpx #16
    bne pixels
    sty $fc
    lda $f8
    ldx $f9
    jsr $e0ae
    tia $3800,$0002,32
    rts
