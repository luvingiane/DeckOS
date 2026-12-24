/* Detail window almost full screen, like ProxMenux's. deckd describes the content in rows:
 *   DET key title id type state color logo     header (logo: key of an image, optional)
 *   DT name                                     new tab
 *   DM name value perc low                      metric (bar if perc >= 0; low 1 = it is bad when it is low)
 *   DS title | DR name value | DN text          section, row, note
 *   DI name action id on                        switch
 *   DV action id text check active icon question message    item to tap (check -1 = has none; with a question it asks to confirm)
 *   DB action id text icon color active question message    button at the bottom
 *   DE text                                     error        DF key   end: show it
 * As a page (widget, game, app from the tiles: P_DETAIL, with the back button) also:
 *   DC icon value row1 row2 color               big tile (the current weather)
 *   DO hour icon value below                    one column of the scrolling strip (the next hours)
 *   DG day icon max min below min_all max_all   one row of the days, with the min-max bar
 *   DK icon name value                          small chip, four per row
 *   DP action id image title below              cover (the game library); action "open": opens detail id
 *   DW image                                    band as wide as the page (852), already sized
 *   DL action id title below icon               full-width row to tap (a podcast's episodes)
 *   DY year month first days counts today sel   month grid (first: 0 = Monday; counts: events per day, comma separated) */
#define WIN_ENTRIES 320
#define WIN_POOL 32768
#define WIN_TAB 12

typedef struct { char t; uint16_t a[8]; } win_voice_t;
typedef struct { char pool[WIN_POOL]; int np, n; win_voice_t v[WIN_ENTRIES]; } win_t;
static win_t win_n, win;            /* incoming, shown */
static char win_k[64];
static int win_tab;
static lv_obj_t *win_box, *win_head, *win_cards, *win_body, *win_foot;

static int win_page;                 /* open as a page (P_DETAIL) instead of on top of everything */
static int win_reopens;
static int win_missing;               /* an image (cover, logo) had not arrived yet: redraw as soon as it is there */              /* closes to open another one: no return to the previous page */
static int win_open(void) { return win_box != NULL && !win_page; }
static void su_detail_via(lv_event_t *e) { (void)e; ui_show_page(detail_since); }
static const char *fa(const win_voice_t *v, int i) { return win.pool + v->a[i]; }

static const char *icon_name(const char *n)
{
	for (size_t i = 0; i < sizeof ICO_NAMES / sizeof *ICO_NAMES; i++) if (!strcmp(ICO_NAMES[i].name, n)) return ICO_NAMES[i].ico;
	return ICO_INFO;
}

static void close_window(lv_event_t *e)
{
	if (e && lv_event_get_target(e) == win_box && lv_event_get_current_target(e) != win_box) return;
	if (!win_box) return;
	lv_obj_delete(win_box);
	win_box = NULL;
	win_k[0] = 0;
	deck_command("window", "", "0");
	if (win_page && page == P_DETAIL && !win_reopens) ui_show_page(detail_since);     /* closed from outside (PC off...): go back */
}

/* color of the weather and detail icons */
static uint32_t col_icon(const char *n)
{
	static const struct { const char *n; uint32_t c; } T[] = {
		{ "sunny", 0xFBBF24 }, { "light_mode", 0xFBBF24 }, { "wb_twilight", 0xFB923C }, { "partly_cloudy_day", 0xFCD34D },
		{ "clear_night", 0xC4B5FD }, { "rainy", 0x60A5FA }, { "umbrella", 0x60A5FA }, { "water_drop", 0x60A5FA },
		{ "humidity_percentage", 0x60A5FA }, { "thunderstorm", 0xA78BFA }, { "weather_snowy", 0xE0F2FE }, { "eco", 0x4ADE80 },
		{ "thermostat", 0xF87171 } };
	for (size_t i = 0; i < sizeof T / sizeof *T; i++) if (!strcmp(T[i].n, n)) return T[i].c;
	return 0xCBD5E1;
}

void ui_window_close(void) { close_window(NULL); }

static void win_show(void);

static void su_card(lv_event_t *e)
{
	win_tab = (int)(intptr_t)lv_event_get_user_data(e);
	lv_obj_scroll_to_y(win_body, 0, LV_ANIM_OFF);
	win_show();
}

static void su_switch(lv_event_t *e)
{
	const win_voice_t *v = lv_event_get_user_data(e);
	deck_command(fa(v, 1), fa(v, 2), lv_obj_has_state(lv_event_get_target(e), LV_STATE_CHECKED) ? "1" : "0");
}

static void su_voice(lv_event_t *e)
{
	const win_voice_t *v = lv_event_get_user_data(e);
	if (fa(v, 6)[0]) confirm(fa(v, 6), fa(v, 7)[0] ? fa(v, 7) : NULL, fa(v, 0), fa(v, 1), "1", C_AMBER, "Confirm");
	else deck_command(fa(v, 0), fa(v, 1), "1");
}

static void su_poster(lv_event_t *e)
{
	const win_voice_t *v = lv_event_get_user_data(e);
	if (!strcmp(fa(v, 0), "open")) { char k[64], t[64]; snprintf(k, sizeof k, "%s", fa(v, 1)); snprintf(t, sizeof t, "%s", fa(v, 3)); ui_window_open(k, t); }
	else deck_command(fa(v, 0), fa(v, 1), "1");
}

/* the month grid (DY): arrows and days send "cal" with the month or the day to show */
static char cal_ids[44][12];
static void su_cal(lv_event_t *e) { deck_command("cal", lv_event_get_user_data(e), ""); }

