/* The deck's pages: included by ui.c (shares its building blocks and state). */

/* with the finger on the screen the lists are not rebuilt: destroying the pressed element cancels the tap.
 * The signature stays old, so they are rebuilt at the first update after the release. */
static int finger_down(void)
{
	for (lv_indev_t *i = lv_indev_get_next(NULL); i; i = lv_indev_get_next(i))
		if (lv_indev_get_state(i) == LV_INDEV_STATE_PRESSED) return 1;
	return 0;
}

static int changed(char *signature, size_t n, const char *fresh)
{
	if (finger_down() && signature[0]) return 0;
	if (!strcmp(signature, fresh)) return 0;
	snprintf(signature, n, "%s", fresh);
	return 1;
}

#include "page_media.c"
#include "page_window.c"
#include "page_wifi.c"
#include "page_voice.c"
#include "page_ai.c"
#include "page_video.c"

/* ------------------------------------------------------------ Lights page */
static lv_obj_t *lu_grid, *lu_count, *lu_all;
static int lu_sel;

static void su_light(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	if (i < 0 || i >= S.n_lights) return;
	S.lights[i].on = !S.lights[i].on;  /* immediate response, then deckd confirms */
	deck_command("light", S.lights[i].id, S.lights[i].on ? "1" : "0");
	ui_update(&S);
}

static void su_bright_light(lv_event_t *e)
{
	lv_obj_t *s = lv_event_get_target(e);
	char v[8];
	snprintf(v, sizeof v, "%d", (int)lv_slider_get_value(s));
	if (lu_sel >= 0 && lu_sel < S.n_lights) deck_command("light_brightness", S.lights[lu_sel].id, v);
}

static void su_light_long(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	if (i < 0 || i >= S.n_lights || !S.lights[i].dimmer) return;
	lu_sel = i;
	lv_obj_t *c = open_modal(S.lights[i].name, "Brightness", 560);
	lv_obj_t *s = lv_slider_create(c);
	lv_obj_set_size(s, 504, 24);
	style_cursor(s);
	lv_obj_set_style_bg_color(s, C(C_AMBER), LV_PART_INDICATOR);
	lv_slider_set_value(s, S.lights[i].bright, LV_ANIM_OFF);
	lv_obj_add_event_cb(s, su_bright_light, LV_EVENT_RELEASED, NULL);
	lv_obj_t *b = button(c, 160, 52, 0xFFFFFF, 26, C_TXT, "Done");
	lv_obj_add_event_cb(b, close_modal, LV_EVENT_CLICKED, NULL);
}

static void su_all_off(lv_event_t *e)
{
	(void)e;
	confirm("Turn off all lights?", "Every light that is on in the house turns off.", "lights_all", "", "0", C_AMBER, "Shut down");
}

static void create_lights(lv_obj_t *p)
{
	lu_count = label(p, &f_r20, C_TXT2, "");
	lv_obj_set_pos(lu_count, 4, 14);
	lu_all = button(p, 190, 48, C_AMBER, 40, C_AMBER, "Turn all off");
	lv_obj_align(lu_all, LV_ALIGN_TOP_RIGHT, 0, 0);
	lv_obj_add_event_cb(lu_all, su_all_off, LV_EVENT_CLICKED, NULL);
	lu_grid = base(p);
	lv_obj_set_size(lu_grid, PAGE_W, PAGE_H - 64);
	lv_obj_set_pos(lu_grid, 0, 64);
	lv_obj_set_flex_flow(lu_grid, LV_FLEX_FLOW_ROW_WRAP);
	lv_obj_set_style_pad_row(lu_grid, 16, 0);
	lv_obj_set_style_pad_column(lu_grid, 16, 0);
	scrolling(lu_grid);
}

static void fill_lights(void)
{
	lv_obj_clean(lu_grid);
	int lit = 0;
	for (int i = 0; i < S.n_lights; i++) lit += S.lights[i].on;
	if (S.lights_ok) text_fmt(lu_count, lit ? "%d of %d on" : "All off · %d lights", lit ? lit : S.n_lights, S.n_lights);
	else text(lu_count, "");
	show(lu_all, S.lights_ok && lit);
	if (!S.lights_ok) {
		empty(lu_grid, ICO_LIGHTBULB, C_AMBER, "Lights not connected", S.lights_msg[0] ? S.lights_msg : "Waiting for Homebridge.");
		return;
	}
	for (int i = 0; i < S.n_lights; i++) {
		light_t *u = &S.lights[i];
		lv_obj_t *t = card(lu_grid, 289, 132);
		if (u->on) {
			lv_obj_set_style_bg_color(t, C(0x3A2A0B), 0);
			lv_obj_set_style_border_color(t, C(C_AMBER), 0);
			lv_obj_set_style_border_opa(t, 90, 0);
		}
		lv_obj_add_flag(t, LV_OBJ_FLAG_CLICKABLE);
		lv_obj_add_event_cb(t, su_light, LV_EVENT_SHORT_CLICKED, (void *)(intptr_t)i);
		lv_obj_add_event_cb(t, su_light_long, LV_EVENT_LONG_PRESSED, (void *)(intptr_t)i);
		lv_obj_t *ic = label(t, &i_40, u->on ? C_AMBER : C_TXT3, ICO_LIGHTBULB);
		lv_obj_set_pos(ic, -4, -4);
		lv_obj_t *n = row1(t, &f_s20, C_TXT, 249);
		lv_label_set_text(n, u->name);
		lv_obj_set_pos(n, 0, 52);
		char s2[64];
		if (u->dimmer && u->on) snprintf(s2, sizeof s2, "%s · %d%%", u->room, u->bright);
		else snprintf(s2, sizeof s2, "%s · %s", u->room, T(u->on ? "on" : "off"));
		lv_obj_t *s3 = label(t, &f_r16, u->on ? 0xFCD34D : C_TXT3, s2);
		lv_obj_set_pos(s3, 0, 78);
		if (u->dimmer && u->on) {
			lv_obj_t *bb = bar(t, 90, 6, C_AMBER);
			lv_obj_align(bb, LV_ALIGN_TOP_RIGHT, 0, 12);
			lv_bar_set_value(bb, u->bright, LV_ANIM_OFF);
		}
	}
}

/* ------------------------------------------------------------ Server page */
static lv_obj_t *sv_name, *sv_state, *sv_info, *sv_cpu, *sv_ram, *sv_cpu_l, *sv_ram_l, *sv_grid;

/* small "CPU 3%" indicator with a little bar, for the guest cards */
static void size(lv_obj_t *p, int x, const char *name, const char *val, int perc, uint32_t col)
{
	lv_obj_t *n = label(p, &f_r14, C_TXT3, name);
	lv_obj_set_pos(n, x, 0);
	lv_obj_t *v = label(p, &f_s16, C_TXT, val);
	lv_obj_set_pos(v, x, 18);
	if (perc >= 0) {
		lv_obj_t *b = bar(p, 110, 4, col);
		lv_obj_set_pos(b, x, 42);
		lv_bar_set_value(b, perc > 100 ? 100 : perc, LV_ANIM_OFF);
	}
}

static void logos(lv_obj_t *p, guest_t *g, int dim)
{
	for (int k = 0; k < g->n_app; k++) {
		const lv_image_dsc_t *d = deck_image(g->app[k].logo);
		lv_obj_t *o = base(p);
		lv_obj_set_size(o, dim, dim);
		if (d) { lv_obj_t *im = lv_image_create(o); lv_image_set_src(im, d); lv_obj_center(im); }
		else { lv_obj_t *l = label(o, &i_22, C_TXT2, ICO_DEPLOYED_CODE); lv_obj_center(l); }
		if (g->app[k].agg) {   /* update available: amber dot */
			lv_obj_t *pt = base(o);
			lv_obj_set_size(pt, 10, 10);
			lv_obj_set_style_radius(pt, 5, 0);
			lv_obj_set_style_bg_color(pt, C(C_AMBER), 0);
			lv_obj_set_style_bg_opa(pt, LV_OPA_COVER, 0);
			lv_obj_align(pt, LV_ALIGN_TOP_RIGHT, 2, -2);
		}
	}
}

static void su_guest(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	if (i < 0 || i >= S.n_guest) return;
	char k[64];
	snprintf(k, sizeof k, "guest:%s:%s", S.guest[i].kind, S.guest[i].id);
	ui_window_open(k, S.guest[i].name);
}

