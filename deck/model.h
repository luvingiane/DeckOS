/* Stato condiviso tra interfaccia e collegamento con il servizio deckd sul PC. */
#ifndef DECK_MODEL_H
#define DECK_MODEL_H

#include <stdint.h>

#define MAX_USCITE 16
#define MAX_LUCI 24
#define MAX_GUEST 24
#define MAX_APP 12
#define MAX_GAPP 4
#define MAX_PERS 12

typedef struct { char id[96]; char nome[48]; char tipo[16]; int attiva; } uscita_t;
typedef struct { char k[80]; char nome[64]; char titolo[96]; char artista[64]; int suona, scelto; } lettore_t;   /* lista della sorgente */
#define MAX_LETTORI 8
typedef struct { char id[64]; char nome[48]; char stanza[32]; int acceso; int lum; int dimmer; } luce_t;
typedef struct { char nome[32]; char logo[24]; int agg; } gapp_t;
typedef struct {
	char id[16]; char nome[48]; char tipo[8]; char stato[16]; char ip[40]; char tag[64];
	int cpu;                    /* millesimi dei core assegnati */
	int ncpu, mem, maxmem;      /* MB */
	int disco;                  /* % usato, -1 se non noto */
	int uptime;                 /* secondi */
	gapp_t app[MAX_GAPP]; int n_app;
	char marchio[24], marchio40[24];   /* logo della distribuzione, 28 e 40 pixel */
	char gpu[48];               /* la scheda video passata alla VM (hostpci), "" se nessuna */
} guest_t;
typedef struct { char id[64]; char nome[48]; char logo[24]; int attiva, fissa; } app_t;   /* attiva 2 = in primo piano; fissa 0 = solo aperta */
typedef struct { char nome[48]; char logo[24]; int parla, muto; } persona_t;
typedef struct { char id[24], nome[48], so[48], ultimo[40], logo[24]; int vivo, qui, cpu, mem, maxmem, disco, temp, uptime, batt; } pc_t;   /* temp, batt -1 = non c'e' */

typedef struct {
	int collegato;              /* il box parla con deckd */
	char rete[24];              /* LAN, Tailscale, Offline: la strada del PC verso il server */
	int ts;                     /* Tailscale sul PC: 1 collegato, 0 no, -1 non c'e' */
	int wifi;                   /* il box naviga col suo WiFi invece che dal PC (fase 7: per ora mai) */
	char pc_nome[32];           /* il PC a cui è collegato il box */

	int volume, muto, in_riproduzione;
	char titolo[96], artista[96], album[96], player[32], uscita[48];
	int pos, durata;            /* ms; pos -1 = non si sa */
	int misto, ripeti;          /* -1 = la sorgente non lo permette; ripeti 1 = tutto, 2 = un brano */
	int avanti, indietro;
	char pip[48];               /* finestra PiP aperta sul PC */
	int pip_si;                 /* cio' che suona e' un video che si puo' mettere in PiP */
	char gioco[80], gioco_id[16], gioco_amici[96]; long gioco_da; int gioco_min;   /* gioco Steam in corso */
	char gioco_logo[24], gioco_logo_p[24];   /* il logo di Steam (la scritta del titolo) al posto del nome: player, scheda */
	char gioco_perf[96];        /* "CPU 45% 61 °C · GPU 80% 67 °C · 60 fps" (deckd/prestazioni.py) */
	char vetro[24];             /* v+chiave: vetro della dock, t+chiave: fascia dei riquadri di Casa */
#define MAX_CASA 24
	char casa[MAX_CASA][96];    /* cosa mostrano i riquadri di Casa, a pagine da 4 (6 in griglia 2x3); "" = vuoto */
	int n_casa;
#define MAX_WID 8
	struct { char id[16], ico[24], val[24], nome[40], sub[64], logo[24]; uint32_t col; } wid[MAX_WID]; int n_wid;   /* meteo, calendario, messaggi (righe X) */
	char casa_disp[8];          /* disposizione di Casa: "riga", "2x2", "2x3" */
	int pausa_s;                /* in pausa, dopo quanto Casa torna all'orologio (0 = mai) */
	int airplay_s;              /* senza suonare, dopo quanto la sessione AirPlay si chiude (0 = mai) */
	int comandi;                /* il lettore accetta play/pausa e salti (AirPlay 2 dall'iPhone di solito no) */
	char sfondo_fisso[24];      /* lo sfondo scelto nell'hub: nelle pagine non musicali e senza collegamento */
	char vetro_fisso[24];       /* ... e il suo vetro */
	char vetro_modo[8];         /* "ovunque", "dock" (solo la dock), "no" */
	int sfondo_si;              /* lo sfondo scelto nell'hub, a schermo fermo */
	int desktop;                /* il deckd collegato ha un desktop (audio, app); un Pi o un server no */
	char orologio[8];           /* Casa a griglia, a riposo: "centro" o "basso" */
	char dock_nascoste[96];     /* pagine tolte dalla dock: "luci,ia" */
	char arte[24], sfondo[24];  /* chiavi delle immagini mandate da deckd, vuote senza copertina */
	uint32_t accento;           /* colore preso dalla copertina, 0 = nessuno */
	uscita_t uscite[MAX_USCITE]; int n_uscite;
	lettore_t lettori[MAX_LETTORI]; int n_lettori;

	int luci_conf, srv_conf, ia_conf;   /* configurati: gli altri non compaiono nella dock */
	luce_t luci[MAX_LUCI]; int n_luci; int luci_ok; char luci_msg[128];

	char srv_nome[32]; int srv_ok; int srv_cpu, srv_mem, srv_core, srv_ram_tot; char srv_uptime[32], srv_ver[24];
	guest_t guest[MAX_GUEST]; int n_guest;

	app_t app[MAX_APP]; int n_app;
	pc_t pc[8]; int n_pc;

	/* chiamata di Discord in corso, e una in arrivo */
	int voce, voce_muto, voce_sordo; long voce_da;
	char voce_canale[48], voce_luogo[48];
	persona_t pers[MAX_PERS]; int n_pers;
	char arr_id[32], arr_nome[48], arr_logo[24]; int arr_gruppo;

	/* IA: centesimi di dollaro a listino (-1 = senza listino), migliaia di token */
	int ia, ia_oggi_c, ia_oggi_t, ia_mese_c, ia_mese_t, ia_lav, ia_corso, ia_coda, ia_fermi;
	struct { char nome[40]; int n, cent; } mod[6]; int n_mod;
	struct { char titolo[80], stato[16], modello[40]; } lav[5]; int n_lav;

	struct { char chi[16], nome[28], nota[40]; int resta; } lim[3]; int n_lim;   /* abbonamenti: resta in %, -1 = CLI scollegata */

	int lum_box, lum_monitor, monitor_ok;
	struct { char id[24], nome[32]; int lum; } mon[4]; int n_mon;   /* tutti i monitor del PC (righe O) */
	char modo_rete[12];         /* auto, lan, tailscale */
	int spegnimento_s;
	char lingua[4];             /* "it" o "en" */          /* 0 = mai */
	char versione[16], ip_box[20];
} stato_t;

