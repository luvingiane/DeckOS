/*
 * CasaDeck: connects Discord to the home panel (deckd).
 * SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Only the voice state goes out: channel, names, avatars, who speaks, mute. No messages, no token.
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
const Voice = findByPropsLazy("toggleSelfMute", "toggleSelfDeaf");
const Devices = findByPropsLazy("setInputDevice", "setOutputDevice");
const Channels = findByPropsLazy("selectVoiceChannel", "selectChannel");

const speak = new Set<string>();
let active = false, next: ReturnType<typeof setTimeout> | undefined, last = "";

const nameUser = (id: string, guild?: string | null) => {
    const u = UserStore.getUser(id) as any;
    return (guild && GuildMemberStore.getNick(guild, id)) || u?.globalName || u?.username || "User";
};
const avatar = (id: string, guild?: string | null) => {
    try { return UserStore.getUser(id)?.getAvatarURL(guild ?? null, 128, false) ?? ""; } catch { return ""; }
};
const nameChannel = (c?: Channel | null) =>
    c?.name || (c as any)?.recipients?.map((r: string) => nameUser(r)).join(", ") || "Call";

/** Audio devices seen by Discord, with the chosen one marked. */
const devices = (d: Record<string, { id: string; name: string; disabled: boolean; }>, chosen: string) =>
    Object.values(d ?? {}).filter(x => !x.disabled).map(x => ({ id: x.id, name: x.id === "default" ? "Same as the PC" : x.name, chosen: x.id === chosen }));

function state() {
    const io = UserStore.getCurrentUser()?.id;
    if (!io) return null;
    const id = SelectedChannelStore.getVoiceChannelId();
    const c = id ? ChannelStore.getChannel(id) : null;
    const g = (c as any)?.guild_id as string | undefined;
    const states = id ? Object.values(VoiceStateStore.getVoiceStatesForChannel(id)) : [];
    const incoming = (CallStore.getCalls?.() ?? [])
        .filter(x => x?.ringing?.includes(io) && x.channelId !== id)
        .map(x => {
            const ch = ChannelStore.getChannel(x.channelId) as any;
            const chi = ch?.recipients?.[0];
            return { id: x.channelId, name: nameChannel(ch), group: (ch?.recipients?.length ?? 0) > 1, avatar: chi ? avatar(chi) : "" };
        });
    return {
        channel: id ? {
            id, name: nameChannel(c), place: g ? GuildStore.getGuild(g)?.name ?? "" : "",
            since: states.find(s => s.userId === io)?.connectedAt ?? 0
        } : null,
        mute: MediaEngineStore.isSelfMute(), deaf: MediaEngineStore.isSelfDeaf(),
        people: states.map(s => ({
            id: s.userId, io: s.userId === io, name: nameUser(s.userId, g), avatar: avatar(s.userId, g),
            speaks: speak.has(s.userId), mute: s.selfMute || s.mute, deaf: s.selfDeaf || s.deaf
        })),
        outputs: devices(MediaEngineStore.getOutputDevices(), MediaEngineStore.getOutputDeviceId()),
        mics: devices(MediaEngineStore.getInputDevices(), MediaEngineStore.getInputDeviceId()),
        incoming
    };
}

/** What the plugin finds in Discord's stores, into deckd's log: when Discord changes them the panel goes silent. */
let said = false;
function diag(why: string) {
    const f = (o: any, m: string) => typeof o?.[m];
    try {
        Native.send(JSON.stringify({
            error: `${why}: user ${f(UserStore, "getCurrentUser")}/${!!(UserStore as any)?.getCurrentUser?.()} ` +
                `voice ${f(SelectedChannelStore, "getVoiceChannelId")} calls ${f(CallStore, "getCalls")} ` +
                `states ${f(VoiceStateStore, "getVoiceStatesForChannel")} media ${f(MediaEngineStore, "isSelfMute")}/${f(MediaEngineStore, "getOutputDevices")}`
        }));
    } catch (e) { Native.send(JSON.stringify({ error: `${why}: ${String(e)}` })); }
}

/** Groups close changes together: at most about ten sends a second. */
function update() {
    if (!active || next) return;
    next = setTimeout(() => {
        next = undefined;
        try {
            const s = JSON.stringify(state());
            if (s !== last && s !== "null") { last = s; Native.send(s); }
            else if (s === "null" && !said) { said = true; diag("no state"); }
        } catch (e) {
            log.error("state", e);
            // into deckd's log too: Discord does not write the renderer's errors anywhere
            try { Native.send(JSON.stringify({ error: String((e as any)?.stack ?? e).slice(0, 400) })); } catch { }
        }
    }, 90);
}

const COMMANDS: Record<string, (id: string) => unknown> = {
    mute: () => Voice.toggleSelfMute(),
    deaf: () => Voice.toggleSelfDeaf(),
    // only devices Discord really has in its list
    output: id => MediaEngineStore.getOutputDevices()[id] && Devices.setOutputDevice(id),
    mic: id => MediaEngineStore.getInputDevices()[id] && Devices.setInputDevice(id),
    exit: () => Channels.selectVoiceChannel(null),
    answer: id => Channels.selectVoiceChannel(id),
    reject: id => RestAPI.post({ url: `/channels/${id}/call/stop-ringing`, body: { recipients: [UserStore.getCurrentUser().id] } })
};

async function listen() {
    while (active) {
        try {
            const r = await Native.wait();
            if (!r || !active) continue;
            const { what, id } = JSON.parse(r);
            // only a call that is really ringing can be answered or rejected
            if ((what === "answer" || what === "reject") && !state()?.incoming.some(a => a.id === id)) continue;
            await COMMANDS[what]?.(id);
            update();
        } catch (e) {
            log.error("command", e);
            await new Promise(ok => setTimeout(ok, 3000));
        }
    }
}

const ARCHIVI = () => [SelectedChannelStore, VoiceStateStore, CallStore, MediaEngineStore] as any[];

export default definePlugin({
    name: "CasaDeck",
    description: "Shows the call on the home panel and lets you answer from there",
    authors: [{ name: "carplay-deck", id: 0n }],
    enabledByDefault: true,
    flux: {
        SPEAKING({ userId, speakingFlags }: { userId: string; speakingFlags: number; }) {
            if (speakingFlags & 1) speak.add(userId); else speak.delete(userId);
            update();
        },
        CONNECTION_OPEN: () => update()
    },
    start() {
        active = true;
        ARCHIVI().forEach(a => a.addChangeListener(update));
        update();
        listen();
    },
    stop() {
        active = false;
        clearTimeout(next);
        next = undefined;
        last = "";
        ARCHIVI().forEach(a => a.removeChangeListener(update));
        Native.send("{}");
    }
});
