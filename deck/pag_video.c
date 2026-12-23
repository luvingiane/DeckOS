/* Una finestra del PC: a tutto schermo, o sotto al player in Casa e Audio se e' un PiP. Qui c'e' solo l'interfaccia:
 * i fotogrammi vanno su uno strato del display SOTTO di lei (main_box.c, strato_video.h).
 * Il PiP e' sempre da bordo a bordo, anche sotto alla dock (di vetro): un tocco fuori dai comandi toglie tutto, dock
 * compresa, un altro lo riporta; il video non si sposta mai.
 * Le altre finestre ("Guarda sul deck") vanno a tutto schermo e si comandano col dito (deckd: casa-tocco muove il
 * puntatore del PC dentro quella finestra); la X in alto a destra torna al deck. */
static lv_obj_t *vid_scr, *vid_prima, *vid_solo, *vid_app;
static char vid_chi[48];

/* App web (deckd/app_web.py): una pagina del PC, uguale 1:1, accanto alla dock (che resta: tocco = esci).
 * I fotogrammi arrivano sul canale video ("web:<id>", misura 2); i tocchi tornano alla pagina con "app_tocco". */
#define APP_X 96
#define APP_Y 4
#define APP_W 928
#define APP_H 592
static char app_chi[48];
static uint32_t app_mosso;

static void su_app_tocco(lv_event_t *e)
{
	lv_event_code_t c = lv_event_get_code(e);
	lv_point_t p;
	lv_indev_get_point(lv_indev_active(), &p);
	int f = c == LV_EVENT_PRESSED ? 0 : c == LV_EVENT_PRESSING ? 1 : 2;
	if (f == 1 && lv_tick_elaps(app_mosso) < 33) return;          /* il trascinamento a 30 al secondo basta */
	app_mosso = lv_tick_get();
	char v[32];
	snprintf(v, sizeof v, "%d,%d,%d", (int)p.x - APP_X, (int)p.y - APP_Y, f);
	deck_comando("app_tocco", app_chi + 4, v);
}

void ui_app_chiudi(void)
{
	if (!vid_app) return;
	lv_obj_delete(vid_app);
	vid_app = NULL;
	app_chi[0] = 0;
}

void ui_app_apri(const char *chi)
{
	ui_app_chiudi();
	ui_video_chiudi();
	deck_sveglia();
	snprintf(app_chi, sizeof app_chi, "%s", chi);
	vid_app = base(lv_screen_active());          /* nero = trasparente: sotto c'e' la pagina dell'app */
	lv_obj_set_pos(vid_app, APP_X, 0);
	lv_obj_set_size(vid_app, 1024 - APP_X, 600);
	lv_obj_set_style_bg_color(vid_app, C(0), 0);
	lv_obj_set_style_bg_opa(vid_app, LV_OPA_COVER, 0);
	lv_obj_add_flag(vid_app, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_USER_1);
	lv_obj_remove_flag(vid_app, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_GESTURE_BUBBLE);
	lv_obj_add_event_cb(vid_app, su_app_tocco, LV_EVENT_PRESSED, NULL);
	lv_obj_add_event_cb(vid_app, su_app_tocco, LV_EVENT_PRESSING, NULL);
	lv_obj_add_event_cb(vid_app, su_app_tocco, LV_EVENT_RELEASED, NULL);
	lv_obj_move_foreground(vid_app);
	lv_obj_move_foreground(dock_box);
}

static int vid_sotto(void)
{
	return !vid_scr && !vid_app && S.collegato && S.pip[0] && (pagina == P_CASA || pagina == P_AUDIO) && !fin_aperta();
}

static int vid_dissolvi;
static void vid_fuori_solo(lv_event_t *e) { (void)e; ui_video_solo(0); vid_dissolvi = 1; }

int ui_video_dissolvi(void) { int v = vid_dissolvi; vid_dissolvi = 0; return v; }

void ui_video_solo(int si)
{
	if (vid_solo && !si) { lv_obj_delete(vid_solo); vid_solo = NULL; lv_obj_remove_flag(dock_box, LV_OBJ_FLAG_HIDDEN); }
	if (!si || vid_solo || !vid_sotto()) return;
	vid_solo = base(lv_screen_active());          /* un nero sopra alla pagina: dove e' nero si vede il video */
	lv_obj_set_size(vid_solo, 1024, 600);
	lv_obj_set_style_bg_color(vid_solo, C(0), 0);
	lv_obj_set_style_bg_opa(vid_solo, LV_OPA_COVER, 0);
	lv_obj_add_flag(vid_solo, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_USER_1);
	lv_obj_add_event_cb(vid_solo, vid_fuori_solo, LV_EVENT_CLICKED, NULL);
	lv_obj_add_flag(dock_box, LV_OBJ_FLAG_HIDDEN);
}