/* "Computers and servers": one scrolling column; first the computers with deckd, then the server with machines and containers */
static lv_obj_t *cs_col, *cs_pc_t, *sv_head, *pc_grid;
static void create_server(lv_obj_t *p)
{
	cs_col = base(p);
	lv_obj_set_size(cs_col, PAGE_W, PAGE_H);
	lv_obj_set_flex_flow(cs_col, LV_FLEX_FLOW_COLUMN);
	lv_obj_set_style_pad_row(cs_col, 14, 0);
	scrolling(cs_col);
	p = cs_col;
	cs_pc_t = label(p, &f_s20, C_TXT2, "Computer");
	pc_grid = base(p);
	lv_obj_set_size(pc_grid, PAGE_W, LV_SIZE_CONTENT);
	lv_obj_set_flex_flow(pc_grid, LV_FLEX_FLOW_ROW_WRAP);
	lv_obj_set_style_pad_row(pc_grid, 14, 0);
	lv_obj_set_style_pad_column(pc_grid, 14, 0);
	lv_obj_t *c = sv_head = card(p, PAGE_W, 112);
	lv_obj_t *ic = label(c, &i_40, C_OK, ICO_DNS);
	lv_obj_set_pos(ic, -2, 0);
	sv_name = label(c, &f_s26, C_TXT, "");
	lv_obj_set_pos(sv_name, 56, -2);
	sv_state = pill(c, C_OK, "online");
	lv_obj_align_to(sv_state, sv_name, LV_ALIGN_OUT_RIGHT_MID, 12, 0);
	sv_info = row1(c, &f_r16, C_TXT2, 420);
	lv_obj_set_pos(sv_info, 56, 34);
	lv_obj_t *l = label(c, &f_r14, C_TXT3, "CPU");
	lv_obj_set_pos(l, 500, 4);
	sv_cpu = bar(c, 270, 8, C_OK);
	lv_obj_set_pos(sv_cpu, 540, 9);
	sv_cpu_l = label(c, &f_s16, C_TXT, "");
	lv_obj_align(sv_cpu_l, LV_ALIGN_TOP_RIGHT, 0, 0);
	l = label(c, &f_r14, C_TXT3, "RAM");
	lv_obj_set_pos(l, 500, 40);
	sv_ram = bar(c, 270, 8, 0x38BDF8);
	lv_obj_set_pos(sv_ram, 540, 45);
	sv_ram_l = label(c, &f_s16, C_TXT, "");
	lv_obj_align(sv_ram_l, LV_ALIGN_TOP_RIGHT, 0, 36);

	sv_grid = base(p);
	lv_obj_set_size(sv_grid, PAGE_W, LV_SIZE_CONTENT);
	lv_obj_set_flex_flow(sv_grid, LV_FLEX_FLOW_ROW_WRAP);
	lv_obj_set_style_pad_row(sv_grid, 14, 0);
	lv_obj_set_style_pad_column(sv_grid, 14, 0);
}

static void fill_server(void)
{
	lv_obj_clean(sv_grid);
	if (!S.srv_ok) {
		char t[80];
		snprintf(t, sizeof t, T("%s unreachable"), name_srv());
		empty(sv_grid, ICO_CLOUD_OFF, C_KO, t, "Retrying every 10 seconds, on the LAN or via Tailscale.");
		return;
	}
	for (int i = 0; i < S.n_guest; i++) {
		guest_t *g = &S.guest[i];
		int on = !strcmp(g->state, "running");
		lv_obj_t *t = card(sv_grid, 443, on ? 150 : 84);
		lv_obj_set_style_pad_all(t, 16, 0);
		lv_obj_add_flag(t, LV_OBJ_FLAG_CLICKABLE);
		lv_obj_add_event_cb(t, su_guest, LV_EVENT_CLICKED, (void *)(intptr_t)i);
		const lv_image_dsc_t *d0 = deck_image(g->brand);
		lv_obj_t *ic;
		if (d0) { ic = lv_image_create(t); lv_image_set_src(ic, d0); if (!on) lv_obj_set_style_image_opa(ic, 90, 0); }
		else ic = label(t, &i_28, on ? C_OK : C_TXT3, !strcmp(g->kind, "qemu") ? ICO_DESKTOP_WINDOWS : ICO_DEPLOYED_CODE);
		lv_obj_set_pos(ic, -2, -2);
		lv_obj_t *n = row1(t, &f_s20, on ? C_TXT : C_TXT2, 230);
		lv_label_set_text(n, g->name);
		lv_obj_set_pos(n, 38, 0);
		char s[96], up[24];
		duration(up, sizeof up, g->uptime);
		if (on) snprintf(s, sizeof s, T("%s %s · %s · up %s"), !strcmp(g->kind, "qemu") ? "VM" : "CT", g->id, g->ip[0] ? g->ip : T("no IP"), up);
		else snprintf(s, sizeof s, T("%s %s · off%s%s"), !strcmp(g->kind, "qemu") ? "VM" : "CT", g->id, g->tag[0] ? " · " : "", g->tag);
		if (g->gpu[0]) { size_t l = strlen(s); snprintf(s + l, sizeof s - l, " · %s", g->gpu); }   /* the passed-through GPU */
		lv_obj_t *s3 = row1(t, &f_r14, C_TXT3, 400);
		lv_label_set_text(s3, s);
		lv_obj_set_pos(s3, 38, 26);
		lv_obj_t *lg = base(t);
		lv_obj_set_size(lg, 130, 28);
		lv_obj_align(lg, LV_ALIGN_TOP_RIGHT, 0, -4);
		lv_obj_set_flex_flow(lg, LV_FLEX_FLOW_ROW);
		lv_obj_set_flex_align(lg, LV_FLEX_ALIGN_END, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
		lv_obj_set_style_pad_column(lg, 6, 0);
		logos(lg, g, 28);
		if (!on) continue;
		lv_obj_t *m = base(t);
		lv_obj_set_size(m, 411, 48);
		lv_obj_set_pos(m, 0, 62);
		char v[32];
		int cpu = g->cpu / 10;
		if (g->cpu > 0 && cpu == 0) snprintf(v, sizeof v, "<1%%"); else snprintf(v, sizeof v, "%d%%", cpu);
		size(m, 0, "CPU", v, cpu, C_OK);
		snprintf(v, sizeof v, g->mem >= 1024 ? "%.1f GB" : "%.0f MB", g->mem >= 1024 ? g->mem / 1024.0 : (double)g->mem);
		size(m, 140, "Memory", v, g->maxmem ? g->mem * 100 / g->maxmem : -1, 0x38BDF8);
		if (g->disk >= 0) { snprintf(v, sizeof v, "%d%%", g->disk); size(m, 280, "Disk", v, g->disk, 0xA78BFA); }
		else size(m, 280, "Core", (snprintf(v, sizeof v, "%d", g->ncpu), v), -1, 0);
	}
}

/* ------------------------------------------------------------ the computers with deckd (in "Computers and servers") */

static void su_pc(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	if (i < 0 || i >= S.n_pc) return;
	char k[40];
	snprintf(k, sizeof k, "pc:%s", S.pc[i].id);
	ui_window_open(k, S.pc[i].name);
}

static void fill_pc(void)
{
	lv_obj_clean(pc_grid);
	for (int i = 0; i < S.n_pc; i++) {
		pc_t *p = &S.pc[i];
		lv_obj_t *t = card(pc_grid, 443, p->alive ? 176 : 92);
		const lv_image_dsc_t *d0 = deck_image(p->logo);
		lv_obj_t *l;
		if (d0) { l = lv_image_create(t); lv_image_set_src(l, d0); if (!p->alive) lv_obj_set_style_image_opa(l, 90, 0); }
		else l = label(t, &i_40, p->alive ? C_OK : C_TXT3, ICO_COMPUTER);
		lv_obj_set_pos(l, -2, -2);
		l = row1(t, &f_s26, p->alive ? C_TXT : C_TXT2, 330);
		lv_label_set_text(l, p->name);
		lv_obj_set_pos(l, 56, -6);
		char s[96], d[24];
		duration(d, sizeof d, p->uptime);
		if (p->alive) snprintf(s, sizeof s, T("%s · up %s"), p->so, d);
		else snprintf(s, sizeof s, T(p->last[0] ? "Off · seen %s" : "Off"), T(p->last));
		l = row1(t, &f_r16, C_TXT2, 340);
		lv_label_set_text(l, s);
		lv_obj_set_pos(l, 56, 26);
		lv_obj_add_flag(t, LV_OBJ_FLAG_CLICKABLE);         /* off: its card says when it was seen, and Turn on */
		lv_obj_add_event_cb(t, su_pc, LV_EVENT_CLICKED, (void *)(intptr_t)i);
		if (!p->alive) continue;
		lv_obj_t *m = base(t);
		lv_obj_set_size(m, 403, 48);
		lv_obj_set_pos(m, 0, 86);
		snprintf(s, sizeof s, "%d%%", p->cpu);
		size(m, 0, "CPU", s, p->cpu, C_OK);
		snprintf(s, sizeof s, "%.1f GB", p->mem / 1024.0);
		size(m, 140, "Memory", s, p->maxmem ? p->mem * 100 / p->maxmem : -1, 0x38BDF8);
		if (p->batt >= 0) { snprintf(s, sizeof s, "%d%%", p->batt); size(m, 280, "Battery", s, p->batt, p->batt < 15 ? C_KO : C_OK); }
		else if (p->temp >= 0) { snprintf(s, sizeof s, "%d °C", p->temp); size(m, 280, "Temperature", s, p->temp, C_AMBER); }
		else { snprintf(s, sizeof s, "%d%%", p->disk); size(m, 280, "Disk", s, p->disk, 0xA78BFA); }
	}
}

/* ------------------------------------------------------------ Apps page */
static lv_obj_t *ap_grid;

/* closed: it opens. Open, or with a long press: window with menu and functions */
static void tap_app(int i, int lengthy)
{
	if (i < 0 || i >= S.n_app) return;
	app_t *a = &S.app[i];
	if (!strncmp(a->id, "web:", 4)) { ui_app_open(a->id); return; }     /* web app: the PC's page here */
	if (!a->active && !lengthy) { deck_command("app_start", a->id, "1"); return; }
	char k[80];
	snprintf(k, sizeof k, "app:%s", a->id);
	ui_window_open(k, a->name);
}
static void fill_app(void);
static void after_fill(lv_obj_t *o);
static void su_app(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	if (ap_edit) { if (lv_event_get_code(e) != LV_EVENT_LONG_PRESSED && i < S.n_app) deck_command("app_remove", S.app[i].id, "1"); return; }
	tap_app(i, lv_event_get_code(e) == LV_EVENT_LONG_PRESSED);
}
static void su_ap_mod(lv_event_t *e)
{
	(void)e;
	ap_edit = !ap_edit;
	text(lv_obj_get_child(ap_mod_btn, 0), ap_edit ? "Done" : "Edit");
	fill_app();
	after_fill(ap_grid);
}
static void su_ap_more(lv_event_t *e) { (void)e; ui_window_open("app_aggiungi:", "Add an app"); }

static void create_app(lv_obj_t *p)
{
	ap_grid = base(p);
	lv_obj_set_size(ap_grid, PAGE_W, PAGE_H);
	lv_obj_set_flex_flow(ap_grid, LV_FLEX_FLOW_ROW_WRAP);
	lv_obj_set_style_pad_row(ap_grid, 14, 0);
	lv_obj_set_style_pad_column(ap_grid, 14, 0);
	scrolling(ap_grid);
}

static void chip_app(int i)
{
	app_t *a = &S.app[i];
	lv_obj_t *t = card(ap_grid, 214, 156);
	lv_obj_set_style_pad_all(t, 18, 0);
	lv_obj_add_flag(t, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_add_event_cb(t, su_app, LV_EVENT_SHORT_CLICKED, (void *)(intptr_t)i);
	lv_obj_add_event_cb(t, su_app, LV_EVENT_LONG_PRESSED, (void *)(intptr_t)i);
	if (a->active == 2 && !ap_edit) { lv_obj_set_style_border_color(t, C(acc), 0); lv_obj_set_style_border_width(t, 2, 0); lv_obj_set_style_border_opa(t, LV_OPA_COVER, 0); }
	const lv_image_dsc_t *d = deck_image(a->logo);
	if (d) { lv_obj_t *im = lv_image_create(t); img_side(im, d, 56); lv_obj_set_pos(im, 0, 0); }
	else label(t, &i_40, C_TXT2, ICO_APPS);
	if (ap_edit) {                  /* tapping removes it */
		lv_obj_t *x = rounded(t, 36, &i_22, ICO_REMOVE, NULL);
		lv_obj_set_style_bg_color(x, C(C_KO), 0);
		lv_obj_set_style_bg_opa(x, 200, 0);
		lv_obj_align(x, LV_ALIGN_TOP_RIGHT, 6, -6);
	} else if (a->active) {
		lv_obj_t *pt = base(t);
		lv_obj_set_size(pt, 12, 12);
		lv_obj_set_style_radius(pt, 6, 0);
		lv_obj_set_style_bg_color(pt, C(C_OK), 0);
		lv_obj_set_style_bg_opa(pt, LV_OPA_COVER, 0);
		lv_obj_align(pt, LV_ALIGN_TOP_RIGHT, 0, 4);
	}
	lv_obj_t *n = row1(t, &f_s16, C_TXT, 178);
	lv_label_set_text(n, a->name);
	lv_obj_align(n, LV_ALIGN_BOTTOM_LEFT, 0, -20);
	lv_obj_t *st = label(t, &f_r14, a->active ? C_OK : C_TXT3, a->active == 2 ? "In front" : a->active ? "Open" : "");
	lv_obj_align(st, LV_ALIGN_BOTTOM_LEFT, 0, 0);
}

/* at the top the open ones (even if they are not in the list), below the list chosen from the box */
static void fill_app(void)
{
	lv_obj_clean(ap_grid);
	int opens = 0;
	for (int i = 0; i < S.n_app; i++) opens += S.app[i].active > 0;
	if (opens && !ap_edit) {
		lv_obj_t *l = label(ap_grid, &f_s20, C_TXT2, "Running");
		lv_obj_set_width(l, PAGE_W);
		for (int i = 0; i < S.n_app; i++) if (S.app[i].active) chip_app(i);
	}
	lv_obj_t *l = label(ap_grid, &f_s20, C_TXT2, "Your apps");
	lv_obj_set_width(l, PAGE_W);
	for (int i = 0; i < S.n_app; i++) if (S.app[i].pinned) chip_app(i);
	if (ap_edit) {                   /* add: the list of apps installed on the PC */
		lv_obj_t *t = card(ap_grid, 214, 156);
		lv_obj_add_flag(t, LV_OBJ_FLAG_CLICKABLE);
		lv_obj_add_event_cb(t, su_ap_more, LV_EVENT_CLICKED, NULL);
		lv_obj_center(label(t, &i_40, C_TXT2, ICO_ADD));
	}
}

/* ------------------------------------------------------------ Screens page */
static lv_obj_t *sc_box, *sc_box_l, *sc_mon, *sc_mon_l, *sc_mon_sub, *sc_mon_c, *sc_lista;
static lv_obj_t *sc_m_sl[5], *sc_m_l[5];        /* with more monitors: "all" and one per monitor */

static void su_bright_m(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);      /* 0: all; then the monitors */
	int v = (int)lv_slider_get_value(lv_event_get_target(e));
	lv_label_set_text_fmt(sc_m_l[i], "%d%%", v);
	if (lv_event_get_code(e) != LV_EVENT_RELEASED) return;
	char t[8];
	snprintf(t, sizeof t, "%d", v);
	deck_command("monitor_brightness", i ? S.mon[i - 1].id : "", t);
}

static void fill_monitor(void)
{
	lv_obj_clean(sc_lista);
	for (int i = 0; i <= S.n_mon; i++) {
		lv_obj_t *c = card(sc_lista, 442, 104);
		lv_obj_set_style_pad_hor(c, 22, 0);
		lv_obj_set_style_pad_ver(c, 16, 0);
		lv_obj_t *l = label(c, i ? &i_28 : &i_28, i ? C_TXT2 : acc, i ? ICO_MONITOR : ICO_BRIGHTNESS_6);
		lv_obj_set_pos(l, -2, -2);
		l = row1(c, &f_s20, C_TXT, 280);
		lv_label_set_text(l, i ? S.mon[i - 1].name : T("All monitors"));
		lv_obj_set_pos(l, 40, 0);
		sc_m_l[i] = label(c, &f_s20, C_TXT, "");
		lv_obj_align(sc_m_l[i], LV_ALIGN_TOP_RIGHT, 0, 0);
		sc_m_sl[i] = lv_slider_create(c);
		lv_obj_set_size(sc_m_sl[i], 392, 14);
		lv_obj_align(sc_m_sl[i], LV_ALIGN_BOTTOM_LEFT, 2, -4);
		lv_slider_set_range(sc_m_sl[i], 5, 100);
		style_cursor(sc_m_sl[i]);
		lv_obj_set_ext_click_area(sc_m_sl[i], 16);
		lv_obj_add_event_cb(sc_m_sl[i], su_bright_m, LV_EVENT_VALUE_CHANGED, (void *)(intptr_t)i);
		lv_obj_add_event_cb(sc_m_sl[i], su_bright_m, LV_EVENT_RELEASED, (void *)(intptr_t)i);
	}
	pressable(sc_lista);
}

static void su_bright(lv_event_t *e)
{
	lv_obj_t *s = lv_event_get_target(e);
	int box = (s == sc_box);
	int v = (int)lv_slider_get_value(s);
	lv_label_set_text_fmt(box ? sc_box_l : sc_mon_l, "%d%%", v);
	if (lv_event_get_code(e) == LV_EVENT_RELEASED || box) {
		char t[8];
		snprintf(t, sizeof t, "%d", v);
		deck_command(box ? "box_brightness" : "monitor_brightness", "", t);
	}
}

static void su_off(lv_event_t *e) { (void)e; deck_command("screen_off", "", "1"); }

static lv_obj_t *card_bright(lv_obj_t *p, int x, const char *ico, const char *ttl, lv_obj_t **sub, lv_obj_t **sl, lv_obj_t **lb)
{
	lv_obj_t *c = card(p, 442, 300);
	lv_obj_set_pos(c, x, 0);
	lv_obj_set_style_pad_all(c, 26, 0);
	lv_obj_t *i = label(c, &i_40, C_TXT, ico);
	accent_label(i, 1, 0);
	lv_obj_set_pos(i, -2, -2);
	lv_obj_t *t = label(c, &f_s20, C_TXT, ttl);
	lv_obj_set_pos(t, 0, 56);
	*sub = row1(c, &f_r16, C_TXT2, 380);
	lv_obj_set_pos(*sub, 0, 84);
	*lb = label(c, &f_b72, C_TXT, "–");
	lv_obj_align(*lb, LV_ALIGN_TOP_RIGHT, 0, -14);
	*sl = lv_slider_create(c);
	lv_obj_set_size(*sl, 390, 22);
	lv_obj_align(*sl, LV_ALIGN_BOTTOM_LEFT, 0, -8);
	lv_slider_set_range(*sl, 5, 100);
	style_cursor(*sl);
	lv_obj_set_ext_click_area(*sl, 16);
	lv_obj_add_event_cb(*sl, su_bright, LV_EVENT_VALUE_CHANGED, NULL);
	lv_obj_add_event_cb(*sl, su_bright, LV_EVENT_RELEASED, NULL);
	return c;
}

static void create_screens(lv_obj_t *p)
{
	lv_obj_t *sub_box;
	card_bright(p, 0, ICO_BRIGHTNESS_6, "This screen", &sub_box, &sc_box, &sc_box_l);
	lv_label_set_text(sub_box, "");
	sc_mon_c = card_bright(p, 458, ICO_MONITOR, "Monitor", &sc_mon_sub, &sc_mon, &sc_mon_l);
	sc_lista = base(p);                     /* more monitors: one card each, scrolling, with "all" on top */
	lv_obj_set_size(sc_lista, 442, 300);
	lv_obj_set_pos(sc_lista, 458, 0);
	lv_obj_set_flex_flow(sc_lista, LV_FLEX_FLOW_COLUMN);
	lv_obj_set_style_pad_row(sc_lista, 12, 0);
	scrolling(sc_lista);
	lv_obj_add_flag(sc_lista, LV_OBJ_FLAG_HIDDEN);
	lv_obj_t *c = card(p, PAGE_W, 176);
	lv_obj_set_pos(c, 0, 332);
	lv_obj_set_style_pad_all(c, 26, 0);
	lv_obj_t *i = label(c, &i_40, C_TXT2, ICO_DARK_MODE);
	lv_obj_set_pos(i, -2, -2);
	lv_obj_t *t = label(c, &f_s20, C_TXT, "Turn off the deck screen");
	lv_obj_set_pos(t, 0, 56);
	lv_obj_t *s = label(c, &f_r16, C_TXT2, "It wakes up at the first touch.");
	lv_obj_set_pos(s, 0, 84);
	lv_obj_t *b = button(c, 200, 56, 0xFFFFFF, 30, C_TXT, "Turn off now");
	lv_obj_align(b, LV_ALIGN_RIGHT_MID, 0, 0);
	lv_obj_add_event_cb(b, su_off, LV_EVENT_CLICKED, NULL);
}

/* ------------------------------------------------------------ Settings page */
static lv_obj_t *op_network[3], *op_off[4], *op_network_l, *op_link, *op_info;
static const char *NETWORK_ID[3] = { "auto", "lan", "tailscale" };
static const char *NETWORK_TXT[3] = { "Automatica", "LAN", "Tailscale" };
static const int SPEGN_S[4] = { 30, 60, 300, 0 };
static const char *OFF_TXT[4] = { "30 s", "1 min", "5 min", "Never" };
static lv_obj_t *op_lang[2];
static const char *LANG_ID[2] = { "it", "en" };
static const char *LANG_TXT[2] = { "Italiano", "English" };

/* deckd saves it; when it comes back in the snapshot the deck restarts in the new language */
static void su_lang(lv_event_t *e) { deck_command("lang", "", LANG_ID[(int)(intptr_t)lv_event_get_user_data(e)]); }

static void su_network(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	snprintf(S.mode_network, sizeof S.mode_network, "%s", NETWORK_ID[i]);
	deck_command("mode_network", "", NETWORK_ID[i]);
	ui_update(&S);
}

static void su_shutdown(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	char v[8];
	snprintf(v, sizeof v, "%d", SPEGN_S[i]);
	S.shutdown_s = SPEGN_S[i];
	deck_command("shutdown", "", v);
	ui_update(&S);
}

static void su_restart(lv_event_t *e)
{
	(void)e;
	confirm("Restart the deck?", "The box restarts and the PC reloads it in a few minutes.", "restart_box", "", "1", C_AMBER, "Restart");
}

static lv_obj_t *segments(lv_obj_t *p, int n, const char **txt, lv_obj_t **out, lv_event_cb_t cb, int w)
{
	lv_obj_t *r = base(p);
	lv_obj_set_size(r, w, 48);
	lv_obj_set_style_radius(r, 24, 0);
	lv_obj_set_style_bg_color(r, C(0xFFFFFF), 0);
	lv_obj_set_style_bg_opa(r, 16, 0);
	lv_obj_set_style_pad_all(r, 4, 0);
	lv_obj_set_flex_flow(r, LV_FLEX_FLOW_ROW);
	lv_obj_set_style_pad_column(r, 4, 0);
	for (int i = 0; i < n; i++) {
		lv_obj_t *b = base(r);
		lv_obj_set_size(b, (w - 8 - 4 * (n - 1)) / n, 40);
		lv_obj_set_style_radius(b, 20, 0);
		lv_obj_add_flag(b, LV_OBJ_FLAG_CLICKABLE);
		lv_obj_add_event_cb(b, cb, LV_EVENT_CLICKED, (void *)(intptr_t)i);
		lv_obj_t *l = label(b, &f_s16, C_TXT2, txt[i]);
		lv_obj_center(l);
		out[i] = b;
	}
	return r;
}

static void mark(lv_obj_t **b, int n, int sel)
{
	for (int i = 0; i < n; i++) {
		if ((lv_obj_get_style_bg_opa(b[i], 0) == LV_OPA_COVER) == (i == sel)) continue;   /* already like this: no redraw */
		lv_obj_t *l = lv_obj_get_child(b[i], 0);
		if (i == sel) { lv_obj_add_style(b[i], &st_acc_bg, 0); lv_obj_set_style_bg_opa(b[i], LV_OPA_COVER, 0); lv_obj_set_style_text_color(l, C(0x0B1020), 0); }
		else { lv_obj_remove_style(b[i], &st_acc_bg, 0); lv_obj_set_style_bg_opa(b[i], LV_OPA_TRANSP, 0); lv_obj_set_style_text_color(l, C(C_TXT2), 0); }
	}
}

static lv_obj_t *voice(lv_obj_t *p, int y, int h, const char *ico, const char *ttl, lv_obj_t **sub)
{
	lv_obj_t *c = card(p, PAGE_W, h);
	lv_obj_set_pos(c, 0, y);
	lv_obj_set_style_pad_all(c, 18, 0);
	lv_obj_t *i = label(c, &i_28, C_TXT2, ico);
	lv_obj_set_pos(i, 0, 2);
	lv_obj_t *t = label(c, &f_s20, C_TXT, ttl);
	lv_obj_set_pos(t, 44, 0);
	*sub = row1(c, &f_r14, C_TXT3, 380);
	lv_obj_set_pos(*sub, 44, 28);
	return c;
}

/* Settings: sections one below the other, the page scrolls. Everything done elsewhere with a gesture has its place here. */
static lv_obj_t *op_pause[4], *op_page[N_PAGES], *op_background[2], *op_clock[2];
static const char *CLOCK_ID[2] = { "center", "bottom" };
static const char *CLOCK_TXT[2] = { "Centered", "At the bottom" };
static void su_clock(lv_event_t *e) { deck_command("clock", "", CLOCK_ID[(int)(intptr_t)lv_event_get_user_data(e)]); }
static const char *BACKGROUND_TXT[2] = { "On", "Off" };
/* Home and Audio: the cover's background (or the chosen one, when idle); the other pages and with no link: the chosen one.
 * Its images stay in the box even when it disconnects */
static void background_page(void)
{
	static char fixed[24];
	if (S.connected) snprintf(fixed, sizeof fixed, "%s", S.background_fixed);
	set_background(page_music() || !fixed[0] ? (S.connected ? S.background : "") : fixed);
}

static const char *GLASS_ID[3] = { "everywhere", "dock", "no" };
static const char *GLASS_TXT[3] = { "Ovunque", "Dock only", "Off" };
static lv_obj_t *op_glass[3];
static void su_glass(lv_event_t *e) { deck_command("glass_mode", "", GLASS_ID[(int)(intptr_t)lv_event_get_user_data(e)]); }

static void su_background(lv_event_t *e) { deck_command("background_si", "", lv_event_get_user_data(e) ? "0" : "1"); }
static const int PAUSE_S[4] = { 60, 300, 900, 0 };
static const int AIRPLAY_S[4] = { 300, 900, 1800, 0 };
static const char *AIRPLAY_TXT[4] = { "5 min", "15 min", "30 min", "Never" };
static lv_obj_t *op_airplay[4];
static void su_airplay(lv_event_t *e)
{
	char v[8];
	snprintf(v, sizeof v, "%d", AIRPLAY_S[(int)(intptr_t)lv_event_get_user_data(e)]);
	deck_command("airplay_s", "", v);
}
static const char *PAUSE_TXT[4] = { "1 min", "5 min", "15 min", "Never" };
static lv_obj_t *op_col, *op_disp[3], *op_wifi, *op_tile[8], *op_tile_l[8], *op_out, *op_out_rig;
static char op_out_signature[512], op_out_id[96];
static const char *DISP_ID[3] = { "row", "2x3", "2x4" };
static const char *DISP_TXT[3] = { "Row", "2×3", "2×4" };
static void tile_choose(int i);                                /* page_tiles.c */
static const char *tile_name(int i, int pc);

static void su_pause(lv_event_t *e)
{
	char v[8];
	snprintf(v, sizeof v, "%d", PAUSE_S[(int)(intptr_t)lv_event_get_user_data(e)]);
	deck_command("pause_s", "", v);
}

static void su_op_page(lv_event_t *e)
{
	int p = (int)(intptr_t)lv_event_get_user_data(e);
	deck_command("dock", KEY_PAGE[p], hidden(p) ? "1" : "0");
}

static void su_disp(lv_event_t *e) { deck_command("home_layout", "", DISP_ID[(int)(intptr_t)lv_event_get_user_data(e)]); }
static void su_open_wifi(lv_event_t *e) { (void)e; ui_wifi_open(); }
static void su_op_tile(lv_event_t *e) { if (S.connected) tile_choose((int)(intptr_t)lv_event_get_user_data(e)); }

static int name_output(const char *t)
{
	size_t n = strlen(t);
	if (n > 40 || strpbrk(t, "\t\n|")) { ui_alert("40 characters at most"); return 0; }
	deck_command("name_output", op_out_id, t);    /* empty: back to the system name */
	return 1;
}

static void su_rename(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	if (i >= S.n_outputs) return;
	snprintf(op_out_id, sizeof op_out_id, "%s", S.outputs[i].id);
	keyboard(T("Output name"), S.outputs[i].name, 0, name_output);
}

static lv_obj_t *op_section(lv_obj_t *col, const char *t)
{
	lv_obj_t *l = label(col, &f_s16, C_TXT, t);     /* white: over the background the gray disappeared */
	lv_obj_set_style_pad_top(l, 10, 0);
	lv_obj_set_style_pad_left(l, 4, 0);
	return l;
}

/* a card: icon, title, row below; the control goes on the right */
static lv_obj_t *op_voice(lv_obj_t *col, int h, const char *ico, const char *ttl, lv_obj_t **sub)
{
	lv_obj_t *c = card(col, PAGE_W - 8, h);
	lv_obj_set_style_pad_all(c, 18, 0);
	lv_obj_t *i = label(c, &i_28, C_TXT2, ico);
	lv_obj_set_pos(i, 0, 2);
	lv_obj_t *t = label(c, &f_s20, C_TXT, ttl);
	lv_obj_set_pos(t, 44, 0);
	*sub = row1(c, &f_r14, C_TXT2, 400);
	lv_obj_set_pos(*sub, 44, 28);
	return c;
}

static void create_options(lv_obj_t *p)
{
	lv_obj_t *col = op_col = base(p), *c, *s, *sub;
	lv_obj_set_size(col, PAGE_W, PAGE_H);
	lv_obj_set_flex_flow(col, LV_FLEX_FLOW_COLUMN);
	lv_obj_set_style_pad_row(col, 10, 0);
	lv_obj_set_style_pad_bottom(col, 24, 0);
	scrolling(col);
	lv_obj_set_scroll_dir(col, LV_DIR_VER);

	op_section(col, "Home");
	c = op_voice(col, 92, ICO_APPS, "Tile layout", &sub);
	lv_label_set_text(sub, "In a row under the player, or in a grid on the right");
	s = segments(c, 3, DISP_TXT, op_disp, su_disp, 330);
	lv_obj_align(s, LV_ALIGN_RIGHT_MID, 0, 0);
	c = op_voice(col, 150, ICO_TUNE, "Tiles", &sub);
	lv_label_set_text(sub, "The tiles on the first page");
	lv_obj_set_width(sub, PAGE_W - 90);
	lv_obj_t *r = base(c);
	lv_obj_set_size(r, PAGE_W - 44, 56);
	lv_obj_set_pos(r, 0, 62);
	lv_obj_set_flex_flow(r, LV_FLEX_FLOW_ROW);
	lv_obj_set_style_pad_column(r, 8, 0);
	for (int i = 0; i < 8; i++) {          /* up to 8 (2x4): they fit in one row */
		lv_obj_t *b = op_tile[i] = button(r, (PAGE_W - 44 - 7 * 8) / 8, 52, 0xFFFFFF, 20, C_TXT, "");
		op_tile_l[i] = lv_obj_get_child(b, 0);
		lv_obj_set_width(op_tile_l[i], (PAGE_W - 44 - 7 * 8) / 8 - 12);
		lv_label_set_long_mode(op_tile_l[i], LV_LABEL_LONG_DOT);
		lv_obj_set_style_text_align(op_tile_l[i], LV_TEXT_ALIGN_CENTER, 0);
		lv_obj_set_style_text_font(op_tile_l[i], &f_s16, 0);
		lv_obj_add_event_cb(b, su_op_tile, LV_EVENT_CLICKED, (void *)(intptr_t)i);
	}

	c = op_voice(col, 92, ICO_SCHEDULE, "Idle clock", &sub);
	lv_label_set_text(sub, "With tiles in a grid, when nothing is playing");
	s = segments(c, 2, CLOCK_TXT, op_clock, su_clock, 280);
	lv_obj_align(s, LV_ALIGN_RIGHT_MID, 0, 0);
	c = op_voice(col, 92, ICO_SCHEDULE, "Back to the clock", &sub);
	lv_label_set_text(sub, "When music has been paused or stopped for");
	s = segments(c, 4, PAUSE_TXT, op_pause, su_pause, 420);
	lv_obj_align(s, LV_ALIGN_RIGHT_MID, 0, 0);
	c = op_voice(col, 150, ICO_MENU, "Pages in the dock", &sub);
	lv_label_set_text(sub, "Tap to remove or bring them back; Home and Settings always stay");
	lv_obj_set_width(sub, PAGE_W - 90);
	r = base(c);
	lv_obj_set_size(r, PAGE_W - 44, 56);
	lv_obj_set_pos(r, 0, 62);
	lv_obj_set_flex_flow(r, LV_FLEX_FLOW_ROW);
	lv_obj_set_style_pad_column(r, 8, 0);
	for (int i = 0; i < N_PAGES; i++) {
		if (!KEY_PAGE[i][0] || i == P_AUDIO) continue;
		lv_obj_t *b = op_page[i] = button(r, 112, 52, 0xFFFFFF, 20, C_TXT, NAMES[i]);
		lv_obj_set_style_text_font(lv_obj_get_child(b, 0), &f_s16, 0);
		lv_obj_add_event_cb(b, su_op_page, LV_EVENT_CLICKED, (void *)(intptr_t)i);
	}

	op_section(col, "Network");
	c = op_voice(col, 92, ICO_WIFI, "Wi-Fi", &op_wifi);
	lv_obj_t *b = button(c, 150, 48, 0xFFFFFF, 30, C_TXT, "Networks");
	lv_obj_align(b, LV_ALIGN_RIGHT_MID, 0, 0);
	lv_obj_add_event_cb(b, su_open_wifi, LV_EVENT_CLICKED, NULL);
	c = op_voice(col, 92, ICO_LAN, "Connection", &op_link);
	lv_obj_set_width(op_link, PAGE_W - 90);
	c = op_voice(col, 92, ICO_ROUTER, "Route to the server", &op_network_l);
	s = segments(c, 3, NETWORK_TXT, op_network, su_network, 420);
	lv_obj_align(s, LV_ALIGN_RIGHT_MID, 0, 0);

	op_section(col, "Audio");
	c = op_voice(col, 92, ICO_AIRPLAY, "Release AirPlay", &sub);
	lv_label_set_text(sub, "Disconnect the iPhone from the receiver after idle for");
	s = segments(c, 4, AIRPLAY_TXT, op_airplay, su_airplay, 420);
	lv_obj_align(s, LV_ALIGN_RIGHT_MID, 0, 0);
	op_out = op_voice(col, 92, ICO_SPEAKER, "Audio outputs", &sub);
	lv_label_set_text(sub, "Tap an output to rename it");
	op_out_rig = base(op_out);
	lv_obj_set_size(op_out_rig, PAGE_W - 44, LV_SIZE_CONTENT);
	lv_obj_set_pos(op_out_rig, 0, 60);
	lv_obj_set_flex_flow(op_out_rig, LV_FLEX_FLOW_ROW_WRAP);
	lv_obj_set_style_pad_column(op_out_rig, 8, 0);
	lv_obj_set_style_pad_row(op_out_rig, 8, 0);

	op_section(col, "Screen");
	c = op_voice(col, 92, ICO_TIMER, "Auto screen off", &sub);
	lv_label_set_text(sub, "It wakes up at the first touch.");
	s = segments(c, 4, OFF_TXT, op_off, su_shutdown, 420);
	lv_obj_align(s, LV_ALIGN_RIGHT_MID, 0, 0);
	c = op_voice(col, 92, ICO_IMAGE, "Wallpaper", &sub);
	lv_label_set_text(sub, "Behind every page; on Home when nothing plays. Pick it in the hub, Box tab");
	s = segments(c, 2, BACKGROUND_TXT, op_background, su_background, 280);
	lv_obj_align(s, LV_ALIGN_RIGHT_MID, 0, 0);
	c = op_voice(col, 92, ICO_DARK_MODE, "Glass", &sub);
	lv_label_set_text(sub, "Cards and dock blur the wallpaper behind them");
	s = segments(c, 3, GLASS_TXT, op_glass, su_glass, 420);
	lv_obj_align(s, LV_ALIGN_RIGHT_MID, 0, 0);
	c = op_voice(col, 92, ICO_TRANSLATE, "Language", &sub);
	lv_label_set_text(sub, "");
	s = segments(c, 2, LANG_TXT, op_lang, su_lang, 280);
	lv_obj_align(s, LV_ALIGN_RIGHT_MID, 0, 0);

	op_section(col, "Deck");
	c = op_voice(col, 92, ICO_INFO, "Deck", &op_info);
	lv_obj_set_width(op_info, 560);
	b = button(c, 170, 48, C_AMBER, 40, C_AMBER, "Restart");
	lv_obj_align(b, LV_ALIGN_RIGHT_MID, 0, 0);
	lv_obj_add_event_cb(b, su_restart, LV_EVENT_CLICKED, NULL);
}

/* outputs rarely change: rebuilt only when the list changes */
static void fill_outputs_opt(void)
{
	char b[512] = "";
	int n = 0;
	for (int i = 0; i < S.n_outputs && i < 8; i++) n += snprintf(b + n, sizeof b - n > 0 ? sizeof b - n : 0, "%s|", S.outputs[i].name);
	if (!changed(op_out_signature, sizeof op_out_signature, b)) return;
	lv_obj_clean(op_out_rig);
	for (int i = 0; i < S.n_outputs && i < 8; i++) {
		lv_obj_t *p = button(op_out_rig, 200, 48, 0xFFFFFF, 20, C_TXT, "");
		lv_obj_t *l = lv_obj_get_child(p, 0);
		lv_obj_set_width(l, 180);
		lv_label_set_long_mode(l, LV_LABEL_LONG_DOT);
		lv_obj_set_style_text_align(l, LV_TEXT_ALIGN_CENTER, 0);
		lv_obj_set_style_text_font(l, &f_s16, 0);
		text_raw(l, S.outputs[i].name);
		lv_obj_add_event_cb(p, su_rename, LV_EVENT_CLICKED, (void *)(intptr_t)i);
	}
	lv_obj_update_layout(op_out_rig);
	lv_obj_set_height(op_out, 60 + 18 * 2 + LV_MAX(0, lv_obj_get_height(op_out_rig)));
	pressable(op_out);
}

/* ------------------------------------------------------------ struttura */
static void after_fill(lv_obj_t *o) { pressable(o); }

#include "page_tiles.c"

/* emoji: image font after the Japanese fonts (genfont.py); deckd sends the images (e<code>_<height>) */
lv_font_t f_emo18, f_emo26;
static const void *emoji_img(const lv_font_t *f, uint32_t u, uint32_t after, int32_t *oy, void *ud)
{
	(void)f; (void)after;
	char k[24];
	int h = (int)(intptr_t)ud;
	snprintf(k, sizeof k, "e%x_%d", (unsigned)u, h);
	*oy = -h / 7;                          /* just below the baseline, like the letters */
	return deck_image(k);
}

void ui_create(void)
{
	{
		lv_font_t *e = lv_imgfont_create(18, emoji_img, (void *)18);
		if (e) f_emo18 = *e;
		e = lv_imgfont_create(26, emoji_img, (void *)26);
		if (e) f_emo26 = *e;
	}
	/* no opa/transform: on the C906 without a GPU they force layer rendering, very slow */
	static const lv_style_prop_t props[] = { LV_STYLE_BG_COLOR, LV_STYLE_BG_OPA, 0 };
	lv_style_transition_dsc_init(&trans, props, lv_anim_path_ease_out, 110, 0, NULL);
	wifi_create();
	lv_style_init(&st_pressed);
	lv_style_set_bg_color(&st_pressed, C(0x3A4966));
	lv_style_set_bg_opa(&st_pressed, 230);
	lv_style_set_transition(&st_pressed, &trans);
	lv_style_init(&st_card);
	lv_style_set_bg_color(&st_card, lv_color_mix(C(acc), C(C_CARD), 20));
	lv_style_set_bg_opa(&st_card, LV_OPA_COVER);
	lv_style_init(&st_acc_bg);
	lv_style_set_bg_color(&st_acc_bg, C(acc));
	lv_style_init(&st_acc_txt);
	lv_style_set_text_color(&st_acc_txt, C(acc));
	lv_style_init(&st_acc_ind);
	lv_style_set_bg_color(&st_acc_ind, C(acc));
	lv_style_set_bg_opa(&st_acc_ind, LV_OPA_COVER);
	lv_style_init(&st_acc_tint);
	lv_style_set_bg_color(&st_acc_tint, C(acc));
	lv_style_set_bg_opa(&st_acc_tint, 46);

	lv_obj_t *scr = lv_screen_active();
	lv_obj_remove_flag(scr, LV_OBJ_FLAG_SCROLLABLE);
	lv_obj_set_style_bg_color(scr, C(C_BG1), 0);
	lv_obj_set_style_bg_grad_color(scr, C(C_BG2), 0);
	lv_obj_set_style_bg_grad_dir(scr, LV_GRAD_DIR_VER, 0);
	lv_obj_set_style_bg_opa(scr, LV_OPA_COVER, 0);

	/* background from the cover: two images for the fade between one track and the next */
	for (int i = 0; i < 2; i++) {
		background[i] = lv_image_create(scr);
		lv_obj_set_pos(background[i], 0, 0);
		lv_obj_add_flag(background[i], LV_OBJ_FLAG_HIDDEN);
	}

	/* dock: icons only; time and network at the bottom */
	lv_obj_t *dock = dock_box = base(scr);
	lv_obj_set_size(dock, DOCK_W, DOCK_H);
	lv_obj_set_pos(dock, DOCK_X, DOCK_Y);
	lv_obj_set_style_radius(dock, 26, 0);
	glass(dock, 1);
	for (int i = 0; i < N_PAGES; i++) {
		lv_obj_t *b = base(dock);
		lv_obj_set_size(b, 56, 52);
		lv_obj_set_style_radius(b, 18, 0);
		lv_obj_add_flag(b, LV_OBJ_FLAG_CLICKABLE);
		lv_obj_set_ext_click_area(b, 4);
		lv_obj_add_event_cb(b, su_nav, LV_EVENT_CLICKED, (void *)(intptr_t)i);
		nav_btn[i] = b;
		nav_ico[i] = label(b, &i_28, C_TXT3, ICONS[i]);
		lv_obj_center(nav_ico[i]);
	}
	lv_obj_t *sep = base(dock);
	lv_obj_set_size(sep, 36, 1);
	lv_obj_set_style_bg_color(sep, C(0xFFFFFF), 0);
	lv_obj_set_style_bg_opa(sep, 24, 0);
	lv_obj_align(sep, LV_ALIGN_TOP_MID, 0, 72);
	dock_now = label(dock, &f_s20, C_TXT, "--:--");
	lv_obj_align(dock_now, LV_ALIGN_TOP_MID, 0, 12);
	dock_network = label(dock, &i_22, C_TXT3, ICO_LINK_OFF);
	lv_obj_align(dock_network, LV_ALIGN_TOP_MID, -15, 41);
	lv_obj_set_style_text_color(dock_network, C(C_TXT2), 0);
	lv_obj_add_flag(dock_network, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_set_ext_click_area(dock_network, 14);
	lv_obj_add_event_cb(dock_network, su_icon_network, LV_EVENT_CLICKED, NULL);
	/* left: where the box goes online from, right: Tailscale: nine dots, the T ones lit only if it is connected */
	dock_ts = base(dock);
	lv_obj_set_size(dock_ts, 21, 21);
	lv_obj_align(dock_ts, LV_ALIGN_TOP_MID, 15, 42);
	for (int i = 0; i < 9; i++) {
		lv_obj_t *p = base(dock_ts);
		lv_obj_set_size(p, 5, 5);
		lv_obj_set_pos(p, i % 3 * 8, i / 3 * 8);
		lv_obj_set_style_radius(p, 3, 0);
		lv_obj_set_style_bg_color(p, C(C_TXT2), 0);
		lv_obj_set_style_bg_opa(p, i / 3 == 1 || i == 7 ? LV_OPA_COVER : 80, 0);
	}
	arrange_dock();

	/* header: title and, if needed, the PC-off notice */
	title = label(scr, &f_s26, C_TXT, "");
	lv_obj_set_pos(title, PAGE_X + 4, 24);
	ap_mod_btn = button(scr, 140, 44, 0xFFFFFF, 30, C_TXT, "Edit");   /* top right, only on the Apps page */
	lv_obj_set_pos(ap_mod_btn, PAGE_X + PAGE_W - 140, 16);
	lv_obj_set_style_text_font(lv_obj_get_child(ap_mod_btn, 0), &f_s16, 0);
	lv_obj_add_event_cb(ap_mod_btn, su_ap_mod, LV_EVENT_CLICKED, NULL);
	lv_obj_add_flag(ap_mod_btn, LV_OBJ_FLAG_HIDDEN);
	detail_via = rounded(scr, 48, &i_28, ICO_ARROW_BACK, su_detail_via);
	detail_img = lv_image_create(scr);
	lv_obj_set_y(detail_img, 16);
	lv_obj_add_flag(detail_img, LV_OBJ_FLAG_HIDDEN);
	lv_obj_set_pos(detail_via, PAGE_X, 14);
	lv_obj_add_flag(detail_via, LV_OBJ_FLAG_HIDDEN);
	alert = base(scr);
	lv_obj_set_size(alert, LV_SIZE_CONTENT, 36);
	lv_obj_set_style_pad_hor(alert, 14, 0);
	lv_obj_set_style_radius(alert, 18, 0);
	lv_obj_set_style_bg_color(alert, C(C_AMBER), 0);
	lv_obj_set_style_bg_opa(alert, 44, 0);
	lv_obj_set_flex_flow(alert, LV_FLEX_FLOW_ROW);
	lv_obj_set_flex_align(alert, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
	lv_obj_set_style_pad_column(alert, 8, 0);
	label(alert, &i_22, C_AMBER, ICO_LINK_OFF);
	alert_lbl = label(alert, &f_s16, C_AMBER, "");
	lv_obj_align(alert, LV_ALIGN_TOP_RIGHT, -12, 22);

	/* pages: the content, and for those that depend on the PC a "PC off" card */
	for (int i = 0; i < N_PAGES; i++) {
		pg[i] = base(scr);
		lv_obj_set_size(pg[i], PAGE_W, PAGE_H);
		lv_obj_set_pos(pg[i], PAGE_X, PAGE_Y);
		lv_obj_add_flag(pg[i], LV_OBJ_FLAG_HIDDEN);
		content[i] = base(pg[i]);
		lv_obj_set_size(content[i], PAGE_W, PAGE_H);
		if (FULL[i]) {
			lv_obj_set_size(pg[i], 1024, 600);
			lv_obj_set_pos(pg[i], 0, 0);
			lv_obj_set_size(content[i], 1024, 600);
		}
	}
	lv_obj_move_foreground(dock);
	lv_obj_move_foreground(alert);
	create_home(content[P_HOME]);
	create_audio(content[P_AUDIO]);
	create_lights(content[P_LIGHTS]);
	create_server(content[P_SERVER]);
	create_app(content[P_APP]);
	ai_p = content[P_AI];
	create_screens(content[P_SCREENS]);
	create_options(content[P_OPTIONS]);
	for (int i = 0; i < N_PAGES; i++) {
		if (!SERVE_PC[i]) continue;
		senza_pc[i] = empty(pg[i], ICO_LINK_OFF, C_AMBER, "", "");
		lv_obj_add_flag(senza_pc[i], LV_OBJ_FLAG_HIDDEN);
	}
	pressable(scr);

	update_nav();
	ui_minute();
	enter(pg[page], 24, 260);
}

/* short message at the bottom, on top of everything */
static lv_obj_t *msg;
static void via_msg(lv_timer_t *t) { (void)t; if (msg) lv_obj_delete(msg); msg = NULL; }
void ui_alert(const char *t)
{
	static lv_timer_t *tm;
	if (tm) lv_timer_delete(tm);
	via_msg(NULL);
	msg = base(lv_layer_top());
	lv_obj_set_size(msg, LV_SIZE_CONTENT, 56);
	lv_obj_set_style_pad_hor(msg, 26, 0);
	lv_obj_set_style_radius(msg, 28, 0);
	lv_obj_set_style_bg_color(msg, C(0x2A3650), 0);
	lv_obj_set_style_bg_opa(msg, LV_OPA_COVER, 0);
	lv_obj_align(msg, LV_ALIGN_BOTTOM_MID, 44, -28);
	lv_obj_center(label(msg, &f_s20, C_TXT, t));
	enter(msg, 40, 180);
	tm = lv_timer_create(via_msg, 3500, NULL);
	lv_timer_set_auto_delete(tm, false);
	lv_timer_set_repeat_count(tm, 1);
}

static void anim_scroll(void *o, int32_t v) { lv_obj_scroll_to_y(o, v, LV_ANIM_OFF); }
void ui_options_in_bottom(void) { ui_show_page(P_OPTIONS); lv_obj_scroll_to_y(op_col, LV_COORD_MAX, LV_ANIM_OFF); }

void ui_test_scroll(void)
{
	lv_obj_t *o = win_box ? win_body : page == P_SERVER ? cs_col : page == P_APP ? ap_grid : page == P_OPTIONS ? op_col : NULL;
	if (!o) return;
	lv_anim_t a;
	lv_anim_init(&a);
	lv_anim_set_var(&a, o);
	lv_anim_set_values(&a, 0, lv_obj_get_scroll_y(o) + lv_obj_get_scroll_bottom(o));
	lv_anim_set_duration(&a, 1250);
	lv_anim_set_playback_duration(&a, 1250);
	lv_anim_set_repeat_count(&a, 4);
	lv_anim_set_exec_cb(&a, anim_scroll);
	lv_anim_start(&a);
}

void ui_minute(void)
{
	char now[8], data[48];
	deck_now(now, sizeof now, data, sizeof data);
	text(dock_now, now);
	text(EC.now, now); text(EA.now, now);
	text(EC.data, data); text(EA.data, data);
}


void ui_update(const state_t *s)
{
	if (s != &S) { S = *s; pos_tick = lv_tick_get(); }
	static char signature_lights[2048], signature_guest[4096], signature_app[1024];
	char b[4096];
	int pc = S.connected;

	/* accent and background follow the cover */
	set_accent(S.accent ? S.accent : C_ACC0);
	background_page();
	{	/* the glass is redrawn when its image changes (or arrives), or when the video starts below */
		static const void *v0, *t0;
		static int below0;
		char k[28];
		snprintf(k, sizeof k, "v%s", S.glass);
		const void *v = S.glass[0] ? deck_image(k) : NULL;
		k[0] = 't';
		const void *t = S.glass[0] ? deck_image(k) : NULL;
		if (v != v0 || t != t0 || video_below() != below0) { lv_obj_invalidate(dock_box); lv_obj_invalidate(home_p); }
		v0 = v; t0 = t; below0 = video_below();
	}

	arrange_dock();
	/* dock: network */
	text(dock_network, S.wifi ? ICO_WIFI : pc ? ICO_LAN : ICO_LINK_OFF);
	int ts = (pc || S.wifi) && S.ts > 0;
	show(dock_ts, S.ts >= 0);
	lv_obj_align(dock_network, LV_ALIGN_TOP_MID, S.ts >= 0 ? -15 : 0, 41);
	for (int i = 0; i < 9; i++) {
		lv_obj_t *p = lv_obj_get_child(dock_ts, i);
		int o = ts && (i / 3 == 1 || i == 7) ? LV_OPA_COVER : 70;
		if (lv_obj_get_style_bg_opa(p, 0) != o) lv_obj_set_style_bg_opa(p, o, 0);
	}

	if (!video_below()) ui_video_only(0);           /* PiP closed while it was being watched */
	if (!pc) close_window(NULL);
	/* without the PC: notice at the top and the pages that depend on the PC replaced */
	show(alert, !pc);
	text_fmt(alert_lbl, "%s off · limited features", name_pc());
	for (int i = 0; i < N_PAGES; i++) {
		if (!SERVE_PC[i]) continue;
		show(content[i], pc);
		show(senza_pc[i], !pc);
		lv_obj_t *t = lv_obj_get_child(senza_pc[i], 1), *m = lv_obj_get_child(senza_pc[i], 2);
		text_fmt(t, "%s is off", name_pc());
		text(m, "The deck goes online through the PC: when it comes back, audio, lights, server and apps return by themselves.");
	}

	update_media(pc);
	update_voice(pc);
	update_ai();

	/* lights */
	snprintf(b, sizeof b, "L%d|%s|", S.lights_ok, S.lights_msg);
	for (int i = 0; i < S.n_lights; i++) { size_t l = strlen(b); snprintf(b + l, sizeof b - l, "%s%d%d|", S.lights[i].id, S.lights[i].on, S.lights[i].bright); }
	if (changed(signature_lights, sizeof signature_lights, b)) { fill_lights(); after_fill(lu_grid); }

	/* server: the cards are rebuilt when something visible changes (not at every tenth of CPU) */
	text(sv_name, name_srv());
	lv_obj_align_to(sv_state, sv_name, LV_ALIGN_OUT_RIGHT_MID, 12, 0);
	text(lv_obj_get_child(sv_state, 0), S.srv_ok ? "online" : "offline");
	if (!lv_color_eq(lv_obj_get_style_text_color(lv_obj_get_child(sv_state, 0), 0), C(S.srv_ok ? C_OK : C_KO))) {
		lv_obj_set_style_text_color(lv_obj_get_child(sv_state, 0), C(S.srv_ok ? C_OK : C_KO), 0);
		lv_obj_set_style_bg_color(sv_state, C(S.srv_ok ? C_OK : C_KO), 0);
	}
	if (S.srv_ver[0]) text_fmt(sv_info, "Proxmox VE %s · %d cores · %d GB · up %s", S.srv_ver, S.srv_core, S.srv_ram_tot, S.srv_uptime[0] ? T(S.srv_uptime) : "–");
	else text_fmt(sv_info, "%d cores · %d GB · up %s", S.srv_core, S.srv_ram_tot, S.srv_uptime[0] ? T(S.srv_uptime) : "–");
	lv_bar_set_value(sv_cpu, S.srv_cpu, LV_ANIM_ON);
	lv_bar_set_value(sv_ram, S.srv_mem, LV_ANIM_ON);
	text_fmt(sv_cpu_l, "%d%%", S.srv_cpu);
	text_fmt(sv_ram_l, "%d%%", S.srv_mem);
	snprintf(b, sizeof b, "G%d|", S.srv_ok);
	for (int i = 0; i < S.n_guest; i++) {
		guest_t *g = &S.guest[i];
		size_t l = strlen(b);
		snprintf(b + l, sizeof b - l, "%s%s%s%d%d%d%d%d|", g->id, g->state, g->ip, g->cpu / 20, g->mem / 16, g->disk, g->uptime / 3600, deck_image(g->brand) != NULL);
		for (int k = 0; k < g->n_app; k++) { l = strlen(b); snprintf(b + l, sizeof b - l, "%s%d%d,", g->app[k].logo, g->app[k].agg, deck_image(g->app[k].logo) != NULL); }
	}
	if (changed(signature_guest, sizeof signature_guest, b)) { fill_server(); after_fill(sv_grid); }
	show(sv_head, S.srv_conf); show(sv_grid, S.srv_conf);
	show(cs_pc_t, S.n_pc > 0); show(pc_grid, S.n_pc > 0);

	/* computer */
	snprintf(b, sizeof b, "K%d|", S.n_pc);
	for (int i = 0; i < S.n_pc; i++) { pc_t *p = &S.pc[i]; size_t l = strlen(b); snprintf(b + l, sizeof b - l, "%s%s%d%s%d%d%d%d%d,%d,%d|", p->id, p->name, p->alive, p->last, p->cpu, p->mem / 100, p->disk, p->temp, p->uptime / 60, p->batt, deck_image(p->logo) != NULL); }
	static char signature_pc[1024];
	if (changed(signature_pc, sizeof signature_pc, b)) { fill_pc(); after_fill(pc_grid); }

	/* app */
	snprintf(b, sizeof b, "A%d%d|", S.n_app, ap_edit);
	for (int i = 0; i < S.n_app; i++) { size_t l = strlen(b); snprintf(b + l, sizeof b - l, "%s%d%d%d|", S.app[i].id, S.app[i].active, S.app[i].pinned, deck_image(S.app[i].logo) != NULL); }
	if (changed(signature_app, sizeof signature_app, b)) { fill_app(); after_fill(ap_grid); }

	/* screens */
	if (!lv_obj_has_state(sc_box, LV_STATE_PRESSED)) { lv_slider_set_value(sc_box, S.box_brightness, LV_ANIM_ON); text_fmt(sc_box_l, "%d%%", S.box_brightness); }
	if (!lv_obj_has_state(sc_mon, LV_STATE_PRESSED)) {
		lv_slider_set_value(sc_mon, S.monitor_brightness, LV_ANIM_ON);
		if (pc && S.monitor_ok) text_fmt(sc_mon_l, "%d%%", S.monitor_brightness); else text(sc_mon_l, "–");
	}
	if (S.n_mon == 1) text_raw(sc_mon_sub, S.mon[0].name);
	else text_fmt(sc_mon_sub, pc ? (S.monitor_ok ? "%s's monitor" : "%s's monitor is not responding") : "%s is off", name_pc());
	enable(sc_mon, pc && S.monitor_ok);
	int more = pc && S.n_mon > 1;
	show(sc_mon_c, !more);
	show(sc_lista, more);
	if (more) {
		static char signature_m[200];
		char m[200] = "";
		for (int i = 0; i < S.n_mon; i++) snprintf(m + strlen(m), sizeof m - strlen(m), "%s%s|", S.mon[i].id, S.mon[i].name);
		if (changed(signature_m, sizeof signature_m, m)) fill_monitor();
		int sum = 0;
		for (int i = 0; i <= S.n_mon; i++) {
			int v = i ? S.mon[i - 1].bright : 0;
			if (i) sum += v;
			if (!i) continue;
			if (!lv_obj_has_state(sc_m_sl[i], LV_STATE_PRESSED)) { lv_slider_set_value(sc_m_sl[i], v, LV_ANIM_ON); text_fmt(sc_m_l[i], "%d%%", v); }
		}
		if (!lv_obj_has_state(sc_m_sl[0], LV_STATE_PRESSED)) { lv_slider_set_value(sc_m_sl[0], sum / S.n_mon, LV_ANIM_ON); text_fmt(sc_m_l[0], "%d%%", sum / S.n_mon); }
	}

	/* settings */
	int r = !strcmp(S.mode_network, "lan") ? 1 : !strcmp(S.mode_network, "tailscale") ? 2 : 0;
	mark(op_network, 3, r);
	int k = 3;
	for (int i = 0; i < 4; i++) if (SPEGN_S[i] == S.shutdown_s) k = i;
	mark(op_off, 4, k);
	mark(op_lang, 2, !strcmp(lang_current(), "en"));
	for (int i = 0; i < 2; i++) enable(op_lang[i], pc);
	for (int i = 0; i < 3; i++) enable(op_network[i], pc);
	text_fmt(op_network_l, pc ? "Now via %s" : "Can be chosen while %s is on", pc ? S.network : name_pc());
	if (pc) text_fmt(op_link, S.wifi ? "%s via Wi-Fi · %s" : "%s via USB · %s", name_pc(), S.ip_box);
	else text(op_link, "Looking for a computer running deckd");
	char w[96];
	wifi_summary(w, sizeof w);
	text_raw(op_wifi, w);
	int d = home_g == 4 ? 2 : home_g == 3 ? 1 : 0;
	if (S.home_layout[0]) d = !strcmp(S.home_layout, "row") ? 0 : !strcmp(S.home_layout, "2x3") ? 1 : 2;
	mark(op_disp, 3, d);
	for (int i = 0; i < 8; i++) {
		text_raw(op_tile_l[i], tile_name(i, pc));
		show(op_tile[i], i < n_tile());
		enable(op_tile[i], S.connected);
	}
	for (int i = 0; i < 3; i++) enable(op_disp[i], S.connected);
	int kp = 3;
	for (int i = 0; i < 4; i++) if (PAUSE_S[i] == S.pause_s) kp = i;
	if (S.pause_s > 0 && kp == 3) kp = 2;
	mark(op_pause, 4, kp);
	int ka = 3;
	for (int i = 0; i < 4; i++) if (AIRPLAY_S[i] == S.airplay_s) ka = i;
	mark(op_airplay, 4, ka);
	mark(op_background, 2, !S.background_si);
	mark(op_clock, 2, !strcmp(S.clock, "bottom"));
	for (int i = 0; i < 2; i++) enable(op_clock[i], S.connected && home_g);
	for (int i = 0; i < 2; i++) enable(op_background[i], S.connected);
	int kv = !strcmp(S.glass_mode, "dock") ? 1 : !strcmp(S.glass_mode, "no") ? 2 : 0;
	mark(op_glass, 3, kv);
	for (int i = 0; i < 3; i++) enable(op_glass[i], S.connected);
	{	/* the glass changes: redraw everything */
		static char vm0[8];
		if (strcmp(vm0, S.glass_mode)) { snprintf(vm0, sizeof vm0, "%s", S.glass_mode); lv_obj_invalidate(lv_screen_active()); }
	}
	for (int i = 0; i < N_PAGES; i++) if (op_page[i]) {
		int su = !hidden(i);
		lv_obj_t *l = lv_obj_get_child(op_page[i], 0);
		lv_obj_set_style_bg_color(op_page[i], C(su ? acc : 0xFFFFFF), 0);     /* on: accent color; removed: barely visible */
		lv_obj_set_style_bg_opa(op_page[i], su ? LV_OPA_COVER : 16, 0);
		lv_obj_set_style_text_color(l, C(su ? 0x0B1020 : C_TXT3), 0);
		enable(op_page[i], S.connected);
	}
	fill_outputs_opt();
	text_fmt(op_info, "Version %s · Linux 6.1 on Allwinner F133 · LVGL 9.2", S.version);
}
