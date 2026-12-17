; Replaces the three per-preview start blocks of the bonus overlay at
; $6B1E-$6B97 (bank $81). The picture table at $6B98 stays in place.
; $6820 = 3..5 selects preview 15..17.

pictures = $6B98
runtime = $C000          ; voice.asm entry, bank $7F through MPR6

    lda $6820
    sec
    sbc #3
    sta $6D05
    stz $6D04
    asl
    asl
    asl
    adc #lo(pictures)
    sta $18
    lda #hi(pictures)
    sta $19
    lda $2708
    jsr $407E            ; slide pictures, as before
    lda $6D05
    asl
    adc #lo(18607)       ; two subtitle sectors per preview
    sta subtitles+1
    lda #lo(subtitles)
    sta $18
    lda #hi(subtitles)
    sta $19
    lda #$7F
    jsr $407E
    lda $6D05
    clc
    adc #$15
    sta $10
    inc
    sta $11
    jsr $408A            ; CD-DA track $15+i
    sec                  ; carry set: start
    jsr call
    jmp $6BB0

; BIOS VBlank user hook ($2208). Carry clear: tick.
irq:
    clc
call:
    tma #$40
    pha
    lda #$7F
    tam #$40
    jsr runtime
    pla
    tam #$40
    rts

; Replaces jsr $408D at $6BED (track 8 after the last slide).
stop:
    rmb4 $F5
    lda #$F1
    sta $0402
    stz $0403
    stz $0404
    stz $0405
    jmp $408D

subtitles:
    .db 0, lo(18607), hi(18607), 2, 0, $00, $10, $00
