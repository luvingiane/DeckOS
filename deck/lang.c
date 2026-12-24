/* Interface language: texts are written in English and translated when drawn (T()).
 * This applies to fixed texts coming from deckd too; deckd translates the ones built with numbers.
 * Settings choose the language and deckd keeps it; the deck remembers it in /tmp/deck.lang and restarts to change it.
 * LANG_MISSING=file: logs texts shown without a translation (to complete lang/it.inc). Without a choice the deck
 * speaks Italian, as before. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct { const char *en, *it; } entry_t;
static entry_t lang_table[] = {
#include "lang/it.inc"
};
#define LANG_N (sizeof lang_table / sizeof *lang_table)
static int lang_english, lang_ready, lang_nmod;   /* lang_english: no translation */
static FILE *lang_missing;
/* entries starting with '~' are templates: %s takes any text (phrases built by deckd) */
static entry_t *lang_mod[128];

static int lang_cmp(const void *a, const void *b) { return strcmp(((const entry_t *)a)->en, ((const entry_t *)b)->en); }

/* how much fixed text a template has: "~renews %s" must win over "~%s %s at %s" */
static int fixed(const char *m) { int n = 0; for (; *m; m++) { if (m[0] == '%' && m[1] == 's') m++; else n++; } return n; }
static int mod_cmp(const void *a, const void *b) { return fixed((*(entry_t *const *)b)->en) - fixed((*(entry_t *const *)a)->en); }

static void lang_prepare(void)
{
	if (lang_ready) return;
	lang_ready = 1;
	qsort(lang_table, LANG_N, sizeof *lang_table, lang_cmp);
	for (size_t i = 0; i < LANG_N && lang_nmod < 128; i++)
		if (lang_table[i].en[0] == '~') lang_mod[lang_nmod++] = &lang_table[i];
	qsort(lang_mod, lang_nmod, sizeof *lang_mod, mod_cmp);   /* the most specific first */
	const char *m = getenv("LANG_MISSING");
	if (m) lang_missing = fopen(m, "a");
}

void lang_set(const char *code) { lang_english = code && !strcmp(code, "en"); }
const char *lang_current(void) { return lang_english ? "en" : "it"; }

/* does s match template p? the pieces taken by %s go to cat (4 at most) */
static int matches(const char *p, const char *s, const char **cat, int *lun, int n)
{
	if (!*p) return !*s;
	if (p[0] == '%' && p[1] == 's') {
		if (n == 4) return 0;
		for (const char *f = s + 1; f <= s + strlen(s); f++)   /* the shortest piece that makes the rest match */
			if (matches(p + 2, f, cat, lun, n + 1)) { cat[n] = s; lun[n] = (int)(f - s); return 1; }
		return 0;
	}
	return *p == *s && matches(p + 1, s + 1, cat, lun, n);
}

const char *T(const char *s);

static const char *model(const char *s, int prof)
{
	static char turn[8][256];
	static int g;
	const char *cat[4];
	int lun[4];
	for (int i = 0; i < lang_nmod; i++) {
		if (!matches(lang_mod[i]->en + 1, s, cat, lun, 0)) continue;
		char *b = turn[g++ & 7], *o = b, *end = b + 255;
		int k = 0;
		for (const char *q = lang_mod[i]->it; *q && o < end; q++) {
			if (q[0] == '%' && q[1] == 's' && k < 4) {
				char piece[256];
				snprintf(piece, sizeof piece, "%.*s", lun[k], cat[k]);
				k++;
				const char *t = prof < 2 ? T(piece) : piece;   /* the piece is translated too: "tomorrow at 13:00" */
				if (t == piece || !strcmp(t, piece)) t = prof < 2 ? model(piece, prof + 1) : NULL;
				o += snprintf(o, end - o, "%s", t ? t : piece);
				if (o > end) o = end;
				q++;
			} else *o++ = *q;
		}
		*o = 0;
		return b;
	}
	return NULL;
}

/* a text to show, in the chosen language: without a translation it stays as it is */
const char *T(const char *s)
{
	if (lang_english || !s || !s[0]) return s;
	lang_prepare();
	entry_t k = { s, 0 }, *v = bsearch(&k, lang_table, LANG_N, sizeof *lang_table, lang_cmp);
	if (v) return v->it;
	const char *m = model(s, 0);
	if (m) return m;
	if (lang_missing) {
		int letters = 0;
		for (const char *p = s; *p; p++) letters += (*p >= 'a' && *p <= 'z') || (*p >= 'A' && *p <= 'Z');
		if (letters >= 2) { fprintf(lang_missing, "%s\n", s); fflush(lang_missing); }
	}
	return s;
}
