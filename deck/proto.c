/* Protocollo con deckd: righe di testo separate da tabulazioni e blocchi IMG di pixel.
 * Condiviso da box e simulatore: proto_dati() riceve i byte così come arrivano. */
#include "lvgl/lvgl.h"
#include "model.h"
#include "proto.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/time.h>
#include <time.h>

#define MAX_IMG 192    /* loghi, avatar, marchi: piccole; le grandi hanno il loro limite (img_fai_posto) */

stato_t proto_nuovo;
long proto_tz = 3600;          /* scarto dell'ora locale, mandato da deckd */
int proto_imposta_orologio;    /* il box rimette l'orologio di sistema, il simulatore no */

/* ------------------------------------------------------------ immagini */
typedef struct { char k[24]; lv_image_dsc_t dsc; uint8_t *px; uint32_t uso; } img_t;
static img_t img[MAX_IMG];
static uint32_t img_orologio;
static img_t in_arrivo;        /* blocco IMG in arrivo: i pixel seguono la riga di intestazione */
static size_t in_mancano, in_letti;
static char riga[65536];
static size_t riga_n;

const void *deck_immagine(const char *k)
{
	if (!k || !k[0]) return NULL;
	for (int i = 0; i < MAX_IMG; i++)
		if (img[i].px && !strcmp(img[i].k, k)) { img[i].uso = ++img_orologio; return &img[i].dsc; }
	return NULL;
}

static void img_libera(img_t *i)
{
	if (!i->px) return;
	ui_immagine_tolta(&i->dsc);
	free(i->px);
	i->px = NULL;
	i->k[0] = 0;
}

static void img_salva(void)
{
	int lib = -1, vecchia = 0;
	for (int i = 0; i < MAX_IMG; i++) {
		if (img[i].px && !strcmp(img[i].k, in_arrivo.k)) { lib = i; break; }
		if (!img[i].px) { if (lib < 0) lib = i; continue; }
		if (img[i].uso < img[vecchia].uso) vecchia = i;
	}
	if (lib < 0) { img_libera(&img[vecchia]); lib = vecchia; }
	/* stessa chiave: stessi pixel, il descrittore resta allo stesso indirizzo e punta ai nuovi */
	uint8_t *vecchi = img[lib].px;
	img[lib] = in_arrivo;
	img[lib].uso = ++img_orologio;
	img[lib].dsc.data = img[lib].px;
	free(vecchi);
	in_arrivo.px = NULL;
}

/* arte e sfondo pesano oltre 1 MB l'una: si tengono solo quelle del brano attuale e del precedente (per la dissolvenza) */
static void img_fai_posto(char tipo)
{
	for (;;) {
		int n = 0, v = -1;
		for (int i = 0; i < MAX_IMG; i++) {
			if (!img[i].px || img[i].k[0] != tipo || img[i].k[1] == 'w' || !strcmp(img[i].k, in_arrivo.k)) continue;   /* 'w': lo sfondo scelto, resta */
			n++;
			if (v < 0 || img[i].uso < img[v].uso) v = i;
		}
		if (n < 2) return;
		img_libera(&img[v]);
	}
}

static int img_inizio(const char *r)
{
	char k[24], fmt;
	int w, h;
	unsigned long len;
	if (sscanf(r, "IMG\t%23s\t%d\t%d\t%lu\t%c", k, &w, &h, &len, &fmt) != 5) return 0;
	static const struct { char c; int cf, byte, riga; } F[] = {
		{ 'A', LV_COLOR_FORMAT_ARGB8888, 4, 4 }, { '5', LV_COLOR_FORMAT_RGB565, 2, 2 }, { 'M', LV_COLOR_FORMAT_RGB565A8, 3, 2 },
		{ 'X', LV_COLOR_FORMAT_XRGB8888, 4, 4 } };   /* X: come lo schermo, si copia senza convertire (sfondo e vetro scelti) */
	int f = 0;
	while (f < 4 && F[f].c != fmt) f++;
	if (f == 4 || w <= 0 || h <= 0 || w > 1024 || h > 600 || len != (unsigned long)w * h * F[f].byte) return 0;
	memset(&in_arrivo, 0, sizeof in_arrivo);
	snprintf(in_arrivo.k, sizeof in_arrivo.k, "%s", k);
	if (strchr("hsvtqp", k[0])) img_fai_posto(k[0]);
	in_arrivo.px = malloc(len);   /* se manca memoria i pixel si scartano: meglio senza copertina che scollegati */
	in_arrivo.dsc.header.magic = LV_IMAGE_HEADER_MAGIC;
	in_arrivo.dsc.header.cf = F[f].cf;
	in_arrivo.dsc.header.w = w;
	in_arrivo.dsc.header.h = h;
	in_arrivo.dsc.header.stride = w * F[f].riga;
	in_arrivo.dsc.data_size = len;
	in_mancano = len;
	in_letti = 0;
	return 1;
}

/* ------------------------------------------------------------ orologio */
void deck_ora(char *ora, unsigned long n_ora, char *data, unsigned long n_data)
{
	static const char *G[] = { "Domenica", "Lunedì", "Martedì", "Mercoledì", "Giovedì", "Venerdì", "Sabato" };
	static const char *M[] = { "gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto",
				   "settembre", "ottobre", "novembre", "dicembre" };
	time_t t = time(NULL) + proto_tz;
	struct tm tm;
	gmtime_r(&t, &tm);
	if (tm.tm_year < 120) {   /* mai sincronizzato con il PC: niente ora inventata */
		snprintf(ora, n_ora, "--:--");
		snprintf(data, n_data, " ");
		return;
	}
	snprintf(ora, n_ora, "%02d:%02d", tm.tm_hour, tm.tm_min);
	if (!strcmp(lingua_attuale(), "en"))   /* Sunday, December 21 */
		snprintf(data, n_data, "%s, %s %d", T(G[tm.tm_wday]), T(M[tm.tm_mon]), tm.tm_mday);
	else snprintf(data, n_data, "%s %d %s", G[tm.tm_wday], tm.tm_mday, M[tm.tm_mon]);
}

static void imposta_ora(long epoch)
{
	if (!proto_imposta_orologio) return;
	struct timeval tv;
	gettimeofday(&tv, NULL);
	if (labs(tv.tv_sec - epoch) < 2) return;
	tv.tv_sec = epoch;
	tv.tv_usec = 0;
	settimeofday(&tv, NULL);
}

/* ------------------------------------------------------------ righe */
static void copia(char *d, size_t n, const char *s) { snprintf(d, n, "%s", s ? s : ""); }

static void riga_ricevuta(char *r)
{
	stato_t *N = &proto_nuovo;
	char *c[20] = { 0 };          /* G ne ha 17 */
	int n = 0;
	for (char *p = r; n < 20; n++) {
		c[n] = p;
		char *t = strchr(p, '\t');
		if (!t) { n++; break; }
		*t = 0;
		p = t + 1;
	}
	if (!strcmp(c[0], "BEGIN")) { memset(N, 0, sizeof *N); N->comandi = 1; return; }   /* deckd vecchi non lo mandano */
	if (!strcmp(c[0], "END")) { N->collegato = 1; copia(N->ip_box, sizeof N->ip_box, "192.168.7.2"); proto_istantanea(N); return; }
	/* prima delle finestre: anche DECKD comincia per D */
	if (!strcmp(c[0], "CHIAVE") && n >= 2) { proto_chiave(c[1]); return; }
	if (!strcmp(c[0], "DECKD") && n >= 2) { proto_indirizzi(c[1]); return; }
	if (!strcmp(c[0], "SFIDA") && n >= 2) { proto_sfida(c[1]); return; }
	if (c[0][0] == 'D') { ui_finestra_riga(c, n); return; }
	if (!strcmp(c[0], "WIFI") && n >= 3) { ui_wifi_ricorda(c[1], c[2]); return; }
	if (!strcmp(c[0], "W") && n >= 2) { ui_video_apri(c[1]); return; }
	if (!strcmp(c[0], "WP")) { ui_mostra_pagina(1); ui_video_solo(1); return; }
	if (!strcmp(c[0], "N") && n >= 2) { ui_avviso(c[1]); return; }
	if (!strcmp(c[0], "F") && n >= 2) {
		uint8_t v[64];
		int k = 0;
		unsigned x;
		for (const char *p = c[1]; k < 64 && sscanf(p, "%2x", &x) == 1; p += 2) v[k++] = x;
		ui_spettro(v, k);
		return;
	}
	if (!strcmp(c[0], "S") && n >= 3) {
		const char *k = c[1], *v = c[2];
		if (!strcmp(k, "rete")) copia(N->rete, sizeof N->rete, v);
		else if (!strcmp(k, "epoch")) imposta_ora(atol(v));
		else if (!strcmp(k, "tz")) proto_tz = atol(v);
		else if (!strcmp(k, "pc_nome")) copia(N->pc_nome, sizeof N->pc_nome, v);
		else if (!strcmp(k, "volume")) N->volume = atoi(v);
		else if (!strcmp(k, "muto")) N->muto = atoi(v);
		else if (!strcmp(k, "play")) N->in_riproduzione = atoi(v);
		else if (!strcmp(k, "titolo")) copia(N->titolo, sizeof N->titolo, v);
		else if (!strcmp(k, "artista")) copia(N->artista, sizeof N->artista, v);
		else if (!strcmp(k, "album")) copia(N->album, sizeof N->album, v);
		else if (!strcmp(k, "player")) copia(N->player, sizeof N->player, v);
		else if (!strcmp(k, "uscita")) copia(N->uscita, sizeof N->uscita, v);
		else if (!strcmp(k, "arte")) copia(N->arte, sizeof N->arte, v);
		else if (!strcmp(k, "vetro")) copia(N->vetro, sizeof N->vetro, v);
		else if (!strcmp(k, "casa")) {
			char *p = c[2];
			for (N->n_casa = 0; N->n_casa < MAX_CASA && p; N->n_casa++) { char *f = strchr(p, '|'); if (f) *f++ = 0; copia(N->casa[N->n_casa], sizeof N->casa[0], p); p = f; }
		}
		else if (!strcmp(k, "ts")) N->ts = atoi(v);
		else if (!strcmp(k, "pip_si")) N->pip_si = atoi(v);
		else if (!strcmp(k, "pip")) copia(N->pip, sizeof N->pip, v);
		else if (!strcmp(k, "gioco")) copia(N->gioco, sizeof N->gioco, v);
		else if (!strcmp(k, "gioco_id")) copia(N->gioco_id, sizeof N->gioco_id, v);
		else if (!strcmp(k, "gioco_amici")) copia(N->gioco_amici, sizeof N->gioco_amici, v);
		else if (!strcmp(k, "gioco_logo")) copia(N->gioco_logo, sizeof N->gioco_logo, v);
		else if (!strcmp(k, "gioco_logo_p")) copia(N->gioco_logo_p, sizeof N->gioco_logo_p, v);
		else if (!strcmp(k, "gioco_perf")) copia(N->gioco_perf, sizeof N->gioco_perf, v);
		else if (!strcmp(k, "gioco_da")) N->gioco_da = atol(v);
		else if (!strcmp(k, "gioco_min")) N->gioco_min = atoi(v);
		else if (!strcmp(k, "pos")) N->pos = atoi(v);
		else if (!strcmp(k, "durata")) N->durata = atoi(v);
		else if (!strcmp(k, "misto")) N->misto = atoi(v);
		else if (!strcmp(k, "ripeti")) N->ripeti = atoi(v);
		else if (!strcmp(k, "avanti")) N->avanti = atoi(v);
		else if (!strcmp(k, "indietro")) N->indietro = atoi(v);
		else if (!strcmp(k, "sfondo")) copia(N->sfondo, sizeof N->sfondo, v);
		else if (!strcmp(k, "accento")) N->accento = strtoul(v, NULL, 16);
		else if (!strcmp(k, "luci_conf")) N->luci_conf = atoi(v);
		else if (!strcmp(k, "srv_conf")) N->srv_conf = atoi(v);
		else if (!strcmp(k, "ia_conf")) N->ia_conf = atoi(v);
		else if (!strcmp(k, "luci_ok")) N->luci_ok = atoi(v);
		else if (!strcmp(k, "luci_msg")) copia(N->luci_msg, sizeof N->luci_msg, v);
		else if (!strcmp(k, "srv_nome")) copia(N->srv_nome, sizeof N->srv_nome, v);
		else if (!strcmp(k, "srv_ok")) N->srv_ok = atoi(v);
		else if (!strcmp(k, "srv_cpu")) N->srv_cpu = atoi(v);
		else if (!strcmp(k, "srv_mem")) N->srv_mem = atoi(v);
		else if (!strcmp(k, "srv_core")) N->srv_core = atoi(v);
		else if (!strcmp(k, "srv_ram_tot")) N->srv_ram_tot = atoi(v);
		else if (!strcmp(k, "srv_ver")) copia(N->srv_ver, sizeof N->srv_ver, v);
		else if (!strcmp(k, "srv_uptime")) copia(N->srv_uptime, sizeof N->srv_uptime, v);
		else if (!strcmp(k, "lum_monitor")) N->lum_monitor = atoi(v);
		else if (!strcmp(k, "monitor_ok")) N->monitor_ok = atoi(v);
		else if (!strcmp(k, "lum_box")) N->lum_box = atoi(v);
		else if (!strcmp(k, "lingua")) copia(N->lingua, sizeof N->lingua, v);
		else if (!strcmp(k, "casa_disp")) copia(N->casa_disp, sizeof N->casa_disp, v);
		else if (!strcmp(k, "pausa_s")) N->pausa_s = atoi(v);
		else if (!strcmp(k, "airplay_s")) N->airplay_s = atoi(v);
		else if (!strcmp(k, "comandi")) N->comandi = atoi(v);
		else if (!strcmp(k, "sfondo_fisso")) copia(N->sfondo_fisso, sizeof N->sfondo_fisso, v);
		else if (!strcmp(k, "vetro_fisso")) copia(N->vetro_fisso, sizeof N->vetro_fisso, v);
		else if (!strcmp(k, "vetro_modo")) copia(N->vetro_modo, sizeof N->vetro_modo, v);
		else if (!strcmp(k, "sfondo_si")) N->sfondo_si = atoi(v);
		else if (!strcmp(k, "desktop")) N->desktop = atoi(v);
		else if (!strcmp(k, "orologio")) copia(N->orologio, sizeof N->orologio, v);
		else if (!strcmp(k, "dock_nascoste")) copia(N->dock_nascoste, sizeof N->dock_nascoste, v);
		else if (!strcmp(k, "modo_rete")) copia(N->modo_rete, sizeof N->modo_rete, v);
		else if (!strcmp(k, "spegnimento")) N->spegnimento_s = atoi(v);
		else if (!strcmp(k, "versione")) copia(N->versione, sizeof N->versione, v);
	} else if (!strcmp(c[0], "Y") && n >= 7 && N->n_lettori < MAX_LETTORI) {
		lettore_t *x = &N->lettori[N->n_lettori++];
		copia(x->k, sizeof x->k, c[1]); copia(x->nome, sizeof x->nome, c[2]); copia(x->titolo, sizeof x->titolo, c[3]);
		copia(x->artista, sizeof x->artista, c[4]); x->suona = atoi(c[5]); x->scelto = atoi(c[6]);
	} else if (!strcmp(c[0], "U") && n >= 5 && N->n_uscite < MAX_USCITE) {
		uscita_t *u = &N->uscite[N->n_uscite++];
		copia(u->id, sizeof u->id, c[1]); copia(u->nome, sizeof u->nome, c[2]); copia(u->tipo, sizeof u->tipo, c[3]);
		u->attiva = atoi(c[4]);
	} else if (!strcmp(c[0], "L") && n >= 7 && N->n_luci < MAX_LUCI) {
		luce_t *l = &N->luci[N->n_luci++];
		copia(l->id, sizeof l->id, c[1]); copia(l->nome, sizeof l->nome, c[2]); copia(l->stanza, sizeof l->stanza, c[3]);
		l->acceso = atoi(c[4]); l->lum = atoi(c[5]); l->dimmer = atoi(c[6]);
	} else if (!strcmp(c[0], "G") && n >= 13 && N->n_guest < MAX_GUEST) {
		guest_t *g = &N->guest[N->n_guest++];
		copia(g->id, sizeof g->id, c[1]); copia(g->nome, sizeof g->nome, c[2]); copia(g->tipo, sizeof g->tipo, c[3]);
		copia(g->stato, sizeof g->stato, c[4]); copia(g->ip, sizeof g->ip, c[5]);
		g->cpu = atoi(c[6]); g->ncpu = atoi(c[7]); g->mem = atoi(c[8]); g->maxmem = atoi(c[9]);
		g->disco = atoi(c[10]); g->uptime = atoi(c[11]);
		copia(g->tag, sizeof g->tag, c[12]);
		if (n > 15) { copia(g->marchio, sizeof g->marchio, c[14]); copia(g->marchio40, sizeof g->marchio40, c[15]); }
		copia(g->gpu, sizeof g->gpu, n > 16 ? c[16] : "");
		/* app: nome|logo|aggiornamento,... */
		for (char *a = n > 13 ? c[13] : NULL, *fine; a && *a && g->n_app < MAX_GAPP; a = fine) {
			fine = strchr(a, ',');
			if (fine) *fine++ = 0;
			gapp_t *x = &g->app[g->n_app++];
			char *p1 = strchr(a, '|'), *p2 = p1 ? strchr(p1 + 1, '|') : NULL;
			if (p1) *p1 = 0;
			if (p2) *p2 = 0;
			copia(x->nome, sizeof x->nome, a);
			copia(x->logo, sizeof x->logo, p1 ? p1 + 1 : "");
			x->agg = p2 ? atoi(p2 + 1) : 0;
		}
	} else if (!strcmp(c[0], "V") && n >= 6) {
		N->voce = 1;
		copia(N->voce_canale, sizeof N->voce_canale, c[1]); copia(N->voce_luogo, sizeof N->voce_luogo, c[2]);
		N->voce_muto = atoi(c[3]); N->voce_sordo = atoi(c[4]); N->voce_da = atol(c[5]);
	} else if (!strcmp(c[0], "P") && n >= 5 && N->n_pers < MAX_PERS) {
		persona_t *p = &N->pers[N->n_pers++];
		copia(p->nome, sizeof p->nome, c[1]); copia(p->logo, sizeof p->logo, c[2]);
		p->parla = atoi(c[3]); p->muto = atoi(c[4]);
	} else if (!strcmp(c[0], "I") && n >= 9) {
		int *v[] = { &N->ia_oggi_c, &N->ia_oggi_t, &N->ia_mese_c, &N->ia_mese_t, &N->ia_lav, &N->ia_corso, &N->ia_coda, &N->ia_fermi };
		N->ia = 1;
		for (int i = 0; i < 8; i++) *v[i] = atoi(c[i + 1]);
	} else if (!strcmp(c[0], "O") && n >= 4 && N->n_mon < 4) {
		copia(N->mon[N->n_mon].id, sizeof N->mon[0].id, c[1]); copia(N->mon[N->n_mon].nome, sizeof N->mon[0].nome, c[2]);
		N->mon[N->n_mon++].lum = atoi(c[3]);
	} else if (!strcmp(c[0], "X") && n >= 7 && N->n_wid < MAX_WID) {
		typeof(N->wid[0]) *w = &N->wid[N->n_wid++];
		copia(w->id, sizeof w->id, c[1]); copia(w->ico, sizeof w->ico, c[2]); copia(w->val, sizeof w->val, c[3]);
		copia(w->nome, sizeof w->nome, c[4]); copia(w->sub, sizeof w->sub, c[5]); w->col = strtoul(c[6], NULL, 16);
		copia(w->logo, sizeof w->logo, n > 7 ? c[7] : "");
	} else if (!strcmp(c[0], "Q") && n >= 5 && N->n_lim < 3) {
		copia(N->lim[N->n_lim].chi, sizeof N->lim[0].chi, c[1]); copia(N->lim[N->n_lim].nome, sizeof N->lim[0].nome, c[2]);
		N->lim[N->n_lim].resta = atoi(c[3]); copia(N->lim[N->n_lim++].nota, sizeof N->lim[0].nota, c[4]);
	} else if (!strcmp(c[0], "M") && n >= 4 && N->n_mod < 6) {
		copia(N->mod[N->n_mod].nome, sizeof N->mod[0].nome, c[1]); N->mod[N->n_mod].n = atoi(c[2]); N->mod[N->n_mod++].cent = atoi(c[3]);
	} else if (!strcmp(c[0], "J") && n >= 4 && N->n_lav < 5) {
		copia(N->lav[N->n_lav].titolo, sizeof N->lav[0].titolo, c[1]); copia(N->lav[N->n_lav].stato, sizeof N->lav[0].stato, c[2]);
		copia(N->lav[N->n_lav++].modello, sizeof N->lav[0].modello, c[3]);
	} else if (!strcmp(c[0], "R") && n >= 5 && !N->arr_id[0]) {
		copia(N->arr_id, sizeof N->arr_id, c[1]); copia(N->arr_nome, sizeof N->arr_nome, c[2]); copia(N->arr_logo, sizeof N->arr_logo, c[3]);
		N->arr_gruppo = atoi(c[4]);
	} else if (!strcmp(c[0], "K") && n >= 13 && N->n_pc < 8) {
		pc_t *p = &N->pc[N->n_pc++];
		copia(p->id, sizeof p->id, c[1]); copia(p->nome, sizeof p->nome, c[2]); copia(p->so, sizeof p->so, c[3]); copia(p->ultimo, sizeof p->ultimo, c[5]);
		int *v[] = { &p->qui, &p->cpu, &p->mem, &p->maxmem, &p->disco, &p->temp, &p->uptime };
		p->vivo = atoi(c[4]);
		for (int i = 0; i < 7; i++) *v[i] = atoi(c[6 + i]);
		p->batt = n > 13 ? atoi(c[13]) : -1;
		if (n > 14) copia(p->logo, sizeof p->logo, c[14]);
	} else if (!strcmp(c[0], "A") && n >= 5 && N->n_app < MAX_APP) {
		app_t *a = &N->app[N->n_app++];
		copia(a->id, sizeof a->id, c[1]); copia(a->nome, sizeof a->nome, c[2]); copia(a->logo, sizeof a->logo, c[3]);
		a->attiva = atoi(c[4]);
		a->fissa = n > 5 ? atoi(c[5]) : 1;
	}
}

/* ------------------------------------------------------------ flusso di byte */
void proto_azzera(void)
{
	riga_n = 0;
	if (in_mancano) { free(in_arrivo.px); in_arrivo.px = NULL; in_mancano = 0; }
}

int proto_dati(const char *b, size_t n)
{
	while (n) {
		if (in_mancano) {   /* pixel di un'immagine */
			size_t k = n < in_mancano ? n : in_mancano;
			if (in_arrivo.px) memcpy(in_arrivo.px + in_letti, b, k);
			in_letti += k;
			in_mancano -= k;
			b += k;
			n -= k;
			if (!in_mancano && in_arrivo.px) img_salva();
			continue;
		}
		const char *nl = memchr(b, '\n', n);
		size_t k = nl ? (size_t)(nl - b) : n;
		if (riga_n + k >= sizeof riga) return -1;   /* riga impossibile: meglio ricollegarsi */
		memcpy(riga + riga_n, b, k);
		riga_n += k;
		b += k;
		n -= k;
		if (!nl) break;
		b++;
		n--;
		riga[riga_n] = 0;
		riga_n = 0;
		if (!strncmp(riga, "IMG\t", 4)) {
			if (!img_inizio(riga)) return -1;
		} else {
			riga_ricevuta(riga);
		}
	}
	return 0;
}
