/* State shared between the interface and the link to the deckd service on the PC. */
#ifndef DECK_MODEL_H
#define DECK_MODEL_H

#include <stdint.h>

#define MAX_OUTPUTS 16
#define MAX_LIGHTS 24
#define MAX_GUEST 24
#define MAX_APP 12
#define MAX_GAPP 4
#define MAX_PERS 12

typedef struct { char id[96]; char name[48]; char kind[16]; int active; } output_t;
typedef struct { char k[80]; char name[64]; char title[96]; char artist[64]; int plays, chosen; } player_t;   /* source list */
#define MAX_PLAYERS 8
typedef struct { char id[64]; char name[48]; char room[32]; int on; int bright; int dimmer; } light_t;
typedef struct { char name[32]; char logo[24]; int agg; } gapp_t;
typedef struct {
	char id[16]; char name[48]; char kind[8]; char state[16]; char ip[40]; char tag[64];
	int cpu;                    /* thousandths of the assigned cores */
	int ncpu, mem, maxmem;      /* MB */
	int disk;                  /* % used, -1 if unknown */
	int uptime;                 /* seconds */
	gapp_t app[MAX_GAPP]; int n_app;
	char brand[24], brand40[24];   /* distro logo, 28 and 40 pixels */
	char gpu[48];               /* the GPU passed to the VM (hostpci), "" if none */
} guest_t;
typedef struct { char id[64]; char name[48]; char logo[24]; int active, pinned; } app_t;   /* active 2 = in front; pinned 0 = only open */
typedef struct { char name[48]; char logo[24]; int speaks, mute; } person_t;
typedef struct { char id[24], name[48], so[48], last[40], logo[24]; int alive, here, cpu, mem, maxmem, disk, temp, uptime, batt; } pc_t;   /* temp, batt -1 = not there */

typedef struct {
	int connected;              /* the box talks to deckd */
	char network[24];              /* LAN, Tailscale, Offline: the PC's route to the server */
	int ts;                     /* Tailscale on the PC: 1 connected, 0 no, -1 not there */
	int wifi;                   /* the box goes online over its own WiFi instead of the PC (phase 7: never for now) */
	char pc_name[32];           /* the PC the box is connected to */

	int volume, mute, in_playback;
	char title[96], artist[96], album[96], player[32], output[48];
	int pos, duration;            /* ms; pos -1 = unknown */
	int mixed, repeat;          /* -1 = the source does not allow it; repeat 1 = all, 2 = one track */
	int forward, back;
	char pip[48];               /* PiP window open on the PC */
	int pip_si;                 /* what is playing is a video that can go into PiP */
	char game[80], game_id[16], game_friends[96]; long game_since; int game_min;   /* Steam game running */
	char game_logo[24], game_logo_p[24];   /* Steam's logo (the title lettering) instead of the name: player, card */
	char game_perf[96];        /* "CPU 45% 61 °C · GPU 80% 67 °C · 60 fps" (deckd/performance.py) */
	char glass[24];             /* v+key: dock glass, t+key: band of the Home tiles */
#define MAX_HOME 24
	char home[MAX_HOME][96];    /* what the Home tiles show, in pages of 4 (6 in the 2x3 grid); "" = empty */
	int n_home;
#define MAX_WID 8
	struct { char id[16], ico[24], val[24], name[40], sub[64], logo[24]; uint32_t col; } wid[MAX_WID]; int n_wid;   /* weather, calendar, messages (X rows) */
	char home_layout[8];          /* Home layout: "row", "2x2", "2x3" */
	int pause_s;                /* when paused, after how long Home goes back to the clock (0 = never) */
	int airplay_s;              /* not playing, after how long the AirPlay session closes (0 = never) */
	int commands;                /* the player accepts play/pause and skips (AirPlay 2 from the iPhone usually not) */
	int seek;                    /* the player can jump to a position: the progress bar can be dragged */
	char background_fixed[24];      /* the background chosen in the hub: on non-music pages and with no link */
	char glass_fixed[24];       /* ... and its glass */
	char glass_mode[12];        /* "everywhere", "dock" (dock only), "no" */
	int background_si;              /* the background chosen in the hub, with the screen idle */
	int desktop;                /* the connected deckd has a desktop (audio, apps); a Pi or a server does not */
	char clock[8];           /* Home as a grid, idle: "center" or "bottom" */
	char dock_hidden[96];     /* pages removed from the dock: "lights,ai" */
	char art[24], background[24];  /* keys of the images sent by deckd, empty with no cover */
	uint32_t accent;           /* color taken from the cover, 0 = none */
	output_t outputs[MAX_OUTPUTS]; int n_outputs;
	player_t players[MAX_PLAYERS]; int n_players;

	int lights_conf, srv_conf, ai_conf;   /* configured: the others do not show in the dock */
	light_t lights[MAX_LIGHTS]; int n_lights; int lights_ok; char lights_msg[128];

	char srv_name[32]; int srv_ok; int srv_cpu, srv_mem, srv_core, srv_ram_tot; char srv_uptime[32], srv_ver[24];
	guest_t guest[MAX_GUEST]; int n_guest;

	app_t app[MAX_APP]; int n_app;
	pc_t pc[8]; int n_pc;

	/* Discord call in progress, and an incoming one */
	int voice, voice_mute, voice_deaf; long voice_since;
	char voice_channel[48], voice_place[48];
	person_t pers[MAX_PERS]; int n_pers;
	char arr_id[32], arr_name[48], arr_logo[24]; int arr_group;

	/* AI: dollar cents at list price (-1 = no price list), thousands of tokens */
	int ai, ai_today_c, ai_today_t, ai_month_c, ai_month_t, ai_job, ai_progress, ai_queue, ai_stopped;
	struct { char name[40]; int n, cent; } mod[6]; int n_mod;
	struct { char title[80], state[16], model[40]; } job[5]; int n_job;

	struct { char chi[16], name[28], note[40]; int resta; } lim[3]; int n_lim;   /* subscriptions: what is left in %, -1 = CLI disconnected */

	int box_brightness, monitor_brightness, monitor_ok;
	int box_audio, box_volume;     /* port where deckd streams to the box's speaker, 0 = nothing (box_audio.h); volume 0-100 */
	struct { char id[24], name[32]; int bright; } mon[4]; int n_mon;   /* all the PC's monitors (O rows) */
	char mode_network[12];         /* auto, lan, tailscale */
	int shutdown_s;
	char lang[4];             /* "it" o "en" */          /* 0 = never */
	char version[16], ip_box[20];
} state_t;