void ui_video_prova_solo(void) { if (vid_solo) vid_fuori_solo(NULL); else su_pip(NULL); }
int ui_video_veglia(void) { return vid_scr || vid_solo || vid_app; }

const char *ui_video_chi(int *pieno)
{
	if (vid_app) { *pieno = 2; return app_chi; }
	*pieno = vid_scr != NULL;
	return vid_scr ? vid_chi : vid_sotto() ? S.pip : "";
}

/* Dove va il video (x, y, w, h), riempiendo: se la forma e' diversa si tagliano i lati (in Casa, per arrivare fino in fondo).
 * w = 0: nascosto, perche' sopra c'e' qualcosa che copre lo schermo */
void ui_video_posto(int *r)
{
	for (uint32_t i = 0; i < lv_obj_get_child_count(lv_layer_top()); i++) {
		lv_obj_t *o = lv_obj_get_child(lv_layer_top(), i);
		if (!lv_obj_has_flag(o, LV_OBJ_FLAG_HIDDEN) && lv_obj_get_height(o) > 120) { memset(r, 0, 4 * sizeof *r); return; }
	}
	if (vid_app) { r[0] = APP_X; r[1] = APP_Y; r[2] = APP_W; r[3] = APP_H; }
	else if (vid_scr) { r[0] = 0; r[1] = 12; r[2] = 1024; r[3] = 576; }
	else { r[0] = 0; r[1] = 0; r[2] = 1024; r[3] = 600; }      /* PiP: tutto lo schermo, con e senza comandi, cosi' non si sposta */
}

/* Trasparenza dell'interfaccia sopra al video, calcolata sui pixel gia' disegnati su fondo nero. Un bianco disegnato su nero e'
 * gia' un colore premoltiplicato, e la sua opacita' e' la sua luminosita': testi e sfumature si fondono giusti senza ridisegnare
 * niente. Il velo scurisce dove si legge; schede e avvisi (riquadri) hanno l'opacita' con cui sono stati disegnati. */
typedef struct { lv_area_t a; uint8_t o; } vid_rett_t;

static int vid_rett(vid_rett_t *r, int max)
{
	int n = 0;
	lv_area_t v[12];
	for (int k = ui_video_vetri(v, 12); n < k && n < max; n++) { r[n].a = v[n]; r[n].o = VETRO_TINTA; }
	for (uint32_t i = 0; i < lv_obj_get_child_count(lv_layer_top()) && n < max; i++) {
		lv_obj_t *t = lv_obj_get_child(lv_layer_top(), i);
		if (!lv_obj_has_flag(t, LV_OBJ_FLAG_HIDDEN)) { lv_obj_get_coords(t, &r[n].a); r[n++].o = 255; }
	}
	return n;
}

static int vid_fra(int v, const int (*p)[2], int n)
{
	if (v <= p[0][0]) return p[0][1];
	for (int i = 1; i < n; i++) if (v < p[i][0]) return p[i - 1][1] + (p[i][1] - p[i - 1][1]) * (v - p[i - 1][0]) / (p[i][0] - p[i - 1][0]);
	return p[n - 1][1];
}

void ui_video_velo(uint32_t *schermo, const lv_area_t *a)
{
	static uint8_t vx[1024], vc[600], va[600];
	if (!vc[0]) {
		static const int X[][2] = { { 0, 150 }, { PIP_X + 60, 0 } };    /* la dock e' vetro: il video passa anche li' sotto */
		for (int x = 0; x < 1024; x++) vx[x] = 255 - vid_fra(x, X, 2);        /* scuro in alto (volume, uscita) e dove stanno titolo e comandi */
		static const int YC[][2] = { { 0, 175 }, { 50, 160 }, { 120, 120 }, { 190, 160 }, { 300, 175 }, { 599, 175 } };   /* il titolo in riga sta a 150-230 */
		static const int YA[][2] = { { PIP_Y, 255 }, { PIP_Y + 24, 160 }, { 140, 40 }, { 290, 55 }, { 430, 160 }, { 490, 195 }, { PIP_Y + PIP_H - 1, 255 } };
		for (int y = 0; y < 600; y++) { vc[y] = vid_fra(y, YC, 6); va[y] = vid_fra(y, YA, 7); }
	}
	vid_rett_t r[12];
	int n = vid_rett(r, 12);
	for (int y = a->y1; y <= a->y2; y++) {
		uint32_t *p = schermo + y * 1024;
		int k = vid_solo ? 255 : 255 - (pagina == P_CASA ? vc[y] : va[y]);
		for (int x = a->x1; x <= a->x2; x++) {
			uint32_t c = p[x] & 0xffffff, R = c >> 16, G = c >> 8 & 255, B = c & 255;
			uint32_t m = R > G ? R : G, o = vid_scr ? 0 : 255 - (vx[x] * k >> 8);
			if (vid_solo) o = 0;
			if (vid_app) o = x < APP_X ? 255 : 0;
			if (B > m) m = B;
			p[x] = c | (m > o ? m : o) << 24;
		}
		for (int i = 0; i < n; i++) {
			if (y < r[i].a.y1 || y > r[i].a.y2) continue;
			uint32_t ro = r[i].o;
			for (int x = LV_MAX(a->x1, r[i].a.x1), f = LV_MIN(a->x2, r[i].a.x2); x <= f; x++)
			{
				uint32_t c = p[x] & 0xffffff, R = c >> 16, G = c >> 8 & 255, B = c & 255, m = R > G ? R : G;
				if (B > m) m = B;
				if (c) p[x] = c | (m > ro ? m : ro) << 24;
			}
		}
	}
}

