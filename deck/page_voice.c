/* Discord: the call in progress, in Home in place of Apps and Screens, and the incoming call alert on top of everything. */
#include <time.h>
static lv_obj_t *vo_box, *vo_duration, *arr_box;
static char arr_shown[40], arr_closed[32];

static void su_voice_cmd(lv_event_t *e)
{
	const char *c = lv_event_get_user_data(e);
	if (!strcmp(c, "audio")) { ui_window_open("voice:audio", "Discord audio"); return; }
	if (!strcmp(c, "mute")) S.voice_mute = !S.voice_mute;      /* immediate response, then Discord confirms */
	if (!strcmp(c, "deaf")) S.voice_deaf = !S.voice_deaf;
	deck_command("voice", c, "");
	ui_update(&S);
}

static void duration_voice(void)
{
	if (!vo_box || !S.voice || !S.voice_since) return;
	long s = (long)time(NULL) - S.voice_since;
	if (s < 0) s = 0;
	if (s >= 3600) text_fmt(vo_duration, "%ld:%02ld:%02ld", s / 3600, s / 60 % 60, s % 60);
	else text_fmt(vo_duration, "%ld:%02ld", s / 60, s % 60);
}

static void button_voice(lv_obj_t *p, int x, int bw, int bh, const char *ico, uint32_t col, int opa, const char *what)
{
	lv_obj_t *b = base(p);
	lv_obj_set_size(b, bw, bh);
	lv_obj_align(b, LV_ALIGN_BOTTOM_LEFT, x, 0);
	lv_obj_set_style_radius(b, bh / 2, 0);
	lv_obj_set_style_bg_color(b, C(col), 0);
	lv_obj_set_style_bg_opa(b, opa, 0);
	lv_obj_center(label(b, &i_28, opa == LV_OPA_COVER ? 0xFFFFFF : col, ico));
	lv_obj_add_flag(b, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_add_event_cb(b, su_voice_cmd, LV_EVENT_CLICKED, (void *)what);
}

static void fill_voice(void)
{
	if (vo_box) lv_obj_delete(vo_box);
	vo_box = NULL;
	if (!S.voice) return;
	int x, y, w, h;
	pos_block(1, &x, &y, &w, &h);
	vo_box = card(home_p, w, h);
	glass(vo_box, 0);
	lv_obj_set_pos(vo_box, x, y);
	if (home_g && home_off) lv_obj_add_flag(vo_box, LV_OBJ_FLAG_HIDDEN);     /* the grid's other pages: tiles only */
	/* sizes from the tile: in a row it is wide, in the 2x2 grid narrow, in 2x3 also short */
	int iw = w - 42, ih = h - 42;                   /* inside the border and the 20 margin */
	int minimal = ih < 100;                          /* 2x4: channel, duration and buttons, nothing else */
	int bh = minimal ? 40 : ih < 150 ? 46 : 54, gap = 10;
	int bw = LV_MIN(90, (iw - 3 * gap) / 4);
	int high = 54, space = ih - bh - high - 8;     /* between header and buttons */
	int av = LV_MIN(64, space);                    /* the avatars shrink; below 32 only the names stay */
	lv_obj_t *l = row1(vo_box, &f_s20, C_TXT, iw - 70);
	lv_label_set_text(l, S.voice_channel);
	if (S.voice_place[0] && !minimal) {
		l = row1(vo_box, &f_r14, C_TXT2, iw - 70);
		lv_label_set_text(l, S.voice_place);
		lv_obj_set_pos(l, 0, 26);
	}
	vo_duration = label(vo_box, &f_s16, C_OK, "");
	lv_obj_align(vo_duration, LV_ALIGN_TOP_RIGHT, 0, 4);
	int step = av + 6, fit = av >= 32 && !minimal ? LV_MAX(1, (iw - 40) / step) : 0;
	int n = S.n_pers > fit ? LV_MAX(0, fit - 1) : S.n_pers;
	if (!fit && S.n_pers && !minimal) {    /* no room for faces: who is there, by name */
		char names[160] = "";
		for (int i = 0; i < S.n_pers; i++)
			snprintf(names + strlen(names), sizeof names - strlen(names), "%s%s", i ? ", " : "", S.pers[i].name);
		l = row1(vo_box, &f_r14, C_TXT2, iw);
		lv_label_set_text(l, names);
		lv_obj_set_pos(l, 0, high - 4);
	}
	for (int i = 0; i < n; i++) {
		person_t *p = &S.pers[i];
		lv_obj_t *a = base(vo_box);
		lv_obj_set_size(a, av, av);
		lv_obj_set_pos(a, i * step, high + (space - av) / 2);
		lv_obj_set_style_radius(a, av / 2, 0);
		lv_obj_set_style_bg_color(a, C(0x3A4966), 0);
		lv_obj_set_style_bg_opa(a, LV_OPA_COVER, 0);
		const lv_image_dsc_t *d = deck_image(p->logo);
		if (d) {
			lv_obj_t *im = lv_image_create(a);
			lv_image_set_src(im, d);
			lv_image_set_scale(im, 256 * av / 64);          /* faces arrive at 64 */
			lv_obj_center(im);
		}
		else {
			char init[8] = "";
			int k = 1;
			while (k < 4 && (p->name[k] & 0xC0) == 0x80) k++;    /* a whole UTF-8 character */
			memcpy(init, p->name, p->name[0] ? k : 0);
			lv_obj_center(label(a, av >= 56 ? &f_s26 : &f_s16, C_TXT, init));
		}
		if (p->speaks) {    /* who speaks: green ring, drawn over the avatar */
			lv_obj_t *r = base(a);
			lv_obj_set_size(r, av, av);
			lv_obj_set_style_radius(r, av / 2, 0);
			lv_obj_set_style_border_width(r, av >= 56 ? 5 : 3, 0);
			lv_obj_set_style_border_color(r, C(0x23A55A), 0);
			lv_obj_set_style_border_opa(r, LV_OPA_COVER, 0);
		}
		if (p->mute) {
			lv_obj_t *m = base(a);
			lv_obj_set_size(m, 26, 26);
			lv_obj_align(m, LV_ALIGN_BOTTOM_RIGHT, 0, 0);
			lv_obj_set_style_radius(m, 13, 0);
			lv_obj_set_style_bg_color(m, C(0x141C2C), 0);
			lv_obj_set_style_bg_opa(m, LV_OPA_COVER, 0);
			lv_obj_center(label(m, &i_22, C_KO, ICO_MIC_OFF));
		}
	}
	if (fit && S.n_pers > n) {
		l = label(vo_box, &f_s20, C_TXT2, "");
		lv_label_set_text_fmt(l, "+%d", S.n_pers - n);
		lv_obj_set_pos(l, n * step + 8, high + (space - lv_font_get_line_height(&f_s20)) / 2);
	}
	/* four buttons across the whole width, the last one (hang up) on the right edge */
	int px = (iw - 4 * bw) / 3 + bw;
	button_voice(vo_box, 0, bw, bh, S.voice_mute ? ICO_MIC_OFF : ICO_MIC, S.voice_mute ? C_KO : 0xFFFFFF, 36, "mute");
	button_voice(vo_box, px, bw, bh, S.voice_deaf ? ICO_HEADSET_OFF : ICO_HEADPHONES, S.voice_deaf ? C_KO : 0xFFFFFF, 36, "deaf");
	button_voice(vo_box, 2 * px, bw, bh, ICO_SPEAKER, 0xFFFFFF, 36, "audio");
	button_voice(vo_box, iw - bw, bw, bh, ICO_CALL_END, 0xDA373C, LV_OPA_COVER, "exit");
	pressable(vo_box);
	duration_voice();
}

/* ---- game and music together: the music keeps the big panel, the game gets a card.
 * On the right; on the left if the call is on the right. Covered tiles are hidden. */
static lv_obj_t *gi_box, *gi_time, *gi_perf;

static void open_panel_game(void);   /* page_media.c */
static void su_gi_box(lv_event_t *e) { (void)e; open_panel_game(); }

static void time_game(void)
{
	if (!gi_box) return;
	time_game_text(gi_time, 0);
	if (gi_perf) text_raw(gi_perf, S.game_perf);
}

static void arrange_home(int pc)
{
	int g = pc && S.game[0] && (S.title[0] || S.in_playback);
	static char signature[200];
	char b[200];
	int first = home_off == 0;           /* the blocks live on the first page; on the others, tiles only */
	snprintf(b, sizeof b, "%d%d%d%d%s|%s|%s%d", g, S.voice, first, home_g, S.game, S.game_friends, S.game_logo_p, S.game_logo_p[0] && deck_image(S.game_logo_p));
	if (!changed(signature, sizeof signature, b)) { time_game(); return; }
	int moved = home_bg != g || home_bv != (S.voice != 0);
	home_bg = g;
	home_bv = S.voice != 0;
	if (home_g) for (int i = 0; i < n_tile(); i++) show(home_tile[i], !first || i >= home_reserved());
	else for (int i = 0; i < n_tile(); i++) show(home_tile[i], i < 2 ? !(g && S.voice) : i < 4 ? !(g || S.voice) : 1);
	if (moved) { fill_tiles(pc); fill_voice(); }  /* the tiles shift by the covered slots; the call moves under the game */
	if (vo_box) show(vo_box, first || !home_g);
	if (gi_box) lv_obj_delete(gi_box);
	gi_box = gi_perf = NULL;
	if (!g || (home_g && !first)) return;
	int x, y, w, h;
	pos_block(0, &x, &y, &w, &h);
	gi_box = card(home_p, w, h);
	glass(gi_box, 0);
	lv_obj_set_pos(gi_box, x, y);
	/* tall (in a row): logo or name, time, performance, the two buttons below. Short (grid): two round buttons on the right */
	int iw = w - 40, ih = h - 40, lower = ih < 150, lw = lower ? iw - 116 : iw;
	lv_obj_t *l;
	const lv_image_dsc_t *lg = S.game_logo_p[0] ? deck_image(S.game_logo_p) : NULL;
	int y0;
	if (lg) {                   /* Steam's logo instead of the name, already sized (290x34 at most) */
		l = lv_image_create(gi_box);
		y0 = img_within(l, lg, lw, ih < 100 ? 40 : ih < 150 ? 48 : 64);
	} else {
		l = row1(gi_box, lower ? &f_s20 : &f_s26, C_TXT, lw);
		lv_label_set_text(l, S.game);
		y0 = lv_font_get_line_height(lower ? &f_s20 : &f_s26);
	}
	lv_obj_set_pos(l, 0, 0);
	lv_obj_add_flag(gi_box, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_add_event_cb(gi_box, su_gi_box, LV_EVENT_CLICKED, NULL);
	gi_time = row1(gi_box, &f_r16, C_TXT2, lw);
	lv_obj_set_pos(gi_time, 0, y0 + 6);
	if (!lower || ih >= 100) {          /* the performance: tapping, the whole panel */
		gi_perf = row1(gi_box, &f_r14, C_TXT2, lw);
		lv_obj_set_pos(gi_perf, 0, y0 + 28);
	}
	if (!lower && S.game_friends[0]) {
		l = row1(gi_box, &f_r14, C_OK, lw);
		lv_label_set_text_fmt(l, "Also %s", S.game_friends);
		lv_obj_set_pos(l, 0, y0 + 48);
	}
	if (lower) {
		lv_obj_t *t[2];
		for (int i = 0; i < 2; i++) {
			t[i] = rounded(gi_box, 52, &i_28, i ? ICO_CLOSE : ICO_SPORTS_ESPORTS, NULL);
			lv_obj_add_flag(t[i], LV_OBJ_FLAG_CLICKABLE);
			lv_obj_add_event_cb(t[i], su_game, LV_EVENT_CLICKED, (void *)(i ? "close" : "open"));
			lv_obj_align(t[i], LV_ALIGN_RIGHT_MID, i ? 0 : -60, 0);
		}
		lv_obj_set_style_text_color(lv_obj_get_child(t[1], 0), C(0xFCA5A5), 0);
	} else {
		static const char *T[2] = { "Go to game", "Close" };
		for (int i = 0; i < 2; i++) {
			lv_obj_t *p = button(gi_box, i ? 140 : iw - 152, 54, i ? C_KO : 0xFFFFFF, i ? 40 : 30, i ? C_KO : C_TXT, T[i]);
			lv_obj_align(p, i ? LV_ALIGN_BOTTOM_RIGHT : LV_ALIGN_BOTTOM_LEFT, 0, 0);
			lv_obj_add_event_cb(p, su_game, LV_EVENT_CLICKED, (void *)(i ? "close" : "open"));
		}
	}
	pressable(gi_box);
	time_game();
}

/* ---- incoming */
static void su_call(lv_event_t *e)
{
	const char *what = lv_event_get_user_data(e);
	snprintf(arr_closed, sizeof arr_closed, "%s", S.arr_id);   /* disappears at once, without waiting for Discord */
	char id[32];
	snprintf(id, sizeof id, "%s", S.arr_id);
	deck_command("voice", what, id);
	ui_update(&S);
}

static void anim_ring(void *o, int32_t v) { lv_obj_set_style_outline_pad(o, v, 0); lv_obj_set_style_outline_opa(o, 200 - v * 8, 0); }

static void show_call(void)
{
	deck_wake();
	arr_box = base(lv_layer_top());
	lv_obj_set_size(arr_box, 1024, 600);
	lv_obj_set_style_bg_color(arr_box, C(0), 0);
	lv_obj_set_style_bg_opa(arr_box, 190, 0);
	lv_obj_add_flag(arr_box, LV_OBJ_FLAG_CLICKABLE);     /* nothing below gets touched by mistake */
	lv_obj_t *p = card(arr_box, 600, 440);
	lv_obj_add_flag(p, LV_OBJ_FLAG_USER_2);
	lv_obj_center(p);
	lv_obj_t *a = base(p);
	lv_obj_set_size(a, 128, 128);
	lv_obj_align(a, LV_ALIGN_TOP_MID, 0, 28);
	lv_obj_set_style_radius(a, 64, 0);
	lv_obj_set_style_bg_color(a, C(0x3A4966), 0);
	lv_obj_set_style_bg_opa(a, LV_OPA_COVER, 0);
	lv_obj_set_style_outline_width(a, 4, 0);
	lv_obj_set_style_outline_color(a, C(0x23A55A), 0);
	const lv_image_dsc_t *d = deck_image(S.arr_logo);
	if (d) { lv_obj_t *im = lv_image_create(a); lv_image_set_src(im, d); }
	else lv_obj_center(label(a, &i_72, C_TXT, ICO_CALL));
	lv_anim_t n;
	lv_anim_init(&n);
	lv_anim_set_var(&n, a);
	lv_anim_set_values(&n, 0, 24);
	lv_anim_set_duration(&n, 1100);
	lv_anim_set_repeat_count(&n, LV_ANIM_REPEAT_INFINITE);
	lv_anim_set_exec_cb(&n, anim_ring);
	lv_anim_start(&n);
	lv_obj_t *l = row1(p, &f_b40, C_TXT, 540);
	lv_obj_set_style_text_align(l, LV_TEXT_ALIGN_CENTER, 0);
	lv_label_set_text(l, S.arr_name);
	lv_obj_align(l, LV_ALIGN_TOP_MID, 0, 196);
	l = label(p, &f_r20, C_TXT2, S.arr_group ? "Discord group call" : "Discord call");
	lv_obj_align(l, LV_ALIGN_TOP_MID, 0, 250);
	for (int i = 0; i < 2; i++) {
		lv_obj_t *b = base(p);
		lv_obj_set_size(b, 262, 84);
		lv_obj_align(b, i ? LV_ALIGN_BOTTOM_RIGHT : LV_ALIGN_BOTTOM_LEFT, 0, 0);
		lv_obj_set_style_radius(b, 42, 0);
		lv_obj_set_style_bg_color(b, C(i ? 0x23A55A : 0xDA373C), 0);
		lv_obj_set_style_bg_opa(b, LV_OPA_COVER, 0);
		lv_obj_set_flex_flow(b, LV_FLEX_FLOW_ROW);
		lv_obj_set_flex_align(b, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
		lv_obj_set_style_pad_column(b, 12, 0);
		label(b, &i_40, 0xFFFFFF, i ? ICO_CALL : ICO_CALL_END);
		label(b, &f_s26, 0xFFFFFF, i ? "Answer" : "Decline");
		lv_obj_add_flag(b, LV_OBJ_FLAG_CLICKABLE);
		lv_obj_add_event_cb(b, su_call, LV_EVENT_CLICKED, (void *)(i ? "answer" : "reject"));
	}
	enter(p, 50, 220);
	pressable(p);
}

static void update_voice(int pc)
{
	static char signature[1024];
	char b[1024];
	if (!pc) { S.voice = 0; S.n_pers = 0; S.arr_id[0] = 0; }
	int l = snprintf(b, sizeof b, "%d|%s|%s|%d%d|", S.voice, S.voice_channel, S.voice_place, S.voice_mute, S.voice_deaf);
	for (int i = 0; i < S.n_pers && l < (int)sizeof b - 80; i++)
		l += snprintf(b + l, sizeof b - l, "%s%d%d%d|", S.pers[i].name, S.pers[i].speaks, S.pers[i].mute, deck_image(S.pers[i].logo) != NULL);
	if (changed(signature, sizeof signature, b)) fill_voice();
	arrange_home(pc);

	/* incoming: only once per call; if it stops ringing it goes away by itself */
	if (!S.arr_id[0]) arr_closed[0] = 0;
	char k[40] = "";
	if (S.arr_id[0] && strcmp(S.arr_id, arr_closed)) snprintf(k, sizeof k, "%.28s%d", S.arr_id, deck_image(S.arr_logo) != NULL);
	if (!strcmp(k, arr_shown) || (arr_box && finger_down() && k[0])) return;
	if (arr_box) { lv_obj_delete(arr_box); arr_box = NULL; }
	snprintf(arr_shown, sizeof arr_shown, "%s", k);
	if (k[0]) show_call();
}