/* implementata dalla piattaforma (box o simulatore) */
void deck_comando(const char *azione, const char *id, const char *valore);
/* lingua (lingua.c): T() traduce un testo italiano nella lingua scelta */
const char *T(const char *s);
void lingua_imposta(const char *codice);
void ui_casa_disposizione(const char *d);   /* prima di ui_crea */
void ui_opzioni_in_fondo(void);             /* simulatore: Opzioni scorsa fino in fondo */
const char *lingua_attuale(void);
/* WiFi del box (pag_wifi.c): 1 se il comando e' solo del box, 0 se va anche a deckd */
int ui_wifi_comando(const char *azione, const char *id, const char *valore);
void ui_wifi_ricorda(const char *ssid, const char *password);
void ui_wifi_apri(void);
/* riaccende lo schermo se si era spento da solo */
void deck_sveglia(void);
/* immagine ricevuta da deckd (ARGB8888), NULL se non c'è (ancora) */
const void *deck_immagine(const char *chiave);
/* ora e data locali in italiano ("--:--" finché il PC non ha mai dato l'ora) */
void deck_ora(char *ora, unsigned long n_ora, char *data, unsigned long n_data);

/* interfaccia */
void ui_crea(void);
void ui_aggiorna(const stato_t *s);
/* finestra di dettaglio: deckd manda righe D*, si mostrano alla riga DF (vedi pag_finestra.c) */
void ui_finestra_riga(char **c, int n);
void ui_finestra_chiudi(void);
void ui_finestra_apri(const char *chiave, const char *titolo);
void ui_avviso(const char *t);  /* messaggio breve in basso */
void ui_spettro(const uint8_t *v, int n);   /* 0..255 per banda */
void ui_immagine_tolta(const void *dsc);    /* sta per essere liberata: smettere di mostrarla */
void ui_minuto(void);           /* l'orologio locale è cambiato */
void ui_mostra_pagina(int n);
void ui_video_apri(const char *chi);         /* id della finestra del PC */
void ui_video_chiudi(void);
void ui_app_apri(const char *chi);          /* "web:<id>": un'app web del PC accanto alla dock (deckd/app_web.py) */
void ui_app_chiudi(void);
void ui_video_solo(int si);                   /* PiP senza comandi: restano il video e la dock */
int ui_video_dissolvi(void);                 /* i comandi stanno comparendo (1) o sparendo (-1) al prossimo disegno; poi torna 0 */
void ui_video_prova_solo(void);              /* come un tocco sul video */
void ui_prova_lettori(int apri);
void ui_prova_uscite(void);
int ui_casa_pagina(void);             /* come un tocco sulla sorgente; 0 la richiude */
int ui_video_veglia(void);                   /* si sta guardando: lo schermo non si spegne */
const char *ui_video_chi(int *pieno);        /* la finestra da mostrare adesso, "" se nessuna; pieno = 0: sotto al player */
void ui_video_posto(int *xywh);
int ui_video_vetri(lv_area_t *a, int max);                    /* zone di vetro sopra al video sotto al player */
void ui_video_velo(uint32_t *schermo, const lv_area_t *a);   /* opacita' dei pixel appena disegnati, col video sotto */
int ui_num_pagine(void);
void ui_prova_scorri(void);     /* scorre su e giu' la lista visibile per 10 s: misura dei fotogrammi */
const char *ui_nome_pagina(int n);

#endif
