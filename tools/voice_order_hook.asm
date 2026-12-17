; Resident bank $80 tail stub for the five textless order ADPCM clips.
; Installed after render.asm in its reserved $5DD0-$5FFF allocation.
; The displaced $6CAD tail is jmp $E03F.

tail:
    php
    pha
    phx
    phy
    ldx #0
find:
    lda clips+6,x
    cmp $fe
    bne next
    lda clips+7,x
    cmp $fd
    beq matched
next:
    txa
    clc
    adc #8
    tax
    cpx #40
    bne find
    bra tail_return

matched:
    txa
    lsr
    lsr
    lsr
    sta index
    ldx #7
save:
    lda $f8,x
    sta args,x
    dex
    bpl save
    lda index
    cmp #4
    bne main
    lda #lo(extra)
    sta $18
    lda #hi(extra)
    sta $19
    lda #$7f
    jsr $407e
    tma #$40
    pha
    lda #$7f
    tam #$40
    tii $c000,$d000,$0800
    pla
    tam #$40
main:
    lda index
    asl
    asl
    asl
    clc
    adc #lo(clips)
    sta $18
    lda #hi(clips)
    adc #0
    sta $19
    lda #$7f
    jsr $407e
    lda index
    jsr start
    ldx #7
restore:
    lda args,x
    sta $f8,x
    dex
    bpl restore
tail_return:
    ply
    plx
    pla
    plp
    jmp $e03f

start:
    php
    sei
    tma #$40
    sta oldmpr
    lda #$7f
    tam #$40
    lda index
    sec
    jsr $c000
    lda oldmpr
    tam #$40
    plp
    rts

irq:
    tma #$40
    pha
    lda #$7f
    tam #$40
    clc
    jsr $c000
    pla
    tam #$40
    rts

; Loader descriptor, with the clip sector in unused bytes 6-7.
clips:
    .db 0, 0, 0, 0, 0, 0, $ea, $07
    .db 0, 0, 0, 0, 0, 0, $14, $08
    .db 0, 0, 0, 0, 0, 0, $52, $08
    .db 0, 0, 0, 0, 0, 0, $9f, $08
    .db 0, 0, 0, 0, 0, 0, $75, $09
index: .db 0
oldmpr: .db 0
args: .ds 8
extra: .db 0, 0, 0, 1
