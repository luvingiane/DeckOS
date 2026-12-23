/* Discord: la chiamata in corso, in Casa al posto di App e Schermi, e l'avviso di chiamata in arrivo sopra a tutto. */
#include <time.h>
static lv_obj_t *vo_box, *vo_durata, *arr_box;
static char arr_mostrata[40], arr_chiusa[32];

static void su_voce_cmd(lv_event_t *e)
{
	const char *c = lv_event_get_user_data(e);
	if (!strcmp(c, "audio")) { ui_finestra_apri("voce:audio", "Audio di Discord"); return; }
	if (!strcmp(c, "muto")) S.voce_muto = !S.voce_muto;      /* risposta immediata, poi conferma Discord */
	if (!strcmp(c, "sordo")) S.voce_sordo = !S.voce_sordo;
	deck_comando("voce", c, "");
	ui_aggiorna(&S);
}

static void durata_voce(void)
{
	if (!vo_box || !S.voce || !S.voce_da) return;
	long s = (long)time(NULL) - S.voce_da;
	if (s < 0) s = 0;
	if (s >= 3600) testo_fmt(vo_durata, "%ld:%02ld:%02ld", s / 3600, s / 60 % 60, s % 60);
	else testo_fmt(vo_durata, "%ld:%02ld", s / 60, s % 60);
}