/* implemented by the platform (box or simulator) */
void deck_command(const char *action, const char *id, const char *value);
void ui_map_pos(int x, int y, int h);
void ui_home_swipe(int dir);    /* GTA map: the player in the image (page_window.c) */
/* language (lang.c): T() translates an English text into the chosen language */
const char *T(const char *s);
void lang_set(const char *code);
void ui_home_layout(const char *d);   /* before ui_create */
void ui_options_in_bottom(void);             /* simulator: Settings scrolled to the bottom */
const char *lang_current(void);
/* the box's WiFi (page_wifi.c): 1 if the command is for the box only, 0 if it goes to deckd too */
int ui_wifi_command(const char *action, const char *id, const char *value);
void ui_wifi_remember(const char *ssid, const char *password);
void ui_wifi_open(void);
/* turns the screen back on if it went off by itself */
void deck_wake(void);
/* image received from deckd (ARGB8888), NULL if it is not there (yet) */
const void *deck_image(const char *key);
/* local time and date in the chosen language ("--:--" until the PC has given the time) */
void deck_now(char *now, unsigned long n_now, char *data, unsigned long n_data);

/* interfaccia */
void ui_create(void);
void ui_update(const state_t *s);
/* detail window: deckd sends D* rows, shown at the DF row (see page_window.c) */
void ui_window_row(char **c, int n);
void ui_window_close(void);
void ui_window_open(const char *key, const char *title);
void ui_alert(const char *t);  /* short message at the bottom */
void ui_spectrum(const uint8_t *v, int n);   /* 0..255 per band */
void ui_image_removed(const void *dsc);    /* about to be freed: stop showing it */
void ui_minute(void);           /* the local clock has changed */
void ui_show_page(int n);
void ui_video_open(const char *chi);         /* id of the PC window */
void ui_video_close(void);
void ui_app_open(const char *chi);          /* "web:<id>": a PC web app next to the dock (deckd/app_web.py) */
void ui_app_close(void);
void ui_video_only(int si);                   /* PiP without controls: only the video and the dock stay */
int ui_video_fade(void);                 /* the controls are appearing (1) or disappearing (-1) at the next draw; then back to 0 */
void ui_video_test_only(void);              /* like a tap on the video */
void ui_test_players(int open_it);
void ui_test_outputs(void);
int ui_home_page(void);             /* like a tap on the source; 0 closes it again */
int ui_video_awake(void);                   /* being watched: the screen does not go off */
const char *ui_video_chi(int *full);        /* the window to show now, "" if none; full = 0: under the player */
void ui_video_slot(int *xywh);
int ui_video_glasses(lv_area_t *a, int max);                    /* glass zones over the video under the player */
void ui_video_veil(uint32_t *screen, const lv_area_t *a);   /* opacity of the pixels just drawn, with the video below */
int ui_num_pages(void);
void ui_test_scroll(void);     /* scrolls the visible list up and down for 10 s: frame measurement */
const char *ui_name_page(int n);

#endif
