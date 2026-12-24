/* Simulator on the PC: reads a snapshot recorded by deckd (real data) and saves the pages as PPM.
 * Use: deck-sim snapshot.bin [prefix]  — see record.py */
#include "lvgl/lvgl.h"
#include "model.h"
#include "proto.h"
#include "video_glass.h"
#include <stdio.h>
#include <sys/stat.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define W 1024
#define H 600
static uint32_t fb[W * H];
static uint32_t buf[W * H];
static uint32_t t_ms;
static state_t S;
static int received;

static uint32_t tick(void) { return t_ms; }

static void flush(lv_display_t *d, const lv_area_t *a, uint8_t *px)
{
	uint32_t *p = (uint32_t *)px;
	for (int y = a->y1; y <= a->y2; y++)
		for (int x = a->x1; x <= a->x2; x++) fb[y * W + x] = *p++;
	lv_display_flush_ready(d);
}

void deck_command(const char *a, const char *i, const char *v) { if (!ui_wifi_command(a, i, v)) printf("COMMAND %s %s %s\n", a, i, v); }
void proto_snapshot(const state_t *n) { S = *n; received = 1; }

void deck_wake(void) { }
void proto_key(const char *h) { (void)h; }
void proto_addresses(const char *l) { (void)l; }
void proto_challenge(const char *n) { (void)n; }
static void advance(int ms) { for (int i = 0; i < ms; i += 10) { t_ms += 10; lv_timer_handler(); } }

/* with the video below: blends as the hardware does. SOTTO = file with 1024x576 BGRA pixels */
static const char *below;
static void blend(void)
{
	static uint32_t v[1024 * 576];
	FILE *f = fopen(below, "rb");
	int r[4];
	if (!f) return;
	if (fread(v, 4, 1024 * 576, f)) {}
	fclose(f);
	lv_area_t a = { 0, 0, W - 1, H - 1 };
	ui_video_slot(r);
	int tw = LV_MAX(r[2], r[3] * 16 / 9), fu = (tw - r[2]) / 2;
	ui_video_veil(fb, &a);
	{	/* the glass, one channel at a time */
		static uint8_t p[1024 * 576];
		lv_area_t ar[12]; vv_zone_t z[12];
		int n = ui_video_glasses(ar, 12);
		for (int i = 0; i < n; i++) z[i] = (vv_zone_t){ (ar[i].x1 - r[0] + fu) * 1024 / tw, (ar[i].y1 - r[1]) * 576 / r[3], (ar[i].x2 - r[0] + fu) * 1024 / tw, (ar[i].y2 - r[1]) * 576 / r[3], 24 };
		for (int c = 0; c < 24; c += 8) {
			for (int i = 0; i < 1024 * 576; i++) p[i] = v[i] >> c;
			vv_plan(p, 1024, 576, 16, z, n);
			for (int i = 0; i < 1024 * 576; i++) v[i] = (v[i] & ~(255u << c)) | (uint32_t)p[i] << c;
		}
	}
	for (int i = 0; i < W * H; i++) {
		int x = i % W - r[0], y = i / W - r[1];
		uint32_t s = x >= 0 && y >= 0 && x < r[2] && y < r[3] ? v[y * 576 / r[3] * 1024 + (x + fu) * 1024 / tw] : 0, o = 0, k = 255 - (fb[i] >> 24);
		for (int c = 0; c < 24; c += 8) { uint32_t t = (fb[i] >> c & 255) + (s >> c & 255) * k / 255; o |= (t > 255 ? 255 : t) << c; }
		fb[i] = o;
	}
}

static void save(const char *name)
{
	lv_obj_invalidate(lv_screen_active());
	advance(700);
	lv_refr_now(NULL);
	if (below) blend();
	char f[160];
	snprintf(f, sizeof f, "shot/%s.ppm", name);
	mkdir("shot", 0755);
	FILE *o = fopen(f, "wb");
	if (!o) { perror(f); exit(1); }
	fprintf(o, "P6\n%d %d\n255\n", W, H);
	for (int i = 0; i < W * H; i++) { uint32_t c = fb[i]; fputc((c >> 16) & 255, o); fputc((c >> 8) & 255, o); fputc(c & 255, o); }
	fclose(o);
	printf("saved %s\n", f);
}

int main(int argc, char **argv)
{
	const char *file = argc > 1 ? argv[1] : "snapshot.bin";
	const char *pre = argc > 2 ? argv[2] : "";
	lv_init();
	lv_tick_set_cb(tick);
	lv_display_t *d = lv_display_create(W, H);
	lv_display_set_color_format(d, LV_COLOR_FORMAT_XRGB8888);
	lv_display_set_buffers(d, buf, NULL, sizeof buf, LV_DISPLAY_RENDER_MODE_PARTIAL);
	lv_display_set_flush_cb(d, flush);

	FILE *f = fopen(file, "rb");
	if (!f) { perror(file); return 1; }
	static char b[1 << 16];
	size_t n;
	while ((n = fread(b, 1, sizeof b, f)) > 0)
		if (proto_data(b, n) < 0) { fprintf(stderr, "invalid snapshot\n"); return 1; }
	fclose(f);
	if (!received) { fprintf(stderr, "no complete snapshot\n"); return 1; }

	lang_set(getenv("DECK_LANG"));
	ui_home_layout(getenv("DECK_LAYOUT"));
	ui_create();
	ui_update(&S);
	/* fake spectrum, just to see how it looks */
	uint8_t v[48];
	for (int i = 0; i < 48; i++) v[i] = 210 - i * 3 - (i * 37 % 60);
	if (S.in_playback) ui_spectrum(v, 48);
	advance(600);
	if (getenv("BENCH")) { /* repeated full redraw, for perf */
		for (int k = 0; k < 400; k++) { ui_show_page(k % ui_num_pages()); lv_obj_invalidate(lv_screen_active()); lv_refr_now(NULL); }
		return 0;
	}
	char name[64];
	if (getenv("MONITOR")) {        /* more fake monitors, for the Screens page */
		const char *n[] = { "27E40", "LG UltraGear", "Dell U2723QE" };
		S.n_mon = 3; S.monitor_ok = 1;
		for (int i = 0; i < 3; i++) { snprintf(S.mon[i].id, sizeof S.mon[i].id, "display%d", i); snprintf(S.mon[i].name, sizeof S.mon[i].name, "%s", n[i]); S.mon[i].bright = 30 + 25 * i; }
		ui_update(&S);
	}
	for (int i = 0; i < ui_num_pages(); i++) {
		ui_show_page(i);
		snprintf(name, sizeof name, "%s%d-%s", pre, i, ui_name_page(i));
		save(name);
	}
	ui_options_in_bottom();
	snprintf(name, sizeof name, "%sx-options-bottom", pre);
	save(name);
	/* management window */
	char win[300];
	snprintf(win, sizeof win, "%s.win", file);
	if ((f = fopen(win, "rb"))) {
		ui_show_page(3);
		char k[80] = "", row[4096];
		while (fgets(row, sizeof row, f)) sscanf(row, "DF\t%79s", k);
		rewind(f);
		ui_window_open(k, "");
		while ((n = fread(b, 1, sizeof b, f)) > 0) proto_data(b, n);
		fclose(f);
		snprintf(name, sizeof name, "%sx-window", pre);
		save(name);
	}
	if (getenv("WIFI_DIR")) {   /* WiFi window from the /bin/wifi files copied from the box */
		ui_show_page(0); ui_wifi_open(); advance(400);
		snprintf(name, sizeof name, "%sx-wifi", pre); save(name);
		ui_wifi_command("wifi_new", getenv("WIFI_NEW") ? getenv("WIFI_NEW") : "", "1"); advance(400);
		snprintf(name, sizeof name, "%sx-wifi-password", pre); save(name);
		ui_window_close(); }
	/* Discord: call in progress and incoming (fake) */
	S.voice = 1; S.voice_since = time(NULL) - 754; S.voice_mute = 1;
	snprintf(S.voice_channel, sizeof S.voice_channel, "Generale"); snprintf(S.voice_place, sizeof S.voice_place, "Test server");
	static const char *P[] = { "Sam", "Àlice", "Bruno", "Carla", "Dario", "Elena", "Fabio" };
	S.n_pers = 7;
	for (int i = 0; i < 7; i++) { snprintf(S.pers[i].name, 48, "%s", P[i]); S.pers[i].speaks = i == 1; S.pers[i].mute = i == 0; }
	ui_window_close();
	ui_show_page(0);
	ui_update(&S);
	snprintf(name, sizeof name, "%sx-call", pre);
	save(name);
	snprintf(S.game, sizeof S.game, "GTA VI"); S.game_since = time(NULL) - 3000;     /* the call and the game together */
	ui_update(&S); advance(300);
	snprintf(name, sizeof name, "%sx-call-game", pre);
	save(name);
	ui_home_swipe(1); advance(400);                    /* the next page: the tiles the blocks covered */
	snprintf(name, sizeof name, "%sx-call-page2", pre);
	save(name);
	ui_home_swipe(-1); advance(400);
	S.game[0] = 0; ui_update(&S);
	snprintf(S.arr_id, sizeof S.arr_id, "123"); snprintf(S.arr_name, sizeof S.arr_name, "Àlice");
	ui_update(&S);
	snprintf(name, sizeof name, "%sx-in-incoming", pre);
	save(name);
	S.arr_id[0] = 0;
	if (getenv("DETAIL")) {      /* D... tab rows in a file (DET first): the detail page */
		S.arr_id[0] = 0; S.voice = 0; ui_update(&S); advance(300);
		FILE *fd = fopen(getenv("DETAIL"), "r");
		char r[1024], *c[10], k[64] = "";
		int first = 1;
		while (fd && fgets(r, sizeof r, fd)) {
			r[strcspn(r, "\n")] = 0;
			int n = 0;
			for (char *p = r; p && n < 10; ) { c[n++] = p; p = strchr(p, '\t'); if (p) *p++ = 0; }
			if (first) { snprintf(k, sizeof k, "%s", c[1]); ui_window_open(k, n > 2 ? c[2] : ""); first = 0; }
			ui_window_row(c, n);
		}
		if (fd) fclose(fd);
		char *f[] = { "DF", k };
		ui_window_row(f, 2);
		advance(400); snprintf(name, sizeof name, "%sx-detail", pre); save(name);
		ui_test_scroll(); advance(3500); snprintf(name, sizeof name, "%sx-detail2", pre); save(name);
	}
	if (getenv("GAME")) { S.title[0] = 0; S.in_playback = 0; S.voice = S.n_pers = 0; snprintf(S.game, sizeof S.game, "%s", getenv("GAME")); snprintf(S.game_perf, sizeof S.game_perf, "CPU 45%% 61 °C · GPU 80%% 67 °C · 60 fps"); S.game_since = time(NULL) - 4980; S.game_min = 5466;
		ui_show_page(0); ui_update(&S); snprintf(name, sizeof name, "%sx-game", pre); save(name);
		snprintf(S.title, sizeof S.title, "Test track"); snprintf(S.artist, sizeof S.artist, "Artist"); S.in_playback = 1; S.voice = 1; S.voice_since = time(NULL) - 300; S.n_pers = 3;
		ui_update(&S); snprintf(name, sizeof name, "%sx-game-music", pre); save(name); S.voice = S.n_pers = 0; }
	if (getenv("PIP")) { S.voice = S.n_pers = 0; snprintf(S.title, sizeof S.title, "%s", getenv("PIP")); snprintf(S.artist, sizeof S.artist, "Test channel"); S.album[0] = 0; snprintf(S.player, sizeof S.player, "Zen"); S.in_playback = 1;
		snprintf(S.pip, sizeof S.pip, "{x}");
		for (int p = 0; p < 2; p++) { ui_show_page(p); ui_update(&S); below = getenv("BELOW"); snprintf(name, sizeof name, "%sx-pip%d", pre, p); save(name); below = NULL; }
		ui_video_only(1); below = getenv("BELOW"); snprintf(name, sizeof name, "%sx-pip-only", pre); save(name); below = NULL; ui_video_only(0);
		S.pip[0] = 0; }
	if (S.n_players > 1) { ui_show_page(0); ui_update(&S); ui_test_players(1); advance(300); snprintf(name, sizeof name, "%sx-players", pre); save(name); ui_test_players(0); advance(300); }
	if (S.n_outputs > 1) { ui_show_page(0); ui_update(&S); ui_test_outputs(); advance(300); snprintf(name, sizeof name, "%sx-outputs", pre); save(name); ui_test_players(0); advance(300); }
	/* the PC goes off: reduced mode */
	S.connected = 0;
	ui_update(&S);
	ui_show_page(0);
	snprintf(name, sizeof name, "%sx-pc-off-home", pre);
	save(name);
	ui_show_page(3);
	snprintf(name, sizeof name, "%sx-pc-off-server", pre);
	save(name);
	return 0;
}
