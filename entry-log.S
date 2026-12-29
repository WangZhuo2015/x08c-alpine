/* X08C ARM32 RAM-only diagnostic. No stack, timers or peripheral drivers.
 * Append to the existing, full Android ramoops console before calling PSCI.
 * Do not initialise an empty region or alter it if the layout is unexpected.
 */
.syntax unified
.arch armv7-a
.arch_extension sec
.arm
.section .text
.global _start
_start:
    b entry
    .space 32
    .word 0x016f2818, 0, image_end - _start
entry:
    mrc p15, 0, r3, c1, c0, 0
    tst r3, #5                 /* Physical handoff with MMU and D-cache off */
    bne reset
    movw r4, #0xf000
    movt r4, #0x544c          /* 54410000 + e0000 - 10000 - 1000 - 10000 */
    movw r5, #0x4244
    movt r5, #0x4347          /* DBGC */
    movw r6, #65524
    mov r7, #2
check:
    ldr r8, [r4]
    cmp r8, r5
    bne next
    ldr r8, [r4, #8]
    cmp r8, r6
    bne next
    ldr r8, [r4, #4]
    cmp r8, r6
    blo append
next:
    add r4, r4, #4096        /* Older layout with no ftrace reservation */
    subs r7, r7, #1
    bne check
    b reset
append:
    add r9, r4, #12
    adr r10, marker
    adr r11, marker_end
copy:
    ldrb r12, [r10], #1
    strb r12, [r9, r8]
    add r8, r8, #1
    cmp r8, r6
    moveq r8, #0
    cmp r10, r11
    bne copy
    dsb sy
    str r8, [r4, #4]
    dsb sy
reset:
    movw r0, #9
    movt r0, #0x8400         /* PSCI 0.2 SYSTEM_RESET */
    mov r1, #0
    mov r2, #0
    mov r3, #0
    smc #0
1:  wfi
    b 1b
marker:
    .ascii "\nX08C_ENTRY32_" PROBE_ID "\n"
marker_end:
    .if (marker_end - marker) != 31
    .error "PROBE_ID must be a 16-character string"
    .endif
    .balign 8
image_end:
