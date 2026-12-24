/* Home and Audio pages: what is playing. The art starts at the edge, under the dock, and fades out to the right, as a background; the layout
 * is a car screen's: title, progress, and below the controls as big plain symbols, no bubbles. */
#include <time.h>
#define MARGIN (PAGE_X + 12)
/* Home tiles: four between PAG_X and RIGHT, or two double cards */
#define TILE_W 212
#define TILE_P (TILE_W + 16)
#define RIGHT 1000
#define BARS 48
/* the PiP under the player, in place of the cover: whole 16:9, from the dock to the edge (video layer, page_video.c) */
#define PIP_X (DOCK_X + DOCK_W + 6)
#define PIP_W (1024 - PIP_X)
#define PIP_H (PIP_W * 9 / 16)
#define PIP_Y ((600 - PIP_H) / 2)

typedef struct {
	int h, tall, line;         /* height of the panel and of the spectrum; y of the progress row */
	int right;                 /* right edge: 1000, or half the screen in Home as a grid */
	int corner;                 /* Home as a grid: the idle clock goes in the center or at the bottom */
	lv_obj_t *pan, *art[2], *vis, *black, *zone, *tlogo, *perf;
	int su;                     /* which of the two arts is in front */
	char key[24];
	lv_obj_t *source, *ttl, *artist, *past, *remaining, *now, *data;
	lv_obj_t *commands, *mixed, *via_pip, *prev, *play, *succ, *repeat;
	lv_obj_t *vol, *vol_l, *mute, *output, *output_l, *bar_vol;
	lv_obj_t *seekbar;          /* over the progress line: drag to jump (only where the player allows it) */
} hero_t;
static hero_t EC, EA;
static float spectrum[BARS];        /* 0..1, chases meta[] at every frame */
static float meta[BARS];
static uint32_t pos_tick;           /* when S.pos arrived */
static int towards = 1;               /* which side the next art comes in from */
static lv_obj_t *home_tile[8], *home_p;
static int n_tile(void) { return home_g ? 2 * home_g : 4; }

/* where tile i (0-5) sits in the chosen layout */
static void pos_tile(int i, int *x, int *y, int *w, int *h)
{
	if (!home_g) { *x = PAGE_X + i * TILE_P; *y = 362; *w = TILE_W; *h = 226; return; }
	int rows = home_g;
	*w = G_T;
	*h = (G_H - 16 * (rows - 1)) / rows;
	*x = G_X + (i % 2) * (G_T + 16);
	*y = G_Y + (i / 2) * (*h + 16);
}

/* two neighboring tiles (0-1, 2-3, 4-5): the call and the game take their place */
static void pos_pair(int j, int *x, int *y, int *w, int *h)
{
	int x2, y2, w2, h2;
	pos_tile(2 * j, x, y, w, h);
	pos_tile(2 * j + 1, &x2, &y2, &w2, &h2);
	*w = x2 + w2 - *x;
}

static int win_open(void);        /* page_window.c */
static int in_delay(lv_obj_t *s) { return lv_obj_has_state(s, LV_STATE_PRESSED); }

static int seek_drag = -1;            /* while the finger drags the progress bar: the position it points at */
static int position(void)
{
	if (seek_drag >= 0 && S.duration) return seek_drag;
	if (!S.connected || !S.title[0] || S.pos < 0 || !S.duration) return -1;
	int p = S.pos + (S.in_playback ? (int)lv_tick_elaps(pos_tick) : 0);
	return p > S.duration ? S.duration : p;
}

static void su_zone_hero(lv_event_t *e);    /* further down: Audio, or the game panel */
static void su_seek(lv_event_t *e);         /* further down: dragging the progress bar */
/* ---- controls */
static void su_media(lv_event_t *e)
{
	const char *c = lv_event_get_user_data(e);
	if (!strcmp(c, "previous")) towards = -1;
	if (!strcmp(c, "next")) towards = 1;
	if (!strcmp(c, "play_pause")) { if (S.pos >= 0) S.pos = position(); pos_tick = lv_tick_get(); S.in_playback = !S.in_playback; }
	deck_command("media", c, "1");
	ui_update(&S);
}
static void su_mute(lv_event_t *e) { (void)e; S.mute = !S.mute; deck_command("mute", "", "toggle"); ui_update(&S); }

/* - and +: five points at a time */
static void su_step_vol(lv_event_t *e)
{
	int v = LV_MAX(0, LV_MIN(100, S.volume + (int)(intptr_t)lv_event_get_user_data(e)));
	char t[8];
	S.volume = v;
	snprintf(t, sizeof t, "%d", v);
	deck_command("volume", "", t);
	for (int i = 0; i < 2; i++) {
		hero_t *E = i ? &EA : &EC;
		if (E->vol) { lv_slider_set_value(E->vol, v, LV_ANIM_OFF); lv_label_set_text_fmt(E->vol_l, "%d%%", v); }
	}
}

static void su_volume(lv_event_t *e)
{
	lv_obj_t *s = lv_event_get_target(e);
	int v = (int)lv_slider_get_value(s);
	lv_label_set_text_fmt(s == EC.vol ? EC.vol_l : EA.vol_l, "%d%%", v);
	S.volume = v;
	static uint32_t last;
	/* the volume follows the finger, no more than 8 times a second */
	if (lv_event_get_code(e) == LV_EVENT_RELEASED || lv_tick_elaps(last) > 120) {
		char t[8];
		last = lv_tick_get();
		snprintf(t, sizeof t, "%d", v);
		deck_command("volume", "", t);
	}
}

/* ---- outputs, behind a button */
static const char *icon_output(const char *kind)
{
	if (!strcmp(kind, "airplay")) return ICO_AIRPLAY;
	if (!strcmp(kind, "group")) return ICO_SPEAKER_GROUP;
	if (!strcmp(kind, "tv")) return ICO_TV;
	return ICO_SPEAKER;
}

static void su_output(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	if (i < 0 || i >= S.n_outputs) return;
	deck_command("output", S.outputs[i].id, "1");
	for (int k = 0; k < S.n_outputs; k++) S.outputs[k].active = (k == i);
	snprintf(S.output, sizeof S.output, "%s", S.outputs[i].name);
	close_modal(NULL);
	ui_update(&S);
}

static void open_outputs(lv_event_t *e)
{
	(void)e;
	lv_obj_t *c = open_modal("Audio output", NULL, 520);
	lv_obj_t *l = base(c);
	lv_obj_set_size(l, 464, S.n_outputs > 6 ? 6 * 64 : S.n_outputs * 64);
	lv_obj_set_flex_flow(l, LV_FLEX_FLOW_COLUMN);
	lv_obj_set_style_pad_row(l, 8, 0);
	scrolling(l);
	for (int i = 0; i < S.n_outputs; i++) {
		output_t *u = &S.outputs[i];
		lv_obj_t *r = base(l);
		lv_obj_set_size(r, 464, 56);
		lv_obj_set_style_radius(r, 16, 0);
		if (u->active) lv_obj_add_style(r, &st_acc_tint, 0);
		else { lv_obj_set_style_bg_color(r, C(0xFFFFFF), 0); lv_obj_set_style_bg_opa(r, 14, 0); }
		lv_obj_add_flag(r, LV_OBJ_FLAG_CLICKABLE);
		lv_obj_add_event_cb(r, su_output, LV_EVENT_CLICKED, (void *)(intptr_t)i);
		lv_obj_t *ic = label(r, &i_28, u->active ? acc : C_TXT2, icon_output(u->kind));
		lv_obj_align(ic, LV_ALIGN_LEFT_MID, 16, 0);
		lv_obj_t *n = row1(r, &f_s20, C_TXT, 380);
		lv_label_set_text(n, u->name);
		lv_obj_align(n, LV_ALIGN_LEFT_MID, 62, 0);
	}
	pressable(modal);
}

/* ---- which player: tapping the source, if more than one plays (AirPlay on the other computers too) */
static void su_player(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	if (i < 0 || i >= S.n_players) return;
	deck_command("player", S.players[i].k, "1");
	for (int k = 0; k < S.n_players; k++) S.players[k].chosen = (k == i);
	close_modal(NULL);
}

static void open_players(lv_event_t *e)
{
	(void)e;
	if (S.n_players < 2) return;
	lv_obj_t *c = open_modal("Now playing", NULL, 560);
	lv_obj_t *l = base(c);
	lv_obj_set_size(l, 504, S.n_players > 5 ? 5 * 76 : S.n_players * 76);
	lv_obj_set_flex_flow(l, LV_FLEX_FLOW_COLUMN);
	lv_obj_set_style_pad_row(l, 8, 0);
	scrolling(l);
	for (int i = 0; i < S.n_players; i++) {
		player_t *x = &S.players[i];
		lv_obj_t *r = base(l);
		lv_obj_set_size(r, 504, 68);
		lv_obj_set_style_radius(r, 16, 0);
		if (x->chosen) lv_obj_add_style(r, &st_acc_tint, 0);
		else { lv_obj_set_style_bg_color(r, C(0xFFFFFF), 0); lv_obj_set_style_bg_opa(r, 14, 0); }
		lv_obj_add_flag(r, LV_OBJ_FLAG_CLICKABLE);
		lv_obj_add_event_cb(r, su_player, LV_EVENT_CLICKED, (void *)(intptr_t)i);
		int ap = !strncmp(x->name, "AirPlay", 7);
		lv_obj_t *ic = label(r, &i_28, x->chosen ? acc : C_TXT2, ap ? ICO_AIRPLAY : x->plays ? ICO_MUSIC_NOTE : ICO_PAUSE);
		lv_obj_align(ic, LV_ALIGN_LEFT_MID, 16, 0);
		lv_obj_t *n = row1(r, &f_s20, C_TXT, 420);
		lv_label_set_text(n, x->title[0] ? x->title : x->name);
		lv_obj_align(n, LV_ALIGN_TOP_LEFT, 62, 10);
		n = row1(r, &f_r14, C_TXT2, 420);
		if (x->artist[0]) text_fmt(n, x->plays ? "%s · %s" : "%s · %s · paused", x->name, x->artist);
		else text_fmt(n, x->plays ? "%s" : "%s · paused", x->name);
		lv_obj_align(n, LV_ALIGN_TOP_LEFT, 62, 38);
	}
	pressable(modal);
}

void ui_test_players(int open_it) { if (open_it) open_players(NULL); else close_modal(NULL); }
void ui_test_outputs(void) { open_outputs(NULL); }

/* ---- drawing: spectrum and progress, all in one object that does not touch the layout */
#define LINE 6
static void draw_vis(lv_event_t *e)
{
	hero_t *E = lv_event_get_user_data(e);
	lv_layer_t *layer = lv_event_get_layer(e);
	lv_area_t c;
	lv_obj_get_coords(E->vis, &c);
	int w = lv_area_get_width(&c), bottom = c.y2 - LINE - 6;
	lv_draw_rect_dsc_t d;
	lv_draw_rect_dsc_init(&d);
	if (!S.connected || !(S.title[0] || S.in_playback)) return;
	d.bg_color = lv_color_mix(C(acc), C(0xFFFFFF), 150);
	d.radius = 3;
	for (int i = S.pip[0] ? BARS : 0; i < BARS; i++) {      /* with the PiP no spectrum: every redraw over the video costs */
		int bh = (int)(spectrum[i] * E->tall + 0.5f);
		if (bh < 2) continue;
		int x = c.x1 + i * w / BARS;
		d.bg_opa = 36 + (int)(spectrum[i] * 70);
		lv_area_t r = { x + 1, bottom - bh, x + w / BARS - 3, bottom };
		lv_draw_rect(layer, &d, &r);
	}
	int p = position();
	d.radius = LINE / 2;
	d.bg_color = C(0xFFFFFF);
	d.bg_opa = 60;
	lv_area_t r = { c.x1, c.y2 - LINE + 1, c.x2, c.y2 };
	lv_draw_rect(layer, &d, &r);
	if (p < 0) return;
	d.bg_opa = 235;
	r.x2 = c.x1 + LV_MAX(LINE, (int)((int64_t)w * p / S.duration));
	lv_draw_rect(layer, &d, &r);
}