static int video_sotto(void) { return vid_sotto(); }

/* dove il video va sfocato: in Casa, riquadri e schede. L'interfaccia ci mette solo la tinta */
int ui_video_vetri(lv_area_t *a, int max)
{
	int n = 0;
	if (vid_scr || vid_solo || vid_app) return 0;
	if (!lv_obj_has_flag(dock_box, LV_OBJ_FLAG_HIDDEN) && n < max) lv_obj_get_coords(dock_box, &a[n++]);
	if (pagina != P_CASA) return n;
	lv_obj_t *l[] = { casa_tile[0], casa_tile[1], casa_tile[2], casa_tile[3], casa_tile[4], casa_tile[5], casa_tile[6], casa_tile[7], vo_box, gi_box };
	for (int i = 0; i < 10 && n < max; i++)
		if (l[i] && !lv_obj_has_flag(l[i], LV_OBJ_FLAG_HIDDEN)) lv_obj_get_coords(l[i], &a[n++]);
	return n;
}

void ui_video_chiudi(void)
{
	if (!vid_scr) return;
	lv_screen_load(vid_prima);
	lv_obj_delete_async(vid_scr);        /* puo' essere lei stessa a chiamarci */
	vid_scr = NULL;
	vid_chi[0] = 0;
}

static void vid_tocco(lv_event_t *e) { (void)e; ui_video_chiudi(); }

/* il dito sulla finestra a tutto schermo: coordinate nel fotogramma (1024x576, da y = 12), come per le app web */
static uint32_t vid_mosso;
static void vid_dito(lv_event_t *e)
{
	lv_event_code_t c = lv_event_get_code(e);
	lv_point_t p;
	lv_indev_get_point(lv_indev_active(), &p);
	int f = c == LV_EVENT_PRESSED ? 0 : c == LV_EVENT_PRESSING ? 1 : 2;
	if (f == 1 && lv_tick_elaps(vid_mosso) < 33) return;
	vid_mosso = lv_tick_get();
	char v[32];
	snprintf(v, sizeof v, "%d,%d,%d", (int)p.x, LV_MAX(0, (int)p.y - 12), f);
	deck_comando("finestra_tocco", vid_chi, v);
}

void ui_video_apri(const char *chi)
{
	ui_video_chiudi();
	deck_sveglia();
	snprintf(vid_chi, sizeof vid_chi, "%s", chi);
	vid_prima = lv_screen_active();
	vid_scr = lv_obj_create(NULL);
	lv_obj_remove_style_all(vid_scr);
	lv_obj_t *t = base(vid_scr);
	lv_obj_set_size(t, 1024, 600);
	lv_obj_add_flag(t, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_set_style_bg_color(t, C(0), 0);
	lv_obj_set_style_bg_opa(t, LV_OPA_COVER, 0);
	lv_obj_add_flag(t, LV_OBJ_FLAG_USER_1);
	lv_obj_remove_flag(t, LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_GESTURE_BUBBLE);
	lv_obj_add_event_cb(t, vid_dito, LV_EVENT_PRESSED, NULL);
	lv_obj_add_event_cb(t, vid_dito, LV_EVENT_PRESSING, NULL);
	lv_obj_add_event_cb(t, vid_dito, LV_EVENT_RELEASED, NULL);
	lv_obj_t *x = base(vid_scr);                  /* l'uscita: sopra al video, in alto a destra */
	lv_obj_set_size(x, 52, 52);
	lv_obj_align(x, LV_ALIGN_TOP_RIGHT, -10, 10);
	lv_obj_set_style_radius(x, 26, 0);
	lv_obj_set_style_bg_color(x, C(0x141C2C), 0);
	lv_obj_set_style_bg_opa(x, 220, 0);
	lv_obj_center(etichetta(x, &i_28, C_TXT, ICO_CLOSE));
	lv_obj_add_flag(x, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_add_event_cb(x, vid_tocco, LV_EVENT_CLICKED, NULL);
	lv_screen_load(vid_scr);
}
