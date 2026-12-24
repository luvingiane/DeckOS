/* The box's boot0: after the DRAM (xfel's payload) it loads OpenSBI, DTB and kernel from microSD or SPI flash and starts.
 * If no image is valid it jumps to FEL: deckd loads the box as before.
 * Image ("slot"): a 512-byte header (see slot_t), then the pieces. CRC32 over everything.
 *   SD: slot A at sector 2048 (1 MB), slot B at sector 67584 (33 MB): the valid one with the higher seq wins.
 *   Flash: one slot at 0x10000. */
#include <stdint.h>

#define R32(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define FEL 0x20
#define SD_A 2048
#define SD_B (2048 + 65536)
#define SPI_SLOT 0x10000

typedef struct { uint32_t load, off, len, crc; } piece_t;
typedef struct { char magic[8]; uint32_t seq, n; piece_t p[8]; uint32_t crc; } slot_t;
static uint8_t hdr_buf[512] __attribute__((aligned(8)));
/* trace at the end of the DRAM: after a return to FEL it is read with xfel (the RAM stays) */
#define TRACE ((volatile uint32_t *)0x43ff0000)
static uint32_t tab[256];

void *memcpy(void *d, const void *s, unsigned long n)   /* the compiler's struct copies */
{
	uint8_t *a = d;
	const uint8_t *b = s;
	while (n--) *a++ = *b++;
	return d;
}

/* the watchdog, when on (real boot and test), needs a kick during long reads */
static void cane(void) { R32(0x020500b0) = (0xa57 << 1) | 1; }

static uint64_t cycles(void) { uint64_t c; __asm__ volatile("rdcycle %0" : "=r"(c)); return c; }

static void wait(unsigned n) { while (n--) __asm__ volatile("nop"); }

static uint32_t crc32(uint32_t c, const uint8_t *p, uint32_t n)
{
	c = ~c;
	while (n--) c = tab[(c ^ *p++) & 0xff] ^ (c >> 8);
	return ~c;
}

/* ------------------------------------------------------------ microSD (SMHC0, PIO) */
#define SMHC 0x04020000
#define GCTRL 0x00
#define CLKDIV 0x04
#define TMOUT 0x08
#define CTYPE 0x0c
#define BLKSZ 0x10
#define BYTCNT 0x14
#define CMD 0x18
#define CMDARG 0x1c
#define RESP0 0x20
#define RINTSTS 0x38
#define STATUS 0x3c
#define FIFO 0x200
#define ERRORS 0xbbc2   /* resp, crc, timeout, fifo, start/end bit */

static int sd_hc;

static int sd_clock(uint32_t div)
{
	R32(SMHC + CLKDIV) = div;   /* bit16 = card clock on */
	R32(SMHC + CMD) = (1u << 31) | (1 << 21) | (1 << 13);
	for (int t = 0; t < 1000000; t++) if (!(R32(SMHC + CMD) & (1u << 31))) return 0;
	return -1;
}

/* fl: 1 = response, 2 = long, 4 = check crc, 32 = initial sequence */
static int sd_cmd(int idx, uint32_t arg, int fl)
{
	uint32_t c = (1u << 31) | (1 << 29) | (1 << 13) | idx;
	if (fl & 1) c |= 1 << 6;
	if (fl & 2) c |= 1 << 7;
	if (fl & 4) c |= 1 << 8;
	if (fl & 32) c |= 1 << 15;
	R32(SMHC + RINTSTS) = 0xffffffff;
	R32(SMHC + CMDARG) = arg;
	R32(SMHC + CMD) = c;
	for (int t = 0; t < 2000000; t++) {
		uint32_t s = R32(SMHC + RINTSTS);
		if (s & ERRORS) return -1;
		if (s & (1 << 2)) return 0;
	}
	return -1;
}

