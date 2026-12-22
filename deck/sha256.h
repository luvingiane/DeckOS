/* SHA-256 e HMAC-SHA256 (FIPS 180-4, RFC 2104), per la sfida di deckd quando il box arriva dal WiFi.
 * Verifica: prova_sha256.c (vettori FIPS e RFC 4231). */
#ifndef DECK_SHA256_H
#define DECK_SHA256_H
#include <stdint.h>
#include <string.h>

typedef struct { uint32_t h[8]; uint64_t n; uint8_t b[64]; } sha256_t;

static const uint32_t SHA_K[64] = {
	0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
	0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
	0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
	0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
	0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
	0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
	0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
	0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2 };

#define SHA_R(x, n) (((x) >> (n)) | ((x) << (32 - (n))))

static void sha256_blocco(sha256_t *s, const uint8_t *p)
{
	uint32_t w[64], a[8];
	for (int i = 0; i < 16; i++) w[i] = (uint32_t)p[4 * i] << 24 | (uint32_t)p[4 * i + 1] << 16 | (uint32_t)p[4 * i + 2] << 8 | p[4 * i + 3];
	for (int i = 16; i < 64; i++) {
		uint32_t s0 = SHA_R(w[i - 15], 7) ^ SHA_R(w[i - 15], 18) ^ (w[i - 15] >> 3);
		uint32_t s1 = SHA_R(w[i - 2], 17) ^ SHA_R(w[i - 2], 19) ^ (w[i - 2] >> 10);
		w[i] = w[i - 16] + s0 + w[i - 7] + s1;
	}
	memcpy(a, s->h, sizeof a);
	for (int i = 0; i < 64; i++) {
		uint32_t t1 = a[7] + (SHA_R(a[4], 6) ^ SHA_R(a[4], 11) ^ SHA_R(a[4], 25)) + ((a[4] & a[5]) ^ (~a[4] & a[6])) + SHA_K[i] + w[i];
		uint32_t t2 = (SHA_R(a[0], 2) ^ SHA_R(a[0], 13) ^ SHA_R(a[0], 22)) + ((a[0] & a[1]) ^ (a[0] & a[2]) ^ (a[1] & a[2]));
		memmove(a + 1, a, 7 * sizeof *a);
		a[4] += t1;
		a[0] = t1 + t2;
	}
	for (int i = 0; i < 8; i++) s->h[i] += a[i];
}

static void sha256_inizio(sha256_t *s)
{
	static const uint32_t H0[8] = { 0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19 };
	memcpy(s->h, H0, sizeof H0);
	s->n = 0;
}

static void sha256_dati(sha256_t *s, const void *d, size_t n)
{
	const uint8_t *p = d;
	while (n--) {
		s->b[s->n++ % 64] = *p++;
		if (s->n % 64 == 0) sha256_blocco(s, s->b);
	}
}

static void sha256_fine(sha256_t *s, uint8_t out[32])
{
	uint64_t bit = s->n * 8;
	uint8_t z = 0x80;
	sha256_dati(s, &z, 1);
	z = 0;
	while (s->n % 64 != 56) sha256_dati(s, &z, 1);
	for (int i = 7; i >= 0; i--) { z = (uint8_t)(bit >> (8 * i)); sha256_dati(s, &z, 1); }
	for (int i = 0; i < 32; i++) out[i] = (uint8_t)(s->h[i / 4] >> (24 - 8 * (i % 4)));
}

static void hmac_sha256(const uint8_t *k, size_t nk, const void *msg, size_t nm, uint8_t out[32])
{
	uint8_t blocco[64] = { 0 }, dentro[32];
	sha256_t s;
	if (nk > 64) { sha256_inizio(&s); sha256_dati(&s, k, nk); sha256_fine(&s, blocco); }
	else memcpy(blocco, k, nk);
	for (int i = 0; i < 64; i++) blocco[i] ^= 0x36;
	sha256_inizio(&s); sha256_dati(&s, blocco, 64); sha256_dati(&s, msg, nm); sha256_fine(&s, dentro);
	for (int i = 0; i < 64; i++) blocco[i] ^= 0x36 ^ 0x5c;
	sha256_inizio(&s); sha256_dati(&s, blocco, 64); sha256_dati(&s, dentro, 32); sha256_fine(&s, out);
}

#endif
