/* casa-touch: the box's touches on the PC window it is watching ("Watch on the deck").
 * Reads lines "x y phase" from stdin (KWin global coordinates; phase 0 down, 1 move, 2 up) and sends them to KWin as
 * pointer: moves and presses/releases the left button. Nothing else: KWin grants fake input per executable
 * (casa-touch.desktop), and this executable can only do this. deckd decides where, inside the watched window. */
#include "fake.h"
#include <linux/input-event-codes.h>
#include <stdio.h>
#include <string.h>

static struct org_kde_kwin_fake_input *fi;

static void globale(void *d, struct wl_registry *r, uint32_t n, const char *i, uint32_t v)
{
	if (!strcmp(i, org_kde_kwin_fake_input_interface.name) && v >= 3) fi = wl_registry_bind(r, n, &org_kde_kwin_fake_input_interface, v < 4 ? v : 4);
}
static void removed(void *d, struct wl_registry *r, uint32_t n) {}
static const struct wl_registry_listener REG = { globale, removed };

int main(void)
{
	struct wl_display *w = wl_display_connect(NULL);
	if (!w) return 2;
	wl_registry_add_listener(wl_display_get_registry(w), &REG, NULL);
	wl_display_roundtrip(w);
	if (!fi) return 3;
	org_kde_kwin_fake_input_authenticate(fi, "casa-deck", "the deck's touches on the window it is watching");
	wl_display_roundtrip(w);
	char row[64];
	int down = 0;
	while (fgets(row, sizeof row, stdin)) {
		double x, y;
		int f;
		if (sscanf(row, "%lf %lf %d", &x, &y, &f) != 3 || f < 0 || f > 2) continue;
		org_kde_kwin_fake_input_pointer_motion_absolute(fi, wl_fixed_from_double(x), wl_fixed_from_double(y));
		if (f == 0 && !down) { org_kde_kwin_fake_input_button(fi, BTN_LEFT, 1); down = 1; }
		if (f == 2 && down) { org_kde_kwin_fake_input_button(fi, BTN_LEFT, 0); down = 0; }
		if (wl_display_flush(w) < 0) break;
	}
	if (down) org_kde_kwin_fake_input_button(fi, BTN_LEFT, 0);    /* never a button left pressed */
	wl_display_roundtrip(w);
	return 0;
}
