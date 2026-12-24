/* The box's WiFi: "wifi" window built here (not by deckd) from the files /bin/wifi writes (box/wifi/wifi.sh).
 * Saved networks go back to deckd, which keeps them in the hub and sends them back to the box at every USB link (WIFI row). */
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#define WIFI_QUEUE 8
static char wifi_queue[WIFI_QUEUE][3][72];   /* commands for /bin/wifi, one at a time: wpa_cli does not like overlaps */
static int wifi_n, wifi_search_alle;
static pid_t wifi_pid;
static char wifi_dir[64] = "/tmp";
static lv_obj_t *key_box, *key_ta;
static char key_ssid[72];
static int (*key_cb)(const char *text);   /* 1 = accepted, the keyboard closes */

static void wifi_launch(const char *a, const char *b, const char *c)
{
	for (int i = 0; i < wifi_n; i++)    /* a search already queued is enough */
		if (!strcmp(wifi_queue[i][0], a) && !strcmp(a, "search")) return;
	if (wifi_n >= WIFI_QUEUE) return;
	snprintf(wifi_queue[wifi_n][0], 72, "%s", a);
	snprintf(wifi_queue[wifi_n][1], 72, "%s", b ? b : "");
	snprintf(wifi_queue[wifi_n][2], 72, "%s", c ? c : "");
	wifi_n++;
}

static FILE *wifi_file(const char *n);
static void escape(char *s);

/* a line about the WiFi state, for Settings */
static void wifi_summary(char *b, size_t n)
{
	char r[128], ssid[72] = "", ip[24] = "", st[32] = "";
	FILE *f = wifi_file("state");
	while (f && fgets(r, sizeof r, f)) {
		r[strcspn(r, "\n")] = 0;
		if (!strncmp(r, "ssid=", 5)) snprintf(ssid, sizeof ssid, "%s", r + 5);
		else if (!strncmp(r, "ip_box=", 7)) snprintf(ip, sizeof ip, "%s", r + 7);
		else if (!strncmp(r, "wpa_state=", 10)) snprintf(st, sizeof st, "%s", r + 10);
	}
	if (f) fclose(f);
	escape(ssid);
	if (!strcmp(st, "COMPLETED")) snprintf(b, n, ip[0] ? "%s · %s" : "%s", ssid, ip);
	else snprintf(b, n, "%s", T(st[0] ? "Not connected" : "Off"));
}

void ui_wifi_remember(const char *ssid, const char *pw) { wifi_launch("remember", ssid, pw); }

/* one line of the file: tab-separated fields */
static int fields(char *r, char **c, int max)
{
	int n = 0;
	r[strcspn(r, "\n")] = 0;
	for (char *p = r; n < max; n++) {
		c[n] = p;
		char *t = strchr(p, '\t');
		if (!t) { n++; break; }
		*t = 0;
		p = t + 1;
	}
	return n;
}

static FILE *wifi_file(const char *n)
{
	char p[96];
	snprintf(p, sizeof p, "%s/wifi.%s", wifi_dir, n);
	return fopen(p, "r");
}

/* wpa_cli writes non-printable characters as \xNN: here they become bytes again (UTF-8 included) */
static void escape(char *s)
{
	char *d = s;
	unsigned x;
	for (; *s; s++) {
		if (s[0] == '\\' && s[1] == 'x' && sscanf(s + 2, "%2x", &x) == 1) { *d++ = (char)x; s += 3; }
		else if (s[0] == '\\' && (s[1] == '\\' || s[1] == '"')) *d++ = *++s;
		else *d++ = *s;
	}
	*d = 0;
}

static int secured(const char *flags) { return strstr(flags, "WPA") || strstr(flags, "WEP") || strstr(flags, "SAE"); }

typedef struct { char ssid[72]; int dbm, ghz5, closed; } network_t;

static void wifi_rows(void)
{
	char r[256], *c[8], ssid[72] = "", ip[24] = "", state[32] = "", bssid[24] = "";
	network_t v[40];
	int nv = 0, ns = 0;
	char saved[24][72], cur[72] = "";
	FILE *f = wifi_file("state");
	while (f && fgets(r, sizeof r, f)) {
		r[strcspn(r, "\n")] = 0;
		if (!strncmp(r, "ssid=", 5)) snprintf(ssid, sizeof ssid, "%s", r + 5);
		else if (!strncmp(r, "ip_box=", 7)) snprintf(ip, sizeof ip, "%s", r + 7);
		else if (!strncmp(r, "wpa_state=", 10)) snprintf(state, sizeof state, "%s", r + 10);
		else if (!strncmp(r, "bssid=", 6)) snprintf(bssid, sizeof bssid, "%s", r + 6);
	}
	if (f) fclose(f);
	escape(ssid);
	if ((f = wifi_file("saved"))) {
		while (ns < 24 && fgets(r, sizeof r, f)) {
			int n = fields(r, c, 4);
			if (n < 2 || !c[1][0]) continue;
			escape(c[1]);
			snprintf(saved[ns], 72, "%s", c[1]);
			if (n == 4 && strstr(c[3], "CURRENT")) snprintf(cur, sizeof cur, "%s", c[1]);
			ns++;
		}
		fclose(f);
	}
	int dbm_now = 0, ghz5_now = 0;
	if ((f = wifi_file("networks"))) {
		while (fgets(r, sizeof r, f)) {
			if (fields(r, c, 5) < 5 || !c[4][0]) continue;     /* hidden networks: without a name they cannot be chosen */
			escape(c[4]);
			int dbm = atoi(c[2]), i;
			if (!strcmp(c[0], bssid)) { dbm_now = dbm; ghz5_now = atoi(c[1]) > 4000; }
			for (i = 0; i < nv && strcmp(v[i].ssid, c[4]); i++) ;
			if (i == nv) { if (nv == 40) continue; nv++; v[i].dbm = -200; }
			if (dbm <= v[i].dbm) continue;                    /* for the same name the strongest antenna counts */
			snprintf(v[i].ssid, sizeof v[i].ssid, "%s", c[4]);
			v[i].dbm = dbm;
			v[i].ghz5 = atoi(c[1]) > 4000;
			v[i].closed = secured(c[3]);
		}
		fclose(f);
	}
	for (int i = 1; i < nv; i++)       /* strongest first */
		for (int j = i; j > 0 && v[j].dbm > v[j - 1].dbm; j--) { network_t t = v[j]; v[j] = v[j - 1]; v[j - 1] = t; }

	int su = !strcmp(state, "COMPLETED");
	char below[128], seg[32] = "";
	if (dbm_now) snprintf(seg, sizeof seg, "%s", dbm_now > -55 ? "Excellent" : dbm_now > -67 ? "Good" : dbm_now > -78 ? "Weak" : "Very weak");
	if (su) snprintf(below, sizeof below, "%s", ssid);
	else snprintf(below, sizeof below, "%s", !state[0] ? "Off" : !strcmp(state, "SCANNING") || !strcmp(state, "DISCONNECTED") || !strcmp(state, "INACTIVE") ? "No network" : "Connecting…");
	const char *pill = su && ip[0] ? "Connected" : su ? "Getting address…" : state[0] ? "Not connected" : "Off";
	const char *col = su && ip[0] ? "34D399" : su ? "FBBF24" : "94A3B8";
	char *L[9];
#define ROW(...) do { const char *_a[] = { __VA_ARGS__ }; int _n = sizeof _a / sizeof *_a; for (int _i = 0; _i < _n; _i++) L[_i] = (char *)_a[_i]; ui_window_row(L, _n); } while (0)
	ROW("DET", "wifi", "Wi-Fi", below, "", pill, col, "");
	ROW("DT", "Networks");
	if (su) {
		ROW("DS", "Connection");
		ROW("DR", "Network", ssid);
		ROW("DR", "Address", ip[0] ? ip : "waiting for the router");
		if (seg[0]) ROW("DR", ghz5_now ? "Signal · 5 GHz" : "Signal · 2.4 GHz", seg);
	}
	if (ns) {
		ROW("DS", "Saved networks");
		for (int i = 0; i < ns; i++) {
			int c1 = !strcmp(saved[i], cur) && su, view = 0;
			for (int j = 0; j < nv; j++) view |= !strcmp(v[j].ssid, saved[i]);
			ROW("DV", "wifi_use", saved[i], saved[i], c1 ? "1" : "-1", c1 || view ? "1" : "0", view ? "wifi" : "wifi_off", "", "");
		}
	}
	ROW("DS", nv ? "Other networks" : "Searching for networks…");
	for (int i = 0; i < nv; i++) {
		int already = 0;
		for (int j = 0; j < ns; j++) already |= !strcmp(saved[j], v[i].ssid);
		if (!already) ROW("DV", "wifi_new", v[i].ssid, v[i].ssid, "-1", "1", v[i].closed ? "wifi_password" : "wifi", "", "");
	}
	ROW("DB", "wifi_search", "", "Search again", "update", "94A3B8", "1", "", "");
	if (cur[0]) {
		char d[128];
		snprintf(d, sizeof d, T("Forget %s?"), cur);
		ROW("DB", "wifi_forget", cur, "Forget", "wifi_off", "F87171", "1", d, "The box will not rejoin this network by itself.");
	}
	ROW("DF", "wifi");
#undef ROW
}

/* ------------------------------------------------------------ password keyboard */
static void key_close(lv_event_t *e)
{
	(void)e;
	if (key_box) { lv_obj_delete_async(key_box); key_box = NULL; }   /* also closes from an event of its children */
}

static void key_done(lv_event_t *e)
{
	if (key_box && key_cb(lv_textarea_get_text(key_ta))) key_close(e);
}

static int password_wifi(const char *pw)
{
	size_t n = strlen(pw);
	if (n < 8 || n > 63 || strpbrk(pw, "\t\n")) { ui_alert("The password must be 8 to 63 characters"); return 0; }
	wifi_launch("connect", key_ssid, pw);
	deck_command("wifi_save", key_ssid, pw);
	ui_alert("Connecting");
	return 1;
}

static void key_eye(lv_event_t *e)
{
	int hidden = lv_textarea_get_password_mode(key_ta);
	lv_textarea_set_password_mode(key_ta, !hidden);
	text(lv_obj_get_child(lv_event_get_current_target(e), 0), hidden ? ICO_LOCK : ICO_WIFI_PASSWORD);
}

static void key_button(lv_event_t *e)
{
	if (lv_event_get_code(e) == LV_EVENT_READY) key_done(e);
	else if (lv_event_get_code(e) == LV_EVENT_CANCEL) key_close(e);
}

/* full-screen keyboard: title, starting text, secret field or not; cb decides what to do with it */
static void keyboard(const char *title, const char *initial, int secret, int (*cb)(const char *))
{
	const char *ssid = title;
	key_close(NULL);
	key_cb = cb;
	key_box = base(lv_layer_top());
	lv_obj_set_size(key_box, 1024, 600);
	lv_obj_set_style_bg_color(key_box, C(0), 0);
	lv_obj_set_style_bg_opa(key_box, 190, 0);
	lv_obj_add_flag(key_box, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_USER_1);
	lv_obj_t *p = card(key_box, 904, 572);
	lv_obj_set_pos(p, 104, 14);                  /* glass like the other cards */
	lv_obj_set_style_pad_all(p, 0, 0);
	lv_obj_add_flag(p, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_t *t = label(p, &f_s26, C_TXT, ssid);
	lv_obj_set_pos(t, 28, 22);
	lv_obj_t *x = rounded(p, 48, &i_28, ICO_CLOSE, key_close);
	lv_obj_align(x, LV_ALIGN_TOP_RIGHT, -16, 14);

	key_ta = lv_textarea_create(p);
	lv_textarea_set_one_line(key_ta, true);
	lv_textarea_set_password_mode(key_ta, secret);
	lv_textarea_set_password_show_time(key_ta, 800);
	lv_textarea_set_max_length(key_ta, 63);
	if (secret) lv_textarea_set_placeholder_text(key_ta, T("Password"));
	lv_textarea_set_text(key_ta, initial);
	lv_obj_set_size(key_ta, 744, 60);
	lv_obj_set_pos(key_ta, 28, 80);
	lv_obj_set_style_text_font(key_ta, &lv_font_montserrat_20, 0);
	lv_obj_set_style_text_color(key_ta, C(C_TXT), 0);
	lv_obj_set_style_text_color(key_ta, C(C_TXT3), LV_PART_TEXTAREA_PLACEHOLDER);
	lv_obj_set_style_bg_color(key_ta, C(0x0B1020), 0);
	lv_obj_set_style_bg_opa(key_ta, LV_OPA_COVER, 0);
	lv_obj_set_style_border_width(key_ta, 2, 0);
	lv_obj_set_style_border_color(key_ta, C(acc), 0);
	lv_obj_set_style_radius(key_ta, 16, 0);
	lv_obj_set_style_pad_hor(key_ta, 18, 0);
	lv_obj_set_style_pad_ver(key_ta, 16, 0);
	lv_obj_set_style_bg_color(key_ta, C(acc), LV_PART_CURSOR);
	lv_obj_add_state(key_ta, LV_STATE_FOCUSED);
	if (secret) {
		lv_obj_t *o = rounded(p, 60, &i_28, ICO_WIFI_PASSWORD, key_eye);
		lv_obj_set_pos(o, 786, 80);
	} else lv_obj_set_width(key_ta, 818);

	lv_obj_t *k = lv_keyboard_create(p);
	lv_keyboard_set_textarea(k, key_ta);
	lv_obj_set_size(k, 904, 410);
	lv_obj_align(k, LV_ALIGN_BOTTOM_MID, 0, 0);
	lv_obj_set_style_bg_opa(k, LV_OPA_TRANSP, 0);
	lv_obj_set_style_border_width(k, 0, 0);
	lv_obj_set_style_pad_all(k, 14, 0);
	lv_obj_set_style_pad_gap(k, 8, 0);
	lv_obj_set_style_text_font(k, &lv_font_montserrat_20, LV_PART_ITEMS);
	lv_obj_set_style_text_color(k, C(C_TXT), LV_PART_ITEMS);
	lv_obj_set_style_bg_color(k, C(0x2A3650), LV_PART_ITEMS);
	lv_obj_set_style_bg_opa(k, LV_OPA_COVER, LV_PART_ITEMS);
	lv_obj_set_style_bg_color(k, C(0x1E2840), LV_PART_ITEMS | LV_STATE_CHECKED);
	lv_obj_set_style_text_color(k, C(C_TXT2), LV_PART_ITEMS | LV_STATE_CHECKED);
	lv_obj_set_style_bg_color(k, C(acc), LV_PART_ITEMS | LV_STATE_PRESSED);
	lv_obj_set_style_radius(k, 12, LV_PART_ITEMS);
	lv_obj_set_style_border_width(k, 0, LV_PART_ITEMS);
	lv_obj_set_style_shadow_width(k, 0, LV_PART_ITEMS);
	/* on the field, not on the keyboard: so Enter confirms too, and the OK key does not arrive twice */
	lv_obj_add_event_cb(key_ta, key_button, LV_EVENT_READY, NULL);
	lv_obj_add_event_cb(key_ta, key_button, LV_EVENT_CANCEL, NULL);
	enter(p, 40, 180);
}

static void ask_password(const char *ssid)
{
	snprintf(key_ssid, sizeof key_ssid, "%s", ssid);
	keyboard(ssid, "", 1, password_wifi);
}

/* ------------------------------------------------------------ commands and loop */
int ui_wifi_command(const char *act, const char *id, const char *val)
{
	(void)val;
	if (!strcmp(act, "wifi_search")) { wifi_launch("search", "", ""); return 1; }
	if (!strcmp(act, "wifi_use")) { wifi_launch("connect", id, ""); ui_alert("Connecting"); return 1; }
	if (!strcmp(act, "wifi_new")) {
		char r[256], *c[6];
		int closed = 1;
		FILE *f = wifi_file("networks");
		while (f && fgets(r, sizeof r, f))
			if (fields(r, c, 5) == 5) { escape(c[4]); if (!strcmp(c[4], id)) closed = secured(c[3]); }
		if (f) fclose(f);
		if (closed) ask_password(id);
		else { wifi_launch("connect", id, ""); deck_command("wifi_save", id, ""); }
		return 1;
	}
	if (!strcmp(act, "wifi_forget")) wifi_launch("forget", id, "");   /* and deckd knows it too */
	return 0;
}

static void wifi_loop(lv_timer_t *t)
{
	(void)t;
	if (wifi_pid > 0 && waitpid(wifi_pid, NULL, WNOHANG) == wifi_pid) wifi_pid = 0;
	int opened = win_box && !strcmp(win_k, "wifi");
	if (opened && wifi_search_alle++ % 15 == 0) wifi_launch("search", "", "");
	if (!wifi_pid && wifi_n) {
		pid_t p = vfork();   /* fork would copy the tables of a process tens of MB big */
		if (p == 0) {
			execl("/bin/wifi", "wifi", wifi_queue[0][0], wifi_queue[0][1], wifi_queue[0][2], (char *)NULL);
			_exit(127);
		}
		if (p > 0) wifi_pid = p;
		memmove(wifi_queue, wifi_queue + 1, sizeof wifi_queue[0] * --wifi_n);
		memset(wifi_queue[wifi_n], 0, sizeof wifi_queue[0]);   /* the password does not stay in memory */
	}
	if (opened) wifi_rows();
}

void ui_wifi_open(void)
{
	ui_window_open("wifi", "Wi-Fi");
	wifi_search_alle = 0;
	wifi_rows();
}

static void su_icon_network(lv_event_t *e) { (void)e; ui_wifi_open(); }

static void wifi_create(void)
{
	const char *d = getenv("WIFI_DIR");
	if (d) snprintf(wifi_dir, sizeof wifi_dir, "%s", d);
	lv_timer_create(wifi_loop, 1000, NULL);
}
