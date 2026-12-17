; Order ADPCM subtitles in bank $7F. A = segment index on start (carry set).
; VBlank tick (carry clear) anchors to ADPCM status $180C bit 3.
;
; Outlined text, no band: while a cue is shown, the cells under its text
; in BAT rows 27-29, columns 4-27 point to copies of their original tiles
; in which text pixels take colour 15 and the one-pixel outline colour 0
; (the black backdrop). Every other pixel keeps the picture. The intro art
; there uses palette 15, whose colour 15 is light grey. The portrait
; scenes show blank tiles there and leave palette 15 unused, so its
; colour 15 is set to white while a cue is shown.
;
; Cue: start.w end.w next.w, first byte column, width in bytes, first
; pixel row, height in rows, then the 1bpp text rows of that box. The
; list ends with start = $FFFF.
;
; Everything runs only while the main thread waits in the BIOS. The next
; cue is prepared ahead: its text and outline bitmaps a few rows per frame,
; then its tiles a few cells per frame into whichever of tiles $300-$33F
; and $540-$57F is not on screen. At its start only the BAT is written.
; While the clip plays the game has frames with only about 6000 cycles to
; spare, so then one row or one cell is done per frame.

ptr = $00
bat = $06c4             ; row 27, column 4
loading_rows = 4        ; outline rows per frame before the clip starts
loading_cells = 6       ; composited cells per frame before the clip starts
text = $d800            ; 26 x 26: the 24 x 24-byte text with a zero border
outline = text + 676    ; same layout, rows 1-24 and columns 1-24 only
vertical = outline + 676 ; 26 bytes: OR of three text rows
savedlo = vertical + 26 ; original BAT words of the 72 cells
savedhi = savedlo + 72
map = savedhi + 72      ; 2 x 72 cells: tile low byte, $FF = original
tile = map + 144        ; 32-byte tile being composited
tt = tile + 32          ; text rows of the current cell
nn = tt + 8             ; inverted outline rows of the current cell

    bcc tick

start:
    php
    sei
    sta mode
    stz state
    stz captured
    stz shown+1
    stz ready+1
    lda #lo(cues)
    sta cue
    lda #hi(cues)
    sta cue+1
    lda #lo(irq)
    sta $2208
    lda #hi(irq)
    sta $2209
    smb4 $f5
    plp
    rts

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
    ; The interrupted PC is S+10/S+11 in the resident IRQ trampoline. Work
    ; only while the main thread waits in the BIOS for VBlank ($E3C1/$E3C4)
    ; or for a CD-to-ADPCM transfer ($F3D0-$F3DB): VDC and VCE are free and
    ; the game is idle.
    tsx
    lda $210b,x
    ldy $210a,x
    cmp #$e3
    bne transfer
    cpy #$c1
    beq waiting
    cpy #$c4
    beq waiting
    rts
transfer:
    cmp #$f3
    bne unsafe
    cpy #$d0
    bcc unsafe
    cpy #$dc
    bcs unsafe
waiting:
    lda ptr
    pha
    lda ptr+1
    pha
    lda state
    cmp #2
    beq finish
    jsr update
    bra restore_ptr
finish:
    jsr restore
    rmb4 $f5
restore_ptr:
    pla
    sta ptr+1
    pla
    sta ptr
unsafe:
    rts

; Before the clip starts only the first cue is prepared. Later the current
; cue is drawn at its start (or the original cells restored before it),
; and the cue after it is prepared.
update:
    lda cue
    sta ptr
    lda cue+1
    sta ptr+1
    lda state
    beq ahead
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
    ldy #4
    lda (ptr),y
    tax
    iny
    lda (ptr),y
    sta ptr+1
    stx ptr
    bra ahead
fresh:
    lda ptr
    sta shown
    lda ptr+1
    sta shown+1
    ldx #255
    ldy #255
    jsr prepare          ; normally complete already
    jmp draw
idle:
    jsr restore
ahead:
    lda (ptr)
    ldy #1
    and (ptr),y          ; start = $FFFF ends the list
    inc
    bne quotas
    rts
quotas:
    ldx #loading_rows
    ldy #loading_cells
    lda state
    beq prepare
    ldx #1
    ldy #1
; Prepare the cue at ptr: unpack it, then at most X outline rows, then at
; most Y cells. One step per frame, except that Y = 255 (a cue starting
; before it is ready) completes everything.
prepare:
    stx rowq
    sty cellq
    lda ptr
    cmp ready
    bne new
    lda ptr+1
    cmp ready+1
    beq outlines
new:
    jsr begin
    lda cellq
    inc a
    bne prepared
