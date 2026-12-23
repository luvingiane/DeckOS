/* casa-tocco: i tocchi del box sulla finestra del PC che sta guardando ("Guarda sul deck").
 * Legge da stdin righe "x y fase" (coordinate globali di KWin; fase 0 giu', 1 muove, 2 su) e le manda a KWin come
 * puntatore: sposta e preme/rilascia il tasto sinistro. Nient'altro: KWin concede l'input finto per eseguibile
 * (casa-tocco.desktop), e questo eseguibile sa fare solo questo. deckd decide dove, dentro la finestra guardata. */
#include "finto.h"
#include <linux/input-event-codes.h>
#include <stdio.h>
#include <string.h>

static struct org_kde_kwin_fake_input *fi;

static void globale(void *d, struct wl_registry *r, uint32_t n, const char *i, uint32_t v)
{
	if (!strcmp(i, org_kde_kwin_fake_input_interface.name) && v >= 3) fi = wl_registry_bind(r, n, &org_kde_kwin_fake_input_interface, v < 4 ? v : 4);
}
static void tolto(void *d, struct wl_registry *r, uint32_t n) {}
static const struct wl_registry_listener REG = { globale, tolto };

int main(void)
{
	struct wl_display *w = wl_display_connect(NULL);
	if (!w) return 2;
	wl_registry_add_listener(wl_display_get_registry(w), &REG, NULL);
	wl_display_roundtrip(w);
	if (!fi) return 3;
	org_kde_kwin_fake_input_authenticate(fi, "casa-deck", "i tocchi del deck sulla finestra che sta guardando");
	wl_display_roundtrip(w);
	char riga[64];
	int giu = 0;
	while (fgets(riga, sizeof riga, stdin)) {
		double x, y;
		int f;
		if (sscanf(riga, "%lf %lf %d", &x, &y, &f) != 3 || f < 0 || f > 2) continue;
		org_kde_kwin_fake_input_pointer_motion_absolute(fi, wl_fixed_from_double(x), wl_fixed_from_double(y));
		if (f == 0 && !giu) { org_kde_kwin_fake_input_button(fi, BTN_LEFT, 1); giu = 1; }
		if (f == 2 && giu) { org_kde_kwin_fake_input_button(fi, BTN_LEFT, 0); giu = 0; }
		if (wl_display_flush(w) < 0) break;
	}
	if (giu) org_kde_kwin_fake_input_button(fi, BTN_LEFT, 0);    /* mai un tasto lasciato premuto */
	wl_display_roundtrip(w);
	return 0;
}
