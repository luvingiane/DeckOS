/* casa-capture {window uuid}: asks KWin for the stream of ONE window and prints the PipeWire node; lives as long as stdin.
 * It is a separate program because KWin grants this permission per executable (casa-capture.desktop): for Python it would apply to every script. */
#include "zkde.h"
#include <poll.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static struct zkde_screencast_unstable_v1 *sc;
static int end;

static void globale(void *d, struct wl_registry *r, uint32_t n, const char *i, uint32_t v)
{
	/* up to 5 KWin announces the node with "created" */
	if (!strcmp(i, zkde_screencast_unstable_v1_interface.name)) sc = wl_registry_bind(r, n, &zkde_screencast_unstable_v1_interface, v < 5 ? v : 5);
}
static void removed(void *d, struct wl_registry *r, uint32_t n) {}
static const struct wl_registry_listener REG = { globale, removed };

static void closed(void *d, struct zkde_screencast_stream_unstable_v1 *s) { end = 1; }
static void created(void *d, struct zkde_screencast_stream_unstable_v1 *s, uint32_t nodo) { printf("%u\n", nodo); fflush(stdout); }
static void failed(void *d, struct zkde_screencast_stream_unstable_v1 *s, const char *e) { fprintf(stderr, "%s\n", e); end = 1; }
static void serial(void *d, struct zkde_screencast_stream_unstable_v1 *s, uint32_t a, uint32_t b) {}
static const struct zkde_screencast_stream_unstable_v1_listener FL = { closed, created, failed, serial };

int main(int c, char **v)
{
	struct wl_display *w = c == 2 ? wl_display_connect(NULL) : NULL;
	if (!w) return 2;
	wl_registry_add_listener(wl_display_get_registry(w), &REG, NULL);
	wl_display_roundtrip(w);
	if (!sc) { fprintf(stderr, "KWin does not allow the capture\n"); return 3; }
	struct zkde_screencast_stream_unstable_v1 *s = zkde_screencast_unstable_v1_stream_window(sc, v[1], ZKDE_SCREENCAST_UNSTABLE_V1_POINTER_HIDDEN);
	zkde_screencast_stream_unstable_v1_add_listener(s, &FL, NULL);
	while (!end) {
		struct pollfd p[2] = { { wl_display_get_fd(w), POLLIN }, { 0, POLLIN } };
		char b;
		if (wl_display_dispatch_pending(w) < 0 || end) break;
		wl_display_flush(w);
		if (poll(p, 2, -1) < 0) break;
		if (p[1].revents && read(0, &b, 1) <= 0) break;
		if (p[0].revents && wl_display_dispatch(w) < 0) break;
	}
	return 0;
}
