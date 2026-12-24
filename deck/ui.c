/* The deck's interface: 1024x600, dock on the left, background and accent taken from the cover, 7 pages. */
#include "lvgl/lvgl.h"
#include "lvgl/src/misc/lv_event_private.h"
#include "lvgl/src/misc/lv_area_private.h"
#include "lvgl/src/draw/lv_draw_private.h"
#include "model.h"
#define ICO_TABLE
#include "icons.h"
#include "lang.c"
/* every text shown goes through T(): the translation happens here, not at every call */
#define lv_label_set_text(o, t) lv_label_set_text(o, T(t))
#define lv_label_set_text_fmt(o, f, ...) lv_label_set_text_fmt(o, T(f), __VA_ARGS__)
#include <math.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

LV_FONT_DECLARE(f_r14); LV_FONT_DECLARE(f_r16); LV_FONT_DECLARE(f_r20); LV_FONT_DECLARE(f_s16); LV_FONT_DECLARE(f_s20);
LV_FONT_DECLARE(f_s26); LV_FONT_DECLARE(f_b40); LV_FONT_DECLARE(f_b72); LV_FONT_DECLARE(f_b128); LV_FONT_DECLARE(f_b96);
LV_FONT_DECLARE(i_22); LV_FONT_DECLARE(i_28); LV_FONT_DECLARE(i_40); LV_FONT_DECLARE(i_72); LV_FONT_DECLARE(i_56); LV_FONT_DECLARE(i_66); LV_FONT_DECLARE(i_88);

#define C_BG1   0x0A0E17
#define C_BG2   0x111A2B
#define C_DOCK  0x0A0F1A
#define C_CARD  0x151D2E
#define C_CARD2 0x1F2940
#define C_LINE  0x2A3650
#define C_TXT   0xF1F5F9
#define C_TXT2  0xA3B0C4
#define C_TXT3  0x8C99AE    /* tertiary text: also read straight on the background (section titles), so not too dim */
#define C_OK    0x34D399
#define C_KO    0xF87171
#define C_AMBER 0xFBBF24
#define C_ACC0  0x8B9CF9        /* accent when there is no cover */

/* geometry */
#define DOCK_X 4
#define DOCK_Y 4
#define DOCK_H (600 - 2 * DOCK_Y)
#define DOCK_W 76
#define PAGE_X 104
/* Home: tiles in a row under the player (0), or in a 2x3 / 2x4 grid in the right half (3, 4), under the volume bar */
#define G_T 160                 /* width of a tile in the grid: two columns, a third of the screen */
#define G_W (2 * G_T + 16)
#define G_X (1000 - G_W)
#define G_Y 80                  /* like the pages: above there is the volume bar, as wide as the screen */
#define G_H 508
#define G_GLASS_Y 14            /* where the "q" glass that deckd prepares starts (images.GLASSES) */
static int home_g;
void ui_home_layout(const char *d) { home_g = !d || !strcmp(d, "row") ? 0 : !strcmp(d, "2x3") ? 3 : 4; }   /* the old "2x2": 2x4 */
#define PAGE_Y 80
#define PAGE_W 900
#define PAGE_H 508

/* P_DETAIL: the detail of a tile (widget, game, app), described by deckd like the windows; it is not in the dock */
/* P_GAMES: the Steam library; deckd draws it like the windows, inside P_DETAIL (see ui_show_page) */
enum { P_HOME, P_AUDIO, P_LIGHTS, P_SERVER, P_PC, P_APP, P_GAMES, P_PODCAST, P_AI, P_SCREENS, P_OPTIONS, P_DETAIL, N_PAGES };
static char detail_title[64];
static int detail_root;           /* the detail is a dock page (Games): no back button */
static const char *NAMES[N_PAGES] = { "Home", "Audio", "Lights", "Computer", "PC", "App", "Games", "Podcast", "AI", "Screens", "Settings", "" };
static const char *TITLES[N_PAGES] = { "Home", "Audio", "Lights", "Computers and servers", "Computer", "Applications", "Games", "Podcast", "Artificial intelligence", "Screens", "Settings", detail_title };
static const char *ICONS[N_PAGES] = { ICO_HOME, ICO_MUSIC_NOTE, ICO_LIGHTBULB, ICO_DNS, ICO_COMPUTER, ICO_APPS, ICO_SPORTS_ESPORTS, ICO_PODCASTS, ICO_SMART_TOY, ICO_MONITOR, ICO_SETTINGS, ICO_INFO };
/* the pages that have nothing to do without a PC */
static const int SERVE_PC[N_PAGES] = { 0, 0, 1, 1, 1, 1, 1, 1, 1, 0, 0, 1 };

/* full-screen pages, without a title: the panel of what is playing reaches the edges */
static const int FULL[N_PAGES] = { 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0 };
static int detail_since;               /* where the detail was opened from: the back button returns there */

static state_t S;                 /* last copy of the state */
static int page = P_HOME;
static uint32_t acc = C_ACC0;      /* current accent */
static lv_obj_t *nav_btn[N_PAGES], *nav_ico[N_PAGES];
static lv_obj_t *pg[N_PAGES], *content[N_PAGES], *senza_pc[N_PAGES];
static lv_obj_t *detail_via, *detail_img;   /* back button and logo next to the detail title */
static int detail_logo;
static lv_obj_t *ap_mod_btn;        /* "Edit" of the Apps page (ui_pages.c) */
static int ap_edit;
/* an image at the wanted side (the longest): explicit scale from the corner. LV_IMAGE_ALIGN_STRETCH does not work here: it computes
 * the scale from the width before layout, and a piece of the image shows at full size */
/* inside mw x mh, without enlarging; returns the real height (lv_obj_get_height is valid only after layout) */
static int img_within(lv_obj_t *o, const lv_image_dsc_t *d, int mw, int mh)
{
	int w = d->header.w, h = d->header.h, s = LV_SCALE_NONE;
	if (w > mw) s = LV_SCALE_NONE * mw / w;
	if (h * s / LV_SCALE_NONE > mh) s = LV_SCALE_NONE * mh / h;
	lv_image_set_src(o, d);
	if (s >= LV_SCALE_NONE) return h;
	lv_image_set_inner_align(o, LV_IMAGE_ALIGN_TOP_LEFT);
	lv_image_set_pivot(o, 0, 0);
	lv_image_set_scale(o, s);
	lv_obj_set_size(o, w * s / LV_SCALE_NONE, h * s / LV_SCALE_NONE);
	return h * s / LV_SCALE_NONE;
}
static void img_side(lv_obj_t *o, const lv_image_dsc_t *d, int side)
{
	int m = LV_MAX(d->header.w, d->header.h);
	lv_image_set_src(o, d);
	if (m <= side) return;
	lv_image_set_inner_align(o, LV_IMAGE_ALIGN_TOP_LEFT);   /* centered in a smaller object it would end up at the top left */
	lv_image_set_pivot(o, 0, 0);
	lv_image_set_scale(o, LV_SCALE_NONE * side / m);
	lv_obj_set_size(o, d->header.w * side / m, d->header.h * side / m);
}          /* the detail's back button */
static lv_obj_t *title, *alert, *alert_lbl, *dock_box, *dock_now, *dock_network, *dock_ts, *background[2];
static int background_su;              /* which of the two backgrounds is on top */

/* shared styles that follow the cover's accent */
static lv_style_t st_card, st_acc_bg, st_acc_txt, st_acc_ind, st_acc_tint, st_pressed;
static lv_style_transition_dsc_t trans;

/* ------------------------------------------------------------ building blocks */
static lv_color_t C(uint32_t c) { return lv_color_hex(c); }

static lv_obj_t *base(lv_obj_t *p)
{
	lv_obj_t *o = lv_obj_create(p);
	lv_obj_remove_style_all(o);
	/* LVGL makes every object clickable: a container without an action would keep its parent's tap */
	lv_obj_remove_flag(o, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_CLICKABLE);
	return o;
}

static lv_obj_t *label(lv_obj_t *p, const lv_font_t *f, uint32_t col, const char *t)
{
	lv_obj_t *l = lv_label_create(p);
	lv_obj_set_style_text_font(l, f, 0);
	lv_obj_set_style_text_color(l, C(col), 0);
	lv_label_set_text(l, t);
	return l;
}

/* text in the accent color: the label's own color would win over the style, it must go */
static void accent_label(lv_obj_t *l, int si, uint32_t otherwise)
{
	lv_obj_remove_style(l, &st_acc_txt, 0);
	if (si) { lv_obj_remove_local_style_prop(l, LV_STYLE_TEXT_COLOR, 0); lv_obj_add_style(l, &st_acc_txt, 0); }
	else lv_obj_set_style_text_color(l, C(otherwise), 0);
}

/* single-line label, truncated with dots */
static lv_obj_t *row1(lv_obj_t *p, const lv_font_t *f, uint32_t col, int w)
{
	lv_obj_t *l = label(p, f, col, "");
	lv_obj_set_width(l, w);
	lv_obj_set_height(l, lv_font_get_line_height(f));
	lv_label_set_long_mode(l, LV_LABEL_LONG_DOT);
	return l;
}

/* glass card: the blurred background it has below (deckd prepares the glass for the whole screen); without it, solid (st_card) */
static void glass(lv_obj_t *o, int mode);
static lv_obj_t *card(lv_obj_t *p, int w, int h)
{
	lv_obj_t *o = base(p);
	lv_obj_set_size(o, w, h);
	glass(o, 2);
	lv_obj_set_style_radius(o, 22, 0);
	lv_obj_set_style_border_width(o, 1, 0);
	lv_obj_set_style_border_color(o, C(0xFFFFFF), 0);
	lv_obj_set_style_border_opa(o, 18, 0);
	lv_obj_set_style_pad_all(o, 20, 0);
	return o;
}

/* Glass: the dock and the Home tiles show, blurred, what is below them. deckd prepares the blurred image; over the
 * PiP video the box blurs the video (main_box.c) and only the tint stays here. */
#define GLASS_TINT 120
static int video_below(void);

/* rounded, feathered shape: with clip_radius LVGL leaves untransformed images square. Few sizes, they are kept */
static const lv_image_dsc_t *shape(int w, int h, int r)
{
	/* one per size and radius; they stay forever (LVGL draws later: they cannot be freed mid-frame).
	 * The cards of all pages are a few dozen sizes: past 48 the glass stays square */
	static lv_image_dsc_t m[48];
	static int n, radius[48];
	for (int i = 0; i < n; i++) if ((int)m[i].header.w == w && (int)m[i].header.h == h && radius[i] == r) return &m[i];
	uint8_t *p = n < 48 ? malloc(w * h) : NULL;
	if (!p) return NULL;
	memset(p, 255, w * h);
	for (int y = 0; y < r; y++) for (int x = 0; x < r; x++) {
		int s = 0;                      /* 16 samples per pixel */
		for (int k = 0; k < 16; k++) {
			int dx = 8 * r - (8 * x + 1 + 2 * (k & 3)), dy = 8 * r - (8 * y + 1 + 2 * (k >> 2));
			s += dx * dx + dy * dy <= 64 * r * r;
		}
		uint8_t v = s * 255 / 16;
		p[y * w + x] = p[y * w + w - 1 - x] = p[(h - 1 - y) * w + x] = p[(h - 1 - y) * w + w - 1 - x] = v;
	}
	radius[n] = r;
	lv_image_dsc_t *d = &m[n++];
	d->header.magic = LV_IMAGE_HEADER_MAGIC;
	d->header.cf = LV_COLOR_FORMAT_A8;
	d->header.w = w; d->header.h = h; d->header.stride = w;
	d->data_size = w * h;
	d->data = p;
	return d;
}

/* Home and Audio follow the cover; the other pages (and the box without a link) the chosen background */
static int page_music(void) { return S.connected && (page == P_HOME || page == P_AUDIO); }
static const char *glass_now(void) { return page_music() || !S.glass_fixed[0] ? S.glass : S.glass_fixed; }

static lv_obj_t *modal;
static void draw_glass(lv_event_t *e)
{
	lv_obj_t *o = lv_event_get_current_target(e);
	int mode = (int)(intptr_t)lv_event_get_user_data(e) - 1, dock = mode == 1, pg = mode == 2;
	lv_area_t a;
	lv_obj_get_coords(o, &a);
	char k[28];
	const char *vk = glass_now();
	/* Settings > Glass: everywhere, dock only, off */
	int si = strcmp(S.glass_mode, "no") && (dock || strcmp(S.glass_mode, "dock"));
	snprintf(k, sizeof k, "%c%s", dock ? 'v' : pg ? 'p' : home_g ? 'q' : 't', vk);
	const lv_image_dsc_t *d = si && vk[0] && !video_below() ? deck_image(k) : NULL;
	/* window on top (USER_2: confirmations, outputs, call) where the "p" glass is not there (covers and games: 1.2 MB):
	 * the small "o" one, at 1/4, enlarged; it is already blurred */
	int veil = !d && si && vk[0] && lv_obj_has_flag(o, LV_OBJ_FLAG_USER_2) && !video_below();
	if (veil) { k[0] = 'o'; d = deck_image(k); if (!d) veil = 0; }
	lv_area_t i = { dock ? DOCK_X : pg ? 0 : home_g ? G_X : PAGE_X, dock ? DOCK_Y : pg ? 0 : home_g ? G_GLASS_Y : 362, 0, 0 };
	if (veil) i.x1 = i.y1 = 0;
	if (d) {
		i.x2 = i.x1 + d->header.w - 1; i.y2 = i.y1 + d->header.h - 1;
		lv_draw_image_dsc_t n;
		lv_draw_image_dsc_init(&n);
		n.src = d;
		n.image_area = a;
		if (veil) { n.scale_x = n.scale_y = LV_SCALE_NONE * 1024 / d->header.w; n.pivot.x = n.pivot.y = 0; n.image_area = i; }
		/* the corner mask costs pixel by pixel: only in the four corners; the rest is a plain copy */
		int w = lv_area_get_width(&a), h = lv_area_get_height(&a), r = LV_MIN(lv_obj_get_style_radius(o, 0), LV_MIN(w, h) / 2);
		const lv_image_dsc_t *m = shape(w, h, r);
		lv_area_t parts[7] = {
			{ a.x1, a.y1 + r, a.x2, a.y2 - r },                                          /* middle band */
			{ a.x1 + r, a.y1, a.x2 - r, a.y1 + r - 1 }, { a.x1 + r, a.y2 - r + 1, a.x2 - r, a.y2 },   /* above and below */
			{ a.x1, a.y1, a.x1 + r - 1, a.y1 + r - 1 }, { a.x2 - r + 1, a.y1, a.x2, a.y1 + r - 1 },  /* corners */
			{ a.x1, a.y2 - r + 1, a.x1 + r - 1, a.y2 }, { a.x2 - r + 1, a.y2 - r + 1, a.x2, a.y2 } };
		lv_layer_t *l = lv_event_get_layer(e);
		lv_area_t before = l->_clip_area, c;
		for (int p = 0; p < 7; p++) {
			if (!lv_area_intersect(&c, &before, &parts[p])) continue;
			n.bitmap_mask_src = p >= 3 ? m : NULL;
			if (veil && p >= 3) {                /* background with its own alpha (RGB565A8): the mask does not hold, the corner is done by rows */
				int su = p == 3 || p == 4, sx = p == 3 || p == 5;
				for (int t = 0, in = 0; t < r; t++) {
					for (in = 0; in < r; in++) { int dx = 2 * (r - in) - 1, dy = 2 * (r - t) - 1; if (dx * dx + dy * dy <= 4 * r * r) break; }
					lv_area_t g = { sx ? a.x1 + in : a.x2 - r + 1, su ? a.y1 + t : a.y2 - t, sx ? a.x1 + r - 1 : a.x2 - in, su ? a.y1 + t : a.y2 - t }, gc;
					if (!lv_area_intersect(&gc, &before, &g)) continue;
					n.bitmap_mask_src = NULL;
					l->_clip_area = gc;
					lv_draw_image(l, &n, &i);
				}
				continue;
			}
			if (p >= 3 && !m) continue;          /* no mask: an empty corner rather than a square one */
			l->_clip_area = c;
			lv_draw_image(l, &n, &i);
		}
		l->_clip_area = before;
		if (!veil) return;
	}
	lv_draw_rect_dsc_t r;
	lv_draw_rect_dsc_init(&r);
	r.bg_color = C(dock ? C_DOCK : C_CARD);
	r.bg_color = veil ? lv_color_make(24, 32, 52) : r.bg_color;     /* images.GLASS_TINT */
	r.bg_opa = veil ? 40 : pg || !si ? 235 : video_below() ? GLASS_TINT : dock ? 215 : 200;   /* without glass, or over the video: almost solid */   /* over the video the dock is blurred glass too */
	r.radius = lv_obj_get_style_radius(o, 0);
	lv_draw_rect(lv_event_get_layer(e), &r, &a);
}

/* mode: 0 Home tiles, 1 dock, 2 cards of the other pages (glass of the whole screen) */
static void glass(lv_obj_t *o, int mode)
{
	lv_obj_remove_style(o, &st_card, 0);
	lv_obj_set_style_bg_opa(o, 0, 0);
	lv_obj_remove_event_cb(o, draw_glass);
	lv_obj_add_event_cb(o, draw_glass, LV_EVENT_DRAW_MAIN_BEGIN, (void *)(intptr_t)(mode + 1));
}

/* scrolling area: it must get the finger in the empty gaps too, otherwise whoever is behind takes it */
static void scrolling(lv_obj_t *o)
{
	lv_obj_add_flag(o, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_CLICKABLE);
	lv_obj_set_scroll_dir(o, LV_DIR_VER);
	lv_obj_set_scrollbar_mode(o, LV_SCROLLBAR_MODE_OFF);
}

/* round button with an icon */
static lv_obj_t *rounded(lv_obj_t *p, int d, const lv_font_t *f, const char *ico, lv_event_cb_t cb)
{
	lv_obj_t *o = base(p);
	lv_obj_set_size(o, d, d);
	lv_obj_set_style_radius(o, LV_RADIUS_CIRCLE, 0);
	lv_obj_set_style_bg_color(o, C(0xFFFFFF), 0);
	lv_obj_set_style_bg_opa(o, 22, 0);
	lv_obj_t *i = label(o, f, C_TXT, ico);
	lv_obj_center(i);
	if (cb) { lv_obj_add_flag(o, LV_OBJ_FLAG_CLICKABLE); lv_obj_add_event_cb(o, cb, LV_EVENT_CLICKED, NULL); }
	return o;
}

static void style_cursor(lv_obj_t *s)
{
	lv_obj_set_style_bg_color(s, C(0xFFFFFF), LV_PART_MAIN);
	lv_obj_set_style_bg_opa(s, 30, LV_PART_MAIN);
	lv_obj_set_style_radius(s, 12, LV_PART_MAIN);
	lv_obj_add_style(s, &st_acc_ind, LV_PART_INDICATOR);
	lv_obj_set_style_radius(s, 12, LV_PART_INDICATOR);
	lv_obj_set_style_bg_color(s, C(0xFFFFFF), LV_PART_KNOB);
	lv_obj_set_style_bg_opa(s, LV_OPA_COVER, LV_PART_KNOB);
	lv_obj_set_style_pad_all(s, 5, LV_PART_KNOB);
	lv_obj_set_style_bg_opa(s, 12, LV_PART_MAIN | LV_STATE_DISABLED);
	lv_obj_set_style_bg_opa(s, 60, LV_PART_INDICATOR | LV_STATE_DISABLED);
	lv_obj_set_style_bg_opa(s, LV_OPA_TRANSP, LV_PART_KNOB | LV_STATE_DISABLED);
}

static lv_obj_t *bar(lv_obj_t *p, int w, int h, uint32_t col)
{
	lv_obj_t *b = lv_bar_create(p);
	lv_obj_set_size(b, w, h);
	lv_obj_set_style_bg_color(b, C(0xFFFFFF), LV_PART_MAIN);
	lv_obj_set_style_bg_opa(b, 26, LV_PART_MAIN);
	lv_obj_set_style_bg_color(b, C(col), LV_PART_INDICATOR);
	lv_obj_set_style_radius(b, h / 2, LV_PART_MAIN);
	lv_obj_set_style_radius(b, h / 2, LV_PART_INDICATOR);
	lv_bar_set_range(b, 0, 100);
	lv_obj_remove_flag(b, LV_OBJ_FLAG_CLICKABLE);
	return b;
}

static lv_obj_t *pill(lv_obj_t *p, uint32_t col, const char *t)
{
	lv_obj_t *o = base(p);
	lv_obj_set_size(o, LV_SIZE_CONTENT, 28);
	lv_obj_set_style_pad_hor(o, 12, 0);
	lv_obj_set_style_radius(o, 14, 0);
	lv_obj_set_style_bg_color(o, C(col), 0);
	lv_obj_set_style_bg_opa(o, 40, 0);
	lv_obj_t *l = label(o, &f_s16, col, t);
	lv_obj_center(l);
	return o;
}

/* updates a label only if the text changes: every set_text redraws it */
static void text_raw(lv_obj_t *l, const char *t)   /* already translated, or not to translate */
{
	if (strcmp(lv_label_get_text(l), t)) (lv_label_set_text)(l, t);
}

static void text(lv_obj_t *l, const char *t) { text_raw(l, T(t)); }

static void text_fmt(lv_obj_t *l, const char *fmt, ...)
{
	char b[256];
	va_list ap;
	va_start(ap, fmt);
	vsnprintf(b, sizeof b, T(fmt), ap);
	va_end(ap);
	text_raw(l, b);
}

static void show(lv_obj_t *o, int si)
{
	if (si == lv_obj_has_flag(o, LV_OBJ_FLAG_HIDDEN)) { if (si) lv_obj_remove_flag(o, LV_OBJ_FLAG_HIDDEN); else lv_obj_add_flag(o, LV_OBJ_FLAG_HIDDEN); }
}

static void enable(lv_obj_t *o, int si)
{
	if (si == lv_obj_has_state(o, LV_STATE_DISABLED)) { if (si) lv_obj_remove_state(o, LV_STATE_DISABLED); else lv_obj_add_state(o, LV_STATE_DISABLED); }
}