/* the GTA map (DZ): the image moves under a fixed view, MAPPOS moves it and the arrow without redrawing the window */
static lv_obj_t *map_layer, *map_me, *map_dir;
static lv_point_precise_t map_line[2];
static char map_key[24];
static int map_x = -1, map_y, map_h;
static void map_place(void)
{
	if (!map_layer || map_x < 0) return;
	lv_obj_set_pos(map_layer, 426 - map_x, 210 - map_y);
	lv_obj_set_pos(map_me, map_x - 11, map_y - 11);
	float r = map_h / 10.0f * 3.14159265f / 180.0f;      /* GTA heading: 0 = north, counter-clockwise */
	map_line[0].x = map_x;
	map_line[0].y = map_y;
	map_line[1].x = map_x - 26 * sinf(r);
	map_line[1].y = map_y - 26 * cosf(r);
	lv_line_set_points(map_dir, map_line, 2);
}
void ui_map_pos(int x, int y, int h)
{
	map_x = x;
	map_y = y;
	map_h = h;
	map_place();
}
static void su_map_tap(lv_event_t *e)
{
	const win_voice_t *v = lv_event_get_user_data(e);
	lv_point_t p;
	lv_indev_get_point(lv_indev_active(), &p);
	lv_area_t a;
	lv_obj_get_coords(map_layer, &a);
	char xy[32], tok[48];
	snprintf(xy, sizeof xy, "%d %d", (int)(p.x - a.x1), (int)(p.y - a.y1));
	const char *s = fa(v, 7), *bar = strchr(s, '|');       /* "zoom-|dest|nodest" */
	if (!bar) return;
	snprintf(tok, sizeof tok, "%.*s", (int)strcspn(bar + 1, "|"), bar + 1);
	deck_command("app_fn", tok, xy);
}
static void su_map_btn(lv_event_t *e) { deck_command("app_fn", lv_event_get_user_data(e), "1"); }
static char map_tok[3][16];
static lv_obj_t *map_button(lv_obj_t *o, const char *icon, int y, const char *tok, int k)
{
	snprintf(map_tok[k], sizeof map_tok[k], "%s", tok);
	lv_obj_t *b = base(o);
	lv_obj_set_size(b, 56, 56);
	lv_obj_set_style_radius(b, 28, 0);
	lv_obj_set_style_bg_color(b, C(0x0F1A2A), 0);
	lv_obj_set_style_bg_opa(b, LV_OPA_80, 0);
	lv_obj_align(b, LV_ALIGN_TOP_RIGHT, -14, y);
	lv_obj_add_flag(b, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_add_event_cb(b, su_map_btn, LV_EVENT_CLICKED, map_tok[k]);
	lv_obj_center(label(b, &i_28, C_TXT, icon));
	return b;
}

static void su_action(lv_event_t *e)
{
	const win_voice_t *v = lv_event_get_user_data(e);
	uint32_t col = strtoul(fa(v, 4), NULL, 16);
	if (fa(v, 6)[0]) confirm(fa(v, 6), fa(v, 7)[0] ? fa(v, 7) : NULL, fa(v, 0), fa(v, 1), "1", col, fa(v, 2));
	else { deck_command(fa(v, 0), fa(v, 1), "1"); ui_alert("Request sent"); }
}

static void win_show(void)
{
	int y = lv_obj_get_scroll_y(win_body), xs = lv_obj_get_scroll_x(win_cards), tab = 0, n_tab = 0;
	for (int i = 0; i < win.n; i++) if (win.v[i].t == 'T') { tab = -1; break; }   /* without tabs (the weather): everything in view */
	lv_obj_clean(win_head);
	lv_obj_clean(win_cards);
	lv_obj_clean(win_body);
	lv_obj_clean(win_foot);
	lv_obj_t *strip = NULL, *days = NULL;     /* consecutive DO and DG entries end up in the same tab */
	win_missing = 0;
	map_layer = NULL;
	for (int i = 0; i < win.n; i++) {
		const win_voice_t *v = &win.v[i];
		lv_obj_t *o, *l;
		if (v->t != 'O') strip = NULL;
		if (v->t != 'G') days = NULL;
		if (v->t == 'H') {
			uint32_t col = strtoul(fa(v, 5), NULL, 16);
			const lv_image_dsc_t *d = fa(v, 6)[0] ? deck_image(fa(v, 6)) : NULL;
			win_missing |= fa(v, 6)[0] && !d;
			if (win_page) {          /* the logo next to the page title, between the back button and the name */
				int before = detail_logo;
				detail_logo = d != NULL;
				if (d) { lv_obj_set_size(detail_img, LV_SIZE_CONTENT, LV_SIZE_CONTENT); int h = img_within(detail_img, d, 44, 44); lv_obj_set_y(detail_img, 16 + (44 - h) / 2); }
				if (before != detail_logo || d) update_nav();
			} else if (d) img_side(lv_image_create(win_head), d, 48);
			if (win_page) { snprintf(detail_title, sizeof detail_title, "%s", T(fa(v, 1))); text_raw(title, detail_title); }   /* the title is the page's */
			else label(win_head, &f_s26, C_TXT, fa(v, 1));
			label(win_head, &f_r20, C_TXT2, fa(v, 2));
			if (fa(v, 3)[0]) pill(win_head, 0xC4B5FD, fa(v, 3));
			if (fa(v, 4)[0]) pill(win_head, col, fa(v, 4));
			continue;
		}
		if (v->t == 'T') {
			tab++;
			if (n_tab++ >= WIN_TAB) continue;
			o = base(win_cards);
			lv_obj_set_size(o, LV_SIZE_CONTENT, 48);
			lv_obj_set_style_pad_hor(o, 18, 0);
			lv_obj_add_flag(o, LV_OBJ_FLAG_CLICKABLE);
			lv_obj_add_event_cb(o, su_card, LV_EVENT_CLICKED, (void *)(intptr_t)tab);
			l = label(o, &f_s20, C_TXT2, fa(v, 0));
			lv_obj_center(l);
			lv_obj_set_style_border_side(o, LV_BORDER_SIDE_BOTTOM, 0);
			lv_obj_set_style_border_width(o, 3, 0);
			lv_obj_set_style_border_color(o, C(acc), 0);
			lv_obj_set_style_border_opa(o, tab == win_tab ? LV_OPA_COVER : LV_OPA_TRANSP, 0);
			if (tab == win_tab) accent_label(l, 1, 0);
			continue;
		}
		if (v->t == 'B') {
			int on = fa(v, 5)[0] == '1';
			uint32_t col = on ? strtoul(fa(v, 4), NULL, 16) : C_TXT3;
			o = base(win_foot);
			lv_obj_set_flex_grow(o, 1);
			lv_obj_set_height(o, 60);
			lv_obj_set_style_radius(o, 16, 0);
			lv_obj_set_style_bg_color(o, C(col), 0);
			lv_obj_set_style_bg_opa(o, on ? 38 : 16, 0);
			lv_obj_set_flex_flow(o, LV_FLEX_FLOW_ROW);
			lv_obj_set_flex_align(o, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
			lv_obj_set_style_pad_column(o, 10, 0);
			const lv_image_dsc_t *im = fa(v, 3)[0] ? deck_image(fa(v, 3)) : NULL;   /* a real logo (the app to open), or an icon */
			if (im) {
				img_side(lv_image_create(o), im, 28);
			} else label(o, &i_28, col, icon_name(fa(v, 3)));
			label(o, &f_s20, col, fa(v, 2));
			if (on) { lv_obj_add_flag(o, LV_OBJ_FLAG_CLICKABLE); lv_obj_add_event_cb(o, su_action, LV_EVENT_CLICKED, (void *)v); }
			continue;
		}
		if (tab != win_tab && v->t != 'E') continue;
		if (v->t == 'C') {
			uint32_t col = fa(v, 4)[0] ? strtoul(fa(v, 4), NULL, 16) : col_icon(fa(v, 0));
			o = card(win_body, 852, 150);
			l = label(o, &i_72, col, icon_name(fa(v, 0)));
			lv_obj_align(l, LV_ALIGN_LEFT_MID, 0, 0);
			l = label(o, &f_b72, C_TXT, fa(v, 1));
			lv_obj_align(l, LV_ALIGN_LEFT_MID, 108, 0);
			l = row1(o, &f_s26, C_TXT, 440);
			lv_label_set_text(l, fa(v, 2));
			lv_obj_align(l, LV_ALIGN_TOP_LEFT, 330, 14);
			l = row1(o, &f_r16, C_TXT2, 440);
			lv_label_set_text(l, fa(v, 3));
			lv_obj_align(l, LV_ALIGN_TOP_LEFT, 330, 56);
		} else if (v->t == 'O') {
			if (!strip) {
				strip = card(win_body, 852, 156);
				lv_obj_set_style_pad_hor(strip, 14, 0);
				lv_obj_set_flex_flow(strip, LV_FLEX_FLOW_ROW);
				lv_obj_set_style_pad_column(strip, 4, 0);
				scrolling(strip);
				lv_obj_set_scroll_dir(strip, LV_DIR_HOR);
				lv_obj_set_scrollbar_mode(strip, LV_SCROLLBAR_MODE_OFF);
			}
			o = base(strip);
			lv_obj_set_size(o, 66, 116);
			lv_obj_set_flex_flow(o, LV_FLEX_FLOW_COLUMN);
			lv_obj_set_flex_align(o, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
			label(o, &f_r14, C_TXT2, fa(v, 0));
			label(o, &i_28, col_icon(fa(v, 1)), icon_name(fa(v, 1)));
			label(o, &f_s20, C_TXT, fa(v, 2));
			label(o, &f_r14, 0x60A5FA, fa(v, 3));
		} else if (v->t == 'G') {
			if (!days) {
				days = card(win_body, 852, LV_SIZE_CONTENT);
				lv_obj_set_style_pad_ver(days, 10, 0);
				lv_obj_set_flex_flow(days, LV_FLEX_FLOW_COLUMN);
			}
			int mx = atoi(fa(v, 2)), mn = atoi(fa(v, 3)), a = atoi(fa(v, 5)), b = atoi(fa(v, 6));
			o = base(days);
			lv_obj_set_size(o, 812, 46);
			l = label(o, &f_s16, C_TXT, fa(v, 0));
			lv_obj_align(l, LV_ALIGN_LEFT_MID, 0, 0);
			l = label(o, &f_r14, 0x60A5FA, fa(v, 4));
			lv_obj_align(l, LV_ALIGN_LEFT_MID, 120, 0);
			l = label(o, &i_28, col_icon(fa(v, 1)), icon_name(fa(v, 1)));
			lv_obj_align(l, LV_ALIGN_LEFT_MID, 186, 0);
			l = label(o, &f_s16, C_TXT2, "");
			lv_label_set_text_fmt(l, "%d°", mn);
			lv_obj_align(l, LV_ALIGN_RIGHT_MID, -462, 0);
			lv_obj_t *t = base(o);                         /* the week bar, and this day's stretch */
			lv_obj_set_size(t, 380, 6);
			lv_obj_align(t, LV_ALIGN_LEFT_MID, 372, 0);
			lv_obj_set_style_radius(t, 3, 0);
			lv_obj_set_style_bg_color(t, C(0xFFFFFF), 0);
			lv_obj_set_style_bg_opa(t, 26, 0);
			if (b > a) {
				lv_obj_t *s = base(t);
				int x0 = (mn - a) * 380 / (b - a), x1 = (mx - a) * 380 / (b - a);
				lv_obj_set_size(s, LV_MAX(6, x1 - x0), 6);
				lv_obj_set_x(s, x0);
				lv_obj_set_style_radius(s, 3, 0);
				lv_obj_set_style_bg_color(s, C(0x60A5FA), 0);
				lv_obj_set_style_bg_grad_color(s, C(0xFBBF24), 0);
				lv_obj_set_style_bg_grad_dir(s, LV_GRAD_DIR_HOR, 0);
				lv_obj_set_style_bg_opa(s, LV_OPA_COVER, 0);
			}
			l = label(o, &f_s16, C_TXT, "");
			lv_label_set_text_fmt(l, "%d°", mx);
			lv_obj_align(l, LV_ALIGN_LEFT_MID, 768, 0);
		} else if (v->t == 'L') {
			o = base(win_body);
			lv_obj_set_size(o, 852, 66);
			lv_obj_set_style_radius(o, 14, 0);
			lv_obj_set_style_bg_color(o, C(0x2A3650), 0);
			lv_obj_set_style_bg_opa(o, 160, 0);
			lv_obj_add_flag(o, LV_OBJ_FLAG_CLICKABLE);
			lv_obj_add_event_cb(o, su_poster, LV_EVENT_CLICKED, (void *)v);
			l = label(o, &i_28, C_TXT2, icon_name(fa(v, 4)));
			lv_obj_align(l, LV_ALIGN_LEFT_MID, 16, 0);
			l = row1(o, &f_s16, C_TXT, 770);
			lv_label_set_text(l, fa(v, 2));
			lv_obj_set_pos(l, 60, 10);
			l = row1(o, &f_r14, C_TXT2, 770);
			lv_label_set_text(l, fa(v, 3));
			lv_obj_set_pos(l, 60, 36);
		} else if (v->t == 'W') {
			const lv_image_dsc_t *im = deck_image(fa(v, 0));
			win_missing |= !im;
			o = base(win_body);
			lv_obj_set_size(o, 852, im ? (int)im->header.h : 220);
			lv_obj_set_style_radius(o, 18, 0);
			lv_obj_set_style_clip_corner(o, true, 0);
			if (im) lv_image_set_src(lv_image_create(o), im);
		} else if (v->t == 'P') {
			const lv_image_dsc_t *im = fa(v, 2)[0] ? deck_image(fa(v, 2)) : NULL;
			win_missing |= fa(v, 2)[0] && !im;
			int ch = im ? (int)im->header.h : 198;          /* game covers 132x198, square podcast ones */
			o = base(win_body);
			lv_obj_set_size(o, 132, ch + 50);
			lv_obj_add_flag(o, LV_OBJ_FLAG_CLICKABLE);
			lv_obj_add_event_cb(o, su_poster, LV_EVENT_CLICKED, (void *)v);
			lv_obj_t *c = base(o);                          /* the cover, or a placeholder with the name */
			lv_obj_set_size(c, 132, ch);
			lv_obj_set_style_radius(c, 14, 0);
			lv_obj_set_style_clip_corner(c, true, 0);
			lv_obj_set_style_bg_color(c, C(0x2A3650), 0);
			lv_obj_set_style_bg_opa(c, LV_OPA_COVER, 0);
			if (im) lv_image_set_src(lv_image_create(c), im);
			else { l = label(c, &i_40, C_TXT3, ICO_SPORTS_ESPORTS); lv_obj_center(l); }
			l = row1(o, &f_s16, C_TXT, 132);
			lv_label_set_text(l, fa(v, 3));
			lv_obj_set_pos(l, 0, ch + 6);
			l = row1(o, &f_r14, !strcmp(fa(v, 4), "In game") ? C_OK : C_TXT2, 132);
			lv_label_set_text(l, fa(v, 4));
			lv_obj_set_pos(l, 0, ch + 28);
		} else if (v->t == 'Y') {
			static const char *MON[] = { "January", "February", "March", "April", "May", "June", "July", "August",
						     "September", "October", "November", "December" };
			static const char *WD[] = { "Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun" };
			int y = atoi(fa(v, 0)), m = atoi(fa(v, 1)), first = atoi(fa(v, 2)), nd = atoi(fa(v, 3)), today = atoi(fa(v, 5)), sel = atoi(fa(v, 6));
			const char *marks = fa(v, 4);
			int rows = (first + nd + 6) / 7, CW = 118, CH = 96;
			o = card(win_body, 852, 84 + rows * CH);
			lv_obj_set_style_pad_all(o, 12, 0);
			snprintf(cal_ids[42], sizeof cal_ids[42], "%04d-%02d", m == 1 ? y - 1 : y, m == 1 ? 12 : m - 1);
			snprintf(cal_ids[43], sizeof cal_ids[43], "%04d-%02d", m == 12 ? y + 1 : y, m == 12 ? 1 : m + 1);
			for (int k = 0; k < 2; k++) {                  /* previous and next month */
				lv_obj_t *b = base(o);
				lv_obj_set_size(b, 56, 44);
				lv_obj_align(b, k ? LV_ALIGN_TOP_RIGHT : LV_ALIGN_TOP_LEFT, 0, 0);
				lv_obj_add_flag(b, LV_OBJ_FLAG_CLICKABLE);
				lv_obj_add_event_cb(b, su_cal, LV_EVENT_CLICKED, cal_ids[42 + k]);
				lv_obj_center(label(b, &i_28, C_TXT, k ? ICO_CHEVRON_RIGHT : ICO_ARROW_BACK));
			}
			l = label(o, &f_s20, C_TXT, "");
			lv_label_set_text_fmt(l, "%s %d", T(MON[(m + 11) % 12]), y);
			lv_obj_align(l, LV_ALIGN_TOP_MID, 0, 10);
			for (int d = 0; d < 7; d++) {
				l = label(o, &f_r14, C_TXT3, T(WD[d]));
				lv_obj_set_width(l, CW - 8);
				lv_obj_set_style_text_align(l, LV_TEXT_ALIGN_RIGHT, 0);
				lv_obj_set_pos(l, d * CW, 52);
			}
			lv_obj_t *cells[32] = { 0 };
			int shown[32] = { 0 };
			for (int d = 1; d <= nd && d <= 31; d++) {      /* the day boxes, like a desktop calendar */
				int cell = first + d - 1;
				lv_obj_t *c = base(o);
				cells[d] = c;
				lv_obj_set_size(c, CW - 4, CH - 4);
				lv_obj_set_pos(c, cell % 7 * CW, 76 + cell / 7 * CH);
				lv_obj_set_style_radius(c, 10, 0);
				lv_obj_set_style_bg_color(c, C(0xFFFFFF), 0);
				lv_obj_set_style_bg_opa(c, cell % 7 >= 5 ? 14 : 8, 0);
				if (d == sel) { lv_obj_add_style(c, &st_acc_bg, 0); lv_obj_set_style_bg_opa(c, 70, 0); }
				if (d == today) { lv_obj_set_style_border_width(c, 2, 0); lv_obj_set_style_border_color(c, C(acc), 0); }
				snprintf(cal_ids[d], sizeof cal_ids[d], "%04d-%02d-%02d", y, m, d);
				lv_obj_add_flag(c, LV_OBJ_FLAG_CLICKABLE);
				lv_obj_remove_flag(c, LV_OBJ_FLAG_SCROLLABLE);
				lv_obj_add_event_cb(c, su_cal, LV_EVENT_CLICKED, cal_ids[d]);
				l = label(c, &f_s16, d == today ? C_TXT : C_TXT2, "");
				lv_label_set_text_fmt(l, "%d", d);
				lv_obj_align(l, LV_ALIGN_TOP_RIGHT, -6, 3);
			}
			for (const char *s = fa(v, 7); *s;) {          /* the events: day|all-day|HH:MM|colour|title~... */
				int d = atoi(s), all = 0;
				char hm[8] = "", col[8] = "", title[40] = "";
				sscanf(s, "%*d|%d|%7[^|]|%7[^|]|%39[^~]", &all, hm, col, title);
				if (!hm[0] || hm[0] == '|') sscanf(s, "%*d|%d||%7[^|]|%39[^~]", &all, col, title), hm[0] = 0;
				if (d >= 1 && d <= 31 && cells[d] && shown[d] < 3) {
					lv_obj_t *ch = base(cells[d]);
					uint32_t cc = strtoul(col, NULL, 16);
					lv_obj_set_size(ch, CW - 10, 20);
					lv_obj_set_pos(ch, 3, 24 + shown[d] * 22);
					lv_obj_set_style_radius(ch, 5, 0);
					if (all) { lv_obj_set_style_bg_color(ch, C(cc), 0); lv_obj_set_style_bg_opa(ch, 110, 0); }
					else {
						lv_obj_t *dot = base(ch);
						lv_obj_set_size(dot, 6, 6);
						lv_obj_set_style_radius(dot, 3, 0);
						lv_obj_set_style_bg_color(dot, C(cc), 0);
						lv_obj_set_style_bg_opa(dot, LV_OPA_COVER, 0);
						lv_obj_align(dot, LV_ALIGN_LEFT_MID, 3, 0);
					}
					l = row1(ch, &f_r14, C_TXT, CW - (all ? 18 : 22));
					lv_label_set_text_fmt(l, "%s%s%s", hm, hm[0] ? " " : "", title);
					lv_obj_align(l, LV_ALIGN_LEFT_MID, all ? 4 : 12, 0);
					shown[d]++;
				}
				const char *n = strchr(s, '~');
				if (!n) break;
				s = n + 1;
			}
			const char *q = marks;                          /* more than three: +N */
			for (int d = 1; d <= nd && d <= 31 && q && *q; d++) {
				int n = atoi(q);
				if (n > shown[d] && shown[d]) {
					l = label(cells[d], &f_r14, C_TXT3, "");
					lv_label_set_text_fmt(l, "+%d", n - shown[d]);
					lv_obj_align(l, LV_ALIGN_TOP_LEFT, 6, 4);
				} else if (n && !shown[d]) {                  /* an old deckd without the titles: a dot */
					lv_obj_t *dot = base(cells[d]);
					lv_obj_set_size(dot, 8, 8);
					lv_obj_set_style_radius(dot, 4, 0);
					lv_obj_set_style_bg_color(dot, C(0xF87171), 0);
					lv_obj_set_style_bg_opa(dot, LV_OPA_COVER, 0);
					lv_obj_align(dot, LV_ALIGN_BOTTOM_MID, 0, -8);
				}
				q = strchr(q, ',');
				if (q) q++;
			}
		} else if (v->t == 'K') {
			o = card(win_body, 204, 104);
			lv_obj_set_style_pad_all(o, 16, 0);
			l = label(o, &i_28, col_icon(fa(v, 0)), icon_name(fa(v, 0)));
			l = row1(o, &f_r14, C_TXT2, 130);
			lv_label_set_text(l, fa(v, 1));
			lv_obj_align(l, LV_ALIGN_TOP_LEFT, 38, 6);
			l = row1(o, &f_s20, C_TXT, 172);
			lv_label_set_text(l, fa(v, 2));
			lv_obj_align(l, LV_ALIGN_BOTTOM_LEFT, 0, 0);
		} else if (v->t == 'M') {
			int p = atoi(fa(v, 2));
			o = base(win_body);
			lv_obj_set_size(o, 276, 78);
			label(o, &f_r16, C_TXT2, fa(v, 0));
			l = row1(o, &f_s20, C_TXT, 276);
			lv_label_set_text(l, fa(v, 1));
			lv_obj_set_pos(l, 0, 24);
			if (p >= 0) {
				int g = fa(v, 3)[0] == '1' ? 100 - p : p;
				l = bar(o, 256, 6, g > 90 ? C_KO : g > 75 ? C_AMBER : C_OK);
				lv_obj_set_pos(l, 0, 56);
				lv_bar_set_value(l, LV_MIN(p, 100), LV_ANIM_OFF);
			}
		} else if (v->t == 'S') {
			o = base(win_body);
			lv_obj_set_size(o, 852, 44);
			l = label(o, &f_s20, C_TXT, fa(v, 0));
			lv_obj_align(l, LV_ALIGN_BOTTOM_LEFT, 0, -4);
		} else if (v->t == 'R') {
			/* long values (disks, images) take the whole row */
			lv_point_t d;
			lv_text_get_size(&d, fa(v, 1), &f_s16, 0, 0, LV_COORD_MAX, LV_TEXT_FLAG_NONE);
			lv_point_t d0;
			lv_text_get_size(&d0, fa(v, 0), &f_r16, 0, 0, LV_COORD_MAX, LV_TEXT_FLAG_NONE);
			int broad = d.x > 270 || d0.x > 270;
			o = base(win_body);
			lv_obj_set_size(o, broad ? 852 : 276, 52);
			l = label(o, &f_r14, C_TXT2, fa(v, 0));
			l = row1(o, &f_s16, C_TXT, broad ? 852 : 276);
			lv_label_set_text(l, fa(v, 1));
			lv_obj_set_pos(l, 0, 20);
		} else if (v->t == 'V') {
			int on = fa(v, 4)[0] == '1', check = fa(v, 3)[0] == '1', ico = fa(v, 5)[0] != 0;
			o = base(win_body);
			lv_obj_set_size(o, 420, 58);
			lv_obj_set_style_radius(o, 14, 0);
			lv_obj_set_style_bg_color(o, C(0x2A3650), 0);
			lv_obj_set_style_bg_opa(o, on ? LV_OPA_COVER : 90, 0);
			if (ico) { l = label(o, &i_28, on ? C_TXT2 : C_TXT3, icon_name(fa(v, 5))); lv_obj_align(l, LV_ALIGN_LEFT_MID, 16, 0); }
			l = row1(o, &f_s20, on ? C_TXT : C_TXT3, 420 - (ico ? 60 : 18) - 50);
			lv_label_set_text(l, fa(v, 2));
			lv_obj_align(l, LV_ALIGN_LEFT_MID, ico ? 60 : 18, 0);
			if (check) { l = label(o, &i_28, C_TXT, ICO_CHECK_CIRCLE); accent_label(l, 1, 0); lv_obj_align(l, LV_ALIGN_RIGHT_MID, -14, 0); }
			if (on) { lv_obj_add_flag(o, LV_OBJ_FLAG_CLICKABLE); lv_obj_add_event_cb(o, su_voice, LV_EVENT_CLICKED, (void *)v); }
		} else if (v->t == 'Z') {
			const lv_image_dsc_t *im = deck_image(fa(v, 0));
			win_missing |= !im;
			o = base(win_body);
			lv_obj_set_size(o, 852, 420);
			lv_obj_set_style_radius(o, 18, 0);
			lv_obj_set_style_clip_corner(o, true, 0);
			lv_obj_set_style_bg_color(o, C(0x142233), 0);
			lv_obj_set_style_bg_opa(o, LV_OPA_COVER, 0);
			lv_obj_add_flag(o, LV_OBJ_FLAG_CLICKABLE);
			lv_obj_add_event_cb(o, su_map_tap, LV_EVENT_CLICKED, (void *)v);
			map_layer = base(o);
			lv_obj_set_size(map_layer, 1024, 640);
			lv_obj_remove_flag(map_layer, LV_OBJ_FLAG_CLICKABLE);
			if (im) lv_image_set_src(lv_image_create(map_layer), im);
			for (const char *s = fa(v, 5); *s;) {            /* the points of interest: x,y,colour;... */
				int px, py;
				unsigned col;
				if (sscanf(s, "%d,%d,%x", &px, &py, &col) == 3) {
					lv_obj_t *d = base(map_layer);
					lv_obj_set_size(d, 10, 10);
					lv_obj_set_pos(d, px - 5, py - 5);
					lv_obj_set_style_radius(d, 5, 0);
					lv_obj_set_style_bg_color(d, C(col), 0);
					lv_obj_set_style_bg_opa(d, LV_OPA_COVER, 0);
					lv_obj_set_style_border_color(d, C(0x0B1220), 0);
					lv_obj_set_style_border_width(d, 1, 0);
				}
				const char *n = strchr(s, ';');
				if (!n) break;
				s = n + 1;
			}
			int dx = -1, dy = -1;
			if (sscanf(fa(v, 4), "%d,%d", &dx, &dy) == 2 && dx >= 0) {
				lv_obj_t *d = base(map_layer);
				lv_obj_set_size(d, 24, 24);
				lv_obj_set_pos(d, dx - 12, dy - 12);
				lv_obj_set_style_radius(d, 12, 0);
				lv_obj_set_style_border_color(d, C(0xF87171), 0);
				lv_obj_set_style_border_width(d, 4, 0);
			}
			map_dir = lv_line_create(map_layer);
			lv_obj_set_style_line_width(map_dir, 5, 0);
			lv_obj_set_style_line_color(map_dir, C(0xFFFFFF), 0);
			lv_obj_set_style_line_rounded(map_dir, true, 0);
			map_me = base(map_layer);
			lv_obj_set_size(map_me, 22, 22);
			lv_obj_set_style_radius(map_me, 11, 0);
			lv_obj_set_style_bg_color(map_me, C(acc), 0);
			lv_obj_set_style_bg_opa(map_me, LV_OPA_COVER, 0);
			lv_obj_set_style_border_color(map_me, C(0xFFFFFF), 0);
			lv_obj_set_style_border_width(map_me, 3, 0);
			if (strcmp(map_key, fa(v, 0)) || map_x < 0) {    /* a new image: the player where it was composed */
				snprintf(map_key, sizeof map_key, "%s", fa(v, 0));
				map_x = atoi(fa(v, 1));
				map_y = atoi(fa(v, 2));
				map_h = atoi(fa(v, 3));
			}
			map_place();
			char z[3][16] = { "", "", "" };               /* zoom-|dest|nodest */
			sscanf(fa(v, 7), "%15[^|]|%15[^|]|%15s", z[0], z[1], z[2]);
			map_button(o, ICO_ADD, 14, fa(v, 6), 0);
			map_button(o, ICO_REMOVE, 80, z[0], 1);
			if (dx >= 0) map_button(o, ICO_CLOSE, 146, z[2], 2);
		} else if (v->t == 'I') {
			o = base(win_body);
			lv_obj_set_size(o, 852, 56);
			l = label(o, &f_s20, C_TXT, fa(v, 0));
			lv_obj_align(l, LV_ALIGN_LEFT_MID, 0, 0);
			l = lv_switch_create(o);
			lv_obj_set_size(l, 68, 38);
			lv_obj_align(l, LV_ALIGN_RIGHT_MID, -4, 0);
			lv_obj_set_ext_click_area(l, 10);
			lv_obj_set_style_bg_color(l, C(0x3A4966), LV_PART_MAIN);
			lv_obj_set_style_bg_opa(l, LV_OPA_TRANSP, LV_PART_INDICATOR);
			lv_obj_set_style_bg_color(l, C(acc), LV_PART_INDICATOR | LV_STATE_CHECKED);
			lv_obj_set_style_bg_opa(l, LV_OPA_COVER, LV_PART_INDICATOR | LV_STATE_CHECKED);
			lv_obj_set_style_radius(l, 19, LV_PART_MAIN);
			lv_obj_set_style_radius(l, 19, LV_PART_INDICATOR);
			lv_obj_set_style_radius(l, 19, LV_PART_KNOB);
			lv_obj_set_style_bg_color(l, C(0xFFFFFF), LV_PART_KNOB);
			lv_obj_set_style_pad_all(l, -4, LV_PART_KNOB);
			if (fa(v, 3)[0] == '1') lv_obj_add_state(l, LV_STATE_CHECKED);
			lv_obj_add_event_cb(l, su_switch, LV_EVENT_VALUE_CHANGED, (void *)v);
		} else {
			l = label(win_body, &f_r20, C_TXT2, fa(v, 0));
			lv_obj_set_width(l, 852);
			lv_label_set_long_mode(l, LV_LABEL_LONG_WRAP);
			lv_obj_set_style_pad_ver(l, 14, 0);
		}
	}
	if (win_page) {           /* as a page: no room for tabs and buttons that are not there */
		int s = lv_obj_get_child_count(win_cards) > 0, p = lv_obj_get_child_count(win_foot) > 0, y0 = lv_obj_get_child_count(win_head) ? 44 : 0;
		show(win_cards, s);
		show(win_foot, p);
		lv_obj_set_y(win_cards, y0);
		lv_obj_set_y(win_body, y0 + (s ? 52 : 0));
		lv_obj_set_height(win_body, PAGE_H - (y0 + (s ? 52 : 0)) - (p ? 88 : 0));
	}
	lv_obj_update_layout(win_body);
	lv_obj_scroll_to_y(win_body, y, LV_ANIM_OFF);
	lv_obj_update_layout(win_cards);
	lv_obj_scroll_to_x(win_cards, xs, LV_ANIM_OFF);
	pressable(win_box);
}

void ui_window_open(const char *k, const char *title)
{
	detail_logo = 0;
	int come_page = !strncmp(k, "wid:", 4) || !strncmp(k, "game:", 5) || !strncmp(k, "app:", 4) || !strncmp(k, "games:", 6) || !strncmp(k, "game_lib:", 9)
		|| !strncmp(k, "podcast:", 8) || !strncmp(k, "pod:", 4);
	win_reopens = 1;
	close_window(NULL);
	win_reopens = 0;
	snprintf(win_k, sizeof win_k, "%s", k);
	win_tab = 0;
	win.n = 0;
	win_page = come_page;
	if (come_page) {           /* a real page, with the back button: inside, the same parts as the window */
		detail_root = !strcmp(k, "games:") || !strcmp(k, "podcast:");
		if (detail_root) detail_since = !strcmp(k, "games:") ? P_GAMES : P_PODCAST;   /* from the detail, back returns to the library */
		else if (page != P_DETAIL) detail_since = page;
		snprintf(detail_title, sizeof detail_title, "%s", title);
		win_box = base(content[P_DETAIL]);
		lv_obj_set_size(win_box, PAGE_W, PAGE_H);
		win_head = base(win_box);
		lv_obj_set_size(win_head, PAGE_W, 40);
		lv_obj_set_flex_flow(win_head, LV_FLEX_FLOW_ROW);
		lv_obj_set_flex_align(win_head, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
		lv_obj_set_style_pad_column(win_head, 12, 0);
		win_cards = base(win_box);
		lv_obj_set_size(win_cards, PAGE_W, 49);
		lv_obj_set_flex_flow(win_cards, LV_FLEX_FLOW_ROW);
		scrolling(win_cards);
		lv_obj_set_scroll_dir(win_cards, LV_DIR_HOR);
		win_body = base(win_box);
		lv_obj_set_size(win_body, PAGE_W, PAGE_H);
		lv_obj_set_style_pad_hor(win_body, (PAGE_W - 852) / 2, 0);
		lv_obj_set_style_pad_bottom(win_body, 14, 0);
		lv_obj_set_style_pad_column(win_body, 12, 0);
		lv_obj_set_style_pad_row(win_body, 12, 0);
		lv_obj_set_flex_flow(win_body, LV_FLEX_FLOW_ROW_WRAP);
		scrolling(win_body);
		win_foot = base(win_box);
		lv_obj_set_size(win_foot, PAGE_W, 88);
		lv_obj_align(win_foot, LV_ALIGN_BOTTOM_LEFT, 0, 0);
		lv_obj_set_flex_flow(win_foot, LV_FLEX_FLOW_ROW);
		lv_obj_set_flex_align(win_foot, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
		lv_obj_set_style_pad_column(win_foot, 12, 0);
		ui_show_page(P_DETAIL);
		deck_command("window", k, "1");
		return;
	}
	win_box = base(lv_screen_active());   /* not lv_layer_top: there LVGL would also redraw the covered page */
	lv_obj_set_size(win_box, 1024, 600);
	lv_obj_set_style_bg_color(win_box, C(0), 0);
	lv_obj_set_style_bg_opa(win_box, 150, 0);
	lv_obj_add_flag(win_box, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_USER_1);
	lv_obj_add_event_cb(win_box, close_window, LV_EVENT_CLICKED, NULL);
	lv_obj_t *p = card(win_box, 904, 572);
	lv_obj_set_pos(p, 104, 14);                  /* glass like the other cards */
	lv_obj_set_style_pad_all(p, 0, 0);
	lv_obj_add_flag(p, LV_OBJ_FLAG_CLICKABLE);
	win_head = base(p);
	lv_obj_set_size(win_head, 800, 64);
	lv_obj_set_pos(win_head, 26, 6);
	lv_obj_set_flex_flow(win_head, LV_FLEX_FLOW_ROW);
	lv_obj_set_flex_align(win_head, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
	lv_obj_set_style_pad_column(win_head, 12, 0);
	label(win_head, &f_s26, C_TXT, title);
	lv_obj_t *x = rounded(p, 48, &i_28, ICO_CLOSE, close_window);
	lv_obj_align(x, LV_ALIGN_TOP_RIGHT, -16, 14);
	win_cards = base(p);
	lv_obj_set_size(win_cards, 902, 49);
	lv_obj_set_pos(win_cards, 0, 70);
	lv_obj_set_style_pad_hor(win_cards, 10, 0);
	lv_obj_set_flex_flow(win_cards, LV_FLEX_FLOW_ROW);
	scrolling(win_cards);
	lv_obj_set_scroll_dir(win_cards, LV_DIR_HOR);
	lv_obj_set_style_border_side(win_cards, LV_BORDER_SIDE_BOTTOM, 0);
	lv_obj_set_style_border_width(win_cards, 1, 0);
	lv_obj_set_style_border_color(win_cards, C(C_LINE), 0);
	win_body = base(p);
	lv_obj_set_size(win_body, 902, 356);   /* inside the border: if it sticks out by one pixel everything behind is redrawn */
	lv_obj_set_pos(win_body, 0, 122);
	lv_obj_set_style_pad_hor(win_body, 25, 0);
	lv_obj_set_style_pad_ver(win_body, 14, 0);
	lv_obj_set_style_pad_column(win_body, 12, 0);
	lv_obj_set_style_pad_row(win_body, 8, 0);
	lv_obj_set_flex_flow(win_body, LV_FLEX_FLOW_ROW_WRAP);
	scrolling(win_body);
	win_foot = base(p);
	lv_obj_set_size(win_foot, 902, 88);
	lv_obj_align(win_foot, LV_ALIGN_BOTTOM_LEFT, 0, 0);
	lv_obj_set_style_pad_hor(win_foot, 22, 0);
	lv_obj_set_flex_flow(win_foot, LV_FLEX_FLOW_ROW);
	lv_obj_set_flex_align(win_foot, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
	lv_obj_set_style_pad_column(win_foot, 12, 0);
	enter(p, 40, 180);
	pressable(win_box);
	if (strcmp(k, "wifi")) deck_command("window", k, "1");   /* the WiFi belongs to the box: page_wifi.c makes the window */
}

void ui_window_row(char **c, int n)
{
	win_t *f = &win_n;
	if (!strcmp(c[0], "DF")) {
		int nostra = win_box && n > 1 && !strcmp(c[1], win_k);
		if (nostra && f->n && !finger_down() && !lv_obj_is_scrolling(win_body) && (win_missing || win.n != f->n || win.np != f->np || memcmp(win.pool, f->pool, f->np))) {
			win = *f;
			win_show();
		}
		f->n = f->np = 0;
		return;
	}
	if (!strcmp(c[0], "DET")) f->n = f->np = 0;
	if (!strcmp(c[0], "DE")) {        /* an error does not wipe what is already shown */
		f->n = f->np = 0;
		if (win_box && !win.n) { lv_obj_clean(win_body); label(win_body, &f_r20, C_TXT2, n > 1 ? c[1] : ""); }
		return;
	}
	if (f->n >= WIN_ENTRIES) return;
	win_voice_t *v = &f->v[f->n];
	memset(v, 0, sizeof *v);
	v->t = !strcmp(c[0], "DET") ? 'H' : c[0][1];
	for (int i = 0; i < 8; i++) {
		const char *s = i + 1 < n ? c[i + 1] : "";
		size_t l = strlen(s) + 1;
		if (f->np + l > WIN_POOL) return;
		v->a[i] = f->np;
		memcpy(f->pool + f->np, s, l);
		f->np += l;
	}
	f->n++;
}
