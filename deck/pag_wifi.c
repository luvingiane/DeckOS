/* WiFi del box: finestra "wifi" costruita qui (non da deckd) dai file che scrive /bin/wifi (box/wifi/wifi.sh).
 * Le reti salvate tornano a deckd, che le tiene nell'hub e le rimanda al box a ogni collegamento USB (riga WIFI). */
#include <sys/stat.h>
#include <sys/wait.h>
#include <unistd.h>

#define WIFI_CODA 8
static char wifi_coda[WIFI_CODA][3][72];   /* comandi per /bin/wifi, uno alla volta: wpa_cli non ama le sovrapposizioni */
static int wifi_n, wifi_cerca_alle;
static pid_t wifi_pid;
static char wifi_dir[64] = "/tmp";
static lv_obj_t *tast_box, *tast_ta;
static char tast_ssid[72];
static int (*tast_cb)(const char *testo);   /* 1 = accettato, la tastiera si chiude */

static void wifi_lancia(const char *a, const char *b, const char *c)
{
	for (int i = 0; i < wifi_n; i++)    /* una ricerca gia' in coda basta */
		if (!strcmp(wifi_coda[i][0], a) && !strcmp(a, "cerca")) return;
	if (wifi_n >= WIFI_CODA) return;
	snprintf(wifi_coda[wifi_n][0], 72, "%s", a);
	snprintf(wifi_coda[wifi_n][1], 72, "%s", b ? b : "");
	snprintf(wifi_coda[wifi_n][2], 72, "%s", c ? c : "");
	wifi_n++;
}

static FILE *wifi_file(const char *n);
static void sfuggi(char *s);

/* una riga sullo stato del WiFi, per Opzioni */
static void wifi_riassunto(char *b, size_t n)
{
	char r[128], ssid[72] = "", ip[24] = "", st[32] = "";
	FILE *f = wifi_file("stato");
	while (f && fgets(r, sizeof r, f)) {
		r[strcspn(r, "\n")] = 0;
		if (!strncmp(r, "ssid=", 5)) snprintf(ssid, sizeof ssid, "%s", r + 5);
		else if (!strncmp(r, "ip_box=", 7)) snprintf(ip, sizeof ip, "%s", r + 7);
		else if (!strncmp(r, "wpa_state=", 10)) snprintf(st, sizeof st, "%s", r + 10);
	}
	if (f) fclose(f);
	sfuggi(ssid);
	if (!strcmp(st, "COMPLETED")) snprintf(b, n, ip[0] ? "%s · %s" : "%s", ssid, ip);
	else snprintf(b, n, "%s", T(st[0] ? "Non collegato" : "Spento"));
}

void ui_wifi_ricorda(const char *ssid, const char *pw) { wifi_lancia("ricorda", ssid, pw); }

/* una riga del file: campi separati da tab */
static int campi(char *r, char **c, int max)
{
	int n = 0;
	r[strcspn(r, "\n")] = 0;
	for (char *p = r; n < max; n++) {
		c[n] = p;
		char *t = strchr(p, '\t');
		if (!t) { n++; break; }
		*t = 0;
		p = t + 1;
	}
	return n;
}

static FILE *wifi_file(const char *n)
{
	char p[96];
	snprintf(p, sizeof p, "%s/wifi.%s", wifi_dir, n);
	return fopen(p, "r");
}

/* wpa_cli scrive i caratteri non stampabili come \xNN: qui tornano byte (UTF-8 compreso) */
static void sfuggi(char *s)
{
	char *d = s;
	unsigned x;
	for (; *s; s++) {
		if (s[0] == '\\' && s[1] == 'x' && sscanf(s + 2, "%2x", &x) == 1) { *d++ = (char)x; s += 3; }
		else if (s[0] == '\\' && (s[1] == '\\' || s[1] == '"')) *d++ = *++s;
		else *d++ = *s;
	}
	*d = 0;
}

static int protetta(const char *flags) { return strstr(flags, "WPA") || strstr(flags, "WEP") || strstr(flags, "SAE"); }

