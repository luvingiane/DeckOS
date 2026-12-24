/*
 * CasaDeck: connects Discord to the home panel (deckd).
 * SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Main process: a Unix socket readable only by the user (a named pipe on Windows), no network ports.
 */
import type { IpcMainInvokeEvent } from "electron";
import { createConnection, type Socket } from "net";
import { join } from "path";

const PATH = process.platform === "win32" ? "\\\\.\\pipe\\casa-deck-discord"   // like voice.PIPE in deckd
    : join(process.env.XDG_RUNTIME_DIR ?? "/tmp", "casa-deck", "discord.sock");

let sock: Socket | null = null;
let connected = false;
let last = "";                       // the last state, to send again when deckd restarts
let resto = "";
const queue: string[] = [];
let inWaiting: ((v: string | null) => void) | null = null;

function deliver(row: string) {
    if (inWaiting) { inWaiting(row); inWaiting = null; }
    else if (queue.length < 20) queue.push(row);
}

function connect() {
    if (sock) return;
    const s = sock = createConnection(PATH);
    s.on("connect", () => { connected = true; if (last) s.write(last + "\n"); });
    s.on("data", d => {
        const rows = (resto + d.toString("utf8")).split("\n");
        resto = rows.pop()!.slice(-4096);
        rows.filter(Boolean).forEach(deliver);
    });
    s.on("error", () => { });          // deckd off: retry at the next call
    s.on("close", () => { connected = false; resto = ""; if (sock === s) sock = null; });
}

/** Sends the voice state to deckd. */
export async function send(_: IpcMainInvokeEvent, state: string) {
    last = state;
    if (connected) sock!.write(state + "\n");
    else connect();
}

/** Waits for the next command from the panel; null after 5 seconds, so the link retries by itself. */
export async function wait(_: IpcMainInvokeEvent): Promise<string | null> {
    connect();
    if (queue.length) return queue.shift()!;
    inWaiting?.(null);
    return new Promise(res => {
        const t = setTimeout(() => { if (inWaiting === end) inWaiting = null; res(null); }, 5000);
        const end = (v: string | null) => { clearTimeout(t); res(v); };
        inWaiting = end;
    });
}
