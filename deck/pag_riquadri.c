/* I riquadri di Casa, a pagine (si scorre). Ognuno mostra una pagina, un'app, una luce, una macchina del server o un widget;
 * tenendolo premuto si cambia. La scelta la conserva deckd (S.casa): "luci", ..., "app:id", "luce:id", "guest:tipo:id", "wid:id";
 * "" = vuoto, si vede un + e toccandolo si sceglie. */
static const struct { const char *k; int pag; uint32_t col; } RIQ[] = {
	{ "luci", P_LUCI, C_AMBRA }, { "server", P_SERVER, C_OK }, { "app", P_APP, 0x60A5FA }, { "schermi", P_SCHERMI, 0xF0ABFC },
	{ "ia", P_IA, 0x5EEAD4 }, { "pc", P_PC, 0x93C5FD }, { "audio", P_AUDIO, 0xFCA5A5 }, { "opzioni", P_OPZIONI, 0x94A3B8 },
};
enum { N_RIQ = sizeof RIQ / sizeof *RIQ };
static int riq_scelto;

static int riq_pagina(const char *k) { for (int i = 0; i < N_RIQ; i++) if (!strcmp(RIQ[i].k, k)) return i; return -1; }
static int riq_app(const char *k) { if (!strncmp(k, "app:", 4)) for (int i = 0; i < S.n_app; i++) if (!strcmp(S.app[i].id, k + 4)) return i; return -1; }
static int riq_luce(const char *k) { if (!strncmp(k, "luce:", 5)) for (int i = 0; i < S.n_luci; i++) if (!strcmp(S.luci[i].id, k + 5)) return i; return -1; }
static int riq_wid(const char *k) { if (!strncmp(k, "wid:", 4)) for (int i = 0; i < S.n_wid; i++) if (!strcmp(S.wid[i].id, k + 4)) return i; return -1; }
static const char *casa_k(int i) { return i < S.n_casa ? S.casa[i] : ""; }     /* i: posto assoluto, su tutte le pagine */
static int riq_guest(const char *k)
{
	char b[48];
	for (int i = 0; i < S.n_guest; i++) { snprintf(b, sizeof b, "guest:%s:%s", S.guest[i].tipo, S.guest[i].id); if (!strcmp(b, k)) return i; }
	return -1;
}

/* icona o logo, valore, nome e riga sotto; val vuoto = il nome prende il suo posto */
typedef struct { const char *ico, *logo; uint32_t col; char val[24], nome[48], sub[64]; } riq_t;

static void riq_leggi(const char *k, int pc, riq_t *r)
{
	memset(r, 0, sizeof *r);
	if (!k[0]) { r->ico = ICO_ADD; r->col = C_TXT3; return; }
	int i = riq_pagina(k);
	if (i >= 0) {
		int n = 0;
		r->ico = ICONE[RIQ[i].pag];
		if (RIQ[i].pag == P_SCHERMI) r->ico = ICO_BRIGHTNESS_6;
		r->col = RIQ[i].col;
		snprintf(r->nome, sizeof r->nome, "%s", NOMI[RIQ[i].pag]);
		switch (RIQ[i].pag) {
		case P_LUCI:
			for (int j = 0; j < S.n_luci; j++) n += S.luci[j].acceso;
			if (pc && S.luci_ok) { snprintf(r->val, sizeof r->val, "%d", n); snprintf(r->sub, sizeof r->sub, "%s", n == 1 ? "accesa" : "accese"); }
			else { snprintf(r->val, sizeof r->val, "–"); snprintf(r->sub, sizeof r->sub, "non collegate"); }
			break;
		case P_SERVER:
			for (int j = 0; j < S.n_guest; j++) n += !strcmp(S.guest[j].stato, "running");
			if (pc && S.srv_ok) { snprintf(r->val, sizeof r->val, "%d", n); snprintf(r->sub, sizeof r->sub, "attivi"); }
			else { snprintf(r->val, sizeof r->val, "–"); snprintf(r->sub, sizeof r->sub, "non raggiungibile"); }
			break;
		case P_APP:
			for (int j = 0; j < S.n_app; j++) n += S.app[j].attiva > 0;
			if (pc) snprintf(r->val, sizeof r->val, "%d", n); else snprintf(r->val, sizeof r->val, "–");
			snprintf(r->sub, sizeof r->sub, "%s", n == 1 ? "aperta" : "aperte");
			break;
		case P_SCHERMI: snprintf(r->val, sizeof r->val, "%d%%", S.lum_box); snprintf(r->sub, sizeof r->sub, "luminosità"); break;
		case P_IA:
			n = 101;
			for (int j = 0; j < S.n_lim; j++) if (S.lim[j].resta >= 0 && S.lim[j].resta < n) { n = S.lim[j].resta; snprintf(r->sub, sizeof r->sub, "rimanente · %s %s", S.lim[j].chi, S.lim[j].nome); }
			if (pc && n <= 100) snprintf(r->val, sizeof r->val, "%d%%", n);
			else { snprintf(r->val, sizeof r->val, "–"); snprintf(r->sub, sizeof r->sub, "limiti non letti"); }
			break;
		case P_PC:
			for (int j = 0; j < S.n_pc; j++) n += S.pc[j].vivo;
			if (pc) snprintf(r->val, sizeof r->val, "%d", n); else snprintf(r->val, sizeof r->val, "–");
			snprintf(r->sub, sizeof r->sub, "%s", n == 1 ? "acceso" : "accesi");
			break;
		case P_AUDIO: snprintf(r->val, sizeof r->val, "%d%%", S.volume); snprintf(r->sub, sizeof r->sub, "%s", S.muto ? "muto" : S.uscita); break;
		default: snprintf(r->sub, sizeof r->sub, "%s", S.rete);
		}
	} else if ((i = riq_app(k)) >= 0) {
		app_t *a = &S.app[i];
		r->ico = ICO_APPS; r->logo = a->logo; r->col = 0x60A5FA;
		snprintf(r->nome, sizeof r->nome, "%s", a->nome);
		snprintf(r->sub, sizeof r->sub, "%s", a->attiva == 2 ? "in primo piano" : a->attiva ? "aperta" : "");
	} else if ((i = riq_luce(k)) >= 0) {
		luce_t *l = &S.luci[i];
		r->ico = ICO_LIGHTBULB; r->col = l->acceso ? C_AMBRA : C_TXT3;
		snprintf(r->nome, sizeof r->nome, "%s", l->nome);
		if (l->acceso && l->dimmer) snprintf(r->sub, sizeof r->sub, "%s · %d%%", l->stanza, l->lum);
		else snprintf(r->sub, sizeof r->sub, "%s · %s", l->stanza, T(l->acceso ? "accesa" : "spenta"));
	} else if ((i = riq_wid(k)) >= 0) {
		r->ico = icona_nome(S.wid[i].ico); r->col = S.wid[i].col; r->logo = S.wid[i].logo;
		snprintf(r->val, sizeof r->val, "%s", S.wid[i].val);
		snprintf(r->nome, sizeof r->nome, "%s", S.wid[i].nome);
		snprintf(r->sub, sizeof r->sub, "%s", S.wid[i].sub);
	} else if ((i = riq_guest(k)) >= 0) {
		guest_t *g = &S.guest[i];
		int su = !strcmp(g->stato, "running");
		r->ico = ICO_DNS; r->logo = g->n_app ? g->app[0].logo : g->marchio40; r->col = su ? C_OK : C_TXT3;
		snprintf(r->nome, sizeof r->nome, "%s", g->nome);
		if (su) snprintf(r->sub, sizeof r->sub, "CPU %d%%", (g->cpu + 5) / 10); else snprintf(r->sub, sizeof r->sub, "%s", T("spenta"));
	} else {
		r->ico = ICO_LINK_OFF; r->col = C_TXT3;           /* tolta, o non ancora arrivata */
		snprintf(r->nome, sizeof r->nome, "Non disponibile");
	}
}

/* il nome del riquadro i, gia' tradotto (per Opzioni) */
static const char *riq_nome(int i, int pc)
{
	static char b[8][48];
	riq_t r;
	riq_leggi(casa_k(i), pc, &r);
	snprintf(b[i], sizeof b[i], "%s", T(r.nome[0] ? r.nome : "–"));
	return b[i];
}

static void riempi_riquadri(int pc)
{
	static char firma[8][240];
	casa_punti_aggiorna();
	for (int i = 0; i < n_tile(); i++) {
		riq_t r;
		char b[240];
		const char *k = casa_k(casa_off + i);
		riq_leggi(k, pc, &r);
		const lv_image_dsc_t *d = r.logo && r.logo[0] ? deck_immagine(r.logo) : NULL;
		snprintf(b, sizeof b, "%s|%s|%s|%s|%x|%d", k, r.val, r.nome, r.sub, (unsigned)r.col, d != NULL);
		if (!cambiata(firma[i], sizeof firma[i], b)) continue;
		lv_obj_t *q = casa_tile[i];
		lv_obj_clean(q);
		if (!k[0]) { lv_obj_center(etichetta(q, &i_40, C_TXT3, ICO_ADD)); continue; }   /* posto vuoto */
		/* lo spazio vero dentro al riquadro: 212 in riga, 160 in griglia; nei piccoli il nome scende di corpo */
		int iw = lv_obj_get_style_width(q, 0) - lv_obj_get_style_pad_left(q, 0) - lv_obj_get_style_pad_right(q, 0);
		int ih = lv_obj_get_style_height(q, 0) - lv_obj_get_style_pad_top(q, 0) - lv_obj_get_style_pad_bottom(q, 0);
		int basso = ih < 140;      /* 2x3 e 2x4: icona piccola, valore in alto a destra */
		const lv_font_t *fn = iw < 150 ? &f_s16 : &f_s20;
		if (d) {
			img_lato(lv_image_create(q), d, basso ? 28 : 40);   /* come le icone: 28 nei riquadri bassi, 40 negli altri */
		}
		else etichetta(q, basso ? &i_28 : &i_40, r.col, r.ico);
		if (r.val[0]) {
			lv_obj_t *v = riga1(q, basso ? &f_s26 : &f_b40, C_TXT, basso ? iw - 40 : iw);
			lv_label_set_text(v, r.val);
			if (basso) { lv_obj_set_style_text_align(v, LV_TEXT_ALIGN_RIGHT, 0); lv_obj_align(v, LV_ALIGN_TOP_RIGHT, 0, -4); }
			else lv_obj_align(v, LV_ALIGN_BOTTOM_LEFT, 0, -46);
		}
		lv_obj_t *n = etichetta(q, fn, C_TXT, "");
		lv_obj_set_width(n, iw);
		lv_label_set_long_mode(n, LV_LABEL_LONG_DOT);
		lv_obj_set_height(n, lv_font_get_line_height(fn) * (r.val[0] || lv_text_get_width(T(r.nome), strlen(T(r.nome)), fn, 0) <= iw ? 1 : 2));
		lv_label_set_text(n, r.nome);
		lv_obj_align(n, LV_ALIGN_BOTTOM_LEFT, 0, -20);
		lv_obj_t *s = riga1(q, &f_r14, C_TXT2, iw);
		lv_label_set_text(s, r.sub);
		lv_obj_align(s, LV_ALIGN_BOTTOM_LEFT, 0, 0);
	}
}

/* ---- scelta */
static void riq_metti(lv_event_t *e)
{
	const char *k = lv_event_get_user_data(e);
	char n[4];
	snprintf(n, sizeof n, "%d", riq_scelto);
	while (S.n_casa <= riq_scelto) S.casa[S.n_casa++][0] = 0;          /* risposta immediata; deckd conferma */
	snprintf(S.casa[riq_scelto], sizeof S.casa[0], "%s", k);
	deck_comando("casa", n, k);
	chiudi_modale(NULL);
	ui_aggiorna(&S);
}
static void riq_libera(lv_event_t *e) { free(lv_event_get_user_data(e)); }

static void riq_voce(lv_obj_t *l, const char *k)
{
	riq_t r;
	riq_leggi(k, 1, &r);
	if (!k[0]) { r.ico = ICO_CLOSE; r.col = C_TXT2; snprintf(r.nome, sizeof r.nome, "Lascia vuoto"); }
	int qui = !strcmp(k, casa_k(riq_scelto));
	lv_obj_t *o = base(l);
	lv_obj_set_size(o, 330, 56);
	lv_obj_set_style_radius(o, 16, 0);
	if (qui) lv_obj_add_style(o, &st_acc_tinta, 0);
	else { lv_obj_set_style_bg_color(o, C(0xFFFFFF), 0); lv_obj_set_style_bg_opa(o, 14, 0); }
	lv_obj_add_flag(o, LV_OBJ_FLAG_CLICKABLE);
	char *mia = strdup(k);
	lv_obj_add_event_cb(o, riq_metti, LV_EVENT_CLICKED, mia);
	lv_obj_add_event_cb(o, riq_libera, LV_EVENT_DELETE, mia);
	lv_obj_t *i = etichetta(o, &i_28, r.col == C_TXT3 ? C_TXT2 : r.col, r.ico);
	lv_obj_align(i, LV_ALIGN_LEFT_MID, 14, 0);
	i = riga1(o, &f_s16, C_TXT, 262);
	lv_label_set_text(i, r.nome);
	lv_obj_align(i, LV_ALIGN_LEFT_MID, 56, 0);
}

static void riq_scegli(int i)
{
	riq_scelto = i;
	lv_obj_t *c = apri_modale("Cosa mostrare qui", NULL, 736);
	lv_obj_t *l = base(c);
	lv_obj_set_size(l, 680, 400);
	lv_obj_set_flex_flow(l, LV_FLEX_FLOW_ROW_WRAP);
	lv_obj_set_style_pad_row(l, 10, 0);
	lv_obj_set_style_pad_column(l, 20, 0);
	scorrevole(l);
	char k[100];
	const char *T[] = { "Widget", "Pagine", "Applicazioni", "Luci", "Server" };
	for (int g = -1; g < 4; g++) {
		int n = g == -1 ? S.n_wid : g == 0 ? N_RIQ : g == 1 ? S.n_app : g == 2 ? S.n_luci : S.n_guest;
		if (!n) continue;
		lv_obj_t *t = etichetta(l, &f_s16, C_TXT2, T[g + 1]);
		lv_obj_set_width(t, 680);
		for (int j = 0; j < n; j++) {
			if (g == 0 && !configurata(RIQ[j].pag)) continue;
			if (g == -1) snprintf(k, sizeof k, "wid:%s", S.wid[j].id);
			else if (g == 0) snprintf(k, sizeof k, "%s", RIQ[j].k);
			else if (g == 1) snprintf(k, sizeof k, "app:%s", S.app[j].id);
			else if (g == 2) snprintf(k, sizeof k, "luce:%s", S.luci[j].id);
			else snprintf(k, sizeof k, "guest:%s:%s", S.guest[j].tipo, S.guest[j].id);
			if (strcmp(k, "app:pip")) riq_voce(l, k);
		}
	}
	if (casa_k(i)[0]) riq_voce(l, "");
	premibili(modale);
}

static void su_riquadro(lv_event_t *e)
{
	int i = casa_off + (int)(intptr_t)lv_event_get_user_data(e), j;
	if (casa_mosso) return;                     /* era uno scorrimento */
	const char *k = casa_k(i);
	if (lv_event_get_code(e) == LV_EVENT_LONG_PRESSED || !k[0]) { if (S.collegato) riq_scegli(i); return; }
	if ((j = riq_pagina(k)) >= 0) ui_mostra_pagina(RIQ[j].pag);
	else if ((j = riq_wid(k)) >= 0) ui_finestra_apri(k, S.wid[j].nome);
	else if ((j = riq_app(k)) >= 0) tocca_app(j, 0);
	else if ((j = riq_guest(k)) >= 0) ui_finestra_apri(k, S.guest[j].nome);
	else if ((j = riq_luce(k)) >= 0) {
		S.luci[j].acceso = !S.luci[j].acceso;          /* risposta immediata, poi conferma il server */
		deck_comando("luce", S.luci[j].id, S.luci[j].acceso ? "1" : "0");
		ui_aggiorna(&S);
	}
}
