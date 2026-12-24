/* The video on the display controller's YUV layer, below the interface (atomic DRM, without libdrm): the hardware does colors and scaling.
 * While it is open we own the DRM, and FBIOPAN_DISPLAY answers EBUSY: the interface's swap goes through here too. */
#ifndef LAYER_VIDEO_H
#define LAYER_VIDEO_H
#include <drm/drm.h>
#include <drm/drm_fourcc.h>
#include <drm/drm_mode.h>
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <unistd.h>

#define DRM_PLANE_TYPE_OVERLAY 0          /* in the kernel, not in the headers for programs */
#define DRM_PLANE_TYPE_PRIMARY 1
#define SV_BUF 3
static struct {
	int fd, w, h, turn, on;
	uint32_t crtc, vi, ui, fb[SV_BUF], handle[SV_BUF];
	uint8_t *px[SV_BUF];
	size_t len;
	uint32_t p[10], u_srcy, u_fb;    /* properties of the video layer; SRC_Y and FB_ID of the interface */
	uint32_t fb_suo, fb_my;         /* the same screen seen without and with transparency */
} sv = { .fd = -1 };
enum { SV_FB, SV_CRTC, SV_SX, SV_SY, SV_SW, SV_SH, SV_X, SV_Y, SV_W, SV_H };

static uint32_t sv_prop(uint32_t ogg, const char *name, uint64_t *val)
{
	uint32_t id[48]; uint64_t v[48];
	struct drm_mode_obj_get_properties g = { .props_ptr = (uintptr_t)id, .prop_values_ptr = (uintptr_t)v, .count_props = 48, .obj_id = ogg, .obj_type = DRM_MODE_OBJECT_PLANE };
	if (ioctl(sv.fd, DRM_IOCTL_MODE_OBJ_GETPROPERTIES, &g) < 0) return 0;
	for (uint32_t i = 0; i < g.count_props && i < 48; i++) {
		struct drm_mode_get_property q = { .prop_id = id[i] };
		if (ioctl(sv.fd, DRM_IOCTL_MODE_GETPROPERTY, &q) == 0 && !strcmp(q.name, name)) { if (val) *val = v[i]; return id[i]; }
	}
	return 0;
}

static int sv_commit(const uint32_t *ogg, const uint32_t *count, int n, const uint32_t *prop, const uint64_t *val, int flag)
{
	struct drm_mode_atomic a = { .flags = flag, .count_objs = n, .objs_ptr = (uintptr_t)ogg, .count_props_ptr = (uintptr_t)count, .props_ptr = (uintptr_t)prop, .prop_values_ptr = (uintptr_t)val };
	for (int i = 0; i < 40; i++) {
		if (ioctl(sv.fd, DRM_IOCTL_MODE_ATOMIC, &a) == 0) return 0;
		if (errno != EBUSY && errno != EINTR) return -1;
		usleep(1000);                /* the previous swap is still waiting for the sync */
	}
	return -1;
}

static void sv_free_old(void);
static int sv_show(int new, int x, int y, int w, int h);
static void sv_close(void)
{
	if (sv.fd < 0) return;
	if (sv.fb_my) {                     /* before closing its own goes back: removing the one shown would turn the panel off */
		uint32_t q = 1;
		uint64_t v = sv.fb_suo;
		sv_show(0, 0, 0, 0, 0);
		sv_commit(&sv.ui, &q, 1, &sv.u_fb, &v, 0);
	}
	sv_free_old();
	for (int i = 0; i < SV_BUF; i++) if (sv.px[i]) munmap(sv.px[i], sv.len);
	close(sv.fd);                        /* the kernel frees the buffers, turns the layer off and gives the screen back to the framebuffer */
	memset(&sv, 0, sizeof sv);
	sv.fd = -1;
}

/* Buffers of the requested size. The old ones stay until the first new frame has replaced them: no flashes when the size changes */
static struct { uint32_t fb[SV_BUF], handle[SV_BUF]; uint8_t *px[SV_BUF]; size_t len; } sv_v;