outlines:
    lda done
    cmp #24
    bcs cells_phase
    jsr outline_rows
    lda cellq
    inc a
    bne prepared
cells_phase:
    jmp composite
prepared:
    rts

; Start preparing the cue at ptr in the other tile and map half.
begin:
    lda ptr
    sta ready
    lda ptr+1
    sta ready+1
    stz done
    stz cell
    stz column
    stz slot
    lda #lo(text)
    sta up
    lda #hi(text)
    sta up+1
    lda #lo(text+27)
    sta here
    lda #hi(text+27)
    sta here+1
    ldx #$f3             ; tiles $300-$33F, first map half
    cly
    lda buffer
    eor #64
    sta buffer
    beq half
    ldx #$f5             ; tiles $540-$57F, second map half
    ldy #72
half:
    stx bathi
    sty mapoff
    txa
    asl a
    asl a
    asl a
    asl a
    sta vramhi           ; $30 or $50
    ; Copy the text box into the zeroed padded bitmap.
    stz text
    tii text, text+1, 675
    ldy #8
    lda (ptr),y          ; first row
    tax
    inx
    lda #lo(text+1)
    sta copy+3
    lda #hi(text+1)
    sta copy+4
down:
    lda copy+3
    clc
    adc #26
    sta copy+3
    bcc lower
    inc copy+4
lower:
    dex
    bne down
    ldy #6
    lda (ptr),y          ; first byte column
    clc
    adc copy+3
    sta copy+3
    bcc across
    inc copy+4
across:
    iny
    lda (ptr),y          ; width
    sta copy+5
    stz copy+6
    ldy #9
    lda (ptr),y          ; height
    tax
    lda ptr
    clc
    adc #10
    sta copy+1
    lda ptr+1
    adc #0
    sta copy+2
copy:
    tii 0, 0, 0
    lda copy+1
    clc
    adc copy+5
    sta copy+1
    bcc copied
    inc copy+2
copied:
    lda copy+3
    clc
    adc #26
    sta copy+3
    bcc next
    inc copy+4
next:
    dex
    bne copy
    rts

; Outline = the text widened by a pixel in every direction, minus the text.
outline_rows:
    lda done
    cmp #24
    bcs outlined
    lda rowq
    bne outline_row
outlined:
    rts
outline_row:
    dec rowq
    ; vertical[k] = padded text rows done, done+1, done+2 at column k.
    lda up
    sta vup+1
    clc
    adc #26
    sta vmid+1
    sta omid+1
    lda up+1
    sta vup+2
    adc #0
    sta vmid+2
    sta omid+2
    lda vmid+1
    clc
    adc #26
    sta vdown+1
    lda vmid+2
    adc #0
    sta vdown+2
    lda vmid+1
    clc
    adc #lo(676)
    sta odst+1
    lda vmid+2
    adc #hi(676)
    sta odst+2
    ldx #25
vertical_or:
vup:
    lda !$ffff,x
vmid:
    ora !$ffff,x
vdown:
    ora !$ffff,x
    sta vertical,x
    dex
    bpl vertical_or
    ldx #24
widen:
    lda vertical-1,x
    lsr a
    lda vertical,x
    ror a                ; left neighbours
    sta wide
    lda vertical+1,x
    asl a
    lda vertical,x
    rol a                ; right neighbours
    ora wide
    ora vertical,x
    sta wide
omid:
    lda !$ffff,x
    eor #$ff
    and wide
odst:
    sta !$ffff,x
    dex
    bne widen
    inc done
    lda up
    clc
    adc #26
    sta up
    bcc rows_moved
    inc up+1
rows_moved:
    jmp outline_rows

; Composite at most cellq cells once the outline is complete.
composite:
    lda done
    cmp #24
    bcc composed
    lda captured
    bne next_cell
    jsr capture
next_cell:
    lda cell
    cmp #72
    bcs composed
    lda cellq
    bne one_cell
composed:
    rts
one_cell:
    dec cellq
    lda here
    sta tsrc+1
    clc
    adc #lo(676)
    sta osrc+1
    lda here+1
    sta tsrc+2
    adc #hi(676)
    sta osrc+2
    clx
    cly
    stz wide
bits:
tsrc:
    lda !$ffff,x
    sta tt,y
    tsb wide
osrc:
    lda !$ffff,x
    tsb wide
    eor #$ff
    sta nn,y
    txa
    clc
    adc #26
    tax
    iny
    cpy #8
    bne bits
    lda #$ff
    ldy wide
    beq mapped
    jsr paste
