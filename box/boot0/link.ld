/* The box's boot0: the loader lives at BASE: 0x24400, after xfel's DRAM payload (0x20000-0x240d8);
 * for the test from FEL at 0x43000000, in DRAM (writing to SRAM beyond 0x24400 kills the BROM's FEL session) */
OUTPUT_ARCH(riscv)
ENTRY(enter)
SECTIONS
{
	. = BASE;
	.text : { *(.enter) *(.text*) *(.rodata*) *(.srodata*) }
	.data : { *(.data*) *(.sdata*) }
	. = ALIGN(8);
	__bss_start = .;
	.bss : { *(.sbss*) *(.bss*) *(COMMON) }
	. = ALIGN(8);
	__bss_end = .;
	ASSERT(BASE > 0x40000000 || __bss_end <= 0x27000, "boot0: the loader leaves no room for the stack")
	/DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) *(.riscv.attributes) }
}
