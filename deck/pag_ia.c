/* Pagina IA: quanto si e' usata, quanto costerebbe a listino, e i lavori di agent-dashboard. Dati da casa-hub. */
static lv_obj_t *ia_p;

static void dollari(char *b, size_t n, int c)
{
	if (c < 0) snprintf(b, n, "–");
	else if (c >= 100000) snprintf(b, n, "$%d.%03d", c / 100000, c / 100 % 1000);
	else snprintf(b, n, "$%d,%02d", c / 100, c % 100);
}

static void aggiorna_ia(void)
{
	static char firma[1700];
	char b[1700], t[64];
	int l = snprintf(b, sizeof b, "%d|%d|%d|%d|%d|%d|%d|%d|%d|", S.ia, S.ia_oggi_c, S.ia_oggi_t / 100, S.ia_mese_c, S.ia_mese_t / 100, S.ia_lav, S.ia_corso, S.ia_coda, S.ia_fermi);
	for (int i = 0; i < S.n_mod; i++) l += snprintf(b + l, sizeof b - l, "%s%d%d|", S.mod[i].nome, S.mod[i].n, S.mod[i].cent);
	for (int i = 0; i < S.n_lav && l < (int)sizeof b - 160; i++) l += snprintf(b + l, sizeof b - l, "%s%s%s|", S.lav[i].titolo, S.lav[i].stato, S.lav[i].modello);
	for (int i = 0; i < S.n_lim && l < (int)sizeof b - 120; i++) l += snprintf(b + l, sizeof b - l, "%s%s%d%s|", S.lim[i].chi, S.lim[i].nome, S.lim[i].resta, S.lim[i].nota);
	if (!cambiata(firma, sizeof firma, b)) return;
	lv_obj_clean(ia_p);
	if (!S.ia) {
		vuoto(ia_p, ICO_SMART_TOY, C_TXT2, "casa-hub non collegato", "Uso e lavori dell'IA arrivano dal server.");
		return;
	}
	for (int i = 0; i < 2; i++) {
		lv_obj_t *c = scheda(ia_p, 212, 148);
		lv_obj_set_pos(c, i * 228, 0);
		etichetta(c, &f_s16, C_TXT2, i ? "30 giorni" : "Oggi");
		lv_obj_t *v = etichetta(c, &f_b40, C_TXT, "");
		dollari(t, sizeof t, i ? S.ia_mese_c : S.ia_oggi_c);
		lv_label_set_text(v, t);
		lv_obj_set_pos(v, 0, 28);
		int k = i ? S.ia_mese_t : S.ia_oggi_t;
		v = etichetta(c, &f_r16, C_TXT2, "");
		if (k >= 1000000) lv_label_set_text_fmt(v, "%d,%d Mrd di token", k / 1000000, k / 100000 % 10);
		else lv_label_set_text_fmt(v, "%d,%d Mln di token", k / 1000, k / 100 % 10);
		lv_obj_set_pos(v, 0, 82);
	}
	lv_obj_t *c = scheda(ia_p, 440, 344), *v;
	lv_obj_set_pos(c, 0, 164);
	etichetta(c, &f_s20, C_TXT, "Modelli, a listino");
	int massimo = 1;
	for (int i = 0; i < S.n_mod; i++) if (S.mod[i].cent > massimo) massimo = S.mod[i].cent;
	for (int i = 0; i < S.n_mod; i++) {
		int y = 38 + i * 44;
		v = riga1(c, &f_s16, C_TXT, 280);
		lv_label_set_text(v, S.mod[i].nome);
		lv_obj_set_pos(v, 0, y);
		dollari(t, sizeof t, S.mod[i].cent);
		v = etichetta(c, &f_s16, C_TXT, t);
		lv_obj_align(v, LV_ALIGN_TOP_RIGHT, 0, y);
		v = barra(c, 398, 5, 0);
		lv_obj_add_style(v, &st_acc_ind, LV_PART_INDICATOR);
		lv_obj_remove_local_style_prop(v, LV_STYLE_BG_COLOR, LV_PART_INDICATOR);
		lv_bar_set_value(v, S.mod[i].cent > 0 ? LV_MAX(1, (int)((int64_t)S.mod[i].cent * 100 / massimo)) : 0, LV_ANIM_OFF);
		lv_obj_set_pos(v, 0, y + 25);
	}
	/* quanto resta degli abbonamenti, e sotto i lavori nello spazio che avanza */
	int alto = S.n_lim ? 32 + S.n_lim * 58 : 0;
	if (alto) {
		c = scheda(ia_p, 444, alto);
		lv_obj_set_pos(c, 456, 0);
	}
	for (int i = 0; i < S.n_lim; i++) {
		int y = i * 58, r = S.lim[i].resta;
		uint32_t col = r < 0 ? C_TXT2 : r < 10 ? C_KO : r < 25 ? C_AMBRA : C_OK;
		v = etichetta(c, &f_s16, C_TXT, "");
		lv_label_set_text_fmt(v, S.lim[i].nome[0] ? "%s · %s" : "%s%s", S.lim[i].chi, T(S.lim[i].nome));
		lv_obj_set_pos(v, 0, y);
		if (r >= 0) {
			v = etichetta(c, &f_s16, col, "");
			lv_label_set_text_fmt(v, "%d%% rimanente", r);
			lv_obj_align(v, LV_ALIGN_TOP_RIGHT, 0, y);
			v = barra(c, 402, 5, 0);
			lv_obj_set_style_bg_color(v, lv_color_hex(col), LV_PART_INDICATOR);
			lv_bar_set_value(v, r, LV_ANIM_OFF);
			lv_obj_set_pos(v, 0, y + 24);
		}
		v = riga1(c, &f_r14, C_TXT2, 400);
		lv_label_set_text(v, S.lim[i].nota);
		lv_obj_set_pos(v, 0, y + (r < 0 ? 22 : 32));
	}
	if (alto) alto += 16;
	c = scheda(ia_p, 444, 508 - alto);
	lv_obj_set_pos(c, 456, alto);
	etichetta(c, &f_s20, C_TXT, "Lavori");
	v = etichetta(c, &f_r16, C_TXT2, "agent-dashboard non risponde");
	if (S.ia_lav) lv_label_set_text_fmt(v, "%d in corso · %d in coda · %d fermi", S.ia_corso, S.ia_coda, S.ia_fermi);
	lv_obj_set_pos(v, 0, 30);
	for (int i = 0; i < S.n_lav && 76 + i * 78 + 40 <= 508 - alto - 36; i++) {
		int ok = !strcmp(S.lav[i].stato, "fatto"), corso = strstr(S.lav[i].stato, "corso") != NULL;
		v = etichetta(c, &i_28, ok ? C_OK : corso ? 0x60A5FA : C_AMBRA, ok ? ICO_CHECK_CIRCLE : corso ? ICO_BOLT : ICO_PAUSE);
		lv_obj_set_pos(v, 0, 76 + i * 78);
		v = riga1(c, &f_s16, C_TXT, 356);
		lv_label_set_text(v, S.lav[i].titolo);
		lv_obj_set_pos(v, 44, 70 + i * 78);
		v = riga1(c, &f_r14, C_TXT2, 356);
		lv_label_set_text_fmt(v, S.lav[i].modello[0] ? "%s · %s" : "%s", T(S.lav[i].stato), S.lav[i].modello);
		lv_obj_set_pos(v, 44, 94 + i * 78);
	}
}
