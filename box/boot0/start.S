/* Ingresso del boot0. Il BROM carica il file a 0x20000 e salta a 0x20000 (intestazione eGON, poi qui).
 * Il payload DRAM di xfel deve girare a 0x20000: lo copia li' "entra", che sta oltre (0x24400). */
	.section .entra, "ax"
	.globl entra
entra:
	.option push
	.option norvc           /* istruzioni da 4 byte: lo stub salta a BASE + 4 */
	j 1f                    /* BASE: avvio vero */
	j carica_prova          /* BASE + 4: prova (da FEL: in DRAM, vedi prova.py) */
	.option pop
1:
	li t0, 0x020500b4       /* watchdog a 16 s (come deckd): se qualcosa si blocca, reset -> SD -> FEL */
	li t1, 0x16aa0001
	sw t1, 0(t0)
	li t1, 0x16aa00b1
	sw t1, 4(t0)
	li t0, 0x20200          /* payload DRAM: dal file a 0x20000 */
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
	jalr t0                 /* clock e DRAM; torna con ret */
	la t0, __bss_start
	la t1, __bss_end
2:	bgeu t0, t1, 3f
	sd zero, 0(t0)
	addi t0, t0, 8
	j 2b
3:	mv a0, s1
	call carica_main
4:	j 4b
