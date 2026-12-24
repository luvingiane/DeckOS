/* AI page: how much was used, what it would cost at list price, and agent-dashboard's jobs. Data from casa-hub. */
static lv_obj_t *ai_p;

static void dollars(char *b, size_t n, int c)
{
	if (c < 0) snprintf(b, n, "–");
	else if (c >= 100000) snprintf(b, n, "$%d.%03d", c / 100000, c / 100 % 1000);
	else snprintf(b, n, "$%d,%02d", c / 100, c % 100);
}

static void update_ai(void)
{
	static char signature[1700];
	char b[1700], t[64];
	int l = snprintf(b, sizeof b, "%d|%d|%d|%d|%d|%d|%d|%d|%d|", S.ai, S.ai_today_c, S.ai_today_t / 100, S.ai_month_c, S.ai_month_t / 100, S.ai_job, S.ai_progress, S.ai_queue, S.ai_stopped);
	for (int i = 0; i < S.n_mod; i++) l += snprintf(b + l, sizeof b - l, "%s%d%d|", S.mod[i].name, S.mod[i].n, S.mod[i].cent);
	for (int i = 0; i < S.n_job && l < (int)sizeof b - 160; i++) l += snprintf(b + l, sizeof b - l, "%s%s%s|", S.job[i].title, S.job[i].state, S.job[i].model);
	for (int i = 0; i < S.n_lim && l < (int)sizeof b - 120; i++) l += snprintf(b + l, sizeof b - l, "%s%s%d%s|", S.lim[i].chi, S.lim[i].name, S.lim[i].resta, S.lim[i].note);
	if (!changed(signature, sizeof signature, b)) return;
	lv_obj_clean(ai_p);
	if (!S.ai) {
		empty(ai_p, ICO_SMART_TOY, C_TXT2, "casa-hub not connected", "AI usage and jobs come from the server.");
		return;
	}
	for (int i = 0; i < 2; i++) {
		lv_obj_t *c = card(ai_p, 212, 148);
		lv_obj_set_pos(c, i * 228, 0);
		label(c, &f_s16, C_TXT2, i ? "30 days" : "Today");
		lv_obj_t *v = label(c, &f_b40, C_TXT, "");
		dollars(t, sizeof t, i ? S.ai_month_c : S.ai_today_c);
		lv_label_set_text(v, t);
		lv_obj_set_pos(v, 0, 28);
		int k = i ? S.ai_month_t : S.ai_today_t;
		v = label(c, &f_r16, C_TXT2, "");
		if (k >= 1000000) lv_label_set_text_fmt(v, "%d.%d B tokens", k / 1000000, k / 100000 % 10);
		else lv_label_set_text_fmt(v, "%d.%d M tokens", k / 1000, k / 100 % 10);
		lv_obj_set_pos(v, 0, 82);
	}
	lv_obj_t *c = card(ai_p, 440, 344), *v;
	lv_obj_set_pos(c, 0, 164);
	label(c, &f_s20, C_TXT, "Models, at list price");
	int max = 1;
	for (int i = 0; i < S.n_mod; i++) if (S.mod[i].cent > max) max = S.mod[i].cent;
	for (int i = 0; i < S.n_mod; i++) {
		int y = 38 + i * 44;
		v = row1(c, &f_s16, C_TXT, 280);
		lv_label_set_text(v, S.mod[i].name);
		lv_obj_set_pos(v, 0, y);
		dollars(t, sizeof t, S.mod[i].cent);
		v = label(c, &f_s16, C_TXT, t);
		lv_obj_align(v, LV_ALIGN_TOP_RIGHT, 0, y);
		v = bar(c, 398, 5, 0);
		lv_obj_add_style(v, &st_acc_ind, LV_PART_INDICATOR);
		lv_obj_remove_local_style_prop(v, LV_STYLE_BG_COLOR, LV_PART_INDICATOR);
		lv_bar_set_value(v, S.mod[i].cent > 0 ? LV_MAX(1, (int)((int64_t)S.mod[i].cent * 100 / max)) : 0, LV_ANIM_OFF);
		lv_obj_set_pos(v, 0, y + 25);
	}
	/* what is left of the subscriptions, and below the jobs in the remaining space */
	int high = S.n_lim ? 32 + S.n_lim * 58 : 0;
	if (high) {
		c = card(ai_p, 444, high);
		lv_obj_set_pos(c, 456, 0);
	}
	for (int i = 0; i < S.n_lim; i++) {
		int y = i * 58, r = S.lim[i].resta;
		uint32_t col = r < 0 ? C_TXT2 : r < 10 ? C_KO : r < 25 ? C_AMBER : C_OK;
		v = label(c, &f_s16, C_TXT, "");
		lv_label_set_text_fmt(v, S.lim[i].name[0] ? "%s · %s" : "%s%s", S.lim[i].chi, T(S.lim[i].name));
		lv_obj_set_pos(v, 0, y);
		if (r >= 0) {
			v = label(c, &f_s16, col, "");
			lv_label_set_text_fmt(v, "%d%% left", r);
			lv_obj_align(v, LV_ALIGN_TOP_RIGHT, 0, y);
			v = bar(c, 402, 5, 0);
			lv_obj_set_style_bg_color(v, lv_color_hex(col), LV_PART_INDICATOR);
			lv_bar_set_value(v, r, LV_ANIM_OFF);
			lv_obj_set_pos(v, 0, y + 24);
		}
		v = row1(c, &f_r14, C_TXT2, 400);
		lv_label_set_text(v, S.lim[i].note);
		lv_obj_set_pos(v, 0, y + (r < 0 ? 22 : 32));
	}
	if (high) high += 16;
	c = card(ai_p, 444, 508 - high);
	lv_obj_set_pos(c, 456, high);
	label(c, &f_s20, C_TXT, "Jobs");
	v = label(c, &f_r16, C_TXT2, "agent-dashboard is not responding");
	if (S.ai_job) lv_label_set_text_fmt(v, "%d running · %d queued · %d stuck", S.ai_progress, S.ai_queue, S.ai_stopped);
	lv_obj_set_pos(v, 0, 30);
	for (int i = 0; i < S.n_job && 76 + i * 78 + 40 <= 508 - high - 36; i++) {
		int ok = !strcmp(S.job[i].state, "done"), progress = strstr(S.job[i].state, "progress") != NULL;
		v = label(c, &i_28, ok ? C_OK : progress ? 0x60A5FA : C_AMBER, ok ? ICO_CHECK_CIRCLE : progress ? ICO_BOLT : ICO_PAUSE);
		lv_obj_set_pos(v, 0, 76 + i * 78);
		v = row1(c, &f_s16, C_TXT, 356);
		lv_label_set_text(v, S.job[i].title);
		lv_obj_set_pos(v, 44, 70 + i * 78);
		v = row1(c, &f_r14, C_TXT2, 356);
		lv_label_set_text_fmt(v, S.job[i].model[0] ? "%s · %s" : "%s", T(S.job[i].state), S.job[i].model);
		lv_obj_set_pos(v, 44, 94 + i * 78);
	}
}
