/*
 * CasaDeck: collega Discord al pannello di casa (deckd).
 * SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Processo principale: un socket Unix leggibile solo dall'utente (su Windows una named pipe), niente porte di rete.
 */
import type { IpcMainInvokeEvent } from "electron";
import { createConnection, type Socket } from "net";
import { join } from "path";

const PERCORSO = process.platform === "win32" ? "\\\\.\\pipe\\casa-deck-discord"   // come voce.PIPE in deckd
    : join(process.env.XDG_RUNTIME_DIR ?? "/tmp", "casa-deck", "discord.sock");

let sock: Socket | null = null;
let collegato = false;
let ultimo = "";                       // l'ultimo stato, da rimandare quando deckd riparte
let resto = "";
const coda: string[] = [];
let inAttesa: ((v: string | null) => void) | null = null;

function consegna(riga: string) {
    if (inAttesa) { inAttesa(riga); inAttesa = null; }
    else if (coda.length < 20) coda.push(riga);
}

function collega() {
    if (sock) return;
    const s = sock = createConnection(PERCORSO);
    s.on("connect", () => { collegato = true; if (ultimo) s.write(ultimo + "\n"); });
    s.on("data", d => {
        const righe = (resto + d.toString("utf8")).split("\n");
        resto = righe.pop()!.slice(-4096);
        righe.filter(Boolean).forEach(consegna);
    });
    s.on("error", () => { });          // deckd spento: si riprova alla prossima chiamata
    s.on("close", () => { collegato = false; resto = ""; if (sock === s) sock = null; });
}

/** Manda lo stato della voce a deckd. */
export async function manda(_: IpcMainInvokeEvent, stato: string) {
    ultimo = stato;
    if (collegato) sock!.write(stato + "\n");
    else collega();
}

/** Aspetta il prossimo comando dal pannello; null dopo 5 secondi, cosi' il collegamento si riprova da solo. */
export async function attendi(_: IpcMainInvokeEvent): Promise<string | null> {
    collega();
    if (coda.length) return coda.shift()!;
    inAttesa?.(null);
    return new Promise(res => {
        const t = setTimeout(() => { if (inAttesa === fine) inAttesa = null; res(null); }, 5000);
        const fine = (v: string | null) => { clearTimeout(t); res(v); };
        inAttesa = fine;
    });
}