static int sd_init(void)
{
	/* pins PF0-PF5 function 2, pull-up except the clock (PF2) */
	R32(0x020000f0) = (R32(0x020000f0) & ~0xffffffu) | 0x222222;
	R32(0x02000114) = (R32(0x02000114) & ~0xfffu) | 0x545;
	/* module clock: 24 MHz from the crystal; reset and bus */
	R32(0x0200184c) |= (1 << 16) | (1 << 0);
	R32(0x02001830) = 1u << 31;
	TRACE[12] = 1;
	R32(SMHC + GCTRL) = 0x7;
	for (int t = 0; t < 100000 && (R32(SMHC + GCTRL) & 0x7); t++) ;
	TRACE[12] = 2;
	R32(SMHC + GCTRL) |= 1u << 31;          /* FIFO read by the CPU */
	R32(SMHC + TMOUT) = 0xffffffff;
	R32(SMHC + CTYPE) = 0;
	if (sd_clock((1 << 16) | 30)) return -1;   /* 24 MHz / 60 = 400 kHz */
	TRACE[12] = 3;
	wait(200000);
	sd_cmd(0, 0, 32);
	TRACE[12] = 4;
	int v2 = !sd_cmd(8, 0x1aa, 1 | 4) && (R32(SMHC + RESP0) & 0xfff) == 0x1aa;
	uint32_t ocr = 0;
	for (int i = 0; i < 2000; i++) {
		if (sd_cmd(55, 0, 1 | 4) || sd_cmd(41, v2 ? 0x40ff8000 : 0x00ff8000, 1)) return -1;
		ocr = R32(SMHC + RESP0);
		if (ocr & (1u << 31)) break;
		wait(20000);
	}
	if (!(ocr & (1u << 31))) return -1;
	sd_hc = (ocr >> 30) & 1;
	TRACE[12] = 5;
	TRACE[13] = ocr;
	if (sd_cmd(2, 0, 1 | 2 | 4) || sd_cmd(3, 0, 1 | 4)) return -1;
	uint32_t rca = R32(SMHC + RESP0) & 0xffff0000;
	if (sd_cmd(7, rca, 1 | 4)) return -1;
	if (sd_cmd(55, rca, 1 | 4) || sd_cmd(6, 2, 1 | 4)) return -1;   /* bus a 4 bit */
	R32(SMHC + CTYPE) = 1;
	TRACE[12] = 6;
	if (!sd_hc && sd_cmd(16, 512, 1 | 4)) return -1;
	return sd_clock((1 << 16) | 1);         /* 24 MHz / 2 = 12 MHz */
}

static int sd_read(uint32_t sector, uint32_t n, uint8_t *dst)
{
	while (n) {
		uint32_t k = n > 1024 ? 1024 : n;
		R32(SMHC + GCTRL) |= 1 << 1;     /* empty the FIFO */
		for (int t = 0; t < 100000 && (R32(SMHC + GCTRL) & 2); t++) ;
		R32(SMHC + BLKSZ) = 512;
		R32(SMHC + BYTCNT) = k * 512;
		uint32_t c = (1u << 31) | (1 << 29) | (1 << 13) | (1 << 6) | (1 << 8) | (1 << 9) | (k > 1 ? (1 << 12) | 18 : 17);
		R32(SMHC + RINTSTS) = 0xffffffff;
		R32(SMHC + CMDARG) = sd_hc ? sector : sector * 512;
		R32(SMHC + CMD) = c;
		uint32_t *d = (uint32_t *)dst, words = k * 128;
		for (uint32_t i = 0, t = 0; i < words;) {
			if (R32(SMHC + RINTSTS) & ERRORS) return -1;
			if (!(R32(SMHC + STATUS) & (1 << 2))) { d[i++] = R32(SMHC + FIFO); t = 0; }
			else if (++t > 5000000) return -1;
		}
		uint32_t end = (1 << 3) | (k > 1 ? 1 << 14 : 0);
		for (int t = 0; (R32(SMHC + RINTSTS) & end) != end; t++)
			if ((R32(SMHC + RINTSTS) & ERRORS) || t > 5000000) return -1;
		sector += k; n -= k; dst += k * 512;
		cane();
	}
	return 0;
}

