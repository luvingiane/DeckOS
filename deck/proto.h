/* Protocol with deckd, shared by box and simulator. */
#ifndef DECK_PROTO_H
#define DECK_PROTO_H
#include <stddef.h>
#include "model.h"

extern long proto_tz;
extern int proto_set_clock;

/* bytes received from deckd, split any way; -1 if the stream makes no sense (reconnect) */
int proto_data(const char *b, size_t n);
void proto_reset(void);
/* rows for the platform only (main_box.c): box key and deckd addresses (from the cable), challenge (from WiFi) */
void proto_key(const char *hex);
void proto_addresses(const char *lista);
void proto_challenge(const char *number);
/* called at every complete snapshot (END row): the platform implements it */
void proto_snapshot(const state_t *new);

#endif
