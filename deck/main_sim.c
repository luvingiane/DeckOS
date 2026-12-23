/* Simulatore sul PC: legge un'istantanea registrata da deckd (dati veri) e salva le pagine come PPM.
 * Uso: deck-sim istantanea.bin [prefisso]  — vedi registra.py */
#include "lvgl/lvgl.h"
#include "model.h"
#include "proto.h"
#include "vetro_video.h"
#include <stdio.h>
#include <sys/stat.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define W 1024
#define H 600
static uint32_t fb[W * H];
static uint32_t buf[W * H];
static uint32_t t_ms;
static stato_t S;
static int ricevuta;

static uint32_t tick(void) { return t_ms; }

static void flush(lv_display_t *d, const lv_area_t *a, uint8_t *px)
{
	uint32_t *p = (uint32_t *)px;
	for (int y = a->y1; y <= a->y2; y++)
		for (int x = a->x1; x <= a->x2; x++) fb[y * W + x] = *p++;
	lv_display_flush_ready(d);
}

void deck_comando(const char *a, const char *i, const char *v) { if (!ui_wifi_comando(a, i, v)) printf("COMANDO %s %s %s\n", a, i, v); }
void proto_istantanea(const stato_t *n) { S = *n; ricevuta = 1; }

void deck_sveglia(void) { }
void proto_chiave(const char *h) { (void)h; }
void proto_indirizzi(const char *l) { (void)l; }
void proto_sfida(const char *n) { (void)n; }
static void avanza(int ms) { for (int i = 0; i < ms; i += 10) { t_ms += 10; lv_timer_handler(); } }

/* col video sotto: fonde come fa l'hardware. SOTTO = file con 1024x576 pixel BGRA */
static const char *sotto;
static void fondi(void)
{
	static uint32_t v[1024 * 576];
	FILE *f = fopen(sotto, "rb");
	int r[4];
	if (!f) return;
	if (fread(v, 4, 1024 * 576, f)) {}
	fclose(f);
	lv_area_t a = { 0, 0, W - 1, H - 1 };
	ui_video_posto(r);
	int tw = LV_MAX(r[2], r[3] * 16 / 9), fu = (tw - r[2]) / 2;
	ui_video_velo(fb, &a);
	{	/* il vetro, un canale alla volta */
		static uint8_t p[1024 * 576];
		lv_area_t ar[10]; vv_zona_t z[10];
		int n = ui_video_vetri(ar, 10);
		for (int i = 0; i < n; i++) z[i] = (vv_zona_t){ (ar[i].x1 - r[0] + fu) * 1024 / tw, (ar[i].y1 - r[1]) * 576 / r[3], (ar[i].x2 - r[0] + fu) * 1024 / tw, (ar[i].y2 - r[1]) * 576 / r[3], 24 };
		for (int c = 0; c < 24; c += 8) {
			for (int i = 0; i < 1024 * 576; i++) p[i] = v[i] >> c;
			vv_piano(p, 1024, 576, 16, z, n);
			for (int i = 0; i < 1024 * 576; i++) v[i] = (v[i] & ~(255u << c)) | (uint32_t)p[i] << c;
		}
	}
	for (int i = 0; i < W * H; i++) {
		int x = i % W - r[0], y = i / W - r[1];
		uint32_t s = x >= 0 && y >= 0 && x < r[2] && y < r[3] ? v[y * 576 / r[3] * 1024 + (x + fu) * 1024 / tw] : 0, o = 0, k = 255 - (fb[i] >> 24);
		for (int c = 0; c < 24; c += 8) { uint32_t t = (fb[i] >> c & 255) + (s >> c & 255) * k / 255; o |= (t > 255 ? 255 : t) << c; }
		fb[i] = o;
	}
}

static void salva(const char *nome)
{
	lv_obj_invalidate(lv_screen_active());
	avanza(700);
	lv_refr_now(NULL);
	if (sotto) fondi();
	char f[160];
	snprintf(f, sizeof f, "shot/%s.ppm", nome);
	mkdir("shot", 0755);
	FILE *o = fopen(f, "wb");
	if (!o) { perror(f); exit(1); }
	fprintf(o, "P6\n%d %d\n255\n", W, H);
	for (int i = 0; i < W * H; i++) { uint32_t c = fb[i]; fputc((c >> 16) & 255, o); fputc((c >> 8) & 255, o); fputc(c & 255, o); }
	fclose(o);
	printf("salvata %s\n", f);
}