static void bottone_voce(lv_obj_t *p, int x, int bw, int bh, const char *ico, uint32_t col, int opa, const char *cosa)
{
	lv_obj_t *b = base(p);
	lv_obj_set_size(b, bw, bh);
	lv_obj_align(b, LV_ALIGN_BOTTOM_LEFT, x, 0);
	lv_obj_set_style_radius(b, bh / 2, 0);
	lv_obj_set_style_bg_color(b, C(col), 0);
	lv_obj_set_style_bg_opa(b, opa, 0);
	lv_obj_center(etichetta(b, &i_28, opa == LV_OPA_COVER ? 0xFFFFFF : col, ico));
	lv_obj_add_flag(b, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_add_event_cb(b, su_voce_cmd, LV_EVENT_CLICKED, (void *)cosa);
}

static void riempi_voce(void)
{
	if (vo_box) lv_obj_delete(vo_box);
	vo_box = NULL;
	if (!S.voce) return;
	int x, y, w, h;
	pos_coppia(1, &x, &y, &w, &h);
	vo_box = scheda(casa_p, w, h);
	vetro(vo_box, 0);
	lv_obj_set_pos(vo_box, x, y);
	/* misure dal riquadro: in riga e' largo, in griglia 2x2 stretto, in 2x3 anche basso */
	int iw = w - 42, ih = h - 42;                   /* dentro al bordo e ai 20 di margine */
	int minima = ih < 100;                          /* 2x4: canale, durata e pulsanti, nient'altro */
	int bh = minima ? 40 : ih < 150 ? 46 : 54, gap = 10;
	int bw = LV_MIN(90, (iw - 3 * gap) / 4);
	int alto = 54, spazio = ih - bh - alto - 8;     /* tra intestazione e pulsanti */
	int av = LV_MIN(64, spazio);                    /* gli avatar si stringono; sotto i 32 restano solo i nomi */
	lv_obj_t *l = riga1(vo_box, &f_s20, C_TXT, iw - 70);
	lv_label_set_text(l, S.voce_canale);
	if (S.voce_luogo[0] && !minima) {
		l = riga1(vo_box, &f_r14, C_TXT2, iw - 70);
		lv_label_set_text(l, S.voce_luogo);
		lv_obj_set_pos(l, 0, 26);
	}
	vo_durata = etichetta(vo_box, &f_s16, C_OK, "");
	lv_obj_align(vo_durata, LV_ALIGN_TOP_RIGHT, 0, 4);
	int passo = av + 6, entrano = av >= 32 && !minima ? LV_MAX(1, (iw - 40) / passo) : 0;
	int n = S.n_pers > entrano ? LV_MAX(0, entrano - 1) : S.n_pers;
	if (!entrano && S.n_pers && !minima) {    /* niente spazio per le facce: chi c'e', per nome */
		char nomi[160] = "";
		for (int i = 0; i < S.n_pers; i++)
			snprintf(nomi + strlen(nomi), sizeof nomi - strlen(nomi), "%s%s", i ? ", " : "", S.pers[i].nome);
		l = riga1(vo_box, &f_r14, C_TXT2, iw);
		lv_label_set_text(l, nomi);
		lv_obj_set_pos(l, 0, alto - 4);
	}
	for (int i = 0; i < n; i++) {
		persona_t *p = &S.pers[i];
		lv_obj_t *a = base(vo_box);
		lv_obj_set_size(a, av, av);
		lv_obj_set_pos(a, i * passo, alto + (spazio - av) / 2);
		lv_obj_set_style_radius(a, av / 2, 0);
		lv_obj_set_style_bg_color(a, C(0x3A4966), 0);
		lv_obj_set_style_bg_opa(a, LV_OPA_COVER, 0);
		const lv_image_dsc_t *d = deck_immagine(p->logo);
		if (d) {
			lv_obj_t *im = lv_image_create(a);
			lv_image_set_src(im, d);
			lv_image_set_scale(im, 256 * av / 64);          /* le facce arrivano a 64 */
			lv_obj_center(im);
		}
		else {
			char iniz[8] = "";
			int k = 1;
			while (k < 4 && (p->nome[k] & 0xC0) == 0x80) k++;    /* un carattere UTF-8 intero */
			memcpy(iniz, p->nome, p->nome[0] ? k : 0);
			lv_obj_center(etichetta(a, av >= 56 ? &f_s26 : &f_s16, C_TXT, iniz));
		}
		if (p->parla) {    /* chi parla: anello verde, disegnato sopra all'avatar */
			lv_obj_t *r = base(a);
			lv_obj_set_size(r, av, av);
			lv_obj_set_style_radius(r, av / 2, 0);
			lv_obj_set_style_border_width(r, av >= 56 ? 5 : 3, 0);
			lv_obj_set_style_border_color(r, C(0x23A55A), 0);
			lv_obj_set_style_border_opa(r, LV_OPA_COVER, 0);
		}
		if (p->muto) {
			lv_obj_t *m = base(a);
			lv_obj_set_size(m, 26, 26);
			lv_obj_align(m, LV_ALIGN_BOTTOM_RIGHT, 0, 0);
			lv_obj_set_style_radius(m, 13, 0);
			lv_obj_set_style_bg_color(m, C(0x141C2C), 0);
			lv_obj_set_style_bg_opa(m, LV_OPA_COVER, 0);
			lv_obj_center(etichetta(m, &i_22, C_KO, ICO_MIC_OFF));
		}
	}
	if (entrano && S.n_pers > n) {
		l = etichetta(vo_box, &f_s20, C_TXT2, "");
		lv_label_set_text_fmt(l, "+%d", S.n_pers - n);
		lv_obj_set_pos(l, n * passo + 8, alto + (spazio - lv_font_get_line_height(&f_s20)) / 2);
	}
	/* quattro pulsanti sull'intera larghezza, l'ultimo (riaggancia) sul bordo destro */
	int px = (iw - 4 * bw) / 3 + bw;
	bottone_voce(vo_box, 0, bw, bh, S.voce_muto ? ICO_MIC_OFF : ICO_MIC, S.voce_muto ? C_KO : 0xFFFFFF, 36, "muto");
	bottone_voce(vo_box, px, bw, bh, S.voce_sordo ? ICO_HEADSET_OFF : ICO_HEADPHONES, S.voce_sordo ? C_KO : 0xFFFFFF, 36, "sordo");
	bottone_voce(vo_box, 2 * px, bw, bh, ICO_SPEAKER, 0xFFFFFF, 36, "audio");
	bottone_voce(vo_box, iw - bw, bw, bh, ICO_CALL_END, 0xDA373C, LV_OPA_COVER, "esci");
	premibili(vo_box);
	durata_voce();
}

/* ---- gioco e musica insieme: la musica tiene il pannello grande, il gioco ha una scheda.
 * A destra; a sinistra se a destra c'e' la chiamata. I riquadri coperti si nascondono. */
static lv_obj_t *gi_box, *gi_tempo, *gi_perf;

static void apri_pannello_gioco(void);   /* pag_media.c */
static void su_gi_box(lv_event_t *e) { (void)e; apri_pannello_gioco(); }

static void tempo_gioco(void)
{
	if (!gi_box) return;
	tempo_gioco_testo(gi_tempo, 0);
	if (gi_perf) testo_crudo(gi_perf, S.gioco_perf);
}

static void disponi_casa(int pc)
{
	int g = pc && S.gioco[0] && (S.titolo[0] || S.in_riproduzione);
	static char firma[200];
	char b[200];
	snprintf(b, sizeof b, "%d%d%s|%s|%s%d", g, S.voce, S.gioco, S.gioco_amici, S.gioco_logo_p, S.gioco_logo_p[0] && deck_immagine(S.gioco_logo_p));
	if (!cambiata(firma, sizeof firma, b)) { tempo_gioco(); return; }
	for (int i = 0; i < n_tile(); i++) mostra(casa_tile[i], i < 2 ? !(g && S.voce) : i < 4 ? !(g || S.voce) : 1);
	if (gi_box) lv_obj_delete(gi_box);
	gi_box = gi_perf = NULL;
	if (!g) return;
	int x, y, w, h;
	pos_coppia(S.voce ? 0 : 1, &x, &y, &w, &h);
	gi_box = scheda(casa_p, w, h);
	vetro(gi_box, 0);
	lv_obj_set_pos(gi_box, x, y);
	/* alta (in riga): logo o nome, tempo, prestazioni, i due pulsanti sotto. Bassa (griglia): due tasti tondi a destra */
	int iw = w - 40, ih = h - 40, bassa = ih < 150, lw = bassa ? iw - 116 : iw;
	lv_obj_t *l;
	const lv_image_dsc_t *lg = S.gioco_logo_p[0] ? deck_immagine(S.gioco_logo_p) : NULL;
	int y0;
	if (lg) {                   /* il logo di Steam al posto del nome, gia' a misura (290x34 al massimo) */
		l = lv_image_create(gi_box);
		y0 = img_entro(l, lg, lw, ih < 100 ? 40 : ih < 150 ? 48 : 64);
	} else {
		l = riga1(gi_box, bassa ? &f_s20 : &f_s26, C_TXT, lw);
		lv_label_set_text(l, S.gioco);
		y0 = lv_font_get_line_height(bassa ? &f_s20 : &f_s26);
	}
	lv_obj_set_pos(l, 0, 0);
	lv_obj_add_flag(gi_box, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_add_event_cb(gi_box, su_gi_box, LV_EVENT_CLICKED, NULL);
	gi_tempo = riga1(gi_box, &f_r16, C_TXT2, lw);
	lv_obj_set_pos(gi_tempo, 0, y0 + 6);
	if (!bassa || ih >= 100) {          /* le prestazioni: toccando, il pannello intero */
		gi_perf = riga1(gi_box, &f_r14, C_TXT2, lw);
		lv_obj_set_pos(gi_perf, 0, y0 + 28);
	}
	if (!bassa && S.gioco_amici[0]) {
		l = riga1(gi_box, &f_r14, C_OK, lw);
		lv_label_set_text_fmt(l, "Anche %s", S.gioco_amici);
		lv_obj_set_pos(l, 0, y0 + 48);
	}
	if (bassa) {
		lv_obj_t *t[2];
		for (int i = 0; i < 2; i++) {
			t[i] = tondo(gi_box, 52, &i_28, i ? ICO_CLOSE : ICO_SPORTS_ESPORTS, NULL);
			lv_obj_add_flag(t[i], LV_OBJ_FLAG_CLICKABLE);
			lv_obj_add_event_cb(t[i], su_gioco, LV_EVENT_CLICKED, (void *)(i ? "chiudi" : "apri"));
			lv_obj_align(t[i], LV_ALIGN_RIGHT_MID, i ? 0 : -60, 0);
		}
		lv_obj_set_style_text_color(lv_obj_get_child(t[1], 0), C(0xFCA5A5), 0);
	} else {
		static const char *T[2] = { "Vai al gioco", "Chiudi" };
		for (int i = 0; i < 2; i++) {
			lv_obj_t *p = pulsante(gi_box, i ? 140 : iw - 152, 54, i ? C_KO : 0xFFFFFF, i ? 40 : 30, i ? C_KO : C_TXT, T[i]);
			lv_obj_align(p, i ? LV_ALIGN_BOTTOM_RIGHT : LV_ALIGN_BOTTOM_LEFT, 0, 0);
			lv_obj_add_event_cb(p, su_gioco, LV_EVENT_CLICKED, (void *)(i ? "chiudi" : "apri"));
		}
	}
	premibili(gi_box);
	tempo_gioco();
}

/* ---- in arrivo */
static void su_chiamata(lv_event_t *e)
{
	const char *cosa = lv_event_get_user_data(e);
	snprintf(arr_chiusa, sizeof arr_chiusa, "%s", S.arr_id);   /* sparisce subito, senza aspettare Discord */
	char id[32];
	snprintf(id, sizeof id, "%s", S.arr_id);
	deck_comando("voce", cosa, id);
	ui_aggiorna(&S);
}

static void anim_squillo(void *o, int32_t v) { lv_obj_set_style_outline_pad(o, v, 0); lv_obj_set_style_outline_opa(o, 200 - v * 8, 0); }

static void mostra_chiamata(void)
{
	deck_sveglia();
	arr_box = base(lv_layer_top());
	lv_obj_set_size(arr_box, 1024, 600);
	lv_obj_set_style_bg_color(arr_box, C(0), 0);
	lv_obj_set_style_bg_opa(arr_box, 190, 0);
	lv_obj_add_flag(arr_box, LV_OBJ_FLAG_CLICKABLE);     /* sotto non si tocca niente per sbaglio */
	lv_obj_t *p = scheda(arr_box, 600, 440);
	lv_obj_add_flag(p, LV_OBJ_FLAG_USER_2);
	lv_obj_center(p);
	lv_obj_t *a = base(p);
	lv_obj_set_size(a, 128, 128);
	lv_obj_align(a, LV_ALIGN_TOP_MID, 0, 28);
	lv_obj_set_style_radius(a, 64, 0);
	lv_obj_set_style_bg_color(a, C(0x3A4966), 0);
	lv_obj_set_style_bg_opa(a, LV_OPA_COVER, 0);
	lv_obj_set_style_outline_width(a, 4, 0);
	lv_obj_set_style_outline_color(a, C(0x23A55A), 0);
	const lv_image_dsc_t *d = deck_immagine(S.arr_logo);
	if (d) { lv_obj_t *im = lv_image_create(a); lv_image_set_src(im, d); }
	else lv_obj_center(etichetta(a, &i_72, C_TXT, ICO_CALL));
	lv_anim_t n;
	lv_anim_init(&n);
	lv_anim_set_var(&n, a);
	lv_anim_set_values(&n, 0, 24);
	lv_anim_set_duration(&n, 1100);
	lv_anim_set_repeat_count(&n, LV_ANIM_REPEAT_INFINITE);
	lv_anim_set_exec_cb(&n, anim_squillo);
	lv_anim_start(&n);
	lv_obj_t *l = riga1(p, &f_b40, C_TXT, 540);
	lv_obj_set_style_text_align(l, LV_TEXT_ALIGN_CENTER, 0);
	lv_label_set_text(l, S.arr_nome);
	lv_obj_align(l, LV_ALIGN_TOP_MID, 0, 196);
	l = etichetta(p, &f_r20, C_TXT2, S.arr_gruppo ? "Chiamata di gruppo su Discord" : "Chiamata su Discord");
	lv_obj_align(l, LV_ALIGN_TOP_MID, 0, 250);
	for (int i = 0; i < 2; i++) {
		lv_obj_t *b = base(p);
		lv_obj_set_size(b, 262, 84);
		lv_obj_align(b, i ? LV_ALIGN_BOTTOM_RIGHT : LV_ALIGN_BOTTOM_LEFT, 0, 0);
		lv_obj_set_style_radius(b, 42, 0);
		lv_obj_set_style_bg_color(b, C(i ? 0x23A55A : 0xDA373C), 0);
		lv_obj_set_style_bg_opa(b, LV_OPA_COVER, 0);
		lv_obj_set_flex_flow(b, LV_FLEX_FLOW_ROW);
		lv_obj_set_flex_align(b, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
		lv_obj_set_style_pad_column(b, 12, 0);
		etichetta(b, &i_40, 0xFFFFFF, i ? ICO_CALL : ICO_CALL_END);
		etichetta(b, &f_s26, 0xFFFFFF, i ? "Rispondi" : "Rifiuta");
		lv_obj_add_flag(b, LV_OBJ_FLAG_CLICKABLE);
		lv_obj_add_event_cb(b, su_chiamata, LV_EVENT_CLICKED, (void *)(i ? "rispondi" : "rifiuta"));
	}
	entra(p, 50, 220);
	premibili(p);
}

static void aggiorna_voce(int pc)
{
	static char firma[1024];
	char b[1024];
	if (!pc) { S.voce = 0; S.n_pers = 0; S.arr_id[0] = 0; }
	int l = snprintf(b, sizeof b, "%d|%s|%s|%d%d|", S.voce, S.voce_canale, S.voce_luogo, S.voce_muto, S.voce_sordo);
	for (int i = 0; i < S.n_pers && l < (int)sizeof b - 80; i++)
		l += snprintf(b + l, sizeof b - l, "%s%d%d%d|", S.pers[i].nome, S.pers[i].parla, S.pers[i].muto, deck_immagine(S.pers[i].logo) != NULL);
	if (cambiata(firma, sizeof firma, b)) riempi_voce();
	disponi_casa(pc);

	/* in arrivo: una volta sola per chiamata; se smette di squillare sparisce da se' */
	if (!S.arr_id[0]) arr_chiusa[0] = 0;
	char k[40] = "";
	if (S.arr_id[0] && strcmp(S.arr_id, arr_chiusa)) snprintf(k, sizeof k, "%.28s%d", S.arr_id, deck_immagine(S.arr_logo) != NULL);
	if (!strcmp(k, arr_mostrata) || (arr_box && dito_giu() && k[0])) return;
	if (arr_box) { lv_obj_delete(arr_box); arr_box = NULL; }
	snprintf(arr_mostrata, sizeof arr_mostrata, "%s", k);
	if (k[0]) mostra_chiamata();
}
