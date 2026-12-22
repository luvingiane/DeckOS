/* boot0 del box: dopo la DRAM (payload di xfel) carica OpenSBI, DTB e kernel da microSD o flash SPI e parte.
 * Se nessuna immagine e' valida salta in FEL: deckd ricarica il box come prima.
 * Immagine ("slot"): intestazione da 512 byte (vedi slot_t), poi i pezzi. CRC32 su tutto.
 *   SD: slot A al settore 2048 (1 MB), slot B al settore 67584 (33 MB): vince la valida con seq piu' alto.
 *   Flash: una slot a 0x10000. */
#include <stdint.h>

#define R32(a) (*(volatile uint32_t *)(uintptr_t)(a))
#define FEL 0x20
#define SD_A 2048
#define SD_B (2048 + 65536)
#define SPI_SLOT 0x10000

typedef struct { uint32_t carica, off, len, crc; } pezzo_t;
typedef struct { char magic[8]; uint32_t seq, n; pezzo_t p[8]; uint32_t crc; } slot_t;
static uint8_t intest[512] __attribute__((aligned(8)));
/* traccia in fondo alla DRAM: dopo un ritorno in FEL si legge con xfel (la RAM resta) */
#define TRACCIA ((volatile uint32_t *)0x43ff0000)
static uint32_t tab[256];

void *memcpy(void *d, const void *s, unsigned long n)   /* le copie di struct del compilatore */
{
	uint8_t *a = d;
	const uint8_t *b = s;
	while (n--) *a++ = *b++;
	return d;
}

/* il watchdog acceso (avvio vero e prova) va rinfrescato durante le letture lunghe */
static void cane(void) { R32(0x020500b0) = (0xa57 << 1) | 1; }

static uint64_t cicli(void) { uint64_t c; __asm__ volatile("rdcycle %0" : "=r"(c)); return c; }

static void attendi(unsigned n) { while (n--) __asm__ volatile("nop"); }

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
#define ERRORI 0xbbc2   /* resp, crc, timeout, fifo, start/end bit */

static int sd_hc;

static int sd_clock(uint32_t div)
{
	R32(SMHC + CLKDIV) = div;   /* bit16 = clock della scheda acceso */
	R32(SMHC + CMD) = (1u << 31) | (1 << 21) | (1 << 13);
	for (int t = 0; t < 1000000; t++) if (!(R32(SMHC + CMD) & (1u << 31))) return 0;
	return -1;
}

/* fl: 1 = risposta, 2 = lunga, 4 = controlla crc, 32 = sequenza iniziale */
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
		if (s & ERRORI) return -1;
		if (s & (1 << 2)) return 0;
	}
	return -1;
}

static int sd_init(void)
{
	/* pin PF0-PF5 funzione 2, pull-up tranne il clock (PF2) */
	R32(0x020000f0) = (R32(0x020000f0) & ~0xffffffu) | 0x222222;
	R32(0x02000114) = (R32(0x02000114) & ~0xfffu) | 0x545;
	/* clock del modulo: 24 MHz dal quarzo; reset e bus */
	R32(0x0200184c) |= (1 << 16) | (1 << 0);
	R32(0x02001830) = 1u << 31;
	TRACCIA[12] = 1;
	R32(SMHC + GCTRL) = 0x7;
	for (int t = 0; t < 100000 && (R32(SMHC + GCTRL) & 0x7); t++) ;
	TRACCIA[12] = 2;
	R32(SMHC + GCTRL) |= 1u << 31;          /* FIFO letta dalla CPU */
	R32(SMHC + TMOUT) = 0xffffffff;
	R32(SMHC + CTYPE) = 0;
	if (sd_clock((1 << 16) | 30)) return -1;   /* 24 MHz / 60 = 400 kHz */
	TRACCIA[12] = 3;
	attendi(200000);
	sd_cmd(0, 0, 32);
	TRACCIA[12] = 4;
	int v2 = !sd_cmd(8, 0x1aa, 1 | 4) && (R32(SMHC + RESP0) & 0xfff) == 0x1aa;
	uint32_t ocr = 0;
	for (int i = 0; i < 2000; i++) {
		if (sd_cmd(55, 0, 1 | 4) || sd_cmd(41, v2 ? 0x40ff8000 : 0x00ff8000, 1)) return -1;
		ocr = R32(SMHC + RESP0);
		if (ocr & (1u << 31)) break;
		attendi(20000);
	}
	if (!(ocr & (1u << 31))) return -1;
	sd_hc = (ocr >> 30) & 1;
	TRACCIA[12] = 5;
	TRACCIA[13] = ocr;
	if (sd_cmd(2, 0, 1 | 2 | 4) || sd_cmd(3, 0, 1 | 4)) return -1;
	uint32_t rca = R32(SMHC + RESP0) & 0xffff0000;
	if (sd_cmd(7, rca, 1 | 4)) return -1;
	if (sd_cmd(55, rca, 1 | 4) || sd_cmd(6, 2, 1 | 4)) return -1;   /* bus a 4 bit */
	R32(SMHC + CTYPE) = 1;
	TRACCIA[12] = 6;
	if (!sd_hc && sd_cmd(16, 512, 1 | 4)) return -1;
	return sd_clock((1 << 16) | 1);         /* 24 MHz / 2 = 12 MHz */
}