static hero_t *visible(void) { return page == P_HOME ? &EC : page == P_AUDIO ? &EA : NULL; }

static void row_vis(hero_t *E, int since, int a)   /* redraws only the rows from..to counted from the bottom */
{
	lv_area_t c;
	lv_obj_get_coords(E->vis, &c);
	lv_area_t r = { c.x1, c.y2 - a, c.x2, c.y2 - since };
	lv_obj_invalidate_area(E->vis, &r);
}

void ui_spectrum(const uint8_t *v, int n)
{
	for (int i = 0; i < BARS; i++) meta[i] = i < n ? v[i] / 255.0f : 0;
}

/* deckd sends 30 readings a second: in between the bars chase them, quick going up and gentle coming down */
static void animate_spectrum(lv_timer_t *t)
{
	(void)t;
	hero_t *E = visible();
	float before = 0, after = 0;
	for (int i = 0; i < BARS; i++) {
		before = LV_MAX(before, spectrum[i]);
		float d = meta[i] - spectrum[i];
		spectrum[i] += d * (d > 0 ? 0.55f : 0.22f);
		if (spectrum[i] < 0.004f) spectrum[i] = 0;
		after = LV_MAX(after, spectrum[i]);
	}
	if (E && !modal && !win_open() && !S.pip[0] && before + after > 0) row_vis(E, LINE + 4, LINE + 8 + (int)(LV_MAX(before, after) * E->tall));
}

static void elapsed(lv_obj_t *l, int ms, const char *pre)
{
	int s = ms / 1000;
	if (s >= 3600) text_fmt(l, "%s%d:%02d:%02d", pre, s / 3600, s / 60 % 60, s % 60);
	else text_fmt(l, "%s%d:%02d", pre, s / 60, s % 60);
}

static void duration_voice(void);      /* page_voice.c */
static void advance_time(lv_timer_t *t)
{
	(void)t;
	duration_voice();
	hero_t *E = visible();
	if (!E) return;
	int p = position();
	show(E->past, p >= 0);
	show(E->remaining, p >= 0);
	if (p < 0) return;
	elapsed(E->past, p, "");
	elapsed(E->remaining, S.duration - p, "-");
	static int said;                     /* with the video below every redraw steals its time: one a second is enough */
	if (S.in_playback && !(S.pip[0] && p / 1000 == said)) row_vis(E, 0, LINE);
	said = p / 1000;
}

/* ---- dragging the progress bar: the time follows the finger, the jump is sent on release */
static void su_seek(lv_event_t *e)
{
	hero_t *E = lv_event_get_user_data(e);
	lv_event_code_t code = lv_event_get_code(e);
	if (code == LV_EVENT_PRESS_LOST) { seek_drag = -1; row_vis(E, 0, LINE); return; }
	lv_point_t pt;
	lv_indev_get_point(lv_indev_active(), &pt);
	lv_area_t c;
	lv_obj_get_coords(E->seekbar, &c);
	int x = LV_CLAMP(0, pt.x - c.x1, lv_area_get_width(&c));
	int ms = (int)((int64_t)S.duration * x / LV_MAX(1, lv_area_get_width(&c)));
	if (code == LV_EVENT_RELEASED) {
		char v[16];
		snprintf(v, sizeof v, "%d", ms);
		deck_command("media", "seek", v);
		S.pos = ms;                          /* the bar stays where the finger left it until deckd confirms */
		pos_tick = lv_tick_get();
		seek_drag = -1;
	} else seek_drag = ms;
	elapsed(E->past, ms, "");
	elapsed(E->remaining, S.duration - ms, "-");
	row_vis(E, 0, LINE);
}

/* ---- the art slides out on one side while the new one comes in from the other */
static void anim_art(void *o, int32_t v)
{
	lv_obj_set_style_translate_x(o, v, 0);
	lv_obj_set_style_image_opa(o, 255 - LV_ABS(v) * 255 / 90, 0);
}
static void end_art(lv_anim_t *a) { lv_obj_add_flag(a->var, LV_OBJ_FLAG_HIDDEN); }

static void scroll(lv_obj_t *o, int since, int a, int via)
{
	lv_anim_t n;
	lv_anim_delete(o, anim_art);
	lv_anim_init(&n);
	lv_anim_set_var(&n, o);
	lv_anim_set_values(&n, since, a);
	lv_anim_set_duration(&n, 260);
	lv_anim_set_path_cb(&n, via ? lv_anim_path_ease_in : lv_anim_path_ease_out);
	lv_anim_set_exec_cb(&n, anim_art);
	if (via) lv_anim_set_completed_cb(&n, end_art);
	lv_anim_start(&n);
}

static void put_art(hero_t *E, const char *k)
{
	if (!strcmp(E->key, k)) return;
	const lv_image_dsc_t *d = deck_image(k);
	if (k[0] && !d) return;                   /* incoming: retry at the next update */
	int had = E->key[0] != 0;
	snprintf(E->key, sizeof E->key, "%s", k);
	if (had) scroll(E->art[E->su], 0, -90 * towards, 1);
	if (!d) return;
	E->su ^= 1;
	lv_obj_t *n = E->art[E->su];
	lv_image_set_src(n, d);
	lv_obj_set_x(n, d->header.w < 1024 ? 84 : 0);   /* the cover right after the dock (images.ART_X); games and videos full screen */
	anim_art(n, 90 * towards);
	show(n, 1);
	scroll(n, 90 * towards, 0, 0);
	towards = 1;
}

void ui_image_removed(const void *d)
{
	lv_obj_t *o[] = { EC.art[0], EC.art[1], EA.art[0], EA.art[1], background[0], background[1], EC.tlogo, EA.tlogo };
	for (int i = 0; i < 8; i++) {
		if (!o[i] || lv_image_get_src(o[i]) != d) continue;
		lv_anim_delete(o[i], NULL);
		lv_obj_add_flag(o[i], LV_OBJ_FLAG_HIDDEN);
		lv_image_set_src(o[i], NULL);
	}
}

