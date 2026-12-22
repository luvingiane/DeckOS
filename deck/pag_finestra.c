/* Finestra di dettaglio quasi a tutto schermo, come quella di ProxMenux. Il contenuto lo descrive deckd a righe:
 *   DET chiave titolo id tipo stato colore logo   intestazione (logo: chiave di un'immagine, facoltativa)
 *   DT nome                                     nuova scheda
 *   DM nome valore perc scorta                  misura (barra se perc >= 0; scorta 1 = e' grave quando e' bassa)
 *   DS titolo | DR nome valore | DN testo       sezione, riga, nota
 *   DI nome azione id acceso                    interruttore
 *   DV azione id testo spunta attivo icona domanda messaggio    voce da toccare (spunta -1 = non ne ha; con domanda chiede conferma)
 *   DB azione id testo icona colore attivo domanda messaggio    pulsante in basso
 *   DE testo                                    errore        DF chiave   fine: si mostra */
#define FIN_VOCI 320
#define FIN_POOL 32768
#define FIN_TAB 12

typedef struct { char t; uint16_t a[8]; } fin_voce_t;
typedef struct { char pool[FIN_POOL]; int np, n; fin_voce_t v[FIN_VOCI]; } fin_t;
static fin_t fin_n, fin;            /* in arrivo, mostrata */
static char fin_k[64];
static int fin_tab;
static lv_obj_t *fin_box, *fin_testa, *fin_schede, *fin_corpo, *fin_piede;

static int fin_aperta(void) { return fin_box != NULL; }
static const char *fa(const fin_voce_t *v, int i) { return fin.pool + v->a[i]; }

static const char *icona_nome(const char *n)
{
	for (size_t i = 0; i < sizeof ICO_NOMI / sizeof *ICO_NOMI; i++) if (!strcmp(ICO_NOMI[i].nome, n)) return ICO_NOMI[i].ico;
	return ICO_INFO;
}

static void chiudi_finestra(lv_event_t *e)
{
	if (e && lv_event_get_target(e) == fin_box && lv_event_get_current_target(e) != fin_box) return;
	if (!fin_box) return;
	lv_obj_delete(fin_box);
	fin_box = NULL;
	fin_k[0] = 0;
	deck_comando("finestra", "", "0");
}

void ui_finestra_chiudi(void) { chiudi_finestra(NULL); }

static void fin_mostra(void);

static void su_scheda(lv_event_t *e)
{
	fin_tab = (int)(intptr_t)lv_event_get_user_data(e);
	lv_obj_scroll_to_y(fin_corpo, 0, LV_ANIM_OFF);
	fin_mostra();
}

static void su_interruttore(lv_event_t *e)
{
	const fin_voce_t *v = lv_event_get_user_data(e);
	deck_comando(fa(v, 1), fa(v, 2), lv_obj_has_state(lv_event_get_target(e), LV_STATE_CHECKED) ? "1" : "0");
}

static void su_voce(lv_event_t *e)
{
	const fin_voce_t *v = lv_event_get_user_data(e);
	if (fa(v, 6)[0]) conferma(fa(v, 6), fa(v, 7)[0] ? fa(v, 7) : NULL, fa(v, 0), fa(v, 1), "1", C_AMBRA, "Conferma");
	else deck_comando(fa(v, 0), fa(v, 1), "1");
}

static void su_azione(lv_event_t *e)
{
	const fin_voce_t *v = lv_event_get_user_data(e);
	uint32_t col = strtoul(fa(v, 4), NULL, 16);
	if (fa(v, 6)[0]) conferma(fa(v, 6), fa(v, 7)[0] ? fa(v, 7) : NULL, fa(v, 0), fa(v, 1), "1", col, fa(v, 2));
	else { deck_comando(fa(v, 0), fa(v, 1), "1"); ui_avviso("Richiesta inviata"); }
}