typedef struct { char ssid[72]; int dbm, ghz5, chiusa; } rete_t;

static void wifi_righe(void)
{
	char r[256], *c[8], ssid[72] = "", ip[24] = "", stato[32] = "", bssid[24] = "";
	rete_t v[40];
	int nv = 0, ns = 0;
	char salvate[24][72], corrente[72] = "";
	FILE *f = wifi_file("stato");
	while (f && fgets(r, sizeof r, f)) {
		r[strcspn(r, "\n")] = 0;
		if (!strncmp(r, "ssid=", 5)) snprintf(ssid, sizeof ssid, "%s", r + 5);
		else if (!strncmp(r, "ip_box=", 7)) snprintf(ip, sizeof ip, "%s", r + 7);
		else if (!strncmp(r, "wpa_state=", 10)) snprintf(stato, sizeof stato, "%s", r + 10);
		else if (!strncmp(r, "bssid=", 6)) snprintf(bssid, sizeof bssid, "%s", r + 6);
	}
	if (f) fclose(f);
	sfuggi(ssid);
	if ((f = wifi_file("salvate"))) {
		while (ns < 24 && fgets(r, sizeof r, f)) {
			int n = campi(r, c, 4);
			if (n < 2 || !c[1][0]) continue;
			sfuggi(c[1]);
			snprintf(salvate[ns], 72, "%s", c[1]);
			if (n == 4 && strstr(c[3], "CURRENT")) snprintf(corrente, sizeof corrente, "%s", c[1]);
			ns++;
		}
		fclose(f);
	}
	int dbm_ora = 0, ghz5_ora = 0;
	if ((f = wifi_file("reti"))) {
		while (fgets(r, sizeof r, f)) {
			if (campi(r, c, 5) < 5 || !c[4][0]) continue;     /* reti nascoste: senza nome non si scelgono */
			sfuggi(c[4]);
			int dbm = atoi(c[2]), i;
			if (!strcmp(c[0], bssid)) { dbm_ora = dbm; ghz5_ora = atoi(c[1]) > 4000; }
			for (i = 0; i < nv && strcmp(v[i].ssid, c[4]); i++) ;
			if (i == nv) { if (nv == 40) continue; nv++; v[i].dbm = -200; }
			if (dbm <= v[i].dbm) continue;                    /* dello stesso nome conta l'antenna piu' forte */
			snprintf(v[i].ssid, sizeof v[i].ssid, "%s", c[4]);
			v[i].dbm = dbm;
			v[i].ghz5 = atoi(c[1]) > 4000;
			v[i].chiusa = protetta(c[3]);
		}
		fclose(f);
	}
	for (int i = 1; i < nv; i++)       /* dalla piu' forte */
		for (int j = i; j > 0 && v[j].dbm > v[j - 1].dbm; j--) { rete_t t = v[j]; v[j] = v[j - 1]; v[j - 1] = t; }

	int su = !strcmp(stato, "COMPLETED");
	char sotto[128], seg[32] = "";
	if (dbm_ora) snprintf(seg, sizeof seg, "%s", dbm_ora > -55 ? "Ottimo" : dbm_ora > -67 ? "Buono" : dbm_ora > -78 ? "Debole" : "Molto debole");
	if (su) snprintf(sotto, sizeof sotto, "%s", ssid);
	else snprintf(sotto, sizeof sotto, "%s", !stato[0] ? "Spento" : !strcmp(stato, "SCANNING") || !strcmp(stato, "DISCONNECTED") || !strcmp(stato, "INACTIVE") ? "Nessuna rete" : "Collegamento…");
	const char *pill = su && ip[0] ? "Collegato" : su ? "Indirizzo…" : stato[0] ? "Non collegato" : "Spento";
	const char *col = su && ip[0] ? "34D399" : su ? "FBBF24" : "94A3B8";
	char *L[9];
#define RIGA(...) do { const char *_a[] = { __VA_ARGS__ }; int _n = sizeof _a / sizeof *_a; for (int _i = 0; _i < _n; _i++) L[_i] = (char *)_a[_i]; ui_finestra_riga(L, _n); } while (0)
	RIGA("DET", "wifi", "Wi-Fi", sotto, "", pill, col, "");
	RIGA("DT", "Reti");
	if (su) {
		RIGA("DS", "Collegamento");
		RIGA("DR", "Rete", ssid);
		RIGA("DR", "Indirizzo", ip[0] ? ip : "in attesa del router");
		if (seg[0]) RIGA("DR", ghz5_ora ? "Segnale · 5 GHz" : "Segnale · 2,4 GHz", seg);
	}
	if (ns) {
		RIGA("DS", "Reti salvate");
		for (int i = 0; i < ns; i++) {
			int c1 = !strcmp(salvate[i], corrente) && su, vista = 0;
			for (int j = 0; j < nv; j++) vista |= !strcmp(v[j].ssid, salvate[i]);
			RIGA("DV", "wifi_usa", salvate[i], salvate[i], c1 ? "1" : "-1", c1 || vista ? "1" : "0", vista ? "wifi" : "wifi_off", "", "");
		}
	}
	RIGA("DS", nv ? "Altre reti" : "Ricerca delle reti…");
	for (int i = 0; i < nv; i++) {
		int gia = 0;
		for (int j = 0; j < ns; j++) gia |= !strcmp(salvate[j], v[i].ssid);
		if (!gia) RIGA("DV", "wifi_nuova", v[i].ssid, v[i].ssid, "-1", "1", v[i].chiusa ? "wifi_password" : "wifi", "", "");
	}
	RIGA("DB", "wifi_cerca", "", "Cerca di nuovo", "update", "94A3B8", "1", "", "");
	if (corrente[0]) {
		char d[128];
		snprintf(d, sizeof d, T("Dimenticare %s?"), corrente);
		RIGA("DB", "wifi_dimentica", corrente, "Dimentica", "wifi_off", "F87171", "1", d, "Il box non si ricollegherà da solo a questa rete.");
	}
	RIGA("DF", "wifi");
#undef RIGA
}

/* ------------------------------------------------------------ tastiera per la password */
static void tast_chiudi(lv_event_t *e)
{
	(void)e;
	if (tast_box) { lv_obj_delete_async(tast_box); tast_box = NULL; }   /* si chiude anche da un evento dei suoi figli */
}

static void tast_fatto(lv_event_t *e)
{
	if (tast_box && tast_cb(lv_textarea_get_text(tast_ta))) tast_chiudi(e);
}

static int password_wifi(const char *pw)
{
	size_t n = strlen(pw);
	if (n < 8 || n > 63 || strpbrk(pw, "\t\n")) { ui_avviso("La password va da 8 a 63 caratteri"); return 0; }
	wifi_lancia("collega", tast_ssid, pw);
	deck_comando("wifi_salva", tast_ssid, pw);
	ui_avviso("Collegamento in corso");
	return 1;
}

static void tast_occhio(lv_event_t *e)
{
	int nascosta = lv_textarea_get_password_mode(tast_ta);
	lv_textarea_set_password_mode(tast_ta, !nascosta);
	testo(lv_obj_get_child(lv_event_get_current_target(e), 0), nascosta ? ICO_LOCK : ICO_WIFI_PASSWORD);
}

static void tast_tasto(lv_event_t *e)
{
	if (lv_event_get_code(e) == LV_EVENT_READY) tast_fatto(e);
	else if (lv_event_get_code(e) == LV_EVENT_CANCEL) tast_chiudi(e);
}

