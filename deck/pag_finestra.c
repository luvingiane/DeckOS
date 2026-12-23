/* Finestra di dettaglio quasi a tutto schermo, come quella di ProxMenux. Il contenuto lo descrive deckd a righe:
 *   DET chiave titolo id tipo stato colore logo   intestazione (logo: chiave di un'immagine, facoltativa)
 *   DT nome                                     nuova scheda
 *   DM nome valore perc scorta                  misura (barra se perc >= 0; scorta 1 = e' grave quando e' bassa)
 *   DS titolo | DR nome valore | DN testo       sezione, riga, nota
 *   DI nome azione id acceso                    interruttore
 *   DV azione id testo spunta attivo icona domanda messaggio    voce da toccare (spunta -1 = non ne ha; con domanda chiede conferma)
 *   DB azione id testo icona colore attivo domanda messaggio    pulsante in basso
 *   DE testo                                    errore        DF chiave   fine: si mostra
 * Come pagina (widget, gioco, app dai riquadri: P_DETT, col tasto indietro) anche:
 *   DC icona valore riga1 riga2 colore          riquadro grande (il meteo di adesso)
 *   DO ora icona valore sotto                   una colonna della striscia che scorre (le prossime ore)
 *   DG giorno icona max min sotto min_tutti max_tutti   una riga dei giorni, con la barra minima-massima
 *   DK icona nome valore                        tessera piccola, quattro per riga
 *   DP azione id immagine titolo sotto          copertina (la libreria dei giochi); azione "apri": apre il dettaglio id
 *   DW immagine                                 fascia larga quanto la pagina (852), gia' a misura
 *   DL azione id titolo sotto icona             riga a tutta larghezza da toccare (le puntate di un podcast) */
#define FIN_VOCI 320
#define FIN_POOL 32768
#define FIN_TAB 12

typedef struct { char t; uint16_t a[8]; } fin_voce_t;
typedef struct { char pool[FIN_POOL]; int np, n; fin_voce_t v[FIN_VOCI]; } fin_t;
static fin_t fin_n, fin;            /* in arrivo, mostrata */
static char fin_k[64];
static int fin_tab;
static lv_obj_t *fin_box, *fin_testa, *fin_schede, *fin_corpo, *fin_piede;

static int fin_pag;                 /* aperta come pagina (P_DETT) invece che sopra a tutto */
static int fin_riapre;
static int fin_manca;               /* un'immagine (copertina, logo) non era ancora arrivata: si ridisegna appena c'e' */              /* si chiude per aprirne un'altra: niente ritorno alla pagina di prima */
static int fin_aperta(void) { return fin_box != NULL && !fin_pag; }
static void su_dett_via(lv_event_t *e) { (void)e; ui_mostra_pagina(dett_da); }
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
	if (fin_pag && pagina == P_DETT && !fin_riapre) ui_mostra_pagina(dett_da);     /* chiusa da fuori (PC spento...): si torna indietro */
}

/* colore delle icone del meteo e dei dettagli */
static uint32_t col_icona(const char *n)
{
	static const struct { const char *n; uint32_t c; } T[] = {
		{ "sunny", 0xFBBF24 }, { "light_mode", 0xFBBF24 }, { "wb_twilight", 0xFB923C }, { "partly_cloudy_day", 0xFCD34D },
		{ "clear_night", 0xC4B5FD }, { "rainy", 0x60A5FA }, { "umbrella", 0x60A5FA }, { "water_drop", 0x60A5FA },
		{ "humidity_percentage", 0x60A5FA }, { "thunderstorm", 0xA78BFA }, { "weather_snowy", 0xE0F2FE }, { "eco", 0x4ADE80 },
		{ "thermostat", 0xF87171 } };
	for (size_t i = 0; i < sizeof T / sizeof *T; i++) if (!strcmp(T[i].n, n)) return T[i].c;
	return 0xCBD5E1;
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

static void su_poster(lv_event_t *e)
{
	const fin_voce_t *v = lv_event_get_user_data(e);
	if (!strcmp(fa(v, 0), "apri")) { char k[64], t[64]; snprintf(k, sizeof k, "%s", fa(v, 1)); snprintf(t, sizeof t, "%s", fa(v, 3)); ui_finestra_apri(k, t); }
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
	int y = lv_obj_get_scroll_y(fin_corpo), xs = lv_obj_get_scroll_x(fin_schede), tab = 0, n_tab = 0;
	for (int i = 0; i < fin.n; i++) if (fin.v[i].t == 'T') { tab = -1; break; }   /* senza schede (il meteo): tutto in vista */
	lv_obj_clean(fin_testa);
	lv_obj_clean(fin_schede);
	lv_obj_clean(fin_corpo);
	lv_obj_clean(fin_piede);
	lv_obj_t *striscia = NULL, *giorni = NULL;     /* le voci DO e DG di fila finiscono nella stessa scheda */
	fin_manca = 0;
	for (int i = 0; i < fin.n; i++) {
		const fin_voce_t *v = &fin.v[i];
		lv_obj_t *o, *l;
		if (v->t != 'O') striscia = NULL;
		if (v->t != 'G') giorni = NULL;
		if (v->t == 'H') {
			uint32_t col = strtoul(fa(v, 5), NULL, 16);
			const lv_image_dsc_t *d = fa(v, 6)[0] ? deck_immagine(fa(v, 6)) : NULL;
			fin_manca |= fa(v, 6)[0] && !d;
			if (fin_pag) {          /* il logo accanto al titolo della pagina, tra il tasto indietro e il nome */
				int prima = dett_logo;
				dett_logo = d != NULL;
				if (d) { lv_obj_set_size(dett_img, LV_SIZE_CONTENT, LV_SIZE_CONTENT); int h = img_entro(dett_img, d, 44, 44); lv_obj_set_y(dett_img, 16 + (44 - h) / 2); }
				if (prima != dett_logo || d) aggiorna_nav();
			} else if (d) img_lato(lv_image_create(fin_testa), d, 48);
			if (fin_pag) { snprintf(dett_tit, sizeof dett_tit, "%s", fa(v, 1)); testo_crudo(titolo, dett_tit); }   /* il titolo e' quello della pagina */
			else etichetta(fin_testa, &f_s26, C_TXT, fa(v, 1));
			etichetta(fin_testa, &f_r20, C_TXT2, fa(v, 2));
			if (fa(v, 3)[0]) pillola(fin_testa, 0xC4B5FD, fa(v, 3));
			if (fa(v, 4)[0]) pillola(fin_testa, col, fa(v, 4));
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
			const lv_image_dsc_t *im = fa(v, 3)[0] ? deck_immagine(fa(v, 3)) : NULL;   /* un logo vero (l'app da aprire), o un'icona */
			if (im) {
				img_lato(lv_image_create(o), im, 28);
			} else etichetta(o, &i_28, col, icona_nome(fa(v, 3)));
			etichetta(o, &f_s20, col, fa(v, 2));
			if (on) { lv_obj_add_flag(o, LV_OBJ_FLAG_CLICKABLE); lv_obj_add_event_cb(o, su_azione, LV_EVENT_CLICKED, (void *)v); }
			continue;
		}
		if (tab != fin_tab && v->t != 'E') continue;
		if (v->t == 'C') {
			uint32_t col = fa(v, 4)[0] ? strtoul(fa(v, 4), NULL, 16) : col_icona(fa(v, 0));
			o = scheda(fin_corpo, 852, 150);
			l = etichetta(o, &i_72, col, icona_nome(fa(v, 0)));
			lv_obj_align(l, LV_ALIGN_LEFT_MID, 0, 0);
			l = etichetta(o, &f_b72, C_TXT, fa(v, 1));
			lv_obj_align(l, LV_ALIGN_LEFT_MID, 108, 0);
			l = riga1(o, &f_s26, C_TXT, 440);
			lv_label_set_text(l, fa(v, 2));
			lv_obj_align(l, LV_ALIGN_TOP_LEFT, 330, 14);
			l = riga1(o, &f_r16, C_TXT2, 440);
			lv_label_set_text(l, fa(v, 3));
			lv_obj_align(l, LV_ALIGN_TOP_LEFT, 330, 56);
		} else if (v->t == 'O') {
			if (!striscia) {
				striscia = scheda(fin_corpo, 852, 156);
				lv_obj_set_style_pad_hor(striscia, 14, 0);
				lv_obj_set_flex_flow(striscia, LV_FLEX_FLOW_ROW);
				lv_obj_set_style_pad_column(striscia, 4, 0);
				scorrevole(striscia);
				lv_obj_set_scroll_dir(striscia, LV_DIR_HOR);
				lv_obj_set_scrollbar_mode(striscia, LV_SCROLLBAR_MODE_OFF);
			}
			o = base(striscia);
			lv_obj_set_size(o, 66, 116);
			lv_obj_set_flex_flow(o, LV_FLEX_FLOW_COLUMN);
			lv_obj_set_flex_align(o, LV_FLEX_ALIGN_SPACE_BETWEEN, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
			etichetta(o, &f_r14, C_TXT2, fa(v, 0));
			etichetta(o, &i_28, col_icona(fa(v, 1)), icona_nome(fa(v, 1)));
			etichetta(o, &f_s20, C_TXT, fa(v, 2));
			etichetta(o, &f_r14, 0x60A5FA, fa(v, 3));
		} else if (v->t == 'G') {
			if (!giorni) {
				giorni = scheda(fin_corpo, 852, LV_SIZE_CONTENT);
				lv_obj_set_style_pad_ver(giorni, 10, 0);
				lv_obj_set_flex_flow(giorni, LV_FLEX_FLOW_COLUMN);
			}
			int mx = atoi(fa(v, 2)), mn = atoi(fa(v, 3)), a = atoi(fa(v, 5)), b = atoi(fa(v, 6));
			o = base(giorni);
			lv_obj_set_size(o, 812, 46);
			l = etichetta(o, &f_s16, C_TXT, fa(v, 0));
			lv_obj_align(l, LV_ALIGN_LEFT_MID, 0, 0);
			l = etichetta(o, &f_r14, 0x60A5FA, fa(v, 4));
			lv_obj_align(l, LV_ALIGN_LEFT_MID, 120, 0);
			l = etichetta(o, &i_28, col_icona(fa(v, 1)), icona_nome(fa(v, 1)));
			lv_obj_align(l, LV_ALIGN_LEFT_MID, 186, 0);
			l = etichetta(o, &f_s16, C_TXT2, "");
			lv_label_set_text_fmt(l, "%d°", mn);
			lv_obj_align(l, LV_ALIGN_RIGHT_MID, -462, 0);
			lv_obj_t *t = base(o);                         /* la barra della settimana, e il tratto di questo giorno */
			lv_obj_set_size(t, 380, 6);
			lv_obj_align(t, LV_ALIGN_LEFT_MID, 372, 0);
			lv_obj_set_style_radius(t, 3, 0);
			lv_obj_set_style_bg_color(t, C(0xFFFFFF), 0);
			lv_obj_set_style_bg_opa(t, 26, 0);
			if (b > a) {
				lv_obj_t *s = base(t);
				int x0 = (mn - a) * 380 / (b - a), x1 = (mx - a) * 380 / (b - a);
				lv_obj_set_size(s, LV_MAX(6, x1 - x0), 6);
				lv_obj_set_x(s, x0);
				lv_obj_set_style_radius(s, 3, 0);
				lv_obj_set_style_bg_color(s, C(0x60A5FA), 0);
				lv_obj_set_style_bg_grad_color(s, C(0xFBBF24), 0);
				lv_obj_set_style_bg_grad_dir(s, LV_GRAD_DIR_HOR, 0);
				lv_obj_set_style_bg_opa(s, LV_OPA_COVER, 0);
			}
			l = etichetta(o, &f_s16, C_TXT, "");
			lv_label_set_text_fmt(l, "%d°", mx);
			lv_obj_align(l, LV_ALIGN_LEFT_MID, 768, 0);
		} else if (v->t == 'L') {
			o = base(fin_corpo);
			lv_obj_set_size(o, 852, 66);
			lv_obj_set_style_radius(o, 14, 0);
			lv_obj_set_style_bg_color(o, C(0x2A3650), 0);
			lv_obj_set_style_bg_opa(o, 160, 0);
			lv_obj_add_flag(o, LV_OBJ_FLAG_CLICKABLE);
			lv_obj_add_event_cb(o, su_poster, LV_EVENT_CLICKED, (void *)v);
			l = etichetta(o, &i_28, C_TXT2, icona_nome(fa(v, 4)));
			lv_obj_align(l, LV_ALIGN_LEFT_MID, 16, 0);
			l = riga1(o, &f_s16, C_TXT, 770);
			lv_label_set_text(l, fa(v, 2));
			lv_obj_set_pos(l, 60, 10);
			l = riga1(o, &f_r14, C_TXT2, 770);
			lv_label_set_text(l, fa(v, 3));
			lv_obj_set_pos(l, 60, 36);
		} else if (v->t == 'W') {
			const lv_image_dsc_t *im = deck_immagine(fa(v, 0));
			fin_manca |= !im;
			o = base(fin_corpo);
			lv_obj_set_size(o, 852, im ? (int)im->header.h : 220);
			lv_obj_set_style_radius(o, 18, 0);
			lv_obj_set_style_clip_corner(o, true, 0);
			if (im) lv_image_set_src(lv_image_create(o), im);
		} else if (v->t == 'P') {
			const lv_image_dsc_t *im = fa(v, 2)[0] ? deck_immagine(fa(v, 2)) : NULL;
			fin_manca |= fa(v, 2)[0] && !im;
			int ch = im ? (int)im->header.h : 198;          /* copertine dei giochi 132x198, dei podcast quadrate */
			o = base(fin_corpo);
			lv_obj_set_size(o, 132, ch + 50);
			lv_obj_add_flag(o, LV_OBJ_FLAG_CLICKABLE);
			lv_obj_add_event_cb(o, su_poster, LV_EVENT_CLICKED, (void *)v);
			lv_obj_t *c = base(o);                          /* la copertina, o un segnaposto col nome */
			lv_obj_set_size(c, 132, ch);
			lv_obj_set_style_radius(c, 14, 0);
			lv_obj_set_style_clip_corner(c, true, 0);
			lv_obj_set_style_bg_color(c, C(0x2A3650), 0);
			lv_obj_set_style_bg_opa(c, LV_OPA_COVER, 0);
			if (im) lv_image_set_src(lv_image_create(c), im);
			else { l = etichetta(c, &i_40, C_TXT3, ICO_SPORTS_ESPORTS); lv_obj_center(l); }
			l = riga1(o, &f_s16, C_TXT, 132);
			lv_label_set_text(l, fa(v, 3));
			lv_obj_set_pos(l, 0, ch + 6);
			l = riga1(o, &f_r14, !strcmp(fa(v, 4), "In gioco") ? C_OK : C_TXT2, 132);
			lv_label_set_text(l, fa(v, 4));
			lv_obj_set_pos(l, 0, ch + 28);
		} else if (v->t == 'K') {
			o = scheda(fin_corpo, 204, 104);
			lv_obj_set_style_pad_all(o, 16, 0);
			l = etichetta(o, &i_28, col_icona(fa(v, 0)), icona_nome(fa(v, 0)));
			l = riga1(o, &f_r14, C_TXT2, 130);
			lv_label_set_text(l, fa(v, 1));
			lv_obj_align(l, LV_ALIGN_TOP_LEFT, 38, 6);
			l = riga1(o, &f_s20, C_TXT, 172);
			lv_label_set_text(l, fa(v, 2));
			lv_obj_align(l, LV_ALIGN_BOTTOM_LEFT, 0, 0);
		} else if (v->t == 'M') {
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
	if (fin_pag) {           /* come pagina: niente spazio per schede e pulsanti che non ci sono */
		int s = lv_obj_get_child_count(fin_schede) > 0, p = lv_obj_get_child_count(fin_piede) > 0, y0 = lv_obj_get_child_count(fin_testa) ? 44 : 0;
		mostra(fin_schede, s);
		mostra(fin_piede, p);
		lv_obj_set_y(fin_schede, y0);
		lv_obj_set_y(fin_corpo, y0 + (s ? 52 : 0));
		lv_obj_set_height(fin_corpo, PAG_H - (y0 + (s ? 52 : 0)) - (p ? 88 : 0));
	}
	lv_obj_update_layout(fin_corpo);
	lv_obj_scroll_to_y(fin_corpo, y, LV_ANIM_OFF);
	lv_obj_update_layout(fin_schede);
	lv_obj_scroll_to_x(fin_schede, xs, LV_ANIM_OFF);
	premibili(fin_box);
}

void ui_finestra_apri(const char *k, const char *titolo)
{
	dett_logo = 0;
	int come_pag = !strncmp(k, "wid:", 4) || !strncmp(k, "gioco:", 6) || !strncmp(k, "app:", 4) || !strncmp(k, "giochi:", 7) || !strncmp(k, "gioco_lib:", 10)
		|| !strncmp(k, "podcast:", 8) || !strncmp(k, "pod:", 4);
	fin_riapre = 1;
	chiudi_finestra(NULL);
	fin_riapre = 0;
	snprintf(fin_k, sizeof fin_k, "%s", k);
	fin_tab = 0;
	fin.n = 0;
	fin_pag = come_pag;
	if (come_pag) {           /* una pagina vera, col tasto indietro: dentro le stesse parti della finestra */
		dett_radice = !strcmp(k, "giochi:") || !strcmp(k, "podcast:");
		if (dett_radice) dett_da = k[1] == 'i' ? P_GIOCHI : P_PODCAST;   /* dal dettaglio, indietro torna alla libreria */
		else if (pagina != P_DETT) dett_da = pagina;
		snprintf(dett_tit, sizeof dett_tit, "%s", titolo);
		fin_box = base(contenuto[P_DETT]);
		lv_obj_set_size(fin_box, PAG_W, PAG_H);
		fin_testa = base(fin_box);
		lv_obj_set_size(fin_testa, PAG_W, 40);
		lv_obj_set_flex_flow(fin_testa, LV_FLEX_FLOW_ROW);
		lv_obj_set_flex_align(fin_testa, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
		lv_obj_set_style_pad_column(fin_testa, 12, 0);
		fin_schede = base(fin_box);
		lv_obj_set_size(fin_schede, PAG_W, 49);
		lv_obj_set_flex_flow(fin_schede, LV_FLEX_FLOW_ROW);
		scorrevole(fin_schede);
		lv_obj_set_scroll_dir(fin_schede, LV_DIR_HOR);
		fin_corpo = base(fin_box);
		lv_obj_set_size(fin_corpo, PAG_W, PAG_H);
		lv_obj_set_style_pad_hor(fin_corpo, (PAG_W - 852) / 2, 0);
		lv_obj_set_style_pad_bottom(fin_corpo, 14, 0);
		lv_obj_set_style_pad_column(fin_corpo, 12, 0);
		lv_obj_set_style_pad_row(fin_corpo, 12, 0);
		lv_obj_set_flex_flow(fin_corpo, LV_FLEX_FLOW_ROW_WRAP);
		scorrevole(fin_corpo);
		fin_piede = base(fin_box);
		lv_obj_set_size(fin_piede, PAG_W, 88);
		lv_obj_align(fin_piede, LV_ALIGN_BOTTOM_LEFT, 0, 0);
		lv_obj_set_flex_flow(fin_piede, LV_FLEX_FLOW_ROW);
		lv_obj_set_flex_align(fin_piede, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
		lv_obj_set_style_pad_column(fin_piede, 12, 0);
		ui_mostra_pagina(P_DETT);
		deck_comando("finestra", k, "1");
		return;
	}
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
		if (nostra && f->n && !dito_giu() && !lv_obj_is_scrolling(fin_corpo) && (fin_manca || fin.n != f->n || fin.np != f->np || memcmp(fin.pool, f->pool, f->np))) {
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