int main(int argc, char **argv)
{
	const char *file = argc > 1 ? argv[1] : "istantanea.bin";
	const char *pre = argc > 2 ? argv[2] : "";
	lv_init();
	lv_tick_set_cb(tick);
	lv_display_t *d = lv_display_create(W, H);
	lv_display_set_color_format(d, LV_COLOR_FORMAT_XRGB8888);
	lv_display_set_buffers(d, buf, NULL, sizeof buf, LV_DISPLAY_RENDER_MODE_PARTIAL);
	lv_display_set_flush_cb(d, flush);

	FILE *f = fopen(file, "rb");
	if (!f) { perror(file); return 1; }
	static char b[1 << 16];
	size_t n;
	while ((n = fread(b, 1, sizeof b, f)) > 0)
		if (proto_dati(b, n) < 0) { fprintf(stderr, "istantanea non valida\n"); return 1; }
	fclose(f);
	if (!ricevuta) { fprintf(stderr, "nessuna istantanea completa\n"); return 1; }

	lingua_imposta(getenv("LINGUA"));
	ui_casa_disposizione(getenv("CASA"));
	ui_crea();
	ui_aggiorna(&S);
	/* spettro finto, solo per vedere l'aspetto */
	uint8_t v[48];
	for (int i = 0; i < 48; i++) v[i] = 210 - i * 3 - (i * 37 % 60);
	if (S.in_riproduzione) ui_spettro(v, 48);
	avanza(600);
	if (getenv("BENCH")) { /* ridisegno completo ripetuto, per perf */
		for (int k = 0; k < 400; k++) { ui_mostra_pagina(k % ui_num_pagine()); lv_obj_invalidate(lv_screen_active()); lv_refr_now(NULL); }
		return 0;
	}
	char nome[64];
	if (getenv("MONITOR")) {        /* piu' monitor finti, per la pagina Schermi */
		const char *n[] = { "27E40", "LG UltraGear", "Dell U2723QE" };
		S.n_mon = 3; S.monitor_ok = 1;
		for (int i = 0; i < 3; i++) { snprintf(S.mon[i].id, sizeof S.mon[i].id, "display%d", i); snprintf(S.mon[i].nome, sizeof S.mon[i].nome, "%s", n[i]); S.mon[i].lum = 30 + 25 * i; }
		ui_aggiorna(&S);
	}
	for (int i = 0; i < ui_num_pagine(); i++) {
		ui_mostra_pagina(i);
		snprintf(nome, sizeof nome, "%s%d-%s", pre, i, ui_nome_pagina(i));
		salva(nome);
	}
	ui_opzioni_in_fondo();
	snprintf(nome, sizeof nome, "%sx-opzioni-fondo", pre);
	salva(nome);
	/* finestra di gestione */
	char fin[300];
	snprintf(fin, sizeof fin, "%s.fin", file);
	if ((f = fopen(fin, "rb"))) {
		ui_mostra_pagina(3);
		char k[80] = "", riga[4096];
		while (fgets(riga, sizeof riga, f)) sscanf(riga, "DF\t%79s", k);
		rewind(f);
		ui_finestra_apri(k, "");
		while ((n = fread(b, 1, sizeof b, f)) > 0) proto_dati(b, n);
		fclose(f);
		snprintf(nome, sizeof nome, "%sx-finestra", pre);
		salva(nome);
	}
	if (getenv("WIFI_DIR")) {   /* finestra WiFi dai file di /bin/wifi copiati dal box */
		ui_mostra_pagina(0); ui_wifi_apri(); avanza(400);
		snprintf(nome, sizeof nome, "%sx-wifi", pre); salva(nome);
		ui_wifi_comando("wifi_nuova", getenv("WIFI_NUOVA") ? getenv("WIFI_NUOVA") : "", "1"); avanza(400);
		snprintf(nome, sizeof nome, "%sx-wifi-password", pre); salva(nome);
		ui_finestra_chiudi(); }
	/* Discord: chiamata in corso e in arrivo (finti) */
	S.voce = 1; S.voce_da = time(NULL) - 754; S.voce_muto = 1;
	snprintf(S.voce_canale, sizeof S.voce_canale, "Generale"); snprintf(S.voce_luogo, sizeof S.voce_luogo, "Server di prova");
	static const char *P[] = { "Sam", "Àlice", "Bruno", "Carla", "Dario", "Elena", "Fabio" };
	S.n_pers = 7;
	for (int i = 0; i < 7; i++) { snprintf(S.pers[i].nome, 48, "%s", P[i]); S.pers[i].parla = i == 1; S.pers[i].muto = i == 0; }
	ui_finestra_chiudi();
	ui_mostra_pagina(0);
	ui_aggiorna(&S);
	snprintf(nome, sizeof nome, "%sx-chiamata", pre);
	salva(nome);
	snprintf(S.arr_id, sizeof S.arr_id, "123"); snprintf(S.arr_nome, sizeof S.arr_nome, "Àlice");
	ui_aggiorna(&S);
	snprintf(nome, sizeof nome, "%sx-in-arrivo", pre);
	salva(nome);
	S.arr_id[0] = 0;
	if (getenv("DETTAGLIO")) {      /* righe D... a tab in un file (prima la DET): la pagina di dettaglio */
		S.arr_id[0] = 0; S.voce = 0; ui_aggiorna(&S); avanza(300);
		FILE *fd = fopen(getenv("DETTAGLIO"), "r");
		char r[1024], *c[10], k[64] = "";
		int primo = 1;
		while (fd && fgets(r, sizeof r, fd)) {
			r[strcspn(r, "\n")] = 0;
			int n = 0;
			for (char *p = r; p && n < 10; ) { c[n++] = p; p = strchr(p, '\t'); if (p) *p++ = 0; }
			if (primo) { snprintf(k, sizeof k, "%s", c[1]); ui_finestra_apri(k, n > 2 ? c[2] : ""); primo = 0; }
			ui_finestra_riga(c, n);
		}
		if (fd) fclose(fd);
		char *f[] = { "DF", k };
		ui_finestra_riga(f, 2);
		avanza(400); snprintf(nome, sizeof nome, "%sx-dettaglio", pre); salva(nome);
		ui_prova_scorri(); avanza(3500); snprintf(nome, sizeof nome, "%sx-dettaglio2", pre); salva(nome);
	}
	if (getenv("GIOCO")) { S.titolo[0] = 0; S.in_riproduzione = 0; S.voce = S.n_pers = 0; snprintf(S.gioco, sizeof S.gioco, "%s", getenv("GIOCO")); snprintf(S.gioco_perf, sizeof S.gioco_perf, "CPU 45%% 61 °C · GPU 80%% 67 °C · 60 fps"); S.gioco_da = time(NULL) - 4980; S.gioco_min = 5466;
		ui_mostra_pagina(0); ui_aggiorna(&S); snprintf(nome, sizeof nome, "%sx-gioco", pre); salva(nome);
		snprintf(S.titolo, sizeof S.titolo, "Brano di prova"); snprintf(S.artista, sizeof S.artista, "Artista"); S.in_riproduzione = 1; S.voce = 1; S.voce_da = time(NULL) - 300; S.n_pers = 3;
		ui_aggiorna(&S); snprintf(nome, sizeof nome, "%sx-gioco-musica", pre); salva(nome); S.voce = S.n_pers = 0; }
	if (getenv("PIP")) { S.voce = S.n_pers = 0; snprintf(S.titolo, sizeof S.titolo, "%s", getenv("PIP")); snprintf(S.artista, sizeof S.artista, "Canale di prova"); S.album[0] = 0; snprintf(S.player, sizeof S.player, "Zen"); S.in_riproduzione = 1;
		snprintf(S.pip, sizeof S.pip, "{x}");
		for (int p = 0; p < 2; p++) { ui_mostra_pagina(p); ui_aggiorna(&S); sotto = getenv("SOTTO"); snprintf(nome, sizeof nome, "%sx-pip%d", pre, p); salva(nome); sotto = NULL; }
		ui_video_solo(1); sotto = getenv("SOTTO"); snprintf(nome, sizeof nome, "%sx-pip-solo", pre); salva(nome); sotto = NULL; ui_video_solo(0);
		S.pip[0] = 0; }
	if (S.n_lettori > 1) { ui_mostra_pagina(0); ui_aggiorna(&S); ui_prova_lettori(1); avanza(300); snprintf(nome, sizeof nome, "%sx-lettori", pre); salva(nome); ui_prova_lettori(0); avanza(300); }
	if (S.n_uscite > 1) { ui_mostra_pagina(0); ui_aggiorna(&S); ui_prova_uscite(); avanza(300); snprintf(nome, sizeof nome, "%sx-uscite", pre); salva(nome); ui_prova_lettori(0); avanza(300); }
	/* il PC si spegne: modalità ridotta */
	S.collegato = 0;
	ui_aggiorna(&S);
	ui_mostra_pagina(0);
	snprintf(nome, sizeof nome, "%sx-pc-spento-casa", pre);
	salva(nome);
	ui_mostra_pagina(3);
	snprintf(nome, sizeof nome, "%sx-pc-spento-server", pre);
	salva(nome);
	return 0;
}
