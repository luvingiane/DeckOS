/* Prova del tocco: ogni punto di un elemento con un'azione deve far partire quell'azione.
 * Uso: prova-tocco istantanea.bin */
#include "lvgl/lvgl.h"
#include "lvgl/src/misc/lv_event_private.h"
#include "model.h"
#include "proto.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static uint32_t buf[1024 * 60], t_ms;
static stato_t S;
static int comandi, errori, punti, finestra;
static char ultimo[160];
static lv_point_t dito;
static int giu;

static uint32_t tick(void) { return t_ms; }
static void flush(lv_display_t *d, const lv_area_t *a, uint8_t *px) { (void)a; (void)px; lv_display_flush_ready(d); }
static void leggi(lv_indev_t *i, lv_indev_data_t *d) { (void)i; d->point = dito; d->state = giu ? LV_INDEV_STATE_PRESSED : LV_INDEV_STATE_RELEASED; }
static int sveglie;
void deck_sveglia(void) { sveglie++; }
static void avanza(int ms) { for (int i = 0; i < ms; i += 5) { t_ms += 5; lv_timer_handler(); } }

void deck_comando(const char *a, const char *i, const char *v) { comandi++; snprintf(ultimo, sizeof ultimo, "%s %s %s", a, i, v); }
void proto_istantanea(const stato_t *n) { S = *n; }
void proto_chiave(const char *h) { (void)h; }
void proto_indirizzi(const char *l) { (void)l; }
void proto_sfida(const char *n) { (void)n; }

static int ha_azione(lv_obj_t *o)
{
	if (lv_obj_has_flag(o, LV_OBJ_FLAG_SCROLLABLE)) return 1;   /* un'area che scorre: il dito serve a lei */
	if (lv_obj_check_type(o, &lv_slider_class)) return 1;
	for (uint32_t i = 0; i < lv_obj_get_event_count(o); i++) {
		uint32_t f = lv_obj_get_event_dsc(o, i)->filter;
		if (f == LV_EVENT_CLICKED || f == LV_EVENT_SHORT_CLICKED) return 1;
	}
	return 0;
}

/* 7x7 punti per ogni elemento con un'azione: chi riceve il tocco deve averne una */
static void visita(lv_obj_t *o, lv_obj_t *radice, const char *dove)
{
	if (lv_obj_has_flag(o, LV_OBJ_FLAG_HIDDEN)) return;
	if (ha_azione(o) && !lv_obj_has_flag(o, LV_OBJ_FLAG_SCROLLABLE) && !lv_obj_check_type(o, &lv_slider_class) && lv_obj_get_width(o) < 1024) {   /* il velo dietro una finestra e' coperto apposta */
		lv_area_t a;
		lv_obj_get_coords(o, &a);
		lv_obj_t *lista = lv_obj_get_parent(o);          /* le righe a cavallo del bordo di una lista sono tagliate apposta */
		while (lista && !lv_obj_has_flag(lista, LV_OBJ_FLAG_SCROLLABLE)) lista = lv_obj_get_parent(lista);
		lv_area_t la;
		if (lista) lv_obj_get_coords(lista, &la);
		int male = 0;
		for (int y = 1; y < 8; y++) for (int x = 1; x < 8; x++) {
			lv_point_t p = { a.x1 + lv_area_get_width(&a) * x / 8, a.y1 + lv_area_get_height(&a) * y / 8 };
			if (p.y >= 588 || (lista && (p.y > la.y2 || p.y < la.y1))) continue;
			lv_obj_t *r = lv_indev_search_obj(radice, &p);
			punti++;
			if (!r || (!ha_azione(r) && !(finestra && lv_obj_get_width(r) >= 900))) male++;
		}
		if (male) { errori++; printf("  %s: elemento a %d,%d (%dx%d): %d punti su 49 a vuoto\n", dove, (int)a.x1, (int)a.y1, (int)lv_area_get_width(&a), (int)lv_area_get_height(&a), male); }
	}
	for (uint32_t i = 0; i < lv_obj_get_child_count(o); i++) visita(lv_obj_get_child(o, i), radice, dove);
}

static void atteso(int ok, const char *cosa) { if (!ok) { errori++; printf("  FALLITA: %s (ultimo comando: %s)\n", cosa, ultimo); } }

