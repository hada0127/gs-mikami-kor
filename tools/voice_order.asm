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
; Everything runs only while the main thread waits in the BIOS. Cues are
; prepared ahead in steps within a per-frame budget: the text and outline
; bitmaps once the previous cue's tiles are finished, then the tiles, once
; the previous cue is shown, into whichever of tiles $300-$33F and
; $540-$57F is not on screen. At a cue's start only the BAT is written.

ptr = $00
bat = $06c4             ; row 27, column 4
; Step costs and frame budgets in units of about 350 cycles. Some frames
; of the clips leave the game only about 3500 cycles to spare.
clear_cost = 3          ; a quarter of the text bitmap
unpack_cost = 1
row_cost = 6
scan_cost = 2
paste_cost = 4
capture_cost = 7
setup_cost = 3
playing_budget = 8
loading_budget = 32     ; before the clip the game waits for the CD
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
    stz finished+1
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
    ; or, before the clip starts, for a CD-to-ADPCM transfer ($F3D0-$F3DB):
    ; VDC and VCE are free and the game is idle.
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
    lda state            ; during the clip transfers carry its audio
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

; Draw the current cue at its start, or restore the original cells before
; it, then prepare ahead within the frame's budget.
update:
    lda cue              ; first byte: the tests patch it to rts
    sta ptr
    lda cue+1
    sta ptr+1
    ldx #loading_budget
    lda state
    beq budgeted
    ldx #playing_budget
budgeted:
    stx budget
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
    jsr unfinish         ; passed without being shown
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
    jsr skip
    bra ahead
; Show the cue once its tiles are finished. A cue not ready at its start
; keeps the original cells and goes on being prepared within the budget:
; it appears late rather than delaying the game.
fresh:
    lda ptr
    cmp finished
    bne late
    lda ptr+1
    cmp finished+1
    bne late
    sta shown+1
    lda ptr
    sta shown
    stz finished+1
    lda buffer
    sta onbuf
    jmp draw
late:
idle:
    jsr restore
; ptr = the next cue to show. If its tiles are finished, prepare the one
; after it.
ahead:
    lda ptr
    cmp finished
    bne target
    lda ptr+1
    cmp finished+1
    bne target
    jsr skip
target:
    lda (ptr)
    ldy #1
    and (ptr),y          ; start = $FFFF ends the list
    inc
    bne prepare
    rts
prepare:
    lda ptr
    cmp ready
    bne new
    lda ptr+1
    cmp ready+1
    beq steps
new:
    jsr begin
; Prepare the cue in ready while the budget lasts: clear the text bitmap,
; unpack it a row at a time, outline it a row at a time, then composite
; the cells of the columns the text and its outline touch one at a time.
steps:
    lda stage
    beq clear_step
    cmp #1
    beq unpack_step
    cmp #2
    beq row_step
    cmp #5
    beq stepped
    jmp composite
clear_step:
    lda #clear_cost
    jsr spend
    bcc stepped
    jsr clear
    bra steps
unpack_step:
    lda #unpack_cost
    jsr spend
    bcc stepped
    jsr unpack_row
    bra steps
row_step:
    lda #row_cost
    jsr spend
    bcc stepped
    jsr outline_row
    bra steps
stepped:
    rts

; ptr = the cue after ptr.
skip:
    ldy #4
    lda (ptr),y
    tax
    iny
    lda (ptr),y
    sta ptr+1
    stx ptr
    rts

; Forget finished tiles of the cue at ptr. Keeps Y.
unfinish:
    lda ptr
    cmp finished
    bne kept
    lda ptr+1
    cmp finished+1
    bne kept
    stz finished+1
kept:
    rts

; Carry set if A budget units are left; they are then spent.
spend:
    sta price
    lda budget
    sec
    sbc price
    bcc unaffordable
    sta budget
unaffordable:
    rts

; Start preparing the cue at ptr.
begin:
    lda ptr
    sta ready
    lda ptr+1
    sta ready+1
    stz stage
    stz done
    lda #lo(text)
    sta up
    lda #hi(text)
    sta up+1
    lda #lo(text)
    sta left
    lda #hi(text)
    sta left+1
    rts

; Zero a quarter of the padded text bitmap; after the last one aim the row
; copy at the text box.
clear:
    lda left
    sta wipe+3
    lda left+1
    sta wipe+4
