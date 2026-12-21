// SPDX-License-Identifier: GPL-2.0+
/*
 * Pannello DSI 1024x600 "he0801a068" (box CarPlay F133-B).
 * Sequenza di init estratta dal firmware originale (sys_config.fex [mipi_reg]).
 */
#include <drm/drm_mipi_dsi.h>
#include <drm/drm_modes.h>
#include <drm/drm_panel.h>
#include <linux/backlight.h>
#include <linux/delay.h>
#include <linux/gpio/consumer.h>
#include <linux/module.h>
#include <linux/of.h>

struct he_cmd {
	u8 len;			/* 0 = solo attesa */
	u8 data[16];
	u16 delay_ms;
};

#include "he0801a068-seq.h"

struct he_panel {
	struct drm_panel panel;
	struct mipi_dsi_device *dsi;
	struct gpio_desc *reset, *power, *avdd;
	struct backlight_device *backlight;
};

/* Timing da sys_config: hbp/vbp includono la sync (convenzione Allwinner) */
static const struct drm_display_mode he_mode = {
	.clock = 52000,
	.hdisplay = 1024, .hsync_start = 1024 + 184,
	.hsync_end = 1024 + 184 + 24, .htotal = 1344,
	.vdisplay = 600, .vsync_start = 600 + 14,
	.vsync_end = 600 + 14 + 2, .vtotal = 635,
	.width_mm = 154, .height_mm = 86,
};

static struct he_panel *to_he(struct drm_panel *p)
{
	return container_of(p, struct he_panel, panel);
}

static int he_prepare(struct drm_panel *panel)
{
	struct he_panel *ctx = to_he(panel);
	int i, ret;

	gpiod_set_value_cansleep(ctx->power, 1);
	gpiod_set_value_cansleep(ctx->avdd, 1);
	msleep(20);
	gpiod_set_value_cansleep(ctx->reset, 1);	/* reset attivo (basso) */
	msleep(100);
	gpiod_set_value_cansleep(ctx->reset, 0);
	msleep(200);

	for (i = 0; i < ARRAY_SIZE(he0801a068_seq); i++) {
		const struct he_cmd *c = &he0801a068_seq[i];

		if (c->len) {
			ret = mipi_dsi_dcs_write_buffer(ctx->dsi, c->data, c->len);
			if (ret < 0) {
				dev_err(panel->dev, "init cmd %d fallito: %d\n", i, ret);
				return ret;
			}
		}
		if (c->delay_ms)
			msleep(c->delay_ms);
	}
	return 0;
}

static int he_unprepare(struct drm_panel *panel)
{
	struct he_panel *ctx = to_he(panel);

	mipi_dsi_dcs_set_display_off(ctx->dsi);
	mipi_dsi_dcs_enter_sleep_mode(ctx->dsi);
	msleep(50);
	gpiod_set_value_cansleep(ctx->reset, 1);
	gpiod_set_value_cansleep(ctx->avdd, 0);
	gpiod_set_value_cansleep(ctx->power, 0);
	return 0;
}

static int he_enable(struct drm_panel *panel)
{
	return backlight_enable(to_he(panel)->backlight);
}

static int he_disable(struct drm_panel *panel)
{
	return backlight_disable(to_he(panel)->backlight);
}

static int he_get_modes(struct drm_panel *panel, struct drm_connector *conn)
{
	struct drm_display_mode *m = drm_mode_duplicate(conn->dev, &he_mode);

	if (!m)
		return -ENOMEM;
	drm_mode_set_name(m);
	m->type = DRM_MODE_TYPE_DRIVER | DRM_MODE_TYPE_PREFERRED;
	conn->display_info.width_mm = m->width_mm;
	conn->display_info.height_mm = m->height_mm;
	drm_mode_probed_add(conn, m);
	return 1;
}

static const struct drm_panel_funcs he_funcs = {
	.prepare = he_prepare, .unprepare = he_unprepare,
	.enable = he_enable, .disable = he_disable, .get_modes = he_get_modes,
};

static int he_probe(struct mipi_dsi_device *dsi)
{
	struct device *dev = &dsi->dev;
	struct he_panel *ctx;
	int err;

	ctx = devm_kzalloc(dev, sizeof(*ctx), GFP_KERNEL);
	if (!ctx)
		return -ENOMEM;
	ctx->dsi = dsi;
	mipi_dsi_set_drvdata(dsi, ctx);

	dsi->lanes = 4;
	dsi->format = MIPI_DSI_FMT_RGB888;
	dsi->mode_flags = MIPI_DSI_MODE_VIDEO | MIPI_DSI_MODE_VIDEO_SYNC_PULSE;

	ctx->reset = devm_gpiod_get(dev, "reset", GPIOD_OUT_HIGH);
	if (IS_ERR(ctx->reset))
		return PTR_ERR(ctx->reset);
	ctx->power = devm_gpiod_get(dev, "power", GPIOD_OUT_LOW);
	if (IS_ERR(ctx->power))
		return PTR_ERR(ctx->power);
	ctx->avdd = devm_gpiod_get(dev, "avdd", GPIOD_OUT_LOW);
	if (IS_ERR(ctx->avdd))
		return PTR_ERR(ctx->avdd);
	ctx->backlight = devm_of_find_backlight(dev);
	if (IS_ERR(ctx->backlight))
		return PTR_ERR(ctx->backlight);

	drm_panel_init(&ctx->panel, dev, &he_funcs, DRM_MODE_CONNECTOR_DSI);
	drm_panel_add(&ctx->panel);

	err = mipi_dsi_attach(dsi);
	if (err < 0) {
		drm_panel_remove(&ctx->panel);
		return err;
	}
	return 0;
}

static void he_remove(struct mipi_dsi_device *dsi)
{
	struct he_panel *ctx = mipi_dsi_get_drvdata(dsi);

	mipi_dsi_detach(dsi);
	drm_panel_remove(&ctx->panel);
}

static const struct of_device_id he_of_match[] = {
	{ .compatible = "he,he0801a068" },
	{ }
};
MODULE_DEVICE_TABLE(of, he_of_match);

static struct mipi_dsi_driver he_driver = {
	.probe = he_probe,
	.remove = he_remove,
	.driver = { .name = "panel-he0801a068", .of_match_table = he_of_match },
};
module_mipi_dsi_driver(he_driver);

MODULE_DESCRIPTION("Pannello DSI he0801a068 1024x600");
MODULE_LICENSE("GPL");
