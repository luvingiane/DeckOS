/* Lingua dell'interfaccia: i testi si scrivono in italiano e si traducono quando si disegnano (T()).
 * Vale anche per i testi fissi che arrivano da deckd; quelli composti con numeri li traduce deckd.
 * La lingua la sceglie Opzioni e la tiene deckd; il deck la ricorda in /tmp/deck.lingua e si riavvia per cambiarla.
 * LINGUA_MANCANTI=file: annota i testi mostrati senza traduzione (per completare lingue/en.inc). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { const char *it, *en; } voce_t;
static voce_t lingua_en[] = {
#include "lingue/en.inc"
};
#define LINGUA_N (sizeof lingua_en / sizeof *lingua_en)
static int lingua_inglese, lingua_pronta, lingua_nmod;
static FILE *lingua_mancanti;
/* le voci che cominciano con '~' sono modelli: %s prende qualunque testo (frasi composte da deckd) */
static voce_t *lingua_mod[128];

static int lingua_cmp(const void *a, const void *b) { return strcmp(((const voce_t *)a)->it, ((const voce_t *)b)->it); }

/* quanto testo fisso ha un modello: "~si rinnova %s" deve vincere su "~%s %s alle %s" */
static int fisso(const char *m) { int n = 0; for (; *m; m++) { if (m[0] == '%' && m[1] == 's') m++; else n++; } return n; }
static int mod_cmp(const void *a, const void *b) { return fisso((*(voce_t *const *)b)->it) - fisso((*(voce_t *const *)a)->it); }

static void lingua_prepara(void)
{
	if (lingua_pronta) return;
	lingua_pronta = 1;
	qsort(lingua_en, LINGUA_N, sizeof *lingua_en, lingua_cmp);
	for (size_t i = 0; i < LINGUA_N && lingua_nmod < 128; i++)
		if (lingua_en[i].it[0] == '~') lingua_mod[lingua_nmod++] = &lingua_en[i];
	qsort(lingua_mod, lingua_nmod, sizeof *lingua_mod, mod_cmp);   /* prima i piu' specifici */
	const char *m = getenv("LINGUA_MANCANTI");
	if (m) lingua_mancanti = fopen(m, "a");
}

void lingua_imposta(const char *codice) { lingua_inglese = codice && !strcmp(codice, "en"); }
const char *lingua_attuale(void) { return lingua_inglese ? "en" : "it"; }

/* s combacia col modello p? i pezzi presi da %s finiscono in cat (al massimo 4) */
static int combacia(const char *p, const char *s, const char **cat, int *lun, int n)
{
	if (!*p) return !*s;
	if (p[0] == '%' && p[1] == 's') {
		if (n == 4) return 0;
		for (const char *f = s + 1; f <= s + strlen(s); f++)   /* il pezzo piu' corto che fa combaciare il resto */
			if (combacia(p + 2, f, cat, lun, n + 1)) { cat[n] = s; lun[n] = (int)(f - s); return 1; }
		return 0;
	}
	return *p == *s && combacia(p + 1, s + 1, cat, lun, n);
}

const char *T(const char *s);

static const char *modello(const char *s, int prof)
{
	static char giro[8][256];
	static int g;
	const char *cat[4];
	int lun[4];
	for (int i = 0; i < lingua_nmod; i++) {
		if (!combacia(lingua_mod[i]->it + 1, s, cat, lun, 0)) continue;
		char *b = giro[g++ & 7], *o = b, *fine = b + 255;
		int k = 0;
		for (const char *q = lingua_mod[i]->en; *q && o < fine; q++) {
			if (q[0] == '%' && q[1] == 's' && k < 4) {
				char pezzo[256];
				snprintf(pezzo, sizeof pezzo, "%.*s", lun[k], cat[k]);
				k++;
				const char *t = prof < 2 ? T(pezzo) : pezzo;   /* anche il pezzo si traduce: "domani alle 13:00" */
				if (t == pezzo || !strcmp(t, pezzo)) t = prof < 2 ? modello(pezzo, prof + 1) : NULL;
				o += snprintf(o, fine - o, "%s", t ? t : pezzo);
				if (o > fine) o = fine;
				q++;
			} else *o++ = *q;
		}
		*o = 0;
		return b;
	}
	return NULL;
}

/* un testo da mostrare, nella lingua scelta: se non c'e' la traduzione resta com'e' */
const char *T(const char *s)
{
	if (!lingua_inglese || !s || !s[0]) return s;
	lingua_prepara();
	voce_t k = { s, 0 }, *v = bsearch(&k, lingua_en, LINGUA_N, sizeof *lingua_en, lingua_cmp);
	if (v) return v->en;
	const char *m = modello(s, 0);
	if (m) return m;
	if (lingua_mancanti) {
		int lettere = 0;
		for (const char *p = s; *p; p++) lettere += (*p >= 'a' && *p <= 'z') || (*p >= 'A' && *p <= 'Z');
		if (lettere >= 2) { fprintf(lingua_mancanti, "%s\n", s); fflush(lingua_mancanti); }
	}
	return s;
}
