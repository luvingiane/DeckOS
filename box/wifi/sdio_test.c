/* Does the WiFi chip answer? Speaks SDIO by moving PG0 (clock) and PG1 (command) by hand, from the running kernel: no driver, no reboots.
 * sdio_test              just test
 * sdio_test PG12=1 ...   first sets the data pins: =1 high, =0 low, =p pull-up only (does not drive), =i left as it was
 * At the end it puts every register back as it found it. */
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

#define PIO 0x02000000
static volatile uint32_t *io;
#define BENCH(b) (io + ((b) - 'A') * 0x30 / 4)
enum { DAT = 4, PULL = 9 };        /* words: configuration 0..3, data 4, pulls 9..10 */
static uint32_t before[8][12];

static void mode(char b, int n, int f) { volatile uint32_t *r = BENCH(b) + n / 8; *r = (*r & ~(15u << n % 8 * 4)) | (uint32_t)f << n % 8 * 4; }
static void pull(char b, int n, int f) { volatile uint32_t *r = BENCH(b) + PULL + n / 16; *r = (*r & ~(3u << n % 16 * 2)) | (uint32_t)f << n % 16 * 2; }
static void level(char b, int n, int v) { volatile uint32_t *r = BENCH(b) + DAT; if (v) *r |= 1u << n; else *r &= ~(1u << n); }
static int read_in(char b, int n) { return BENCH(b)[DAT] >> n & 1; }
static void pause(void) { for (volatile int i = 0; i < 60; i++) ; }

static int step(int bit)          /* bit < 0: listen. Both sample on the rising edge */
{
	if (bit >= 0) level('G', 1, bit);
	pause();
	level('G', 0, 1);
	int v = read_in('G', 1);
	pause();
	level('G', 0, 0);
	return v;
}

static int crc7(const uint8_t *b, int n)
{
	int c = 0;
	for (int i = 0; i < n * 8; i++) { int x = (b[i / 8] >> (7 - i % 8) & 1) ^ (c >> 6 & 1); c = (c << 1 & 0x7f) ^ (x ? 9 : 0); }
	return c;
}

/* 1 if a 48-bit response arrives in r[6] */
static int command(int n, uint32_t arg, uint8_t *r)
{
	uint8_t b[6] = { 0x40 | n, arg >> 24, arg >> 16, arg >> 8, arg };
	b[5] = crc7(b, 5) << 1 | 1;
	mode('G', 1, 1);
	for (int i = 0; i < 48; i++) step(b[i / 8] >> (7 - i % 8) & 1);
	mode('G', 1, 0);
	int ok = 0;
	for (int i = 0; i < 80 && !ok; i++) ok = !step(-1);
	memset(r, 0, 6);
	for (int i = 1; ok && i < 48; i++) r[i / 8] |= step(-1) << (7 - i % 8);
	mode('G', 1, 1);
	for (int i = 0; i < 12; i++) step(1);
	return ok;
}

static int cmd52(int f, uint32_t a)
{
	uint8_t r[6];
	return command(52, (uint32_t)f << 28 | a << 9, r) && !(r[3] & 0xcb) ? r[4] : -1;
}

int main(int c, char **v)
{
	int fd = open("/dev/mem", O_RDWR | O_SYNC);
	io = mmap(NULL, 4096, PROT_READ | PROT_WRITE, MAP_SHARED, fd, PIO);
	if (io == MAP_FAILED) { perror("/dev/mem"); return 1; }
	for (int b = 0; b < 8; b++) for (int i = 0; i < 12; i++) before[b][i] = BENCH('A' + b)[i];
	for (int i = 1; i < c; i++) {
		char b, k; int n;
		if (sscanf(v[i], "P%c%d=%c", &b, &n, &k) != 3 || b < 'B' || b > 'G') { printf("cannot parse %s\n", v[i]); return 1; }
		if (k == 'p') { mode(b, n, 0); pull(b, n, 1); }
		if (k == '0' || k == '1') { level(b, n, k == '1'); mode(b, n, 1); }
	}
	if (c > 1) usleep(150000);
	for (int i = 0; i < 6; i++) { pull('G', i, 1); level('G', i, i != 0); mode('G', i, i < 2); }
	usleep(10000);
	printf("idle: CMD %d  D0-D3 %d%d%d%d\n", read_in('G', 1), read_in('G', 2), read_in('G', 3), read_in('G', 4), read_in('G', 5));
	uint8_t r[6];
	int si = 0;
	for (int t = 0; t < 3 && !si; t++) {
		for (int i = 0; i < 100; i++) step(1);
		command(52, 1u << 31 | 6 << 9 | 8, r);          /* reset the I/O part */
		command(0, 0, r);
		usleep(5000);
		si = command(5, 0, r);
	}
	if (!si) printf("no response\n");
	else {
		printf("ANSWERS: %02x %02x %02x %02x %02x %02x  functions %d\n", r[0], r[1], r[2], r[3], r[4], r[5], r[1] >> 4 & 7);
		uint32_t ocr = (r[2] << 16 | r[3] << 8 | r[4]) & 0x300000;
		for (int i = 0; i < 100; i++) { command(5, ocr, r); if (r[1] & 0x80) break; usleep(10000); }
		command(3, 0, r);
		uint32_t rca = r[1] << 8 | r[2];
		command(7, rca << 16, r);
		int cis = cmd52(0, 9) | cmd52(0, 10) << 8 | cmd52(0, 11) << 16;
		printf("ready, address %04x, CCCR %02x, CIS at %x\n", rca, cmd52(0, 0), cis);
		for (int a = cis, i = 0; i < 20 && cis > 0; i++) {
			int t = cmd52(0, a), l = cmd52(0, a + 1);
			if (t < 0 || t == 0xff) break;
			if (t == 0) { a++; continue; }
			printf("  tuple %02x:", t);
			for (int k = 0; k < l && k < 32; k++) printf(" %02x", cmd52(0, a + 2 + k));
			if (t == 0x20) printf("   <- maker %02x%02x, model %02x%02x", cmd52(0, a + 3), cmd52(0, a + 2), cmd52(0, a + 5), cmd52(0, a + 4));
			printf("\n");
			a += 2 + l;
		}
	}
	for (int b = 0; b < 8; b++) for (int i = 0; i < 12; i++) if (i != 11) BENCH('A' + b)[i] = before[b][i];
	return !si;
}