wipe:
    tai zeros, 0, 169
    lda left
    clc
    adc #169
    sta left
    bcc wiped
    inc left+1
wiped:
    cmp #lo(text+676)
    bne quarter
    lda left+1
    cmp #hi(text+676)
    beq aim
quarter:
    rts
aim:
    lda ready
    sta ptr
    lda ready+1
    sta ptr+1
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
    sta left
    lda ptr
    clc
    adc #10
    sta copy+1
    lda ptr+1
    adc #0
    sta copy+2
    ; Cell columns c0-c1: the text box widened by the outline.
    ldy #6
    lda (ptr),y
    beq leftmost
    dec a
leftmost:
    sta c0
    sta wend+1
    dec a
    sta vend+1
    lda (ptr),y
    iny
    clc
    adc (ptr),y
    cmp #24
    bcc rightmost
    lda #23
rightmost:
    sta c1
    inc a
    sta wstart+1
    inc a
    sta vstart+1
    inc stage
    rts

; Copy one row of the text box into the bitmap.
unpack_row:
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
    dec left
    bne unpacked
    inc stage
unpacked:
    rts

; One outline row: the text widened by a pixel in every direction, minus
; the text. vertical[k] = padded text rows done, done+1, done+2 at column k.
outline_row:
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
vstart:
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
vend:
    cpx #$ff
    bne vertical_or
wstart:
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
wend:
    cpx #0
    bne widen
    lda up
    clc
    adc #26
    sta up
    bcc rows_moved
    inc up+1
rows_moved:
    inc done
    lda done
    cmp #24
    bne outline_done
    inc stage
outline_done:
    rts

; Composite cells while the budget lasts, once the cue before is shown
; (its tiles are then in the half on screen, and this cue takes the other).
composite:
    lda finished+1
    bne composed
    lda captured
    bne grabbed
    lda #capture_cost
    jsr spend
    bcc composed
    jsr capture
grabbed:
    lda stage
    cmp #4
    beq next_cell
    lda #setup_cost
    jsr spend
    bcc composed
    jsr setup
next_cell:
    lda cell
    cmp #72
    bcc one_cell
    lda ready
    sta finished
    lda ready+1
    sta finished+1
    inc stage
composed:
    rts

; Pick the half not on screen, mark all its cells as original and start
; at cell column c0 of the first row.
setup:
    ldx #$f3             ; tiles $300-$33F, first map half
    cly
    lda shown+1
    beq half_chosen
    lda onbuf
    eor #64
    sta buffer
half_chosen:
    lda buffer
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
    ldx mapoff
    ldy #72
    lda #$ff
unmapped:
    sta map,x
    inx
    dey
    bne unmapped
    stz slot
    lda c0
    sta cell
    sta column
    clc
    adc #lo(text+27)
    sta here
    lda #hi(text+27)
    adc #0
    sta here+1
    lda c1
    sec
    sbc c0
    eor #$ff             ; -(columns)
    clc
    adc #24
    sta skipcells        ; 24 - columns
    clc
    adc #184
    sta skiphere         ; 208 - columns
    inc stage
    rts

one_cell:
    lda #scan_cost + paste_cost
    jsr spend
    bcc composed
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
    lda budget
    ldy wide
    bne pasted
    clc
    adc #paste_cost      ; empty cell: no paste
    sta budget
    lda #$ff
    bra mapped
pasted:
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
    bne moved
    inc here+1
moved:
    inc cell
    lda column
    inc column
    cmp c1
    bne cell_done
    lda c0               ; next tile row
    sta column
    lda cell
    clc
    adc skipcells
    sta cell
    lda here
    clc
    adc skiphere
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
    stz budget           ; 72 BAT words are enough for this frame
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
finished: .dw 0
budget: .db 0
price: .db 0
stage: .db 0
left: .dw 0            ; clear address, then rows to unpack
onbuf: .db 0
done: .db 0
cell: .db 0
column: .db 0
c0: .db 0
c1: .db 0
skipcells: .db 0
skiphere: .db 0
slot: .db 0
buffer: .db 0
mapoff: .db 0
bathi: .db 0
vramhi: .db 0
wide: .db 0
original: .db 0
zeros: .dw 0
cues:
