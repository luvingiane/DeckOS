/* Deck on the box: framebuffer, touch, link to deckd on the PC, brightness and screen off. */
#include "lvgl/lvgl.h"
#include "model.h"
#include "proto.h"
#include "jpeg_c906.h"
#include "video_layer.h"
#include "box_audio.h"
#include "video_glass.h"
#include <arpa/inet.h>
#include <errno.h>
#include <signal.h>
#include <ucontext.h>
#include <fcntl.h>
#include <poll.h>
#include <linux/fb.h>
#include <linux/input.h>
#include <netinet/in.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/reboot.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

#include "sha256.h"

#define SERVER_IP "192.168.7.1"
#define SERVER_PORT 8765
#define BL "/sys/class/backlight/backlight/"

static state_t S;
static int sock = -1;
static uint32_t last_datum, next_attempt;
static int screen_off, bright_current = -1;
static int say_screen;      /* deckd sends the spectrum only with the screen on */
/* link: the cable first (192.168.7.1), then the deckds reachable over WiFi (DECKD row, in /tmp/deck.addresses) */
static int su_wifi, candidate, force_wifi;
static int cur = -1, probe;          /* candidate of the active link (0 = cable); next best one to try */
static int tent_fd = -1, tent_i;          /* link in progress, without stopping the interface */
static uint32_t tent_t0;
static char ip_locale[24] = "192.168.7.2";
static uint32_t test_cable;
static lv_obj_t *veil;   /* covers the screen when off: the first touch turns it on and presses nothing */

