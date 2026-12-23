/* Deck sul box: framebuffer, touch, collegamento con deckd sul PC, luminosità e spegnimento. */
#include "lvgl/lvgl.h"
#include "model.h"
#include "proto.h"
#include "jpeg_c906.h"
#include "strato_video.h"
#include "vetro_video.h"
#include <arpa/inet.h>
#include <errno.h>
#include <signal.h>
#include <ucontext.h>
#include <fcntl.h>
#include <poll.h>
#include <linux/fb.h>
#include <linux/input.h>
#include <netinet/in.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <sys/reboot.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <time.h>
#include <unistd.h>

#include "sha256.h"

#define SERVER_IP "192.168.7.1"
#define SERVER_PORTA 8765
#define BL "/sys/class/backlight/backlight/"

static stato_t S;
static int sock = -1;
static uint32_t ultimo_dato, prossimo_tentativo;
static int schermo_spento, lum_attuale = -1;
static int dillo_schermo;      /* deckd manda lo spettro solo a schermo acceso */
/* collegamento: prima il cavo (192.168.7.1), poi i deckd raggiungibili dal WiFi (riga DECKD, in /tmp/deck.indirizzi) */
static int su_wifi, candidato, forza_wifi;
static int corrente = -1, sonda;          /* candidato del collegamento attivo (0 = cavo); prossimo migliore da provare */
static int tent_fd = -1, tent_i;          /* collegamento in corso, senza fermare l'interfaccia */
static uint32_t tent_t0;
static char ip_locale[24] = "192.168.7.2";
static uint32_t prova_cavo;
static lv_obj_t *velo;   /* copre lo schermo spento: il primo tocco riaccende e non preme niente */

static uint32_t tick_ms(void)
{
	struct timespec t;
	clock_gettime(CLOCK_MONOTONIC, &t);
	return t.tv_sec * 1000 + t.tv_nsec / 1000000;
}

/* ------------------------------------------------------------ retroilluminazione */
static void scrivi_lum(int perc)
{
	if (perc == lum_attuale) return;
	int max = 100;
	FILE *f = fopen(BL "max_brightness", "r");
	if (f) { if (fscanf(f, "%d", &max) != 1) max = 100; fclose(f); }
	f = fopen(BL "brightness", "w");
	if (f) { fprintf(f, "%d\n", perc * max / 100); fclose(f); }
	if (!perc != !lum_attuale || lum_attuale < 0) dillo_schermo = 1;
	lum_attuale = perc;
}

static void sveglia(lv_event_t *e)
{
	(void)e;
	schermo_spento = 0;
	if (velo) { lv_obj_delete(velo); velo = NULL; }
	scrivi_lum(S.lum_box ? S.lum_box : 80);
	lv_display_trigger_activity(NULL);
}