/* short "on for": 19 d, 5 h, 12 min */
static void duration(char *b, size_t n, int s)
{
	if (s >= 86400) snprintf(b, n, T("%d g"), s / 86400);
	else if (s >= 3600) snprintf(b, n, T("%d h"), s / 3600);
	else snprintf(b, n, T("%d min"), s / 60);
}

static const char *name_pc(void) { return S.pc_name[0] ? S.pc_name : "PC"; }
static const char *name_srv(void) { return S.srv_name[0] ? S.srv_name : "Server"; }

/* ------------------------------------------------------------ modal windows */
#include <stdlib.h>
static char mod_act[32], mod_id[96], mod_val[32];

static void close_modal(lv_event_t *e) { (void)e; if (modal) { lv_obj_delete(modal); modal = NULL; } }

static void confirm_modal(lv_event_t *e)
{
	deck_command(mod_act, mod_id, mod_val);
	if (!strncmp(mod_act, "guest_", 6)) ui_alert("Request sent");
	close_modal(e);
}

static void outside_modal(lv_event_t *e)
{
	if (lv_event_get_target(e) == modal) close_modal(e);   /* tap on the veil, not on the card */
}

static lv_obj_t *button(lv_obj_t *p, int w, int h, uint32_t col, lv_opa_t opa, uint32_t col_txt, const char *t)
{
	lv_obj_t *b = base(p);
	lv_obj_set_size(b, w, h);
	lv_obj_add_flag(b, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_set_style_radius(b, h / 2, 0);
	lv_obj_set_style_bg_color(b, C(col), 0);
	lv_obj_set_style_bg_opa(b, opa, 0);
	lv_obj_t *l = label(b, &f_s20, col_txt, t);
	lv_obj_center(l);
	return b;
}

static lv_obj_t *open_modal(const char *ttl, const char *msg, int w)
{
	close_modal(NULL);
	modal = base(lv_layer_top());
	lv_obj_set_size(modal, 1024, 600);
	lv_obj_set_style_bg_color(modal, C(0x000000), 0);
	lv_obj_set_style_bg_opa(modal, 170, 0);
	lv_obj_add_flag(modal, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_USER_1);   /* USER_1: a veil, it does not light up */
	lv_obj_add_event_cb(modal, outside_modal, LV_EVENT_CLICKED, NULL);
	lv_obj_t *c = card(modal, w, LV_SIZE_CONTENT);    /* glass too */
	lv_obj_add_flag(c, LV_OBJ_FLAG_USER_2);               /* over covers and games: the small glass */
	lv_obj_center(c);
	lv_obj_set_style_pad_all(c, 28, 0);
	lv_obj_set_flex_flow(c, LV_FLEX_FLOW_COLUMN);
	lv_obj_set_style_pad_row(c, 14, 0);
	lv_obj_add_flag(c, LV_OBJ_FLAG_CLICKABLE);   /* taps on the card do not close */
	label(c, &f_s26, C_TXT, ttl);
	if (msg) {
		lv_obj_t *m = label(c, &f_r20, C_TXT2, msg);
		lv_obj_set_width(m, w - 56);
		lv_label_set_long_mode(m, LV_LABEL_LONG_WRAP);
	}
	return c;
}

static void confirm(const char *ttl, const char *msg, const char *act, const char *id, const char *val, uint32_t col, const char *ok)
{
	lv_obj_t *c = open_modal(ttl, msg, 560);
	snprintf(mod_act, sizeof mod_act, "%s", act);
	snprintf(mod_id, sizeof mod_id, "%s", id);
	snprintf(mod_val, sizeof mod_val, "%s", val);
	lv_obj_t *row = base(c);
	lv_obj_set_size(row, 504, 60);
	lv_obj_set_flex_flow(row, LV_FLEX_FLOW_ROW);
	lv_obj_set_flex_align(row, LV_FLEX_ALIGN_END, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
	lv_obj_set_style_pad_column(row, 12, 0);
	lv_obj_t *a = button(row, 150, 52, 0xFFFFFF, 26, C_TXT, "Cancel");
	lv_obj_add_event_cb(a, close_modal, LV_EVENT_CLICKED, NULL);
	lv_obj_t *b = button(row, 170, 52, col, LV_OPA_COVER, 0x0B1020, ok);
	lv_obj_add_event_cb(b, confirm_modal, LV_EVENT_CLICKED, NULL);
}

/* empty or error state, in the middle of a page */
static lv_obj_t *empty(lv_obj_t *p, const char *ico, uint32_t col, const char *ttl, const char *msg)
{
	lv_obj_t *c = card(p, PAGE_W, 300);
	lv_obj_t *i = label(c, &i_72, col, ico);
	lv_obj_align(i, LV_ALIGN_TOP_MID, 0, 18);
	lv_obj_t *t = label(c, &f_s26, C_TXT, ttl);
	lv_obj_align(t, LV_ALIGN_TOP_MID, 0, 120);
	lv_obj_t *m = label(c, &f_r20, C_TXT2, msg);
	lv_obj_set_width(m, 720);
	lv_obj_set_style_text_align(m, LV_TEXT_ALIGN_CENTER, 0);
	lv_label_set_long_mode(m, LV_LABEL_LONG_WRAP);
	lv_obj_align(m, LV_ALIGN_TOP_MID, 0, 166);
	return c;
}

/* ------------------------------------------------------------ animations */
static void anim_y(void *o, int32_t v) { lv_obj_set_style_translate_y(o, v, 0); }
static void anim_img_opa(void *o, int32_t v) { lv_obj_set_style_image_opa(o, v, 0); }

static void enter(lv_obj_t *o, int dy, int ms)
{
	lv_anim_t a;
	lv_anim_init(&a);
	lv_anim_set_var(&a, o);
	lv_anim_set_values(&a, dy, 0);
	lv_anim_set_duration(&a, ms);
	lv_anim_set_path_cb(&a, lv_anim_path_ease_out);
	lv_anim_set_exec_cb(&a, anim_y);
	lv_anim_start(&a);
}

/* an image that fades in (direct pixel blend, no layer) */
static void end_fade(lv_anim_t *a)
{
	/* the previous background, now fully covered, must not be drawn anymore */
	lv_obj_t *below = a->var == background[0] ? background[1] : background[0];
	lv_obj_add_flag(below, LV_OBJ_FLAG_HIDDEN);
}

static void fade(lv_obj_t *img, int ms)
{
	lv_anim_t a;
	lv_anim_init(&a);
	lv_anim_set_var(&a, img);
	lv_anim_set_values(&a, 0, 255);
	lv_anim_set_duration(&a, ms);
	lv_anim_set_path_cb(&a, lv_anim_path_ease_out);
	lv_anim_set_exec_cb(&a, anim_img_opa);
	lv_anim_set_completed_cb(&a, end_fade);
	lv_anim_start(&a);
}

static int ha_action(lv_obj_t *o)
{
	for (uint32_t i = 0; i < lv_obj_get_event_count(o); i++) {
		uint32_t f = lv_obj_get_event_dsc(o, i)->filter;
		if (f == LV_EVENT_CLICKED || f == LV_EVENT_SHORT_CLICKED) return 1;
	}
	return 0;
}

/* press effect on whoever has an action: panels, scrolling areas and veils must not light up */
static void pressable(lv_obj_t *o)
{
	if (ha_action(o) && !lv_obj_has_flag(o, LV_OBJ_FLAG_USER_1))
		lv_obj_add_style(o, &st_pressed, LV_STATE_PRESSED);
	uint32_t n = lv_obj_get_child_count(o);
	for (uint32_t i = 0; i < n; i++) pressable(lv_obj_get_child(o, i));
}

/* ------------------------------------------------------------ accent and background from the cover */
static void set_accent(uint32_t c)
{
	if (c == acc) return;
	acc = c;
	lv_style_set_bg_color(&st_card, lv_color_mix(C(c), C(C_CARD), 20));
	lv_obj_report_style_change(&st_card);
	lv_style_set_bg_color(&st_acc_bg, C(c));
	lv_style_set_text_color(&st_acc_txt, C(c));
	lv_style_set_bg_color(&st_acc_ind, C(c));
	lv_style_set_bg_color(&st_acc_tint, C(c));
	lv_obj_report_style_change(&st_acc_bg);
	lv_obj_report_style_change(&st_acc_txt);
	lv_obj_report_style_change(&st_acc_ind);
	lv_obj_report_style_change(&st_acc_tint);
}

static void set_background(const char *k)
{
	static char current[24];
	if (!strcmp(current, k)) return;
	const lv_image_dsc_t *d = deck_image(k);
	if (k[0] && !d) return;                       /* not arrived yet: retry at the next update */
	snprintf(current, sizeof current, "%s", k);
	if (!d) {                                     /* no cover: back to the screen's gradient */
		show(background[0], 0);
		show(background[1], 0);
		return;
	}
	/* the new background fades in over the old one */
	background_su ^= 1;
	lv_obj_t *n = background[background_su];
	lv_obj_move_to_index(n, 1);
	lv_image_set_src(n, d);
	lv_obj_set_style_image_opa(n, 0, 0);
	show(n, 1);
	fade(n, 420);
}

/* ------------------------------------------------------------ navigation */
/* only what is configured: lights, server and AI depend on services one may not have */
/* page key for Settings and deckd ("" = cannot be removed from the dock) */
static const char *KEY_PAGE[N_PAGES] = { "", "audio", "lights", "server", "pc", "app", "games", "podcast", "ai", "screens", "", "" };

static int hidden(int p)
{
	if (p == P_AUDIO || p == P_DETAIL || p == P_PC) return 1;   /* full player and detail from the tiles; the PCs are in "Computers and servers" */
	if (!KEY_PAGE[p][0]) return 0;
	const char *s = S.dock_hidden, *k = KEY_PAGE[p];
	size_t n = strlen(k);
	for (const char *q = strstr(s, k); q; q = strstr(q + 1, k))
		if ((q == s || q[-1] == ',') && (q[n] == ',' || !q[n])) return 1;
	return 0;
}

static int configured(int p)
{
	if (hidden(p)) return 0;
	return p == P_LIGHTS ? S.lights_conf : p == P_SERVER ? S.srv_conf || S.n_pc : p == P_AI ? S.ai_conf : 1;   /* Games and Podcast: the hub keeps them for when the PC is off */
}

/* dock: time and network at the top, the pages in the middle, Home at the bottom */
static void arrange_dock(void)
{
	static int era = -1;
	int c = 0;
	for (int i = 0; i < N_PAGES; i++) c |= configured(i) << i;
	if (c == era) return;
	era = c;
	int n = 0;
	for (int i = 0; i < N_PAGES; i++) n += i != P_HOME && (c >> i & 1);
	int step = n > 7 ? 50 : 52;                 /* packed in the middle: apart from time and network at the top and from Home at the bottom */
	for (int i = 0, y = (DOCK_H - n * step + step - 52) / 2 + (n > 7 ? 4 : 0); i < N_PAGES; i++) {
		if (i == P_HOME) { lv_obj_set_pos(nav_btn[i], 10, DOCK_H - 64); continue; }
		show(nav_btn[i], c >> i & 1);
		if (c >> i & 1) { lv_obj_set_pos(nav_btn[i], 10, y); y += step; }
	}
	if (!configured(page)) ui_show_page(P_HOME);
}

static void update_nav(void)
{
	for (int i = 0; i < N_PAGES; i++) {
		int a = (i == page), on = a || (i == P_HOME && page == P_AUDIO) || (page == P_DETAIL && i == detail_since);   /* the full player is Home */
		lv_obj_remove_style(nav_btn[i], &st_acc_tint, 0);
		if (on) lv_obj_add_style(nav_btn[i], &st_acc_tint, 0);
		accent_label(nav_ico[i], on, C_TXT2);
		show(pg[i], a);
	}
	text_raw(title, FULL[page] ? "" : page == P_DETAIL ? detail_title : T(TITLES[page]));
	show(detail_via, page == P_DETAIL && !detail_root);
	show(ap_mod_btn, page == P_APP && S.connected);
	if (page != P_APP && ap_edit) { ap_edit = 0; text(lv_obj_get_child(ap_mod_btn, 0), "Edit"); }
	show(detail_img, page == P_DETAIL && detail_logo);
	lv_obj_set_x(detail_img, PAGE_X + (detail_root ? 4 : 62));
	lv_obj_set_x(title, PAGE_X + (page == P_DETAIL && !detail_root ? 62 : 4) + (page == P_DETAIL && detail_logo ? 56 : 0));
}

static void su_nav(lv_event_t *e) { ui_show_page((int)(intptr_t)lv_event_get_user_data(e)); }

int ui_num_pages(void) { return N_PAGES; }
const char *ui_name_page(int n) { return NAMES[n]; }

static void background_page(void);    /* ui_pages.c */
void ui_show_page(int n)
{
	if (n < 0 || n >= N_PAGES) return;
	if (n == P_PC) n = P_SERVER;          /* the computers are in "Computers and servers" */
	if (n == P_GAMES) { ui_window_open("games:", "Games"); return; }   /* deckd describes the library */
	if (n == P_PODCAST) { ui_window_open("podcast:", "Podcast"); return; }
	int before = page;
	ui_video_only(0);
	page = n;
	if (before == P_DETAIL && n != P_DETAIL) ui_window_close();   /* leaving the detail, deckd stops sending it */
	ui_app_close();          /* the dock gets out of a web app */
	update_nav();
	background_page();
	if (n != before) enter(pg[n], 12, 160);
}

#include "ui_pages.c"
