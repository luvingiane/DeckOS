/* The Home tiles, in pages (they scroll). Each one shows a page, an app, a light, a server machine or a widget;
 * a long press changes it. deckd keeps the choice (S.home): "lights", ..., "app:id", "light:id", "guest:type:id", "wid:id";
 * "" = empty, it shows a + and tapping it picks one. */
static const struct { const char *k; int pg; uint32_t col; } TILE[] = {
	{ "lights", P_LIGHTS, C_AMBER }, { "server", P_SERVER, C_OK }, { "app", P_APP, 0x60A5FA }, { "screens", P_SCREENS, 0xF0ABFC },
	{ "ai", P_AI, 0x5EEAD4 }, { "pc", P_PC, 0x93C5FD }, { "audio", P_AUDIO, 0xFCA5A5 }, { "options", P_OPTIONS, 0x94A3B8 },
};
enum { N_TILE = sizeof TILE / sizeof *TILE };
static int tile_chosen;

static int tile_page(const char *k) { for (int i = 0; i < N_TILE; i++) if (!strcmp(TILE[i].k, k)) return i; return -1; }
static int tile_app(const char *k) { if (!strncmp(k, "app:", 4)) for (int i = 0; i < S.n_app; i++) if (!strcmp(S.app[i].id, k + 4)) return i; return -1; }
static int tile_light(const char *k) { if (!strncmp(k, "light:", 6)) for (int i = 0; i < S.n_lights; i++) if (!strcmp(S.lights[i].id, k + 6)) return i; return -1; }
static int tile_wid(const char *k) { if (!strncmp(k, "wid:", 4)) for (int i = 0; i < S.n_wid; i++) if (!strcmp(S.wid[i].id, k + 4)) return i; return -1; }
static const char *home_k(int i) { return i < S.n_home ? S.home[i] : ""; }     /* i: absolute slot, across all pages */
static int tile_guest(const char *k)
{
	char b[48];
	for (int i = 0; i < S.n_guest; i++) { snprintf(b, sizeof b, "guest:%s:%s", S.guest[i].kind, S.guest[i].id); if (!strcmp(b, k)) return i; }
	return -1;
}

/* icon or logo, value, name and row below; empty val = the name takes its place */
typedef struct { const char *ico, *logo; uint32_t col; char val[24], name[48], sub[64]; } tile_t;

