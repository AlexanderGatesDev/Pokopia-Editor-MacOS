// Unlimited Crafting Storage Range: crafting stations use every storage box, at any distance.
// Linked at main+CAVE (see build_emulator.py, which also gives the offsets that differ between the game versions: P0, LIST_*, REG_*, MAP_*, VF_KIND). Game addresses are main-relative absolute symbols (--defsym),
// so every branch / adrp is position-correct for any main base.
//
// The addresses in the comments are those of game 2.0.1. The game keeps the boxes a station may use in a 9-entry list on the player object (P+0xAABC, 8 bytes each:
// u32 packed grid position, u16 storage index, u8 storage kind, u8 flags). The scan at main+0x7514E0 only adds boxes
// in a one-block ring around the station. After that scan we turn the list into "whole kind" entries:
//   index 0xFFFE = every placed box of that kind, index 0xFFFD = nothing (a second box of a kind already covered).
// The two slot-range helpers the craft code uses (count: main+0x5B1C84, check/take: main+0x2EE4BC) are wrapped to
// understand those two indexes. Kinds 1 (20-slot boxes, chests, crates) and 2 (big storage box) are the storage boxes.
// Kinds 27 and 28 are the Portal Pods: shared storage, every pod opens the same 80 slots (the range helpers ignore the
// index for them). For those we only add one placed pod when none stands next to the station; entries are left alone.

        .text
        .global post, site_a, site_b, wrap_count, wrap_take

// ---- post(x0 = station, w1 = local flag, w2 = player byte) ----
post:
        stp     x29, x30, [sp, #-0x60]!
        mov     x29, sp
        stp     x19, x20, [sp, #0x10]
        stp     x21, x22, [sp, #0x20]
        stp     x23, x24, [sp, #0x30]
        stp     x25, x26, [sp, #0x40]
        stp     x27, x28, [sp, #0x50]
        mov     x19, x0
        and     w20, w1, #1
        mov     w21, w2

        adrp    x8, G_HOLDER
        ldr     x22, [x8, #:lo12:G_HOLDER]
        cbz     x22, .Lout
        cbz     w20, .Lremote
        ldrh    w8, [x19, #10]
        tbz     w8, #13, .Luse30
        bl      F_IS_GUEST
        tbz     w0, #0, .Luse30
        ldr     x22, [x22, #(P0 + 8)]
        b       .Lowner
.Luse30:
        ldr     x22, [x22, #P0]
        b       .Lowner
.Lremote:
        mov     x0, x22
        sxtb    w1, w21
        bl      F_PLAYER_BY_IDX
        mov     x22, x0
.Lowner:
        cbz     x22, .Lout
        add     x22, x22, #LIST_HI, lsl #12
        add     x22, x22, #LIST_LO                // x22 = list (9 x 8 bytes)

        mov     w23, #1                         // kind
.Lkind:
        adrp    x8, T_REGBASE
        add     x8, x8, #:lo12:T_REGBASE
        ldrh    w24, [x8, w23, uxtw #1]         // first registry entry of this kind
        adrp    x8, T_NINST
        add     x8, x8, #:lo12:T_NINST
        ldrh    w25, [x8, w23, uxtw #1]         // registry entries of this kind
        adrp    x8, G_SAVE
        ldr     x8, [x8, #:lo12:G_SAVE]
        ldr     x8, [x8]
        cbz     x8, .Lout
        add     x26, x8, #REG_HI, lsl #12
        add     x26, x26, #REG_LO                // x26 = placed-container registry (16 bytes each)

        cmp     w23, #27
        b.hs    .Lshared
        // highest placed instance + 1 -> SCR[kind]
        mov     w9, #0
        mov     w10, #0
.Lmax:
        cmp     w9, w25
        b.hs    .Lmaxdone
        add     w11, w24, w9
        add     x12, x26, x11, lsl #4
        ldrb    w13, [x12, #0xe]
        tbz     w13, #0, .Lmaxnext
        add     w10, w9, #1
.Lmaxnext:
        add     w9, w9, #1
        b       .Lmax
.Lmaxdone:
        adrp    x8, SCR
        add     x8, x8, #:lo12:SCR
        strh    w10, [x8, w23, uxtw #1]

        // entries of this kind: first -> 0xFFFE (all), others -> 0xFFFD (none)
        mov     w27, #0
        mov     x9, #0
.Lfix:
        add     x12, x22, x9, lsl #3
        ldrb    w13, [x12, #6]
        cmp     w13, w23
        b.ne    .Lfixnext
        mov     w14, #0xfffd
        cbnz    w27, .Lfixput
        mov     w14, #0xfffe
        mov     w27, #1
.Lfixput:
        strh    w14, [x12, #4]
.Lfixnext:
        add     x9, x9, #1
        cmp     x9, #9
        b.lo    .Lfix
        cbnz    w27, .Lnextkind
        b       .Lneed
.Lshared:
        // Portal Pods: keep the game's entries; any pod in the list already gives the shared range
        mov     x9, #0
.Lshfind:
        add     x12, x22, x9, lsl #3
        ldrb    w13, [x12, #6]
        cmp     w13, w23
        b.eq    .Lnextkind
        add     x9, x9, #1
        cmp     x9, #9
        b.lo    .Lshfind
.Lneed:

        // no box of this kind next to the station: add the first placed one the game accepts
        mov     w28, #0
.Ladd:
        cmp     w28, w25
        b.hs    .Lnextkind
        add     w11, w24, w28
        add     x12, x26, x11, lsl #4
        ldrb    w13, [x12, #0xe]
        tbz     w13, #0, .Laddnext
        ldrh    w9, [x12, #8]
        ldrh    w10, [x12, #0xa]
        ldrh    w11, [x12, #0xc]
        orr     x9, x9, x10, lsl #16
        orr     x9, x9, x11, lsl #32            // map key = x | y << 16 | z << 32
        adrp    x8, G_MGR
        ldr     x8, [x8, #:lo12:G_MGR]
        cbz     x8, .Laddnext
        add     x10, x8, #MAP_HI, lsl #12
        add     x10, x10, #MAP_LO                // std::map header (gimmicks by position)
        ldr     x11, [x10]
        mov     x12, x10
.Ltree:
        cbz     x11, .Ltreedone
        ldr     x13, [x11, #0x20]
        cmp     x13, x9
        b.hs    .Ltreeleft
        ldr     x11, [x11, #8]
        b       .Ltree
.Ltreeleft:
        mov     x12, x11
        ldr     x11, [x11]
        b       .Ltree
.Ltreedone:
        cmp     x12, x10
        b.eq    .Laddnext
        ldr     x13, [x12, #0x20]
        cmp     x13, x9
        b.ne    .Laddnext
        ldr     x27, [x12, #0x28]
        cbz     x27, .Laddnext
        ldr     x8, [x27]                       // the gimmick's storage kind (vfunc 0x270) must be this kind
        mov     x0, x27
        ldr     x8, [x8, #VF_KIND]
        blr     x8
        and     w0, w0, #0xff
        cmp     w0, w23
        b.ne    .Laddnext
        mov     x1, x27
        mov     x0, x19
        mov     w2, w20
        mov     w3, w21
        bl      F_ADD_BOX
        mov     x9, #0
.Lrescan:
        add     x12, x22, x9, lsl #3
        ldrb    w13, [x12, #6]
        cmp     w13, w23
        b.ne    .Lrescannext
        cmp     w23, #27
        b.hs    .Lnextkind                      // Portal Pods keep their own index
        mov     w14, #0xfffe
        strh    w14, [x12, #4]
        b       .Lnextkind
.Lrescannext:
        add     x9, x9, #1
        cmp     x9, #9
        b.lo    .Lrescan
.Laddnext:
        add     w28, w28, #1
        b       .Ladd

.Lnextkind:
        add     w23, w23, #1
        cmp     w23, #3
        b.ne    1f
        mov     w23, #27                        // after the boxes (1, 2): the Portal Pods (27, 28)
1:      cmp     w23, #28
        b.ls    .Lkind
.Lout:
        ldp     x19, x20, [sp, #0x10]
        ldp     x21, x22, [sp, #0x20]
        ldp     x23, x24, [sp, #0x30]
        ldp     x25, x26, [sp, #0x40]
        ldp     x27, x28, [sp, #0x50]
        ldp     x29, x30, [sp], #0x60
        ret

// ---- main+0x7504F0: was "bl 0x257E44" right after the local scan (station in x19) ----
site_a:
        stp     x29, x30, [sp, #-0x10]!
        mov     x29, sp
        mov     x0, x19
        mov     w1, #1
        mov     w2, #0xff
        bl      post
        ldp     x29, x30, [sp], #0x10
        b       F_AFTER_A

// ---- main+0x7505E8: was "mov x0, x20" after the scan (station x20, flag w21, player w19) ----
site_b:
        stp     x29, x30, [sp, #-0x10]!
        mov     x29, sp
        mov     x0, x20
        mov     w1, w21
        mov     w2, w19
        bl      post
        ldp     x29, x30, [sp], #0x10
        mov     x0, x20
        ret

// ---- main+0x5B1C84 entry: slot range for counting (x0 pool, w1 kind, w2 index, w3, x4 *start, x5 *count) ----
wrap_count:
        and     w16, w1, #0xff
        sub     w16, w16, #1
        cmp     w16, #1
        b.hi    orig_count
        mov     w17, #0xfffd
        cmp     w2, w17
        b.lo    orig_count
        mov     w17, #0xfffe
        cmp     w2, w17
        b.hi    orig_count
        stp     x29, x30, [sp, #-0x30]!
        mov     x29, sp
        stp     x19, x20, [sp, #0x10]
        str     x21, [sp, #0x20]
        mov     w19, w2
        mov     x20, x5
        and     w21, w1, #0xff
        mov     w2, #0
        bl      orig_count
        mov     w8, #0
        mov     w17, #0xfffe
        cmp     w19, w17
        b.ne    1f
        adrp    x9, T_SIZE
        add     x9, x9, #:lo12:T_SIZE
        ldrh    w10, [x9, w21, uxtw #1]
        adrp    x9, SCR
        add     x9, x9, #:lo12:SCR
        ldrh    w11, [x9, w21, uxtw #1]
        mul     w8, w10, w11
1:      str     w8, [x20]
        ldp     x19, x20, [sp, #0x10]
        ldr     x21, [sp, #0x20]
        ldp     x29, x30, [sp], #0x30
        ret
orig_count:
        pacibsp
        b       F_COUNT_BODY

// ---- main+0x2EE4BC entry: slot range for check/take (w0 kind, w1 index, x2 *start, x3 *count) ----
wrap_take:
        and     w16, w0, #0xff
        sub     w16, w16, #1
        cmp     w16, #1
        b.hi    orig_take
        mov     w17, #0xfffd
        cmp     w1, w17
        b.lo    orig_take
        mov     w17, #0xfffe
        cmp     w1, w17
        b.hi    orig_take
        stp     x29, x30, [sp, #-0x30]!
        mov     x29, sp
        stp     x19, x20, [sp, #0x10]
        str     x21, [sp, #0x20]
        mov     w19, w1
        mov     x20, x3
        and     w21, w0, #0xff
        mov     w1, #0
        bl      orig_take
        mov     w8, #0
        mov     w17, #0xfffe
        cmp     w19, w17
        b.ne    1f
        adrp    x9, T_SIZE
        add     x9, x9, #:lo12:T_SIZE
        ldrh    w10, [x9, w21, uxtw #1]
        adrp    x9, SCR
        add     x9, x9, #:lo12:SCR
        ldrh    w11, [x9, w21, uxtw #1]
        mul     w8, w10, w11
1:      str     w8, [x20]
        ldp     x19, x20, [sp, #0x10]
        ldr     x21, [sp, #0x20]
        ldp     x29, x30, [sp], #0x30
        ret
orig_take:
        pacibsp
        b       F_TAKE_BODY
