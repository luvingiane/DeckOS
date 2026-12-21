/* JPEG baseline 4:2:0 -> piani Y, Cb, Cr. Solo cio' che manda deckd: 3 componenti, una scansione, niente restart.
 * Quasi tutti i blocchi hanno pochi coefficienti: la IDCT salta colonne e blocchi vuoti. */
#ifndef JPEG_C906_H
#define JPEG_C906_H
#include <stdint.h>
#include <string.h>

typedef struct { uint16_t veloce[512]; int32_t max[18]; int off[17]; uint8_t sim[256]; int ok; } jh_t;
typedef struct {
	int w, h, mw, mh;                /* mw, mh: dimensioni dei piani, multiple di 16 */
	uint8_t *y, *cb, *cr;            /* passo mw per Y, mw/2 per Cb e Cr */
	int cap;                         /* byte disponibili in y (cb, cr: cap/4) */
	uint16_t q[4][64]; jh_t dc[2], ac[2];
	const uint8_t *p, *fine; uint64_t bit; int n, sfora;
} jpeg_t;

static const uint8_t j_zz[80] = { 0,1,8,16,9,2,3,10,17,24,32,25,18,11,4,5,12,19,26,33,40,48,41,34,27,20,13,6,7,14,21,28,35,42,49,56,57,50,43,36,29,22,15,23,30,37,44,51,58,59,52,45,38,31,39,46,53,60,61,54,47,55,62,63,
	63,63,63,63,63,63,63,63,63,63,63,63,63,63,63,63 };

static int j_huff(jh_t *h, const uint8_t *p, int len)
{
	int tot = 0, cod = 0, k = 0;
	for (int i = 0; i < 16; i++) tot += p[i];
	if (len < 16 + tot || tot > 256) return 0;
	memcpy(h->sim, p + 16, tot);
	memset(h->veloce, 0, sizeof h->veloce);
	for (int l = 1; l <= 16; l++) {
		h->off[l] = k - cod;
		for (int i = 0; i < p[l - 1]; i++, cod++, k++) {
			if (cod >> l) return 0;
			if (l <= 9) for (int j = 0; j < 1 << (9 - l); j++) h->veloce[cod << (9 - l) | j] = l << 8 | h->sim[k];
		}
		h->max[l] = p[l - 1] ? cod << (16 - l) : -1;
		cod <<= 1;
	}
	return h->ok = 1;
}

static inline void j_riempi(jpeg_t *j)
{
	if (j->fine - j->p >= 8) {           /* di solito: 8 byte in un colpo, se fra quelli che servono non c'e' un FF */
		uint64_t v;
		memcpy(&v, j->p, 8);
		v = __builtin_bswap64(v);
		int k = (64 - j->n) >> 3;
		uint64_t t = k < 8 ? v | ~0ull >> (k * 8) : v;       /* quelli in piu' non contano: FF qui sotto diventa 00 */
		uint64_t c = ~(k < 8 ? t ^ ~0ull >> (k * 8) : t);
		if (!((c - 0x0101010101010101ull) & ~c & 0x8080808080808080ull)) {
			if (!k) return;
			j->bit |= (k < 8 ? v >> (64 - k * 8) << (64 - k * 8) : v) >> j->n;
			j->p += k; j->n += k * 8;
			return;
		}
	}
	while (j->n <= 56) {
		uint64_t b = 0;
		if (j->p < j->fine) {
			b = *j->p++;
			if (b == 0xff) { if (j->p < j->fine && !*j->p) j->p++; else { j->p = j->fine; b = 0; } }
		} else if (++j->sfora > 64) { j->n = 64; return; }
		j->bit |= b << (56 - j->n);
		j->n += 8;
	}
}

static inline int j_simbolo(jpeg_t *j, const jh_t *h)
{
	int v = h->veloce[j->bit >> 55];
	if (v) { j->bit <<= v >> 8; j->n -= v >> 8; return v & 255; }
	int c = j->bit >> 48;
	for (int l = 10; l <= 16; l++) if (c < h->max[l]) { v = h->sim[((c >> (16 - l)) + h->off[l]) & 255]; j->bit <<= l; j->n -= l; return v; }
	j->sfora = 1000;
	return 0;
}

static inline int j_valore(jpeg_t *j, int s)
{
	int v = j->bit >> (64 - s);
	j->bit <<= s; j->n -= s;
	return v < 1 << (s - 1) ? v - (1 << s) + 1 : v;
}

