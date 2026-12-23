/* Interfaccia del deck: 1024x600, dock a sinistra, sfondo e accento presi dalla copertina, 7 pagine. */
#include "lvgl/lvgl.h"
#include "lvgl/src/misc/lv_event_private.h"
#include "lvgl/src/misc/lv_area_private.h"
#include "lvgl/src/draw/lv_draw_private.h"
#include "model.h"
#define ICO_TABELLA
#include "icons.h"
#include "lingua.c"
/* ogni testo mostrato passa da T(): la traduzione si fa qui, non a ogni chiamata */
#define lv_label_set_text(o, t) lv_label_set_text(o, T(t))
#define lv_label_set_text_fmt(o, f, ...) lv_label_set_text_fmt(o, T(f), __VA_ARGS__)
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>

LV_FONT_DECLARE(f_r14); LV_FONT_DECLARE(f_r16); LV_FONT_DECLARE(f_r20); LV_FONT_DECLARE(f_s16); LV_FONT_DECLARE(f_s20);
LV_FONT_DECLARE(f_s26); LV_FONT_DECLARE(f_b40); LV_FONT_DECLARE(f_b72); LV_FONT_DECLARE(f_b128); LV_FONT_DECLARE(f_b96);
LV_FONT_DECLARE(i_22); LV_FONT_DECLARE(i_28); LV_FONT_DECLARE(i_40); LV_FONT_DECLARE(i_72); LV_FONT_DECLARE(i_56); LV_FONT_DECLARE(i_66); LV_FONT_DECLARE(i_88);

#define C_BG1   0x0A0E17
#define C_BG2   0x111A2B
#define C_DOCK  0x0A0F1A
#define C_CARD  0x151D2E
#define C_CARD2 0x1F2940
#define C_LINE  0x2A3650
#define C_TXT   0xF1F5F9
#define C_TXT2  0xA3B0C4
#define C_TXT3  0x64728A
#define C_OK    0x34D399
#define C_KO    0xF87171
#define C_AMBRA 0xFBBF24
#define C_ACC0  0x8B9CF9        /* accento quando non c'è una copertina */

/* geometria */
#define DOCK_X 4
#define DOCK_Y 4
#define DOCK_H (600 - 2 * DOCK_Y)
#define DOCK_W 76
#define PAG_X 104
/* Casa: riquadri in riga sotto al player (0), o in griglia 2x3 / 2x4 nella meta' destra (3, 4), sotto la barra del volume */
#define G_T 160                 /* larghezza di un riquadro in griglia: due colonne, un terzo dello schermo */
#define G_W (2 * G_T + 16)
#define G_X (1000 - G_W)
#define G_Y 80                  /* come le pagine: sopra c'e' la barra del volume, larga tutto lo schermo */
#define G_H 508
#define G_VETRO_Y 14            /* da dove parte il vetro "q" che prepara deckd (immagini.VETRI) */
static int casa_g;
void ui_casa_disposizione(const char *d) { casa_g = !d || !strcmp(d, "riga") ? 0 : !strcmp(d, "2x3") ? 3 : 4; }   /* "2x2" di prima: 2x4 */
#define PAG_Y 80
#define PAG_W 900
#define PAG_H 508

/* P_DETT: il dettaglio di un riquadro (widget, gioco, app), descritto da deckd come le finestre; non sta nella dock */
/* P_GIOCHI: la libreria di Steam; la disegna deckd come le finestre, dentro P_DETT (vedi ui_mostra_pagina) */
enum { P_CASA, P_AUDIO, P_LUCI, P_SERVER, P_PC, P_APP, P_GIOCHI, P_PODCAST, P_IA, P_SCHERMI, P_OPZIONI, P_DETT, N_PAGINE };
static char dett_tit[64];
static int dett_radice;           /* il dettaglio e' una pagina della dock (Giochi): niente tasto indietro */
static const char *NOMI[N_PAGINE] = { "Casa", "Audio", "Luci", "Computer", "PC", "App", "Giochi", "Podcast", "IA", "Schermi", "Opzioni", "" };
static const char *TITOLI[N_PAGINE] = { "Casa", "Audio", "Luci", "Computer e server", "Computer", "Applicazioni", "Giochi", "Podcast", "Intelligenza artificiale", "Schermi", "Impostazioni", dett_tit };
static const char *ICONE[N_PAGINE] = { ICO_HOME, ICO_MUSIC_NOTE, ICO_LIGHTBULB, ICO_DNS, ICO_COMPUTER, ICO_APPS, ICO_SPORTS_ESPORTS, ICO_PODCASTS, ICO_SMART_TOY, ICO_MONITOR, ICO_SETTINGS, ICO_INFO };
/* le pagine che senza PC non hanno niente da fare */
static const int SERVE_PC[N_PAGINE] = { 0, 0, 1, 1, 1, 1, 1, 1, 1, 0, 0, 1 };

/* pagine a tutto schermo, senza titolo: il pannello di cio' che suona arriva ai bordi */
static const int PIENA[N_PAGINE] = { 1, 1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0 };
static int dett_da;               /* da dove si e' aperto il dettaglio: ci torna il tasto indietro */

static stato_t S;                 /* ultima copia dello stato */
static int pagina = P_CASA;
static uint32_t acc = C_ACC0;      /* accento attuale */
static lv_obj_t *nav_btn[N_PAGINE], *nav_ico[N_PAGINE];
static lv_obj_t *pag[N_PAGINE], *contenuto[N_PAGINE], *senza_pc[N_PAGINE];
static lv_obj_t *dett_via, *dett_img;   /* tasto indietro e logo accanto al titolo del dettaglio */
static int dett_logo;
static lv_obj_t *ap_mod_btn;        /* "Modifica" della pagina App (ui_pagine.c) */
static int ap_modifica;
/* un'immagine al lato voluto (il piu' lungo): scala esplicita dall'angolo. LV_IMAGE_ALIGN_STRETCH qui non va: calcola
 * la scala dalla larghezza prima dell'impaginazione, e si vede un pezzo dell'immagine a grandezza piena */
/* dentro mw x mh, senza ingrandire; torna l'altezza vera (lv_obj_get_height vale solo dopo l'impaginazione) */
static int img_entro(lv_obj_t *o, const lv_image_dsc_t *d, int mw, int mh)
{
	int w = d->header.w, h = d->header.h, s = LV_SCALE_NONE;
	if (w > mw) s = LV_SCALE_NONE * mw / w;
	if (h * s / LV_SCALE_NONE > mh) s = LV_SCALE_NONE * mh / h;
	lv_image_set_src(o, d);
	if (s >= LV_SCALE_NONE) return h;
	lv_image_set_inner_align(o, LV_IMAGE_ALIGN_TOP_LEFT);
	lv_image_set_pivot(o, 0, 0);
	lv_image_set_scale(o, s);
	lv_obj_set_size(o, w * s / LV_SCALE_NONE, h * s / LV_SCALE_NONE);
	return h * s / LV_SCALE_NONE;
}
static void img_lato(lv_obj_t *o, const lv_image_dsc_t *d, int lato)
{
	int m = LV_MAX(d->header.w, d->header.h);
	lv_image_set_src(o, d);
	if (m <= lato) return;
	lv_image_set_inner_align(o, LV_IMAGE_ALIGN_TOP_LEFT);   /* centrata in un oggetto piu' piccolo uscirebbe in alto a sinistra */
	lv_image_set_pivot(o, 0, 0);
	lv_image_set_scale(o, LV_SCALE_NONE * lato / m);
	lv_obj_set_size(o, d->header.w * lato / m, d->header.h * lato / m);
}          /* il tasto indietro del dettaglio */
static lv_obj_t *titolo, *avviso, *avviso_lbl, *dock_box, *dock_ora, *dock_rete, *dock_ts, *sfondo[2];
static int sfondo_su;              /* quale dei due sfondi è sopra */

/* stili condivisi che seguono l'accento della copertina */
static lv_style_t st_carta, st_acc_bg, st_acc_txt, st_acc_ind, st_acc_tinta, st_premuto;
static lv_style_transition_dsc_t trans;

/* ------------------------------------------------------------ mattoni */
static lv_color_t C(uint32_t c) { return lv_color_hex(c); }

static lv_obj_t *base(lv_obj_t *p)
{
	lv_obj_t *o = lv_obj_create(p);
	lv_obj_remove_style_all(o);
	/* LVGL crea ogni oggetto cliccabile: un contenitore senza azione si terrebbe il tocco del genitore */
	lv_obj_remove_flag(o, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_CLICKABLE);
	return o;
}

static lv_obj_t *etichetta(lv_obj_t *p, const lv_font_t *f, uint32_t col, const char *t)
{
	lv_obj_t *l = lv_label_create(p);
	lv_obj_set_style_text_font(l, f, 0);
	lv_obj_set_style_text_color(l, C(col), 0);
	lv_label_set_text(l, t);
	return l;
}

/* testo nel colore d'accento: il colore proprio dell'etichetta vincerebbe sullo stile, va tolto */
static void accenta(lv_obj_t *l, int si, uint32_t altrimenti)
{
	lv_obj_remove_style(l, &st_acc_txt, 0);
	if (si) { lv_obj_remove_local_style_prop(l, LV_STYLE_TEXT_COLOR, 0); lv_obj_add_style(l, &st_acc_txt, 0); }
	else lv_obj_set_style_text_color(l, C(altrimenti), 0);
}

/* etichetta su una riga sola, troncata con i puntini */
static lv_obj_t *riga1(lv_obj_t *p, const lv_font_t *f, uint32_t col, int w)
{
	lv_obj_t *l = etichetta(p, f, col, "");
	lv_obj_set_width(l, w);
	lv_obj_set_height(l, lv_font_get_line_height(f));
	lv_label_set_long_mode(l, LV_LABEL_LONG_DOT);
	return l;
}

/* scheda di vetro: lo sfondo sfocato che ha sotto (deckd prepara il vetro di tutto lo schermo); senza, piena (st_carta) */
static void vetro(lv_obj_t *o, int modo);
static lv_obj_t *scheda(lv_obj_t *p, int w, int h)
{
	lv_obj_t *o = base(p);
	lv_obj_set_size(o, w, h);
	vetro(o, 2);
	lv_obj_set_style_radius(o, 22, 0);
	lv_obj_set_style_border_width(o, 1, 0);
	lv_obj_set_style_border_color(o, C(0xFFFFFF), 0);
	lv_obj_set_style_border_opa(o, 18, 0);
	lv_obj_set_style_pad_all(o, 20, 0);
	return o;
}

/* Vetro: la dock e i riquadri di Casa mostrano, sfocato, cio' che hanno sotto. L'immagine sfocata la prepara deckd; sopra al
 * video del PiP e' il box a sfocare il video (main_box.c) e qui resta solo la tinta. */
#define VETRO_TINTA 120
static int video_sotto(void);

/* sagoma arrotondata e sfumata: con clip_radius LVGL lascia squadrate le immagini non trasformate. Poche misure, si tengono */
static const lv_image_dsc_t *sagoma(int w, int h, int r)
{
	/* una per misura e raggio; restano per sempre (LVGL disegna dopo: non si possono liberare a meta' fotogramma).
	 * Le schede di tutte le pagine sono qualche decina di misure: oltre le 48 il vetro resta squadrato */
	static lv_image_dsc_t m[48];
	static int n, raggio[48];
	for (int i = 0; i < n; i++) if ((int)m[i].header.w == w && (int)m[i].header.h == h && raggio[i] == r) return &m[i];
	uint8_t *p = n < 48 ? malloc(w * h) : NULL;
	if (!p) return NULL;
	memset(p, 255, w * h);
	for (int y = 0; y < r; y++) for (int x = 0; x < r; x++) {
		int s = 0;                      /* 16 campioni per pixel */
		for (int k = 0; k < 16; k++) {
			int dx = 8 * r - (8 * x + 1 + 2 * (k & 3)), dy = 8 * r - (8 * y + 1 + 2 * (k >> 2));
			s += dx * dx + dy * dy <= 64 * r * r;
		}
		uint8_t v = s * 255 / 16;
		p[y * w + x] = p[y * w + w - 1 - x] = p[(h - 1 - y) * w + x] = p[(h - 1 - y) * w + w - 1 - x] = v;
	}
	raggio[n] = r;
	lv_image_dsc_t *d = &m[n++];
	d->header.magic = LV_IMAGE_HEADER_MAGIC;
	d->header.cf = LV_COLOR_FORMAT_A8;
	d->header.w = w; d->header.h = h; d->header.stride = w;
	d->data_size = w * h;
	d->data = p;
	return d;
}

/* Casa e Audio seguono la copertina; le altre pagine (e il box senza collegamento) lo sfondo scelto */
static int pagina_musica(void) { return S.collegato && (pagina == P_CASA || pagina == P_AUDIO); }
static const char *vetro_ora(void) { return pagina_musica() || !S.vetro_fisso[0] ? S.vetro : S.vetro_fisso; }

static lv_obj_t *modale;
static void disegna_vetro(lv_event_t *e)
{
	lv_obj_t *o = lv_event_get_current_target(e);
	int modo = (int)(intptr_t)lv_event_get_user_data(e) - 1, dock = modo == 1, pag = modo == 2;
	lv_area_t a;
	lv_obj_get_coords(o, &a);
	char k[28];
	const char *vk = vetro_ora();
	/* Opzioni > Vetro: ovunque, solo la dock, spento */
	int si = strcmp(S.vetro_modo, "no") && (dock || strcmp(S.vetro_modo, "dock"));
	snprintf(k, sizeof k, "%c%s", dock ? 'v' : pag ? 'p' : casa_g ? 'q' : 't', vk);
	const lv_image_dsc_t *d = si && vk[0] && !video_sotto() ? deck_immagine(k) : NULL;
	/* finestra sopra (USER_2: conferme, uscite, chiamata) dove il vetro "p" non c'e' (copertine e giochi: 1,2 MB):
	 * quello piccolo "o", a 1/4, ingrandito; e' gia' sfocato */
	int velo = !d && si && vk[0] && lv_obj_has_flag(o, LV_OBJ_FLAG_USER_2) && !video_sotto();
	if (velo) { k[0] = 'o'; d = deck_immagine(k); if (!d) velo = 0; }
	lv_area_t i = { dock ? DOCK_X : pag ? 0 : casa_g ? G_X : PAG_X, dock ? DOCK_Y : pag ? 0 : casa_g ? G_VETRO_Y : 362, 0, 0 };
	if (velo) i.x1 = i.y1 = 0;
	if (d) {
		i.x2 = i.x1 + d->header.w - 1; i.y2 = i.y1 + d->header.h - 1;
		lv_draw_image_dsc_t n;
		lv_draw_image_dsc_init(&n);
		n.src = d;
		n.image_area = a;
		if (velo) { n.scale_x = n.scale_y = LV_SCALE_NONE * 1024 / d->header.w; n.pivot.x = n.pivot.y = 0; n.image_area = i; }
		/* la maschera degli angoli costa pixel per pixel: solo nei quattro angoli; il resto e' una copia semplice */
		int w = lv_area_get_width(&a), h = lv_area_get_height(&a), r = LV_MIN(lv_obj_get_style_radius(o, 0), LV_MIN(w, h) / 2);
		const lv_image_dsc_t *m = sagoma(w, h, r);
		lv_area_t parti[7] = {
			{ a.x1, a.y1 + r, a.x2, a.y2 - r },                                          /* fascia centrale */
			{ a.x1 + r, a.y1, a.x2 - r, a.y1 + r - 1 }, { a.x1 + r, a.y2 - r + 1, a.x2 - r, a.y2 },   /* sopra e sotto */
			{ a.x1, a.y1, a.x1 + r - 1, a.y1 + r - 1 }, { a.x2 - r + 1, a.y1, a.x2, a.y1 + r - 1 },  /* angoli */
			{ a.x1, a.y2 - r + 1, a.x1 + r - 1, a.y2 }, { a.x2 - r + 1, a.y2 - r + 1, a.x2, a.y2 } };
		lv_layer_t *l = lv_event_get_layer(e);
		lv_area_t prima = l->_clip_area, c;
		for (int p = 0; p < 7; p++) {
			if (!lv_area_intersect(&c, &prima, &parti[p])) continue;
			n.bitmap_mask_src = p >= 3 ? m : NULL;
			if (velo && p >= 3) {                /* sfondo con alfa proprio (RGB565A8): la maschera non regge, l'angolo si fa a righe */
				int su = p == 3 || p == 4, sx = p == 3 || p == 5;
				for (int t = 0, in = 0; t < r; t++) {
					for (in = 0; in < r; in++) { int dx = 2 * (r - in) - 1, dy = 2 * (r - t) - 1; if (dx * dx + dy * dy <= 4 * r * r) break; }
					lv_area_t g = { sx ? a.x1 + in : a.x2 - r + 1, su ? a.y1 + t : a.y2 - t, sx ? a.x1 + r - 1 : a.x2 - in, su ? a.y1 + t : a.y2 - t }, gc;
					if (!lv_area_intersect(&gc, &prima, &g)) continue;
					n.bitmap_mask_src = NULL;
					l->_clip_area = gc;
					lv_draw_image(l, &n, &i);
				}
				continue;
			}
			if (p >= 3 && !m) continue;          /* niente maschera: angolo vuoto piuttosto che squadrato */
			l->_clip_area = c;
			lv_draw_image(l, &n, &i);
		}
		l->_clip_area = prima;
		if (!velo) return;
	}
	lv_draw_rect_dsc_t r;
	lv_draw_rect_dsc_init(&r);
	r.bg_color = C(dock ? C_DOCK : C_CARD);
	r.bg_color = velo ? lv_color_make(24, 32, 52) : r.bg_color;     /* immagini.TINTA_VETRO */
	r.bg_opa = velo ? 40 : pag || !si ? 235 : video_sotto() ? VETRO_TINTA : dock ? 215 : 200;   /* senza vetro, o sopra al video: quasi piene */   /* sopra al video anche la dock e' vetro sfocato */
	r.radius = lv_obj_get_style_radius(o, 0);
	lv_draw_rect(lv_event_get_layer(e), &r, &a);
}

/* modo: 0 riquadri di Casa, 1 dock, 2 schede delle altre pagine (vetro di tutto lo schermo) */
static void vetro(lv_obj_t *o, int modo)
{
	lv_obj_remove_style(o, &st_carta, 0);
	lv_obj_set_style_bg_opa(o, 0, 0);
	lv_obj_remove_event_cb(o, disegna_vetro);
	lv_obj_add_event_cb(o, disegna_vetro, LV_EVENT_DRAW_MAIN_BEGIN, (void *)(intptr_t)(modo + 1));
}

/* area che scorre: deve ricevere il dito anche negli spazi vuoti, altrimenti lo prende chi sta dietro */
static void scorrevole(lv_obj_t *o)
{
	lv_obj_add_flag(o, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_CLICKABLE);
	lv_obj_set_scroll_dir(o, LV_DIR_VER);
	lv_obj_set_scrollbar_mode(o, LV_SCROLLBAR_MODE_OFF);
}

/* pulsante rotondo con icona */
static lv_obj_t *tondo(lv_obj_t *p, int d, const lv_font_t *f, const char *ico, lv_event_cb_t cb)
{
	lv_obj_t *o = base(p);
	lv_obj_set_size(o, d, d);
	lv_obj_set_style_radius(o, LV_RADIUS_CIRCLE, 0);
	lv_obj_set_style_bg_color(o, C(0xFFFFFF), 0);
	lv_obj_set_style_bg_opa(o, 22, 0);
	lv_obj_t *i = etichetta(o, f, C_TXT, ico);
	lv_obj_center(i);
	if (cb) { lv_obj_add_flag(o, LV_OBJ_FLAG_CLICKABLE); lv_obj_add_event_cb(o, cb, LV_EVENT_CLICKED, NULL); }
	return o;
}

static void stile_cursore(lv_obj_t *s)
{
	lv_obj_set_style_bg_color(s, C(0xFFFFFF), LV_PART_MAIN);
	lv_obj_set_style_bg_opa(s, 30, LV_PART_MAIN);
	lv_obj_set_style_radius(s, 12, LV_PART_MAIN);
	lv_obj_add_style(s, &st_acc_ind, LV_PART_INDICATOR);
	lv_obj_set_style_radius(s, 12, LV_PART_INDICATOR);
	lv_obj_set_style_bg_color(s, C(0xFFFFFF), LV_PART_KNOB);
	lv_obj_set_style_bg_opa(s, LV_OPA_COVER, LV_PART_KNOB);
	lv_obj_set_style_pad_all(s, 5, LV_PART_KNOB);
	lv_obj_set_style_bg_opa(s, 12, LV_PART_MAIN | LV_STATE_DISABLED);
	lv_obj_set_style_bg_opa(s, 60, LV_PART_INDICATOR | LV_STATE_DISABLED);
	lv_obj_set_style_bg_opa(s, LV_OPA_TRANSP, LV_PART_KNOB | LV_STATE_DISABLED);
}

static lv_obj_t *barra(lv_obj_t *p, int w, int h, uint32_t col)
{
	lv_obj_t *b = lv_bar_create(p);
	lv_obj_set_size(b, w, h);
	lv_obj_set_style_bg_color(b, C(0xFFFFFF), LV_PART_MAIN);
	lv_obj_set_style_bg_opa(b, 26, LV_PART_MAIN);
	lv_obj_set_style_bg_color(b, C(col), LV_PART_INDICATOR);
	lv_obj_set_style_radius(b, h / 2, LV_PART_MAIN);
	lv_obj_set_style_radius(b, h / 2, LV_PART_INDICATOR);
	lv_bar_set_range(b, 0, 100);
	lv_obj_remove_flag(b, LV_OBJ_FLAG_CLICKABLE);
	return b;
}

static lv_obj_t *pillola(lv_obj_t *p, uint32_t col, const char *t)
{
	lv_obj_t *o = base(p);
	lv_obj_set_size(o, LV_SIZE_CONTENT, 28);
	lv_obj_set_style_pad_hor(o, 12, 0);
	lv_obj_set_style_radius(o, 14, 0);
	lv_obj_set_style_bg_color(o, C(col), 0);
	lv_obj_set_style_bg_opa(o, 40, 0);
	lv_obj_t *l = etichetta(o, &f_s16, col, t);
	lv_obj_center(l);
	return o;
}

/* aggiorna un'etichetta solo se il testo cambia: ogni set_text la ridisegna */
static void testo_crudo(lv_obj_t *l, const char *t)   /* gia' tradotto, o da non tradurre */
{
	if (strcmp(lv_label_get_text(l), t)) (lv_label_set_text)(l, t);
}

static void testo(lv_obj_t *l, const char *t) { testo_crudo(l, T(t)); }

static void testo_fmt(lv_obj_t *l, const char *fmt, ...)
{
	char b[256];
	va_list ap;
	va_start(ap, fmt);
	vsnprintf(b, sizeof b, T(fmt), ap);
	va_end(ap);
	testo_crudo(l, b);
}

static void mostra(lv_obj_t *o, int si)
{
	if (si == lv_obj_has_flag(o, LV_OBJ_FLAG_HIDDEN)) { if (si) lv_obj_remove_flag(o, LV_OBJ_FLAG_HIDDEN); else lv_obj_add_flag(o, LV_OBJ_FLAG_HIDDEN); }
}

static void abilita(lv_obj_t *o, int si)
{
	if (si == lv_obj_has_state(o, LV_STATE_DISABLED)) { if (si) lv_obj_remove_state(o, LV_STATE_DISABLED); else lv_obj_add_state(o, LV_STATE_DISABLED); }
}

/* "acceso da" breve: 19 g, 5 h, 12 min */
static void durata(char *b, size_t n, int s)
{
	if (s >= 86400) snprintf(b, n, T("%d g"), s / 86400);
	else if (s >= 3600) snprintf(b, n, T("%d h"), s / 3600);
	else snprintf(b, n, T("%d min"), s / 60);
}

static const char *nome_pc(void) { return S.pc_nome[0] ? S.pc_nome : "PC"; }
static const char *nome_srv(void) { return S.srv_nome[0] ? S.srv_nome : "Server"; }

/* ------------------------------------------------------------ finestre modali */
#include <stdlib.h>
static char mod_az[32], mod_id[96], mod_val[32];

static void chiudi_modale(lv_event_t *e) { (void)e; if (modale) { lv_obj_delete(modale); modale = NULL; } }

static void conferma_modale(lv_event_t *e)
{
	deck_comando(mod_az, mod_id, mod_val);
	if (!strncmp(mod_az, "guest_", 6)) ui_avviso("Richiesta inviata");
	chiudi_modale(e);
}

static void fuori_modale(lv_event_t *e)
{
	if (lv_event_get_target(e) == modale) chiudi_modale(e);   /* tocco sul velo, non sulla scheda */
}

static lv_obj_t *pulsante(lv_obj_t *p, int w, int h, uint32_t col, lv_opa_t opa, uint32_t col_txt, const char *t)
{
	lv_obj_t *b = base(p);
	lv_obj_set_size(b, w, h);
	lv_obj_add_flag(b, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_set_style_radius(b, h / 2, 0);
	lv_obj_set_style_bg_color(b, C(col), 0);
	lv_obj_set_style_bg_opa(b, opa, 0);
	lv_obj_t *l = etichetta(b, &f_s20, col_txt, t);
	lv_obj_center(l);
	return b;
}

static lv_obj_t *apri_modale(const char *tit, const char *msg, int w)
{
	chiudi_modale(NULL);
	modale = base(lv_layer_top());
	lv_obj_set_size(modale, 1024, 600);
	lv_obj_set_style_bg_color(modale, C(0x000000), 0);
	lv_obj_set_style_bg_opa(modale, 170, 0);
	lv_obj_add_flag(modale, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_USER_1);   /* USER_1: un velo, non si accende */
	lv_obj_add_event_cb(modale, fuori_modale, LV_EVENT_CLICKED, NULL);
	lv_obj_t *c = scheda(modale, w, LV_SIZE_CONTENT);    /* di vetro anche lei */
	lv_obj_add_flag(c, LV_OBJ_FLAG_USER_2);               /* sopra a copertine e giochi: il vetro piccolo */
	lv_obj_center(c);
	lv_obj_set_style_pad_all(c, 28, 0);
	lv_obj_set_flex_flow(c, LV_FLEX_FLOW_COLUMN);
	lv_obj_set_style_pad_row(c, 14, 0);
	lv_obj_add_flag(c, LV_OBJ_FLAG_CLICKABLE);   /* i tocchi sulla scheda non chiudono */
	etichetta(c, &f_s26, C_TXT, tit);
	if (msg) {
		lv_obj_t *m = etichetta(c, &f_r20, C_TXT2, msg);
		lv_obj_set_width(m, w - 56);
		lv_label_set_long_mode(m, LV_LABEL_LONG_WRAP);
	}
	return c;
}

static void conferma(const char *tit, const char *msg, const char *az, const char *id, const char *val, uint32_t col, const char *ok)
{
	lv_obj_t *c = apri_modale(tit, msg, 560);
	snprintf(mod_az, sizeof mod_az, "%s", az);
	snprintf(mod_id, sizeof mod_id, "%s", id);
	snprintf(mod_val, sizeof mod_val, "%s", val);
	lv_obj_t *riga = base(c);
	lv_obj_set_size(riga, 504, 60);
	lv_obj_set_flex_flow(riga, LV_FLEX_FLOW_ROW);
	lv_obj_set_flex_align(riga, LV_FLEX_ALIGN_END, LV_FLEX_ALIGN_CENTER, LV_FLEX_ALIGN_CENTER);
	lv_obj_set_style_pad_column(riga, 12, 0);
	lv_obj_t *a = pulsante(riga, 150, 52, 0xFFFFFF, 26, C_TXT, "Annulla");
	lv_obj_add_event_cb(a, chiudi_modale, LV_EVENT_CLICKED, NULL);
	lv_obj_t *b = pulsante(riga, 170, 52, col, LV_OPA_COVER, 0x0B1020, ok);
	lv_obj_add_event_cb(b, conferma_modale, LV_EVENT_CLICKED, NULL);
}

/* stato vuoto o di errore, al centro di una pagina */
static lv_obj_t *vuoto(lv_obj_t *p, const char *ico, uint32_t col, const char *tit, const char *msg)
{
	lv_obj_t *c = scheda(p, PAG_W, 300);
	lv_obj_t *i = etichetta(c, &i_72, col, ico);
	lv_obj_align(i, LV_ALIGN_TOP_MID, 0, 18);
	lv_obj_t *t = etichetta(c, &f_s26, C_TXT, tit);
	lv_obj_align(t, LV_ALIGN_TOP_MID, 0, 120);
	lv_obj_t *m = etichetta(c, &f_r20, C_TXT2, msg);
	lv_obj_set_width(m, 720);
	lv_obj_set_style_text_align(m, LV_TEXT_ALIGN_CENTER, 0);
	lv_label_set_long_mode(m, LV_LABEL_LONG_WRAP);
	lv_obj_align(m, LV_ALIGN_TOP_MID, 0, 166);
	return c;
}

/* ------------------------------------------------------------ animazioni */
static void anim_y(void *o, int32_t v) { lv_obj_set_style_translate_y(o, v, 0); }
static void anim_img_opa(void *o, int32_t v) { lv_obj_set_style_image_opa(o, v, 0); }

static void entra(lv_obj_t *o, int dy, int ms)
{
	lv_anim_t a;
	lv_anim_init(&a);
	lv_anim_set_var(&a, o);
	lv_anim_set_values(&a, dy, 0);
	lv_anim_set_duration(&a, ms);
	lv_anim_set_path_cb(&a, lv_anim_path_ease_out);
	lv_anim_set_exec_cb(&a, anim_y);
	lv_anim_start(&a);
}

/* un'immagine che appare in dissolvenza (fusione diretta dei pixel, niente layer) */
static void fine_dissolvi(lv_anim_t *a)
{
	/* lo sfondo di prima, ora coperto del tutto, non va piu' disegnato */
	lv_obj_t *sotto = a->var == sfondo[0] ? sfondo[1] : sfondo[0];
	lv_obj_add_flag(sotto, LV_OBJ_FLAG_HIDDEN);
}

static void dissolvi(lv_obj_t *img, int ms)
{
	lv_anim_t a;
	lv_anim_init(&a);
	lv_anim_set_var(&a, img);
	lv_anim_set_values(&a, 0, 255);
	lv_anim_set_duration(&a, ms);
	lv_anim_set_path_cb(&a, lv_anim_path_ease_out);
	lv_anim_set_exec_cb(&a, anim_img_opa);
	lv_anim_set_completed_cb(&a, fine_dissolvi);
	lv_anim_start(&a);
}

static int ha_azione(lv_obj_t *o)
{
	for (uint32_t i = 0; i < lv_obj_get_event_count(o); i++) {
		uint32_t f = lv_obj_get_event_dsc(o, i)->filter;
		if (f == LV_EVENT_CLICKED || f == LV_EVENT_SHORT_CLICKED) return 1;
	}
	return 0;
}

/* effetto pressione su chi ha un'azione: pannelli, aree che scorrono e veli non devono accendersi */
static void premibili(lv_obj_t *o)
{
	if (ha_azione(o) && !lv_obj_has_flag(o, LV_OBJ_FLAG_USER_1))
		lv_obj_add_style(o, &st_premuto, LV_STATE_PRESSED);
	uint32_t n = lv_obj_get_child_count(o);
	for (uint32_t i = 0; i < n; i++) premibili(lv_obj_get_child(o, i));
}

/* ------------------------------------------------------------ accento e sfondo dalla copertina */
static void imposta_accento(uint32_t c)
{
	if (c == acc) return;
	acc = c;
	lv_style_set_bg_color(&st_carta, lv_color_mix(C(c), C(C_CARD), 20));
	lv_obj_report_style_change(&st_carta);
	lv_style_set_bg_color(&st_acc_bg, C(c));
	lv_style_set_text_color(&st_acc_txt, C(c));
	lv_style_set_bg_color(&st_acc_ind, C(c));
	lv_style_set_bg_color(&st_acc_tinta, C(c));
	lv_obj_report_style_change(&st_acc_bg);
	lv_obj_report_style_change(&st_acc_txt);
	lv_obj_report_style_change(&st_acc_ind);
	lv_obj_report_style_change(&st_acc_tinta);
}

static void imposta_sfondo(const char *k)
{
	static char attuale[24];
	if (!strcmp(attuale, k)) return;
	const lv_image_dsc_t *d = deck_immagine(k);
	if (k[0] && !d) return;                       /* non ancora arrivata: riprovo al prossimo aggiornamento */
	snprintf(attuale, sizeof attuale, "%s", k);
	if (!d) {                                     /* niente copertina: torna il gradiente dello schermo */
		mostra(sfondo[0], 0);
		mostra(sfondo[1], 0);
		return;
	}
	/* il nuovo sfondo entra sopra il vecchio in dissolvenza */
	sfondo_su ^= 1;
	lv_obj_t *n = sfondo[sfondo_su];
	lv_obj_move_to_index(n, 1);
	lv_image_set_src(n, d);
	lv_obj_set_style_image_opa(n, 0, 0);
	mostra(n, 1);
	dissolvi(n, 420);
}

/* ------------------------------------------------------------ navigazione */
/* solo cio' che e' configurato: luci, server e IA dipendono da servizi che si possono non avere */
/* chiave della pagina per Opzioni e deckd ("" = non si toglie dalla dock) */
static const char *CHIAVE_PAG[N_PAGINE] = { "", "audio", "luci", "server", "pc", "app", "giochi", "podcast", "ia", "schermi", "", "" };

static int nascosta(int p)
{
	if (p == P_AUDIO || p == P_DETT || p == P_PC) return 1;   /* player allargato e dettaglio dai riquadri; i PC stanno in "Computer e server" */
	if (!CHIAVE_PAG[p][0]) return 0;
	const char *s = S.dock_nascoste, *k = CHIAVE_PAG[p];
	size_t n = strlen(k);
	for (const char *q = strstr(s, k); q; q = strstr(q + 1, k))
		if ((q == s || q[-1] == ',') && (q[n] == ',' || !q[n])) return 1;
	return 0;
}

static int configurata(int p)
{
	if (nascosta(p)) return 0;
	return p == P_LUCI ? S.luci_conf : p == P_SERVER ? S.srv_conf || S.n_pc : p == P_IA ? S.ia_conf : p == P_GIOCHI || p == P_PODCAST ? S.desktop : 1;
}

/* dock: in alto ora e rete, le pagine al centro, Casa in fondo */
static void disponi_dock(void)
{
	static int era = -1;
	int c = 0;
	for (int i = 0; i < N_PAGINE; i++) c |= configurata(i) << i;
	if (c == era) return;
	era = c;
	int n = 0;
	for (int i = 0; i < N_PAGINE; i++) n += i != P_CASA && (c >> i & 1);
	int passo = n > 7 ? 50 : 52;                 /* stretti al centro: si staccano da ora e rete in alto e da Casa in basso */
	for (int i = 0, y = (DOCK_H - n * passo + passo - 52) / 2 + (n > 7 ? 4 : 0); i < N_PAGINE; i++) {
		if (i == P_CASA) { lv_obj_set_pos(nav_btn[i], 10, DOCK_H - 64); continue; }
		mostra(nav_btn[i], c >> i & 1);
		if (c >> i & 1) { lv_obj_set_pos(nav_btn[i], 10, y); y += passo; }
	}
	if (!configurata(pagina)) ui_mostra_pagina(P_CASA);
}

static void aggiorna_nav(void)
{
	for (int i = 0; i < N_PAGINE; i++) {
		int a = (i == pagina), acceso = a || (i == P_CASA && pagina == P_AUDIO) || (pagina == P_DETT && i == dett_da);   /* il player allargato e' Casa */
		lv_obj_remove_style(nav_btn[i], &st_acc_tinta, 0);
		if (acceso) lv_obj_add_style(nav_btn[i], &st_acc_tinta, 0);
		accenta(nav_ico[i], acceso, C_TXT2);
		mostra(pag[i], a);
	}
	testo_crudo(titolo, PIENA[pagina] ? "" : pagina == P_DETT ? dett_tit : T(TITOLI[pagina]));
	mostra(dett_via, pagina == P_DETT && !dett_radice);
	mostra(ap_mod_btn, pagina == P_APP && S.collegato);
	if (pagina != P_APP && ap_modifica) { ap_modifica = 0; testo(lv_obj_get_child(ap_mod_btn, 0), "Modifica"); }
	mostra(dett_img, pagina == P_DETT && dett_logo);
	lv_obj_set_x(dett_img, PAG_X + (dett_radice ? 4 : 62));
	lv_obj_set_x(titolo, PAG_X + (pagina == P_DETT && !dett_radice ? 62 : 4) + (pagina == P_DETT && dett_logo ? 56 : 0));
}

static void su_nav(lv_event_t *e) { ui_mostra_pagina((int)(intptr_t)lv_event_get_user_data(e)); }

int ui_num_pagine(void) { return N_PAGINE; }
const char *ui_nome_pagina(int n) { return NOMI[n]; }

static void sfondo_pagina(void);    /* ui_pagine.c */
void ui_mostra_pagina(int n)
{
	if (n < 0 || n >= N_PAGINE) return;
	if (n == P_PC) n = P_SERVER;          /* i computer stanno in "Computer e server" */
	if (n == P_GIOCHI) { ui_finestra_apri("giochi:", "Giochi"); return; }   /* la libreria la descrive deckd */
	if (n == P_PODCAST) { ui_finestra_apri("podcast:", "Podcast"); return; }
	int prima = pagina;
	ui_video_solo(0);
	pagina = n;
	if (prima == P_DETT && n != P_DETT) ui_finestra_chiudi();   /* uscendo dal dettaglio, deckd smette di mandarlo */
	ui_app_chiudi();          /* la dock fa uscire da un'app web */
	aggiorna_nav();
	sfondo_pagina();
	if (n != prima) entra(pag[n], 12, 160);
}

#include "ui_pagine.c"
