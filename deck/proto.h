/* Protocollo con deckd, condiviso da box e simulatore. */
#ifndef DECK_PROTO_H
#define DECK_PROTO_H
#include <stddef.h>
#include "model.h"

extern long proto_tz;
extern int proto_imposta_orologio;

/* byte ricevuti da deckd, in qualsiasi spezzatura; -1 se il flusso non ha senso (ricollegarsi) */
int proto_dati(const char *b, size_t n);
void proto_azzera(void);
/* righe solo per la piattaforma (main_box.c): chiave del box e indirizzi di deckd (dal cavo), sfida (dal WiFi) */
void proto_chiave(const char *hex);
void proto_indirizzi(const char *lista);
void proto_sfida(const char *numero);
/* chiamata a ogni istantanea completa (riga END): la implementa la piattaforma */
void proto_istantanea(const stato_t *nuovo);

#endif