static void spegni_schermo(void)
{
	if (schermo_spento) return;
	schermo_spento = 1;
	scrivi_lum(0);
	velo = lv_obj_create(lv_layer_sys());
	lv_obj_remove_style_all(velo);
	lv_obj_set_size(velo, 1024, 600);
	lv_obj_set_style_bg_color(velo, lv_color_hex(0), 0);
	lv_obj_set_style_bg_opa(velo, LV_OPA_COVER, 0);
	lv_obj_add_flag(velo, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_add_event_cb(velo, sveglia, LV_EVENT_PRESSED, NULL);
}

void deck_sveglia(void) { if (schermo_spento) sveglia(NULL); else lv_display_trigger_activity(NULL); }

/* ------------------------------------------------------------ comandi */
static void invia(const char *riga)
{
	if (sock < 0) return;
	size_t n = strlen(riga), off = 0;
	while (off < n) {
		ssize_t k = send(sock, riga + off, n - off, MSG_NOSIGNAL);
		if (k <= 0) { if (errno == EAGAIN) { usleep(2000); continue; } close(sock); sock = -1; return; }
		off += k;
	}
}

void deck_comando(const char *az, const char *id, const char *val)
{
	if (ui_wifi_comando(az, id, val)) return;
	if (!strcmp(az, "lum_box")) { S.lum_box = atoi(val); scrivi_lum(S.lum_box); }
	if (!strcmp(az, "spegnimento")) S.spegnimento_s = atoi(val);
	if (!strcmp(az, "schermo_spento")) { spegni_schermo(); return; }
	if (!strcmp(az, "riavvia_box")) { sync(); reboot(RB_AUTOBOOT); return; }
	char b[256];
	snprintf(b, sizeof b, "C\t%s\t%s\t%s\n", az, id, val);
	invia(b);
}

/* ------------------------------------------------------------ collegamento */
static void video_via(void);
static char disp_letta[8];     /* la disposizione di Casa con cui e' partito il deck */

/* chiave e indirizzi arrivano solo dal cavo: restano in RAM (in futuro sulla SD), file leggibili solo da root */
static void salva_file(const char *p, const char *t)
{
	char tmp[64];
	snprintf(tmp, sizeof tmp, "%s.n", p);
	int fd = open(tmp, O_WRONLY | O_CREAT | O_TRUNC, 0600);
	if (fd < 0) return;
	ssize_t k = write(fd, t, strlen(t));
	close(fd);
	if (k == (ssize_t)strlen(t)) rename(tmp, p);
}

void proto_chiave(const char *hex) { if (strlen(hex) == 64) salva_file("/tmp/deck.chiave", hex); }
void proto_indirizzi(const char *lista) { salva_file("/tmp/deck.indirizzi", lista); }

/* dal WiFi deckd chiede di dimostrare la chiave: HMAC-SHA256(chiave, numero) */
void proto_sfida(const char *numero)
{
	char hex[80] = "", riga[96];
	uint8_t k[32], h[32];
	FILE *f = fopen("/tmp/deck.chiave", "r");
	if (!f || !fgets(hex, sizeof hex, f) || strlen(hex) < 64) { if (f) fclose(f); return; }
	fclose(f);
	for (int i = 0; i < 32; i++) { unsigned x; sscanf(hex + 2 * i, "%2x", &x); k[i] = (uint8_t)x; }
	hmac_sha256(k, 32, numero, strlen(numero), h);
	int n = snprintf(riga, sizeof riga, "RISPOSTA\t");
	for (int i = 0; i < 32; i++) n += snprintf(riga + n, sizeof riga - n, "%02x", h[i]);
	snprintf(riga + n, sizeof riga - n, "\n");
	invia(riga);
	memset(k, 0, sizeof k);
	dillo_schermo = 1;
}

/* il candidato i: 0 = cavo, poi gli indirizzi "ip:porta" del file; 0 se non c'e' */
static int indirizzo(int i, char *ip, int *porta)
{
	if (i == 0) { snprintf(ip, 24, "%s", SERVER_IP); *porta = SERVER_PORTA; return 1; }
	char l[512] = "";
	FILE *f = fopen("/tmp/deck.indirizzi", "r");
	if (!f) return 0;
	if (!fgets(l, sizeof l, f)) l[0] = 0;
	fclose(f);
	char *p = l;
	for (int k = 1; p && *p; k++) {
		char *v = strchr(p, ',');
		if (v) *v++ = 0;
		if (k == i) return sscanf(p, "%23[0-9.]:%d", ip, porta) == 2;
		p = v;
	}
	return 0;
}

void proto_istantanea(const stato_t *n)
{
	static char disp[8] = "riga";
	if (disp_letta[0]) { snprintf(disp, sizeof disp, "%s", disp_letta); disp_letta[0] = 0; }   /* quella con cui e' partito: prima del confronto */
	int lingua = n->lingua[0] && strcmp(n->lingua, lingua_attuale()), casa = n->casa_disp[0] && strcmp(n->casa_disp, disp);
	if (lingua || casa) {
		/* le pagine si costruiscono all'avvio: per cambiare lingua o disposizione di Casa il deck riparte (init lo rilancia in 1 s) */
		FILE *f = fopen("/tmp/deck.lingua", "w");
		if (f) { fputs(n->lingua[0] ? n->lingua : lingua_attuale(), f); fclose(f); }
		if ((f = fopen("/tmp/deck.casa", "w"))) { fputs(n->casa_disp[0] ? n->casa_disp : disp, f); fclose(f); }
		video_via();
		exit(0);
	}

	int lum_prima = S.lum_box;
	S = *n;
	S.wifi = su_wifi;
	snprintf(S.ip_box, sizeof S.ip_box, "%s", ip_locale);
	if (S.lum_box != lum_prima && !schermo_spento) scrivi_lum(S.lum_box);
	ui_aggiorna(&S);
	ultimo_dato = tick_ms();
}

static void scollega(void)
{
	if (sock >= 0) close(sock);
	sock = -1;
	proto_azzera();
}

/* il collegamento nuovo prende il posto di quello di prima */
static void adotta(int fd, int i, uint32_t ora)
{
	if (sock >= 0) scollega();
	sock = fd;
	corrente = i;
	su_wifi = i > 0;
	struct sockaddr_in me;
	socklen_t l = sizeof me;
	if (!getsockname(fd, (struct sockaddr *)&me, &l)) inet_ntop(AF_INET, &me.sin_addr, ip_locale, sizeof ip_locale);
	proto_azzera();
	ultimo_dato = ora;
	dillo_schermo = !su_wifi;   /* senza cavo la prima riga dev'essere la risposta alla sfida */
	candidato = sonda = 0;
	prova_cavo = ora + 10000;
}

/* comincia a collegarsi al candidato i; 0 se in elenco non c'e' */
static int inizia(int i, uint32_t ora)
{
	char ip[24];
	int porta;
	if (!indirizzo(i, ip, &porta)) return 0;
	struct sockaddr_in a = { .sin_family = AF_INET, .sin_port = htons(porta) };
	int fd = socket(AF_INET, SOCK_STREAM | SOCK_NONBLOCK, 0);
	if (fd < 0) return 1;
	if (inet_pton(AF_INET, ip, &a.sin_addr) != 1 || (connect(fd, (struct sockaddr *)&a, sizeof a) < 0 && errno != EINPROGRESS)) { close(fd); return 1; }
	tent_fd = fd; tent_i = i; tent_t0 = ora;
	return 1;
}

static void rete(void)
{
	static char buf[65536];
	uint32_t ora = tick_ms();
	/* un tentativo alla volta, non bloccante: quando risponde diventa il collegamento (anche al posto di uno peggiore) */
	if (tent_fd >= 0) {
		struct pollfd p = { .fd = tent_fd, .events = POLLOUT };
		int pronto = poll(&p, 1, 0) > 0, err = 0;
		socklen_t l = sizeof err;
		if (pronto) getsockopt(tent_fd, SOL_SOCKET, SO_ERROR, &err, &l);
		if (pronto && !err) { int fd = tent_fd; tent_fd = -1; adotta(fd, tent_i, ora); }
		else if (pronto || ora - tent_t0 > 1500) { close(tent_fd); tent_fd = -1; }
	}
	if (tent_fd < 0 && sock < 0 && ora >= prossimo_tentativo) {
		/* senza collegamento: il cavo, poi i deckd dell'elenco, poi di nuovo il cavo */
		if (candidato == 0 && forza_wifi) candidato = 1;
		if (!inizia(candidato, ora)) { candidato = 0; prossimo_tentativo = ora + 1000; }
		else candidato++;
	} else if (tent_fd < 0 && sock >= 0 && corrente > 0 && ora >= prova_cavo) {
		/* su una strada di ripiego: ogni 10 s si riprovano quelle prima (cavo, PC col desktop) */
		if (sonda >= corrente) { sonda = 0; prova_cavo = ora + 10000; }
		else { int i = sonda++; if (!(i == 0 && forza_wifi)) inizia(i, ora); }
	}
	/* niente dati da 6 s (deckd scrive almeno ogni secondo): il collegamento e' morto, si cerca un altro */
	if (sock >= 0 && ora - ultimo_dato > 6000) scollega();
	if (dillo_schermo && sock >= 0) { dillo_schermo = 0; invia(schermo_spento ? "C\tschermo\t\t0\n" : "C\tschermo\t\t1\n"); }
	/* al massimo ~4 MB per giro: l'interfaccia resta reattiva mentre arriva uno sfondo */
	for (int giri = 0; sock >= 0 && giri < 64; giri++) {
		ssize_t k = recv(sock, buf, sizeof buf, 0);
		if (k == 0 || (k < 0 && errno != EAGAIN)) { scollega(); break; }
		if (k < 0) break;
		ultimo_dato = tick_ms();
		if (proto_dati(buf, k) < 0) { scollega(); break; }
	}
	if (S.collegato && (sock < 0 || tick_ms() - ultimo_dato > 4000)) {
		S.collegato = 0;   /* i dati restano quelli di prima; l'interfaccia passa in modalità ridotta */
		ui_aggiorna(&S);
	}
}

/* ------------------------------------------------------------ video: deckd/video.py, porta 8766 */
#define VIDEO_MAX (512 * 1024)
static int vsock = -1;
static uint8_t *vbuf;
static uint32_t vletti, vprossimo;
static char vchi[48];
static int vpieno;
static jpeg_t vj;
static int vposto[4], vmostrato;
static int in_dissolvenza;           /* scambia() sta mostrando la dissolvenza dei comandi */
static uint32_t v_n, v_dec, v_copia;

/* chiude il collegamento; l'ultimo fotogramma resta a schermo finche' video_via() non lo toglie */
static void video_stacca(void)
{
	if (vsock >= 0) close(vsock);
	vsock = -1;
	free(vbuf); free(vj.y); vbuf = vj.y = NULL; vletti = 0; vchi[0] = 0;
}

static void video_via(void)
{
	video_stacca();
	vmostrato = 0;
	if (sv.fd >= 0) { sv_chiudi(); lv_obj_invalidate(lv_screen_active()); }
}

static int video_disegna(const uint8_t *d, int n)
{
	uint32_t a = tick_ms();
	if (!jpeg_decodifica(&vj, d, n)) return 0;
	lv_area_t ar[10];
	vv_zona_t z[10];
	if (!in_dissolvenza) ui_video_posto(vposto);     /* durante la dissolvenza il video resta dov'era, poi si allarga */
	int nz = ui_video_vetri(ar, 10);
	/* il fotogramma intero, compresi i lati tagliati, in pixel dello schermo */
	int tutto = LV_MAX(vposto[2], vposto[3] * vj.mw / vj.mh), fuori = (tutto - vposto[2]) / 2;
	for (int i = 0; i < nz; i++) z[i] = (vv_zona_t){ ar[i].x1 - vposto[0] + fuori, ar[i].y1 - vposto[1], ar[i].x2 - vposto[0] + fuori, ar[i].y2 - vposto[1], 22 };
	if (nz && vposto[2]) vetro_video(vj.y, vj.cb, vj.cr, vj.mw, vj.mh, tutto, vposto[3], z, nz);
	uint32_t b = tick_ms();
	int nuovo = sv.fd < 0;
	if (!sv_apri(vj.mw, vj.mh)) return 0;
	if (nuovo) lv_obj_invalidate(lv_screen_active());        /* finora disegnata senza trasparenza */
	uint8_t *o = sv_prossimo();
	int y = vj.mw * vj.mh;
	memcpy(o, vj.y, y); memcpy(o + y, vj.cb, y / 4); memcpy(o + y * 5 / 4, vj.cr, y / 4);
	v_dec += b - a;
	sv_mostra(1, vposto[0], vposto[1], vposto[2], vposto[3]);
	vmostrato = 1;
	v_copia += tick_ms() - b;
	v_n++;
	return 1;
}

static void video(void)
{
	int pieno;
	const char *chi = schermo_spento ? "" : ui_video_chi(&pieno);
	if (!chi[0] && in_dissolvenza) return;          /* chiudere farebbe ridisegnare LVGL dentro al suo stesso disegno */
	if (!chi[0]) { if (vsock >= 0 || sv.fd >= 0) video_via(); return; }
	if (vsock >= 0 && (strcmp(chi, vchi) || pieno != vpieno)) { video_stacca(); vprossimo = 0; }
	int r[4];
	ui_video_posto(r);
	if (vmostrato && !in_dissolvenza && memcmp(r, vposto, sizeof r)) { memcpy(vposto, r, sizeof r); sv_mostra(0, r[0], r[1], r[2], r[3]); }   /* anche a video fermo */
	if (vsock < 0) {
		if (tick_ms() < vprossimo) return;
		vprossimo = tick_ms() + 1000;
		struct sockaddr_in a = { .sin_family = AF_INET, .sin_port = htons(SERVER_PORTA + 1) };
		inet_pton(AF_INET, SERVER_IP, &a.sin_addr);
		vsock = socket(AF_INET, SOCK_STREAM, 0);
		struct timeval tv = { 0, 300000 };
		setsockopt(vsock, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof tv);
		char r[64];
		int n = snprintf(r, sizeof r, "%s\t%d\n", chi, pieno);
		vbuf = malloc(VIDEO_MAX + 4);
		vj.cap = 1024 * 576; vj.y = malloc(vj.cap * 3 / 2); vj.cb = vj.y + vj.cap; vj.cr = vj.cb + vj.cap / 4;
		if (!vbuf || !vj.y || connect(vsock, (struct sockaddr *)&a, sizeof a) < 0 || send(vsock, r, n, MSG_NOSIGNAL) != n) { video_stacca(); return; }
		fcntl(vsock, F_SETFL, O_NONBLOCK);
		snprintf(vchi, sizeof vchi, "%s", chi);
		vpieno = pieno;
	}
	for (;;) {
		uint32_t serve = 4;
		if (vletti >= 4) {
			memcpy(&serve, vbuf, 4);
			if (in_dissolvenza && (!serve || serve > VIDEO_MAX)) return;
			if (!serve || serve > VIDEO_MAX) { video_via(); ui_video_chiudi(); ui_app_chiudi(); return; }       /* chiusa o ridotta: si torna al deck */
			serve += 4;
		}
		if (vletti == serve) {
			vletti = 0;
			if (video_disegna(vbuf + 4, serve - 4) && ui_video_veglia()) lv_display_trigger_activity(NULL);
			if (send(vsock, "", 1, MSG_NOSIGNAL) != 1) video_stacca();
			return;          /* un fotogramma per giro: in mezzo si leggono dito e rete */
		}
		ssize_t k = recv(vsock, vbuf + vletti, serve - vletti, 0);
		if (k == 0 || (k < 0 && errno != EAGAIN)) { video_stacca(); return; }
		if (k < 0) return;
		vletti += k;
	}
}

/* ------------------------------------------------------------ touch */
static const char *trova_touch(void)
{
	static char p[64];
	for (int i = 0; i < 8; i++) {
		char nome[64] = "";
		snprintf(p, sizeof p, "/dev/input/event%d", i);
		int fd = open(p, O_RDONLY);
		if (fd < 0) continue;
		ioctl(fd, EVIOCGNAME(sizeof nome - 1), nome);
		close(fd);
		if (strstr(nome, "oodix") || strstr(nome, "ouch")) return p;
	}
	return "/dev/input/event0";
}

/* ------------------------------------------------------------ schermo
 * Due schermi nella memoria del display: si disegna su quello nascosto e li si scambia alla sincronia verticale,
 * senza copie ne' strappi. Il kernel del deck li mappa in cache (box/kernel.patch): prima dello scambio le righe
 * vanno scritte in memoria a mano. Con un kernel che da' uno schermo solo si ripiega su disegno in RAM e copia. */
#define LARGO 1024
#define ALTO 600
#define SCHERMO (LARGO * ALTO * 4)
static uint8_t *fb;
static int fb_fd, fb_due;
static struct fb_var_screeninfo fb_var;
static uint32_t fotogrammi, pixel, attesa;

static void pulisci_cache(const uint8_t *p, size_t n)
{
	const uint8_t *q = (const uint8_t *)((uintptr_t)p & ~63ul);
	for (; q < p + n; q += 64) __asm__ volatile("th.dcache.cva %0" :: "r"(q));
}

/* Il pannello e' sfasato di un pixel: l'ultima colonna ricompare a sinistra, prima della prima. Ci si mette una copia della
 * prima, opaca, cosi' a sinistra continua l'interfaccia invece di spuntare il bordo destro del video.
 * shortcut: si perde una colonna su 1024; la correzione vera sono i tempi del pannello, alla prossima ricarica del kernel */
static void colonna(uint8_t *px, int y1, int y2)
{
	uint32_t *p = (uint32_t *)px;
	for (int y = y1; y <= y2; y++) p[y * LARGO + LARGO - 1] = p[y * LARGO] | 0xff000000u;
}

static void mostra_schermo(uint8_t *px)
{
	__asm__ volatile("th.sync.s");
	fb_var.yoffset = px == fb ? 0 : ALTO;
	uint32_t t = tick_ms();
	if (sv.fd < 0 || sv_scambia_ui(fb_var.yoffset) < 0) ioctl(fb_fd, FBIOPAN_DISPLAY, &fb_var);
	attesa += tick_ms() - t;
	fotogrammi++;
}

/* I comandi sopra al video compaiono o spariscono in dissolvenza. Non si ridisegna niente: si scalano i pixel gia' pronti
 * (premoltiplicati, quindi basta moltiplicare), alternando i due schermi, e il video intanto va avanti.
 * nuovo = lo schermo appena disegnato e non ancora mostrato; alla fine e' lui quello visibile, come LVGL si aspetta. */
#define DISS_MS 200
#define DISS_X 0           /* tutto, dock compresa (nel PiP a schermo pieno sparisce anche lei); pari, per lavorare a due pixel */
static void dissolvi_comandi(uint8_t *nuovo, int verso)
{
	uint8_t *altro = nuovo == fb ? fb + SCHERMO : fb, *con = verso > 0 ? nuovo : altro, *dst = altro;
	const int w = LARGO - DISS_X;
	uint32_t *c = malloc(w * ALTO * 4);
	if (!c) return;
	for (int y = 0; y < ALTO; y++) memcpy(c + y * w, con + (y * LARGO + DISS_X) * 4, w * 4);
	const uint64_t M = 0x00ff00ff00ff00ffull;
	uint32_t t0 = tick_ms(), f;
	int passi = 0;
	in_dissolvenza = 1;
	do {
		uint32_t e = tick_ms() - t0 + 16;
		f = e >= DISS_MS ? 256 : e * 256 / DISS_MS;
		uint64_t k = verso > 0 ? f : 256 - f;
		dst = f == 256 ? nuovo : dst == nuovo ? altro : nuovo;
		if (f == 256 && fb_var.yoffset == (uint32_t)(nuovo == fb ? 0 : ALTO)) { dst = altro; f = 255; }   /* e' gia' a schermo: un giro in piu' */
		for (int y = 0; y < ALTO; y++) {
			const uint64_t *s = (const uint64_t *)(c + y * w);
			uint64_t *o = (uint64_t *)(dst + (y * LARGO + DISS_X) * 4);
			for (int x = 0; x < w / 2; x++) o[x] = ((s[x] & M) * k >> 8 & M) | ((s[x] >> 8 & M) * k & ~M);
		}
		colonna(dst, 0, ALTO - 1);
		pulisci_cache(dst, SCHERMO);
		mostra_schermo(dst);
		passi++;
		if (f < 256) video();
	} while (f < 256);
	in_dissolvenza = 0;
	FILE *pf = fopen("/tmp/deck.prof", "a");
	if (pf) { fprintf(pf, "  dissolvenza: %d passi in %u ms\n", passi, tick_ms() - t0); fclose(pf); }
	free(c);
}

static void scambia(lv_display_t *d, const lv_area_t *a, uint8_t *px)
{
	pixel += lv_area_get_size(a);
	if (sv.fd >= 0) ui_video_velo((uint32_t *)px, a);
	if (a->x1 == 0 || a->x2 == LARGO - 1) colonna(px, a->y1, a->y2);
	if (lv_display_flush_is_last(d)) {
		pulisci_cache(px, SCHERMO);   /* tutto: LVGL ci ha anche ricopiato le zone cambiate prima */
		int v = ui_video_dissolvi();
		if (v && sv.fd >= 0 && fb_due) dissolvi_comandi(px, v);
		if (fb_var.yoffset != (uint32_t)(px == fb ? 0 : ALTO)) mostra_schermo(px);
	}
	lv_display_flush_ready(d);
}

static void copia_schermo(lv_display_t *d, const lv_area_t *a, uint8_t *px)
{
	size_t n = lv_area_get_width(a) * 4;
	for (int y = a->y1; y <= a->y2; y++) {
		size_t o = ((size_t)y * LARGO + a->x1) * 4;
		memcpy(fb + o, px + o, n);
		pulisci_cache(fb + o, n);
	}
	__asm__ volatile("th.sync.s");
	if (lv_display_flush_is_last(d)) fotogrammi++;
	lv_display_flush_ready(d);
}

static void apri_schermo(void)
{
	struct fb_fix_screeninfo f;
	fb_fd = open("/dev/fb0", O_RDWR);
	if (fb_fd < 0 || ioctl(fb_fd, FBIOGET_FSCREENINFO, &f) < 0 || ioctl(fb_fd, FBIOGET_VSCREENINFO, &fb_var) < 0
	    || f.line_length != LARGO * 4) { perror("/dev/fb0"); exit(1); }
	fb_due = fb_var.yres_virtual >= 2 * ALTO && f.smem_len >= 2 * SCHERMO;
	fb = mmap(NULL, SCHERMO * (1 + fb_due), PROT_READ | PROT_WRITE, MAP_SHARED, fb_fd, 0);
	void *buf = fb_due ? fb + SCHERMO : aligned_alloc(64, SCHERMO);
	if (fb == MAP_FAILED || !buf) { perror("memoria dello schermo"); exit(1); }
	lv_display_t *d = lv_display_create(LARGO, ALTO);
	lv_display_set_buffers(d, buf, fb_due ? fb : NULL, SCHERMO, LV_DISPLAY_RENDER_MODE_DIRECT);
	lv_display_set_flush_cb(d, fb_due ? scambia : copia_schermo);
}

/* Il lettore di LVGL svuota la coda in un colpo: dito giu' e su nello stesso giro = tocco perso.
 * Qui ci si ferma a ogni cambio di stato e si chiede di essere richiamati per il resto. */
static int touch_fd = -1;
static void leggi_touch(lv_indev_t *in, lv_indev_data_t *d)
{
	static lv_point_t p;
	static int giu, detto;   /* detto: ultimo stato consegnato a LVGL */
	struct input_event e;
	(void)in;
	while (read(touch_fd, &e, sizeof e) == sizeof e) {
		if (e.type == EV_ABS && e.code == ABS_X) p.x = e.value;
		else if (e.type == EV_ABS && e.code == ABS_Y) p.y = e.value;
		else if (e.type == EV_KEY && e.code == BTN_TOUCH) giu = e.value;
		else if (e.type == EV_SYN && e.code == SYN_REPORT && giu != detto) {
			d->continue_reading = true;
			break;
		}
	}
	detto = giu;
	d->point = p;
	d->state = giu ? LV_INDEV_STATE_PRESSED : LV_INDEV_STATE_RELEASED;
}

/* profilatore a campioni: echo profila > /tmp/deck.cmd, dopo 5 s gli indirizzi sono in /tmp/deck.pc
 * (strumenti/profila.sh li traduce in funzioni) */
static uint32_t pc[5000];
static volatile int pc_n = -1;
static void campione(int s, siginfo_t *i, void *u)
{
	(void)s; (void)i;
	if (pc_n >= 0 && pc_n < 5000) pc[pc_n++] = ((ucontext_t *)u)->uc_mcontext.__gregs[0];
}
static void profila(void)
{
	struct sigaction a = { .sa_sigaction = campione, .sa_flags = SA_SIGINFO | SA_RESTART };
	struct itimerval t = { { 0, 2000 }, { 0, 2000 } };
	sigaction(SIGPROF, &a, NULL);
	pc_n = 0;
	setitimer(ITIMER_PROF, &t, NULL);
}
static void profila_fine(void)
{
	struct itimerval z = { { 0, 0 }, { 0, 0 } };
	setitimer(ITIMER_PROF, &z, NULL);
	FILE *f = fopen("/tmp/deck.pc", "w");
	for (int i = 0; f && i < pc_n; i++) fprintf(f, "%x\n", pc[i]);
	if (f) fclose(f);
	pc_n = -1;
}

/* debug da telnet: echo "pagina N" (o "sveglia", "scorri", "apri guest:lxc:102") > /tmp/deck.cmd */
static void comando_debug(void)
{
	FILE *f = fopen("/tmp/deck.cmd", "r");
	if (!f) return;
	char b[80] = "", k[64];
	int n;
	if (fgets(b, sizeof b, f)) {
		if (sscanf(b, "pagina %d", &n) == 1) { ui_finestra_chiudi(); ui_mostra_pagina(n); }
		else if (!strncmp(b, "sveglia", 7)) sveglia(NULL);
		else if (!strncmp(b, "profila", 7)) profila();
		else if (!strncmp(b, "foto", 4)) {   /* lo schermo visibile, a fotogramma finito */
			FILE *o = fopen("/tmp/foto.tmp", "w");
			if (o) { fwrite(fb + (fb_due ? fb_var.yoffset * LARGO * 4 : 0), 1, SCHERMO, o); fclose(o); rename("/tmp/foto.tmp", "/tmp/foto"); }
		}
		else if (!strncmp(b, "scorri", 6)) ui_prova_scorri();
		else if (!strncmp(b, "uscite", 6)) ui_prova_uscite();
		else if (!strncmp(b, "chiudi", 6)) ui_prova_lettori(0);
		else if (!strncmp(b, "solo", 4)) ui_video_prova_solo();
		else if (sscanf(b, "video %63s", k) == 1) { if (k[0] == '{') ui_video_apri(k); else ui_video_chiudi(); }
		else if (sscanf(b, "apri %63s", k) == 1) ui_finestra_apri(k, "");
		else if (sscanf(b, "app %63s", k) == 1) ui_app_apri(k);            /* "app web:leonidual" */
		else if (!strncmp(b, "rete wifi", 9)) { forza_wifi = 1; scollega(); }   /* prova del WiFi col cavo attaccato */
		else if (!strncmp(b, "rete cavo", 9)) { forza_wifi = 0; scollega(); }
	}
	fclose(f);
	unlink("/tmp/deck.cmd");
}

int main(void)
{
	lv_init();
	lv_tick_set_cb(tick_ms);
	apri_schermo();
	touch_fd = open(trova_touch(), O_RDONLY | O_NONBLOCK);
	lv_indev_t *in = lv_indev_create();
	lv_indev_set_type(in, LV_INDEV_TYPE_POINTER);
	lv_indev_set_read_cb(in, leggi_touch);
	lv_indev_set_scroll_limit(in, 20);   /* un polpastrello si muove piu' dei 10 px predefiniti */
	proto_imposta_orologio = 1;

	memset(&S, 0, sizeof S);
	S.lum_box = 80; S.spegnimento_s = 60;
	snprintf(S.rete, sizeof S.rete, "Offline");
	S.misto = S.ripeti = S.pos = -1;
	snprintf(S.versione, sizeof S.versione, "2.0");
	snprintf(S.ip_box, sizeof S.ip_box, "192.168.7.2");
	snprintf(S.modo_rete, sizeof S.modo_rete, "auto");
	scrivi_lum(S.lum_box);
	char lin[4] = "";
	FILE *fl = fopen("/tmp/deck.lingua", "r");
	if (fl) { if (fgets(lin, sizeof lin, fl)) lingua_imposta(lin); fclose(fl); }
	snprintf(disp_letta, sizeof disp_letta, "riga");
	if ((fl = fopen("/tmp/deck.casa", "r"))) { if (!fgets(disp_letta, sizeof disp_letta, fl)) snprintf(disp_letta, sizeof disp_letta, "riga"); fclose(fl); }
	ui_casa_disposizione(disp_letta);
	ui_crea();
	ui_aggiorna(&S);

	/* profilo: tempi di rete e rendering, ogni 5 s in /tmp/deck.prof (azzerato a ogni avvio) */
	FILE *pf = fopen("/tmp/deck.prof", "w");
	if (pf) fclose(pf);
	uint32_t pr_t0 = tick_ms(), pr_rete = 0, pr_lv = 0, pr_n = 0, pr_max = 0;
	long minuto = -1;
	for (;;) {
		uint32_t a = tick_ms();
		rete();
		video();
		uint32_t b = tick_ms();
		pr_rete += b - a;
		if (!schermo_spento && S.spegnimento_s > 0 && lv_display_get_inactive_time(NULL) > (uint32_t)S.spegnimento_s * 1000)
			spegni_schermo();
		long m = (time(NULL) + proto_tz) / 60;
		if (m != minuto) { minuto = m; ui_minuto(); }
		uint32_t t = lv_timer_handler();
		uint32_t c = tick_ms();
		pr_lv += c - b; pr_n++;
		if (c - b > pr_max) pr_max = c - b;
		if (pr_n % 50 == 0) comando_debug();
		if (c - pr_t0 >= 5000) {
			if (pc_n > 500) profila_fine();
			FILE *f = fopen("/tmp/deck.prof", "a");
			if (f) { fprintf(f, "%u ms: rete %u lv %u cicli %u fps %.1f peggiore %u kpx %u disegno %.1f attesa %.1f\n", c - pr_t0, pr_rete, pr_lv, pr_n, fotogrammi * 1000.0 / (c - pr_t0), pr_max, fotogrammi ? pixel / fotogrammi / 1000 : 0,
					fotogrammi ? (double)(pr_lv - attesa) / fotogrammi : 0, fotogrammi ? (double)attesa / fotogrammi : 0); fclose(f); }
			f = v_n ? fopen("/tmp/deck.prof", "a") : NULL;
			if (f) { fprintf(f, "  video: %.1f al secondo, decodifica %.1f ms, copia %.1f ms\n", v_n * 1000.0 / (c - pr_t0), (double)v_dec / v_n, (double)v_copia / v_n); fclose(f); }
			v_n = v_dec = v_copia = 0;
			pr_t0 = c; pr_rete = pr_lv = pr_n = pr_max = fotogrammi = pixel = attesa = 0;
		}
		if (vsock >= 0) t = LV_MIN(t, 2);
		usleep((t > 10 ? 10 : t) * 1000);
	}
}