static int sd_leggi(uint32_t settore, uint32_t n, uint8_t *dst)
{
	while (n) {
		uint32_t k = n > 1024 ? 1024 : n;
		R32(SMHC + GCTRL) |= 1 << 1;     /* svuota la FIFO */
		for (int t = 0; t < 100000 && (R32(SMHC + GCTRL) & 2); t++) ;
		R32(SMHC + BLKSZ) = 512;
		R32(SMHC + BYTCNT) = k * 512;
		uint32_t c = (1u << 31) | (1 << 29) | (1 << 13) | (1 << 6) | (1 << 8) | (1 << 9) | (k > 1 ? (1 << 12) | 18 : 17);
		R32(SMHC + RINTSTS) = 0xffffffff;
		R32(SMHC + CMDARG) = sd_hc ? settore : settore * 512;
		R32(SMHC + CMD) = c;
		uint32_t *d = (uint32_t *)dst, parole = k * 128;
		for (uint32_t i = 0, t = 0; i < parole;) {
			if (R32(SMHC + RINTSTS) & ERRORI) return -1;
			if (!(R32(SMHC + STATUS) & (1 << 2))) { d[i++] = R32(SMHC + FIFO); t = 0; }
			else if (++t > 5000000) return -1;
		}
		uint32_t fine = (1 << 3) | (k > 1 ? 1 << 14 : 0);
		for (int t = 0; (R32(SMHC + RINTSTS) & fine) != fine; t++)
			if ((R32(SMHC + RINTSTS) & ERRORI) || t > 5000000) return -1;
		settore += k; n -= k; dst += k * 512;
		cane();
	}
	return 0;
}

/* ------------------------------------------------------------ flash SPI (SPI0, come xfel payloads/d1_f133/spi) */
#define SPI 0x04025000

static void spi_init(void)
{
	R32(0x02000060) = (R32(0x02000060) & ~0xffff00u) | 0x222200;   /* PC2-PC5 funzione 2 */
	R32(0x0200196c) |= 1 << 16;
	R32(0x02001940) = (1u << 31) | (1 << 24) | (6 - 1);           /* PLL_PERI0 / 6 */
	R32(0x0200196c) |= 1 << 0;
	R32(SPI + 0x24) = 0x1000;                                      /* CCR */
	R32(SPI + 0x04) |= (1u << 31) | (1 << 7) | (1 << 1) | (1 << 0);
	for (int t = 0; t < 1000000 && (R32(SPI + 0x04) & (1u << 31)); t++) ;
	R32(SPI + 0x08) = (R32(SPI + 0x08) & ~0x3u) | (1 << 6) | (1 << 2);
	R32(SPI + 0x18) |= (1u << 31) | (1 << 15);
}

static void spi_cs(int giu) { R32(SPI + 0x08) = (R32(SPI + 0x08) & ~((3u << 4) | (1u << 7))) | (giu ? 0 : 1u << 7); }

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

static int spi_leggi(uint32_t a, uint32_t n, uint8_t *dst)
{
	uint8_t c[4] = { 0x03, a >> 16, a >> 8, a };
	spi_cs(1);
	int r = spi_xfer(c, 0, 4) || spi_xfer(0, dst, n);
	spi_cs(0);
	return r ? -1 : 0;
}

/* ------------------------------------------------------------ immagini */
static int su_sd;

static int leggi(uint32_t base, uint32_t off, uint32_t n, uint8_t *dst)
{
	if (!su_sd) return spi_leggi(base + off, n, dst);
	return sd_leggi(base + off / 512, (n + 511) / 512, dst);   /* impacchetta.py allinea i pezzi a 512 */
}

static const slot_t *intestazione(uint32_t base)
{
	const slot_t *s = (const slot_t *)intest;
	if (leggi(base, 0, 512, intest)) return 0;
	for (int i = 0; i < 8; i++) if (s->magic[i] != "CASAIMG1"[i]) return 0;
	if (s->n < 3 || s->n > 8 || crc32(0, intest, (uint32_t)((const uint8_t *)&s->crc - intest)) != s->crc) return 0;
	return s;
}

static uint32_t seq_di(uint32_t base) { const slot_t *s = intestazione(base); return s ? s->seq : 0; }

