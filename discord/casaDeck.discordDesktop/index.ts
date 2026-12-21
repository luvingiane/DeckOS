/*
 * CasaDeck: collega Discord al pannello di casa (deckd).
 * SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Esce solo lo stato della voce: canale, nomi, avatar, chi parla, muto. Niente messaggi, niente token.
 */
import { Logger } from "@utils/Logger";
import definePlugin, { type PluginNative } from "@utils/types";
import type { Channel } from "@vencord/discord-types";
import { findByPropsLazy } from "@webpack";
import {
    CallStore, ChannelStore, GuildMemberStore, GuildStore, MediaEngineStore, RestAPI, SelectedChannelStore, UserStore,
    VoiceStateStore
} from "@webpack/common";

const Native = VencordNative.pluginHelpers.CasaDeck as PluginNative<typeof import("./native")>;
const log = new Logger("CasaDeck");
const Voce = findByPropsLazy("toggleSelfMute", "toggleSelfDeaf");
const Dispositivi = findByPropsLazy("setInputDevice", "setOutputDevice");
const Canali = findByPropsLazy("selectVoiceChannel", "selectChannel");

const parlano = new Set<string>();
let attivo = false, prossimo: ReturnType<typeof setTimeout> | undefined, ultimo = "";

const nomeUtente = (id: string, guild?: string | null) => {
    const u = UserStore.getUser(id) as any;
    return (guild && GuildMemberStore.getNick(guild, id)) || u?.globalName || u?.username || "Utente";
};
const avatar = (id: string, guild?: string | null) => {
    try { return UserStore.getUser(id)?.getAvatarURL(guild ?? null, 128, false) ?? ""; } catch { return ""; }
};
const nomeCanale = (c?: Channel | null) =>
    c?.name || (c as any)?.recipients?.map((r: string) => nomeUtente(r)).join(", ") || "Chiamata";

/** Dispositivi audio visti da Discord, col segno su quello scelto. */
const dispositivi = (d: Record<string, { id: string; name: string; disabled: boolean; }>, scelto: string) =>
    Object.values(d ?? {}).filter(x => !x.disabled).map(x => ({ id: x.id, nome: x.id === "default" ? "Come il PC" : x.name, scelto: x.id === scelto }));

function stato() {
    const io = UserStore.getCurrentUser()?.id;
    if (!io) return null;
    const id = SelectedChannelStore.getVoiceChannelId();
    const c = id ? ChannelStore.getChannel(id) : null;
    const g = (c as any)?.guild_id as string | undefined;
    const stati = id ? Object.values(VoiceStateStore.getVoiceStatesForChannel(id)) : [];
    const arrivo = (CallStore.getCalls?.() ?? [])
        .filter(x => x?.ringing?.includes(io) && x.channelId !== id)
        .map(x => {
            const ch = ChannelStore.getChannel(x.channelId) as any;
            const chi = ch?.recipients?.[0];
            return { id: x.channelId, nome: nomeCanale(ch), gruppo: (ch?.recipients?.length ?? 0) > 1, avatar: chi ? avatar(chi) : "" };
        });
    return {
        canale: id ? {
            id, nome: nomeCanale(c), luogo: g ? GuildStore.getGuild(g)?.name ?? "" : "",
            da: stati.find(s => s.userId === io)?.connectedAt ?? 0
        } : null,
        muto: MediaEngineStore.isSelfMute(), sordo: MediaEngineStore.isSelfDeaf(),
        persone: stati.map(s => ({
            id: s.userId, io: s.userId === io, nome: nomeUtente(s.userId, g), avatar: avatar(s.userId, g),
            parla: parlano.has(s.userId), muto: s.selfMute || s.mute, sordo: s.selfDeaf || s.deaf
        })),
        uscite: dispositivi(MediaEngineStore.getOutputDevices(), MediaEngineStore.getOutputDeviceId()),
        microfoni: dispositivi(MediaEngineStore.getInputDevices(), MediaEngineStore.getInputDeviceId()),
        arrivo
    };
}

/** Riunisce i cambiamenti ravvicinati: al massimo una decina di invii al secondo. */
function aggiorna() {
    if (!attivo || prossimo) return;
    prossimo = setTimeout(() => {
        prossimo = undefined;
        try {
            const s = JSON.stringify(stato());
            if (s !== ultimo && s !== "null") { ultimo = s; Native.manda(s); }
        } catch (e) { log.error("stato", e); }
    }, 90);
}

const COMANDI: Record<string, (id: string) => unknown> = {
    muto: () => Voce.toggleSelfMute(),
    sordo: () => Voce.toggleSelfDeaf(),
    // solo dispositivi che Discord ha davvero in elenco
    uscita: id => MediaEngineStore.getOutputDevices()[id] && Dispositivi.setOutputDevice(id),
    microfono: id => MediaEngineStore.getInputDevices()[id] && Dispositivi.setInputDevice(id),
    esci: () => Canali.selectVoiceChannel(null),
    rispondi: id => Canali.selectVoiceChannel(id),
    rifiuta: id => RestAPI.post({ url: `/channels/${id}/call/stop-ringing`, body: { recipients: [UserStore.getCurrentUser().id] } })
};

async function ascolta() {
    while (attivo) {
        try {
            const r = await Native.attendi();
            if (!r || !attivo) continue;
            const { cosa, id } = JSON.parse(r);
            // si risponde o si rifiuta solo una chiamata che sta davvero squillando
            if ((cosa === "rispondi" || cosa === "rifiuta") && !stato()?.arrivo.some(a => a.id === id)) continue;
            await COMANDI[cosa]?.(id);
            aggiorna();
        } catch (e) {
            log.error("comando", e);
            await new Promise(ok => setTimeout(ok, 3000));
        }
    }
}

const ARCHIVI = () => [SelectedChannelStore, VoiceStateStore, CallStore, MediaEngineStore] as any[];

export default definePlugin({
    name: "CasaDeck",
    description: "Mostra la chiamata sul pannello di casa e permette di rispondere da lì",
    authors: [{ name: "carplay-deck", id: 0n }],
    enabledByDefault: true,
    flux: {
        SPEAKING({ userId, speakingFlags }: { userId: string; speakingFlags: number; }) {
            if (speakingFlags & 1) parlano.add(userId); else parlano.delete(userId);
            aggiorna();
        },
        CONNECTION_OPEN: () => aggiorna()
    },
    start() {
        attivo = true;
        ARCHIVI().forEach(a => a.addChangeListener(aggiorna));
        aggiorna();
        ascolta();
    },
    stop() {
        attivo = false;
        clearTimeout(prossimo);
        prossimo = undefined;
        ultimo = "";
        ARCHIVI().forEach(a => a.removeChangeListener(aggiorna));
        Native.manda("{}");
    }
});
