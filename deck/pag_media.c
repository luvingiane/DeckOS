/* Pagine Casa e Audio: cio' che suona. L'arte parte dal bordo, sotto la dock, e svanisce a destra, come sfondo; la disposizione
 * e' da schermo d'auto: titolo, avanzamento, e sotto i comandi come soli segni grandi, senza bolle. */
#include <time.h>
#define MARGINE (PAG_X + 12)
/* riquadri di Casa: quattro fra PAG_X e DESTRA, o due schede doppie */
#define RIQ_W 212
#define RIQ_P (RIQ_W + 16)
#define DESTRA 1000
#define BARRE 48
/* il PiP sotto al player, al posto della copertina: 16:9 intero, dalla dock al bordo (strato video, pag_video.c) */
#define PIP_X (DOCK_X + DOCK_W + 6)
#define PIP_W (1024 - PIP_X)
#define PIP_H (PIP_W * 9 / 16)
#define PIP_Y ((600 - PIP_H) / 2)

typedef struct {
	int h, alte, linea;         /* altezza del pannello e dello spettro; y della riga di avanzamento */
	int destra;                 /* bordo destro: 1000, o la meta' schermo in Casa a griglia */
	int angolo;                 /* Casa a griglia: l'ora a riposo si mette al centro o in basso */
	lv_obj_t *pan, *arte[2], *vis, *nero, *zona, *tlogo, *perf;
	int su;                     /* quale delle due arti e' davanti */
	char chiave[24];
	lv_obj_t *fonte, *tit, *artista, *trasc, *rim, *ora, *data;
	lv_obj_t *comandi, *misto, *via_pip, *prec, *play, *succ, *ripeti;
	lv_obj_t *vol, *vol_l, *muto, *uscita, *uscita_l, *barra_vol;
} eroe_t;
static eroe_t EC, EA;
static float spettro[BARRE];        /* 0..1, insegue meta[] a ogni fotogramma */
static float meta[BARRE];
static uint32_t pos_tick;           /* quando e' arrivata S.pos */
static int verso = 1;               /* da che parte entra la prossima arte */
static lv_obj_t *casa_tile[8], *casa_p;
static int n_tile(void) { return casa_g ? 2 * casa_g : 4; }

/* dove sta il riquadro i (0-5) nella disposizione scelta */
static void pos_tile(int i, int *x, int *y, int *w, int *h)
{
	if (!casa_g) { *x = PAG_X + i * RIQ_P; *y = 362; *w = RIQ_W; *h = 226; return; }
	int righe = casa_g;
	*w = G_T;
	*h = (G_H - 16 * (righe - 1)) / righe;
	*x = G_X + (i % 2) * (G_T + 16);
	*y = G_Y + (i / 2) * (*h + 16);
}

/* due riquadri vicini (0-1, 2-3, 4-5): chiamata e gioco ne prendono il posto */
static void pos_coppia(int j, int *x, int *y, int *w, int *h)
{
	int x2, y2, w2, h2;
	pos_tile(2 * j, x, y, w, h);
	pos_tile(2 * j + 1, &x2, &y2, &w2, &h2);
	*w = x2 + w2 - *x;
}

static int fin_aperta(void);        /* pag_finestra.c */
static int in_ritardo(lv_obj_t *s) { return lv_obj_has_state(s, LV_STATE_PRESSED); }

static int posizione(void)
{
	if (!S.collegato || !S.titolo[0] || S.pos < 0 || !S.durata) return -1;
	int p = S.pos + (S.in_riproduzione ? (int)lv_tick_elaps(pos_tick) : 0);
	return p > S.durata ? S.durata : p;
}

static void su_zona_eroe(lv_event_t *e);    /* piu' sotto: Audio, o il pannello del gioco */
/* ---- comandi */
static void su_media(lv_event_t *e)
{
	const char *c = lv_event_get_user_data(e);
	if (!strcmp(c, "precedente")) verso = -1;
	if (!strcmp(c, "successivo")) verso = 1;
	if (!strcmp(c, "play_pausa")) { if (S.pos >= 0) S.pos = posizione(); pos_tick = lv_tick_get(); S.in_riproduzione = !S.in_riproduzione; }
	deck_comando("media", c, "1");
	ui_aggiorna(&S);
}
static void su_muto(lv_event_t *e) { (void)e; S.muto = !S.muto; deck_comando("muto", "", "toggle"); ui_aggiorna(&S); }

/* - e +: cinque punti alla volta */
static void su_passo_vol(lv_event_t *e)
{
	int v = LV_MAX(0, LV_MIN(100, S.volume + (int)(intptr_t)lv_event_get_user_data(e)));
	char t[8];
	S.volume = v;
	snprintf(t, sizeof t, "%d", v);
	deck_comando("volume", "", t);
	for (int i = 0; i < 2; i++) {
		eroe_t *E = i ? &EA : &EC;
		if (E->vol) { lv_slider_set_value(E->vol, v, LV_ANIM_OFF); lv_label_set_text_fmt(E->vol_l, "%d%%", v); }
	}
}

static void su_volume(lv_event_t *e)
{
	lv_obj_t *s = lv_event_get_target(e);
	int v = (int)lv_slider_get_value(s);
	lv_label_set_text_fmt(s == EC.vol ? EC.vol_l : EA.vol_l, "%d%%", v);
	S.volume = v;
	static uint32_t ultimo;
	/* il volume segue il dito, non piu' di 8 volte al secondo */
	if (lv_event_get_code(e) == LV_EVENT_RELEASED || lv_tick_elaps(ultimo) > 120) {
		char t[8];
		ultimo = lv_tick_get();
		snprintf(t, sizeof t, "%d", v);
		deck_comando("volume", "", t);
	}
}

/* ---- uscite, dietro un pulsante */
static const char *icona_uscita(const char *tipo)
{
	if (!strcmp(tipo, "airplay")) return ICO_AIRPLAY;
	if (!strcmp(tipo, "gruppo")) return ICO_SPEAKER_GROUP;
	if (!strcmp(tipo, "tv")) return ICO_TV;
	return ICO_SPEAKER;
}

static void su_uscita(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	if (i < 0 || i >= S.n_uscite) return;
	deck_comando("uscita", S.uscite[i].id, "1");
	for (int k = 0; k < S.n_uscite; k++) S.uscite[k].attiva = (k == i);
	snprintf(S.uscita, sizeof S.uscita, "%s", S.uscite[i].nome);
	chiudi_modale(NULL);
	ui_aggiorna(&S);
}

static void apri_uscite(lv_event_t *e)
{
	(void)e;
	lv_obj_t *c = apri_modale("Uscita audio", NULL, 520);
	lv_obj_t *l = base(c);
	lv_obj_set_size(l, 464, S.n_uscite > 6 ? 6 * 64 : S.n_uscite * 64);
	lv_obj_set_flex_flow(l, LV_FLEX_FLOW_COLUMN);
	lv_obj_set_style_pad_row(l, 8, 0);
	scorrevole(l);
	for (int i = 0; i < S.n_uscite; i++) {
		uscita_t *u = &S.uscite[i];
		lv_obj_t *r = base(l);
		lv_obj_set_size(r, 464, 56);
		lv_obj_set_style_radius(r, 16, 0);
		if (u->attiva) lv_obj_add_style(r, &st_acc_tinta, 0);
		else { lv_obj_set_style_bg_color(r, C(0xFFFFFF), 0); lv_obj_set_style_bg_opa(r, 14, 0); }
		lv_obj_add_flag(r, LV_OBJ_FLAG_CLICKABLE);
		lv_obj_add_event_cb(r, su_uscita, LV_EVENT_CLICKED, (void *)(intptr_t)i);
		lv_obj_t *ic = etichetta(r, &i_28, u->attiva ? acc : C_TXT2, icona_uscita(u->tipo));
		lv_obj_align(ic, LV_ALIGN_LEFT_MID, 16, 0);
		lv_obj_t *n = riga1(r, &f_s20, C_TXT, 380);
		lv_label_set_text(n, u->nome);
		lv_obj_align(n, LV_ALIGN_LEFT_MID, 62, 0);
	}
	premibili(modale);
}

/* ---- quale lettore: toccando la sorgente, se ne suonano piu' d'uno (anche AirPlay sugli altri computer) */
static void su_lettore(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	if (i < 0 || i >= S.n_lettori) return;
	deck_comando("lettore", S.lettori[i].k, "1");
	for (int k = 0; k < S.n_lettori; k++) S.lettori[k].scelto = (k == i);
	chiudi_modale(NULL);
}

static void apri_lettori(lv_event_t *e)
{
	(void)e;
	if (S.n_lettori < 2) return;
	lv_obj_t *c = apri_modale("Cosa sta suonando", NULL, 560);
	lv_obj_t *l = base(c);
	lv_obj_set_size(l, 504, S.n_lettori > 5 ? 5 * 76 : S.n_lettori * 76);
	lv_obj_set_flex_flow(l, LV_FLEX_FLOW_COLUMN);
	lv_obj_set_style_pad_row(l, 8, 0);
	scorrevole(l);
	for (int i = 0; i < S.n_lettori; i++) {
		lettore_t *x = &S.lettori[i];
		lv_obj_t *r = base(l);
		lv_obj_set_size(r, 504, 68);
		lv_obj_set_style_radius(r, 16, 0);
		if (x->scelto) lv_obj_add_style(r, &st_acc_tinta, 0);
		else { lv_obj_set_style_bg_color(r, C(0xFFFFFF), 0); lv_obj_set_style_bg_opa(r, 14, 0); }
		lv_obj_add_flag(r, LV_OBJ_FLAG_CLICKABLE);
		lv_obj_add_event_cb(r, su_lettore, LV_EVENT_CLICKED, (void *)(intptr_t)i);
		int ap = !strncmp(x->nome, "AirPlay", 7);
		lv_obj_t *ic = etichetta(r, &i_28, x->scelto ? acc : C_TXT2, ap ? ICO_AIRPLAY : x->suona ? ICO_MUSIC_NOTE : ICO_PAUSE);
		lv_obj_align(ic, LV_ALIGN_LEFT_MID, 16, 0);
		lv_obj_t *n = riga1(r, &f_s20, C_TXT, 420);
		lv_label_set_text(n, x->titolo[0] ? x->titolo : x->nome);
		lv_obj_align(n, LV_ALIGN_TOP_LEFT, 62, 10);
		n = riga1(r, &f_r14, C_TXT2, 420);
		if (x->artista[0]) testo_fmt(n, x->suona ? "%s · %s" : "%s · %s · in pausa", x->nome, x->artista);
		else testo_fmt(n, x->suona ? "%s" : "%s · in pausa", x->nome);
		lv_obj_align(n, LV_ALIGN_TOP_LEFT, 62, 38);
	}
	premibili(modale);
}

void ui_prova_lettori(int apri) { if (apri) apri_lettori(NULL); else chiudi_modale(NULL); }
void ui_prova_uscite(void) { apri_uscite(NULL); }

/* ---- disegno: spettro e avanzamento, tutto in un oggetto che non tocca il layout */
#define LINEA 6
static void disegna_vis(lv_event_t *e)
{
	eroe_t *E = lv_event_get_user_data(e);
	lv_layer_t *layer = lv_event_get_layer(e);
	lv_area_t c;
	lv_obj_get_coords(E->vis, &c);
	int w = lv_area_get_width(&c), fondo = c.y2 - LINEA - 6;
	lv_draw_rect_dsc_t d;
	lv_draw_rect_dsc_init(&d);
	if (!S.collegato || !(S.titolo[0] || S.in_riproduzione)) return;
	d.bg_color = lv_color_mix(C(acc), C(0xFFFFFF), 150);
	d.radius = 3;
	for (int i = S.pip[0] ? BARRE : 0; i < BARRE; i++) {      /* col PiP niente spettro: ogni ridisegno sopra al video costa */
		int bh = (int)(spettro[i] * E->alte + 0.5f);
		if (bh < 2) continue;
		int x = c.x1 + i * w / BARRE;
		d.bg_opa = 36 + (int)(spettro[i] * 70);
		lv_area_t r = { x + 1, fondo - bh, x + w / BARRE - 3, fondo };
		lv_draw_rect(layer, &d, &r);
	}
	int p = posizione();
	d.radius = LINEA / 2;
	d.bg_color = C(0xFFFFFF);
	d.bg_opa = 60;
	lv_area_t r = { c.x1, c.y2 - LINEA + 1, c.x2, c.y2 };
	lv_draw_rect(layer, &d, &r);
	if (p < 0) return;
	d.bg_opa = 235;
	r.x2 = c.x1 + LV_MAX(LINEA, (int)((int64_t)w * p / S.durata));
	lv_draw_rect(layer, &d, &r);
}

static eroe_t *visibile(void) { return pagina == P_CASA ? &EC : pagina == P_AUDIO ? &EA : NULL; }

static void riga_vis(eroe_t *E, int da, int a)   /* ridisegna solo le righe da..a contate dal fondo */
{
	lv_area_t c;
	lv_obj_get_coords(E->vis, &c);
	lv_area_t r = { c.x1, c.y2 - a, c.x2, c.y2 - da };
	lv_obj_invalidate_area(E->vis, &r);
}

void ui_spettro(const uint8_t *v, int n)
{
	for (int i = 0; i < BARRE; i++) meta[i] = i < n ? v[i] / 255.0f : 0;
}

/* deckd manda 30 letture al secondo: tra una e l'altra le barre inseguono, svelte a salire e dolci a scendere */
static void anima_spettro(lv_timer_t *t)
{
	(void)t;
	eroe_t *E = visibile();
	float prima = 0, dopo = 0;
	for (int i = 0; i < BARRE; i++) {
		prima = LV_MAX(prima, spettro[i]);
		float d = meta[i] - spettro[i];
		spettro[i] += d * (d > 0 ? 0.55f : 0.22f);
		if (spettro[i] < 0.004f) spettro[i] = 0;
		dopo = LV_MAX(dopo, spettro[i]);
	}
	if (E && !modale && !fin_aperta() && !S.pip[0] && prima + dopo > 0) riga_vis(E, LINEA + 4, LINEA + 8 + (int)(LV_MAX(prima, dopo) * E->alte));
}

static void tempo(lv_obj_t *l, int ms, const char *pre)
{
	int s = ms / 1000;
	if (s >= 3600) testo_fmt(l, "%s%d:%02d:%02d", pre, s / 3600, s / 60 % 60, s % 60);
	else testo_fmt(l, "%s%d:%02d", pre, s / 60, s % 60);
}

static void durata_voce(void);      /* pag_voce.c */
static void avanza_tempo(lv_timer_t *t)
{
	(void)t;
	durata_voce();
	eroe_t *E = visibile();
	if (!E) return;
	int p = posizione();
	mostra(E->trasc, p >= 0);
	mostra(E->rim, p >= 0);
	if (p < 0) return;
	tempo(E->trasc, p, "");
	tempo(E->rim, S.durata - p, "-");
	static int detto;                     /* col video sotto ogni ridisegno gli ruba tempo: basta uno al secondo */
	if (S.in_riproduzione && !(S.pip[0] && p / 1000 == detto)) riga_vis(E, 0, LINEA);
	detto = p / 1000;
}

/* ---- l'arte scorre via da una parte mentre la nuova entra dall'altra */
static void anim_arte(void *o, int32_t v)
{
	lv_obj_set_style_translate_x(o, v, 0);
	lv_obj_set_style_image_opa(o, 255 - LV_ABS(v) * 255 / 90, 0);
}
static void fine_arte(lv_anim_t *a) { lv_obj_add_flag(a->var, LV_OBJ_FLAG_HIDDEN); }

static void scorri(lv_obj_t *o, int da, int a, int via)
{
	lv_anim_t n;
	lv_anim_delete(o, anim_arte);
	lv_anim_init(&n);
	lv_anim_set_var(&n, o);
	lv_anim_set_values(&n, da, a);
	lv_anim_set_duration(&n, 260);
	lv_anim_set_path_cb(&n, via ? lv_anim_path_ease_in : lv_anim_path_ease_out);
	lv_anim_set_exec_cb(&n, anim_arte);
	if (via) lv_anim_set_completed_cb(&n, fine_arte);
	lv_anim_start(&n);
}

static void metti_arte(eroe_t *E, const char *k)
{
	if (!strcmp(E->chiave, k)) return;
	const lv_image_dsc_t *d = deck_immagine(k);
	if (k[0] && !d) return;                   /* in arrivo: riprovo al prossimo aggiornamento */
	int aveva = E->chiave[0] != 0;
	snprintf(E->chiave, sizeof E->chiave, "%s", k);
	if (aveva) scorri(E->arte[E->su], 0, -90 * verso, 1);
	if (!d) return;
	E->su ^= 1;
	lv_obj_t *n = E->arte[E->su];
	lv_image_set_src(n, d);
	lv_obj_set_x(n, d->header.w < 1024 ? 84 : 0);   /* la copertina subito dopo la dock (immagini.ARTE_X); giochi e video a tutto schermo */
	anim_arte(n, 90 * verso);
	mostra(n, 1);
	scorri(n, 90 * verso, 0, 0);
	verso = 1;
}

void ui_immagine_tolta(const void *d)
{
	lv_obj_t *o[] = { EC.arte[0], EC.arte[1], EA.arte[0], EA.arte[1], sfondo[0], sfondo[1], EC.tlogo, EA.tlogo };
	for (int i = 0; i < 8; i++) {
		if (!o[i] || lv_image_get_src(o[i]) != d) continue;
		lv_anim_delete(o[i], NULL);
		lv_obj_add_flag(o[i], LV_OBJ_FLAG_HIDDEN);
		lv_image_set_src(o[i], NULL);
	}
}

/* ---- costruzione */
/* un comando: solo il segno, con un'area di tocco larga; premuto, un alone tenue */
static lv_obj_t *segno(lv_obj_t *p, int w, int h, const lv_font_t *f, const char *ico, const char *cosa)
{
	lv_obj_t *o = base(p);
	lv_obj_set_size(o, w, h);
	lv_obj_set_style_radius(o, h / 2, 0);
	lv_obj_set_style_bg_color(o, C(0xFFFFFF), 0);
	lv_obj_set_style_bg_opa(o, 34, LV_STATE_PRESSED);
	lv_obj_add_flag(o, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_USER_1);
	lv_obj_t *l = etichetta(o, f, C_TXT, ico);
	lv_obj_set_style_text_opa(l, 90, LV_STATE_DISABLED);
	lv_obj_center(l);
	if (cosa) lv_obj_add_event_cb(o, su_media, LV_EVENT_CLICKED, (void *)cosa);
	return o;
}

static void su_via_pip(lv_event_t *e) { (void)e; deck_comando("pip", "", S.pip[0] ? "chiudi" : "apri"); }
static int vid_dissolvi;
static void su_pip(lv_event_t *e)
{
	eroe_t *E = lv_event_get_user_data(e);
	lv_point_t p;
	lv_area_t t;
	lv_indev_get_point(lv_indev_active(), &p);
	lv_obj_get_coords(E->tit, &t);
	if (E == &EC && p.y >= t.y1 - 12) { su_zona_eroe(e); return; }    /* sul titolo: il player allargato, anche col PiP */
	ui_video_solo(1);
	vid_dissolvi = -1;
}

