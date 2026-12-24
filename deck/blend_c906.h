/* Faster blends for the C906 (LVGL's LV_DRAW_SW_ASM_CUSTOM hooks), 32-bit destination only.
 * The bottleneck is the DDR2: interleaved reads and writes cost three times as much as doing them in blocks,
 * so each row goes into the cache first and then gets worked on. Plain C: it works in the simulator too. */
#ifndef BLEND_C906_H
#define BLEND_C906_H
#include "lvgl/src/draw/sw/blend/lv_draw_sw_blend_private.h"
#include <stdint.h>

static inline void bl_load(const void *p, int byte)
{
	const volatile uint64_t *q = (const uint64_t *)((uintptr_t)p & ~63ul), *end = (const uint64_t *)((uintptr_t)p + byte);
	for (; q < end; q += 8) (void)*q;
}

static inline uint32_t bl_565(uint32_t c)
{
	uint32_t r = c >> 11, g = c >> 5 & 63, b = c & 31;
	return 0xff000000u | (r << 3 | r >> 2) << 16 | (g << 2 | g >> 4) << 8 | (b << 3 | b >> 2);
}

static inline uint32_t bl_mix(uint32_t s, uint32_t d, uint32_t a)   /* a: 0..256 */
{
	uint32_t n = 256 - a;
	return 0xff000000u | (((s & 0xff00ff) * a + (d & 0xff00ff) * n) >> 8 & 0xff00ff)
	       | (((s >> 8 & 0xff) * a + (d >> 8 & 0xff) * n) & 0xff00);
}

/* flat translucent tint: two pixels at a time */
static inline lv_result_t bl_tint(lv_draw_sw_blend_fill_dsc_t *f, uint32_t px)
{
	if (px != 4) return LV_RESULT_INVALID;
	uint32_t c = lv_color_to_u32(f->color), a = f->opa + (f->opa >> 7);
	const uint64_t M = 0x00ff00ff00ff00ffull, c2 = (uint64_t)c << 32 | c, n = 256 - a;
	const uint64_t even = (c2 & M) * a, odd = (c2 >> 8 & M) * a;
	for (int y = 0; y < f->dest_h; y++) {
		uint32_t *d = (uint32_t *)((uint8_t *)f->dest_buf + y * f->dest_stride);
		int x = 0, w = f->dest_w;   /* no prefetch: reading and writing back in place is already at full speed */
		if (((uintptr_t)d & 4) && w) { d[0] = bl_mix(c, d[0], a); x = 1; }
		for (; x + 1 < w; x += 2) {
			uint64_t *q = (uint64_t *)(d + x), v = *q;
			*q = ((((v & M) * n + even) >> 8) & M) | (((v >> 8 & M) * n + odd) & ~M);
		}
		if (x < w) d[x] = bl_mix(c, d[x], a);
	}
	return LV_RESULT_OK;
}

/* tint with a mask (rounded corners, text): almost all of the mask is full or empty, and it skips 8 at a time */
static inline lv_result_t bl_tint_mask(lv_draw_sw_blend_fill_dsc_t *f, uint32_t px, uint32_t opa)
{
	if (px != 4) return LV_RESULT_INVALID;
	uint32_t c = lv_color_to_u32(f->color), o = opa + (opa >> 7);
	const uint64_t M = 0x00ff00ff00ff00ffull, c2 = (uint64_t)c << 32 | c, n = 256 - o;
	const uint64_t even = (c2 & M) * o, odd = (c2 >> 8 & M) * o;
	for (int y = 0; y < f->dest_h; y++) {
		uint32_t *d = (uint32_t *)((uint8_t *)f->dest_buf + y * f->dest_stride);
		const uint8_t *m = f->mask_buf + y * f->mask_stride;
		int x = 0, w = f->dest_w;
		while (x < w) {
			if (x + 8 <= w) {   /* the C906 also reads unaligned: -mno-strict-align */
				uint64_t v, q[4];
				__builtin_memcpy(&v, m + x, 8);
				if (!v) { x += 8; continue; }
				if (!~v) {
					if (o == 256) q[0] = q[1] = q[2] = q[3] = c2;
					else {
						__builtin_memcpy(q, d + x, 32);
						for (int i = 0; i < 4; i++) q[i] = (((q[i] & M) * n + even) >> 8 & M) | (((q[i] >> 8 & M) * n + odd) & ~M);
					}
					__builtin_memcpy(d + x, q, 32);
					x += 8;
					continue;
				}
			}
			uint32_t a = m[x];
			if (a) d[x] = bl_mix(c, d[x], (a + (a >> 7)) * o >> 8);
			x++;
		}
	}
	return LV_RESULT_OK;
}

/* RGB565 image, with optional mask (alpha) and opacity */
static inline lv_result_t bl_img565(lv_draw_sw_blend_image_dsc_t *i, uint32_t px, int con_mask, uint32_t opa)
{
	if (px != 4) return LV_RESULT_INVALID;
	uint32_t o = opa + (opa >> 7);
	for (int y = 0; y < i->dest_h; y++) {
		uint32_t *d = (uint32_t *)((uint8_t *)i->dest_buf + y * i->dest_stride);
		const uint16_t *s = (const uint16_t *)((const uint8_t *)i->src_buf + y * i->src_stride);
		int w = i->dest_w;
		bl_load(s, w * 2);
		if (!con_mask) {
			if (o == 256) for (int x = 0; x < w; x++) d[x] = bl_565(s[x]);
			else { bl_load(d, w * 4); for (int x = 0; x < w; x++) d[x] = bl_mix(bl_565(s[x]), d[x], o); }
			continue;
		}
		const uint8_t *m = i->mask_buf + y * i->mask_stride;
		bl_load(m, w);
		bl_load(d, w * 4);
		for (int x = 0; x < w; x++) {
			uint32_t a = m[x];
			if (!a) continue;
			a = (a + (a >> 7)) * o >> 8;
			d[x] = bl_mix(bl_565(s[x]), d[x], a);
		}
	}
	return LV_RESULT_OK;
}

#define LV_DRAW_SW_COLOR_BLEND_TO_RGB888_WITH_OPA(dsc, px) bl_tint(dsc, px)
#define LV_DRAW_SW_COLOR_BLEND_TO_RGB888_WITH_MASK(dsc, px) bl_tint_mask(dsc, px, 255)
#define LV_DRAW_SW_COLOR_BLEND_TO_RGB888_MIX_MASK_OPA(dsc, px) bl_tint_mask(dsc, px, (dsc)->opa)
#define LV_DRAW_SW_RGB565_BLEND_NORMAL_TO_RGB888(dsc, px) bl_img565(dsc, px, 0, 255)
#define LV_DRAW_SW_RGB565_BLEND_NORMAL_TO_RGB888_WITH_OPA(dsc, px) bl_img565(dsc, px, 0, (dsc)->opa)
#define LV_DRAW_SW_RGB565_BLEND_NORMAL_TO_RGB888_WITH_MASK(dsc, px) bl_img565(dsc, px, 1, 255)
#define LV_DRAW_SW_RGB565_BLEND_NORMAL_TO_RGB888_MIX_MASK_OPA(dsc, px) bl_img565(dsc, px, 1, (dsc)->opa)
#endif
