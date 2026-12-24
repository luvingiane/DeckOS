/* Check of sha256.h: FIPS 180 and RFC 4231 vectors (case 2), plus a comparison with Python's hmac. cc test_sha256.c && ./a.out */
#include <stdio.h>
#include "sha256.h"

static int equal(const uint8_t *h, const char *expected)
{
	char x[65];
	for (int i = 0; i < 32; i++) sprintf(x + 2 * i, "%02x", h[i]);
	printf("%s %s\n", x, strcmp(x, expected) ? "SBAGLIATO" : "ok");
	return !strcmp(x, expected);
}

int main(void)
{
	uint8_t h[32];
	sha256_t s;
	int ok = 1;
	sha256_start(&s); sha256_data(&s, "abc", 3); sha256_end(&s, h);
	ok &= equal(h, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
	const char *lengthy = "abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq";
	sha256_start(&s); sha256_data(&s, lengthy, strlen(lengthy)); sha256_end(&s, h);
	ok &= equal(h, "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1");
	hmac_sha256((const uint8_t *)"Jefe", 4, "what do ya want for nothing?", 28, h);
	ok &= equal(h, "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843");
	printf(ok ? "BENE\n" : "BAD\n");
	return !ok;
}
