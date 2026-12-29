/* ARM Linux boot protocol timing control for an unlocked X08C.
 * No drivers, stack, or memory writes. Only the standard PSCI system reset.
 */
.syntax unified
.arch armv7-a
.arch_extension sec
.arm
.section .text
.global _start
_start:
    b check_entry
    .space 32
    .word 0x016f2818
    .word 0
    .word image_end - _start

check_entry:
    /* A valid r2 with an FDT header selects the short interval. */
    mov r4, #17
    cmp r0, #0
    bne start_timer
    cmp r2, #0x40000000
    blo start_timer
    cmp r2, #0x7e000000
    bhs start_timer
    tst r2, #7
    bne start_timer
    ldr r3, [r2]
    rev r3, r3
    movw r5, #0xfeed
    movt r5, #0xd00d
    cmp r3, r5
    moveq r4, #8

start_timer:
    mrc p15, 0, r5, c14, c0, 0   /* CNTFRQ */
    cmp r5, #0
    beq reset
    umull r6, r7, r4, r5
    isb
    mrrc p15, 1, r8, r9, c14     /* CNTVCT */
wait_for_interval:
    isb
    mrrc p15, 1, r0, r1, c14
    subs r0, r0, r8
    sbc r1, r1, r9
    cmp r1, r7
    cmpeq r0, r6
    blo wait_for_interval

reset:
    movw r0, #9
    movt r0, #0x8400             /* PSCI 0.2 SYSTEM_RESET */
    mov r1, #0
    mov r2, #0
    mov r3, #0
    smc #0
    /* If firmware declines the reset, wait for the board watchdog. */
1:  wfi
    b 1b
    .balign 8
image_end:
