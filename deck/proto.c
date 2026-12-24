/* Protocol with deckd: text lines separated by tabs and IMG blocks of pixels.
 * Shared by box and simulator: proto_data() receives the bytes as they arrive. */
#include "lvgl/lvgl.h"
#include "model.h"
#include "proto.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/time.h>
#include <time.h>

#define MAX_IMG 192    /* logos, avatars, brands: small; the big ones have their own limit (img_make_room) */

state_t proto_new;
long proto_tz = 3600;          /* local time offset, sent by deckd */
int proto_set_clock;    /* the box sets the system clock, the simulator does not */

/* ------------------------------------------------------------ images */
typedef struct { char k[24]; lv_image_dsc_t dsc; uint8_t *px; uint32_t use; } img_t;
static img_t img[MAX_IMG];
static uint32_t img_clock;
static img_t in_incoming;        /* incoming IMG block: the pixels follow the header line */
static size_t in_missing, in_read;
static char row[65536];
static size_t row_n;

const void *deck_image(const char *k)
{
	if (!k || !k[0]) return NULL;
	for (int i = 0; i < MAX_IMG; i++)
		if (img[i].px && !strcmp(img[i].k, k)) { img[i].use = ++img_clock; return &img[i].dsc; }
	return NULL;
}

static void img_free(img_t *i)
{
	if (!i->px) return;
	ui_image_removed(&i->dsc);
	free(i->px);
	i->px = NULL;
	i->k[0] = 0;
}

static void img_save(void)
{
	int lib = -1, old = 0;
	for (int i = 0; i < MAX_IMG; i++) {
		if (img[i].px && !strcmp(img[i].k, in_incoming.k)) { lib = i; break; }
		if (!img[i].px) { if (lib < 0) lib = i; continue; }
		if (img[i].use < img[old].use) old = i;
	}
	if (lib < 0) { img_free(&img[old]); lib = old; }
	/* same key: same pixels, the descriptor stays at the same address and points to the new ones */
	uint8_t *olds = img[lib].px;
	img[lib] = in_incoming;
	img[lib].use = ++img_clock;
	img[lib].dsc.data = img[lib].px;
	free(olds);
	in_incoming.px = NULL;
}

/* art and background weigh over 1 MB each: only those of the current and the previous track are kept (for the fade) */
static void img_fai_slot(char kind)
{
	for (;;) {
		int n = 0, v = -1;
		for (int i = 0; i < MAX_IMG; i++) {
			if (!img[i].px || img[i].k[0] != kind || img[i].k[1] == 'w' || !strcmp(img[i].k, in_incoming.k)) continue;   /* 'w': the chosen background, it stays */
			n++;
			if (v < 0 || img[i].use < img[v].use) v = i;
		}
		if (n < 2) return;
		img_free(&img[v]);
	}
}

static int img_start(const char *r)
{
	char k[24], fmt;
	int w, h;
	unsigned long len;
	if (sscanf(r, "IMG\t%23s\t%d\t%d\t%lu\t%c", k, &w, &h, &len, &fmt) != 5) return 0;
	static const struct { char c; int cf, byte, row; } F[] = {
		{ 'A', LV_COLOR_FORMAT_ARGB8888, 4, 4 }, { '5', LV_COLOR_FORMAT_RGB565, 2, 2 }, { 'M', LV_COLOR_FORMAT_RGB565A8, 3, 2 },
		{ 'X', LV_COLOR_FORMAT_XRGB8888, 4, 4 } };   /* X: like the screen, copied without converting (chosen background and glass) */
	int f = 0;
	while (f < 4 && F[f].c != fmt) f++;
	if (f == 4 || w <= 0 || h <= 0 || w > 1024 || h > 600 || len != (unsigned long)w * h * F[f].byte) return 0;
	memset(&in_incoming, 0, sizeof in_incoming);
	snprintf(in_incoming.k, sizeof in_incoming.k, "%s", k);
	if (strchr("hsvtqp", k[0])) img_fai_slot(k[0]);
	in_incoming.px = malloc(len);   /* if memory runs out the pixels are dropped: better no cover than disconnected */
	in_incoming.dsc.header.magic = LV_IMAGE_HEADER_MAGIC;
	in_incoming.dsc.header.cf = F[f].cf;
	in_incoming.dsc.header.w = w;
	in_incoming.dsc.header.h = h;
	in_incoming.dsc.header.stride = w * F[f].row;
	in_incoming.dsc.data_size = len;
	in_missing = len;
	in_read = 0;
	return 1;
}

/* ------------------------------------------------------------ clock */
void deck_now(char *now, unsigned long n_now, char *data, unsigned long n_data)
{
	static const char *G[] = { "Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday" };
	static const char *M[] = { "January", "February", "March", "April", "May", "June", "July", "August",
				   "September", "October", "November", "December" };
	time_t t = time(NULL) + proto_tz;
	struct tm tm;
	gmtime_r(&t, &tm);
	if (tm.tm_year < 120) {   /* never synced with the PC: no made-up time */
		snprintf(now, n_now, "--:--");
		snprintf(data, n_data, " ");
		return;
	}
	snprintf(now, n_now, "%02d:%02d", tm.tm_hour, tm.tm_min);
	if (!strcmp(lang_current(), "en"))   /* Sunday, December 21 */
		snprintf(data, n_data, "%s, %s %d", G[tm.tm_wday], M[tm.tm_mon], tm.tm_mday);
	else snprintf(data, n_data, "%s %d %s", T(G[tm.tm_wday]), tm.tm_mday, T(M[tm.tm_mon]));   /* Domenica 21 dicembre */
}

static void set_now(long epoch)
{
	if (!proto_set_clock) return;
	struct timeval tv;
	gettimeofday(&tv, NULL);
	if (labs(tv.tv_sec - epoch) < 2) return;
	tv.tv_sec = epoch;
	tv.tv_usec = 0;
	settimeofday(&tv, NULL);
}

/* ------------------------------------------------------------ rows */
static void copy(char *d, size_t n, const char *s) { snprintf(d, n, "%s", s ? s : ""); }