static void tile_read(const char *k, int pc, tile_t *r)
{
	memset(r, 0, sizeof *r);
	if (!k[0]) { r->ico = ICO_ADD; r->col = C_TXT3; return; }
	int i = tile_page(k);
	if (i >= 0) {
		int n = 0;
		r->ico = ICONS[TILE[i].pg];
		if (TILE[i].pg == P_SCREENS) r->ico = ICO_BRIGHTNESS_6;
		r->col = TILE[i].col;
		snprintf(r->name, sizeof r->name, "%s", NAMES[TILE[i].pg]);
		switch (TILE[i].pg) {
		case P_LIGHTS:
			for (int j = 0; j < S.n_lights; j++) n += S.lights[j].on;
			if (pc && S.lights_ok) { snprintf(r->val, sizeof r->val, "%d", n); snprintf(r->sub, sizeof r->sub, "%s", n == 1 ? "light on" : "lights on"); }
			else { snprintf(r->val, sizeof r->val, "–"); snprintf(r->sub, sizeof r->sub, "not connected"); }
			break;
		case P_SERVER:
			for (int j = 0; j < S.n_guest; j++) n += !strcmp(S.guest[j].state, "running");
			if (pc && S.srv_ok) { snprintf(r->val, sizeof r->val, "%d", n); snprintf(r->sub, sizeof r->sub, "guests running"); }
			else { snprintf(r->val, sizeof r->val, "–"); snprintf(r->sub, sizeof r->sub, "unreachable"); }
			break;
		case P_APP:
			for (int j = 0; j < S.n_app; j++) n += S.app[j].active > 0;
			if (pc) snprintf(r->val, sizeof r->val, "%d", n); else snprintf(r->val, sizeof r->val, "–");
			snprintf(r->sub, sizeof r->sub, "%s", n == 1 ? "app open" : "apps open");
			break;
		case P_SCREENS: snprintf(r->val, sizeof r->val, "%d%%", S.box_brightness); snprintf(r->sub, sizeof r->sub, "brightness"); break;
		case P_AI:
			n = 101;
			for (int j = 0; j < S.n_lim; j++) if (S.lim[j].resta >= 0 && S.lim[j].resta < n) { n = S.lim[j].resta; snprintf(r->sub, sizeof r->sub, "left · %s %s", S.lim[j].chi, S.lim[j].name); }
			if (pc && n <= 100) snprintf(r->val, sizeof r->val, "%d%%", n);
			else { snprintf(r->val, sizeof r->val, "–"); snprintf(r->sub, sizeof r->sub, "limits not read"); }
			break;
		case P_PC:
			for (int j = 0; j < S.n_pc; j++) n += S.pc[j].alive;
			if (pc) snprintf(r->val, sizeof r->val, "%d", n); else snprintf(r->val, sizeof r->val, "–");
			snprintf(r->sub, sizeof r->sub, "%s", n == 1 ? "computer on" : "computers on");
			break;
		case P_AUDIO: snprintf(r->val, sizeof r->val, "%d%%", S.volume); snprintf(r->sub, sizeof r->sub, "%s", S.mute ? "mute" : S.output); break;
		default: snprintf(r->sub, sizeof r->sub, "%s", S.network);
		}
	} else if ((i = tile_app(k)) >= 0) {
		app_t *a = &S.app[i];
		r->ico = ICO_APPS; r->logo = a->logo; r->col = 0x60A5FA;
		snprintf(r->name, sizeof r->name, "%s", a->name);
		snprintf(r->sub, sizeof r->sub, "%s", a->active == 2 ? "in front" : a->active ? "open now" : "");
	} else if ((i = tile_light(k)) >= 0) {
		light_t *l = &S.lights[i];
		r->ico = ICO_LIGHTBULB; r->col = l->on ? C_AMBER : C_TXT3;
		snprintf(r->name, sizeof r->name, "%s", l->name);
		if (l->on && l->dimmer) snprintf(r->sub, sizeof r->sub, "%s · %d%%", l->room, l->bright);
		else snprintf(r->sub, sizeof r->sub, "%s · %s", l->room, T(l->on ? "on" : "off"));
	} else if ((i = tile_wid(k)) >= 0) {
		r->ico = icon_name(S.wid[i].ico); r->col = S.wid[i].col; r->logo = S.wid[i].logo;
		snprintf(r->val, sizeof r->val, "%s", S.wid[i].val);
		snprintf(r->name, sizeof r->name, "%s", S.wid[i].name);
		snprintf(r->sub, sizeof r->sub, "%s", S.wid[i].sub);
	} else if ((i = tile_guest(k)) >= 0) {
		guest_t *g = &S.guest[i];
		int su = !strcmp(g->state, "running");
		r->ico = ICO_DNS; r->logo = g->n_app ? g->app[0].logo : g->brand40; r->col = su ? C_OK : C_TXT3;
		snprintf(r->name, sizeof r->name, "%s", g->name);
		if (su) snprintf(r->sub, sizeof r->sub, "CPU %d%%", (g->cpu + 5) / 10); else snprintf(r->sub, sizeof r->sub, "%s", T("off"));
	} else {
		r->ico = ICO_LINK_OFF; r->col = C_TXT3;           /* removed, or not arrived yet */
		snprintf(r->name, sizeof r->name, "Unavailable");
	}
}

/* the name of tile i, already translated (for Settings) */
static const char *tile_name(int i, int pc)
{
	static char b[8][48];
	tile_t r;
	tile_read(home_k(i), pc, &r);
	snprintf(b[i], sizeof b[i], "%s", T(r.name[0] ? r.name : "–"));
	return b[i];
}