/* tastiera a tutto schermo: titolo, testo di partenza, campo segreto o no; cb decide cosa farne */
static void tastiera(const char *titolo, const char *iniziale, int segreta, int (*cb)(const char *))
{
	const char *ssid = titolo;
	tast_chiudi(NULL);
	tast_cb = cb;
	tast_box = base(lv_layer_top());
	lv_obj_set_size(tast_box, 1024, 600);
	lv_obj_set_style_bg_color(tast_box, C(0), 0);
	lv_obj_set_style_bg_opa(tast_box, 190, 0);
	lv_obj_add_flag(tast_box, LV_OBJ_FLAG_CLICKABLE | LV_OBJ_FLAG_USER_1);
	lv_obj_t *p = scheda(tast_box, 904, 572);
	lv_obj_set_pos(p, 104, 14);
	lv_obj_set_style_bg_color(p, C(0x182237), 0);
	lv_obj_set_style_bg_opa(p, LV_OPA_COVER, 0);
	lv_obj_set_style_pad_all(p, 0, 0);
	lv_obj_add_flag(p, LV_OBJ_FLAG_CLICKABLE);
	lv_obj_t *t = etichetta(p, &f_s26, C_TXT, ssid);
	lv_obj_set_pos(t, 28, 22);
	lv_obj_t *x = tondo(p, 48, &i_28, ICO_CLOSE, tast_chiudi);
	lv_obj_align(x, LV_ALIGN_TOP_RIGHT, -16, 14);

	tast_ta = lv_textarea_create(p);
	lv_textarea_set_one_line(tast_ta, true);
	lv_textarea_set_password_mode(tast_ta, segreta);
	lv_textarea_set_password_show_time(tast_ta, 800);
	lv_textarea_set_max_length(tast_ta, 63);
	if (segreta) lv_textarea_set_placeholder_text(tast_ta, T("Password"));
	lv_textarea_set_text(tast_ta, iniziale);
	lv_obj_set_size(tast_ta, 744, 60);
	lv_obj_set_pos(tast_ta, 28, 80);
	lv_obj_set_style_text_font(tast_ta, &lv_font_montserrat_20, 0);
	lv_obj_set_style_text_color(tast_ta, C(C_TXT), 0);
	lv_obj_set_style_text_color(tast_ta, C(C_TXT3), LV_PART_TEXTAREA_PLACEHOLDER);
	lv_obj_set_style_bg_color(tast_ta, C(0x0B1020), 0);
	lv_obj_set_style_bg_opa(tast_ta, LV_OPA_COVER, 0);
	lv_obj_set_style_border_width(tast_ta, 2, 0);
	lv_obj_set_style_border_color(tast_ta, C(acc), 0);
	lv_obj_set_style_radius(tast_ta, 16, 0);
	lv_obj_set_style_pad_hor(tast_ta, 18, 0);
	lv_obj_set_style_pad_ver(tast_ta, 16, 0);
	lv_obj_set_style_bg_color(tast_ta, C(acc), LV_PART_CURSOR);
	lv_obj_add_state(tast_ta, LV_STATE_FOCUSED);
	if (segreta) {
		lv_obj_t *o = tondo(p, 60, &i_28, ICO_WIFI_PASSWORD, tast_occhio);
		lv_obj_set_pos(o, 786, 80);
	} else lv_obj_set_width(tast_ta, 818);

	lv_obj_t *k = lv_keyboard_create(p);
	lv_keyboard_set_textarea(k, tast_ta);
	lv_obj_set_size(k, 904, 410);
	lv_obj_align(k, LV_ALIGN_BOTTOM_MID, 0, 0);
	lv_obj_set_style_bg_opa(k, LV_OPA_TRANSP, 0);
	lv_obj_set_style_border_width(k, 0, 0);
	lv_obj_set_style_pad_all(k, 14, 0);
	lv_obj_set_style_pad_gap(k, 8, 0);
	lv_obj_set_style_text_font(k, &lv_font_montserrat_20, LV_PART_ITEMS);
	lv_obj_set_style_text_color(k, C(C_TXT), LV_PART_ITEMS);
	lv_obj_set_style_bg_color(k, C(0x2A3650), LV_PART_ITEMS);
	lv_obj_set_style_bg_opa(k, LV_OPA_COVER, LV_PART_ITEMS);
	lv_obj_set_style_bg_color(k, C(0x1E2840), LV_PART_ITEMS | LV_STATE_CHECKED);
	lv_obj_set_style_text_color(k, C(C_TXT2), LV_PART_ITEMS | LV_STATE_CHECKED);
	lv_obj_set_style_bg_color(k, C(acc), LV_PART_ITEMS | LV_STATE_PRESSED);
	lv_obj_set_style_radius(k, 12, LV_PART_ITEMS);
	lv_obj_set_style_border_width(k, 0, LV_PART_ITEMS);
	lv_obj_set_style_shadow_width(k, 0, LV_PART_ITEMS);
	/* sul campo, non sulla tastiera: cosi' anche Invio conferma, e il tasto OK non arriva due volte */
	lv_obj_add_event_cb(tast_ta, tast_tasto, LV_EVENT_READY, NULL);
	lv_obj_add_event_cb(tast_ta, tast_tasto, LV_EVENT_CANCEL, NULL);
	entra(p, 40, 180);
}