mapped:
    tay
    lda cell
    clc
    adc mapoff
    tax
    tya
    sta map,x
    inc here
    bne stepped
    inc here+1
stepped:
    inc cell
    inc column
    lda column
    cmp #24
    bne cell_done
    stz column
    lda here
    clc
    adc #184             ; next tile row: 8 * 26 - 24
    sta here
    bcc cell_done
    inc here+1
cell_done:
    jmp next_cell

; Copy the original tile of the current cell with the text and outline
; drawn in to the next tile of the half. Returns that tile's low byte.
paste:
    ldx cell
    st0 #1
    lda savedlo,x
    asl a
    asl a
    asl a
    asl a
    sta !$0002
    lda savedhi,x
    and #7
    asl a
    asl a
    asl a
    asl a
    sta wide
    lda savedlo,x
    lsr a
    lsr a
    lsr a
    lsr a
    ora wide
    sta !$0003
    st0 #2
    tai $0002, tile, 32
    ; Planes 0-1 are bytes 2i, 2i+1, planes 2-3 bytes 16+2i, 17+2i.
    ldy #7
mix:
    tya
    asl a
    tax
    lda tile,x
    ora tt,y
    and nn,y
    sta tile,x
    lda tile+1,x
    ora tt,y
    and nn,y
    sta tile+1,x
    lda tile+16,x
    ora tt,y
    and nn,y
    sta tile+16,x
    lda tile+17,x
    ora tt,y
    and nn,y
    sta tile+17,x
    dey
    bpl mix
    lda slot
    clc
    adc buffer
    sta wide
    st0 #0
    asl a
    asl a
    asl a
    asl a
    sta !$0002
    lda wide
    lsr a
    lsr a
    lsr a
    lsr a
    ora vramhi
    sta !$0003
    st0 #2
    tia tile, $0002, 32
    inc slot
    lda wide
    rts

; Point the cells at the prepared tiles.
draw:
    lda mode
    cmp #3
    bcc chosen
    lda #$ff             ; portraits: palette 15 colour 15 = white
    sta $0402
    stz $0403
    sta $0404
    lda #1
    sta $0405
chosen:
    lda #lo(map)
    clc
    adc mapoff
    sta pick+1
    lda #hi(map)
    adc #0
    sta pick+2
    lda #0
    bra cells_write

; Save the original BAT words and palette 15 colour 15 once per clip.
capture:
    lda #1
    sta captured
    lda #$ff
    sta $0402
    stz $0403
    lda $0404
    sta oldpal
    lda $0405
    sta oldpal+1
    jsr first_row
grab_row:
    st0 #1
    jsr row_address
    ldy #24
grab:
    lda !$0002
    sta savedlo,x
    lda !$0003
    sta savedhi,x
    inx
    dey
    bne grab
    jsr next_row
    bne grab_row
    rts

restore:
    lda shown+1
    beq restored
    stz shown+1
    lda mode
    cmp #3
    bcc unpainted
    lda #$ff
    sta $0402
    stz $0403
    lda oldpal
    sta $0404
    lda oldpal+1
    sta $0405
unpainted:
    lda #$ff
; Write the 72 cells: A = 0 takes the map at pick, A = $FF the originals.
cells_write:
    sta original
    jsr first_row
cell_row:
    st0 #0
    jsr row_address
    ldy #24
cell_word:
    lda original
    bne keep
pick:
    lda !map,x
    cmp #$ff
    beq keep
    sta !$0002
    lda bathi
    sta !$0003
    bra placed
keep:
    lda savedlo,x
    sta !$0002
    lda savedhi,x
    sta !$0003
placed:
    inx
    dey
    bne cell_word
    jsr next_row
    bne cell_row
restored:
    rts

first_row:
    lda #lo(bat)
    sta row
    lda #hi(bat)
    sta row+1
    clx
    rts

; Address register already selected: set it to row, select the data port.
row_address:
    lda row
    sta !$0002
    lda row+1
    sta !$0003
    st0 #2
    rts

; Z clear while rows remain.
next_row:
    lda row
    clc
    adc #64
    sta row
    bcc row_moved
    inc row+1
row_moved:
    cpx #72
    rts

count: .dw 0
cue: .dw 0
shown: .dw 0
ready: .dw 0
up: .dw 0
here: .dw 0
row: .dw 0
oldpal: .dw 0
state: .db 0
mode: .db 0
captured: .db 0
rowq: .db 0
cellq: .db 0
done: .db 0
cell: .db 0
column: .db 0
slot: .db 0
buffer: .db 0
mapoff: .db 0
bathi: .db 0
vramhi: .db 0
wide: .db 0
original: .db 0
cues:
