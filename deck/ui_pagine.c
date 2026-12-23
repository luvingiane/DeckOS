/* Pagine del deck: incluso da ui.c (condivide i suoi mattoni e lo stato). */

/* con il dito sullo schermo le liste non si rifanno: distruggere l'elemento premuto annulla il tocco.
 * La firma resta vecchia, quindi si rifanno al primo aggiornamento dopo il rilascio. */
static int dito_giu(void)
{
	for (lv_indev_t *i = lv_indev_get_next(NULL); i; i = lv_indev_get_next(i))
		if (lv_indev_get_state(i) == LV_INDEV_STATE_PRESSED) return 1;
	return 0;
}

static int cambiata(char *firma, size_t n, const char *nuova)
{
	if (dito_giu() && firma[0]) return 0;
	if (!strcmp(firma, nuova)) return 0;
	snprintf(firma, n, "%s", nuova);
	return 1;
}

#include "pag_media.c"
#include "pag_finestra.c"
#include "pag_wifi.c"
#include "pag_voce.c"
#include "pag_ia.c"
#include "pag_video.c"

/* ------------------------------------------------------------ pagina Luci */
static lv_obj_t *lu_griglia, *lu_conta, *lu_tutte;
static int lu_sel;

static void su_luce(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	if (i < 0 || i >= S.n_luci) return;
	S.luci[i].acceso = !S.luci[i].acceso;  /* risposta immediata, poi conferma da deckd */
	deck_comando("luce", S.luci[i].id, S.luci[i].acceso ? "1" : "0");
	ui_aggiorna(&S);
}

static void su_lum_luce(lv_event_t *e)
{
	lv_obj_t *s = lv_event_get_target(e);
	char v[8];
	snprintf(v, sizeof v, "%d", (int)lv_slider_get_value(s));
	if (lu_sel >= 0 && lu_sel < S.n_luci) deck_comando("luce_lum", S.luci[lu_sel].id, v);
}

static void su_luce_lunga(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	if (i < 0 || i >= S.n_luci || !S.luci[i].dimmer) return;
	lu_sel = i;
	lv_obj_t *c = apri_modale(S.luci[i].nome, "Luminosità", 560);
	lv_obj_t *s = lv_slider_create(c);
	lv_obj_set_size(s, 504, 24);
	stile_cursore(s);
	lv_obj_set_style_bg_color(s, C(C_AMBRA), LV_PART_INDICATOR);
	lv_slider_set_value(s, S.luci[i].lum, LV_ANIM_OFF);
	lv_obj_add_event_cb(s, su_lum_luce, LV_EVENT_RELEASED, NULL);
	lv_obj_t *b = pulsante(c, 160, 52, 0xFFFFFF, 26, C_TXT, "Fatto");
	lv_obj_add_event_cb(b, chiudi_modale, LV_EVENT_CLICKED, NULL);
}

static void su_tutte_spente(lv_event_t *e)
{
	(void)e;
	conferma("Spegnere tutte le luci?", "Si spengono tutte le luci accese in casa.", "luci_tutte", "", "0", C_AMBRA, "Spegni");
}

static void crea_luci(lv_obj_t *p)
{
	lu_conta = etichetta(p, &f_r20, C_TXT2, "");
	lv_obj_set_pos(lu_conta, 4, 14);
	lu_tutte = pulsante(p, 190, 48, C_AMBRA, 40, C_AMBRA, "Spegni tutte");
	lv_obj_align(lu_tutte, LV_ALIGN_TOP_RIGHT, 0, 0);
	lv_obj_add_event_cb(lu_tutte, su_tutte_spente, LV_EVENT_CLICKED, NULL);
	lu_griglia = base(p);
	lv_obj_set_size(lu_griglia, PAG_W, PAG_H - 64);
	lv_obj_set_pos(lu_griglia, 0, 64);
	lv_obj_set_flex_flow(lu_griglia, LV_FLEX_FLOW_ROW_WRAP);
	lv_obj_set_style_pad_row(lu_griglia, 16, 0);
	lv_obj_set_style_pad_column(lu_griglia, 16, 0);
	scorrevole(lu_griglia);
}

static void riempi_luci(void)
{
	lv_obj_clean(lu_griglia);
	int accese = 0;
	for (int i = 0; i < S.n_luci; i++) accese += S.luci[i].acceso;
	if (S.luci_ok) testo_fmt(lu_conta, accese ? "%d accese su %d" : "Tutte spente · %d luci", accese ? accese : S.n_luci, S.n_luci);
	else testo(lu_conta, "");
	mostra(lu_tutte, S.luci_ok && accese);
	if (!S.luci_ok) {
		vuoto(lu_griglia, ICO_LIGHTBULB, C_AMBRA, "Luci non collegate", S.luci_msg[0] ? S.luci_msg : "In attesa di Homebridge.");
		return;
	}
	for (int i = 0; i < S.n_luci; i++) {
		luce_t *u = &S.luci[i];
		lv_obj_t *t = scheda(lu_griglia, 289, 132);
		if (u->acceso) {
			lv_obj_set_style_bg_color(t, C(0x3A2A0B), 0);
			lv_obj_set_style_border_color(t, C(C_AMBRA), 0);
			lv_obj_set_style_border_opa(t, 90, 0);
		}
		lv_obj_add_flag(t, LV_OBJ_FLAG_CLICKABLE);
		lv_obj_add_event_cb(t, su_luce, LV_EVENT_SHORT_CLICKED, (void *)(intptr_t)i);
		lv_obj_add_event_cb(t, su_luce_lunga, LV_EVENT_LONG_PRESSED, (void *)(intptr_t)i);
		lv_obj_t *ic = etichetta(t, &i_40, u->acceso ? C_AMBRA : C_TXT3, ICO_LIGHTBULB);
		lv_obj_set_pos(ic, -4, -4);
		lv_obj_t *n = riga1(t, &f_s20, C_TXT, 249);
		lv_label_set_text(n, u->nome);
		lv_obj_set_pos(n, 0, 52);
		char s2[64];
		if (u->dimmer && u->acceso) snprintf(s2, sizeof s2, "%s · %d%%", u->stanza, u->lum);
		else snprintf(s2, sizeof s2, "%s · %s", u->stanza, T(u->acceso ? "accesa" : "spenta"));
		lv_obj_t *s3 = etichetta(t, &f_r16, u->acceso ? 0xFCD34D : C_TXT3, s2);
		lv_obj_set_pos(s3, 0, 78);
		if (u->dimmer && u->acceso) {
			lv_obj_t *bb = barra(t, 90, 6, C_AMBRA);
			lv_obj_align(bb, LV_ALIGN_TOP_RIGHT, 0, 12);
			lv_bar_set_value(bb, u->lum, LV_ANIM_OFF);
		}
	}
}

/* ------------------------------------------------------------ pagina Server */
static lv_obj_t *sv_nome, *sv_stato, *sv_info, *sv_cpu, *sv_ram, *sv_cpu_l, *sv_ram_l, *sv_griglia;

/* piccolo indicatore "CPU 3%" con barretta, per le schede dei guest */
static void misura(lv_obj_t *p, int x, const char *nome, const char *val, int perc, uint32_t col)
{
	lv_obj_t *n = etichetta(p, &f_r14, C_TXT3, nome);
	lv_obj_set_pos(n, x, 0);
	lv_obj_t *v = etichetta(p, &f_s16, C_TXT, val);
	lv_obj_set_pos(v, x, 18);
	if (perc >= 0) {
		lv_obj_t *b = barra(p, 110, 4, col);
		lv_obj_set_pos(b, x, 42);
		lv_bar_set_value(b, perc > 100 ? 100 : perc, LV_ANIM_OFF);
	}
}

static void loghi(lv_obj_t *p, guest_t *g, int dim)
{
	for (int k = 0; k < g->n_app; k++) {
		const lv_image_dsc_t *d = deck_immagine(g->app[k].logo);
		lv_obj_t *o = base(p);
		lv_obj_set_size(o, dim, dim);
		if (d) { lv_obj_t *im = lv_image_create(o); lv_image_set_src(im, d); lv_obj_center(im); }
		else { lv_obj_t *l = etichetta(o, &i_22, C_TXT2, ICO_DEPLOYED_CODE); lv_obj_center(l); }
		if (g->app[k].agg) {   /* aggiornamento disponibile: puntino ambra */
			lv_obj_t *pt = base(o);
			lv_obj_set_size(pt, 10, 10);
			lv_obj_set_style_radius(pt, 5, 0);
			lv_obj_set_style_bg_color(pt, C(C_AMBRA), 0);
			lv_obj_set_style_bg_opa(pt, LV_OPA_COVER, 0);
			lv_obj_align(pt, LV_ALIGN_TOP_RIGHT, 2, -2);
		}
	}
}

static void su_guest(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	if (i < 0 || i >= S.n_guest) return;
	char k[64];
	snprintf(k, sizeof k, "guest:%s:%s", S.guest[i].tipo, S.guest[i].id);
	ui_finestra_apri(k, S.guest[i].nome);
}

/* "Computer e server": una colonna che scorre; prima i computer con deckd, poi il server con macchine e container */
static lv_obj_t *cs_col, *cs_pc_t, *sv_testa, *pc_griglia;
static void crea_server(lv_obj_t *p)
{
	cs_col = base(p);
	lv_obj_set_size(cs_col, PAG_W, PAG_H);
	lv_obj_set_flex_flow(cs_col, LV_FLEX_FLOW_COLUMN);
	lv_obj_set_style_pad_row(cs_col, 14, 0);
	scorrevole(cs_col);
	p = cs_col;
	cs_pc_t = etichetta(p, &f_s20, C_TXT2, "Computer");
	pc_griglia = base(p);
	lv_obj_set_size(pc_griglia, PAG_W, LV_SIZE_CONTENT);
	lv_obj_set_flex_flow(pc_griglia, LV_FLEX_FLOW_ROW_WRAP);
	lv_obj_set_style_pad_row(pc_griglia, 14, 0);
	lv_obj_set_style_pad_column(pc_griglia, 14, 0);
	lv_obj_t *c = sv_testa = scheda(p, PAG_W, 112);
	lv_obj_t *ic = etichetta(c, &i_40, C_OK, ICO_DNS);
	lv_obj_set_pos(ic, -2, 0);
	sv_nome = etichetta(c, &f_s26, C_TXT, "");
	lv_obj_set_pos(sv_nome, 56, -2);
	sv_stato = pillola(c, C_OK, "online");
	lv_obj_align_to(sv_stato, sv_nome, LV_ALIGN_OUT_RIGHT_MID, 12, 0);
	sv_info = riga1(c, &f_r16, C_TXT2, 420);
	lv_obj_set_pos(sv_info, 56, 34);
	lv_obj_t *l = etichetta(c, &f_r14, C_TXT3, "CPU");
	lv_obj_set_pos(l, 500, 4);
	sv_cpu = barra(c, 270, 8, C_OK);
	lv_obj_set_pos(sv_cpu, 540, 9);
	sv_cpu_l = etichetta(c, &f_s16, C_TXT, "");
	lv_obj_align(sv_cpu_l, LV_ALIGN_TOP_RIGHT, 0, 0);
	l = etichetta(c, &f_r14, C_TXT3, "RAM");
	lv_obj_set_pos(l, 500, 40);
	sv_ram = barra(c, 270, 8, 0x38BDF8);
	lv_obj_set_pos(sv_ram, 540, 45);
	sv_ram_l = etichetta(c, &f_s16, C_TXT, "");
	lv_obj_align(sv_ram_l, LV_ALIGN_TOP_RIGHT, 0, 36);

	sv_griglia = base(p);
	lv_obj_set_size(sv_griglia, PAG_W, LV_SIZE_CONTENT);
	lv_obj_set_flex_flow(sv_griglia, LV_FLEX_FLOW_ROW_WRAP);
	lv_obj_set_style_pad_row(sv_griglia, 14, 0);
	lv_obj_set_style_pad_column(sv_griglia, 14, 0);
}

static void riempi_server(void)
{
	lv_obj_clean(sv_griglia);
	if (!S.srv_ok) {
		char t[80];
		snprintf(t, sizeof t, T("%s non raggiungibile"), nome_srv());
		vuoto(sv_griglia, ICO_CLOUD_OFF, C_KO, t, "Riprovo da solo ogni 10 secondi, in LAN o via Tailscale.");
		return;
	}
	for (int i = 0; i < S.n_guest; i++) {
		guest_t *g = &S.guest[i];
		int on = !strcmp(g->stato, "running");
		lv_obj_t *t = scheda(sv_griglia, 443, on ? 150 : 84);
		lv_obj_set_style_pad_all(t, 16, 0);
		lv_obj_add_flag(t, LV_OBJ_FLAG_CLICKABLE);
		lv_obj_add_event_cb(t, su_guest, LV_EVENT_CLICKED, (void *)(intptr_t)i);
		const lv_image_dsc_t *d0 = deck_immagine(g->marchio);
		lv_obj_t *ic;
		if (d0) { ic = lv_image_create(t); lv_image_set_src(ic, d0); if (!on) lv_obj_set_style_image_opa(ic, 90, 0); }
		else ic = etichetta(t, &i_28, on ? C_OK : C_TXT3, !strcmp(g->tipo, "qemu") ? ICO_DESKTOP_WINDOWS : ICO_DEPLOYED_CODE);
		lv_obj_set_pos(ic, -2, -2);
		lv_obj_t *n = riga1(t, &f_s20, on ? C_TXT : C_TXT2, 230);
		lv_label_set_text(n, g->nome);
		lv_obj_set_pos(n, 38, 0);
		char s[96], up[24];
		durata(up, sizeof up, g->uptime);
		if (on) snprintf(s, sizeof s, T("%s %s · %s · da %s"), !strcmp(g->tipo, "qemu") ? "VM" : "CT", g->id, g->ip[0] ? g->ip : T("senza IP"), up);
		else snprintf(s, sizeof s, T("%s %s · spenta%s%s"), !strcmp(g->tipo, "qemu") ? "VM" : "CT", g->id, g->tag[0] ? " · " : "", g->tag);
		if (g->gpu[0]) { size_t l = strlen(s); snprintf(s + l, sizeof s - l, " · %s", g->gpu); }   /* la GPU passata */
		lv_obj_t *s3 = riga1(t, &f_r14, C_TXT3, 400);
		lv_label_set_text(s3, s);
		lv_obj_set_pos(s3, 38, 26);
		lv_obj_t *lg = base(t);
		lv_obj_set_size(lg, 130, 28);
		lv_obj_align(lg, LV_ALIGN_TOP_RIGHT, 0, -4);
		lv_obj_set_flex_flow(lg, LV_FLEX_FLOW_ROW);
		lv_obj_set_flex_align(lg, LV_FLEX_ALIGN_END, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
		lv_obj_set_style_pad_column(lg, 6, 0);
		loghi(lg, g, 28);
		if (!on) continue;
		lv_obj_t *m = base(t);
		lv_obj_set_size(m, 411, 48);
		lv_obj_set_pos(m, 0, 62);
		char v[32];
		int cpu = g->cpu / 10;
		if (g->cpu > 0 && cpu == 0) snprintf(v, sizeof v, "<1%%"); else snprintf(v, sizeof v, "%d%%", cpu);
		misura(m, 0, "CPU", v, cpu, C_OK);
		snprintf(v, sizeof v, g->mem >= 1024 ? "%.1f GB" : "%.0f MB", g->mem >= 1024 ? g->mem / 1024.0 : (double)g->mem);
		misura(m, 140, "Memoria", v, g->maxmem ? g->mem * 100 / g->maxmem : -1, 0x38BDF8);
		if (g->disco >= 0) { snprintf(v, sizeof v, "%d%%", g->disco); misura(m, 280, "Disco", v, g->disco, 0xA78BFA); }
		else misura(m, 280, "Core", (snprintf(v, sizeof v, "%d", g->ncpu), v), -1, 0);
	}
}

/* ------------------------------------------------------------ i computer con deckd (in "Computer e server") */

static void su_pc(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	if (i < 0 || i >= S.n_pc) return;
	char k[40];
	snprintf(k, sizeof k, "pc:%s", S.pc[i].id);
	ui_finestra_apri(k, S.pc[i].nome);
}

static void riempi_pc(void)
{
	lv_obj_clean(pc_griglia);
	for (int i = 0; i < S.n_pc; i++) {
		pc_t *p = &S.pc[i];
		lv_obj_t *t = scheda(pc_griglia, 443, p->vivo ? 176 : 92);
		const lv_image_dsc_t *d0 = deck_immagine(p->logo);
		lv_obj_t *l;
		if (d0) { l = lv_image_create(t); lv_image_set_src(l, d0); if (!p->vivo) lv_obj_set_style_image_opa(l, 90, 0); }
		else l = etichetta(t, &i_40, p->vivo ? C_OK : C_TXT3, ICO_COMPUTER);
		lv_obj_set_pos(l, -2, -2);
		l = riga1(t, &f_s26, p->vivo ? C_TXT : C_TXT2, 330);
		lv_label_set_text(l, p->nome);
		lv_obj_set_pos(l, 56, -6);
		char s[96], d[24];
		durata(d, sizeof d, p->uptime);
		if (p->vivo) snprintf(s, sizeof s, T("%s · da %s"), p->so, d);
		else snprintf(s, sizeof s, T(p->ultimo[0] ? "Spento · visto %s" : "Spento"), T(p->ultimo));
		l = riga1(t, &f_r16, C_TXT2, 340);
		lv_label_set_text(l, s);
		lv_obj_set_pos(l, 56, 26);
		if (!p->vivo) continue;
		lv_obj_add_flag(t, LV_OBJ_FLAG_CLICKABLE);
		lv_obj_add_event_cb(t, su_pc, LV_EVENT_CLICKED, (void *)(intptr_t)i);
		lv_obj_t *m = base(t);
		lv_obj_set_size(m, 403, 48);
		lv_obj_set_pos(m, 0, 86);
		snprintf(s, sizeof s, "%d%%", p->cpu);
		misura(m, 0, "CPU", s, p->cpu, C_OK);
		snprintf(s, sizeof s, "%.1f GB", p->mem / 1024.0);
		misura(m, 140, "Memoria", s, p->maxmem ? p->mem * 100 / p->maxmem : -1, 0x38BDF8);
		if (p->batt >= 0) { snprintf(s, sizeof s, "%d%%", p->batt); misura(m, 280, "Batteria", s, p->batt, p->batt < 15 ? C_KO : C_OK); }
		else if (p->temp >= 0) { snprintf(s, sizeof s, "%d °C", p->temp); misura(m, 280, "Temperatura", s, p->temp, C_AMBRA); }
		else { snprintf(s, sizeof s, "%d%%", p->disco); misura(m, 280, "Disco", s, p->disco, 0xA78BFA); }
	}
}

/* ------------------------------------------------------------ pagina App */
static lv_obj_t *ap_griglia;

/* chiusa: si apre. Aperta, o tenendo premuto: finestra con menu e funzioni */
static void tocca_app(int i, int lungo)
{
	if (i < 0 || i >= S.n_app) return;
	app_t *a = &S.app[i];
	if (!strncmp(a->id, "web:", 4)) { ui_app_apri(a->id); return; }     /* app web: la pagina del PC qui */
	if (!a->attiva && !lungo) { deck_comando("app_avvia", a->id, "1"); return; }
	char k[80];
	snprintf(k, sizeof k, "app:%s", a->id);
	ui_finestra_apri(k, a->nome);
}
static void riempi_app(void);
static void dopo_riempimento(lv_obj_t *o);
static void su_app(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	if (ap_modifica) { if (lv_event_get_code(e) != LV_EVENT_LONG_PRESSED && i < S.n_app) deck_comando("app_togli", S.app[i].id, "1"); return; }
	tocca_app(i, lv_event_get_code(e) == LV_EVENT_LONG_PRESSED);
}
static void su_ap_mod(lv_event_t *e)
{
	(void)e;
	ap_modifica = !ap_modifica;
	testo(lv_obj_get_child(ap_mod_btn, 0), ap_modifica ? "Fatto" : "Modifica");
	riempi_app();
	dopo_riempimento(ap_griglia);
}
static void su_ap_piu(lv_event_t *e) { (void)e; ui_finestra_apri("app_aggiungi:", "Aggiungi un'app"); }

static void crea_app(lv_obj_t *p)
{
	ap_griglia = base(p);
	lv_obj_set_size(ap_griglia, PAG_W, PAG_H);
	lv_obj_set_flex_flow(ap_griglia, LV_FLEX_FLOW_ROW_WRAP);
	lv_obj_set_style_pad_row(ap_griglia, 14, 0);
	lv_obj_set_style_pad_column(ap_griglia, 14, 0);
	scorrevole(ap_griglia);
}

static void tessera_app(int i)
{
	app_t *a = &S.app[i];
	lv_obj_t *t = scheda(ap_griglia, 214, 156);
	lv_obj_set_style_pad_all(t, 18, 0);
	lv_obj_add_flag(t, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_add_event_cb(t, su_app, LV_EVENT_SHORT_CLICKED, (void *)(intptr_t)i);
	lv_obj_add_event_cb(t, su_app, LV_EVENT_LONG_PRESSED, (void *)(intptr_t)i);
	if (a->attiva == 2 && !ap_modifica) { lv_obj_set_style_border_color(t, C(acc), 0); lv_obj_set_style_border_width(t, 2, 0); lv_obj_set_style_border_opa(t, LV_OPA_COVER, 0); }
	const lv_image_dsc_t *d = deck_immagine(a->logo);
	if (d) { lv_obj_t *im = lv_image_create(t); img_lato(im, d, 56); lv_obj_set_pos(im, 0, 0); }
	else etichetta(t, &i_40, C_TXT2, ICO_APPS);
	if (ap_modifica) {                  /* si toglie toccandola */
		lv_obj_t *x = tondo(t, 36, &i_22, ICO_REMOVE, NULL);
		lv_obj_set_style_bg_color(x, C(C_KO), 0);
		lv_obj_set_style_bg_opa(x, 200, 0);
		lv_obj_align(x, LV_ALIGN_TOP_RIGHT, 6, -6);
	} else if (a->attiva) {
		lv_obj_t *pt = base(t);
		lv_obj_set_size(pt, 12, 12);
		lv_obj_set_style_radius(pt, 6, 0);
		lv_obj_set_style_bg_color(pt, C(C_OK), 0);
		lv_obj_set_style_bg_opa(pt, LV_OPA_COVER, 0);
		lv_obj_align(pt, LV_ALIGN_TOP_RIGHT, 0, 4);
	}
	lv_obj_t *n = riga1(t, &f_s16, C_TXT, 178);
	lv_label_set_text(n, a->nome);
	lv_obj_align(n, LV_ALIGN_BOTTOM_LEFT, 0, -20);
	lv_obj_t *st = etichetta(t, &f_r14, a->attiva ? C_OK : C_TXT3, a->attiva == 2 ? "In primo piano" : a->attiva ? "Aperta" : "");
	lv_obj_align(st, LV_ALIGN_BOTTOM_LEFT, 0, 0);
}

/* in alto quelle aperte (anche se non sono nell'elenco), sotto l'elenco scelto dal box */
static void riempi_app(void)
{
	lv_obj_clean(ap_griglia);
	int aperte = 0;
	for (int i = 0; i < S.n_app; i++) aperte += S.app[i].attiva > 0;
	if (aperte && !ap_modifica) {
		lv_obj_t *l = etichetta(ap_griglia, &f_s20, C_TXT2, "In esecuzione");
		lv_obj_set_width(l, PAG_W);
		for (int i = 0; i < S.n_app; i++) if (S.app[i].attiva) tessera_app(i);
	}
	lv_obj_t *l = etichetta(ap_griglia, &f_s20, C_TXT2, "Le tue app");
	lv_obj_set_width(l, PAG_W);
	for (int i = 0; i < S.n_app; i++) if (S.app[i].fissa) tessera_app(i);
	if (ap_modifica) {                   /* aggiungi: l'elenco delle app installate sul PC */
		lv_obj_t *t = scheda(ap_griglia, 214, 156);
		lv_obj_add_flag(t, LV_OBJ_FLAG_CLICKABLE);
		lv_obj_add_event_cb(t, su_ap_piu, LV_EVENT_CLICKED, NULL);
		lv_obj_center(etichetta(t, &i_40, C_TXT2, ICO_ADD));
	}
}

/* ------------------------------------------------------------ pagina Schermi */
static lv_obj_t *sc_box, *sc_box_l, *sc_mon, *sc_mon_l, *sc_mon_sub, *sc_mon_c, *sc_lista;
static lv_obj_t *sc_m_sl[5], *sc_m_l[5];        /* con piu' monitor: "tutti" e uno per monitor */

static void su_lum_m(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);      /* 0: tutti; poi i monitor */
	int v = (int)lv_slider_get_value(lv_event_get_target(e));
	lv_label_set_text_fmt(sc_m_l[i], "%d%%", v);
	if (lv_event_get_code(e) != LV_EVENT_RELEASED) return;
	char t[8];
	snprintf(t, sizeof t, "%d", v);
	deck_comando("lum_monitor", i ? S.mon[i - 1].id : "", t);
}

static void riempi_monitor(void)
{
	lv_obj_clean(sc_lista);
	for (int i = 0; i <= S.n_mon; i++) {
		lv_obj_t *c = scheda(sc_lista, 442, 104);
		lv_obj_set_style_pad_hor(c, 22, 0);
		lv_obj_set_style_pad_ver(c, 16, 0);
		lv_obj_t *l = etichetta(c, i ? &i_28 : &i_28, i ? C_TXT2 : acc, i ? ICO_MONITOR : ICO_BRIGHTNESS_6);
		lv_obj_set_pos(l, -2, -2);
		l = riga1(c, &f_s20, C_TXT, 280);
		lv_label_set_text(l, i ? S.mon[i - 1].nome : T("Tutti i monitor"));
		lv_obj_set_pos(l, 40, 0);
		sc_m_l[i] = etichetta(c, &f_s20, C_TXT, "");
		lv_obj_align(sc_m_l[i], LV_ALIGN_TOP_RIGHT, 0, 0);
		sc_m_sl[i] = lv_slider_create(c);
		lv_obj_set_size(sc_m_sl[i], 392, 14);
		lv_obj_align(sc_m_sl[i], LV_ALIGN_BOTTOM_LEFT, 2, -4);
		lv_slider_set_range(sc_m_sl[i], 5, 100);
		stile_cursore(sc_m_sl[i]);
		lv_obj_set_ext_click_area(sc_m_sl[i], 16);
		lv_obj_add_event_cb(sc_m_sl[i], su_lum_m, LV_EVENT_VALUE_CHANGED, (void *)(intptr_t)i);
		lv_obj_add_event_cb(sc_m_sl[i], su_lum_m, LV_EVENT_RELEASED, (void *)(intptr_t)i);
	}
	premibili(sc_lista);
}

static void su_lum(lv_event_t *e)
{
	lv_obj_t *s = lv_event_get_target(e);
	int box = (s == sc_box);
	int v = (int)lv_slider_get_value(s);
	lv_label_set_text_fmt(box ? sc_box_l : sc_mon_l, "%d%%", v);
	if (lv_event_get_code(e) == LV_EVENT_RELEASED || box) {
		char t[8];
		snprintf(t, sizeof t, "%d", v);
		deck_comando(box ? "lum_box" : "lum_monitor", "", t);
	}
}

static void su_spegni(lv_event_t *e) { (void)e; deck_comando("schermo_spento", "", "1"); }

static lv_obj_t *scheda_lum(lv_obj_t *p, int x, const char *ico, const char *tit, lv_obj_t **sub, lv_obj_t **sl, lv_obj_t **lb)
{
	lv_obj_t *c = scheda(p, 442, 300);
	lv_obj_set_pos(c, x, 0);
	lv_obj_set_style_pad_all(c, 26, 0);
	lv_obj_t *i = etichetta(c, &i_40, C_TXT, ico);
	accenta(i, 1, 0);
	lv_obj_set_pos(i, -2, -2);
	lv_obj_t *t = etichetta(c, &f_s20, C_TXT, tit);
	lv_obj_set_pos(t, 0, 56);
	*sub = riga1(c, &f_r16, C_TXT2, 380);
	lv_obj_set_pos(*sub, 0, 84);
	*lb = etichetta(c, &f_b72, C_TXT, "–");
	lv_obj_align(*lb, LV_ALIGN_TOP_RIGHT, 0, -14);
	*sl = lv_slider_create(c);
	lv_obj_set_size(*sl, 390, 22);
	lv_obj_align(*sl, LV_ALIGN_BOTTOM_LEFT, 0, -8);
	lv_slider_set_range(*sl, 5, 100);
	stile_cursore(*sl);
	lv_obj_set_ext_click_area(*sl, 16);
	lv_obj_add_event_cb(*sl, su_lum, LV_EVENT_VALUE_CHANGED, NULL);
	lv_obj_add_event_cb(*sl, su_lum, LV_EVENT_RELEASED, NULL);
	return c;
}

static void crea_schermi(lv_obj_t *p)
{
	lv_obj_t *sub_box;
	scheda_lum(p, 0, ICO_BRIGHTNESS_6, "Questo schermo", &sub_box, &sc_box, &sc_box_l);
	lv_label_set_text(sub_box, "");
	sc_mon_c = scheda_lum(p, 458, ICO_MONITOR, "Monitor", &sc_mon_sub, &sc_mon, &sc_mon_l);
	sc_lista = base(p);                     /* piu' monitor: una scheda per uno, che scorrono, con "tutti" in cima */
	lv_obj_set_size(sc_lista, 442, 300);
	lv_obj_set_pos(sc_lista, 458, 0);
	lv_obj_set_flex_flow(sc_lista, LV_FLEX_FLOW_COLUMN);
	lv_obj_set_style_pad_row(sc_lista, 12, 0);
	scorrevole(sc_lista);
	lv_obj_add_flag(sc_lista, LV_OBJ_FLAG_HIDDEN);
	lv_obj_t *c = scheda(p, PAG_W, 176);
	lv_obj_set_pos(c, 0, 332);
	lv_obj_set_style_pad_all(c, 26, 0);
	lv_obj_t *i = etichetta(c, &i_40, C_TXT2, ICO_DARK_MODE);
	lv_obj_set_pos(i, -2, -2);
	lv_obj_t *t = etichetta(c, &f_s20, C_TXT, "Spegni lo schermo del deck");
	lv_obj_set_pos(t, 0, 56);
	lv_obj_t *s = etichetta(c, &f_r16, C_TXT2, "Si riaccende al primo tocco.");
	lv_obj_set_pos(s, 0, 84);
	lv_obj_t *b = pulsante(c, 200, 56, 0xFFFFFF, 30, C_TXT, "Spegni ora");
	lv_obj_align(b, LV_ALIGN_RIGHT_MID, 0, 0);
	lv_obj_add_event_cb(b, su_spegni, LV_EVENT_CLICKED, NULL);
}

/* ------------------------------------------------------------ pagina Opzioni */
static lv_obj_t *op_rete[3], *op_spegn[4], *op_rete_l, *op_coll, *op_info;
static const char *RETE_ID[3] = { "auto", "lan", "tailscale" };
static const char *RETE_TXT[3] = { "Automatica", "LAN", "Tailscale" };
static const int SPEGN_S[4] = { 30, 60, 300, 0 };
static const char *SPEGN_TXT[4] = { "30 s", "1 min", "5 min", "Mai" };
static lv_obj_t *op_lingua[2];
static const char *LINGUA_ID[2] = { "it", "en" };
static const char *LINGUA_TXT[2] = { "Italiano", "English" };

/* la salva deckd; quando torna nell'istantanea il deck riparte nella lingua nuova */
static void su_lingua(lv_event_t *e) { deck_comando("lingua", "", LINGUA_ID[(int)(intptr_t)lv_event_get_user_data(e)]); }

static void su_rete(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	snprintf(S.modo_rete, sizeof S.modo_rete, "%s", RETE_ID[i]);
	deck_comando("modo_rete", "", RETE_ID[i]);
	ui_aggiorna(&S);
}

static void su_spegnimento(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	char v[8];
	snprintf(v, sizeof v, "%d", SPEGN_S[i]);
	S.spegnimento_s = SPEGN_S[i];
	deck_comando("spegnimento", "", v);
	ui_aggiorna(&S);
}

static void su_riavvia(lv_event_t *e)
{
	(void)e;
	conferma("Riavviare il deck?", "Il box si riavvia e il PC lo ricarica da solo in qualche minuto.", "riavvia_box", "", "1", C_AMBRA, "Riavvia");
}

static lv_obj_t *segmenti(lv_obj_t *p, int n, const char **txt, lv_obj_t **out, lv_event_cb_t cb, int w)
{
	lv_obj_t *r = base(p);
	lv_obj_set_size(r, w, 48);
	lv_obj_set_style_radius(r, 24, 0);
	lv_obj_set_style_bg_color(r, C(0xFFFFFF), 0);
	lv_obj_set_style_bg_opa(r, 16, 0);
	lv_obj_set_style_pad_all(r, 4, 0);
	lv_obj_set_flex_flow(r, LV_FLEX_FLOW_ROW);
	lv_obj_set_style_pad_column(r, 4, 0);
	for (int i = 0; i < n; i++) {
		lv_obj_t *b = base(r);
		lv_obj_set_size(b, (w - 8 - 4 * (n - 1)) / n, 40);
		lv_obj_set_style_radius(b, 20, 0);
		lv_obj_add_flag(b, LV_OBJ_FLAG_CLICKABLE);
		lv_obj_add_event_cb(b, cb, LV_EVENT_CLICKED, (void *)(intptr_t)i);
		lv_obj_t *l = etichetta(b, &f_s16, C_TXT2, txt[i]);
		lv_obj_center(l);
		out[i] = b;
	}
	return r;
}

static void segna(lv_obj_t **b, int n, int sel)
{
	for (int i = 0; i < n; i++) {
		if ((lv_obj_get_style_bg_opa(b[i], 0) == LV_OPA_COVER) == (i == sel)) continue;   /* già così: niente ridisegno */
		lv_obj_t *l = lv_obj_get_child(b[i], 0);
		if (i == sel) { lv_obj_add_style(b[i], &st_acc_bg, 0); lv_obj_set_style_bg_opa(b[i], LV_OPA_COVER, 0); lv_obj_set_style_text_color(l, C(0x0B1020), 0); }
		else { lv_obj_remove_style(b[i], &st_acc_bg, 0); lv_obj_set_style_bg_opa(b[i], LV_OPA_TRANSP, 0); lv_obj_set_style_text_color(l, C(C_TXT2), 0); }
	}
}

static lv_obj_t *voce(lv_obj_t *p, int y, int h, const char *ico, const char *tit, lv_obj_t **sub)
{
	lv_obj_t *c = scheda(p, PAG_W, h);
	lv_obj_set_pos(c, 0, y);
	lv_obj_set_style_pad_all(c, 18, 0);
	lv_obj_t *i = etichetta(c, &i_28, C_TXT2, ico);
	lv_obj_set_pos(i, 0, 2);
	lv_obj_t *t = etichetta(c, &f_s20, C_TXT, tit);
	lv_obj_set_pos(t, 44, 0);
	*sub = riga1(c, &f_r14, C_TXT3, 380);
	lv_obj_set_pos(*sub, 44, 28);
	return c;
}

/* Opzioni: sezioni una sotto l'altra, la pagina scorre. Ogni cosa che altrove si fa con un gesto qui ha il suo posto. */
static lv_obj_t *op_pausa[4], *op_pag[N_PAGINE], *op_sfondo[2], *op_orologio[2];
static const char *OROLOGIO_ID[2] = { "centro", "basso" };
static const char *OROLOGIO_TXT[2] = { "Al centro", "In basso" };
static void su_orologio(lv_event_t *e) { deck_comando("orologio", "", OROLOGIO_ID[(int)(intptr_t)lv_event_get_user_data(e)]); }
static const char *SFONDO_TXT[2] = { "Acceso", "Spento" };
/* Casa e Audio: lo sfondo della copertina (o quello scelto, a riposo); le altre pagine e senza collegamento: quello scelto.
 * Le sue immagini restano nel box anche quando si scollega */
static void sfondo_pagina(void)
{
	static char fisso[24];
	if (S.collegato) snprintf(fisso, sizeof fisso, "%s", S.sfondo_fisso);
	imposta_sfondo(pagina_musica() || !fisso[0] ? (S.collegato ? S.sfondo : "") : fisso);
}

static const char *VETRO_ID[3] = { "ovunque", "dock", "no" };
static const char *VETRO_TXT[3] = { "Ovunque", "Solo dock", "Spento" };
static lv_obj_t *op_vetro[3];
static void su_vetro(lv_event_t *e) { deck_comando("vetro_modo", "", VETRO_ID[(int)(intptr_t)lv_event_get_user_data(e)]); }

static void su_sfondo(lv_event_t *e) { deck_comando("sfondo_si", "", lv_event_get_user_data(e) ? "0" : "1"); }
static const int PAUSA_S[4] = { 60, 300, 900, 0 };
static const int AIRPLAY_S[4] = { 300, 900, 1800, 0 };
static const char *AIRPLAY_TXT[4] = { "5 min", "15 min", "30 min", "Mai" };
static lv_obj_t *op_airplay[4];
static void su_airplay(lv_event_t *e)
{
	char v[8];
	snprintf(v, sizeof v, "%d", AIRPLAY_S[(int)(intptr_t)lv_event_get_user_data(e)]);
	deck_comando("airplay_s", "", v);
}
static const char *PAUSA_TXT[4] = { "1 min", "5 min", "15 min", "Mai" };
static lv_obj_t *op_col, *op_disp[3], *op_wifi, *op_riq[8], *op_riq_l[8], *op_usc, *op_usc_rig;
static char op_usc_firma[512], op_usc_id[96];
static const char *DISP_ID[3] = { "riga", "2x3", "2x4" };
static const char *DISP_TXT[3] = { "Riga", "2×3", "2×4" };
static void riq_scegli(int i);                                /* pag_riquadri.c */
static const char *riq_nome(int i, int pc);

static void su_pausa(lv_event_t *e)
{
	char v[8];
	snprintf(v, sizeof v, "%d", PAUSA_S[(int)(intptr_t)lv_event_get_user_data(e)]);
	deck_comando("pausa_s", "", v);
}

static void su_op_pag(lv_event_t *e)
{
	int p = (int)(intptr_t)lv_event_get_user_data(e);
	deck_comando("dock", CHIAVE_PAG[p], nascosta(p) ? "1" : "0");
}

static void su_disp(lv_event_t *e) { deck_comando("casa_disp", "", DISP_ID[(int)(intptr_t)lv_event_get_user_data(e)]); }
static void su_apri_wifi(lv_event_t *e) { (void)e; ui_wifi_apri(); }
static void su_op_riq(lv_event_t *e) { if (S.collegato) riq_scegli((int)(intptr_t)lv_event_get_user_data(e)); }

static int nome_uscita(const char *t)
{
	size_t n = strlen(t);
	if (n > 40 || strpbrk(t, "\t\n|")) { ui_avviso("Al massimo 40 caratteri"); return 0; }
	deck_comando("nome_uscita", op_usc_id, t);    /* vuoto: torna il nome del sistema */
	return 1;
}

static void su_rinomina(lv_event_t *e)
{
	int i = (int)(intptr_t)lv_event_get_user_data(e);
	if (i >= S.n_uscite) return;
	snprintf(op_usc_id, sizeof op_usc_id, "%s", S.uscite[i].id);
	tastiera(T("Nome dell'uscita"), S.uscite[i].nome, 0, nome_uscita);
}

static lv_obj_t *op_sezione(lv_obj_t *col, const char *t)
{
	lv_obj_t *l = etichetta(col, &f_s16, C_TXT, t);     /* bianco: sopra allo sfondo il grigio spariva */
	lv_obj_set_style_pad_top(l, 10, 0);
	lv_obj_set_style_pad_left(l, 4, 0);
	return l;
}

/* una scheda: icona, titolo, riga sotto; il controllo va a destra */
static lv_obj_t *op_voce(lv_obj_t *col, int h, const char *ico, const char *tit, lv_obj_t **sub)
{
	lv_obj_t *c = scheda(col, PAG_W - 8, h);
	lv_obj_set_style_pad_all(c, 18, 0);
	lv_obj_t *i = etichetta(c, &i_28, C_TXT2, ico);
	lv_obj_set_pos(i, 0, 2);
	lv_obj_t *t = etichetta(c, &f_s20, C_TXT, tit);
	lv_obj_set_pos(t, 44, 0);
	*sub = riga1(c, &f_r14, C_TXT2, 400);
	lv_obj_set_pos(*sub, 44, 28);
	return c;
}

static void crea_opzioni(lv_obj_t *p)
{
	lv_obj_t *col = op_col = base(p), *c, *s, *sub;
	lv_obj_set_size(col, PAG_W, PAG_H);
	lv_obj_set_flex_flow(col, LV_FLEX_FLOW_COLUMN);
	lv_obj_set_style_pad_row(col, 10, 0);
	lv_obj_set_style_pad_bottom(col, 24, 0);
	scorrevole(col);
	lv_obj_set_scroll_dir(col, LV_DIR_VER);

	op_sezione(col, "Casa");
	c = op_voce(col, 92, ICO_APPS, "Disposizione dei riquadri", &sub);
	lv_label_set_text(sub, "In riga sotto al player, o in griglia a destra");
	s = segmenti(c, 3, DISP_TXT, op_disp, su_disp, 330);
	lv_obj_align(s, LV_ALIGN_RIGHT_MID, 0, 0);
	c = op_voce(col, 150, ICO_TUNE, "Riquadri", &sub);
	lv_label_set_text(sub, "I riquadri della prima pagina");
	lv_obj_set_width(sub, PAG_W - 90);
	lv_obj_t *r = base(c);
	lv_obj_set_size(r, PAG_W - 44, 56);
	lv_obj_set_pos(r, 0, 62);
	lv_obj_set_flex_flow(r, LV_FLEX_FLOW_ROW);
	lv_obj_set_style_pad_column(r, 8, 0);
	for (int i = 0; i < 8; i++) {          /* fino a 8 (2x4): stanno in una riga */
		lv_obj_t *b = op_riq[i] = pulsante(r, (PAG_W - 44 - 7 * 8) / 8, 52, 0xFFFFFF, 20, C_TXT, "");
		op_riq_l[i] = lv_obj_get_child(b, 0);
		lv_obj_set_width(op_riq_l[i], (PAG_W - 44 - 7 * 8) / 8 - 12);
		lv_label_set_long_mode(op_riq_l[i], LV_LABEL_LONG_DOT);
		lv_obj_set_style_text_align(op_riq_l[i], LV_TEXT_ALIGN_CENTER, 0);
		lv_obj_set_style_text_font(op_riq_l[i], &f_s16, 0);
		lv_obj_add_event_cb(b, su_op_riq, LV_EVENT_CLICKED, (void *)(intptr_t)i);
	}

	c = op_voce(col, 92, ICO_SCHEDULE, "Orologio a riposo", &sub);
	lv_label_set_text(sub, "Con i riquadri in griglia, quando non suona niente");
	s = segmenti(c, 2, OROLOGIO_TXT, op_orologio, su_orologio, 280);
	lv_obj_align(s, LV_ALIGN_RIGHT_MID, 0, 0);
	c = op_voce(col, 92, ICO_SCHEDULE, "Torna all'orologio", &sub);
	lv_label_set_text(sub, "Quando la musica è in pausa o ferma da");
	s = segmenti(c, 4, PAUSA_TXT, op_pausa, su_pausa, 420);
	lv_obj_align(s, LV_ALIGN_RIGHT_MID, 0, 0);
	c = op_voce(col, 150, ICO_MENU, "Pagine nella dock", &sub);
	lv_label_set_text(sub, "Tocca per toglierle o rimetterle; Casa e Opzioni restano sempre");
	lv_obj_set_width(sub, PAG_W - 90);
	r = base(c);
	lv_obj_set_size(r, PAG_W - 44, 56);
	lv_obj_set_pos(r, 0, 62);
	lv_obj_set_flex_flow(r, LV_FLEX_FLOW_ROW);
	lv_obj_set_style_pad_column(r, 8, 0);
	for (int i = 0; i < N_PAGINE; i++) {
		if (!CHIAVE_PAG[i][0] || i == P_AUDIO) continue;
		lv_obj_t *b = op_pag[i] = pulsante(r, 112, 52, 0xFFFFFF, 20, C_TXT, NOMI[i]);
		lv_obj_set_style_text_font(lv_obj_get_child(b, 0), &f_s16, 0);
		lv_obj_add_event_cb(b, su_op_pag, LV_EVENT_CLICKED, (void *)(intptr_t)i);
	}

	op_sezione(col, "Rete");
	c = op_voce(col, 92, ICO_WIFI, "Wi-Fi", &op_wifi);
	lv_obj_t *b = pulsante(c, 150, 48, 0xFFFFFF, 30, C_TXT, "Reti");
	lv_obj_align(b, LV_ALIGN_RIGHT_MID, 0, 0);
	lv_obj_add_event_cb(b, su_apri_wifi, LV_EVENT_CLICKED, NULL);
	c = op_voce(col, 92, ICO_LAN, "Collegamento", &op_coll);
	lv_obj_set_width(op_coll, PAG_W - 90);
	c = op_voce(col, 92, ICO_ROUTER, "Percorso verso il server", &op_rete_l);
	s = segmenti(c, 3, RETE_TXT, op_rete, su_rete, 420);
	lv_obj_align(s, LV_ALIGN_RIGHT_MID, 0, 0);

	op_sezione(col, "Audio");
	c = op_voce(col, 92, ICO_AIRPLAY, "Libera AirPlay", &sub);
	lv_label_set_text(sub, "Stacca l'iPhone dal ricevitore se non suona da");
	s = segmenti(c, 4, AIRPLAY_TXT, op_airplay, su_airplay, 420);
	lv_obj_align(s, LV_ALIGN_RIGHT_MID, 0, 0);
	op_usc = op_voce(col, 92, ICO_SPEAKER, "Uscite audio", &sub);
	lv_label_set_text(sub, "Tocca un'uscita per darle un nome");
	op_usc_rig = base(op_usc);
	lv_obj_set_size(op_usc_rig, PAG_W - 44, LV_SIZE_CONTENT);
	lv_obj_set_pos(op_usc_rig, 0, 60);
	lv_obj_set_flex_flow(op_usc_rig, LV_FLEX_FLOW_ROW_WRAP);
	lv_obj_set_style_pad_column(op_usc_rig, 8, 0);
	lv_obj_set_style_pad_row(op_usc_rig, 8, 0);

	op_sezione(col, "Schermo");
	c = op_voce(col, 92, ICO_TIMER, "Spegnimento automatico", &sub);
	lv_label_set_text(sub, "Si riaccende al primo tocco.");
	s = segmenti(c, 4, SPEGN_TXT, op_spegn, su_spegnimento, 420);
	lv_obj_align(s, LV_ALIGN_RIGHT_MID, 0, 0);
	c = op_voce(col, 92, ICO_IMAGE, "Sfondo", &sub);
	lv_label_set_text(sub, "Sotto a tutte le pagine; in Casa quando non suona niente. Si sceglie nell'hub, scheda Box");
	s = segmenti(c, 2, SFONDO_TXT, op_sfondo, su_sfondo, 280);
	lv_obj_align(s, LV_ALIGN_RIGHT_MID, 0, 0);
	c = op_voce(col, 92, ICO_DARK_MODE, "Vetro", &sub);
	lv_label_set_text(sub, "Schede e dock sfocano lo sfondo che hanno sotto");
	s = segmenti(c, 3, VETRO_TXT, op_vetro, su_vetro, 420);
	lv_obj_align(s, LV_ALIGN_RIGHT_MID, 0, 0);
	c = op_voce(col, 92, ICO_TRANSLATE, "Lingua", &sub);
	lv_label_set_text(sub, "");
	s = segmenti(c, 2, LINGUA_TXT, op_lingua, su_lingua, 280);
	lv_obj_align(s, LV_ALIGN_RIGHT_MID, 0, 0);

	op_sezione(col, "Deck");
	c = op_voce(col, 92, ICO_INFO, "Deck", &op_info);
	lv_obj_set_width(op_info, 560);
	b = pulsante(c, 170, 48, C_AMBRA, 40, C_AMBRA, "Riavvia");
	lv_obj_align(b, LV_ALIGN_RIGHT_MID, 0, 0);
	lv_obj_add_event_cb(b, su_riavvia, LV_EVENT_CLICKED, NULL);
}

/* le uscite cambiano di rado: si rifanno solo quando cambia l'elenco */
static void riempi_uscite_opz(void)
{
	char b[512] = "";
	int n = 0;
	for (int i = 0; i < S.n_uscite && i < 8; i++) n += snprintf(b + n, sizeof b - n > 0 ? sizeof b - n : 0, "%s|", S.uscite[i].nome);
	if (!cambiata(op_usc_firma, sizeof op_usc_firma, b)) return;
	lv_obj_clean(op_usc_rig);
	for (int i = 0; i < S.n_uscite && i < 8; i++) {
		lv_obj_t *p = pulsante(op_usc_rig, 200, 48, 0xFFFFFF, 20, C_TXT, "");
		lv_obj_t *l = lv_obj_get_child(p, 0);
		lv_obj_set_width(l, 180);
		lv_label_set_long_mode(l, LV_LABEL_LONG_DOT);
		lv_obj_set_style_text_align(l, LV_TEXT_ALIGN_CENTER, 0);
		lv_obj_set_style_text_font(l, &f_s16, 0);
		testo_crudo(l, S.uscite[i].nome);
		lv_obj_add_event_cb(p, su_rinomina, LV_EVENT_CLICKED, (void *)(intptr_t)i);
	}
	lv_obj_update_layout(op_usc_rig);
	lv_obj_set_height(op_usc, 60 + 18 * 2 + LV_MAX(0, lv_obj_get_height(op_usc_rig)));
	premibili(op_usc);
}

/* ------------------------------------------------------------ struttura */
static void dopo_riempimento(lv_obj_t *o) { premibili(o); }

#include "pag_riquadri.c"

/* emoji: font a immagini in coda ai font giapponesi (genfont.py); le immagini (e<codice>_<altezza>) le manda deckd */
lv_font_t f_emo18, f_emo26;
static const void *emoji_img(const lv_font_t *f, uint32_t u, uint32_t dopo, int32_t *oy, void *ud)
{
	(void)f; (void)dopo;
	char k[24];
	int h = (int)(intptr_t)ud;
	snprintf(k, sizeof k, "e%x_%d", (unsigned)u, h);
	*oy = -h / 7;                          /* appena sotto la linea di base, come le lettere */
	return deck_immagine(k);
}

void ui_crea(void)
{
	{
		lv_font_t *e = lv_imgfont_create(18, emoji_img, (void *)18);
		if (e) f_emo18 = *e;
		e = lv_imgfont_create(26, emoji_img, (void *)26);
		if (e) f_emo26 = *e;
	}
	/* niente opa/transform: sul C906 senza GPU forzano il rendering a layer, lentissimo */
	static const lv_style_prop_t props[] = { LV_STYLE_BG_COLOR, LV_STYLE_BG_OPA, 0 };
	lv_style_transition_dsc_init(&trans, props, lv_anim_path_ease_out, 110, 0, NULL);
	wifi_crea();
	lv_style_init(&st_premuto);
	lv_style_set_bg_color(&st_premuto, C(0x3A4966));
	lv_style_set_bg_opa(&st_premuto, 230);
	lv_style_set_transition(&st_premuto, &trans);
	lv_style_init(&st_carta);
	lv_style_set_bg_color(&st_carta, lv_color_mix(C(acc), C(C_CARD), 20));
	lv_style_set_bg_opa(&st_carta, LV_OPA_COVER);
	lv_style_init(&st_acc_bg);
	lv_style_set_bg_color(&st_acc_bg, C(acc));
	lv_style_init(&st_acc_txt);
	lv_style_set_text_color(&st_acc_txt, C(acc));
	lv_style_init(&st_acc_ind);
	lv_style_set_bg_color(&st_acc_ind, C(acc));
	lv_style_set_bg_opa(&st_acc_ind, LV_OPA_COVER);
	lv_style_init(&st_acc_tinta);
	lv_style_set_bg_color(&st_acc_tinta, C(acc));
	lv_style_set_bg_opa(&st_acc_tinta, 46);

	lv_obj_t *scr = lv_screen_active();
	lv_obj_remove_flag(scr, LV_OBJ_FLAG_SCROLLABLE);
	lv_obj_set_style_bg_color(scr, C(C_BG1), 0);
	lv_obj_set_style_bg_grad_color(scr, C(C_BG2), 0);
	lv_obj_set_style_bg_grad_dir(scr, LV_GRAD_DIR_VER, 0);
	lv_obj_set_style_bg_opa(scr, LV_OPA_COVER, 0);

	/* sfondo dalla copertina: due immagini per la dissolvenza tra un brano e l'altro */
	for (int i = 0; i < 2; i++) {
		sfondo[i] = lv_image_create(scr);
		lv_obj_set_pos(sfondo[i], 0, 0);
		lv_obj_add_flag(sfondo[i], LV_OBJ_FLAG_HIDDEN);
	}

	/* dock: solo icone; in basso ora e rete */
	lv_obj_t *dock = dock_box = base(scr);
	lv_obj_set_size(dock, DOCK_W, DOCK_H);
	lv_obj_set_pos(dock, DOCK_X, DOCK_Y);
	lv_obj_set_style_radius(dock, 26, 0);
	vetro(dock, 1);
	for (int i = 0; i < N_PAGINE; i++) {
		lv_obj_t *b = base(dock);
		lv_obj_set_size(b, 56, 52);
		lv_obj_set_style_radius(b, 18, 0);
		lv_obj_add_flag(b, LV_OBJ_FLAG_CLICKABLE);
		lv_obj_set_ext_click_area(b, 4);
		lv_obj_add_event_cb(b, su_nav, LV_EVENT_CLICKED, (void *)(intptr_t)i);
		nav_btn[i] = b;
		nav_ico[i] = etichetta(b, &i_28, C_TXT3, ICONE[i]);
		lv_obj_center(nav_ico[i]);
	}
	lv_obj_t *sep = base(dock);
	lv_obj_set_size(sep, 36, 1);
	lv_obj_set_style_bg_color(sep, C(0xFFFFFF), 0);
	lv_obj_set_style_bg_opa(sep, 24, 0);
	lv_obj_align(sep, LV_ALIGN_TOP_MID, 0, 72);
	dock_ora = etichetta(dock, &f_s20, C_TXT, "--:--");
	lv_obj_align(dock_ora, LV_ALIGN_TOP_MID, 0, 12);
	dock_rete = etichetta(dock, &i_22, C_TXT3, ICO_LINK_OFF);
	lv_obj_align(dock_rete, LV_ALIGN_TOP_MID, -15, 41);
	lv_obj_set_style_text_color(dock_rete, C(C_TXT2), 0);
	lv_obj_add_flag(dock_rete, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_set_ext_click_area(dock_rete, 14);
	lv_obj_add_event_cb(dock_rete, su_icona_rete, LV_EVENT_CLICKED, NULL);
	/* a sinistra da dove naviga il box, a destra Tailscale: nove punti, accesi quelli della T solo se e' collegato */
	dock_ts = base(dock);
	lv_obj_set_size(dock_ts, 21, 21);
	lv_obj_align(dock_ts, LV_ALIGN_TOP_MID, 15, 42);
	for (int i = 0; i < 9; i++) {
		lv_obj_t *p = base(dock_ts);
		lv_obj_set_size(p, 5, 5);
		lv_obj_set_pos(p, i % 3 * 8, i / 3 * 8);
		lv_obj_set_style_radius(p, 3, 0);
		lv_obj_set_style_bg_color(p, C(C_TXT2), 0);
		lv_obj_set_style_bg_opa(p, i / 3 == 1 || i == 7 ? LV_OPA_COVER : 80, 0);
	}
	disponi_dock();

	/* intestazione: titolo e, se serve, l'avviso del PC spento */
	titolo = etichetta(scr, &f_s26, C_TXT, "");
	lv_obj_set_pos(titolo, PAG_X + 4, 24);
	ap_mod_btn = pulsante(scr, 140, 44, 0xFFFFFF, 30, C_TXT, "Modifica");   /* in alto a destra, solo nella pagina App */
	lv_obj_set_pos(ap_mod_btn, PAG_X + PAG_W - 140, 16);
	lv_obj_set_style_text_font(lv_obj_get_child(ap_mod_btn, 0), &f_s16, 0);
	lv_obj_add_event_cb(ap_mod_btn, su_ap_mod, LV_EVENT_CLICKED, NULL);
	lv_obj_add_flag(ap_mod_btn, LV_OBJ_FLAG_HIDDEN);
	dett_via = tondo(scr, 48, &i_28, ICO_ARROW_BACK, su_dett_via);
	dett_img = lv_image_create(scr);
	lv_obj_set_y(dett_img, 16);
	lv_obj_add_flag(dett_img, LV_OBJ_FLAG_HIDDEN);
	lv_obj_set_pos(dett_via, PAG_X, 14);
	lv_obj_add_flag(dett_via, LV_OBJ_FLAG_HIDDEN);
	avviso = base(scr);
	lv_obj_set_size(avviso, LV_SIZE_CONTENT, 36);
	lv_obj_set_style_pad_hor(avviso, 14, 0);
	lv_obj_set_style_radius(avviso, 18, 0);
	lv_obj_set_style_bg_color(avviso, C(C_AMBRA), 0);
	lv_obj_set_style_bg_opa(avviso, 44, 0);
	lv_obj_set_flex_flow(avviso, LV_FLEX_FLOW_ROW);
	lv_obj_set_flex_align(avviso, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
	lv_obj_set_style_pad_column(avviso, 8, 0);
	etichetta(avviso, &i_22, C_AMBRA, ICO_LINK_OFF);
	avviso_lbl = etichetta(avviso, &f_s16, C_AMBRA, "");
	lv_obj_align(avviso, LV_ALIGN_TOP_RIGHT, -12, 22);

	/* pagine: il contenuto, e per quelle che dipendono dal PC una scheda "PC spento" */
	for (int i = 0; i < N_PAGINE; i++) {
		pag[i] = base(scr);
		lv_obj_set_size(pag[i], PAG_W, PAG_H);
		lv_obj_set_pos(pag[i], PAG_X, PAG_Y);
		lv_obj_add_flag(pag[i], LV_OBJ_FLAG_HIDDEN);
		contenuto[i] = base(pag[i]);
		lv_obj_set_size(contenuto[i], PAG_W, PAG_H);
		if (PIENA[i]) {
			lv_obj_set_size(pag[i], 1024, 600);
			lv_obj_set_pos(pag[i], 0, 0);
			lv_obj_set_size(contenuto[i], 1024, 600);
		}
	}
	lv_obj_move_foreground(dock);
	lv_obj_move_foreground(avviso);
	crea_casa(contenuto[P_CASA]);
	crea_audio(contenuto[P_AUDIO]);
	crea_luci(contenuto[P_LUCI]);
	crea_server(contenuto[P_SERVER]);
	crea_app(contenuto[P_APP]);
	ia_p = contenuto[P_IA];
	crea_schermi(contenuto[P_SCHERMI]);
	crea_opzioni(contenuto[P_OPZIONI]);
	for (int i = 0; i < N_PAGINE; i++) {
		if (!SERVE_PC[i]) continue;
		senza_pc[i] = vuoto(pag[i], ICO_LINK_OFF, C_AMBRA, "", "");
		lv_obj_add_flag(senza_pc[i], LV_OBJ_FLAG_HIDDEN);
	}
	premibili(scr);

	aggiorna_nav();
	ui_minuto();
	entra(pag[pagina], 24, 260);
}

/* messaggio breve in basso, sopra a tutto */
static lv_obj_t *msg;
static void via_msg(lv_timer_t *t) { (void)t; if (msg) lv_obj_delete(msg); msg = NULL; }
void ui_avviso(const char *t)
{
	static lv_timer_t *tm;
	if (tm) lv_timer_delete(tm);
	via_msg(NULL);
	msg = base(lv_layer_top());
	lv_obj_set_size(msg, LV_SIZE_CONTENT, 56);
	lv_obj_set_style_pad_hor(msg, 26, 0);
	lv_obj_set_style_radius(msg, 28, 0);
	lv_obj_set_style_bg_color(msg, C(0x2A3650), 0);
	lv_obj_set_style_bg_opa(msg, LV_OPA_COVER, 0);
	lv_obj_align(msg, LV_ALIGN_BOTTOM_MID, 44, -28);
	lv_obj_center(etichetta(msg, &f_s20, C_TXT, t));
	entra(msg, 40, 180);
	tm = lv_timer_create(via_msg, 3500, NULL);
	lv_timer_set_auto_delete(tm, false);
	lv_timer_set_repeat_count(tm, 1);
}

static void anim_scorri(void *o, int32_t v) { lv_obj_scroll_to_y(o, v, LV_ANIM_OFF); }
void ui_opzioni_in_fondo(void) { ui_mostra_pagina(P_OPZIONI); lv_obj_scroll_to_y(op_col, LV_COORD_MAX, LV_ANIM_OFF); }

void ui_prova_scorri(void)
{
	lv_obj_t *o = fin_box ? fin_corpo : pagina == P_SERVER ? cs_col : pagina == P_APP ? ap_griglia : pagina == P_OPZIONI ? op_col : NULL;
	if (!o) return;
	lv_anim_t a;
	lv_anim_init(&a);
	lv_anim_set_var(&a, o);
	lv_anim_set_values(&a, 0, lv_obj_get_scroll_y(o) + lv_obj_get_scroll_bottom(o));
	lv_anim_set_duration(&a, 1250);
	lv_anim_set_playback_duration(&a, 1250);
	lv_anim_set_repeat_count(&a, 4);
	lv_anim_set_exec_cb(&a, anim_scorri);
	lv_anim_start(&a);
}

void ui_minuto(void)
{
	char ora[8], data[48];
	deck_ora(ora, sizeof ora, data, sizeof data);
	testo(dock_ora, ora);
	testo(EC.ora, ora); testo(EA.ora, ora);
	testo(EC.data, data); testo(EA.data, data);
}


void ui_aggiorna(const stato_t *s)
{
	if (s != &S) { S = *s; pos_tick = lv_tick_get(); }
	static char firma_luci[2048], firma_guest[4096], firma_app[1024];
	char b[4096];
	int pc = S.collegato;

	/* accento e sfondo seguono la copertina */
	imposta_accento(S.accento ? S.accento : C_ACC0);
	sfondo_pagina();
	{	/* il vetro si ridisegna quando cambia (o arriva) la sua immagine, o quando sotto parte il video */
		static const void *v0, *t0;
		static int sotto0;
		char k[28];
		snprintf(k, sizeof k, "v%s", S.vetro);
		const void *v = S.vetro[0] ? deck_immagine(k) : NULL;
		k[0] = 't';
		const void *t = S.vetro[0] ? deck_immagine(k) : NULL;
		if (v != v0 || t != t0 || video_sotto() != sotto0) { lv_obj_invalidate(dock_box); lv_obj_invalidate(casa_p); }
		v0 = v; t0 = t; sotto0 = video_sotto();
	}

	disponi_dock();
	/* dock: rete */
	testo(dock_rete, S.wifi ? ICO_WIFI : pc ? ICO_LAN : ICO_LINK_OFF);
	int ts = (pc || S.wifi) && S.ts > 0;
	mostra(dock_ts, S.ts >= 0);
	lv_obj_align(dock_rete, LV_ALIGN_TOP_MID, S.ts >= 0 ? -15 : 0, 41);
	for (int i = 0; i < 9; i++) {
		lv_obj_t *p = lv_obj_get_child(dock_ts, i);
		int o = ts && (i / 3 == 1 || i == 7) ? LV_OPA_COVER : 70;
		if (lv_obj_get_style_bg_opa(p, 0) != o) lv_obj_set_style_bg_opa(p, o, 0);
	}

	if (!video_sotto()) ui_video_solo(0);           /* PiP chiuso mentre lo si guardava */
	if (!pc) chiudi_finestra(NULL);
	/* senza PC: avviso in alto e pagine che dipendono dal PC sostituite */
	mostra(avviso, !pc);
	testo_fmt(avviso_lbl, "%s spento · funzioni limitate", nome_pc());
	for (int i = 0; i < N_PAGINE; i++) {
		if (!SERVE_PC[i]) continue;
		mostra(contenuto[i], pc);
		mostra(senza_pc[i], !pc);
		lv_obj_t *t = lv_obj_get_child(senza_pc[i], 1), *m = lv_obj_get_child(senza_pc[i], 2);
		testo_fmt(t, "%s è spento", nome_pc());
		testo(m, "Il deck passa dal PC per la rete: quando si riaccende, audio, luci, server e app tornano da soli.");
	}

	aggiorna_media(pc);
	aggiorna_voce(pc);
	aggiorna_ia();

	/* luci */
	snprintf(b, sizeof b, "L%d|%s|", S.luci_ok, S.luci_msg);
	for (int i = 0; i < S.n_luci; i++) { size_t l = strlen(b); snprintf(b + l, sizeof b - l, "%s%d%d|", S.luci[i].id, S.luci[i].acceso, S.luci[i].lum); }
	if (cambiata(firma_luci, sizeof firma_luci, b)) { riempi_luci(); dopo_riempimento(lu_griglia); }

	/* server: le schede si rifanno quando cambia qualcosa che si vede (non a ogni decimo di CPU) */
	testo(sv_nome, nome_srv());
	lv_obj_align_to(sv_stato, sv_nome, LV_ALIGN_OUT_RIGHT_MID, 12, 0);
	testo(lv_obj_get_child(sv_stato, 0), S.srv_ok ? "online" : "offline");
	if (!lv_color_eq(lv_obj_get_style_text_color(lv_obj_get_child(sv_stato, 0), 0), C(S.srv_ok ? C_OK : C_KO))) {
		lv_obj_set_style_text_color(lv_obj_get_child(sv_stato, 0), C(S.srv_ok ? C_OK : C_KO), 0);
		lv_obj_set_style_bg_color(sv_stato, C(S.srv_ok ? C_OK : C_KO), 0);
	}
	if (S.srv_ver[0]) testo_fmt(sv_info, "Proxmox VE %s · %d core · %d GB · da %s", S.srv_ver, S.srv_core, S.srv_ram_tot, S.srv_uptime[0] ? T(S.srv_uptime) : "–");
	else testo_fmt(sv_info, "%d core · %d GB · acceso da %s", S.srv_core, S.srv_ram_tot, S.srv_uptime[0] ? T(S.srv_uptime) : "–");
	lv_bar_set_value(sv_cpu, S.srv_cpu, LV_ANIM_ON);
	lv_bar_set_value(sv_ram, S.srv_mem, LV_ANIM_ON);
	testo_fmt(sv_cpu_l, "%d%%", S.srv_cpu);
	testo_fmt(sv_ram_l, "%d%%", S.srv_mem);
	snprintf(b, sizeof b, "G%d|", S.srv_ok);
	for (int i = 0; i < S.n_guest; i++) {
		guest_t *g = &S.guest[i];
		size_t l = strlen(b);
		snprintf(b + l, sizeof b - l, "%s%s%s%d%d%d%d%d|", g->id, g->stato, g->ip, g->cpu / 20, g->mem / 16, g->disco, g->uptime / 3600, deck_immagine(g->marchio) != NULL);
		for (int k = 0; k < g->n_app; k++) { l = strlen(b); snprintf(b + l, sizeof b - l, "%s%d%d,", g->app[k].logo, g->app[k].agg, deck_immagine(g->app[k].logo) != NULL); }
	}
	if (cambiata(firma_guest, sizeof firma_guest, b)) { riempi_server(); dopo_riempimento(sv_griglia); }
	mostra(sv_testa, S.srv_conf); mostra(sv_griglia, S.srv_conf);
	mostra(cs_pc_t, S.n_pc > 0); mostra(pc_griglia, S.n_pc > 0);

	/* computer */
	snprintf(b, sizeof b, "K%d|", S.n_pc);
	for (int i = 0; i < S.n_pc; i++) { pc_t *p = &S.pc[i]; size_t l = strlen(b); snprintf(b + l, sizeof b - l, "%s%s%d%s%d%d%d%d%d,%d,%d|", p->id, p->nome, p->vivo, p->ultimo, p->cpu, p->mem / 100, p->disco, p->temp, p->uptime / 60, p->batt, deck_immagine(p->logo) != NULL); }
	static char firma_pc[1024];
	if (cambiata(firma_pc, sizeof firma_pc, b)) { riempi_pc(); dopo_riempimento(pc_griglia); }

	/* app */
	snprintf(b, sizeof b, "A%d%d|", S.n_app, ap_modifica);
	for (int i = 0; i < S.n_app; i++) { size_t l = strlen(b); snprintf(b + l, sizeof b - l, "%s%d%d%d|", S.app[i].id, S.app[i].attiva, S.app[i].fissa, deck_immagine(S.app[i].logo) != NULL); }
	if (cambiata(firma_app, sizeof firma_app, b)) { riempi_app(); dopo_riempimento(ap_griglia); }

	/* schermi */
	if (!lv_obj_has_state(sc_box, LV_STATE_PRESSED)) { lv_slider_set_value(sc_box, S.lum_box, LV_ANIM_ON); testo_fmt(sc_box_l, "%d%%", S.lum_box); }
	if (!lv_obj_has_state(sc_mon, LV_STATE_PRESSED)) {
		lv_slider_set_value(sc_mon, S.lum_monitor, LV_ANIM_ON);
		if (pc && S.monitor_ok) testo_fmt(sc_mon_l, "%d%%", S.lum_monitor); else testo(sc_mon_l, "–");
	}
	if (S.n_mon == 1) testo_crudo(sc_mon_sub, S.mon[0].nome);
	else testo_fmt(sc_mon_sub, pc ? (S.monitor_ok ? "Il monitor di %s" : "Il monitor di %s non risponde") : "%s è spento", nome_pc());
	abilita(sc_mon, pc && S.monitor_ok);
	int piu = pc && S.n_mon > 1;
	mostra(sc_mon_c, !piu);
	mostra(sc_lista, piu);
	if (piu) {
		static char firma_m[200];
		char m[200] = "";
		for (int i = 0; i < S.n_mon; i++) snprintf(m + strlen(m), sizeof m - strlen(m), "%s%s|", S.mon[i].id, S.mon[i].nome);
		if (cambiata(firma_m, sizeof firma_m, m)) riempi_monitor();
		int somma = 0;
		for (int i = 0; i <= S.n_mon; i++) {
			int v = i ? S.mon[i - 1].lum : 0;
			if (i) somma += v;
			if (!i) continue;
			if (!lv_obj_has_state(sc_m_sl[i], LV_STATE_PRESSED)) { lv_slider_set_value(sc_m_sl[i], v, LV_ANIM_ON); testo_fmt(sc_m_l[i], "%d%%", v); }
		}
		if (!lv_obj_has_state(sc_m_sl[0], LV_STATE_PRESSED)) { lv_slider_set_value(sc_m_sl[0], somma / S.n_mon, LV_ANIM_ON); testo_fmt(sc_m_l[0], "%d%%", somma / S.n_mon); }
	}

	/* opzioni */
	int r = !strcmp(S.modo_rete, "lan") ? 1 : !strcmp(S.modo_rete, "tailscale") ? 2 : 0;
	segna(op_rete, 3, r);
	int k = 3;
	for (int i = 0; i < 4; i++) if (SPEGN_S[i] == S.spegnimento_s) k = i;
	segna(op_spegn, 4, k);
	segna(op_lingua, 2, !strcmp(lingua_attuale(), "en"));
	for (int i = 0; i < 2; i++) abilita(op_lingua[i], pc);
	for (int i = 0; i < 3; i++) abilita(op_rete[i], pc);
	testo_fmt(op_rete_l, pc ? "Ora via %s" : "Si sceglie quando %s è acceso", pc ? S.rete : nome_pc());
	if (pc) testo_fmt(op_coll, S.wifi ? "%s via Wi-Fi · %s" : "%s via USB · %s", nome_pc(), S.ip_box);
	else testo(op_coll, "In cerca di un computer con deckd");
	char w[96];
	wifi_riassunto(w, sizeof w);
	testo_crudo(op_wifi, w);
	int d = casa_g == 4 ? 2 : casa_g == 3 ? 1 : 0;
	if (S.casa_disp[0]) d = !strcmp(S.casa_disp, "riga") ? 0 : !strcmp(S.casa_disp, "2x3") ? 1 : 2;
	segna(op_disp, 3, d);
	for (int i = 0; i < 8; i++) {
		testo_crudo(op_riq_l[i], riq_nome(i, pc));
		mostra(op_riq[i], i < n_tile());
		abilita(op_riq[i], S.collegato);
	}
	for (int i = 0; i < 3; i++) abilita(op_disp[i], S.collegato);
	int kp = 3;
	for (int i = 0; i < 4; i++) if (PAUSA_S[i] == S.pausa_s) kp = i;
	if (S.pausa_s > 0 && kp == 3) kp = 2;
	segna(op_pausa, 4, kp);
	int ka = 3;
	for (int i = 0; i < 4; i++) if (AIRPLAY_S[i] == S.airplay_s) ka = i;
	segna(op_airplay, 4, ka);
	segna(op_sfondo, 2, !S.sfondo_si);
	segna(op_orologio, 2, !strcmp(S.orologio, "basso"));
	for (int i = 0; i < 2; i++) abilita(op_orologio[i], S.collegato && casa_g);
	for (int i = 0; i < 2; i++) abilita(op_sfondo[i], S.collegato);
	int kv = !strcmp(S.vetro_modo, "dock") ? 1 : !strcmp(S.vetro_modo, "no") ? 2 : 0;
	segna(op_vetro, 3, kv);
	for (int i = 0; i < 3; i++) abilita(op_vetro[i], S.collegato);
	{	/* cambia il vetro: tutto da ridisegnare */
		static char vm0[8];
		if (strcmp(vm0, S.vetro_modo)) { snprintf(vm0, sizeof vm0, "%s", S.vetro_modo); lv_obj_invalidate(lv_screen_active()); }
	}
	for (int i = 0; i < N_PAGINE; i++) if (op_pag[i]) {
		int su = !nascosta(i);
		lv_obj_t *l = lv_obj_get_child(op_pag[i], 0);
		lv_obj_set_style_bg_color(op_pag[i], C(su ? acc : 0xFFFFFF), 0);     /* accesa: colore d'accento; tolta: appena visibile */
		lv_obj_set_style_bg_opa(op_pag[i], su ? LV_OPA_COVER : 16, 0);
		lv_obj_set_style_text_color(l, C(su ? 0x0B1020 : C_TXT3), 0);
		abilita(op_pag[i], S.collegato);
	}
	riempi_uscite_opz();
	testo_fmt(op_info, "Versione %s · Linux 6.1 su Allwinner F133 · LVGL 9.2", S.versione);
}
