/* casa-pip: preme Ctrl+Shift+] (o }, che vale uguale) nella finestra attiva, la scorciatoia di Firefox e Zen per aprire il video in PiP. Nient'altro:
 * KWin concede l'invio di tasti per eseguibile, e questo eseguibile sa premere solo questa combinazione. */
#include "finto.h"
#include <linux/input-event-codes.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>
#include <xkbcommon/xkbcommon.h>

static struct org_kde_kwin_fake_input *fi;
static struct wl_seat *seat;
static int tasto, altgr;

/* Con Ctrl+Shift premuti, quale tasto da' ] o }? Sulla tastiera americana da solo, su quella italiana con AltGr. */
static void mappa(void *d, struct wl_keyboard *k, uint32_t f, int32_t fd, uint32_t n)
{
	char *t = f == WL_KEYBOARD_KEYMAP_FORMAT_XKB_V1 ? mmap(NULL, n, PROT_READ, MAP_PRIVATE, fd, 0) : MAP_FAILED;
	close(fd);
	if (t == MAP_FAILED) return;
	struct xkb_context *c = xkb_context_new(XKB_CONTEXT_NO_FLAGS);
	struct xkb_keymap *m = xkb_keymap_new_from_string(c, t, XKB_KEYMAP_FORMAT_TEXT_V1, XKB_KEYMAP_COMPILE_NO_FLAGS);
	for (int g = 0; m && g < 2 && !tasto; g++) for (xkb_keycode_t i = 9; i < 100 && !tasto; i++) {
		const xkb_keysym_t *s;
		/* shortcut: guarda la prima disposizione; con un'altra attiva (gb) la scorciatoia potrebbe non partire */
		if (xkb_keymap_key_get_syms_by_level(m, i, 0, g ? 3 : 1, &s) == 1 && (*s == XKB_KEY_bracketright || *s == XKB_KEY_braceright)) { tasto = i - 8; altgr = g; }
	}
	xkb_keymap_unref(m);
	xkb_context_unref(c);
	munmap(t, n);
}
static void no1(void *d, struct wl_keyboard *k, uint32_t a, struct wl_surface *s, struct wl_array *b) {}
static void no2(void *d, struct wl_keyboard *k, uint32_t a, struct wl_surface *s) {}
static void no3(void *d, struct wl_keyboard *k, uint32_t a, uint32_t b, uint32_t c, uint32_t e) {}
static void no4(void *d, struct wl_keyboard *k, uint32_t a, uint32_t b, uint32_t c, uint32_t e, uint32_t f) {}
static const struct wl_keyboard_listener TAST = { mappa, no1, no2, no3, no4 };
static void globale(void *d, struct wl_registry *r, uint32_t n, const char *i, uint32_t v)
{
	if (!strcmp(i, org_kde_kwin_fake_input_interface.name) && v >= 4) fi = wl_registry_bind(r, n, &org_kde_kwin_fake_input_interface, 4);
	if (!strcmp(i, wl_seat_interface.name) && !seat) seat = wl_registry_bind(r, n, &wl_seat_interface, 1);
}
static void tolto(void *d, struct wl_registry *r, uint32_t n) {}
static const struct wl_registry_listener REG = { globale, tolto };

int main(void)
{
	struct wl_display *w = wl_display_connect(NULL);
	if (!w) return 2;
	wl_registry_add_listener(wl_display_get_registry(w), &REG, NULL);
	wl_display_roundtrip(w);
	if (!fi || !seat) return 3;
	wl_keyboard_add_listener(wl_seat_get_keyboard(seat), &TAST, NULL);
	wl_display_roundtrip(w);
	if (!tasto) return 4;
	org_kde_kwin_fake_input_authenticate(fi, "casa-deck", "apre il video in PiP");
	const int T[] = { KEY_LEFTCTRL, KEY_LEFTSHIFT, altgr ? KEY_RIGHTALT : 0, tasto };
	for (int i = 0; i < 4; i++) if (T[i]) org_kde_kwin_fake_input_keyboard_key(fi, T[i], 1);
	wl_display_roundtrip(w);
	usleep(40000);
	for (int i = 3; i >= 0; i--) if (T[i]) org_kde_kwin_fake_input_keyboard_key(fi, T[i], 0);
	wl_display_roundtrip(w);
	return 0;
}