static void sv_free_old(void)
{
	for (int i = 0; i < SV_BUF; i++) {
		if (sv_v.px[i]) munmap(sv_v.px[i], sv_v.len);
		if (sv_v.fb[i]) ioctl(sv.fd, DRM_IOCTL_MODE_RMFB, &sv_v.fb[i]);
		struct drm_mode_destroy_dumb d = { .handle = sv_v.handle[i] };
		if (d.handle) ioctl(sv.fd, DRM_IOCTL_MODE_DESTROY_DUMB, &d);
	}
	memset(&sv_v, 0, sizeof sv_v);
}

static int sv_buffer(int w, int h)
{
	sv_free_old();
	memcpy(sv_v.fb, sv.fb, sizeof sv.fb); memcpy(sv_v.handle, sv.handle, sizeof sv.handle); memcpy(sv_v.px, sv.px, sizeof sv.px);
	sv_v.len = sv.len;
	memset(sv.fb, 0, sizeof sv.fb); memset(sv.handle, 0, sizeof sv.handle); memset(sv.px, 0, sizeof sv.px);
	sv.w = w; sv.h = h; sv.turn = 0;
	for (int i = 0; i < SV_BUF; i++) {
		struct drm_mode_create_dumb d = { .width = w, .height = h * 3 / 2, .bpp = 8 };
		if (ioctl(sv.fd, DRM_IOCTL_MODE_CREATE_DUMB, &d) < 0) return 0;
		sv.handle[i] = d.handle;
		sv.len = d.size;
		struct drm_mode_fb_cmd2 f = { .width = w, .height = h, .pixel_format = DRM_FORMAT_YUV420, .handles = { d.handle, d.handle, d.handle },
			.pitches = { d.pitch, d.pitch / 2, d.pitch / 2 }, .offsets = { 0, d.pitch * h, d.pitch * h * 5 / 4 } };
		struct drm_mode_map_dumb m = { .handle = d.handle };
		if (d.pitch != (uint32_t)w || ioctl(sv.fd, DRM_IOCTL_MODE_ADDFB2, &f) < 0 || ioctl(sv.fd, DRM_IOCTL_MODE_MAP_DUMB, &m) < 0) return 0;
		sv.fb[i] = f.fb_id;
		void *px = mmap(NULL, d.size, PROT_READ | PROT_WRITE, MAP_SHARED, sv.fd, m.offset);
		if (px == MAP_FAILED) return 0;
		sv.px[i] = px;
	}
	return 1;
}