/* carica i pezzi in DRAM, li verifica e parte; torna solo se qualcosa non va */
static void carica(uint32_t base)
{
	const slot_t *s = intestazione(base);
	if (!s) return;
	slot_t c = *s;
	for (uint32_t i = 0; i < c.n; i++) {
		uint8_t *d = (uint8_t *)(uintptr_t)c.p[i].carica;
		if (leggi(base, c.p[i].off, c.p[i].len, d) || crc32(0, d, c.p[i].len) != c.p[i].crc) return;
	}
	__asm__ volatile("fence.i");
	register long a0 __asm__("a0") = 0, a1 __asm__("a1") = c.p[1].carica;   /* OpenSBI: hart 0, DTB */
	__asm__ volatile("jr %2" :: "r"(a0), "r"(a1), "r"((uintptr_t)c.p[0].carica));
}

static void tabella(void)
{
	for (uint32_t i = 0; i < 256; i++) {
		uint32_t c = i;
		for (int k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >> 1) : c >> 1;
		tab[i] = c;
	}
}

/* lanciato da FEL (DRAM gia' accesa): prova i due lettori senza scrivere nulla, poi torna a xfel */
#define WDT_CFG 0x020500b4
#define WDT_MODE 0x020500b8

void carica_prova(void)
{
	/* se qualcosa si pianta il watchdog resetta (la DRAM resta): la traccia dice dove */
	R32(WDT_CFG) = 0x16aa0001;
	R32(WDT_MODE) = 0x16aa00b1;
	TRACCIA[0] = 0xCA5A0002;
	TRACCIA[7] = 0x10;
	tabella();
	TRACCIA[7] = 1;
	TRACCIA[2] = sd_init();
	TRACCIA[3] = sd_hc;
	TRACCIA[7] = 2;
	TRACCIA[4] = sd_leggi(16, 1, (uint8_t *)0x43ff1000);
	TRACCIA[5] = sd_leggi(249, 8, (uint8_t *)0x43ff1200);
	TRACCIA[9] = seq_di(SD_A);
	TRACCIA[10] = seq_di(SD_B);
	TRACCIA[7] = 3;
	spi_init();
	TRACCIA[7] = 4;
	TRACCIA[6] = spi_leggi(0, 4096, (uint8_t *)0x43ff3000);
	TRACCIA[7] = 5;
	/* letture lunghe chieste da prova.py: [16] settori SD -> 0x40000000, [17] byte di flash -> 0x41000000 */
	uint64_t t = cicli();
	if (TRACCIA[16]) TRACCIA[18] = sd_leggi(0, TRACCIA[16], (uint8_t *)0x40000000);
	TRACCIA[19] = (cicli() - t) >> 20;
	TRACCIA[7] = 6;
	t = cicli();
	if (TRACCIA[17]) TRACCIA[20] = spi_leggi(0, TRACCIA[17], (uint8_t *)0x41000000);
	TRACCIA[21] = (cicli() - t) >> 20;
	TRACCIA[7] = 7;
	R32(WDT_MODE) = 0x16aa0000;   /* torna a xfel: watchdog spento */
}

/* Sicura: un registro dell'RTC (resta dopo il reset del watchdog) segna "avvio in corso"; Linux lo azzera appena parte
 * (box/init). Se all'avvio dopo e' ancora li', il tentativo e' fallito: dritti in FEL, dove deckd ricarica il box,
 * invece di riprovare dalla SD all'infinito. (0x07090108 e' il segno FEL del BROM: non va toccato.) */
#define SEGNO 0x0709010c
#define IN_CORSO 0xCA5A1001

void carica_main(uint32_t da)
{
	if (R32(SEGNO) == IN_CORSO) { R32(SEGNO) = 0; ((void (*)(void))FEL)(); }
	R32(SEGNO) = IN_CORSO;
	tabella();
	TRACCIA[0] = 0xCA5A0001;
	TRACCIA[1] = da;
	/* da: 0 = partito dalla SD, 3 = dalla flash, altro = lanciato da FEL per prova (prima la SD) */
	for (int giro = 0; giro < 2; giro++) {
		su_sd = da == 3 ? giro == 1 : giro == 0;
		if (su_sd) {
			if ((TRACCIA[8] = sd_init())) continue;
			uint32_t a = seq_di(SD_A), b = seq_di(SD_B);
			TRACCIA[9] = a; TRACCIA[10] = b;
			if (a || b) carica(a >= b ? SD_A : SD_B);
			if (a && b) carica(a >= b ? SD_B : SD_A);   /* la piu' nuova era rotta: l'altra */
		} else {
			spi_init();
			carica(SPI_SLOT);
		}
	}
	TRACCIA[11] = 0xFE1;
	R32(SEGNO) = 0;
	((void (*)(void))FEL)();
}
