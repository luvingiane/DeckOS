/* Subito dopo l'intestazione eGON (0x20030).
 * Avvio vero (il BROM ha scritto la sorgente a 0x20028): stack proprio e caricatore (0x24400).
 * Lanciato da "xfel exec" (0x20028 = 0xFF): prova dei lettori e ritorno al BROM con ret, senza
 * toccarne lo stack; la DRAM la accende prima "xfel ddr f133". Saltare a FEL da dentro FEL pianta l'USB. */
	.text
	.globl stub
stub:
	li t0, 0x20028
	lbu t1, 0(t0)
	li t2, 0xFF
	beq t1, t2, prova
	li sp, 0x28000
	mv s1, t1
	li t0, 0x24400
	jr t0
prova:
	addi sp, sp, -16
	sd ra, 8(sp)
	li t0, 0x24404          /* entra + 4: salto a carica_prova */
	jalr t0
	ld ra, 8(sp)
	addi sp, sp, 16
	ret
