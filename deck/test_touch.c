/* Touch test: every point of an element with an action must trigger that action.
 * Use: test-touch snapshot.bin */
#include "lvgl/lvgl.h"
#include "lvgl/src/misc/lv_event_private.h"
#include "model.h"
#include "proto.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint32_t buf[1024 * 60], t_ms;
static state_t S;
static int commands, errors, points, window;
static char last[160];
static lv_point_t finger;
static int down;

static uint32_t tick(void) { return t_ms; }
static void flush(lv_display_t *d, const lv_area_t *a, uint8_t *px) { (void)a; (void)px; lv_display_flush_ready(d); }
static void read_in(lv_indev_t *i, lv_indev_data_t *d) { (void)i; d->point = finger; d->state = down ? LV_INDEV_STATE_PRESSED : LV_INDEV_STATE_RELEASED; }
static int alarms;
void deck_wake(void) { alarms++; }
static void advance(int ms) { for (int i = 0; i < ms; i += 5) { t_ms += 5; lv_timer_handler(); } }

void deck_command(const char *a, const char *i, const char *v) { commands++; snprintf(last, sizeof last, "%s %s %s", a, i, v); }
void proto_snapshot(const state_t *n) { S = *n; }
void proto_key(const char *h) { (void)h; }
void proto_addresses(const char *l) { (void)l; }
void proto_challenge(const char *n) { (void)n; }

static int ha_action(lv_obj_t *o)
{
	if (lv_obj_has_flag(o, LV_OBJ_FLAG_SCROLLABLE)) return 1;   /* a scrolling area: the finger is for it */
	if (lv_obj_check_type(o, &lv_slider_class)) return 1;
	for (uint32_t i = 0; i < lv_obj_get_event_count(o); i++) {
		uint32_t f = lv_obj_get_event_dsc(o, i)->filter;
		if (f == LV_EVENT_CLICKED || f == LV_EVENT_SHORT_CLICKED || f == LV_EVENT_PRESSING) return 1;   /* PRESSING: the progress bar */
	}
	return 0;
}

/* 7x7 points for every element with an action: whoever receives the touch must have one */
static void visit(lv_obj_t *o, lv_obj_t *root, const char *where)
{
	if (lv_obj_has_flag(o, LV_OBJ_FLAG_HIDDEN)) return;
	if (ha_action(o) && !lv_obj_has_flag(o, LV_OBJ_FLAG_SCROLLABLE) && !lv_obj_check_type(o, &lv_slider_class) && lv_obj_get_width(o) < 1024) {   /* the veil behind a window is covered on purpose */
		lv_area_t a;
		lv_obj_get_coords(o, &a);
		lv_obj_t *lista = lv_obj_get_parent(o);          /* rows across the edge of a list are cut on purpose */
		while (lista && !lv_obj_has_flag(lista, LV_OBJ_FLAG_SCROLLABLE)) lista = lv_obj_get_parent(lista);
		lv_area_t la;
		if (lista) lv_obj_get_coords(lista, &la);
		int bad = 0;
		for (int y = 1; y < 8; y++) for (int x = 1; x < 8; x++) {
			lv_point_t p = { a.x1 + lv_area_get_width(&a) * x / 8, a.y1 + lv_area_get_height(&a) * y / 8 };
			if (p.y >= 588 || (lista && (p.y > la.y2 || p.y < la.y1))) continue;
			lv_obj_t *r = lv_indev_search_obj(root, &p);
			points++;
			if (!r || (!ha_action(r) && !(window && lv_obj_get_width(r) >= 900))) bad++;
		}
		if (bad) { errors++; printf("  %s: element at %d,%d (%dx%d): %d points out of 49 missed\n", where, (int)a.x1, (int)a.y1, (int)lv_area_get_width(&a), (int)lv_area_get_height(&a), bad); }
	}
	for (uint32_t i = 0; i < lv_obj_get_child_count(o); i++) visit(lv_obj_get_child(o, i), root, where);
}

static void expected(int ok, const char *what) { if (!ok) { errors++; printf("  FAILED: %s (last command: %s)\n", what, last); } }