static inline uint8_t j_lim(int v) { return v < 0 ? 0 : v > 255 ? 255 : v; }

#define J_1D(s0, s1, s2, s3, s4, s5, s6, s7, R) \
	int p2 = s2, p3 = s6, p1 = (p2 + p3) * 2217, t2 = p1 - p3 * 7567, t3 = p1 + p2 * 3135; \
	int t0 = ((s0) + (s4)) * 4096 + (R), t1 = ((s0) - (s4)) * 4096 + (R); \
	int x0 = t0 + t3, x3 = t0 - t3, x1 = t1 + t2, x2 = t1 - t2; \
	t0 = s7; t1 = s5; t2 = s3; t3 = s1; \
	int p4 = t1 + t3, p5; p3 = t0 + t2; p1 = t0 + t3; p2 = t1 + t2; p5 = (p3 + p4) * 4816; \
	t0 *= 1223; t1 *= 8410; t2 *= 12586; t3 *= 6149; \
	p1 = p5 - p1 * 3685; p2 = p5 - p2 * 10497; p3 *= -8034; p4 *= -1597; \
	t3 += p1 + p4; t2 += p2 + p3; t1 += p2 + p4; t0 += p1 + p3;

/* K: 4 = nella meta' alta (righe o colonne 4-7) non c'e' niente, e il compilatore toglie mezza trasformata */
#define J_COLONNA(K) { J_1D(s[0], s[8], s[16], s[24], K > 4 ? s[32] : 0, K > 4 ? s[40] : 0, K > 4 ? s[48] : 0, K > 4 ? s[56] : 0, 512) \
	t[i] = (x0 + t3) >> 10; t[56 + i] = (x0 - t3) >> 10; t[8 + i] = (x1 + t2) >> 10; t[48 + i] = (x1 - t2) >> 10; \
	t[16 + i] = (x2 + t1) >> 10; t[40 + i] = (x2 - t1) >> 10; t[24 + i] = (x3 + t0) >> 10; t[32 + i] = (x3 - t0) >> 10; }
#define J_RIGA(K) for (int i = 0; i < 8; i++, o += passo) { \
	const int *s = t + i * 8; \
	J_1D(s[0], K > 1 ? s[1] : 0, K > 2 ? s[2] : 0, K > 2 ? s[3] : 0, K > 4 ? s[4] : 0, K > 4 ? s[5] : 0, K > 4 ? s[6] : 0, K > 4 ? s[7] : 0, 65536 + (128 << 17)) \
	int a0 = (x0 + t3) >> 17, a7 = (x0 - t3) >> 17, a1 = (x1 + t2) >> 17, a6 = (x1 - t2) >> 17, a2 = (x2 + t1) >> 17, a5 = (x2 - t1) >> 17, a3 = (x3 + t0) >> 17, a4 = (x3 - t0) >> 17; \
	if (__builtin_expect((unsigned)(a0 | a1 | a2 | a3 | a4 | a5 | a6 | a7) > 255, 0)) { \
		a0 = j_lim(a0); a1 = j_lim(a1); a2 = j_lim(a2); a3 = j_lim(a3); a4 = j_lim(a4); a5 = j_lim(a5); a6 = j_lim(a6); a7 = j_lim(a7); } \
	uint32_t b0 = a0 | a1 << 8 | a2 << 16 | (uint32_t)a3 << 24, b1 = a4 | a5 << 8 | a6 << 16 | (uint32_t)a7 << 24; \
	uint64_t v = (uint64_t)b1 << 32 | b0; \
	memcpy(o, &v, 8); }

/* col, rig: quali colonne e righe del blocco hanno coefficienti */
static void j_idct(const int16_t *b, uint8_t *o, int passo, unsigned col, unsigned rig)
{
	int t[64];
	int n = col & 0xf0 ? 8 : col & 0x0c ? 4 : 2;
	for (int i = 0; i < n; i++) {
		const int16_t *s = b + i;
		if (rig == 1 || !(col >> i & 1)) for (int k = 0; k < 64; k += 8) t[k + i] = s[0] * 4;       /* colonna vuota: s[0] e' zero */
		else if (rig & 0xf0) J_COLONNA(8)
		else J_COLONNA(4)
	}
	if (n == 8) J_RIGA(8)
	else if (n == 4) J_RIGA(4)
	else J_RIGA(2)
}