static void chiedi_password(const char *ssid)
{
	snprintf(tast_ssid, sizeof tast_ssid, "%s", ssid);
	tastiera(ssid, "", 1, password_wifi);
}

/* ------------------------------------------------------------ comandi e ciclo */
int ui_wifi_comando(const char *az, const char *id, const char *val)
{
	(void)val;
	if (!strcmp(az, "wifi_cerca")) { wifi_lancia("cerca", "", ""); return 1; }
	if (!strcmp(az, "wifi_usa")) { wifi_lancia("collega", id, ""); ui_avviso("Collegamento in corso"); return 1; }
	if (!strcmp(az, "wifi_nuova")) {
		char r[256], *c[6];
		int chiusa = 1;
		FILE *f = wifi_file("reti");
		while (f && fgets(r, sizeof r, f))
			if (campi(r, c, 5) == 5) { sfuggi(c[4]); if (!strcmp(c[4], id)) chiusa = protetta(c[3]); }
		if (f) fclose(f);
		if (chiusa) chiedi_password(id);
		else { wifi_lancia("collega", id, ""); deck_comando("wifi_salva", id, ""); }
		return 1;
	}
	if (!strcmp(az, "wifi_dimentica")) wifi_lancia("dimentica", id, "");   /* e lo sa anche deckd */
	return 0;
}

static void wifi_ciclo(lv_timer_t *t)
{
	(void)t;
	if (wifi_pid > 0 && waitpid(wifi_pid, NULL, WNOHANG) == wifi_pid) wifi_pid = 0;
	int aperta = fin_box && !strcmp(fin_k, "wifi");
	if (aperta && wifi_cerca_alle++ % 15 == 0) wifi_lancia("cerca", "", "");
	if (!wifi_pid && wifi_n) {
		pid_t p = vfork();   /* fork copierebbe le tabelle di un processo da decine di MB */
		if (p == 0) {
			execl("/bin/wifi", "wifi", wifi_coda[0][0], wifi_coda[0][1], wifi_coda[0][2], (char *)NULL);
			_exit(127);
		}
		if (p > 0) wifi_pid = p;
		memmove(wifi_coda, wifi_coda + 1, sizeof wifi_coda[0] * --wifi_n);
		memset(wifi_coda[wifi_n], 0, sizeof wifi_coda[0]);   /* la password non resta in memoria */
	}
	if (aperta) wifi_righe();
}

void ui_wifi_apri(void)
{
	ui_finestra_apri("wifi", "Wi-Fi");
	wifi_cerca_alle = 0;
	wifi_righe();
}

static void su_icona_rete(lv_event_t *e) { (void)e; ui_wifi_apri(); }

static void wifi_crea(void)
{
	const char *d = getenv("WIFI_DIR");
	if (d) snprintf(wifi_dir, sizeof wifi_dir, "%s", d);
	lv_timer_create(wifi_ciclo, 1000, NULL);
}