int main(int argc, char **argv)
{
	lv_init();
	lv_tick_set_cb(tick);
	lv_display_t *d = lv_display_create(1024, 600);
	lv_display_set_buffers(d, buf, NULL, sizeof buf, LV_DISPLAY_RENDER_MODE_PARTIAL);
	lv_display_set_flush_cb(d, flush);
	lv_indev_t *in = lv_indev_create();
	lv_indev_set_type(in, LV_INDEV_TYPE_POINTER);
	lv_indev_set_read_cb(in, read_in);
	FILE *f = argc > 1 ? fopen(argv[1], "rb") : NULL;
	if (!f) { fprintf(stderr, "needs a snapshot (deckd/record.py)\n"); return 2; }
	static char b[1 << 16];
	for (size_t n; (n = fread(b, 1, sizeof b, f)) > 0;) if (proto_data(b, n) < 0) return 2;
	fclose(f);
	ui_home_layout(getenv("DECK_LAYOUT"));
	ui_create();
	ui_update(&S);
	advance(400);
	for (int i = 0; i < ui_num_pages(); i++) {
		ui_show_page(i);
		advance(400);
		visit(lv_screen_active(), lv_screen_active(), ui_name_page(i));
	}
	/* the progress bar of a player that can seek: dragging to the middle sends the middle of the track */
	state_t keep = S;
	snprintf(S.title, sizeof S.title, "Test"); S.seek = 1; S.duration = 200000; S.pos = 0; S.in_playback = 0; S.connected = 1;
	ui_show_page(1);
	ui_update(&S);
	advance(400);
	lv_obj_t *bar = NULL;
	for (int y = 300; y < 590 && !bar; y += 2) {
		finger = (lv_point_t){ 300, y };
		lv_obj_t *r = lv_indev_search_obj(lv_screen_active(), &finger);
		for (uint32_t i = 0; r && i < lv_obj_get_event_count(r); i++) if (lv_obj_get_event_dsc(r, i)->filter == LV_EVENT_PRESSING) bar = r;
	}
	expected(bar != NULL, "Audio has a progress bar to drag when the player can seek");
	if (bar) {
		lv_area_t a;
		lv_obj_get_coords(bar, &a);
		finger = (lv_point_t){ a.x1 + 4, (a.y1 + a.y2) / 2 };
		down = 1; advance(40);
		for (int i = 0; i < 20; i++) { finger.x = a.x1 + 4 + (lv_area_get_width(&a) / 2 - 4) * (i + 1) / 20; advance(16); }
		down = 0; advance(100);
		int ms = -1;
		sscanf(last, "media seek %d", &ms);
		expected(ms > 95000 && ms < 105000, "dragging the bar to the middle sends seek to the middle of the track");
	}
	S = keep; ui_show_page(0); ui_update(&S); advance(400);
	/* management window: every active button must respond, the content must not close it */
	char win[300];
	snprintf(win, sizeof win, "%s.win", argv[1]);
	if ((f = fopen(win, "rb"))) {
		ui_show_page(3);
		ui_window_open("guest:qemu:170", "test");
		for (size_t n; (n = fread(b, 1, sizeof b, f)) > 0;) proto_data(b, n);
		fclose(f);
		advance(400);
		window = 1;
		visit(lv_obj_get_child(lv_screen_active(), -1), lv_screen_active(), "Window");
		window = 0;
		/* dragging between one row and the next: it scrolls, and nothing lights up */
		lv_obj_t *body = NULL;
		for (int y = 300; y < 460; y += 40) {
			finger = (lv_point_t){ 690, y };
			lv_obj_t *t = lv_indev_search_obj(lv_screen_active(), &finger);
			if (!t || !lv_obj_has_flag(t, LV_OBJ_FLAG_SCROLLABLE)) expected(0, "the finger in the window reaches the scrolling area");
			body = t;
		}
		int o0 = lv_obj_get_style_bg_opa(lv_obj_get_parent(body), 0), c0 = lv_color_to_u32(lv_obj_get_style_bg_color(lv_obj_get_parent(body), 0));
		finger = (lv_point_t){ 690, 440 };
		down = 1; advance(40);
		expected(o0 == lv_obj_get_style_bg_opa(lv_obj_get_parent(body), 0) && c0 == (int)lv_color_to_u32(lv_obj_get_style_bg_color(lv_obj_get_parent(body), 0)), "the panel does not flash");
		for (int i = 0; i < 20; i++) { finger.y -= 8; advance(16); }
		down = 0; advance(400);
		expected(lv_obj_get_scroll_y(body) > 80, "dragging, the window scrolls");
		finger = (lv_point_t){ 200, 540 };          /* Start: asks to confirm because it uses a PCI card */
		commands = 0;
		down = 1; advance(60); down = 0; advance(60);
		expected(commands == 0, "Start with a warning asks to confirm before acting");
		finger = (lv_point_t){ 700, 380 };
		for (int y = 330; y < 480 && !commands; y += 10) { finger.y = y; down = 1; advance(60); down = 0; advance(60); }
		expected(strstr(last, "guest_start qemu:170") != NULL, "confirming sends guest_start");
		finger = (lv_point_t){ 700, 540 };          /* Restart, disabled: must do nothing */
		commands = 0;
		down = 1; advance(60); down = 0; advance(60);
		expected(commands == 0, "a disabled button does nothing");
		finger = (lv_point_t){ 968, 52 };
		down = 1; advance(60); down = 0; advance(60);
		expected(strstr(last, "window") != NULL, "the X closes the window");
	}
	/* game running without music: Close asks to confirm */
	{
		state_t v = S;
		S.title[0] = 0; S.in_playback = 0; snprintf(S.game, sizeof S.game, "Test"); snprintf(S.game_id, sizeof S.game_id, "42");
		ui_show_page(0); ui_update(&S); advance(400);
		visit(lv_screen_active(), lv_screen_active(), "Home in game");
		finger = (lv_point_t){ 846, 238 }; commands = 0; down = 1; advance(60); down = 0; advance(60);
		expected(commands == 1 && !strcmp(last, "game 42 open"), "Open leads to the game");
		finger.x = 954; commands = 0; down = 1; advance(60); down = 0; advance(60);
		expected(commands == 0, "Closing the game asks to confirm");
		finger = (lv_point_t){ 700, 380 };
		for (int y = 300; y < 480 && !commands; y += 10) { finger.y = y; down = 1; advance(60); down = 0; advance(60); }
		expected(!strcmp(last, "game 42 close"), "confirming closes the game");
		/* together with music: a card at the bottom, which moves if there is a call */
		for (int c = 0; c < 2; c++) {
			snprintf(S.title, sizeof S.title, "Track"); S.voice = c;
			ui_update(&S); advance(300);
			visit(lv_screen_active(), lv_screen_active(), c ? "Music, game and call" : "Music and game");
			finger = (lv_point_t){ (c ? 112 : 564) + 120, 540 }; commands = 0; down = 1; advance(60); down = 0; advance(60);
			expected(commands == 1 && !strcmp(last, "game 42 open"), c ? "game left of the call" : "game below the music");
		}
		S = v; ui_update(&S);
	}
	/* Home tiles: a long press chooses, and the tile does what it shows */
	{
		state_t v = S;
		snprintf(S.home[0], sizeof S.home[0], "lights");
		ui_show_page(0); ui_update(&S); advance(400);
		finger = (lv_point_t){ 210, 470 }; commands = 0; down = 1; advance(700); down = 0; advance(100);
		expected(commands == 0 && lv_obj_get_child_count(lv_layer_top()) > 0, "a long press opens the choice");
		visit(lv_layer_top(), lv_layer_top(), "tile choice");
		ui_update(&v); advance(200);
		S = v; snprintf(S.home[1], sizeof S.home[1], "app:%s", S.app[0].id); S.app[0].active = 0; ui_update(&S); advance(300);
		while (lv_obj_get_child_count(lv_layer_top())) { finger = (lv_point_t){ 20, 590 }; down = 1; advance(60); down = 0; advance(200); }
		finger = (lv_point_t){ 440, 470 }; commands = 0; down = 1; advance(60); down = 0; advance(60);
		expected(commands == 1 && !strncmp(last, "app_start", 9), "an app tile starts it");
		S = v; ui_update(&S); advance(100);
	}
	/* PiP: under the player, one tap = video and dock only, another = the controls again */
	{
		state_t v = S;
		int full, r[4];
		lv_obj_t *before = lv_screen_active();
		snprintf(S.pip, sizeof S.pip, "{x}"); ui_show_page(0); ui_update(&S); advance(400);
		visit(lv_screen_active(), lv_screen_active(), "Home with PiP");
		ui_video_close(); advance(50);
		expected(!strcmp(ui_video_chi(&full), "{x}") && !full, "the PiP shows in Home");
		ui_show_page(1); advance(300);
		expected(!strcmp(ui_video_chi(&full), "{x}") && !full, "and in Audio");
		visit(lv_screen_active(), lv_screen_active(), "Audio col PiP");
		ui_video_close(); advance(50);
		finger = (lv_point_t){ 166, 516 }; commands = 0; down = 1; advance(60); down = 0; advance(60);
		expected(commands == 1 && !strcmp(last, "pip  close"), "instead of shuffle, the button that removes the PiP");
		S.pip[0] = 0; S.pip_si = 1; ui_update(&S); advance(100); commands = 0; down = 1; advance(60); down = 0; advance(60);
		expected(commands == 1 && !strcmp(last, "pip  open"), "video without PiP: the same button opens it");
		snprintf(S.pip, sizeof S.pip, "{x}"); ui_update(&S);
		ui_show_page(3); advance(50);
		expected(!ui_video_chi(&full)[0], "not on the other pages");
		ui_show_page(0); advance(300);
		finger = (lv_point_t){ 300, 150 }; down = 1; advance(60); down = 0; advance(60);
		expected(ui_video_awake() && !full, "a tap outside the controls leaves only video and dock");
		finger = (lv_point_t){ 700, 516 }; commands = 0; down = 1; advance(60); down = 0; advance(60);
		expected(!ui_video_awake() && commands == 0 && lv_screen_active() == before, "another tap brings everything back, pressing nothing");
		ui_video_only(1); advance(50);
		finger = (lv_point_t){ 50, 100 }; down = 1; advance(60); down = 0; advance(60);
		expected(!ui_video_awake(), "the dock works there too");
		ui_show_page(0); advance(300);
		ui_video_slot(r);
		expected(r[2] == 938 && r[3] == 600, "and the video goes back under the player");
		alarms = 0;
		S = v; ui_update(&S);
	}
	/* call in progress and incoming */
	S.voice = 1; S.n_pers = 1; snprintf(S.pers[0].name, 48, "Test");
	ui_show_page(0); ui_update(&S); advance(400);
	visit(lv_screen_active(), lv_screen_active(), "Home in a call");
	finger = (lv_point_t){ 640, 540 };
	commands = 0; down = 1; advance(60); down = 0; advance(60);
	expected(commands == 1 && !strncmp(last, "voice mute", 10), "the microphone responds");
	snprintf(S.arr_id, sizeof S.arr_id, "77"); snprintf(S.arr_name, sizeof S.arr_name, "John");
	ui_update(&S); advance(400);
	expected(alarms == 1, "a call turns the screen on");
	visit(lv_layer_top(), lv_layer_top(), "Incoming");
	finger = (lv_point_t){ 650, 460 };
	commands = 0; down = 1; advance(60); down = 0; advance(60);
	expected(commands == 1 && !strcmp(last, "voice answer 77"), "Answer sends the right call");
	finger = (lv_point_t){ 640, 540 };
	ui_update(&S); advance(100); commands = 0; down = 1; advance(60); down = 0; advance(60);
	expected(commands == 1 && !strncmp(last, "voice mute", 10), "after answering the alert does not come back");
	S.arr_id[0] = 0; S.voice = 0; S.n_pers = 0; ui_update(&S);
	/* a real press that shakes by 12 px, and a list that changes under the finger */
	int k = -1;
	for (int i = 0; i < S.n_app; i++) if (!S.app[i].active) { k = i; break; }
	if (k >= 0 && k < 12) {
		ui_show_page(5);
		advance(400);
		finger = (lv_point_t){ 112 + (k % 4) * 228 + 107, 80 + (k / 4) * 170 + 70 };
		commands = 0;
		down = 1; advance(40); finger.y += 12; advance(40); down = 0; advance(60);
		expected(commands == 1 && strstr(last, S.app[k].id), "a shaking tap opens the app");
		commands = 0;
		finger.y -= 12;
		down = 1; advance(40);
		S.app[(k + 1) % S.n_app].active ^= 1; ui_update(&S);
		advance(40); down = 0; advance(60);
		expected(commands == 1 && strstr(last, S.app[k].id), "the tap stays valid if the list updates");
	}
	/* Home in pages: swiping on the tiles changes page (in a row up, in the grid to the left) and does not touch the tile */
	ui_show_page(0);
	S.n_home = 20;
	for (int i = 0; i < 20; i++) snprintf(S.home[i], sizeof S.home[0], "ai");
	S.title[0] = 0; S.in_playback = 0; S.game[0] = 0; S.voice = 0; S.arr_id[0] = 0;
	ui_update(&S); advance(300);
	const char *cd = getenv("DECK_LAYOUT");
	int grid = cd && strcmp(cd, "row");
	finger = grid ? (lv_point_t){ 760, 150 } : (lv_point_t){ 210, 470 };
	int p0 = ui_home_page();
	commands = 0;
	down = 1; advance(40);
	for (int k = 0; k < 10; k++) { if (grid) finger.x -= 8; else finger.y -= 8; advance(30); }
	down = 0; advance(400);
	printf("  Home %s: page %d -> %d, commands %d (%s)\n", cd ? cd : "row", p0, ui_home_page(), commands, last);
	expected(ui_home_page() == p0 + 1, "swiping on the tiles changes page");
	printf("%s: %d points tried, %d errors\n", errors ? "BAD" : "BENE", points, errors);
	return errors != 0;
}
