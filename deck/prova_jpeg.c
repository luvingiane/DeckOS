/* Prova e misura di jpeg_c906.h: prova_jpeg file.mjpeg [uscita.yuv] */
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include "jpeg_c906.h"
static double ora(void) { struct timespec t; clock_gettime(CLOCK_MONOTONIC, &t); return t.tv_sec * 1e3 + t.tv_nsec / 1e6; }
int main(int c, char **v)
{
	FILE *f = fopen(v[1], "rb");
	fseek(f, 0, SEEK_END); int n = ftell(f); rewind(f);
	uint8_t *b = malloc(n), *o = malloc(1024 * 608 * 4); fread(b, 1, n, f);
	static jpeg_t j; j.cap = 1024 * 608; j.y = malloc(j.cap); j.cb = malloc(j.cap / 4); j.cr = malloc(j.cap / 4);
	double td = 0, tp = 0; int q = 0, i = 0;
	while (i < n) {
		int e = i + 2;
		while (e < n && !(b[e] == 0xff && b[e + 1] == 0xd9)) e++;
		double a = ora(); if (!jpeg_decodifica(&j, b + i, e + 2 - i)) { printf("fotogramma %d non valido\n", q); return 1; }
		double d = ora(); memcpy(o, j.y, j.mw * j.mh); memcpy(o + j.mw * j.mh, j.cb, j.mw * j.mh / 4); memcpy(o + j.mw * j.mh * 5 / 4, j.cr, j.mw * j.mh / 4); tp += ora() - d; td += d - a; q++; i = e + 2;
	}
	printf("%d fotogrammi %dx%d, %d KB l'uno: decodifica %.1f ms, copia %.1f ms = %.0f al secondo\n", q, j.w, j.h, n / q / 1024, td / q, tp / q, 1000 * q / (td + tp));
	if (c > 2) { f = fopen(v[2], "wb"); fwrite(o, 1, j.mw * j.mh * 3 / 2, f); fclose(f); }
	/* dati rovinati: non deve uscire dai buffer (da provare con -fsanitize=address) */
	srand(1); for (int k = 0; k < (c > 2 ? 3000 : 0); k++) { int m = n < 60000 ? n : 60000; uint8_t *x = malloc(m); memcpy(x, b, m); for (int z = 0; z < 6; z++) x[rand() % (k & 1 ? 700 : m)] = rand(); if (k % 3 == 0) m = rand() % m; jpeg_decodifica(&j, x, m); free(x); }
	return 0;
}
