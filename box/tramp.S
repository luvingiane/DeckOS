/* Trampolino per xfel exec: imposta a0=hartid, a1=DTB e salta a OpenSBI.
 * Caricare a 0x43f00000 ed eseguire quello. */
	.section .text
	.globl _start
_start:
	li a0, 0
	li a1, 0x43e00000
	li t0, 0x40000000
	jr t0
