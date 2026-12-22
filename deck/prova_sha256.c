/* Verifica di sha256.h: vettori FIPS 180 e RFC 4231 (caso 2), piu' un confronto con hmac di Python. cc prova_sha256.c && ./a.out */
#include <stdio.h>
#include "sha256.h"

static int uguale(const uint8_t *h, const char *atteso)
{
	char x[65];
	for (int i = 0; i < 32; i++) sprintf(x + 2 * i, "%02x", h[i]);
	printf("%s %s\n", x, strcmp(x, atteso) ? "SBAGLIATO" : "ok");
	return !strcmp(x, atteso);
}

int main(void)
{
	uint8_t h[32];
	sha256_t s;
	int ok = 1;
	sha256_inizio(&s); sha256_dati(&s, "abc", 3); sha256_fine(&s, h);
	ok &= uguale(h, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
	const char *lungo = "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq";
	sha256_inizio(&s); sha256_dati(&s, lungo, strlen(lungo)); sha256_fine(&s, h);
	ok &= uguale(h, "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1");
	hmac_sha256((const uint8_t *)"Jefe", 4, "what do ya want for nothing?", 28, h);
	ok &= uguale(h, "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843");
	printf(ok ? "BENE\n" : "MALE\n");
	return !ok;
}