/* ---- building */
/* a control: just the symbol, with a wide touch area; when pressed, a faint halo */
static lv_obj_t *sign(lv_obj_t *p, int w, int h, const lv_font_t *f, const char *ico, const char *what)
{
	lv_obj_t *o = base(p);
	lv_obj_set_size(o, w, h);
	lv_obj_set_style_radius(o, h / 2, 0);
	lv_obj_set_style_bg_color(o, C(0xFFFFFF), 0);
	lv_obj_set_style_bg_opa(o, 34, LV_STATE_PRESSED);
	lv_obj_add_flag(o, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_USER_1);
	lv_obj_t *l = label(o, f, C_TXT, ico);
	lv_obj_set_style_text_opa(l, 90, LV_STATE_DISABLED);
	lv_obj_center(l);
	if (what) lv_obj_add_event_cb(o, su_media, LV_EVENT_CLICKED, (void *)what);
	return o;
}

static void su_via_pip(lv_event_t *e) { (void)e; deck_command("pip", "", S.pip[0] ? "close" : "open"); }
static int vid_fade;
static void su_pip(lv_event_t *e)
{
	hero_t *E = lv_event_get_user_data(e);
	lv_point_t p;
	lv_area_t t;
	lv_indev_get_point(lv_indev_active(), &p);
	lv_obj_get_coords(E->ttl, &t);
	if (E == &EC && p.y >= t.y1 - 12) { su_zone_hero(e); return; }    /* on the title: the full player, with the PiP too */
	ui_video_only(1);
	vid_fade = -1;
}