static uint32_t tick_ms(void)
{
	struct timespec t;
	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

/* ------------------------------------------------------------ backlight */
static void write_bright(int perc)
{
	if (perc == bright_current) return;
	int max = 100;
	FILE *f = fopen(BL "max_brightness", "r");
	if (f) { if (fscanf(f, "%d", &max) != 1) max = 100; fclose(f); }
	f = fopen(BL "brightness", "w");
	if (f) { fprintf(f, "%d\n", perc * max / 100); fclose(f); }
	if (!perc != !bright_current || bright_current < 0) say_screen = 1;
	bright_current = perc;
}

static void wake(lv_event_t *e)
{
	(void)e;
	screen_off = 0;
	if (veil) { lv_obj_delete(veil); veil = NULL; }
	write_bright(S.box_brightness ? S.box_brightness : 80);
	lv_display_trigger_activity(NULL);
}

static void shutdown_screen(void)
{
	if (screen_off) return;
	screen_off = 1;
	write_bright(0);
	veil = lv_obj_create(lv_layer_sys());
	lv_obj_remove_style_all(veil);
	lv_obj_set_size(veil, 1024, 600);
	lv_obj_set_style_bg_color(veil, lv_color_hex(0), 0);
	lv_obj_set_style_bg_opa(veil, LV_OPA_COVER, 0);
	lv_obj_add_flag(veil, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_add_event_cb(veil, wake, LV_EVENT_PRESSED, NULL);
}

void deck_wake(void) { if (screen_off) wake(NULL); else lv_display_trigger_activity(NULL); }

/* ------------------------------------------------------------ commands */
static void transmit(const char *row)
{
	if (sock < 0) return;
	size_t n = strlen(row), off = 0;
	while (off < n) {
		ssize_t k = send(sock, row + off, n - off, MSG_NOSIGNAL);
		if (k <= 0) { if (errno == EAGAIN) { usleep(2000); continue; } close(sock); sock = -1; return; }
		off += k;
	}
}

void deck_command(const char *act, const char *id, const char *val)
{
	if (ui_wifi_command(act, id, val)) return;
	if (!strcmp(act, "box_brightness")) { S.box_brightness = atoi(val); write_bright(S.box_brightness); }
	if (!strcmp(act, "shutdown")) S.shutdown_s = atoi(val);
	if (!strcmp(act, "screen_off")) { shutdown_screen(); return; }
	if (!strcmp(act, "restart_box")) { sync(); reboot(RB_AUTOBOOT); return; }
	char b[256];
	snprintf(b, sizeof b, "C\t%s\t%s\t%s\n", act, id, val);
	transmit(b);
}

/* ------------------------------------------------------------ link */
static void video_off(void);
static char disp_read[8];     /* the Home layout the deck started with */

/* key and addresses come only over the cable: they stay in RAM (later on the SD), files readable by root only */
static void save_file(const char *p, const char *t)
{
	char tmp[64];
	snprintf(tmp, sizeof tmp, "%s.n", p);
	int fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC, 0600);
	if (fd < 0) return;
	ssize_t k = write(fd, t, strlen(t));
	close(fd);
	if (k == (ssize_t)strlen(t)) rename(tmp, p);
}

void proto_key(const char *hex) { if (strlen(hex) == 64) save_file("/tmp/deck.key", hex); }
void proto_addresses(const char *lista) { save_file("/tmp/deck.addresses", lista); }

/* over WiFi deckd asks for proof of the key: HMAC-SHA256(key, number) */
void proto_challenge(const char *number)
{
	char hex[80] = "", row[96];
	uint8_t k[32], h[32];
	FILE *f = fopen("/tmp/deck.key", "r");
	if (!f || !fgets(hex, sizeof hex, f) || strlen(hex) < 64) { if (f) fclose(f); return; }
	fclose(f);
	for (int i = 0; i < 32; i++) { unsigned x; sscanf(hex + 2 * i, "%2x", &x); k[i] = (uint8_t)x; }
	hmac_sha256(k, 32, number, strlen(number), h);
	int n = snprintf(row, sizeof row, "REPLY\t");
	for (int i = 0; i < 32; i++) n += snprintf(row + n, sizeof row - n, "%02x", h[i]);
	snprintf(row + n, sizeof row - n, "\n");
	transmit(row);
	memset(k, 0, sizeof k);
	say_screen = 1;
}

/* candidate i: 0 = cable, then the file's "ip:port" addresses; 0 if missing */
static int address(int i, char *ip, int *port)
{
	if (i == 0) { snprintf(ip, 24, "%s", SERVER_IP); *port = SERVER_PORT; return 1; }
	char l[512] = "";
	FILE *f = fopen("/tmp/deck.addresses", "r");
	if (!f) return 0;
	if (!fgets(l, sizeof l, f)) l[0] = 0;
	fclose(f);
	char *p = l;
	for (int k = 1; p && *p; k++) {
		char *v = strchr(p, ',');
		if (v) *v++ = 0;
		if (k == i) return sscanf(p, "%23[0-9.]:%d", ip, port) == 2;
		p = v;
	}
	return 0;
}

void proto_snapshot(const state_t *n)
{
	{       /* the speaker: deckd says when it streams to the box, and from where (the deckd of this link) */
		char ip[24];
		int port;
		int ok = cur >= 0 && address(cur, ip, &port);
		box_audio_set(ok ? n->box_audio : 0, n->box_volume, ok ? ip : NULL);
	}
	static char disp[8] = "row";
	if (disp_read[0]) { snprintf(disp, sizeof disp, "%s", disp_read); disp_read[0] = 0; }   /* the one it started with: before the comparison */
	int lang = n->lang[0] && strcmp(n->lang, lang_current()), home = n->home_layout[0] && strcmp(n->home_layout, disp);
	if (lang || home) {
		/* pages are built at startup: to change language or Home layout the deck restarts (init runs it again in 1 s) */
		FILE *f = fopen("/tmp/deck.lang", "w");
		if (f) { fputs(n->lang[0] ? n->lang : lang_current(), f); fclose(f); }
		if ((f = fopen("/tmp/deck.home", "w"))) { fputs(n->home_layout[0] ? n->home_layout : disp, f); fclose(f); }
		video_off();
		exit(0);
	}

	int bright_before = S.box_brightness;
	S = *n;
	S.wifi = su_wifi;
	snprintf(S.ip_box, sizeof S.ip_box, "%s", ip_locale);
	if (S.box_brightness != bright_before && !screen_off) write_bright(S.box_brightness);
	ui_update(&S);
	last_datum = tick_ms();
}

static void disconnect(void)
{
	if (sock >= 0) close(sock);
	sock = -1;
	proto_reset();
}

/* the new link replaces the previous one */
static void adopt(int fd, int i, uint32_t now)
{
	if (sock >= 0) disconnect();
	sock = fd;
	cur = i;
	su_wifi = i > 0;
	struct sockaddr_in me;
	socklen_t l = sizeof me;
	if (!getsockname(fd, (struct sockaddr *)&me, &l)) inet_ntop(AF_INET, &me.sin_addr, ip_locale, sizeof ip_locale);
	proto_reset();
	last_datum = now;
	say_screen = !su_wifi;   /* without the cable the first line must be the answer to the challenge */
	candidate = probe = 0;
	test_cable = now + 10000;
}

/* starts connecting to candidate i; 0 if it is not in the list */
static int start(int i, uint32_t now)
{
	char ip[24];
	int port;
	if (!address(i, ip, &port)) return 0;
	struct sockaddr_in a = { .sin_family = AF_INET, .sin_port = htons(port) };
	int fd = socket(AF_INET, SOCK_STREAM | SOCK_NONBLOCK, 0);
	if (fd < 0) return 1;
	if (inet_pton(AF_INET, ip, &a.sin_addr) != 1 || (connect(fd, (struct sockaddr *)&a, sizeof a) < 0 && errno != EINPROGRESS)) { close(fd); return 1; }
	tent_fd = fd; tent_i = i; tent_t0 = now;
	return 1;
}

static void network(void)
{
	static char buf[65536];
	uint32_t now = tick_ms();
	/* one attempt at a time, non-blocking: when it answers it becomes the link (even replacing a worse one) */
	if (tent_fd >= 0) {
		struct pollfd p = { .fd = tent_fd, .events = POLLOUT };
		int ready = poll(&p, 1, 0) > 0, err = 0;
		socklen_t l = sizeof err;
		if (ready) getsockopt(tent_fd, SOL_SOCKET, SO_ERROR, &err, &l);
		if (ready && !err) { int fd = tent_fd; tent_fd = -1; adopt(fd, tent_i, now); }
		else if (ready || now - tent_t0 > 1500) { close(tent_fd); tent_fd = -1; }
	}
	if (tent_fd < 0 && sock < 0 && now >= next_attempt) {
		/* no link: the cable, then the deckds in the list, then the cable again */
		if (candidate == 0 && force_wifi) candidate = 1;
		if (!start(candidate, now)) { candidate = 0; next_attempt = now + 1000; }
		else candidate++;
	} else if (tent_fd < 0 && sock >= 0 && cur > 0 && now >= test_cable) {
		/* on a fallback path: every 10 s the better ones are retried (cable, PC with a desktop) */
		if (probe >= cur) { probe = 0; test_cable = now + 10000; }
		else { int i = probe++; if (!(i == 0 && force_wifi)) start(i, now); }
	}
	/* no data for 6 s (deckd writes at least every second): the link is dead, look for another */
	if (sock >= 0 && now - last_datum > 6000) disconnect();
	if (say_screen && sock >= 0) { say_screen = 0; transmit(screen_off ? "C\tscreen\t\t0\n" : "C\tscreen\t\t1\n"); }
	/* at most ~4 MB per round: the interface stays responsive while a background arrives */
	for (int rpm = 0; sock >= 0 && rpm < 64; rpm++) {
		ssize_t k = recv(sock, buf, sizeof buf, 0);
		if (k == 0 || (k < 0 && errno != EAGAIN)) { disconnect(); break; }
		if (k < 0) break;
		last_datum = tick_ms();
		if (proto_data(buf, k) < 0) { disconnect(); break; }
	}
	if (S.connected && (sock < 0 || tick_ms() - last_datum > 4000)) {
		S.connected = 0;   /* the data stays as it was; the interface goes into reduced mode */
		ui_update(&S);
	}
}

/* ------------------------------------------------------------ video: deckd/video.py, port 8766 */
#define VIDEO_MAX (512 * 1024)
static int vsock = -1;
static uint8_t *vbuf;
static uint32_t vread, vnext;
static char vwho[48];
static int vfull;
static jpeg_t vj;
static int vslot[4], vshown;
static int in_fade;           /* swap() is showing the controls' fade */
static uint32_t v_n, v_dec, v_copy;

/* closes the link; the last frame stays on screen until video_off() removes it */
static void video_detach(void)
{
	if (vsock >= 0) close(vsock);
	vsock = -1;
	free(vbuf); free(vj.y); vbuf = vj.y = NULL; vread = 0; vwho[0] = 0;
}

static void video_off(void)
{
	video_detach();
	vshown = 0;
	if (sv.fd >= 0) { sv_close(); lv_obj_invalidate(lv_screen_active()); }
}

static int video_draw(const uint8_t *d, int n)
{
	uint32_t a = tick_ms();
	if (!jpeg_decode(&vj, d, n)) return 0;
	lv_area_t ar[12];
	vv_zone_t z[12];
	if (!in_fade) ui_video_slot(vslot);     /* during the fade the video stays where it was, then grows */
	int nz = ui_video_glasses(ar, 12);
	/* the whole frame, cropped sides included, in screen pixels */
	int all = LV_MAX(vslot[2], vslot[3] * vj.mw / vj.mh), outside = (all - vslot[2]) / 2;
	for (int i = 0; i < nz; i++) z[i] = (vv_zone_t){ ar[i].x1 - vslot[0] + outside, ar[i].y1 - vslot[1], ar[i].x2 - vslot[0] + outside, ar[i].y2 - vslot[1], 22 };
	if (nz && vslot[2]) video_glass(vj.y, vj.cb, vj.cr, vj.mw, vj.mh, all, vslot[3], z, nz);
	uint32_t b = tick_ms();
	int new = sv.fd < 0;
	if (!sv_open(vj.mw, vj.mh)) return 0;
	if (new) lv_obj_invalidate(lv_screen_active());        /* so far drawn without transparency */
	uint8_t *o = sv_next();
	int y = vj.mw * vj.mh;
	memcpy(o, vj.y, y); memcpy(o + y, vj.cb, y / 4); memcpy(o + y * 5 / 4, vj.cr, y / 4);
	v_dec += b - a;
	sv_show(1, vslot[0], vslot[1], vslot[2], vslot[3]);
	vshown = 1;
	v_copy += tick_ms() - b;
	v_n++;
	return 1;
}

static void video(void)
{
	int full;
	const char *chi = screen_off ? "" : ui_video_chi(&full);
	if (!chi[0] && in_fade) return;          /* closing would make LVGL redraw inside its own drawing */
	if (!chi[0]) { if (vsock >= 0 || sv.fd >= 0) video_off(); return; }
	if (vsock >= 0 && (strcmp(chi, vwho) || full != vfull)) { video_detach(); vnext = 0; }
	int r[4];
	ui_video_slot(r);
	if (vshown && !in_fade && memcmp(r, vslot, sizeof r)) { memcpy(vslot, r, sizeof r); sv_show(0, r[0], r[1], r[2], r[3]); }   /* even with the video paused */
	if (vsock < 0) {
		if (tick_ms() < vnext) return;
		vnext = tick_ms() + 1000;
		struct sockaddr_in a = { .sin_family = AF_INET, .sin_port = htons(SERVER_PORT + 1) };
		inet_pton(AF_INET, SERVER_IP, &a.sin_addr);
		vsock = socket(AF_INET, SOCK_STREAM, 0);
		struct timeval tv = { 0, 300000 };
		setsockopt(vsock, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
		char r[64];
		int n = snprintf(r, sizeof r, "%s\t%d\n", chi, full);
		vbuf = malloc(VIDEO_MAX + 4);
		vj.cap = 1024 * 576; vj.y = malloc(vj.cap * 3 / 2); vj.cb = vj.y + vj.cap; vj.cr = vj.cb + vj.cap / 4;
		if (!vbuf || !vj.y || connect(vsock, (struct sockaddr *)&a, sizeof a) < 0 || send(vsock, r, n, MSG_NOSIGNAL) != n) { video_detach(); return; }
		fcntl(vsock, F_SETFL, O_NONBLOCK);
		snprintf(vwho, sizeof vwho, "%s", chi);
		vfull = full;
	}
	for (;;) {
		uint32_t serve = 4;
		if (vread >= 4) {
			memcpy(&serve, vbuf, 4);
			if (in_fade && (!serve || serve > VIDEO_MAX)) return;
			if (!serve || serve > VIDEO_MAX) { video_off(); ui_video_close(); ui_app_close(); return; }       /* closed or minimized: back to the deck */
			serve += 4;
		}
		if (vread == serve) {
			vread = 0;
			if (video_draw(vbuf + 4, serve - 4) && ui_video_awake()) lv_display_trigger_activity(NULL);
			if (send(vsock, "", 1, MSG_NOSIGNAL) != 1) video_detach();
			return;          /* one frame per round: finger and network are read in between */
		}
		ssize_t k = recv(vsock, vbuf + vread, serve - vread, 0);
		if (k == 0 || (k < 0 && errno != EAGAIN)) { video_detach(); return; }
		if (k < 0) return;
		vread += k;
	}
}

/* ------------------------------------------------------------ touch */
static const char *find_touch(void)
{
	static char p[64];
	for (int i = 0; i < 8; i++) {
		char name[64] = "";
		snprintf(p, sizeof p, "/dev/input/event%d", i);
		int fd = open(p, O_RDONLY);
		if (fd < 0) continue;
		ioctl(fd, EVIOCGNAME(sizeof name - 1), name);
		close(fd);
		if (strstr(name, "oodix") || strstr(name, "ouch")) return p;
	}
	return "/dev/input/event0";
}

/* ------------------------------------------------------------ screen
 * Two screens in display memory: draw on the hidden one and swap them at vertical sync,
 * without copies or tearing. The deck's kernel maps them cached (box/kernel.patch): before the swap the rows
 * must be written to memory by hand. With a kernel that gives a single screen it falls back to drawing in RAM and copying. */
#define WIDE 1024
#define HIGH 600
#define SCREEN (WIDE * HIGH * 4)
static uint8_t *fb;
static int fb_fd, fb_due;
static struct fb_var_screeninfo fb_var;
static uint32_t frames, pixel, waiting;

static void clean_cache(const uint8_t *p, size_t n)
{
	const uint8_t *q = (const uint8_t *)((uintptr_t)p & ~63ul);
	for (; q < p + n; q += 64) __asm__ volatile("th.dcache.cva %0" :: "r"(q));
}

/* The panel is off by one pixel: the last column shows up on the left, before the first. A copy of the
 * first, opaque, goes there, so the interface continues on the left instead of the video's right edge peeking out.
 * shortcut: one column in 1024 is lost; the real fix is the panel timings, at the next kernel reload */
static void column(uint8_t *px, int y1, int y2)
{
	uint32_t *p = (uint32_t *)px;
	for (int y = y1; y <= y2; y++) p[y * WIDE + WIDE - 1] = p[y * WIDE] | 0xff000000u;
}

static void show_screen(uint8_t *px)
{
	__asm__ volatile("th.sync.s");
	fb_var.yoffset = px == fb ? 0 : HIGH;
	uint32_t t = tick_ms();
	if (sv.fd < 0 || sv_swap_ui(fb_var.yoffset) < 0) ioctl(fb_fd, FBIOPAN_DISPLAY, &fb_var);
	waiting += tick_ms() - t;
	frames++;
}

/* The controls over the video fade in or out. Nothing is redrawn: the ready pixels are scaled
 * (premultiplied, so a multiply is enough), alternating the two screens, while the video keeps going.
 * new = the screen just drawn and not shown yet; at the end it is the visible one, as LVGL expects. */
#define DISS_MS 200
#define DISS_X 0           /* everything, dock included (in full-screen PiP it disappears too); even, to work two pixels at a time */
static void fade_commands(uint8_t *new, int towards)
{
	uint8_t *other = new == fb ? fb + SCREEN : fb, *con = towards > 0 ? new : other, *dst = other;
	const int w = WIDE - DISS_X;
	uint32_t *c = malloc(w * HIGH * 4);
	if (!c) return;
	for (int y = 0; y < HIGH; y++) memcpy(c + y * w, con + (y * WIDE + DISS_X) * 4, w * 4);
	const uint64_t M = 0x00ff00ff00ff00ffull;
	uint32_t t0 = tick_ms(), f;
	int steps = 0;
	in_fade = 1;
	do {
		uint32_t e = tick_ms() - t0 + 16;
		f = e >= DISS_MS ? 256 : e * 256 / DISS_MS;
		uint64_t k = towards > 0 ? f : 256 - f;
		dst = f == 256 ? new : dst == new ? other : new;
		if (f == 256 && fb_var.yoffset == (uint32_t)(new == fb ? 0 : HIGH)) { dst = other; f = 255; }   /* already on screen: one more round */
		for (int y = 0; y < HIGH; y++) {
			const uint64_t *s = (const uint64_t *)(c + y * w);
			uint64_t *o = (uint64_t *)(dst + (y * WIDE + DISS_X) * 4);
			for (int x = 0; x < w / 2; x++) o[x] = ((s[x] & M) * k >> 8 & M) | ((s[x] >> 8 & M) * k & ~M);
		}
		column(dst, 0, HIGH - 1);
		clean_cache(dst, SCREEN);
		show_screen(dst);
		steps++;
		if (f < 256) video();
	} while (f < 256);
	in_fade = 0;
	FILE *pf = fopen("/tmp/deck.prof", "a");
	if (pf) { fprintf(pf, "  fade: %d steps in %u ms\n", steps, tick_ms() - t0); fclose(pf); }
	free(c);
}

static void swap(lv_display_t *d, const lv_area_t *a, uint8_t *px)
{
	pixel += lv_area_get_size(a);
	if (sv.fd >= 0) ui_video_veil((uint32_t *)px, a);
	if (a->x1 == 0 || a->x2 == WIDE - 1) column(px, a->y1, a->y2);
	if (lv_display_flush_is_last(d)) {
		clean_cache(px, SCREEN);   /* everything: LVGL also copied the areas changed before */
		int v = ui_video_fade();
		if (v && sv.fd >= 0 && fb_due) fade_commands(px, v);
		if (fb_var.yoffset != (uint32_t)(px == fb ? 0 : HIGH)) show_screen(px);
	}
	lv_display_flush_ready(d);
}

static void copy_screen(lv_display_t *d, const lv_area_t *a, uint8_t *px)
{
	size_t n = lv_area_get_width(a) * 4;
	for (int y = a->y1; y <= a->y2; y++) {
		size_t o = ((size_t)y * WIDE + a->x1) * 4;
		memcpy(fb + o, px + o, n);
		clean_cache(fb + o, n);
	}
	__asm__ volatile("th.sync.s");
	if (lv_display_flush_is_last(d)) frames++;
	lv_display_flush_ready(d);
}

static void open_screen(void)
{
	struct fb_fix_screeninfo f;
	fb_fd = open("/dev/fb0", O_RDWR);
	if (fb_fd < 0 || ioctl(fb_fd, FBIOGET_FSCREENINFO, &f) < 0 || ioctl(fb_fd, FBIOGET_VSCREENINFO, &fb_var) < 0
	    || f.line_length != WIDE * 4) { perror("/dev/fb0"); exit(1); }
	fb_due = fb_var.yres_virtual >= 2 * HIGH && f.smem_len >= 2 * SCREEN;
	fb = mmap(NULL, SCREEN * (1 + fb_due), PROT_READ | PROT_WRITE, MAP_SHARED, fb_fd, 0);
	void *buf = fb_due ? fb + SCREEN : aligned_alloc(64, SCREEN);
	if (fb == MAP_FAILED || !buf) { perror("screen memory"); exit(1); }
	lv_display_t *d = lv_display_create(WIDE, HIGH);
	lv_display_set_buffers(d, buf, fb_due ? fb : NULL, SCREEN, LV_DISPLAY_RENDER_MODE_DIRECT);
	lv_display_set_flush_cb(d, fb_due ? swap : copy_screen);
}

/* LVGL's reader drains the queue in one go: finger down and up in the same round = lost tap.
 * Here we stop at every state change and ask to be called again for the rest. */
static int touch_fd = -1;
static void read_touch(lv_indev_t *in, lv_indev_data_t *d)
{
	static lv_point_t p;
	static int down, said;   /* said: last state handed to LVGL */
	struct input_event e;
	(void)in;
	while (read(touch_fd, &e, sizeof e) == sizeof e) {
		if (e.type == EV_ABS && e.code == ABS_X) p.x = e.value;
		else if (e.type == EV_ABS && e.code == ABS_Y) p.y = e.value;
		else if (e.type == EV_KEY && e.code == BTN_TOUCH) down = e.value;
		else if (e.type == EV_SYN && e.code == SYN_REPORT && down != said) {
			d->continue_reading = true;
			break;
		}
	}
	said = down;
	d->point = p;
	d->state = down ? LV_INDEV_STATE_PRESSED : LV_INDEV_STATE_RELEASED;
}

/* sampling profiler: echo profile > /tmp/deck.cmd, after 5 s the addresses are in /tmp/deck.pc
 * (tools/profile.sh turns them into functions) */
static uint32_t pc[5000];
static volatile int pc_n = -1;
static void sample(int s, siginfo_t *i, void *u)
{
	(void)s; (void)i;
	if (pc_n >= 0 && pc_n < 5000) pc[pc_n++] = ((ucontext_t *)u)->uc_mcontext.__gregs[0];
}
static void profile(void)
{
	struct sigaction a = { .sa_sigaction = sample, .sa_flags = SA_SIGINFO | SA_RESTART };
	struct itimerval t = { { 0, 2000 }, { 0, 2000 } };
	sigaction(SIGPROF, &a, NULL);
	pc_n = 0;
	setitimer(ITIMER_PROF, &t, NULL);
}
static void profile_end(void)
{
	struct itimerval z = { { 0, 0 }, { 0, 0 } };
	setitimer(ITIMER_PROF, &z, NULL);
	FILE *f = fopen("/tmp/deck.pc", "w");
	for (int i = 0; f && i < pc_n; i++) fprintf(f, "%x\n", pc[i]);
	if (f) fclose(f);
	pc_n = -1;
}

/* debug from telnet: echo "page N" (or "wake", "scroll", "open guest:lxc:102") > /tmp/deck.cmd */
static void command_debug(void)
{
	FILE *f = fopen("/tmp/deck.cmd", "r");
	if (!f) return;
	char b[80] = "", k[64];
	int n;
	if (fgets(b, sizeof b, f)) {
		if (sscanf(b, "page %d", &n) == 1) { ui_window_close(); ui_show_page(n); }
		else if (!strncmp(b, "wake", 4)) wake(NULL);
		else if (!strncmp(b, "profile", 7)) profile();
		else if (!strncmp(b, "photo", 5)) {   /* the visible screen, once the frame is done */
			FILE *o = fopen("/tmp/photo.tmp", "w");
			if (o) { fwrite(fb + (fb_due ? fb_var.yoffset * WIDE * 4 : 0), 1, SCREEN, o); fclose(o); rename("/tmp/photo.tmp", "/tmp/photo"); }
		}
		else if (!strncmp(b, "scroll", 6)) ui_test_scroll();
		else if (!strncmp(b, "outputs", 7)) ui_test_outputs();
		else if (!strncmp(b, "close", 5)) ui_test_players(0);
		else if (!strncmp(b, "only", 4)) ui_video_test_only();
		else if (sscanf(b, "video %63s", k) == 1) { if (k[0] == '{') ui_video_open(k); else ui_video_close(); }
		else if (sscanf(b, "open %63s", k) == 1) ui_window_open(k, "");
		else if (sscanf(b, "app %63s", k) == 1) ui_app_open(k);            /* "app web:leonidual" */
		else if (!strncmp(b, "net wifi", 8)) { force_wifi = 1; disconnect(); }   /* WiFi test with the cable attached */
		else if (!strncmp(b, "net cable", 9)) { force_wifi = 0; disconnect(); }
	}
	fclose(f);
	unlink("/tmp/deck.cmd");
}

int main(void)
{
	lv_init();
	lv_tick_set_cb(tick_ms);
	open_screen();
	touch_fd = open(find_touch(), O_RDONLY | O_NONBLOCK);
	lv_indev_t *in = lv_indev_create();
	lv_indev_set_type(in, LV_INDEV_TYPE_POINTER);
	lv_indev_set_read_cb(in, read_touch);
	lv_indev_set_scroll_limit(in, 20);   /* a fingertip moves more than the default 10 px */
	proto_set_clock = 1;

	memset(&S, 0, sizeof S);
	S.box_brightness = 80; S.shutdown_s = 60;
	snprintf(S.network, sizeof S.network, "Offline");
	S.mixed = S.repeat = S.pos = -1;
	snprintf(S.version, sizeof S.version, "2.0");
	snprintf(S.ip_box, sizeof S.ip_box, "192.168.7.2");
	snprintf(S.mode_network, sizeof S.mode_network, "auto");
	write_bright(S.box_brightness);
	char lin[4] = "";
	FILE *fl = fopen("/tmp/deck.lang", "r");
	if (fl) { if (fgets(lin, sizeof lin, fl)) lang_set(lin); fclose(fl); }
	snprintf(disp_read, sizeof disp_read, "row");
	if ((fl = fopen("/tmp/deck.home", "r"))) { if (!fgets(disp_read, sizeof disp_read, fl)) snprintf(disp_read, sizeof disp_read, "row"); fclose(fl); }
	ui_home_layout(disp_read);
	ui_create();
	ui_update(&S);

	/* profile: network and rendering times, every 5 s in /tmp/deck.prof (cleared at every start) */
	FILE *pf = fopen("/tmp/deck.prof", "w");
	if (pf) fclose(pf);
	uint32_t pr_t0 = tick_ms(), pr_network = 0, pr_lv = 0, pr_n = 0, pr_max = 0;
	long minute = -1;
	for (;;) {
		uint32_t a = tick_ms();
		network();
		video();
		uint32_t b = tick_ms();
		pr_network += b - a;
		if (!screen_off && S.shutdown_s > 0 && lv_display_get_inactive_time(NULL) > (uint32_t)S.shutdown_s * 1000)
			shutdown_screen();
		long m = (time(NULL) + proto_tz) / 60;
		if (m != minute) { minute = m; ui_minute(); }
		uint32_t t = lv_timer_handler();
		uint32_t c = tick_ms();
		pr_lv += c - b; pr_n++;
		if (c - b > pr_max) pr_max = c - b;
		if (pr_n % 50 == 0) command_debug();
		if (c - pr_t0 >= 5000) {
			if (pc_n > 500) profile_end();
			FILE *f = fopen("/tmp/deck.prof", "a");
			if (f) { fprintf(f, "%u ms: net %u lv %u loops %u fps %.1f worst %u kpx %u draw %.1f wait %.1f\n", c - pr_t0, pr_network, pr_lv, pr_n, frames * 1000.0 / (c - pr_t0), pr_max, frames ? pixel / frames / 1000 : 0,
					frames ? (double)(pr_lv - waiting) / frames : 0, frames ? (double)waiting / frames : 0); fclose(f); }
			f = v_n ? fopen("/tmp/deck.prof", "a") : NULL;
			if (f) { fprintf(f, "  video: %.1f a second, decode %.1f ms, copy %.1f ms\n", v_n * 1000.0 / (c - pr_t0), (double)v_dec / v_n, (double)v_copy / v_n); fclose(f); }
			v_n = v_dec = v_copy = 0;
			pr_t0 = c; pr_network = pr_lv = pr_n = pr_max = frames = pixel = waiting = 0;
		}
		if (vsock >= 0) t = LV_MIN(t, 2);
		usleep((t > 10 ? 10 : t) * 1000);
	}
}
