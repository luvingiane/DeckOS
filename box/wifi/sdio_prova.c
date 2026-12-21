/* Il chip WiFi risponde? Parla SDIO muovendo a mano PG0 (clock) e PG1 (comando), dal kernel che gira gia': niente driver, niente riavvii.
 * sdio_prova              prova e basta
 * sdio_prova PG12=1 ...   prima mette i piedini dati: =1 alto, =0 basso, =p solo resistenza verso l'alto (non forza), =i lasciato com'era
 * Alla fine rimette ogni registro come l'ha trovato. */
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#define PIO 0x02000000
static volatile uint32_t *io;
#define BANCO(b) (io + ((b) - 'A') * 0x30 / 4)
enum { DAT = 4, PULL = 9 };        /* parole: configurazione 0..3, dati 4, resistenze 9..10 */
static uint32_t prima[8][12];

static void modo(char b, int n, int f) { volatile uint32_t *r = BANCO(b) + n / 8; *r = (*r & ~(15u << n % 8 * 4)) | (uint32_t)f << n % 8 * 4; }
static void resistenza(char b, int n, int f) { volatile uint32_t *r = BANCO(b) + PULL + n / 16; *r = (*r & ~(3u << n % 16 * 2)) | (uint32_t)f << n % 16 * 2; }
static void livello(char b, int n, int v) { volatile uint32_t *r = BANCO(b) + DAT; if (v) *r |= 1u << n; else *r &= ~(1u << n); }
static int leggi(char b, int n) { return BANCO(b)[DAT] >> n & 1; }
static void pausa(void) { for (volatile int i = 0; i < 60; i++) ; }

static int passo(int bit)          /* bit < 0: si ascolta. Tutti e due guardano sul fronte di salita */
{
	if (bit >= 0) livello('G', 1, bit);
	pausa();
	livello('G', 0, 1);
	int v = leggi('G', 1);
	pausa();
	livello('G', 0, 0);
	return v;
}

static int crc7(const uint8_t *b, int n)
{
	int c = 0;
	for (int i = 0; i < n * 8; i++) { int x = (b[i / 8] >> (7 - i % 8) & 1) ^ (c >> 6 & 1); c = (c << 1 & 0x7f) ^ (x ? 9 : 0); }
	return c;
}

/* 1 se arriva una risposta di 48 bit in r[6] */
static int comando(int n, uint32_t arg, uint8_t *r)
{
	uint8_t b[6] = { 0x40 | n, arg >> 24, arg >> 16, arg >> 8, arg };
	b[5] = crc7(b, 5) << 1 | 1;
	modo('G', 1, 1);
	for (int i = 0; i < 48; i++) passo(b[i / 8] >> (7 - i % 8) & 1);
	modo('G', 1, 0);
	int ok = 0;
	for (int i = 0; i < 80 && !ok; i++) ok = !passo(-1);
	memset(r, 0, 6);
	for (int i = 1; ok && i < 48; i++) r[i / 8] |= passo(-1) << (7 - i % 8);
	modo('G', 1, 1);
	for (int i = 0; i < 12; i++) passo(1);
	return ok;
}

static int cmd52(int f, uint32_t a)
{
	uint8_t r[6];
	return comando(52, (uint32_t)f << 28 | a << 9, r) && !(r[3] & 0xcb) ? r[4] : -1;
}

int main(int c, char **v)
{
	int fd = open("/dev/mem", O_RDWR | O_SYNC);
	io = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, fd, PIO);
	if (io == MAP_FAILED) { perror("/dev/mem"); return 1; }
	for (int b = 0; b < 8; b++) for (int i = 0; i < 12; i++) prima[b][i] = BANCO('A' + b)[i];
	for (int i = 1; i < c; i++) {
		char b, k; int n;
		if (sscanf(v[i], "P%c%d=%c", &b, &n, &k) != 3 || b < 'B' || b > 'G') { printf("non capisco %s\n", v[i]); return 1; }
		if (k == 'p') { modo(b, n, 0); resistenza(b, n, 1); }
		if (k == '0' || k == '1') { livello(b, n, k == '1'); modo(b, n, 1); }
	}
	if (c > 1) usleep(150000);
	for (int i = 0; i < 6; i++) { resistenza('G', i, 1); livello('G', i, i != 0); modo('G', i, i < 2); }
	usleep(10000);
	printf("a riposo: CMD %d  D0-D3 %d%d%d%d\n", leggi('G', 1), leggi('G', 2), leggi('G', 3), leggi('G', 4), leggi('G', 5));
	uint8_t r[6];
	int si = 0;
	for (int t = 0; t < 3 && !si; t++) {
		for (int i = 0; i < 100; i++) passo(1);
		comando(52, 1u << 31 | 6 << 9 | 8, r);          /* azzera la parte I/O */
		comando(0, 0, r);
		usleep(5000);
		si = comando(5, 0, r);
	}
	if (!si) printf("nessuna risposta\n");
	else {
		printf("RISPONDE: %02x %02x %02x %02x %02x %02x  funzioni %d\n", r[0], r[1], r[2], r[3], r[4], r[5], r[1] >> 4 & 7);
		uint32_t ocr = (r[2] << 16 | r[3] << 8 | r[4]) & 0x300000;
		for (int i = 0; i < 100; i++) { comando(5, ocr, r); if (r[1] & 0x80) break; usleep(10000); }
		comando(3, 0, r);
		uint32_t rca = r[1] << 8 | r[2];
		comando(7, rca << 16, r);
		int cis = cmd52(0, 9) | cmd52(0, 10) << 8 | cmd52(0, 11) << 16;
		printf("pronto, indirizzo %04x, CCCR %02x, CIS a %x\n", rca, cmd52(0, 0), cis);
		for (int a = cis, i = 0; i < 20 && cis > 0; i++) {
			int t = cmd52(0, a), l = cmd52(0, a + 1);
			if (t < 0 || t == 0xff) break;
			if (t == 0) { a++; continue; }
			printf("  tupla %02x:", t);
			for (int k = 0; k < l && k < 32; k++) printf(" %02x", cmd52(0, a + 2 + k));
			if (t == 0x20) printf("   <- costruttore %02x%02x, modello %02x%02x", cmd52(0, a + 3), cmd52(0, a + 2), cmd52(0, a + 5), cmd52(0, a + 4));
			printf("\n");
			a += 2 + l;
		}
	}
	for (int b = 0; b < 8; b++) for (int i = 0; i < 12; i++) if (i != 11) BANCO('A' + b)[i] = prima[b][i];
	return !si;
}
