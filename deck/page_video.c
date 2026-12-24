/* A PC window: full screen, or under the player in Home and Audio if it is a PiP. Only the interface is here:
 * the frames go to a display layer BELOW it (main_box.c, video_layer.h).
 * The PiP always goes edge to edge, under the (glass) dock too: a tap outside the controls clears everything, dock
 * included, another brings it back; the video never moves.
 * The other windows ("Watch on the deck") go full screen and are driven by finger (deckd: casa-touch moves the
 * PC's pointer inside that window); the X at the top right goes back to the deck. */
static lv_obj_t *vid_scr, *vid_before, *vid_only, *vid_app;
static char vid_chi[48];

/* Web app (deckd/app_web.py): a PC page, 1:1, next to the dock (which stays: tap = exit).
 * The frames arrive on the video channel ("web:<id>", size 2); touches go back to the page with "app_touch". */
#define APP_X 96
#define APP_Y 4
#define APP_W 928
#define APP_H 592
static char app_chi[48];
static uint32_t app_moved;

static void su_app_touch(lv_event_t *e)
{
	lv_event_code_t c = lv_event_get_code(e);
	lv_point_t p;
	lv_indev_get_point(lv_indev_active(), &p);
	int f = c == LV_EVENT_PRESSED ? 0 : c == LV_EVENT_PRESSING ? 1 : 2;
	if (f == 1 && lv_tick_elaps(app_moved) < 33) return;          /* dragging at 30 a second is enough */
	app_moved = lv_tick_get();
	char v[32];
	snprintf(v, sizeof v, "%d,%d,%d", (int)p.x - APP_X, (int)p.y - APP_Y, f);
	deck_command("app_touch", app_chi + 4, v);
}

void ui_app_close(void)
{
	if (!vid_app) return;
	lv_obj_delete(vid_app);
	vid_app = NULL;
	app_chi[0] = 0;
}

void ui_app_open(const char *chi)
{
	ui_app_close();
	ui_video_close();
	deck_wake();
	snprintf(app_chi, sizeof app_chi, "%s", chi);
	vid_app = base(lv_screen_active());          /* black = transparent: the app's page is below */
	lv_obj_set_pos(vid_app, APP_X, 0);
	lv_obj_set_size(vid_app, 1024 - APP_X, 600);
	lv_obj_set_style_bg_color(vid_app, C(0), 0);
	lv_obj_set_style_bg_opa(vid_app, LV_OPA_COVER, 0);
	lv_obj_add_flag(vid_app, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_USER_1);
	lv_obj_remove_flag(vid_app, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_GESTURE_BUBBLE);
	lv_obj_add_event_cb(vid_app, su_app_touch, LV_EVENT_PRESSED, NULL);
	lv_obj_add_event_cb(vid_app, su_app_touch, LV_EVENT_PRESSING, NULL);
	lv_obj_add_event_cb(vid_app, su_app_touch, LV_EVENT_RELEASED, NULL);
	lv_obj_move_foreground(vid_app);
	lv_obj_move_foreground(dock_box);
}

static int vid_below(void)
{
	return !vid_scr && !vid_app && S.connected && S.pip[0] && (page == P_HOME || page == P_AUDIO) && !win_open();
}

static int vid_fade;
static void vid_outside_only(lv_event_t *e) { (void)e; ui_video_only(0); vid_fade = 1; }

int ui_video_fade(void) { int v = vid_fade; vid_fade = 0; return v; }

void ui_video_only(int si)
{
	if (vid_only && !si) { lv_obj_delete(vid_only); vid_only = NULL; lv_obj_remove_flag(dock_box, LV_OBJ_FLAG_HIDDEN); }
	if (!si || vid_only || !vid_below()) return;
	vid_only = base(lv_screen_active());          /* a black over the page: where it is black the video shows */
	lv_obj_set_size(vid_only, 1024, 600);
	lv_obj_set_style_bg_color(vid_only, C(0), 0);
	lv_obj_set_style_bg_opa(vid_only, LV_OPA_COVER, 0);
	lv_obj_add_flag(vid_only, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_USER_1);
	lv_obj_add_event_cb(vid_only, vid_outside_only, LV_EVENT_CLICKED, NULL);
	lv_obj_add_flag(dock_box, LV_OBJ_FLAG_HIDDEN);
}

void ui_video_test_only(void) { if (vid_only) vid_outside_only(NULL); else su_pip(NULL); }
int ui_video_awake(void) { return vid_scr || vid_only || vid_app; }

const char *ui_video_chi(int *full)
{
	if (vid_app) { *full = 2; return app_chi; }
	*full = vid_scr != NULL;
	return vid_scr ? vid_chi : vid_below() ? S.pip : "";
}

/* Where the video goes (x, y, w, h), filling: if the shape differs the sides are cropped (in Home, to reach the bottom).
 * w = 0: hidden, because something covering the screen is on top */
void ui_video_slot(int *r)
{
	for (uint32_t i = 0; i < lv_obj_get_child_count(lv_layer_top()); i++) {
		lv_obj_t *o = lv_obj_get_child(lv_layer_top(), i);
		if (!lv_obj_has_flag(o, LV_OBJ_FLAG_HIDDEN) && lv_obj_get_height(o) > 120) { memset(r, 0, 4 * sizeof *r); return; }
	}
	if (vid_app) { r[0] = APP_X; r[1] = APP_Y; r[2] = APP_W; r[3] = APP_H; }
	else if (vid_scr) { r[0] = 0; r[1] = 12; r[2] = 1024; r[3] = 576; }
	else { r[0] = 0; r[1] = 0; r[2] = 1024; r[3] = 600; }      /* PiP: the whole screen, with and without controls, so it does not move */
}

/* Transparency of the interface over the video, computed on the pixels already drawn on black. A white drawn on black is
 * already a premultiplied color, and its opacity is its brightness: texts and gradients blend right without redrawing
 * anything. The veil darkens where text is; cards and alerts (tiles) have the opacity they were drawn with. */
typedef struct { lv_area_t a; uint8_t o; } vid_rect_t;

static int vid_rect(vid_rect_t *r, int max)
{
	int n = 0;
	lv_area_t v[12];
	for (int k = ui_video_glasses(v, 12); n < k && n < max; n++) { r[n].a = v[n]; r[n].o = GLASS_TINT; }
	for (uint32_t i = 0; i < lv_obj_get_child_count(lv_layer_top()) && n < max; i++) {
		lv_obj_t *t = lv_obj_get_child(lv_layer_top(), i);
		if (!lv_obj_has_flag(t, LV_OBJ_FLAG_HIDDEN)) { lv_obj_get_coords(t, &r[n].a); r[n++].o = 255; }
	}
	return n;
}

static int vid_fra(int v, const int (*p)[2], int n)
{
	if (v <= p[0][0]) return p[0][1];
	for (int i = 1; i < n; i++) if (v < p[i][0]) return p[i - 1][1] + (p[i][1] - p[i - 1][1]) * (v - p[i - 1][0]) / (p[i][0] - p[i - 1][0]);
	return p[n - 1][1];
}

void ui_video_veil(uint32_t *screen, const lv_area_t *a)
{
	static uint8_t vx[1024], vc[600], va[600];
	if (!vc[0]) {
		static const int X[][2] = { { 0, 150 }, { PIP_X + 60, 0 } };    /* the dock is glass: the video goes under it too */
		for (int x = 0; x < 1024; x++) vx[x] = 255 - vid_fra(x, X, 2);        /* dark at the top (volume, output) and where the title and controls are */
		static const int YC[][2] = { { 0, 175 }, { 50, 160 }, { 120, 120 }, { 190, 160 }, { 300, 175 }, { 599, 175 } };   /* in a row the title is at 150-230 */
		static const int YA[][2] = { { PIP_Y, 255 }, { PIP_Y + 24, 160 }, { 140, 40 }, { 290, 55 }, { 430, 160 }, { 490, 195 }, { PIP_Y + PIP_H - 1, 255 } };
		for (int y = 0; y < 600; y++) { vc[y] = vid_fra(y, YC, 6); va[y] = vid_fra(y, YA, 7); }
	}
	vid_rect_t r[12];
	int n = vid_rect(r, 12);
	for (int y = a->y1; y <= a->y2; y++) {
		uint32_t *p = screen + y * 1024;
		int k = vid_only ? 255 : 255 - (page == P_HOME ? vc[y] : va[y]);
		for (int x = a->x1; x <= a->x2; x++) {
			uint32_t c = p[x] & 0xffffff, R = c >> 16, G = c >> 8 & 255, B = c & 255;
			uint32_t m = R > G ? R : G, o = vid_scr ? 0 : 255 - (vx[x] * k >> 8);
			if (vid_only) o = 0;
			if (vid_app) o = x < APP_X ? 255 : 0;
			if (B > m) m = B;
			p[x] = c | (m > o ? m : o) << 24;
		}
		for (int i = 0; i < n; i++) {
			if (y < r[i].a.y1 || y > r[i].a.y2) continue;
			uint32_t ro = r[i].o;
			for (int x = LV_MAX(a->x1, r[i].a.x1), f = LV_MIN(a->x2, r[i].a.x2); x <= f; x++)
			{
				uint32_t c = p[x] & 0xffffff, R = c >> 16, G = c >> 8 & 255, B = c & 255, m = R > G ? R : G;
				if (B > m) m = B;
				if (c) p[x] = c | (m > ro ? m : ro) << 24;
			}
		}
	}
}

static int video_below(void) { return vid_below(); }

/* where the video gets blurred: in Home, tiles and cards. The interface adds only the tint */
int ui_video_glasses(lv_area_t *a, int max)
{
	int n = 0;
	if (vid_scr || vid_only || vid_app) return 0;
	if (!lv_obj_has_flag(dock_box, LV_OBJ_FLAG_HIDDEN) && n < max) lv_obj_get_coords(dock_box, &a[n++]);
	if (page != P_HOME) return n;
	lv_obj_t *l[] = { home_tile[0], home_tile[1], home_tile[2], home_tile[3], home_tile[4], home_tile[5], home_tile[6], home_tile[7], vo_box, gi_box };
	for (int i = 0; i < 10 && n < max; i++)
		if (l[i] && !lv_obj_has_flag(l[i], LV_OBJ_FLAG_HIDDEN)) lv_obj_get_coords(l[i], &a[n++]);
	return n;
}

void ui_video_close(void)
{
	if (!vid_scr) return;
	lv_screen_load(vid_before);
	lv_obj_delete_async(vid_scr);        /* it may be the one calling us */
	vid_scr = NULL;
	vid_chi[0] = 0;
}

static void vid_touch(lv_event_t *e) { (void)e; ui_video_close(); }

/* the finger on the full-screen window: coordinates in the frame (1024x576, from y = 12), as for web apps */
static uint32_t vid_moved;
static void vid_finger(lv_event_t *e)
{
	lv_event_code_t c = lv_event_get_code(e);
	lv_point_t p;
	lv_indev_get_point(lv_indev_active(), &p);
	int f = c == LV_EVENT_PRESSED ? 0 : c == LV_EVENT_PRESSING ? 1 : 2;
	if (f == 1 && lv_tick_elaps(vid_moved) < 33) return;
	vid_moved = lv_tick_get();
	char v[32];
	snprintf(v, sizeof v, "%d,%d,%d", (int)p.x, LV_MAX(0, (int)p.y - 12), f);
	deck_command("window_touch", vid_chi, v);
}

void ui_video_open(const char *chi)
{
	ui_video_close();
	deck_wake();
	snprintf(vid_chi, sizeof vid_chi, "%s", chi);
	vid_before = lv_screen_active();
	vid_scr = lv_obj_create(NULL);
	lv_obj_remove_style_all(vid_scr);
	lv_obj_t *t = base(vid_scr);
	lv_obj_set_size(t, 1024, 600);
	lv_obj_add_flag(t, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_set_style_bg_color(t, C(0), 0);
	lv_obj_set_style_bg_opa(t, LV_OPA_COVER, 0);
	lv_obj_add_flag(t, LV_OBJ_FLAG_USER_1);
	lv_obj_remove_flag(t, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_GESTURE_BUBBLE);
	lv_obj_add_event_cb(t, vid_finger, LV_EVENT_PRESSED, NULL);
	lv_obj_add_event_cb(t, vid_finger, LV_EVENT_PRESSING, NULL);
	lv_obj_add_event_cb(t, vid_finger, LV_EVENT_RELEASED, NULL);
	lv_obj_t *x = base(vid_scr);                  /* the exit: over the video, top right */
	lv_obj_set_size(x, 52, 52);
	lv_obj_align(x, LV_ALIGN_TOP_RIGHT, -10, 10);
	lv_obj_set_style_radius(x, 26, 0);
	lv_obj_set_style_bg_color(x, C(0x141C2C), 0);
	lv_obj_set_style_bg_opa(x, 220, 0);
	lv_obj_center(label(x, &i_28, C_TXT, ICO_CLOSE));
	lv_obj_add_flag(x, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_add_event_cb(x, vid_touch, LV_EVENT_CLICKED, NULL);
	lv_screen_load(vid_scr);
}