/* 1 if ready. w, h: video size, multiples of 16 */
static int sv_open(int w, int h)
{
	if (sv.fd >= 0) {
		if (sv.w == w && sv.h == h) return 1;
		if (sv_buffer(w, h)) return 1;
		sv_close();
		return 0;
	}
	sv.fd = open("/dev/dri/card0", O_RDWR | O_CLOEXEC);
	if (sv.fd < 0) return 0;
	sv.w = w; sv.h = h;
	struct drm_set_client_cap c1 = { DRM_CLIENT_CAP_UNIVERSAL_PLANES, 1 }, c2 = { DRM_CLIENT_CAP_ATOMIC, 1 };
	uint32_t crtc[4], plans[8];
	struct drm_mode_card_res r = { .crtc_id_ptr = (uintptr_t)crtc, .count_crtcs = 4 };
	struct drm_mode_get_plane_res pr = { .plane_id_ptr = (uintptr_t)plans, .count_planes = 8 };
	if (ioctl(sv.fd, DRM_IOCTL_SET_CLIENT_CAP, &c1) < 0 || ioctl(sv.fd, DRM_IOCTL_SET_CLIENT_CAP, &c2) < 0
	    || ioctl(sv.fd, DRM_IOCTL_MODE_GETRESOURCES, &r) < 0 || ioctl(sv.fd, DRM_IOCTL_MODE_GETPLANERESOURCES, &pr) < 0) goto no;
	for (uint32_t i = 0; i < pr.count_planes && i < 8; i++) {
		uint64_t kind = 9;
		struct drm_mode_get_plane gp = { .plane_id = plans[i] };
		sv_prop(plans[i], "type", &kind);
		if (ioctl(sv.fd, DRM_IOCTL_MODE_GETPLANE, &gp) < 0) continue;
		if (kind == DRM_PLANE_TYPE_PRIMARY && gp.crtc_id) { sv.ui = plans[i]; sv.crtc = gp.crtc_id; sv.fb_suo = gp.fb_id; }
	}
	for (uint32_t i = 0; i < pr.count_planes && i < 8 && sv.crtc; i++) {
		uint64_t kind = 9;
		struct drm_mode_get_plane gp = { .plane_id = plans[i] };
		sv_prop(plans[i], "type", &kind);
		if (ioctl(sv.fd, DRM_IOCTL_MODE_GETPLANE, &gp) < 0) continue;
		for (uint32_t k = 0; k < r.count_crtcs && k < 4; k++) if (crtc[k] == sv.crtc && kind == DRM_PLANE_TYPE_OVERLAY && (gp.possible_crtcs >> k & 1)) sv.vi = plans[i];
	}
	if (!sv.vi) goto no;
	static const char *N[10] = { "FB_ID", "CRTC_ID", "SRC_X", "SRC_Y", "SRC_W", "SRC_H", "CRTC_X", "CRTC_Y", "CRTC_W", "CRTC_H" };
	for (int i = 0; i < 10; i++) if (!(sv.p[i] = sv_prop(sv.vi, N[i], NULL))) goto no;
	sv.u_srcy = sv_prop(sv.ui, "SRC_Y", NULL);
	if (!sv_buffer(w, h)) goto no;
	/* The interface over the video, with transparency: the same framebuffer memory, declared ARGB (premultiplied).
	 * Color encoding of the video, the default one: BT.709 limited range, as deckd sends it. */
	uint32_t zv = sv_prop(sv.vi, "zpos", NULL), zu = sv_prop(sv.ui, "zpos", NULL);
	sv.u_fb = sv_prop(sv.ui, "FB_ID", NULL);
	struct drm_mode_fb_cmd2 g = { .fb_id = sv.fb_suo };
	if (!zv || !zu || !sv.u_fb || ioctl(sv.fd, DRM_IOCTL_MODE_GETFB2, &g) < 0) goto no;
	{
		struct drm_mode_fb_cmd2 f = { .width = g.width, .height = g.height, .pixel_format = DRM_FORMAT_ARGB8888, .handles = { g.handles[0] }, .pitches = { g.pitches[0] }, .offsets = { g.offsets[0] } };
		int e = ioctl(sv.fd, DRM_IOCTL_MODE_ADDFB2, &f);
		struct drm_gem_close c = { .handle = g.handles[0] };
		ioctl(sv.fd, DRM_IOCTL_GEM_CLOSE, &c);
		if (e < 0) goto no;
		uint32_t o[2] = { sv.vi, sv.ui }, q[2] = { 1, 2 }, p[3] = { zv, zu, sv.u_fb };
		uint64_t v[3] = { 0, 1, f.fb_id };
		if (sv_commit(o, q, 2, p, v, 0) < 0) goto no;
		sv.fb_my = f.fb_id;
	}
	return 1;
no:
	perror("video layer");
	sv_close();
	return 0;
}

/* the buffer to write the next frame into: neither the shown one nor the waiting one */
static uint8_t *sv_next(void) { return sv.px[sv.turn]; }

/* show: new = there is a frame just written; w = 0 turns the layer off */
static int sv_show(int new, int x, int y, int w, int h)
{
	if (sv.fd < 0) return -1;
	int k = new ? sv.turn : (sv.turn + SV_BUF - 1) % SV_BUF;
	uint32_t o[1] = { sv.vi }, q[1] = { w ? 10 : 2 };
	int lw = w && sv.w * h > sv.h * w + sv.h * 16 ? (sv.h * w / h) & ~1 : sv.w;      /* wider than the slot: the sides are cropped */
	uint64_t v[10] = { w ? sv.fb[k] : 0, w ? sv.crtc : 0, (uint64_t)((sv.w - lw) / 2 & ~1) << 16, 0, (uint64_t)lw << 16, (uint64_t)sv.h << 16, x, y, w, h };
	int e = sv_commit(o, q, 1, sv.p, v, DRM_MODE_ATOMIC_NONBLOCK);
	if (new) {
		sv.turn = (sv.turn + 1) % SV_BUF;
		if (sv_v.fb[0] && ++sv.on > 2) { sv_free_old(); sv.on = 0; }      /* two swaps later nobody shows them anymore */
	}
	return e;
}

static int sv_swap_ui(int y)
{
	uint64_t v = (uint64_t)y << 16;
	uint32_t q = 1;
	return sv_commit(&sv.ui, &q, 1, &sv.u_srcy, &v, 0);
}
#endif