/* ------------------------------------------------------------ SPI flash (SPI0, as xfel payloads/d1_f133/spi) */
#define SPI 0x04025000

static void spi_init(void)
{
	R32(0x02000060) = (R32(0x02000060) & ~0xffff00u) | 0x222200;   /* PC2-PC5 function 2 */
	R32(0x0200196c) |= 1 << 16;
	R32(0x02001940) = (1u << 31) | (1 << 24) | (6 - 1);           /* PLL_PERI0 / 6 */
	R32(0x0200196c) |= 1 << 0;
	R32(SPI + 0x24) = 0x1000;                                      /* CCR */
	R32(SPI + 0x04) |= (1u << 31) | (1 << 7) | (1 << 1) | (1 << 0);
	for (int t = 0; t < 1000000 && (R32(SPI + 0x04) & (1u << 31)); t++) ;
	R32(SPI + 0x08) = (R32(SPI + 0x08) & ~0x3u) | (1 << 6) | (1 << 2);
	R32(SPI + 0x18) |= (1u << 31) | (1 << 15);
}

static void spi_cs(int down) { R32(SPI + 0x08) = (R32(SPI + 0x08) & ~((3u << 4) | (1u << 7))) | (down ? 0 : 1u << 7); }

static int spi_xfer(const uint8_t *tx, uint8_t *rx, uint32_t len)
{
	while (len) {
		uint32_t n = len > 64 ? 64 : len;
		R32(SPI + 0x30) = n;
		R32(SPI + 0x34) = n;
		R32(SPI + 0x38) = n;
		for (uint32_t i = 0; i < n; i++) *(volatile uint8_t *)(SPI + 0x200) = tx ? tx[i] : 0xff;
		R32(SPI + 0x08) |= 1u << 31;
		for (int t = 0; R32(SPI + 0x08) & (1u << 31); t++) if (t > 1000000) return -1;
		for (int t = 0; (R32(SPI + 0x1c) & 0xff) < n; t++) if (t > 1000000) return -1;
		for (uint32_t i = 0; i < n; i++) { uint8_t v = *(volatile uint8_t *)(SPI + 0x300); if (rx) rx[i] = v; }
		if (tx) tx += n;
		if (rx) rx += n;
		len -= n;
		if (!(len & 0xffff)) cane();
	}
	return 0;
}

static int spi_read(uint32_t a, uint32_t n, uint8_t *dst)
{
	uint8_t c[4] = { 0x03, a >> 16, a >> 8, a };
	spi_cs(1);
	int r = spi_xfer(c, 0, 4) || spi_xfer(0, dst, n);
	spi_cs(0);
	return r ? -1 : 0;
}

/* ------------------------------------------------------------ images */
static int su_sd;

static int read_in(uint32_t base, uint32_t off, uint32_t n, uint8_t *dst)
{
	if (!su_sd) return spi_read(base + off, n, dst);
	return sd_read(base + off / 512, (n + 511) / 512, dst);   /* pack.py aligns the pieces to 512 */
}

static const slot_t *header(uint32_t base)
{
	const slot_t *s = (const slot_t *)hdr_buf;
	if (read_in(base, 0, 512, hdr_buf)) return 0;
	for (int i = 0; i < 8; i++) if (s->magic[i] != "CASAIMG1"[i]) return 0;
	if (s->n < 3 || s->n > 8 || crc32(0, hdr_buf, (uint32_t)((const uint8_t *)&s->crc - hdr_buf)) != s->crc) return 0;
	return s;
}

static uint32_t seq_di(uint32_t base) { const slot_t *s = header(base); return s ? s->seq : 0; }