static void fin_mostra(void)
{
	int y = lv_obj_get_scroll_y(fin_corpo), xs = lv_obj_get_scroll_x(fin_schede), tab = -1, n_tab = 0;
	lv_obj_clean(fin_testa);
	lv_obj_clean(fin_schede);
	lv_obj_clean(fin_corpo);
	lv_obj_clean(fin_piede);
	for (int i = 0; i < fin.n; i++) {
		const fin_voce_t *v = &fin.v[i];
		lv_obj_t *o, *l;
		if (v->t == 'H') {
			uint32_t col = strtoul(fa(v, 5), NULL, 16);
			const lv_image_dsc_t *d = fa(v, 6)[0] ? deck_immagine(fa(v, 6)) : NULL;
			if (d) lv_image_set_src(lv_image_create(fin_testa), d);
			etichetta(fin_testa, &f_s26, C_TXT, fa(v, 1));
			etichetta(fin_testa, &f_r20, C_TXT2, fa(v, 2));
			if (fa(v, 3)[0]) pillola(fin_testa, 0xC4B5FD, fa(v, 3));
			pillola(fin_testa, col, fa(v, 4));
			continue;
		}
		if (v->t == 'T') {
			tab++;
			if (n_tab++ >= FIN_TAB) continue;
			o = base(fin_schede);
			lv_obj_set_size(o, LV_SIZE_CONTENT, 48);
			lv_obj_set_style_pad_hor(o, 18, 0);
			lv_obj_add_flag(o, LV_OBJ_FLAG_CLICKABLE);
			lv_obj_add_event_cb(o, su_scheda, LV_EVENT_CLICKED, (void *)(intptr_t)tab);
			l = etichetta(o, &f_s20, C_TXT2, fa(v, 0));
			lv_obj_center(l);
			lv_obj_set_style_border_side(o, LV_BORDER_SIDE_BOTTOM, 0);
			lv_obj_set_style_border_width(o, 3, 0);
			lv_obj_set_style_border_color(o, C(acc), 0);
			lv_obj_set_style_border_opa(o, tab == fin_tab ? LV_OPA_COVER : LV_OPA_TRANSP, 0);
			if (tab == fin_tab) accenta(l, 1, 0);
			continue;
		}
		if (v->t == 'B') {
			int on = fa(v, 5)[0] == '1';
			uint32_t col = on ? strtoul(fa(v, 4), NULL, 16) : C_TXT3;
			o = base(fin_piede);
			lv_obj_set_flex_grow(o, 1);
			lv_obj_set_height(o, 60);
			lv_obj_set_style_radius(o, 16, 0);
			lv_obj_set_style_bg_color(o, C(col), 0);
			lv_obj_set_style_bg_opa(o, on ? 38 : 16, 0);
			lv_obj_set_flex_flow(o, LV_FLEX_FLOW_ROW);
			lv_obj_set_flex_align(o, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
			lv_obj_set_style_pad_column(o, 10, 0);
			etichetta(o, &i_28, col, icona_nome(fa(v, 3)));
			etichetta(o, &f_s20, col, fa(v, 2));
			if (on) { lv_obj_add_flag(o, LV_OBJ_FLAG_CLICKABLE); lv_obj_add_event_cb(o, su_azione, LV_EVENT_CLICKED, (void *)v); }
			continue;
		}
		if (tab != fin_tab && v->t != 'E') continue;
		if (v->t == 'M') {
			int p = atoi(fa(v, 2));
			o = base(fin_corpo);
			lv_obj_set_size(o, 276, 78);
			etichetta(o, &f_r16, C_TXT2, fa(v, 0));
			l = riga1(o, &f_s20, C_TXT, 276);
			lv_label_set_text(l, fa(v, 1));
			lv_obj_set_pos(l, 0, 24);
			if (p >= 0) {
				int g = fa(v, 3)[0] == '1' ? 100 - p : p;
				l = barra(o, 256, 6, g > 90 ? C_KO : g > 75 ? C_AMBRA : C_OK);
				lv_obj_set_pos(l, 0, 56);
				lv_bar_set_value(l, LV_MIN(p, 100), LV_ANIM_OFF);
			}
		} else if (v->t == 'S') {
			o = base(fin_corpo);
			lv_obj_set_size(o, 852, 44);
			l = etichetta(o, &f_s20, C_TXT, fa(v, 0));
			lv_obj_align(l, LV_ALIGN_BOTTOM_LEFT, 0, -4);
		} else if (v->t == 'R') {
			/* i valori lunghi (dischi, immagini) prendono tutta la riga */
			lv_point_t d;
			lv_text_get_size(&d, fa(v, 1), &f_s16, 0, 0, LV_COORD_MAX, LV_TEXT_FLAG_NONE);
			lv_point_t d0;
			lv_text_get_size(&d0, fa(v, 0), &f_r16, 0, 0, LV_COORD_MAX, LV_TEXT_FLAG_NONE);
			int larga = d.x > 270 || d0.x > 270;
			o = base(fin_corpo);
			lv_obj_set_size(o, larga ? 852 : 276, 52);
			l = etichetta(o, &f_r14, C_TXT2, fa(v, 0));
			l = riga1(o, &f_s16, C_TXT, larga ? 852 : 276);
			lv_label_set_text(l, fa(v, 1));
			lv_obj_set_pos(l, 0, 20);
		} else if (v->t == 'V') {
			int on = fa(v, 4)[0] == '1', spunta = fa(v, 3)[0] == '1', ico = fa(v, 5)[0] != 0;
			o = base(fin_corpo);
			lv_obj_set_size(o, 420, 58);
			lv_obj_set_style_radius(o, 14, 0);
			lv_obj_set_style_bg_color(o, C(0x2A3650), 0);
			lv_obj_set_style_bg_opa(o, on ? LV_OPA_COVER : 90, 0);
			if (ico) { l = etichetta(o, &i_28, on ? C_TXT2 : C_TXT3, icona_nome(fa(v, 5))); lv_obj_align(l, LV_ALIGN_LEFT_MID, 16, 0); }
			l = riga1(o, &f_s20, on ? C_TXT : C_TXT3, 420 - (ico ? 60 : 18) - 50);
			lv_label_set_text(l, fa(v, 2));
			lv_obj_align(l, LV_ALIGN_LEFT_MID, ico ? 60 : 18, 0);
			if (spunta) { l = etichetta(o, &i_28, C_TXT, ICO_CHECK_CIRCLE); accenta(l, 1, 0); lv_obj_align(l, LV_ALIGN_RIGHT_MID, -14, 0); }
			if (on) { lv_obj_add_flag(o, LV_OBJ_FLAG_CLICKABLE); lv_obj_add_event_cb(o, su_voce, LV_EVENT_CLICKED, (void *)v); }
		} else if (v->t == 'I') {
			o = base(fin_corpo);
			lv_obj_set_size(o, 852, 56);
			l = etichetta(o, &f_s20, C_TXT, fa(v, 0));
			lv_obj_align(l, LV_ALIGN_LEFT_MID, 0, 0);
			l = lv_switch_create(o);
			lv_obj_set_size(l, 68, 38);
			lv_obj_align(l, LV_ALIGN_RIGHT_MID, -4, 0);
			lv_obj_set_ext_click_area(l, 10);
			lv_obj_set_style_bg_color(l, C(0x3A4966), LV_PART_MAIN);
			lv_obj_set_style_bg_opa(l, LV_OPA_TRANSP, LV_PART_INDICATOR);
			lv_obj_set_style_bg_color(l, C(acc), LV_PART_INDICATOR | LV_STATE_CHECKED);
			lv_obj_set_style_bg_opa(l, LV_OPA_COVER, LV_PART_INDICATOR | LV_STATE_CHECKED);
			lv_obj_set_style_radius(l, 19, LV_PART_MAIN);
			lv_obj_set_style_radius(l, 19, LV_PART_INDICATOR);
			lv_obj_set_style_radius(l, 19, LV_PART_KNOB);
			lv_obj_set_style_bg_color(l, C(0xFFFFFF), LV_PART_KNOB);
			lv_obj_set_style_pad_all(l, -4, LV_PART_KNOB);
			if (fa(v, 3)[0] == '1') lv_obj_add_state(l, LV_STATE_CHECKED);
			lv_obj_add_event_cb(l, su_interruttore, LV_EVENT_VALUE_CHANGED, (void *)v);
		} else {
			l = etichetta(fin_corpo, &f_r20, C_TXT2, fa(v, 0));
			lv_obj_set_width(l, 852);
			lv_label_set_long_mode(l, LV_LABEL_LONG_WRAP);
			lv_obj_set_style_pad_ver(l, 14, 0);
		}
	}
	lv_obj_update_layout(fin_corpo);
	lv_obj_scroll_to_y(fin_corpo, y, LV_ANIM_OFF);
	lv_obj_update_layout(fin_schede);
	lv_obj_scroll_to_x(fin_schede, xs, LV_ANIM_OFF);
	premibili(fin_box);
}

void ui_finestra_apri(const char *k, const char *titolo)
{
	chiudi_finestra(NULL);
	snprintf(fin_k, sizeof fin_k, "%s", k);
	fin_tab = 0;
	fin.n = 0;
	fin_box = base(lv_screen_active());   /* non lv_layer_top: li' LVGL ridisegnerebbe anche la pagina coperta */
	lv_obj_set_size(fin_box, 1024, 600);
	lv_obj_set_style_bg_color(fin_box, C(0), 0);
	lv_obj_set_style_bg_opa(fin_box, 150, 0);
	lv_obj_add_flag(fin_box, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_USER_1);
	lv_obj_add_event_cb(fin_box, chiudi_finestra, LV_EVENT_CLICKED, NULL);
	lv_obj_t *p = scheda(fin_box, 904, 572);
	lv_obj_set_pos(p, 104, 14);                  /* di vetro come le altre schede */
	lv_obj_set_style_pad_all(p, 0, 0);
	lv_obj_add_flag(p, LV_OBJ_FLAG_CLICKABLE);
	fin_testa = base(p);
	lv_obj_set_size(fin_testa, 800, 64);
	lv_obj_set_pos(fin_testa, 26, 6);
	lv_obj_set_flex_flow(fin_testa, LV_FLEX_FLOW_ROW);
	lv_obj_set_flex_align(fin_testa, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
	lv_obj_set_style_pad_column(fin_testa, 12, 0);
	etichetta(fin_testa, &f_s26, C_TXT, titolo);
	lv_obj_t *x = tondo(p, 48, &i_28, ICO_CLOSE, chiudi_finestra);
	lv_obj_align(x, LV_ALIGN_TOP_RIGHT, -16, 14);
	fin_schede = base(p);
	lv_obj_set_size(fin_schede, 902, 49);
	lv_obj_set_pos(fin_schede, 0, 70);
	lv_obj_set_style_pad_hor(fin_schede, 10, 0);
	lv_obj_set_flex_flow(fin_schede, LV_FLEX_FLOW_ROW);
	scorrevole(fin_schede);
	lv_obj_set_scroll_dir(fin_schede, LV_DIR_HOR);
	lv_obj_set_style_border_side(fin_schede, LV_BORDER_SIDE_BOTTOM, 0);
	lv_obj_set_style_border_width(fin_schede, 1, 0);
	lv_obj_set_style_border_color(fin_schede, C(C_LINE), 0);
	fin_corpo = base(p);
	lv_obj_set_size(fin_corpo, 902, 356);   /* dentro il bordo: se sporge di un pixel si ridisegna tutto cio' che c'e' dietro */
	lv_obj_set_pos(fin_corpo, 0, 122);
	lv_obj_set_style_pad_hor(fin_corpo, 25, 0);
	lv_obj_set_style_pad_ver(fin_corpo, 14, 0);
	lv_obj_set_style_pad_column(fin_corpo, 12, 0);
	lv_obj_set_style_pad_row(fin_corpo, 8, 0);
	lv_obj_set_flex_flow(fin_corpo, LV_FLEX_FLOW_ROW_WRAP);
	scorrevole(fin_corpo);
	fin_piede = base(p);
	lv_obj_set_size(fin_piede, 902, 88);
	lv_obj_align(fin_piede, LV_ALIGN_BOTTOM_LEFT, 0, 0);
	lv_obj_set_style_pad_hor(fin_piede, 22, 0);
	lv_obj_set_flex_flow(fin_piede, LV_FLEX_FLOW_ROW);
	lv_obj_set_flex_align(fin_piede, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
	lv_obj_set_style_pad_column(fin_piede, 12, 0);
	entra(p, 40, 180);
	premibili(fin_box);
	if (strcmp(k, "wifi")) deck_comando("finestra", k, "1");   /* il WiFi e' del box: la finestra la fa pag_wifi.c */
}

void ui_finestra_riga(char **c, int n)
{
	fin_t *f = &fin_n;
	if (!strcmp(c[0], "DF")) {
		int nostra = fin_box && n > 1 && !strcmp(c[1], fin_k);
		if (nostra && f->n && !dito_giu() && !lv_obj_is_scrolling(fin_corpo) && (fin.n != f->n || fin.np != f->np || memcmp(fin.pool, f->pool, f->np))) {
			fin = *f;
			fin_mostra();
		}
		f->n = f->np = 0;
		return;
	}
	if (!strcmp(c[0], "DET")) f->n = f->np = 0;
	if (!strcmp(c[0], "DE")) {        /* un errore non cancella cio' che si vede gia' */
		f->n = f->np = 0;
		if (fin_box && !fin.n) { lv_obj_clean(fin_corpo); etichetta(fin_corpo, &f_r20, C_TXT2, n > 1 ? c[1] : ""); }
		return;
	}
	if (f->n >= FIN_VOCI) return;
	fin_voce_t *v = &f->v[f->n];
	memset(v, 0, sizeof *v);
	v->t = !strcmp(c[0], "DET") ? 'H' : c[0][1];
	for (int i = 0; i < 8; i++) {
		const char *s = i + 1 < n ? c[i + 1] : "";
		size_t l = strlen(s) + 1;
		if (f->np + l > FIN_POOL) return;
		v->a[i] = f->np;
		memcpy(f->pool + f->np, s, l);
		f->np += l;
	}
	f->n++;
}