static void row_received(char *r)
{
	state_t *N = &proto_new;
	char *c[20] = { 0 };          /* G has 17 */
	int n = 0;
	for (char *p = r; n < 20; n++) {
		c[n] = p;
		char *t = strchr(p, '\t');
		if (!t) { n++; break; }
		*t = 0;
		p = t + 1;
	}
	if (!strcmp(c[0], "BEGIN")) { memset(N, 0, sizeof *N); N->commands = 1; return; }   /* old deckds do not send it */
	if (!strcmp(c[0], "END")) { N->connected = 1; copy(N->ip_box, sizeof N->ip_box, "192.168.7.2"); proto_snapshot(N); return; }
	/* before the windows: DECKD starts with D too */
	if (!strcmp(c[0], "KEY") && n >= 2) { proto_key(c[1]); return; }
	if (!strcmp(c[0], "DECKD") && n >= 2) { proto_addresses(c[1]); return; }
	if (!strcmp(c[0], "CHALLENGE") && n >= 2) { proto_challenge(c[1]); return; }
	if (c[0][0] == 'D') { ui_window_row(c, n); return; }
	if (!strcmp(c[0], "WIFI") && n >= 3) { ui_wifi_remember(c[1], c[2]); return; }
	if (!strcmp(c[0], "W") && n >= 2) { ui_video_open(c[1]); return; }
	if (!strcmp(c[0], "MAPPOS") && n >= 4) { ui_map_pos(atoi(c[1]), atoi(c[2]), atoi(c[3])); return; }
	if (!strcmp(c[0], "WP")) { ui_show_page(1); ui_video_only(1); return; }
	if (!strcmp(c[0], "N") && n >= 2) { ui_alert(c[1]); return; }
	if (!strcmp(c[0], "F") && n >= 2) {
		uint8_t v[64];
		int k = 0;
		unsigned x;
		for (const char *p = c[1]; k < 64 && sscanf(p, "%2x", &x) == 1; p += 2) v[k++] = x;
		ui_spectrum(v, k);
		return;
	}
	if (!strcmp(c[0], "S") && n >= 3) {
		const char *k = c[1], *v = c[2];
		if (!strcmp(k, "network")) copy(N->network, sizeof N->network, v);
		else if (!strcmp(k, "epoch")) set_now(atol(v));
		else if (!strcmp(k, "tz")) proto_tz = atol(v);
		else if (!strcmp(k, "pc_name")) copy(N->pc_name, sizeof N->pc_name, v);
		else if (!strcmp(k, "volume")) N->volume = atoi(v);
		else if (!strcmp(k, "mute")) N->mute = atoi(v);
		else if (!strcmp(k, "play")) N->in_playback = atoi(v);
		else if (!strcmp(k, "title")) copy(N->title, sizeof N->title, v);
		else if (!strcmp(k, "artist")) copy(N->artist, sizeof N->artist, v);
		else if (!strcmp(k, "album")) copy(N->album, sizeof N->album, v);
		else if (!strcmp(k, "player")) copy(N->player, sizeof N->player, v);
		else if (!strcmp(k, "output")) copy(N->output, sizeof N->output, v);
		else if (!strcmp(k, "art")) copy(N->art, sizeof N->art, v);
		else if (!strcmp(k, "glass")) copy(N->glass, sizeof N->glass, v);
		else if (!strcmp(k, "home")) {
			char *p = c[2];
			for (N->n_home = 0; N->n_home < MAX_HOME && p; N->n_home++) { char *f = strchr(p, '|'); if (f) *f++ = 0; copy(N->home[N->n_home], sizeof N->home[0], p); p = f; }
		}
		else if (!strcmp(k, "ts")) N->ts = atoi(v);
		else if (!strcmp(k, "pip_si")) N->pip_si = atoi(v);
		else if (!strcmp(k, "pip")) copy(N->pip, sizeof N->pip, v);
		else if (!strcmp(k, "game")) copy(N->game, sizeof N->game, v);
		else if (!strcmp(k, "game_id")) copy(N->game_id, sizeof N->game_id, v);
		else if (!strcmp(k, "game_friends")) copy(N->game_friends, sizeof N->game_friends, v);
		else if (!strcmp(k, "game_logo")) copy(N->game_logo, sizeof N->game_logo, v);
		else if (!strcmp(k, "game_logo_p")) copy(N->game_logo_p, sizeof N->game_logo_p, v);
		else if (!strcmp(k, "game_perf")) copy(N->game_perf, sizeof N->game_perf, v);
		else if (!strcmp(k, "game_since")) N->game_since = atol(v);
		else if (!strcmp(k, "game_min")) N->game_min = atoi(v);
		else if (!strcmp(k, "pos")) N->pos = atoi(v);
		else if (!strcmp(k, "duration")) N->duration = atoi(v);
		else if (!strcmp(k, "mixed")) N->mixed = atoi(v);
		else if (!strcmp(k, "repeat")) N->repeat = atoi(v);
		else if (!strcmp(k, "forward")) N->forward = atoi(v);
		else if (!strcmp(k, "back")) N->back = atoi(v);
		else if (!strcmp(k, "background")) copy(N->background, sizeof N->background, v);
		else if (!strcmp(k, "accent")) N->accent = strtoul(v, NULL, 16);
		else if (!strcmp(k, "lights_conf")) N->lights_conf = atoi(v);
		else if (!strcmp(k, "srv_conf")) N->srv_conf = atoi(v);
		else if (!strcmp(k, "ai_conf")) N->ai_conf = atoi(v);
		else if (!strcmp(k, "lights_ok")) N->lights_ok = atoi(v);
		else if (!strcmp(k, "lights_msg")) copy(N->lights_msg, sizeof N->lights_msg, v);
		else if (!strcmp(k, "srv_name")) copy(N->srv_name, sizeof N->srv_name, v);
		else if (!strcmp(k, "srv_ok")) N->srv_ok = atoi(v);
		else if (!strcmp(k, "srv_cpu")) N->srv_cpu = atoi(v);
		else if (!strcmp(k, "srv_mem")) N->srv_mem = atoi(v);
		else if (!strcmp(k, "srv_core")) N->srv_core = atoi(v);
		else if (!strcmp(k, "srv_ram_tot")) N->srv_ram_tot = atoi(v);
		else if (!strcmp(k, "srv_ver")) copy(N->srv_ver, sizeof N->srv_ver, v);
		else if (!strcmp(k, "srv_uptime")) copy(N->srv_uptime, sizeof N->srv_uptime, v);
		else if (!strcmp(k, "monitor_brightness")) N->monitor_brightness = atoi(v);
		else if (!strcmp(k, "monitor_ok")) N->monitor_ok = atoi(v);
		else if (!strcmp(k, "box_brightness")) N->box_brightness = atoi(v);
		else if (!strcmp(k, "box_audio")) N->box_audio = atoi(v);
		else if (!strcmp(k, "box_volume")) N->box_volume = atoi(v);
		else if (!strcmp(k, "lang")) copy(N->lang, sizeof N->lang, v);
		else if (!strcmp(k, "home_layout")) copy(N->home_layout, sizeof N->home_layout, v);
		else if (!strcmp(k, "pause_s")) N->pause_s = atoi(v);
		else if (!strcmp(k, "airplay_s")) N->airplay_s = atoi(v);
		else if (!strcmp(k, "commands")) N->commands = atoi(v);
		else if (!strcmp(k, "seek")) N->seek = atoi(v);
		else if (!strcmp(k, "background_fixed")) copy(N->background_fixed, sizeof N->background_fixed, v);
		else if (!strcmp(k, "glass_fixed")) copy(N->glass_fixed, sizeof N->glass_fixed, v);
		else if (!strcmp(k, "glass_mode")) copy(N->glass_mode, sizeof N->glass_mode, v);
		else if (!strcmp(k, "background_si")) N->background_si = atoi(v);
		else if (!strcmp(k, "desktop")) N->desktop = atoi(v);
		else if (!strcmp(k, "clock")) copy(N->clock, sizeof N->clock, v);
		else if (!strcmp(k, "dock_hidden")) copy(N->dock_hidden, sizeof N->dock_hidden, v);
		else if (!strcmp(k, "mode_network")) copy(N->mode_network, sizeof N->mode_network, v);
		else if (!strcmp(k, "shutdown")) N->shutdown_s = atoi(v);
		else if (!strcmp(k, "version")) copy(N->version, sizeof N->version, v);
	} else if (!strcmp(c[0], "Y") && n >= 7 && N->n_players < MAX_PLAYERS) {
		player_t *x = &N->players[N->n_players++];
		copy(x->k, sizeof x->k, c[1]); copy(x->name, sizeof x->name, c[2]); copy(x->title, sizeof x->title, c[3]);
		copy(x->artist, sizeof x->artist, c[4]); x->plays = atoi(c[5]); x->chosen = atoi(c[6]);
	} else if (!strcmp(c[0], "U") && n >= 5 && N->n_outputs < MAX_OUTPUTS) {
		output_t *u = &N->outputs[N->n_outputs++];
		copy(u->id, sizeof u->id, c[1]); copy(u->name, sizeof u->name, c[2]); copy(u->kind, sizeof u->kind, c[3]);
		u->active = atoi(c[4]);
	} else if (!strcmp(c[0], "L") && n >= 7 && N->n_lights < MAX_LIGHTS) {
		light_t *l = &N->lights[N->n_lights++];
		copy(l->id, sizeof l->id, c[1]); copy(l->name, sizeof l->name, c[2]); copy(l->room, sizeof l->room, c[3]);
		l->on = atoi(c[4]); l->bright = atoi(c[5]); l->dimmer = atoi(c[6]);
	} else if (!strcmp(c[0], "G") && n >= 13 && N->n_guest < MAX_GUEST) {
		guest_t *g = &N->guest[N->n_guest++];
		copy(g->id, sizeof g->id, c[1]); copy(g->name, sizeof g->name, c[2]); copy(g->kind, sizeof g->kind, c[3]);
		copy(g->state, sizeof g->state, c[4]); copy(g->ip, sizeof g->ip, c[5]);
		g->cpu = atoi(c[6]); g->ncpu = atoi(c[7]); g->mem = atoi(c[8]); g->maxmem = atoi(c[9]);
		g->disk = atoi(c[10]); g->uptime = atoi(c[11]);
		copy(g->tag, sizeof g->tag, c[12]);
		if (n > 15) { copy(g->brand, sizeof g->brand, c[14]); copy(g->brand40, sizeof g->brand40, c[15]); }
		copy(g->gpu, sizeof g->gpu, n > 16 ? c[16] : "");
		/* app: name|logo|update,... */
		for (char *a = n > 13 ? c[13] : NULL, *end; a && *a && g->n_app < MAX_GAPP; a = end) {
			end = strchr(a, ',');
			if (end) *end++ = 0;
			gapp_t *x = &g->app[g->n_app++];
			char *p1 = strchr(a, '|'), *p2 = p1 ? strchr(p1 + 1, '|') : NULL;
			if (p1) *p1 = 0;
			if (p2) *p2 = 0;
			copy(x->name, sizeof x->name, a);
			copy(x->logo, sizeof x->logo, p1 ? p1 + 1 : "");
			x->agg = p2 ? atoi(p2 + 1) : 0;
		}
	} else if (!strcmp(c[0], "V") && n >= 6) {
		N->voice = 1;
		copy(N->voice_channel, sizeof N->voice_channel, c[1]); copy(N->voice_place, sizeof N->voice_place, c[2]);
		N->voice_mute = atoi(c[3]); N->voice_deaf = atoi(c[4]); N->voice_since = atol(c[5]);
	} else if (!strcmp(c[0], "P") && n >= 5 && N->n_pers < MAX_PERS) {
		person_t *p = &N->pers[N->n_pers++];
		copy(p->name, sizeof p->name, c[1]); copy(p->logo, sizeof p->logo, c[2]);
		p->speaks = atoi(c[3]); p->mute = atoi(c[4]);
	} else if (!strcmp(c[0], "I") && n >= 9) {
		int *v[] = { &N->ai_today_c, &N->ai_today_t, &N->ai_month_c, &N->ai_month_t, &N->ai_job, &N->ai_progress, &N->ai_queue, &N->ai_stopped };
		N->ai = 1;
		for (int i = 0; i < 8; i++) *v[i] = atoi(c[i + 1]);
	} else if (!strcmp(c[0], "O") && n >= 4 && N->n_mon < 4) {
		copy(N->mon[N->n_mon].id, sizeof N->mon[0].id, c[1]); copy(N->mon[N->n_mon].name, sizeof N->mon[0].name, c[2]);
		N->mon[N->n_mon++].bright = atoi(c[3]);
	} else if (!strcmp(c[0], "X") && n >= 7 && N->n_wid < MAX_WID) {
		typeof(N->wid[0]) *w = &N->wid[N->n_wid++];
		copy(w->id, sizeof w->id, c[1]); copy(w->ico, sizeof w->ico, c[2]); copy(w->val, sizeof w->val, c[3]);
		copy(w->name, sizeof w->name, c[4]); copy(w->sub, sizeof w->sub, c[5]); w->col = strtoul(c[6], NULL, 16);
		copy(w->logo, sizeof w->logo, n > 7 ? c[7] : "");
	} else if (!strcmp(c[0], "Q") && n >= 5 && N->n_lim < 3) {
		copy(N->lim[N->n_lim].chi, sizeof N->lim[0].chi, c[1]); copy(N->lim[N->n_lim].name, sizeof N->lim[0].name, c[2]);
		N->lim[N->n_lim].resta = atoi(c[3]); copy(N->lim[N->n_lim++].note, sizeof N->lim[0].note, c[4]);
	} else if (!strcmp(c[0], "M") && n >= 4 && N->n_mod < 6) {
		copy(N->mod[N->n_mod].name, sizeof N->mod[0].name, c[1]); N->mod[N->n_mod].n = atoi(c[2]); N->mod[N->n_mod++].cent = atoi(c[3]);
	} else if (!strcmp(c[0], "J") && n >= 4 && N->n_job < 5) {
		copy(N->job[N->n_job].title, sizeof N->job[0].title, c[1]); copy(N->job[N->n_job].state, sizeof N->job[0].state, c[2]);
		copy(N->job[N->n_job++].model, sizeof N->job[0].model, c[3]);
	} else if (!strcmp(c[0], "R") && n >= 5 && !N->arr_id[0]) {
		copy(N->arr_id, sizeof N->arr_id, c[1]); copy(N->arr_name, sizeof N->arr_name, c[2]); copy(N->arr_logo, sizeof N->arr_logo, c[3]);
		N->arr_group = atoi(c[4]);
	} else if (!strcmp(c[0], "K") && n >= 13 && N->n_pc < 8) {
		pc_t *p = &N->pc[N->n_pc++];
		copy(p->id, sizeof p->id, c[1]); copy(p->name, sizeof p->name, c[2]); copy(p->so, sizeof p->so, c[3]); copy(p->last, sizeof p->last, c[5]);
		int *v[] = { &p->here, &p->cpu, &p->mem, &p->maxmem, &p->disk, &p->temp, &p->uptime };
		p->alive = atoi(c[4]);
		for (int i = 0; i < 7; i++) *v[i] = atoi(c[6 + i]);
		p->batt = n > 13 ? atoi(c[13]) : -1;
		if (n > 14) copy(p->logo, sizeof p->logo, c[14]);
	} else if (!strcmp(c[0], "A") && n >= 5 && N->n_app < MAX_APP) {
		app_t *a = &N->app[N->n_app++];
		copy(a->id, sizeof a->id, c[1]); copy(a->name, sizeof a->name, c[2]); copy(a->logo, sizeof a->logo, c[3]);
		a->active = atoi(c[4]);
		a->pinned = n > 5 ? atoi(c[5]) : 1;
	}
}

/* ------------------------------------------------------------ byte stream */
void proto_reset(void)
{
	row_n = 0;
	if (in_missing) { free(in_incoming.px); in_incoming.px = NULL; in_missing = 0; }
}

int proto_data(const char *b, size_t n)
{
	while (n) {
		if (in_missing) {   /* an image's pixels */
			size_t k = n < in_missing ? n : in_missing;
			if (in_incoming.px) memcpy(in_incoming.px + in_read, b, k);
			in_read += k;
			in_missing -= k;
			b += k;
			n -= k;
			if (!in_missing && in_incoming.px) img_save();
			continue;
		}
		const char *nl = memchr(b, '\n', n);
		size_t k = nl ? (size_t)(nl - b) : n;
		if (row_n + k >= sizeof row) return -1;   /* impossible line: better to reconnect */
		memcpy(row + row_n, b, k);
		row_n += k;
		b += k;
		n -= k;
		if (!nl) break;
		b++;
		n--;
		row[row_n] = 0;
		row_n = 0;
		if (!strncmp(row, "IMG\t", 4)) {
			if (!img_start(row)) return -1;
		} else {
			row_received(row);
		}
	}
	return 0;
}
