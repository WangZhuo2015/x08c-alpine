/* X08C loads at 0x40080000. Place the zero-offset Linux Image on the next
 * 2 MiB boundary. Keep the DTB and compressed initramfs in the gap. */
.section .text
.global _start
_start:
    b entry
    nop
    .quad 0x80000
    .quad 0x180000 + INNER_SIZE
    .quad 0xa
    .space 24
    .ascii "ARM\x64"
    .word 0
entry:
    adr x0, board
    mov x1, xzr
    mov x2, xzr
    mov x3, xzr
    b linux_image
    .balign 4096,0
board:
    .incbin "inner.dtb"
    .org 0x60000,0
ramdisk:
    .incbin "inner.gz"
    .org 0x180000,0
linux_image:
    .incbin "inner.Image"