static inline void j_blocco(jpeg_t *j, const jh_t *dc, const jh_t *ac, const uint16_t *q, int *pred, uint8_t *o, int passo)
{
	int16_t b[64] = { 0 };
	unsigned col = 1, rig = 1;
	if (j->n < 32) j_riempi(j);
	int s = j_simbolo(j, dc) & 15, k = 1;
	if (s) *pred += j_valore(j, s);
	b[0] = *pred * q[0];
	for (; k < 64; k++) {
		if (j->n < 32) j_riempi(j);
		int rs = j_simbolo(j, ac);
		if (!(s = rs & 15)) { if (rs != 0xf0) break; k += 15; continue; }
		k += rs >> 4;
		int z = j_zz[k];
		b[z] = j_valore(j, s) * q[k & 63];
		col |= 1u << (z & 7); rig |= 1u << (z >> 3);
	}
	if (k == 1) {
		uint64_t v = j_lim((b[0] + 4 + 1024) >> 3) * 0x0101010101010101ull;
		for (int i = 0; i < 8; i++) memcpy(o + i * passo, &v, 8);
	} else j_idct(b, o, passo, col, rig);
}

/* 1 se riuscito. I piani li alloca chi chiama. */
static int jpeg_decodifica(jpeg_t *j, const uint8_t *d, int len)
{
	const uint8_t *p = d + 2, *fine = d + len;
	int qi[3] = { 0 }, di[3] = { 0 }, ai[3] = { 0 }, id[3] = { 0 };
	if (len < 4 || d[0] != 0xff || d[1] != 0xd8) return 0;
	j->w = 0;
	for (;;) {
		if (fine - p < 4 || p[0] != 0xff) return 0;
		int m = p[1], l = p[2] << 8 | p[3];
		if (l < 2 || fine - p < l + 2) return 0;
		const uint8_t *s = p + 4, *e = p + 2 + l;
		if (m == 0xdb) for (; e - s >= 65; s += 65) { if (*s > 3) return 0; for (int i = 0; i < 64; i++) j->q[*s][i] = s[1 + i]; }
		else if (m == 0xc4) while (e - s >= 17) {
			int c = *s, n = 17;
			for (int i = 1; i <= 16; i++) n += s[i];
			if ((c & 0xee) || !j_huff(c >> 4 ? &j->ac[c & 1] : &j->dc[c & 1], s + 1, e - s - 1)) return 0;
			s += n;
		} else if (m == 0xc0) {
			if (l < 17 || s[0] != 8 || s[5] != 3 || s[7] != 0x22 || s[10] != 0x11 || s[13] != 0x11) return 0;
			j->h = s[1] << 8 | s[2]; j->w = s[3] << 8 | s[4];
			j->mw = (j->w + 15) & ~15; j->mh = (j->h + 15) & ~15;
			if (!j->w || !j->h || j->mw * j->mh > j->cap) return 0;
			for (int i = 0; i < 3; i++) { id[i] = s[6 + i * 3]; qi[i] = s[8 + i * 3] & 3; }
		} else if (m == 0xda) {
			if (l < 12 || s[0] != 3 || !j->w) return 0;
			for (int i = 0; i < 3; i++) { if (s[1 + i * 2] != id[i]) return 0; di[i] = s[2 + i * 2] >> 4 & 1; ai[i] = s[2 + i * 2] & 1; }
			p = e;
			break;
		} else if ((m > 0xc0 && m < 0xd0) || m == 0xdd) return 0;
		p = e;
	}
	for (int i = 0; i < 3; i++) if (!j->dc[di[i]].ok || !j->ac[ai[i]].ok) return 0;
	j->p = p; j->fine = fine; j->bit = 0; j->n = 0; j->sfora = 0;
	int pr[3] = { 0 }, W = j->mw, C = W / 2;
	for (int my = 0; my < j->mh / 16; my++) {
		for (int mx = 0; mx < W / 16; mx++) {
			uint8_t *y = j->y + my * 16 * W + mx * 16;
			for (int k = 0; k < 4; k++) j_blocco(j, &j->dc[di[0]], &j->ac[ai[0]], j->q[qi[0]], &pr[0], y + (k >> 1) * 8 * W + (k & 1) * 8, W);
			j_blocco(j, &j->dc[di[1]], &j->ac[ai[1]], j->q[qi[1]], &pr[1], j->cb + my * 8 * C + mx * 8, C);
			j_blocco(j, &j->dc[di[2]], &j->ac[ai[2]], j->q[qi[2]], &pr[2], j->cr + my * 8 * C + mx * 8, C);
		}
		if (j->sfora > 64) return 0;
	}
	return 1;
}

#endif
