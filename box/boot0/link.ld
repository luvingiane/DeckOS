/* boot0 del box: il caricatore vive a BASE: 0x24400, dopo il payload DRAM di xfel (0x20000-0x240d8);
 * per la prova da FEL a 0x43000000, in DRAM (scrivere in SRAM oltre 0x24400 uccide la sessione FEL del BROM) */
OUTPUT_ARCH(riscv)
ENTRY(entra)
SECTIONS
{
	. = BASE;
	.text : { *(.entra) *(.text*) *(.rodata*) *(.srodata*) }
	.data : { *(.data*) *(.sdata*) }
	. = ALIGN(8);
	__bss_start = .;
	.bss : { *(.sbss*) *(.bss*) *(COMMON) }
	. = ALIGN(8);
	__bss_end = .;
	ASSERT(BASE > 0x40000000 || __bss_end <= 0x27000, "boot0: il caricatore non lascia spazio allo stack")
	/DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) *(.riscv.attributes) }
}