static void fill_tiles(int pc)
{
	static char signature[8][240];
	home_points_update();
	for (int i = 0; i < n_tile(); i++) {
		tile_t r;
		char b[240];
		int ab = slot_abs(i);
		const char *k = ab < 0 ? "" : home_k(ab);
		tile_read(k, pc, &r);
		const lv_image_dsc_t *d = r.logo && r.logo[0] ? deck_image(r.logo) : NULL;
		snprintf(b, sizeof b, "%s|%s|%s|%s|%x|%d", k, r.val, r.name, r.sub, (unsigned)r.col, d != NULL);
		if (!changed(signature[i], sizeof signature[i], b)) continue;
		lv_obj_t *q = home_tile[i];
		lv_obj_clean(q);
		if (!k[0]) { lv_obj_center(label(q, &i_40, C_TXT3, ICO_ADD)); continue; }   /* empty slot */
		/* the real space inside the tile: 212 in a row, 160 in the grid; in the small ones the name gets a smaller size */
		int iw = lv_obj_get_style_width(q, 0) - lv_obj_get_style_pad_left(q, 0) - lv_obj_get_style_pad_right(q, 0);
		int ih = lv_obj_get_style_height(q, 0) - lv_obj_get_style_pad_top(q, 0) - lv_obj_get_style_pad_bottom(q, 0);
		int bottom = ih < 140;      /* 2x3 and 2x4: small icon, value top right */
		const lv_font_t *fn = iw < 150 ? &f_s16 : &f_s20;
		if (d) {
			img_side(lv_image_create(q), d, bottom ? 28 : 40);   /* like the icons: 28 in the low tiles, 40 in the others */
		}
		else label(q, bottom ? &i_28 : &i_40, r.col, r.ico);
		if (r.val[0]) {
			lv_obj_t *v = row1(q, bottom ? &f_s26 : &f_b40, C_TXT, bottom ? iw - 40 : iw);
			lv_label_set_text(v, r.val);
			if (bottom) { lv_obj_set_style_text_align(v, LV_TEXT_ALIGN_RIGHT, 0); lv_obj_align(v, LV_ALIGN_TOP_RIGHT, 0, -4); }
			else lv_obj_align(v, LV_ALIGN_BOTTOM_LEFT, 0, -46);
		}
		lv_obj_t *n = label(q, fn, C_TXT, "");
		lv_obj_set_width(n, iw);
		lv_label_set_long_mode(n, LV_LABEL_LONG_DOT);
		lv_obj_set_height(n, lv_font_get_line_height(fn) * (r.val[0] || lv_text_get_width(T(r.name), strlen(T(r.name)), fn, 0) <= iw ? 1 : 2));
		lv_label_set_text(n, r.name);
		lv_obj_align(n, LV_ALIGN_BOTTOM_LEFT, 0, -20);
		lv_obj_t *s = row1(q, &f_r14, C_TXT2, iw);
		lv_label_set_text(s, r.sub);
		lv_obj_align(s, LV_ALIGN_BOTTOM_LEFT, 0, 0);
	}
}

/* ---- choice */
static void tile_put(lv_event_t *e)
{
	const char *k = lv_event_get_user_data(e);
	char n[4];
	snprintf(n, sizeof n, "%d", tile_chosen);
	while (S.n_home <= tile_chosen) S.home[S.n_home++][0] = 0;          /* immediate response; deckd confirms */
	snprintf(S.home[tile_chosen], sizeof S.home[0], "%s", k);
	deck_command("home", n, k);
	close_modal(NULL);
	ui_update(&S);
}
static void tile_free(lv_event_t *e) { free(lv_event_get_user_data(e)); }

