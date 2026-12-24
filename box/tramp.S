/* Trampoline for xfel exec: sets a0=hartid, a1=DTB and jumps to OpenSBI.
 * Load at 0x43f00000 and run that. */
	.section .text
	.globl _start
_start:
	li a0, 0
	li a1, 0x43e00000
	li t0, 0x40000000
	jr t0
