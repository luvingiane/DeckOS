/* Glass over the video: blurs zones of a YUV420 frame in place. The plane is shrunk 16 times (averages), softened
 * and enlarged again only inside the zones. radius = rounded corners, in plane pixels. */
#ifndef GLASS_VIDEO_H
#define GLASS_VIDEO_H
#include <stdint.h>
#include <string.h>
#define VV_MAX (1024 / 8 + 2)

typedef struct { int x1, y1, x2, y2, r; } vv_zone_t;       /* edges included */

static void vv_plan(uint8_t *p, int w, int h, int step, const vv_zone_t *z, int n)
{
	static uint16_t g[2][80 * VV_MAX];
	int gw = w / step, gh = h / step;
	if (gw > VV_MAX || gh > 80 || gw < 2 || gh < 2) return;
	for (int y = 0; y < gh; y++) for (int x = 0; x < gw; x++) {      /* one row in 4 is enough: it gets softened afterwards */
		uint32_t s = 0;
		for (int k = 1; k < step; k += 4) { const uint8_t *q = p + (y * step + k) * w + x * step; for (int i = 0; i < step; i++) s += q[i]; }
		g[0][y * gw + x] = s * 16 / (step * (step / 4));
	}
	for (int turn = 0; turn < 2; turn++) {
		uint16_t *a = g[turn], *b = g[!turn];
		for (int y = 0; y < gh; y++) for (int x = 0; x < gw; x++) {
			int x0 = x ? x - 1 : 0, x1 = x < gw - 1 ? x + 1 : x, y0 = y ? y - 1 : 0, y1 = y < gh - 1 ? y + 1 : y;
			b[y * gw + x] = (a[y0 * gw + x0] + a[y0 * gw + x1] + a[y1 * gw + x0] + a[y1 * gw + x1] + 2 * (a[y0 * gw + x] + a[y1 * gw + x] + a[y * gw + x0] + a[y * gw + x1]) + 4 * a[y * gw + x]) >> 4;
		}
	}
	for (int i = 0; i < n; i++) for (int y = z[i].y1 < 0 ? 0 : z[i].y1; y <= z[i].y2 && y < h; y++) {
		int d = y - z[i].y1 < z[i].y2 - y ? y - z[i].y1 : z[i].y2 - y, rien = 0, r = z[i].r;
		if (d < r) while (rien < r && (r - rien) * (r - rien) + (r - d) * (r - d) > r * r) rien++;
		int x1 = z[i].x1 + rien, x2 = z[i].x2 - rien;
		if (x1 < 0) x1 = 0;
		if (x2 >= w) x2 = w - 1;
		int f = y * 256 / step - 128;
		if (f < 0) f = 0;
		if (f > (gh - 1) * 256 - 1) f = (gh - 1) * 256 - 1;
		const uint16_t *a = g[0] + (f >> 8) * gw, *b = a + gw;
		f &= 255;
		uint8_t *o = p + y * w;
		for (int x = x1; x <= x2;) {                          /* in steps: inside a cell the value changes by a fixed step */
			int t = x * 256 / step - 128;
			if (t < 0) t = 0;
			if (t > (gw - 1) * 256 - 1) t = (gw - 1) * 256 - 1;
			int c = t >> 8, end = ((c + 1) * 256 + 128) * step / 256;
			if (end > x2 + 1 || c == gw - 2) end = x2 + 1;
			if (end <= x) end = x + 1;
			int s = a[c] * (256 - f) + b[c] * f, e = a[c + 1] * (256 - f) + b[c + 1] * f;
			int v = s + ((e - s) >> 8) * (t & 255), dv = (e - s) / step, lo = s < e ? s : e, hi = s < e ? e : s;
			for (; x < end; x++, v += dv) o[x] = (v < lo ? lo : v > hi ? hi : v) >> 12;
		}
	}
}

/* zones in coordinates of the sw x sh screen the w x h frame is stretched over */
static void video_glass(uint8_t *y, uint8_t *u, uint8_t *v, int w, int h, int sw, int sh, const vv_zone_t *z, int n)
{
	vv_zone_t a[12], b[12];              /* dock, 8 tiles (2x4), call and game */
	if (n > 12) n = 12;
	for (int i = 0; i < n; i++) {
		a[i] = (vv_zone_t){ z[i].x1 * w / sw, z[i].y1 * h / sh, (z[i].x2 + 1) * w / sw - 1, (z[i].y2 + 1) * h / sh - 1, z[i].r * w / sw };
		b[i] = (vv_zone_t){ a[i].x1 / 2, a[i].y1 / 2, a[i].x2 / 2, a[i].y2 / 2, a[i].r / 2 };
	}
	vv_plan(y, w, h, 16, a, n);
	vv_plan(u, w / 2, h / 2, 8, b, n);
	vv_plan(v, w / 2, h / 2, 8, b, n);
}
#endif