static void tile_voice(lv_obj_t *l, const char *k)
{
	tile_t r;
	tile_read(k, 1, &r);
	if (!k[0]) { r.ico = ICO_CLOSE; r.col = C_TXT2; snprintf(r.name, sizeof r.name, "Leave empty"); }
	int here = !strcmp(k, home_k(tile_chosen));
	lv_obj_t *o = base(l);
	lv_obj_set_size(o, 330, 56);
	lv_obj_set_style_radius(o, 16, 0);
	if (here) lv_obj_add_style(o, &st_acc_tint, 0);
	else { lv_obj_set_style_bg_color(o, C(0xFFFFFF), 0); lv_obj_set_style_bg_opa(o, 14, 0); }
	lv_obj_add_flag(o, LV_OBJ_FLAG_CLICKABLE);
	char *my = strdup(k);
	lv_obj_add_event_cb(o, tile_put, LV_EVENT_CLICKED, my);
	lv_obj_add_event_cb(o, tile_free, LV_EVENT_DELETE, my);
	lv_obj_t *i = label(o, &i_28, r.col == C_TXT3 ? C_TXT2 : r.col, r.ico);
	lv_obj_align(i, LV_ALIGN_LEFT_MID, 14, 0);
	i = row1(o, &f_s16, C_TXT, 262);
	lv_label_set_text(i, r.name);
	lv_obj_align(i, LV_ALIGN_LEFT_MID, 56, 0);
}

static void tile_choose(int i)
{
	tile_chosen = i;
	lv_obj_t *c = open_modal("What to show here", NULL, 736);
	lv_obj_t *l = base(c);
	lv_obj_set_size(l, 680, 400);
	lv_obj_set_flex_flow(l, LV_FLEX_FLOW_ROW_WRAP);
	lv_obj_set_style_pad_row(l, 10, 0);
	lv_obj_set_style_pad_column(l, 20, 0);
	scrolling(l);
	char k[100];
	const char *T[] = { "Widget", "Pages", "Applications", "Lights", "Server" };
	for (int g = -1; g < 4; g++) {
		int n = g == -1 ? S.n_wid : g == 0 ? N_TILE : g == 1 ? S.n_app : g == 2 ? S.n_lights : S.n_guest;
		if (!n) continue;
		lv_obj_t *t = label(l, &f_s16, C_TXT2, T[g + 1]);
		lv_obj_set_width(t, 680);
		for (int j = 0; j < n; j++) {
			if (g == 0 && !configured(TILE[j].pg)) continue;
			if (g == -1) snprintf(k, sizeof k, "wid:%s", S.wid[j].id);
			else if (g == 0) snprintf(k, sizeof k, "%s", TILE[j].k);
			else if (g == 1) snprintf(k, sizeof k, "app:%s", S.app[j].id);
			else if (g == 2) snprintf(k, sizeof k, "light:%s", S.lights[j].id);
			else snprintf(k, sizeof k, "guest:%s:%s", S.guest[j].kind, S.guest[j].id);
			if (strcmp(k, "app:pip")) tile_voice(l, k);
		}
	}
	if (home_k(i)[0]) tile_voice(l, "");
	pressable(modal);
}

static void su_tile(lv_event_t *e)
{
	int i = slot_abs((int)(intptr_t)lv_event_get_user_data(e)), j;
	if (home_moved || i < 0) return;            /* it was a scroll, or the tile is under the call or the game */
	const char *k = home_k(i);
	if (lv_event_get_code(e) == LV_EVENT_LONG_PRESSED || !k[0]) { if (S.connected) tile_choose(i); return; }
	if ((j = tile_page(k)) >= 0) ui_show_page(TILE[j].pg);
	else if ((j = tile_wid(k)) >= 0) ui_window_open(k, S.wid[j].name);
	else if ((j = tile_app(k)) >= 0) tap_app(j, 0);
	else if ((j = tile_guest(k)) >= 0) ui_window_open(k, S.guest[j].name);
	else if ((j = tile_light(k)) >= 0) {
		S.lights[j].on = !S.lights[j].on;          /* immediate response, then the server confirms */
		deck_command("light", S.lights[j].id, S.lights[j].on ? "1" : "0");
		ui_update(&S);
	}
}
