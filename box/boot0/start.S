/* boot0 entry. The BROM loads the file at 0x20000 and jumps to 0x20000 (eGON header, then here).
 * xfel's DRAM payload must run at 0x20000: "enter" copies it there, and lives further on (0x24400). */
	.section .enter, "ax"
	.globl enter
enter:
	.option push
	.option norvc           /* 4-byte instructions: the stub jumps to BASE + 4 */
	j 1f                    /* BASE: real boot */
	j load_test          /* BASE + 4: test (from FEL: in DRAM, see test.py) */
	.option pop
1:
	li t0, 0x020500b4       /* watchdog at 16 s (as deckd): if something hangs, reset -> SD -> FEL */
	li t1, 0x16aa0001
	sw t1, 0(t0)
	li t1, 0x16aa00b1
	sw t1, 4(t0)
	li t0, 0x20200          /* DRAM payload: from the file at 0x20000 */
	li t1, 0x20000
	li t2, PAYLOAD_LEN
5:	lw t3, 0(t0)
	sw t3, 0(t1)
	addi t0, t0, 4
	addi t1, t1, 4
	addi t2, t2, -4
	bgtz t2, 5b
	fence.i
	li t0, 0x20000
	jalr t0                 /* clock and DRAM; returns with ret */
	la t0, __bss_start
	la t1, __bss_end
2:	bgeu t0, t1, 3f
	sd zero, 0(t0)
	addi t0, t0, 8
	j 2b
3:	mv a0, s1
	call load_main
4:	j 4b