static void crea_eroe(eroe_t *E, lv_obj_t *p, int h, int alte, int linea, int destra, int completo)
{
	int grande = h > 400, w = destra - MARGINE, stretto = w < 600;
	E->destra = destra;
	E->h = h;
	E->alte = alte;
	E->linea = linea;
	E->pan = base(p);
	lv_obj_set_size(E->pan, 1024, 600);   /* anche in Casa: l'arte prosegue dietro ai riquadri */
	E->nero = base(E->pan);               /* sotto al nero c'e' il video: dove l'interfaccia e' nera diventa trasparente */
	lv_obj_set_size(E->nero, 1024, 600);
	lv_obj_set_style_bg_color(E->nero, C(0), 0);
	lv_obj_set_style_bg_opa(E->nero, LV_OPA_COVER, 0);
	lv_obj_add_flag(E->nero, LV_OBJ_FLAG_HIDDEN);
	for (int i = 0; i < 2; i++) {
		E->arte[i] = lv_image_create(E->pan);
		lv_obj_set_pos(E->arte[i], 0, 0);   /* anche sotto la dock, che e' di vetro */
		lv_obj_add_flag(E->arte[i], LV_OBJ_FLAG_HIDDEN);
	}
	E->zona = base(E->pan);               /* un tocco sul video toglie di mezzo tutto tranne la dock */
	lv_obj_set_size(E->zona, 1024 - MARGINE, linea - 16);
	lv_obj_set_pos(E->zona, MARGINE, 0);
	lv_obj_add_flag(E->zona, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_USER_1 | LV_OBJ_FLAG_HIDDEN);
	lv_obj_add_event_cb(E->zona, su_pip, LV_EVENT_CLICKED, E);
	E->vis = base(E->pan);
	lv_obj_set_size(E->vis, w, alte + LINEA + 8);
	lv_obj_set_pos(E->vis, MARGINE, linea + LINEA - (alte + LINEA + 8));
	lv_obj_add_event_cb(E->vis, disegna_vis, LV_EVENT_DRAW_MAIN, E);

	/* in alto: da dove arriva, volume e uscita */
	int su_destra = casa_g && !completo ? 1000 : destra;    /* in griglia la barra passa sopra ai riquadri, non si stringe */
	if (su_destra != destra) stretto = 0;
	int largo_su = completo ? (stretto ? 490 : 600) : (stretto ? 420 : 560);   /* - e + sempre; allargato anche "riduci" */
	E->fonte = riga1(E->pan, &f_s16, 0xD3DBE8, LV_MIN(320, su_destra - MARGINE - largo_su - 16));   /* sulla riga del volume */
	lv_obj_set_pos(E->fonte, MARGINE, 34);
	lv_obj_add_flag(E->fonte, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_set_ext_click_area(E->fonte, 14);
	lv_obj_add_event_cb(E->fonte, apri_lettori, LV_EVENT_CLICKED, NULL);
	lv_obj_t *su = base(E->pan);
	lv_obj_set_size(su, largo_su, 56);
	lv_obj_align(su, LV_ALIGN_TOP_LEFT, su_destra - largo_su, 16);
	lv_obj_set_flex_flow(su, LV_FLEX_FLOW_ROW);
	lv_obj_set_flex_align(su, LV_FLEX_ALIGN_END, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
	lv_obj_set_style_pad_column(su, 12, 0);
	E->barra_vol = su;
	lv_obj_t *m = segno(su, 52, 52, &i_28, ICO_VOLUME_UP, NULL);
	lv_obj_add_event_cb(m, su_muto, LV_EVENT_CLICKED, NULL);
	E->muto = lv_obj_get_child(m, 0);
	{ lv_obj_t *b = segno(su, 48, 52, &i_28, ICO_REMOVE, NULL); lv_obj_add_event_cb(b, su_passo_vol, LV_EVENT_CLICKED, (void *)(intptr_t)-5); }
	E->vol = lv_slider_create(su);
	lv_obj_set_size(E->vol, stretto ? (completo ? 120 : 110) : 220, 10);
	stile_cursore(E->vol);
	lv_obj_set_style_bg_color(E->vol, C(0xFFFFFF), LV_PART_INDICATOR);
	lv_obj_add_event_cb(E->vol, su_volume, LV_EVENT_VALUE_CHANGED, NULL);
	lv_obj_add_event_cb(E->vol, su_volume, LV_EVENT_RELEASED, NULL);
	lv_obj_set_ext_click_area(E->vol, 22);
	{ lv_obj_t *b = segno(su, 48, 52, &i_28, ICO_ADD, NULL); lv_obj_add_event_cb(b, su_passo_vol, LV_EVENT_CLICKED, (void *)(intptr_t)5); }
	E->vol_l = etichetta(su, &f_s16, 0xD3DBE8, "");
	lv_obj_set_width(E->vol_l, 50);
	lv_obj_set_style_text_align(E->vol_l, LV_TEXT_ALIGN_RIGHT, 0);
	E->uscita = segno(su, 56, 52, &i_28, ICO_SPEAKER, NULL);
	lv_obj_add_event_cb(E->uscita, apri_uscite, LV_EVENT_CLICKED, NULL);
	E->uscita_l = lv_obj_get_child(E->uscita, 0);
	if (completo) {          /* il player allargato (non piu' nella dock): si torna a Casa da qui o dalla dock */
		lv_obj_t *r = segno(su, 56, 52, &i_28, ICO_CLOSE_FULLSCREEN, NULL);
		lv_obj_add_event_cb(r, su_nav, LV_EVENT_CLICKED, (void *)(intptr_t)P_CASA);
	}

	/* dietro titolo e artista l'immagine si scurisce verso il basso: si leggono anche sulle copertine chiare */
	lv_obj_t *om = base(E->pan);
	lv_obj_set_size(om, 1024, 600 - (linea - 180));   /* fino in fondo: niente bordo sopra ai riquadri */
	lv_obj_set_pos(om, 0, linea - 180);
	lv_obj_set_style_bg_color(om, C(0), 0);
	lv_obj_set_style_bg_opa(om, LV_OPA_COVER, 0);
	lv_obj_set_style_bg_main_opa(om, 0, 0);
	lv_obj_set_style_bg_grad_color(om, C(0), 0);
	lv_obj_set_style_bg_grad_opa(om, 190, 0);
	lv_obj_set_style_bg_grad_dir(om, LV_GRAD_DIR_VER, 0);
	/* titolo e artista poggiano sulla riga di avanzamento */
	lv_obj_t *col = base(E->pan);
	lv_obj_set_size(col, w, linea - 74 - 14);
	lv_obj_set_pos(col, MARGINE, 74);
	lv_obj_set_flex_flow(col, LV_FLEX_FLOW_COLUMN);
	lv_obj_set_flex_align(col, LV_FLEX_ALIGN_END, LV_FLEX_ALIGN_START, LV_FLEX_ALIGN_START);
	lv_obj_set_style_pad_row(col, 2, 0);
	E->tlogo = lv_image_create(col);          /* il logo del gioco, al posto del titolo: arriva gia' alla misura giusta */
	lv_obj_add_flag(E->tlogo, LV_OBJ_FLAG_HIDDEN);
	E->tit = etichetta(col, &f_b40, C_TXT, "");
	lv_obj_set_width(E->tit, w);
	lv_label_set_long_mode(E->tit, LV_LABEL_LONG_DOT);
	E->artista = riga1(col, grande ? &f_s26 : &f_r20, 0xD3DBE8, w);
	E->perf = riga1(col, &f_r16, 0xD3DBE8, w);       /* col gioco: le prestazioni, sotto al tempo */
	lv_obj_add_flag(E->perf, LV_OBJ_FLAG_HIDDEN);
	E->trasc = etichetta(E->pan, &f_s16, 0xD3DBE8, "");
	lv_obj_set_pos(E->trasc, MARGINE, linea + 14);
	E->rim = etichetta(E->pan, &f_s16, 0xD3DBE8, "");
	lv_obj_align(E->rim, LV_ALIGN_TOP_RIGHT, destra - 1024, linea + 14);

	/* quando tace: l'ora. In Casa a griglia la posizione la sceglie Opzioni (S.orologio): vedi posiziona_orologio() */
	E->angolo = grande && !completo;
	E->ora = etichetta(E->pan, E->angolo ? &f_b96 : &f_b72, C_TXT, "");
	E->data = etichetta(E->pan, E->angolo ? &f_s26 : &f_r20, C_TXT2, "");
	if (E->angolo) {
		lv_obj_set_width(E->ora, w);
		lv_obj_set_width(E->data, w);
	} else {
		lv_obj_set_pos(E->ora, MARGINE, grande ? 210 : 110);
		lv_obj_set_pos(E->data, MARGINE + 4, grande ? 298 : 198);
	}

	/* in Casa solo play/pausa, accanto al titolo; il resto del pannello porta alla pagina Audio */
	if (!completo) {
		E->comandi = segno(E->pan, 112, 96, &i_66, ICO_PLAY_ARROW, "play_pausa");
		lv_obj_set_pos(E->comandi, destra - 100, linea - 112);
		E->play = lv_obj_get_child(E->comandi, 0);
		lv_obj_set_width(col, w - 130);
		lv_obj_set_width(E->tit, w - 130);
		lv_obj_set_width(E->artista, w - 130);
		lv_obj_t *z = base(E->pan);
		lv_obj_set_size(z, 1024 - MARGINE, h);
		lv_obj_set_pos(z, MARGINE, 0);
		lv_obj_add_flag(z, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_USER_1);
		lv_obj_add_event_cb(z, su_zona_eroe, LV_EVENT_CLICKED, NULL);
		lv_obj_move_to_index(z, 3);      /* dietro ai comandi, e alla zona del PiP */
		return;
	}
	/* in Audio: i comandi sotto la riga, centrati; casuale e ripeti ai lati */
	int alto = stretto ? 88 : 100, largo = stretto ? 92 : 118, passo = largo + (stretto ? 6 : 8), lato = stretto ? 60 : 84;
	const lv_font_t *fp = stretto ? &i_56 : &i_66, *fg = stretto ? &i_66 : &i_88;
	E->comandi = base(E->pan);
	lv_obj_set_size(E->comandi, w, alto);
	lv_obj_set_pos(E->comandi, MARGINE, linea + 26);
	E->misto = segno(E->comandi, lato, 64, &i_28, ICO_SHUFFLE, "misto");
	E->via_pip = segno(E->comandi, lato, 64, &i_28, ICO_PIP_EXIT, NULL);
	lv_obj_add_event_cb(E->via_pip, su_via_pip, LV_EVENT_CLICKED, NULL);
	lv_obj_align(E->via_pip, LV_ALIGN_LEFT_MID, 0, 0);
	E->prec = segno(E->comandi, largo, alto, fp, ICO_SKIP_PREVIOUS, "precedente");
	lv_obj_t *b = segno(E->comandi, largo, alto, fg, ICO_PLAY_ARROW, "play_pausa");
	E->play = lv_obj_get_child(b, 0);
	E->succ = segno(E->comandi, largo, alto, fp, ICO_SKIP_NEXT, "successivo");
	E->ripeti = segno(E->comandi, lato, 64, &i_28, ICO_REPEAT, "ripeti");
	lv_obj_align(E->misto, LV_ALIGN_LEFT_MID, 0, 0);
	lv_obj_align(E->prec, LV_ALIGN_CENTER, -passo, 0);
	lv_obj_center(b);
	lv_obj_align(E->succ, LV_ALIGN_CENTER, passo, 0);
	lv_obj_align(E->ripeti, LV_ALIGN_RIGHT_MID, 0, 0);
}

static void crea_audio(lv_obj_t *p) { crea_eroe(&EA, p, 600, 220, 440, DESTRA, 1); }

static lv_obj_t *gioco_box;          /* apri e chiudi il gioco, in Casa */

static void su_gioco(lv_event_t *e)
{
	char t[128];
	if (!strcmp(lv_event_get_user_data(e), "apri")) { deck_comando("gioco", S.gioco_id, "apri"); return; }
	snprintf(t, sizeof t, T("Chiudere %s?"), S.gioco);
	conferma(t, "I dati non salvati verranno persi.", "gioco", S.gioco_id, "chiudi", C_KO, "Chiudi");
}

static void su_riquadro(lv_event_t *e);         /* pag_riquadri.c */
static void riempi_riquadri(int pc);

/* ---- pagine di riquadri: in riga si scorre in su, in griglia da destra a sinistra. Dopo l'ultima piena ce n'e' una vuota */
static int casa_off;                    /* primo posto mostrato */
static lv_obj_t *casa_punti;
static int casa_pagine(void)
{
	int per = n_tile(), n = (S.n_casa + per - 1) / per + (S.n_casa % per == 0);
	return LV_MAX(1, LV_MIN(n, MAX_CASA / per));
}
static void casa_punti_aggiorna(void)
{
	int n = casa_pagine(), q = n_tile();
	if (casa_off / q >= n) casa_off = (n - 1) * q;           /* tolti dei riquadri: si torna indietro */
	casa_off -= casa_off % q;                                 /* cambiata la disposizione */
	static int prima = -1;
	if (prima == n * 100 + casa_off / q + casa_g * 10000) return;
	prima = n * 100 + casa_off / q + casa_g * 10000;
	lv_obj_clean(casa_punti);
	mostra(casa_punti, n > 1);
	for (int i = 0; i < n; i++) {
		lv_obj_t *d = base(casa_punti);
		lv_obj_set_size(d, i == casa_off / q && casa_g ? 24 : 8, i == casa_off / q && !casa_g ? 24 : 8);
		lv_obj_set_style_radius(d, 4, 0);
		lv_obj_set_style_bg_color(d, C(0xFFFFFF), 0);
		lv_obj_set_style_bg_opa(d, i == casa_off / q ? 230 : 100, 0);
	}
}
static void anima_tr(void *o, int32_t v) { lv_obj_set_style_translate_x(o, casa_g ? v : 0, 0); lv_obj_set_style_translate_y(o, casa_g ? 0 : v, 0); lv_obj_set_style_opa(o, 255 - LV_ABS(v) * 4, 0); }
/* lo scorrimento lo misuriamo noi: il gesto di LVGL vuole un dito veloce, e intanto il riquadro si prendeva il tocco */
static lv_point_t casa_da;
static int casa_mosso;                  /* il dito si e' spostato: niente tocco ne' pressione lunga sul riquadro */
static void casa_vai(int dir);
static void su_casa_dito(lv_event_t *e)
{
	lv_point_t p;
	lv_indev_get_point(lv_indev_active(), &p);
	if (lv_event_get_code(e) == LV_EVENT_PRESSED) { casa_da = p; casa_mosso = 0; return; }
	int dx = p.x - casa_da.x, dy = p.y - casa_da.y, d = casa_g ? -dx : -dy;
	if (LV_MAX(LV_ABS(dx), LV_ABS(dy)) > 12) casa_mosso = 1;
	if (LV_ABS(d) < 40) return;
	lv_indev_wait_release(lv_indev_active());           /* una pagina per strisciata */
	casa_vai(d > 0 ? 1 : -1);
}
int ui_casa_pagina(void) { return casa_off / n_tile(); }
static void casa_vai(int dir)
{
	int p = casa_off / n_tile() + dir;
	if (p < 0 || p >= casa_pagine()) return;
	casa_off = p * n_tile();
	ui_aggiorna(&S);
	for (int i = 0; i < n_tile(); i++) {
		lv_anim_t a;
		lv_anim_init(&a);
		lv_anim_set_var(&a, casa_tile[i]);
		lv_anim_set_exec_cb(&a, anima_tr);
		lv_anim_set_values(&a, dir * 48, 0);
		lv_anim_set_duration(&a, 220);
		lv_anim_set_delay(&a, i * 18);
		lv_anim_set_path_cb(&a, lv_anim_path_ease_out);
		anima_tr(casa_tile[i], dir * 48);
		lv_anim_start(&a);
	}
}

static void crea_casa(lv_obj_t *p)
{
	casa_p = p;
	if (casa_g) crea_eroe(&EC, p, 600, 200, 548, G_X - 16, 0);   /* a sinistra della griglia, la riga in basso come i riquadri; solo play */
	else crea_eroe(&EC, p, 350, 170, 296, DESTRA, 0);
	{                       /* sotto ai riquadri, tutta la loro zona: si striscia anche dagli spazi in mezzo */
		int x0, y0, w0, h0, x1, y1, w1, h1;
		pos_tile(0, &x0, &y0, &w0, &h0);
		pos_tile(n_tile() - 1, &x1, &y1, &w1, &h1);
		lv_obj_t *pista = base(p);
		lv_obj_set_pos(pista, x0, y0);
		lv_obj_set_size(pista, x1 + w1 - x0, y1 + h1 - y0);
		lv_obj_add_flag(pista, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_PRESS_LOCK | LV_OBJ_FLAG_USER_1);   /* USER_1: non si accende */
		lv_obj_add_event_cb(pista, su_casa_dito, LV_EVENT_PRESSED, NULL);
		lv_obj_add_event_cb(pista, su_casa_dito, LV_EVENT_PRESSING, NULL);
	}
	for (int i = 0; i < n_tile(); i++) {        /* il contenuto: pag_riquadri.c */
		int x, y, w, h;
		pos_tile(i, &x, &y, &w, &h);
		lv_obj_t *q = casa_tile[i] = scheda(p, w, h);
		vetro(q, 0);
		lv_obj_set_pos(q, x, y);
		lv_obj_add_flag(q, LV_OBJ_FLAG_CLICKABLE);
		lv_obj_add_event_cb(q, su_riquadro, LV_EVENT_SHORT_CLICKED, (void *)(intptr_t)i);
		lv_obj_add_event_cb(q, su_riquadro, LV_EVENT_LONG_PRESSED, (void *)(intptr_t)i);
		lv_obj_add_event_cb(q, su_casa_dito, LV_EVENT_PRESSED, NULL);
		lv_obj_add_event_cb(q, su_casa_dito, LV_EVENT_PRESSING, NULL);
		lv_obj_add_flag(q, LV_OBJ_FLAG_PRESS_LOCK);          /* il dito che esce dal riquadro strisciando resta suo */
	}
	int x0, y0, w0, h0, x1, y1, w1, h1;                 /* i puntini delle pagine, nel margine a destra dei riquadri */
	pos_tile(0, &x0, &y0, &w0, &h0);
	pos_tile(n_tile() - 1, &x1, &y1, &w1, &h1);
	casa_punti = base(p);           /* in riga si scorre in su: puntini a destra, in colonna; in griglia di lato: sotto, in fila */
	lv_obj_set_size(casa_punti, casa_g ? x1 + w1 - x0 : 8, casa_g ? 8 : LV_SIZE_CONTENT);
	lv_obj_set_flex_flow(casa_punti, casa_g ? LV_FLEX_FLOW_ROW : LV_FLEX_FLOW_COLUMN);
	lv_obj_set_flex_align(casa_punti, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
	lv_obj_set_style_pad_row(casa_punti, 6, 0);
	lv_obj_set_style_pad_column(casa_punti, 6, 0);
	if (casa_g) lv_obj_set_pos(casa_punti, x0, y1 + h1 + 2);
	else lv_obj_set_pos(casa_punti, x1 + w1 + 8, (y0 + y1 + h1) / 2 - 30);
	lv_obj_add_flag(casa_punti, LV_OBJ_FLAG_HIDDEN);
	gioco_box = base(EC.pan);           /* due tasti tondi, in fondo a destra come play/pausa: vai al gioco, chiudilo */
	lv_obj_set_size(gioco_box, 144, 64);
	lv_obj_set_pos(gioco_box, EC.destra - 144, EC.linea - 78);
	lv_obj_t *a = tondo(gioco_box, 64, &i_28, ICO_SPORTS_ESPORTS, NULL), *x = tondo(gioco_box, 64, &i_28, ICO_CLOSE, NULL);
	lv_obj_add_flag(a, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_add_flag(x, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_add_event_cb(a, su_gioco, LV_EVENT_CLICKED, "apri");
	lv_obj_add_event_cb(x, su_gioco, LV_EVENT_CLICKED, "chiudi");
	lv_obj_set_style_text_color(lv_obj_get_child(x, 0), C(0xFCA5A5), 0);
	lv_obj_align(x, LV_ALIGN_RIGHT_MID, 0, 0);
	lv_timer_create(avanza_tempo, 250, NULL);
	lv_timer_create(anima_spettro, 25, NULL);
}

/* ---- aggiornamento */
static void tempo_gioco_testo(lv_obj_t *o, int con_perf)
{
	int m = S.gioco_da ? LV_MAX(0, (int)((time(NULL) - S.gioco_da) / 60)) : 0;
	char t[48] = "";
	if (S.gioco_min) snprintf(t, sizeof t, T(" · %d ore in tutto"), (S.gioco_min + m) / 60);   /* i giochi non di Steam non hanno un totale */
	if (m >= 60) testo_fmt(o, "Da %d h %d min%s", m / 60, m % 60, t);
	else testo_fmt(o, "Da %d min%s", m, t);
	if (con_perf && S.gioco_perf[0]) {         /* e le prestazioni: il pannello intero si apre toccando */
		char b[200];
		snprintf(b, sizeof b, "%s  ·  %s", lv_label_get_text(o), S.gioco_perf);
		testo_crudo(o, b);
	}
}

/* il pannello del gioco (deckd: finestra "gioco:"): prestazioni, temperature, fotogrammi */
static void apri_pannello_gioco(void) { ui_finestra_apri("gioco:in_corso", S.gioco); }
static void su_zona_eroe(lv_event_t *e)
{
	(void)e;
	if (S.gioco[0] && !S.titolo[0] && !S.in_riproduzione) apri_pannello_gioco();   /* il pannello mostra il gioco */
	else ui_mostra_pagina(P_AUDIO);
}

/* Casa a griglia, a riposo: ora e data al centro della zona libera, o in basso a sinistra sul margine dei riquadri */
static void posiziona_orologio(eroe_t *E)
{
	static char era[8];
	const char *o = S.orologio[0] ? S.orologio : "centro";
	if (!E->angolo || !strcmp(era, o)) return;
	snprintf(era, sizeof era, "%s", o);
	int lo = lv_font_get_line_height(&f_b96), ld = lv_font_get_line_height(&f_s26);
	int centro = !strcmp(o, "centro");
	lv_obj_set_style_text_align(E->ora, centro ? LV_TEXT_ALIGN_CENTER : LV_TEXT_ALIGN_LEFT, 0);
	lv_obj_set_style_text_align(E->data, centro ? LV_TEXT_ALIGN_CENTER : LV_TEXT_ALIGN_LEFT, 0);
	if (centro) {
		lv_obj_set_pos(E->ora, MARGINE, 300 - (lo + ld) / 2 - 8);
		lv_obj_set_pos(E->data, MARGINE, 300 - (lo + ld) / 2 + lo - 4);
	} else {
		int fondo = 600 - 14 - ld;
		lv_obj_set_pos(E->data, MARGINE, fondo);
		lv_obj_set_pos(E->ora, MARGINE - 4, fondo - 8 - lo);
	}
}

static void aggiorna_eroe(eroe_t *E, int pc)
{
	posiziona_orologio(E);
	int pip = pc && S.pip[0];
	int g = E == &EC && pc && S.gioco[0] && !S.titolo[0] && !S.in_riproduzione;
	mostra(E->nero, pip); mostra(E->zona, pip);
	int c_e = pc && (S.titolo[0] || S.in_riproduzione);      /* qualcosa suona, o e' in pausa */
	metti_arte(E, (c_e || g) && !pip ? S.arte : "");
	const lv_image_dsc_t *lg = g && S.gioco_logo[0] ? deck_immagine(S.gioco_logo) : NULL;   /* il logo di Steam al posto del nome */
	mostra(E->fonte, c_e || g); mostra(E->tit, (c_e || g) && !lg); mostra(E->tlogo, lg != NULL); mostra(E->artista, c_e || g);
	mostra(E->perf, g && S.gioco_perf[0]);
	if (!g) {
		lv_obj_set_width(E->artista, lv_obj_get_style_width(E->tit, 0));
		lv_obj_set_style_text_font(E->artista, E->h > 400 ? &f_s26 : &f_r20, 0);
	}
	mostra(E->ora, !c_e && !g && !pip); mostra(E->data, !c_e && !g && !pip);
	if (E == &EC) mostra(gioco_box, g);
	mostra(E->comandi, c_e && S.comandi);   /* senza telecomando (AirPlay 2) i tasti mentirebbero */
	mostra(E->barra_vol, pc && S.desktop);      /* un Pi o un server non hanno volume da toccare */
	mostra(E->uscita, S.n_uscite > 0);
	if (c_e || g) {
		if (g) testo_fmt(E->fonte, S.gioco_amici[0] ? "In gioco · anche %s" : "In gioco%s", S.gioco_amici);
		else lv_label_set_text(E->fonte, S.player);     /* solo l'app ("AirPlay su Pi 2"): si legge tutta; l'uscita e' sul tasto */
		if (lg && lv_image_get_src(E->tlogo) != lg) lv_image_set_src(E->tlogo, lg);
		const char *tt = g ? S.gioco : S.titolo[0] ? S.titolo : S.uscita;
		if (strcmp(lv_label_get_text(E->tit), tt)) {
			/* i puntini valgono solo con un'altezza fissa: quella che serve, fino al massimo di righe */
			lv_point_t d;
			int rh = lv_font_get_line_height(&f_b40), righe = E->h > 400 ? 2 : 1;
			lv_text_get_size(&d, tt, &f_b40, 0, 0, lv_obj_get_style_width(E->tit, 0), LV_TEXT_FLAG_NONE);
			lv_obj_set_height(E->tit, LV_MIN(d.y, righe * rh));
			lv_label_set_text(E->tit, tt);
		}
		if (g) {                /* tempo e prestazioni su due righe, prima dei tasti del gioco */
			tempo_gioco_testo(E->artista, 0);
			testo_crudo(E->perf, S.gioco_perf);
			lv_obj_set_width(E->artista, E->destra - MARGINE - 170);
			lv_obj_set_width(E->perf, E->destra - MARGINE - 170);
			lv_obj_set_style_text_font(E->artista, &f_r20, 0);
		}
		else testo_fmt(E->artista, S.artista[0] && S.album[0] ? "%s — %s" : "%s%s", S.artista, S.album);
		testo(E->play, S.in_riproduzione ? ICO_PAUSE : ICO_PLAY_ARROW);
	}
	if (c_e && E->misto) {
		mostra(E->misto, S.misto >= 0 && !pip && !S.pip_si);
		mostra(E->via_pip, pip || S.pip_si);
		testo(lv_obj_get_child(E->via_pip, 0), pip ? ICO_PIP_EXIT : ICO_PIP);
		mostra(E->ripeti, S.ripeti >= 0);
		abilita(E->prec, S.indietro); abilita(lv_obj_get_child(E->prec, 0), S.indietro);
		abilita(E->succ, S.avanti); abilita(lv_obj_get_child(E->succ, 0), S.avanti);
		lv_obj_t *m = lv_obj_get_child(E->misto, 0), *r = lv_obj_get_child(E->ripeti, 0);
		lv_color_t cm = S.misto > 0 ? C(acc) : C(C_TXT), cr = S.ripeti > 0 ? C(acc) : C(C_TXT);
		if (!lv_color_eq(lv_obj_get_style_text_color(m, 0), cm)) lv_obj_set_style_text_color(m, cm, 0);
		if (!lv_color_eq(lv_obj_get_style_text_color(r, 0), cr)) lv_obj_set_style_text_color(r, cr, 0);
		testo(r, S.ripeti == 2 ? ICO_REPEAT_ONE : ICO_REPEAT);
	}
	testo(E->muto, S.muto ? ICO_VOLUME_OFF : ICO_VOLUME_UP);
	if (!in_ritardo(E->vol)) { lv_slider_set_value(E->vol, S.volume, LV_ANIM_ON); testo_fmt(E->vol_l, "%d%%", S.volume); }
	for (int i = 0; i < S.n_uscite; i++) if (S.uscite[i].attiva) testo(E->uscita_l, icona_uscita(S.uscite[i].tipo));
}

static void aggiorna_media(int pc)
{
	aggiorna_eroe(&EC, pc);
	aggiorna_eroe(&EA, pc);
	static int suonava;
	int suona = pc && (S.titolo[0] || S.in_riproduzione);
	if (suonava != suona) { memset(spettro, 0, sizeof spettro); memset(meta, 0, sizeof meta); lv_obj_invalidate(EC.vis); lv_obj_invalidate(EA.vis); }
	suonava = suona;
	avanza_tempo(NULL);

	riempi_riquadri(pc);
}