int main(int argc, char **argv)
{
	lv_init();
	lv_tick_set_cb(tick);
	lv_display_t *d = lv_display_create(1024, 600);
	lv_display_set_buffers(d, buf, NULL, sizeof buf, LV_DISPLAY_RENDER_MODE_PARTIAL);
	lv_display_set_flush_cb(d, flush);
	lv_indev_t *in = lv_indev_create();
	lv_indev_set_type(in, LV_INDEV_TYPE_POINTER);
	lv_indev_set_read_cb(in, leggi);
	FILE *f = argc > 1 ? fopen(argv[1], "rb") : NULL;
	if (!f) { fprintf(stderr, "serve un'istantanea (deckd/registra.py)\n"); return 2; }
	static char b[1 << 16];
	for (size_t n; (n = fread(b, 1, sizeof b, f)) > 0;) if (proto_dati(b, n) < 0) return 2;
	fclose(f);
	ui_casa_disposizione(getenv("CASA"));
	ui_crea();
	ui_aggiorna(&S);
	avanza(400);
	for (int i = 0; i < ui_num_pagine(); i++) {
		ui_mostra_pagina(i);
		avanza(400);
		visita(lv_screen_active(), lv_screen_active(), ui_nome_pagina(i));
	}
	/* finestra di gestione: ogni pulsante attivo deve rispondere, il contenuto non deve chiuderla */
	char fin[300];
	snprintf(fin, sizeof fin, "%s.fin", argv[1]);
	if ((f = fopen(fin, "rb"))) {
		ui_mostra_pagina(3);
		ui_finestra_apri("guest:qemu:170", "prova");
		for (size_t n; (n = fread(b, 1, sizeof b, f)) > 0;) proto_dati(b, n);
		fclose(f);
		avanza(400);
		finestra = 1;
		visita(lv_obj_get_child(lv_screen_active(), -1), lv_screen_active(), "Finestra");
		finestra = 0;
		/* trascinare tra una riga e l'altra: scorre, e niente si accende */
		lv_obj_t *corpo = NULL;
		for (int y = 300; y < 460; y += 40) {
			dito = (lv_point_t){ 690, y };
			lv_obj_t *t = lv_indev_search_obj(lv_screen_active(), &dito);
			if (!t || !lv_obj_has_flag(t, LV_OBJ_FLAG_SCROLLABLE)) atteso(0, "il dito nella finestra arriva all'area che scorre");
			corpo = t;
		}
		int o0 = lv_obj_get_style_bg_opa(lv_obj_get_parent(corpo), 0), c0 = lv_color_to_u32(lv_obj_get_style_bg_color(lv_obj_get_parent(corpo), 0));
		dito = (lv_point_t){ 690, 440 };
		giu = 1; avanza(40);
		atteso(o0 == lv_obj_get_style_bg_opa(lv_obj_get_parent(corpo), 0) && c0 == (int)lv_color_to_u32(lv_obj_get_style_bg_color(lv_obj_get_parent(corpo), 0)), "il pannello non lampeggia");
		for (int i = 0; i < 20; i++) { dito.y -= 8; avanza(16); }
		giu = 0; avanza(400);
		atteso(lv_obj_get_scroll_y(corpo) > 80, "trascinando la finestra scorre");
		dito = (lv_point_t){ 200, 540 };          /* Avvia: chiede conferma perche' usa una scheda PCI */
		comandi = 0;
		giu = 1; avanza(60); giu = 0; avanza(60);
		atteso(comandi == 0, "Avvia con avvertenza chiede conferma prima di agire");
		dito = (lv_point_t){ 700, 380 };
		for (int y = 330; y < 480 && !comandi; y += 10) { dito.y = y; giu = 1; avanza(60); giu = 0; avanza(60); }
		atteso(strstr(ultimo, "guest_start qemu:170") != NULL, "la conferma manda guest_start");
		dito = (lv_point_t){ 700, 540 };          /* Riavvia, spento: non deve fare niente */
		comandi = 0;
		giu = 1; avanza(60); giu = 0; avanza(60);
		atteso(comandi == 0, "un pulsante spento non fa niente");
		dito = (lv_point_t){ 968, 52 };
		giu = 1; avanza(60); giu = 0; avanza(60);
		atteso(strstr(ultimo, "finestra") != NULL, "la X chiude la finestra");
	}
	/* gioco in corso senza musica: Chiudi chiede conferma */
	{
		stato_t v = S;
		S.titolo[0] = 0; S.in_riproduzione = 0; snprintf(S.gioco, sizeof S.gioco, "Prova"); snprintf(S.gioco_id, sizeof S.gioco_id, "42");
		ui_mostra_pagina(0); ui_aggiorna(&S); avanza(400);
		visita(lv_screen_active(), lv_screen_active(), "Casa in gioco");
		dito = (lv_point_t){ 846, 238 }; comandi = 0; giu = 1; avanza(60); giu = 0; avanza(60);
		atteso(comandi == 1 && !strcmp(ultimo, "gioco 42 apri"), "Apri porta al gioco");
		dito.x = 954; comandi = 0; giu = 1; avanza(60); giu = 0; avanza(60);
		atteso(comandi == 0, "Chiudi il gioco chiede conferma");
		dito = (lv_point_t){ 700, 380 };
		for (int y = 300; y < 480 && !comandi; y += 10) { dito.y = y; giu = 1; avanza(60); giu = 0; avanza(60); }
		atteso(!strcmp(ultimo, "gioco 42 chiudi"), "la conferma chiude il gioco");
		/* insieme alla musica: una scheda in basso, che si sposta se c'e' una chiamata */
		for (int c = 0; c < 2; c++) {
			snprintf(S.titolo, sizeof S.titolo, "Brano"); S.voce = c;
			ui_aggiorna(&S); avanza(300);
			visita(lv_screen_active(), lv_screen_active(), c ? "Musica, gioco e chiamata" : "Musica e gioco");
			dito = (lv_point_t){ (c ? 112 : 564) + 120, 540 }; comandi = 0; giu = 1; avanza(60); giu = 0; avanza(60);
			atteso(comandi == 1 && !strcmp(ultimo, "gioco 42 apri"), c ? "gioco a sinistra della chiamata" : "gioco sotto la musica");
		}
		S = v; ui_aggiorna(&S);
	}
	/* riquadri di Casa: tenendo premuto si sceglie, e il riquadro fa cio' che mostra */
	{
		stato_t v = S;
		snprintf(S.casa[0], sizeof S.casa[0], "luci");
		ui_mostra_pagina(0); ui_aggiorna(&S); avanza(400);
		dito = (lv_point_t){ 210, 470 }; comandi = 0; giu = 1; avanza(700); giu = 0; avanza(100);
		atteso(comandi == 0 && lv_obj_get_child_count(lv_layer_top()) > 0, "tenendo premuto si apre la scelta");
		visita(lv_layer_top(), lv_layer_top(), "scelta del riquadro");
		ui_aggiorna(&v); avanza(200);
		S = v; snprintf(S.casa[1], sizeof S.casa[1], "app:%s", S.app[0].id); S.app[0].attiva = 0; ui_aggiorna(&S); avanza(300);
		while (lv_obj_get_child_count(lv_layer_top())) { dito = (lv_point_t){ 20, 590 }; giu = 1; avanza(60); giu = 0; avanza(200); }
		dito = (lv_point_t){ 440, 470 }; comandi = 0; giu = 1; avanza(60); giu = 0; avanza(60);
		atteso(comandi == 1 && !strncmp(ultimo, "app_avvia", 9), "un riquadro app la avvia");
		S = v; ui_aggiorna(&S); avanza(100);
	}
	/* PiP: sotto al player, un tocco = solo video e dock, un altro = di nuovo i comandi */
	{
		stato_t v = S;
		int pieno, r[4];
		lv_obj_t *prima = lv_screen_active();
		snprintf(S.pip, sizeof S.pip, "{x}"); ui_mostra_pagina(0); ui_aggiorna(&S); avanza(400);
		visita(lv_screen_active(), lv_screen_active(), "Casa col PiP");
		ui_video_chiudi(); avanza(50);
		atteso(!strcmp(ui_video_chi(&pieno), "{x}") && !pieno, "il PiP si vede in Casa");
		ui_mostra_pagina(1); avanza(300);
		atteso(!strcmp(ui_video_chi(&pieno), "{x}") && !pieno, "e in Audio");
		visita(lv_screen_active(), lv_screen_active(), "Audio col PiP");
		ui_video_chiudi(); avanza(50);
		dito = (lv_point_t){ 166, 516 }; comandi = 0; giu = 1; avanza(60); giu = 0; avanza(60);
		atteso(comandi == 1 && !strcmp(ultimo, "pip  chiudi"), "al posto del casuale, il tasto che toglie il PiP");
		S.pip[0] = 0; S.pip_si = 1; ui_aggiorna(&S); avanza(100); comandi = 0; giu = 1; avanza(60); giu = 0; avanza(60);
		atteso(comandi == 1 && !strcmp(ultimo, "pip  apri"), "video senza PiP: lo stesso tasto lo apre");
		snprintf(S.pip, sizeof S.pip, "{x}"); ui_aggiorna(&S);
		ui_mostra_pagina(3); avanza(50);
		atteso(!ui_video_chi(&pieno)[0], "nelle altre pagine no");
		ui_mostra_pagina(0); avanza(300);
		dito = (lv_point_t){ 300, 150 }; giu = 1; avanza(60); giu = 0; avanza(60);
		atteso(ui_video_veglia() && !pieno, "un tocco fuori dai comandi lascia solo video e dock");
		dito = (lv_point_t){ 700, 516 }; comandi = 0; giu = 1; avanza(60); giu = 0; avanza(60);
		atteso(!ui_video_veglia() && comandi == 0 && lv_screen_active() == prima, "un altro tocco riporta tutto, senza premere niente");
		ui_video_solo(1); avanza(50);
		dito = (lv_point_t){ 50, 100 }; giu = 1; avanza(60); giu = 0; avanza(60);
		atteso(!ui_video_veglia(), "la dock funziona anche li'");
		ui_mostra_pagina(0); avanza(300);
		ui_video_posto(r);
		atteso(r[2] == 938 && r[3] == 600, "e il video torna sotto al player");
		sveglie = 0;
		S = v; ui_aggiorna(&S);
	}
	/* chiamata in corso e in arrivo */
	S.voce = 1; S.n_pers = 1; snprintf(S.pers[0].nome, 48, "Prova");
	ui_mostra_pagina(0); ui_aggiorna(&S); avanza(400);
	visita(lv_screen_active(), lv_screen_active(), "Casa in chiamata");
	dito = (lv_point_t){ 640, 540 };
	comandi = 0; giu = 1; avanza(60); giu = 0; avanza(60);
	atteso(comandi == 1 && !strncmp(ultimo, "voce muto", 9), "il microfono risponde");
	snprintf(S.arr_id, sizeof S.arr_id, "77"); snprintf(S.arr_nome, sizeof S.arr_nome, "Tizio");
	ui_aggiorna(&S); avanza(400);
	atteso(sveglie == 1, "una chiamata accende lo schermo");
	visita(lv_layer_top(), lv_layer_top(), "In arrivo");
	dito = (lv_point_t){ 650, 460 };
	comandi = 0; giu = 1; avanza(60); giu = 0; avanza(60);
	atteso(comandi == 1 && !strcmp(ultimo, "voce rispondi 77"), "Rispondi manda la chiamata giusta");
	dito = (lv_point_t){ 640, 540 };
	ui_aggiorna(&S); avanza(100); comandi = 0; giu = 1; avanza(60); giu = 0; avanza(60);
	atteso(comandi == 1 && !strncmp(ultimo, "voce muto", 9), "dopo aver risposto l'avviso non torna");
	S.arr_id[0] = 0; S.voce = 0; S.n_pers = 0; ui_aggiorna(&S);
	/* pressione vera che trema di 12 px, e lista che cambia sotto il dito */
	int k = -1;
	for (int i = 0; i < S.n_app; i++) if (!S.app[i].attiva) { k = i; break; }
	if (k >= 0 && k < 12) {
		ui_mostra_pagina(5);
		avanza(400);
		dito = (lv_point_t){ 112 + (k % 4) * 228 + 107, 80 + (k / 4) * 170 + 70 };
		comandi = 0;
		giu = 1; avanza(40); dito.y += 12; avanza(40); giu = 0; avanza(60);
		atteso(comandi == 1 && strstr(ultimo, S.app[k].id), "un tocco che trema apre l'app");
		comandi = 0;
		dito.y -= 12;
		giu = 1; avanza(40);
		S.app[(k + 1) % S.n_app].attiva ^= 1; ui_aggiorna(&S);
		avanza(40); giu = 0; avanza(60);
		atteso(comandi == 1 && strstr(ultimo, S.app[k].id), "il tocco resta valido se la lista si aggiorna");
	}
	/* Casa a pagine: strisciare sui riquadri cambia pagina (in riga in su, in griglia verso sinistra) e non tocca il riquadro */
	ui_mostra_pagina(0);
	S.n_casa = 20;
	for (int i = 0; i < 20; i++) snprintf(S.casa[i], sizeof S.casa[0], "ia");
	S.titolo[0] = 0; S.in_riproduzione = 0; S.gioco[0] = 0; S.voce = 0; S.arr_id[0] = 0;
	ui_aggiorna(&S); avanza(300);
	const char *cd = getenv("CASA");
	int griglia = cd && strcmp(cd, "riga");
	dito = griglia ? (lv_point_t){ 760, 150 } : (lv_point_t){ 210, 470 };
	int p0 = ui_casa_pagina();
	comandi = 0;
	giu = 1; avanza(40);
	for (int k = 0; k < 10; k++) { if (griglia) dito.x -= 8; else dito.y -= 8; avanza(30); }
	giu = 0; avanza(400);
	printf("  Casa %s: pagina %d -> %d, comandi %d (%s)\n", cd ? cd : "riga", p0, ui_casa_pagina(), comandi, ultimo);
	atteso(ui_casa_pagina() == p0 + 1, "strisciare sui riquadri cambia pagina");
	printf("%s: %d punti provati, %d errori\n", errori ? "MALE" : "BENE", punti, errori);
	return errori != 0;
}
