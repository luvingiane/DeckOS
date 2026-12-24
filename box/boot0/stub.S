/* Right after the eGON header (0x20030).
 * Real boot (the BROM wrote the source at 0x20028): own stack and loader (0x24400).
 * Run by "xfel exec" (0x20028 = 0xFF): test of the readers and return to the BROM with ret, without
 * touching its stack; "xfel ddr f133" turns the DRAM on first. Jumping to FEL from inside FEL hangs the USB. */
	.text
	.globl stub
stub:
	li t0, 0x20028
	lbu t1, 0(t0)
	li t2, 0xFF
	beq t1, t2, test
	li sp, 0x28000
	mv s1, t1
	li t0, 0x24400
	jr t0
test:
	addi sp, sp, -16
	sd ra, 8(sp)
	li t0, 0x24404          /* enter + 4: jump to load_test */
	jalr t0
	ld ra, 8(sp)
	addi sp, sp, 16
	ret