/* loads the pieces into DRAM, checks them and starts; returns only if something is wrong */
static void load(uint32_t base)
{
	const slot_t *s = header(base);
	if (!s) return;
	slot_t c = *s;
	for (uint32_t i = 0; i < c.n; i++) {
		uint8_t *d = (uint8_t *)(uintptr_t)c.p[i].load;
		if (read_in(base, c.p[i].off, c.p[i].len, d) || crc32(0, d, c.p[i].len) != c.p[i].crc) return;
	}
	__asm__ volatile("fence.i");
	register long a0 __asm__("a0") = 0, a1 __asm__("a1") = c.p[1].load;   /* OpenSBI: hart 0, DTB */
	__asm__ volatile("jr %2" :: "r"(a0), "r"(a1), "r"((uintptr_t)c.p[0].load));
}

static void table(void)
{
	for (uint32_t i = 0; i < 256; i++) {
		uint32_t c = i;
		for (int k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >> 1) : c >> 1;
		tab[i] = c;
	}
}

/* run from FEL (DRAM already on): tries the two readers without writing anything, then returns to xfel */
#define WDT_CFG 0x020500b4
#define WDT_MODE 0x020500b8

void load_test(void)
{
	/* if something hangs the watchdog resets (the DRAM stays): the trace says where */
	R32(WDT_CFG) = 0x16aa0001;
	R32(WDT_MODE) = 0x16aa00b1;
	TRACE[0] = 0xCA5A0002;
	TRACE[7] = 0x10;
	table();
	TRACE[7] = 1;
	TRACE[2] = sd_init();
	TRACE[3] = sd_hc;
	TRACE[7] = 2;
	TRACE[4] = sd_read(16, 1, (uint8_t *)0x43ff1000);
	TRACE[5] = sd_read(249, 8, (uint8_t *)0x43ff1200);
	TRACE[9] = seq_di(SD_A);
	TRACE[10] = seq_di(SD_B);
	TRACE[7] = 3;
	spi_init();
	TRACE[7] = 4;
	TRACE[6] = spi_read(0, 4096, (uint8_t *)0x43ff3000);
	TRACE[7] = 5;
	/* long reads asked by test.py: [16] SD sectors -> 0x40000000, [17] flash bytes -> 0x41000000 */
	uint64_t t = cycles();
	if (TRACE[16]) TRACE[18] = sd_read(0, TRACE[16], (uint8_t *)0x40000000);
	TRACE[19] = (cycles() - t) >> 20;
	TRACE[7] = 6;
	t = cycles();
	if (TRACE[17]) TRACE[20] = spi_read(0, TRACE[17], (uint8_t *)0x41000000);
	TRACE[21] = (cycles() - t) >> 20;
	TRACE[7] = 7;
	R32(WDT_MODE) = 0x16aa0000;   /* back to xfel: watchdog off */
}

/* Safety: an RTC register (it survives the watchdog reset) marks "boot in progress"; Linux clears it as soon as it starts
 * (box/init). If it is still there at the next boot, the attempt failed: straight to FEL, where deckd loads the box,
 * instead of retrying from the SD forever. (0x07090108 is the BROM's FEL mark: do not touch it.) */
#define SIGN 0x0709010c
#define IN_PROGRESS 0xCA5A1001

void load_main(uint32_t since)
{
	if (R32(SIGN) == IN_PROGRESS) { R32(SIGN) = 0; ((void (*)(void))FEL)(); }
	R32(SIGN) = IN_PROGRESS;
	table();
	TRACE[0] = 0xCA5A0001;
	TRACE[1] = since;
	/* from: 0 = booted from SD, 3 = from flash, other = run from FEL as a test (SD first) */
	for (int turn = 0; turn < 2; turn++) {
		su_sd = since == 3 ? turn == 1 : turn == 0;
		if (su_sd) {
			if ((TRACE[8] = sd_init())) continue;
			uint32_t a = seq_di(SD_A), b = seq_di(SD_B);
			TRACE[9] = a; TRACE[10] = b;
			if (a || b) load(a >= b ? SD_A : SD_B);
			if (a && b) load(a >= b ? SD_B : SD_A);   /* the newest was broken: the other one */
		} else {
			spi_init();
			load(SPI_SLOT);
		}
	}
	TRACE[11] = 0xFE1;
	R32(SIGN) = 0;
	((void (*)(void))FEL)();
}