static void create_hero(hero_t *E, lv_obj_t *p, int h, int tall, int line, int right, int complete)
{
	int big = h > 400, w = right - MARGIN, narrow = w < 600;
	E->right = right;
	E->h = h;
	E->tall = tall;
	E->line = line;
	E->pan = base(p);
	lv_obj_set_size(E->pan, 1024, 600);   /* in Home too: the art continues behind the tiles */
	E->black = base(E->pan);               /* under the black there is the video: where the interface is black it becomes transparent */
	lv_obj_set_size(E->black, 1024, 600);
	lv_obj_set_style_bg_color(E->black, C(0), 0);
	lv_obj_set_style_bg_opa(E->black, LV_OPA_COVER, 0);
	lv_obj_add_flag(E->black, LV_OBJ_FLAG_HIDDEN);
	for (int i = 0; i < 2; i++) {
		E->art[i] = lv_image_create(E->pan);
		lv_obj_set_pos(E->art[i], 0, 0);   /* under the dock too, which is glass */
		lv_obj_add_flag(E->art[i], LV_OBJ_FLAG_HIDDEN);
	}
	E->zone = base(E->pan);               /* a tap on the video clears everything except the dock */
	lv_obj_set_size(E->zone, 1024 - MARGIN, line - 16);
	lv_obj_set_pos(E->zone, MARGIN, 0);
	lv_obj_add_flag(E->zone, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_USER_1 | LV_OBJ_FLAG_HIDDEN);
	lv_obj_add_event_cb(E->zone, su_pip, LV_EVENT_CLICKED, E);
	E->vis = base(E->pan);
	lv_obj_set_size(E->vis, w, tall + LINE + 8);
	lv_obj_set_pos(E->vis, MARGIN, line + LINE - (tall + LINE + 8));
	lv_obj_add_event_cb(E->vis, draw_vis, LV_EVENT_DRAW_MAIN, E);
	E->seekbar = base(E->pan);            /* a 44 px strip centred on the line: easy to hit, invisible */
	lv_obj_set_size(E->seekbar, w, 44);
	lv_obj_set_pos(E->seekbar, MARGIN, line - 22);
	lv_obj_add_flag(E->seekbar, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_HIDDEN);
	lv_obj_remove_flag(E->seekbar, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_GESTURE_BUBBLE);
	for (int k = 0; k < 4; k++)
		lv_obj_add_event_cb(E->seekbar, su_seek, (lv_event_code_t[]){ LV_EVENT_PRESSED, LV_EVENT_PRESSING, LV_EVENT_RELEASED, LV_EVENT_PRESS_LOST }[k], E);

	/* at the top: where it comes from, volume and output */
	int su_right = home_g && !complete ? 1000 : right;    /* in the grid the bar runs over the tiles, it does not shrink */
	if (su_right != right) narrow = 0;
	int wide_su = complete ? (narrow ? 490 : 600) : (narrow ? 420 : 560);   /* - and + always; when full also "minimize" */
	E->source = row1(E->pan, &f_s16, 0xD3DBE8, LV_MIN(320, su_right - MARGIN - wide_su - 16));   /* on the volume row */
	lv_obj_set_pos(E->source, MARGIN, 34);
	lv_obj_add_flag(E->source, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_set_ext_click_area(E->source, 14);
	lv_obj_add_event_cb(E->source, open_players, LV_EVENT_CLICKED, NULL);
	lv_obj_t *su = base(E->pan);
	lv_obj_set_size(su, wide_su, 56);
	lv_obj_align(su, LV_ALIGN_TOP_LEFT, su_right - wide_su, 16);
	lv_obj_set_flex_flow(su, LV_FLEX_FLOW_ROW);
	lv_obj_set_flex_align(su, LV_FLEX_ALIGN_END, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
	lv_obj_set_style_pad_column(su, 12, 0);
	E->bar_vol = su;
	lv_obj_t *m = sign(su, 52, 52, &i_28, ICO_VOLUME_UP, NULL);
	lv_obj_add_event_cb(m, su_mute, LV_EVENT_CLICKED, NULL);
	E->mute = lv_obj_get_child(m, 0);
	{ lv_obj_t *b = sign(su, 48, 52, &i_28, ICO_REMOVE, NULL); lv_obj_add_event_cb(b, su_step_vol, LV_EVENT_CLICKED, (void *)(intptr_t)-5); }
	E->vol = lv_slider_create(su);
	lv_obj_set_size(E->vol, narrow ? (complete ? 120 : 110) : 220, 10);
	style_cursor(E->vol);
	lv_obj_set_style_bg_color(E->vol, C(0xFFFFFF), LV_PART_INDICATOR);
	lv_obj_add_event_cb(E->vol, su_volume, LV_EVENT_VALUE_CHANGED, NULL);
	lv_obj_add_event_cb(E->vol, su_volume, LV_EVENT_RELEASED, NULL);
	lv_obj_set_ext_click_area(E->vol, 22);
	{ lv_obj_t *b = sign(su, 48, 52, &i_28, ICO_ADD, NULL); lv_obj_add_event_cb(b, su_step_vol, LV_EVENT_CLICKED, (void *)(intptr_t)5); }
	E->vol_l = label(su, &f_s16, 0xD3DBE8, "");
	lv_obj_set_width(E->vol_l, 50);
	lv_obj_set_style_text_align(E->vol_l, LV_TEXT_ALIGN_RIGHT, 0);
	E->output = sign(su, 56, 52, &i_28, ICO_SPEAKER, NULL);
	lv_obj_add_event_cb(E->output, open_outputs, LV_EVENT_CLICKED, NULL);
	E->output_l = lv_obj_get_child(E->output, 0);
	if (complete) {          /* the full player (no longer in the dock): back to Home from here or from the dock */
		lv_obj_t *r = sign(su, 56, 52, &i_28, ICO_CLOSE_FULLSCREEN, NULL);
		lv_obj_add_event_cb(r, su_nav, LV_EVENT_CLICKED, (void *)(intptr_t)P_HOME);
	}

	/* behind title and artist the image darkens towards the bottom: readable on light covers too */
	lv_obj_t *om = base(E->pan);
	lv_obj_set_size(om, 1024, 600 - (line - 180));   /* down to the bottom: no edge above the tiles */
	lv_obj_set_pos(om, 0, line - 180);
	lv_obj_set_style_bg_color(om, C(0), 0);
	lv_obj_set_style_bg_opa(om, LV_OPA_COVER, 0);
	lv_obj_set_style_bg_main_opa(om, 0, 0);
	lv_obj_set_style_bg_grad_color(om, C(0), 0);
	lv_obj_set_style_bg_grad_opa(om, 190, 0);
	lv_obj_set_style_bg_grad_dir(om, LV_GRAD_DIR_VER, 0);
	/* title and artist sit on the progress row */
	lv_obj_t *col = base(E->pan);
	lv_obj_set_size(col, w, line - 74 - 14);
	lv_obj_set_pos(col, MARGIN, 74);
	lv_obj_set_flex_flow(col, LV_FLEX_FLOW_COLUMN);
	lv_obj_set_flex_align(col, LV_FLEX_ALIGN_END, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_START);
	lv_obj_set_style_pad_row(col, 2, 0);
	E->tlogo = lv_image_create(col);          /* the game's logo, instead of the title: it arrives already at the right size */
	lv_obj_add_flag(E->tlogo, LV_OBJ_FLAG_HIDDEN);
	E->ttl = label(col, &f_b40, C_TXT, "");
	lv_obj_set_width(E->ttl, w);
	lv_label_set_long_mode(E->ttl, LV_LABEL_LONG_DOT);
	E->artist = row1(col, big ? &f_s26 : &f_r20, 0xD3DBE8, w);
	E->perf = row1(col, &f_r16, 0xD3DBE8, w);       /* with the game: the performance, below the time */
	lv_obj_add_flag(E->perf, LV_OBJ_FLAG_HIDDEN);
	E->past = label(E->pan, &f_s16, 0xD3DBE8, "");
	lv_obj_set_pos(E->past, MARGIN, line + 14);
	E->remaining = label(E->pan, &f_s16, 0xD3DBE8, "");
	lv_obj_align(E->remaining, LV_ALIGN_TOP_RIGHT, right - 1024, line + 14);

	/* when silent: the time. In Home as a grid Settings choose the position (S.clock): see place_clock() */
	E->corner = big && !complete;
	E->now = label(E->pan, E->corner ? &f_b96 : &f_b72, C_TXT, "");
	E->data = label(E->pan, E->corner ? &f_s26 : &f_r20, C_TXT2, "");
	if (E->corner) {
		lv_obj_set_width(E->now, w);
		lv_obj_set_width(E->data, w);
	} else {
		lv_obj_set_pos(E->now, MARGIN, big ? 210 : 110);
		lv_obj_set_pos(E->data, MARGIN + 4, big ? 298 : 198);
	}

	/* in Home only play/pause, next to the title; the rest of the panel leads to the Audio page */
	if (!complete) {
		E->commands = sign(E->pan, 112, 96, &i_66, ICO_PLAY_ARROW, "play_pause");
		lv_obj_set_pos(E->commands, right - 100, line - 112);
		E->play = lv_obj_get_child(E->commands, 0);
		lv_obj_set_width(col, w - 130);
		lv_obj_set_width(E->ttl, w - 130);
		lv_obj_set_width(E->artist, w - 130);
		lv_obj_t *z = base(E->pan);
		lv_obj_set_size(z, 1024 - MARGIN, h);
		lv_obj_set_pos(z, MARGIN, 0);
		lv_obj_add_flag(z, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_USER_1);
		lv_obj_add_event_cb(z, su_zone_hero, LV_EVENT_CLICKED, NULL);
		lv_obj_move_to_index(z, 3);      /* behind the controls, and the PiP area */
		return;
	}
	/* in Audio: the controls below the row, centered; shuffle and repeat at the sides */
	int high = narrow ? 88 : 100, wide = narrow ? 92 : 118, step = wide + (narrow ? 6 : 8), side = narrow ? 60 : 84;
	const lv_font_t *fp = narrow ? &i_56 : &i_66, *fg = narrow ? &i_66 : &i_88;
	E->commands = base(E->pan);
	lv_obj_set_size(E->commands, w, high);
	lv_obj_set_pos(E->commands, MARGIN, line + 26);
	E->mixed = sign(E->commands, side, 64, &i_28, ICO_SHUFFLE, "mixed");
	E->via_pip = sign(E->commands, side, 64, &i_28, ICO_PIP_EXIT, NULL);
	lv_obj_add_event_cb(E->via_pip, su_via_pip, LV_EVENT_CLICKED, NULL);
	lv_obj_align(E->via_pip, LV_ALIGN_LEFT_MID, 0, 0);
	E->prev = sign(E->commands, wide, high, fp, ICO_SKIP_PREVIOUS, "previous");
	lv_obj_t *b = sign(E->commands, wide, high, fg, ICO_PLAY_ARROW, "play_pause");
	E->play = lv_obj_get_child(b, 0);
	E->succ = sign(E->commands, wide, high, fp, ICO_SKIP_NEXT, "next");
	E->repeat = sign(E->commands, side, 64, &i_28, ICO_REPEAT, "repeat");
	lv_obj_align(E->mixed, LV_ALIGN_LEFT_MID, 0, 0);
	lv_obj_align(E->prev, LV_ALIGN_CENTER, -step, 0);
	lv_obj_center(b);
	lv_obj_align(E->succ, LV_ALIGN_CENTER, step, 0);
	lv_obj_align(E->repeat, LV_ALIGN_RIGHT_MID, 0, 0);
}

static void create_audio(lv_obj_t *p) { create_hero(&EA, p, 600, 220, 440, RIGHT, 1); }

static lv_obj_t *game_box;          /* open and close the game, in Home */

static void su_game(lv_event_t *e)
{
	char t[128];
	if (!strcmp(lv_event_get_user_data(e), "open")) { deck_command("game", S.game_id, "open"); return; }
	snprintf(t, sizeof t, T("Close %s?"), S.game);
	confirm(t, "Unsaved data will be lost.", "game", S.game_id, "close", C_KO, "Close");
}

static void su_tile(lv_event_t *e);         /* page_tiles.c */
static void fill_tiles(int pc);

/* ---- pages of tiles: in a row they scroll up, in the grid right to left. After the last full one there is an empty one */
static int home_off;                    /* first slot shown */
static lv_obj_t *home_points;
/* the game and the call in the grid: two rows each (from 2x3 up), at the top of the first page only; the tiles they
 * cover move on to the next pages, so a swipe reaches them. In the row layout they cover a pair, as before */
static int home_bg, home_bv;            /* game block, call block present (arrange_home) */
static int blk_rows(void) { return home_g >= 3 ? 2 : 1; }
static int home_reserved(void) { return home_g ? LV_MIN(n_tile(), (home_bg + home_bv) * 2 * blk_rows()) : 0; }
/* on-screen slot i -> tile index across all pages; -1 = under a block */
static int slot_abs(int i)
{
	int k = home_reserved();
	if (!home_off) return i < k ? -1 : i - k;
	return home_off + i - k;
}
/* where the block goes: the game first, then the call */
static void pos_pair(int j, int *x, int *y, int *w, int *h);
static void pos_block(int voice, int *x, int *y, int *w, int *h)
{
	if (!home_g) { pos_pair(voice || !home_bv ? 1 : 0, x, y, w, h); return; }
	int rb = blk_rows(), j = voice ? home_bg : 0, x2, y2, w2, h2;
	pos_pair(j * rb, x, y, w, h);
	pos_pair(j * rb + rb - 1, &x2, &y2, &w2, &h2);
	*h = y2 + h2 - *y;
}
static int home_pages(void)
{
	int per = n_tile(), all = S.n_home + home_reserved(), n = (all + per - 1) / per + (all % per == 0);
	return LV_MAX(1, LV_MIN(n, MAX_HOME / per));
}
static void home_points_update(void)
{
	int n = home_pages(), q = n_tile();
	if (home_off / q >= n) home_off = (n - 1) * q;           /* tiles removed: go back */
	home_off -= home_off % q;                                 /* layout changed */
	static int before = -1;
	if (before == n * 100 + home_off / q + home_g * 10000) return;
	before = n * 100 + home_off / q + home_g * 10000;
	lv_obj_clean(home_points);
	show(home_points, n > 1);
	for (int i = 0; i < n; i++) {
		lv_obj_t *d = base(home_points);
		lv_obj_set_size(d, i == home_off / q && home_g ? 24 : 8, i == home_off / q && !home_g ? 24 : 8);
		lv_obj_set_style_radius(d, 4, 0);
		lv_obj_set_style_bg_color(d, C(0xFFFFFF), 0);
		lv_obj_set_style_bg_opa(d, i == home_off / q ? 230 : 100, 0);
	}
}
static void animate_tr(void *o, int32_t v) { lv_obj_set_style_translate_x(o, home_g ? v : 0, 0); lv_obj_set_style_translate_y(o, home_g ? 0 : v, 0); lv_obj_set_style_opa(o, 255 - LV_ABS(v) * 4, 0); }
/* we measure the scroll ourselves: LVGL's gesture wants a fast finger, and meanwhile the tile took the tap */
static lv_point_t home_since;
static int home_moved;                  /* the finger moved: no tap or long press on the tile */
static void home_go(int dir);
static void su_home_finger(lv_event_t *e)
{
	lv_point_t p;
	lv_indev_get_point(lv_indev_active(), &p);
	if (lv_event_get_code(e) == LV_EVENT_PRESSED) { home_since = p; home_moved = 0; return; }
	int dx = p.x - home_since.x, dy = p.y - home_since.y, d = home_g ? -dx : -dy;
	if (LV_MAX(LV_ABS(dx), LV_ABS(dy)) > 12) home_moved = 1;
	if (LV_ABS(d) < 40) return;
	lv_indev_wait_release(lv_indev_active());           /* one page per swipe */
	home_go(d > 0 ? 1 : -1);
}
int ui_home_page(void) { return home_off / n_tile(); }
void ui_home_swipe(int dir) { home_go(dir); }          /* the simulator's tests */
static void home_go(int dir)
{
	int p = home_off / n_tile() + dir;
	if (p < 0 || p >= home_pages()) return;
	home_off = p * n_tile();
	ui_update(&S);
	for (int i = 0; i < n_tile(); i++) {
		lv_anim_t a;
		lv_anim_init(&a);
		lv_anim_set_var(&a, home_tile[i]);
		lv_anim_set_exec_cb(&a, animate_tr);
		lv_anim_set_values(&a, dir * 48, 0);
		lv_anim_set_duration(&a, 220);
		lv_anim_set_delay(&a, i * 18);
		lv_anim_set_path_cb(&a, lv_anim_path_ease_out);
		animate_tr(home_tile[i], dir * 48);
		lv_anim_start(&a);
	}
}

static void create_home(lv_obj_t *p)
{
	home_p = p;
	if (home_g) create_hero(&EC, p, 600, 200, 548, G_X - 16, 0);   /* left of the grid, the bottom row like the tiles; play only */
	else create_hero(&EC, p, 350, 170, 296, RIGHT, 0);
	{                       /* under the tiles, their whole area: swipes work from the gaps too */
		int x0, y0, w0, h0, x1, y1, w1, h1;
		pos_tile(0, &x0, &y0, &w0, &h0);
		pos_tile(n_tile() - 1, &x1, &y1, &w1, &h1);
		lv_obj_t *track = base(p);
		lv_obj_set_pos(track, x0, y0);
		lv_obj_set_size(track, x1 + w1 - x0, y1 + h1 - y0);
		lv_obj_add_flag(track, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_PRESS_LOCK | LV_OBJ_FLAG_USER_1);   /* USER_1: it does not light up */
		lv_obj_add_event_cb(track, su_home_finger, LV_EVENT_PRESSED, NULL);
		lv_obj_add_event_cb(track, su_home_finger, LV_EVENT_PRESSING, NULL);
	}
	for (int i = 0; i < n_tile(); i++) {        /* the content: page_tiles.c */
		int x, y, w, h;
		pos_tile(i, &x, &y, &w, &h);
		lv_obj_t *q = home_tile[i] = card(p, w, h);
		glass(q, 0);
		lv_obj_set_pos(q, x, y);
		lv_obj_add_flag(q, LV_OBJ_FLAG_CLICKABLE);
		lv_obj_add_event_cb(q, su_tile, LV_EVENT_SHORT_CLICKED, (void *)(intptr_t)i);
		lv_obj_add_event_cb(q, su_tile, LV_EVENT_LONG_PRESSED, (void *)(intptr_t)i);
		lv_obj_add_event_cb(q, su_home_finger, LV_EVENT_PRESSED, NULL);
		lv_obj_add_event_cb(q, su_home_finger, LV_EVENT_PRESSING, NULL);
		lv_obj_add_flag(q, LV_OBJ_FLAG_PRESS_LOCK);          /* the finger that leaves the tile while swiping stays its own */
	}
	int x0, y0, w0, h0, x1, y1, w1, h1;                 /* the page dots, in the margin right of the tiles */
	pos_tile(0, &x0, &y0, &w0, &h0);
	pos_tile(n_tile() - 1, &x1, &y1, &w1, &h1);
	home_points = base(p);           /* in a row they scroll up: dots on the right, in a column; in the sideways grid: below, in a line */
	lv_obj_set_size(home_points, home_g ? x1 + w1 - x0 : 8, home_g ? 8 : LV_SIZE_CONTENT);
	lv_obj_set_flex_flow(home_points, home_g ? LV_FLEX_FLOW_ROW : LV_FLEX_FLOW_COLUMN);
	lv_obj_set_flex_align(home_points, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
	lv_obj_set_style_pad_row(home_points, 6, 0);
	lv_obj_set_style_pad_column(home_points, 6, 0);
	if (home_g) lv_obj_set_pos(home_points, x0, y1 + h1 + 2);
	else lv_obj_set_pos(home_points, x1 + w1 + 8, (y0 + y1 + h1) / 2 - 30);
	lv_obj_add_flag(home_points, LV_OBJ_FLAG_HIDDEN);
	game_box = base(EC.pan);           /* two round buttons, bottom right like play/pause: go to the game, close it */
	lv_obj_set_size(game_box, 144, 64);
	lv_obj_set_pos(game_box, EC.right - 144, EC.line - 78);
	lv_obj_t *a = rounded(game_box, 64, &i_28, ICO_SPORTS_ESPORTS, NULL), *x = rounded(game_box, 64, &i_28, ICO_CLOSE, NULL);
	lv_obj_add_flag(a, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_add_flag(x, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_add_event_cb(a, su_game, LV_EVENT_CLICKED, "open");
	lv_obj_add_event_cb(x, su_game, LV_EVENT_CLICKED, "close");
	lv_obj_set_style_text_color(lv_obj_get_child(x, 0), C(0xFCA5A5), 0);
	lv_obj_align(x, LV_ALIGN_RIGHT_MID, 0, 0);
	lv_timer_create(advance_time, 250, NULL);
	lv_timer_create(animate_spectrum, 25, NULL);
}

/* ---- aggiornamento */
static void time_game_text(lv_obj_t *o, int con_perf)
{
	int m = S.game_since ? LV_MAX(0, (int)((time(NULL) - S.game_since) / 60)) : 0;
	char t[48] = "";
	if (S.game_min) snprintf(t, sizeof t, T(" · %d hours total"), (S.game_min + m) / 60);   /* non-Steam games have no total */
	if (m >= 60) text_fmt(o, "For %d h %d min%s", m / 60, m % 60, t);
	else text_fmt(o, "For %d min%s", m, t);
	if (con_perf && S.game_perf[0]) {         /* and the performance: tapping opens the whole panel */
		char b[200];
		snprintf(b, sizeof b, "%s  ·  %s", lv_label_get_text(o), S.game_perf);
		text_raw(o, b);
	}
}

/* the game panel (deckd: "game:" window): performance, temperatures, frames */
static void open_panel_game(void) { ui_window_open("game:in_progress", S.game); }
static void su_zone_hero(lv_event_t *e)
{
	(void)e;
	if (S.game[0] && !S.title[0] && !S.in_playback) open_panel_game();   /* the panel shows the game */
	else ui_show_page(P_AUDIO);
}

/* Home as a grid, idle: time and date in the center of the free area, or bottom left on the tiles' margin */
static void place_clock(hero_t *E)
{
	static char era[8];
	const char *o = S.clock[0] ? S.clock : "center";
	if (!E->corner || !strcmp(era, o)) return;
	snprintf(era, sizeof era, "%s", o);
	int lo = lv_font_get_line_height(&f_b96), ld = lv_font_get_line_height(&f_s26);
	int center = !strcmp(o, "center");
	lv_obj_set_style_text_align(E->now, center ? LV_TEXT_ALIGN_CENTER : LV_TEXT_ALIGN_LEFT, 0);
	lv_obj_set_style_text_align(E->data, center ? LV_TEXT_ALIGN_CENTER : LV_TEXT_ALIGN_LEFT, 0);
	if (center) {
		lv_obj_set_pos(E->now, MARGIN, 300 - (lo + ld) / 2 - 8);
		lv_obj_set_pos(E->data, MARGIN, 300 - (lo + ld) / 2 + lo - 4);
	} else {
		int bottom = 600 - 14 - ld;
		lv_obj_set_pos(E->data, MARGIN, bottom);
		lv_obj_set_pos(E->now, MARGIN - 4, bottom - 8 - lo);
	}
}

static void update_hero(hero_t *E, int pc)
{
	place_clock(E);
	int pip = pc && S.pip[0];
	int g = E == &EC && pc && S.game[0] && !S.title[0] && !S.in_playback;
	show(E->black, pip); show(E->zone, pip);
	int c_e = pc && (S.title[0] || S.in_playback);      /* something plays, or is paused */
	put_art(E, (c_e || g) && !pip ? S.art : "");
	const lv_image_dsc_t *lg = g && S.game_logo[0] ? deck_image(S.game_logo) : NULL;   /* Steam's logo instead of the name */
	show(E->source, c_e || g); show(E->ttl, (c_e || g) && !lg); show(E->tlogo, lg != NULL); show(E->artist, c_e || g);
	show(E->perf, g && S.game_perf[0]);
	if (!g) {
		lv_obj_set_width(E->artist, lv_obj_get_style_width(E->ttl, 0));
		lv_obj_set_style_text_font(E->artist, E->h > 400 ? &f_s26 : &f_r20, 0);
	}
	show(E->now, !c_e && !g && !pip); show(E->data, !c_e && !g && !pip);
	if (E == &EC) show(game_box, g);
	show(E->commands, c_e && S.commands);   /* without remote control (AirPlay 2) the buttons would lie */
	show(E->bar_vol, pc && S.desktop);      /* a Pi or a server has no volume to touch */
	show(E->seekbar, c_e && S.seek && S.duration > 0 && S.pos >= 0);
	show(E->output, S.n_outputs > 0);
	if (c_e || g) {
		if (g) text_fmt(E->source, S.game_friends[0] ? "Playing · also %s" : "Playing%s", S.game_friends);
		else lv_label_set_text(E->source, S.player);     /* only the app ("AirPlay on Pi 2"): it reads in full; the output is on the button */
		if (lg && lv_image_get_src(E->tlogo) != lg) lv_image_set_src(E->tlogo, lg);
		const char *tt = g ? S.game : S.title[0] ? S.title : S.output;
		if (strcmp(lv_label_get_text(E->ttl), tt)) {
			/* the dots only work with a fixed height: the one needed, up to the maximum of rows */
			lv_point_t d;
			int rh = lv_font_get_line_height(&f_b40), rows = E->h > 400 ? 2 : 1;
			lv_text_get_size(&d, tt, &f_b40, 0, 0, lv_obj_get_style_width(E->ttl, 0), LV_TEXT_FLAG_NONE);
			lv_obj_set_height(E->ttl, LV_MIN(d.y, rows * rh));
			lv_label_set_text(E->ttl, tt);
		}
		if (g) {                /* time and performance on two rows, before the game's buttons */
			time_game_text(E->artist, 0);
			text_raw(E->perf, S.game_perf);
			lv_obj_set_width(E->artist, E->right - MARGIN - 170);
			lv_obj_set_width(E->perf, E->right - MARGIN - 170);
			lv_obj_set_style_text_font(E->artist, &f_r20, 0);
		}
		else text_fmt(E->artist, S.artist[0] && S.album[0] ? "%s — %s" : "%s%s", S.artist, S.album);
		text(E->play, S.in_playback ? ICO_PAUSE : ICO_PLAY_ARROW);
	}
	if (c_e && E->mixed) {
		show(E->mixed, S.mixed >= 0 && !pip && !S.pip_si);
		show(E->via_pip, pip || S.pip_si);
		text(lv_obj_get_child(E->via_pip, 0), pip ? ICO_PIP_EXIT : ICO_PIP);
		show(E->repeat, S.repeat >= 0);
		enable(E->prev, S.back); enable(lv_obj_get_child(E->prev, 0), S.back);
		enable(E->succ, S.forward); enable(lv_obj_get_child(E->succ, 0), S.forward);
		lv_obj_t *m = lv_obj_get_child(E->mixed, 0), *r = lv_obj_get_child(E->repeat, 0);
		lv_color_t cm = S.mixed > 0 ? C(acc) : C(C_TXT), cr = S.repeat > 0 ? C(acc) : C(C_TXT);
		if (!lv_color_eq(lv_obj_get_style_text_color(m, 0), cm)) lv_obj_set_style_text_color(m, cm, 0);
		if (!lv_color_eq(lv_obj_get_style_text_color(r, 0), cr)) lv_obj_set_style_text_color(r, cr, 0);
		text(r, S.repeat == 2 ? ICO_REPEAT_ONE : ICO_REPEAT);
	}
	text(E->mute, S.mute ? ICO_VOLUME_OFF : ICO_VOLUME_UP);
	if (!in_delay(E->vol)) { lv_slider_set_value(E->vol, S.volume, LV_ANIM_ON); text_fmt(E->vol_l, "%d%%", S.volume); }
	for (int i = 0; i < S.n_outputs; i++) if (S.outputs[i].active) text(E->output_l, icon_output(S.outputs[i].kind));
}

static void update_media(int pc)
{
	update_hero(&EC, pc);
	update_hero(&EA, pc);
	static int played;
	int plays = pc && (S.title[0] || S.in_playback);
	if (played != plays) { memset(spectrum, 0, sizeof spectrum); memset(meta, 0, sizeof meta); lv_obj_invalidate(EC.vis); lv_obj_invalidate(EA.vis); }
	played = plays;
	advance_time(NULL);

	fill_tiles(pc);
}
