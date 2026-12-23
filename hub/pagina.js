"use strict";
/* Tutto passa da el(): il testo non diventa mai HTML, nemmeno il nome che un computer si e' dato da solo. */
const el = (t, p = {}, ...f) => {
    const e = document.createElement(t);
    for (const [k, v] of Object.entries(p)) k.startsWith("on") ? e.addEventListener(k.slice(2), v) : k in e && k !== "list" && k !== "style" ? e[k] = v : e.setAttribute(k, v);
    e.append(...f.flat().filter(x => x != null && x !== false));
    return e;
};
const p = t => el("p", { className: "p" }, t);
const giu = (...f) => el("div", { className: "riga giu" }, ...f);
let S, scheda = "Computer";
const aperte = new Set();
const quando = t => { const s = Date.now() / 1000 - t; return !t ? "mai" : s < 90 ? "adesso" : s < 5400 ? `${Math.round(s / 60)} min fa` : s < 129600 ? `${Math.round(s / 3600)} ore fa` : `${Math.round(s / 86400)} giorni fa`; };
const grande = n => n >= 1e9 ? (n / 1e9).toFixed(1) + " Mrd" : n >= 1e6 ? (n / 1e6).toFixed(1) + " Mln" : n.toLocaleString("it");
const dollari = n => n == null ? "—" : "$" + n.toLocaleString("it", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

let tm;
function esito(t) { const e = document.getElementById("esito"); e.textContent = t; e.hidden = false; clearTimeout(tm); tm = setTimeout(() => e.hidden = true, 5000); }
async function fai(cosa, d, ok = "Salvato") {
    const r = await fetch("/api/" + cosa, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(d) });
    if (r.status === 401) return location.reload();
    const e = (await r.json()).e;
    esito(e || ok);
    await carica(true);
    return !e;
}
const modulo = (titolo, invia, ...f) => el("form", { className: "carta", onsubmit: e => { e.preventDefault(); invia(); } }, titolo && el("h3", {}, titolo), ...f);
const campo = (id, nome, props = {}) => { const i = el("input", { id, ...props }); i.pezzi = [el("label", { htmlFor: id }, nome), i]; return i; };

const SCHEDE = {
    Computer() {
        if (!S.dispositivi.length) return p("Ancora nessun computer. Il primo che si collega compare qui e aspetta la tua approvazione.");
        return S.dispositivi.map(d => {
            const s = d.stato, k = "d" + d.id;
            const permessi = Object.entries(S.permessi).map(([c, t]) => el("label", { className: "spunta" }, el("input", { type: "checkbox", name: c, checked: !!d.permessi?.[c] }), t));
            const nome = campo("n" + d.id, "Nome", { value: d.nome, maxLength: 40 });
            const dis = (azione, ok) => fai("dispositivo", { id: d.id, ...azione }, ok);
            return el("div", { className: "carta" },
                el("div", { className: "riga" }, el("span", { className: "punto " + (!d.approvato ? "attesa" : d.vivo ? "su" : "") }),
                    el("div", { className: "cresce" }, el("h3", {}, d.nome),
                        p(!d.approvato ? "Chiede di entrare" : d.vivo ? `${s.so || ""} · CPU ${s.cpu ?? "–"}% · memoria ${s.maxmem ? Math.round(100 * s.mem / s.maxmem) : "–"}%${s.temp > 0 ? ` · ${s.temp}°` : ""}` : `Ultimo contatto: ${quando(d.ultimo)}`)),
                    !d.approvato && el("button", { className: "forte", onclick: () => dis({ approvato: true }, "Approvato") }, "Approva"),
                    !d.approvato && el("button", { className: "via", onclick: () => dis({ azione: "elimina" }, "Rifiutato") }, "Rifiuta")),
                d.approvato && el("details", { open: aperte.has(k), ontoggle: e => e.target.open ? aperte.add(k) : aperte.delete(k) }, el("summary", {}, "Nome e permessi"),
                    nome.pezzi, permessi,
                    giu(el("button", { className: "forte", onclick: () => dis({ nome: nome.value, permessi: Object.fromEntries(permessi.map(l => [l.firstChild.name, l.firstChild.checked])) }) }, "Salva"),
                        el("button", { onclick: () => dis({ sposta: -1 }, "Spostato") }, "Più su"), el("button", { onclick: () => dis({ sposta: 1 }, "Spostato") }, "Più giù"),
                        el("button", { className: "via", onclick: () => confirm(`Togliere ${d.nome}? La sua chiave smette di valere.`) && dis({ azione: "elimina" }, "Tolto") }, "Togli"))));
        });
    },
    Casa() {
        const h = S.homebridge, url = campo("hu", "Indirizzo", { value: h.url }), ut = campo("hn", "Utente", { value: h.utente, autocomplete: "off" }),
            pw = campo("hp", "Password", { type: "password", placeholder: h.ha_password ? "salvata" : "", autocomplete: "new-password" }),
            ks = campo("sk", "Chiave", { type: "password", placeholder: S.steam.ha_chiave ? "salvata" : "", autocomplete: "new-password" }),
            c = S.calendari, cu = campo("cu", "Apple ID", { value: c.icloud_utente, autocomplete: "off" }),
            cp = campo("cp", "Password per le app", { type: "password", placeholder: c.ha_password ? "salvata" : "", autocomplete: "new-password" }),
            cl = campo("cl", "Link iCal privato di Google", { type: "password", placeholder: c.ha_link ? "salvato" : "", autocomplete: "off" }),
            ml = campo("ml", "Luoghi", { value: S.meteo.join(", ") });
        return [el("div", { className: "carta riga" }, el("span", { className: "punto " + (S.s.srv_ok ? "su" : "") }), el("div", { className: "cresce" }, el("h3", {}, S.s.srv_nome),
            p(S.s.srv_ok ? `CPU ${S.s.srv_cpu}% · memoria ${S.s.srv_mem}% · ${S.guest.filter(g => g.stato === "running").length} macchine accese su ${S.guest.length}` : "Non raggiungibile"))),
        modulo("Luci (Homebridge)", () => fai("homebridge", { url: url.value, utente: ut.value, password: pw.value }, "Luci collegate"),
            p(S.s.luci_ok ? `${S.luci.length} accessori` : S.s.luci_msg), url.pezzi, ut.pezzi, pw.pezzi, giu(el("button", { className: "forte" }, "Collega"))),
        modulo("Amici su Steam", () => fai("steam", { chiave: ks.value }, ks.value ? "Chiave salvata" : "Chiave tolta"),
            p(S.steam.msg || (S.steam.ha_chiave ? `${Object.values(S.amici).flat().length} in gioco adesso` : "Serve una chiave Steam Web API, gratuita, da steamcommunity.com/dev/apikey")),
            ks.pezzi, giu(el("button", { className: "forte" }, "Salva"))),
        modulo("Calendari", () => fai("calendari", { utente: cu.value, password: cp.value, link: cl.value }, "Calendari salvati"),
            p(c.msg || (c.ha_password || c.ha_link ? `${c.n} eventi nei prossimi 14 giorni` : "iCloud: Apple ID e una password per le app (account.apple.com). Google: il link iCal privato del calendario.")),
            cu.pezzi, cp.pezzi, cl.pezzi, giu(el("button", { className: "forte" }, "Salva"),
                (c.ha_password || c.ha_link) && el("button", { className: "via", type: "button", onclick: () => fai("calendari", { azione: "togli" }, "Calendari tolti") }, "Togli"))),
        modulo("Meteo", () => fai("meteo", { luoghi: ml.value }, "Luoghi salvati"),
            p("Un riquadro per luogo, separati da virgole."), ml.pezzi, giu(el("button", { className: "forte" }, "Salva")))];
    },
    IA() {
        const i = S.ia, l = i.lavori;
        return [el("div", { className: "grandi" }, [["Oggi", i.oggi], ["Ultimi 30 giorni", i.mese]].map(([t, v]) => el("div", { className: "carta" }, p(t), el("b", { className: "num" }, dollari(v.costo)), p(grande(v.token) + " token")))),
        p("Stima a prezzi di listino dell'API. Con un abbonamento non è quello che paghi. I modelli senza un listino noto non entrano nel totale."),
        el("h2", {}, "Per modello"), el("table", {}, el("tr", {}, el("th", {}, "Modello"), ...["Richieste", "Token", "A listino"].map(t => el("th", { className: "num" }, t))),
            i.modelli.map(m => el("tr", {}, el("td", {}, m.nome), el("td", { className: "num" }, m.richieste.toLocaleString("it")), el("td", { className: "num" }, grande(m.token)), el("td", { className: "num" }, dollari(m.costo))))),
        el("h2", {}, "Lavori"), l.ok ? [p(`${l.corso} in corso · ${l.coda} in coda · ${l.fatti} fatti · ${l.fermi} fermi`), l.ultimi.map(x => el("div", { className: "carta" }, el("h3", {}, x.titolo), p([x.stato, x.modello].filter(Boolean).join(" · "))))] : p("agent-dashboard non risponde")];
    },
    Box() {
        const file = el("input", { type: "file", accept: "image/*", id: "sf" });
        const carica_sfondo = async () => {
            const f = file.files[0];
            if (!f) return esito("Scegli un'immagine");
            // ridotta qui, a 1024x600 come lo schermo del box, presa dal centro
            const im = await createImageBitmap(f), c = el("canvas", { width: 1024, height: 600 });
            const r = Math.max(1024 / im.width, 600 / im.height), w = im.width * r, h = im.height * r;
            c.getContext("2d").drawImage(im, (1024 - w) / 2, (600 - h) / 2, w, h);
            const b = await new Promise(ok => c.toBlob(ok, "image/jpeg", 0.88));
            const dati = await new Promise(ok => { const l = new FileReader(); l.onload = () => ok(String(l.result).split(",")[1]); l.readAsDataURL(b); });
            await fai("sfondo", { dati }, "Sfondo caricato: arriva al box entro mezzo minuto");
        };
        return [p("Lo sfondo del box quando non suona niente. Vale per ogni deckd che serve il pannello; sul box si accende e si spegne da Opzioni."),
            el("div", { className: "carta" }, el("h3", {}, "Sfondo"),
                S.sfondo ? el("img", { src: "/sfondo.jpg?" + S.sfondo, alt: "Sfondo attuale", className: "anteprima" }) : p("Nessuno sfondo: c'è il gradiente."),
                el("label", { htmlFor: "sf" }, "Immagine (si adatta a 1024×600, presa dal centro)"), file,
                giu(el("button", { className: "forte", type: "button", onclick: carica_sfondo }, "Carica"),
                    S.sfondo && el("button", { className: "via", type: "button", onclick: () => fai("sfondo", { azione: "togli" }, "Sfondo tolto") }, "Togli")))];
    },
    WiFi() {
        const s = campo("ws", "Nome della rete", { maxLength: 32 }), w = campo("wp", "Password", { type: "password", autocomplete: "new-password" });
        return [p("Le reti che il box userà quando il cavo USB non c'è. Le password restano qui e si danno solo al box."),
            S.wifi.map(n => el("div", { className: "carta riga" }, el("h3", { className: "cresce" }, n), el("button", { className: "via", onclick: () => fai("wifi", { ssid: n, azione: "elimina" }, "Tolta") }, "Togli"))),
            modulo("Aggiungi una rete", () => fai("wifi", { ssid: s.value, password: w.value }), s.pezzi, w.pezzi, giu(el("button", { className: "forte" }, "Aggiungi")))];
    },
    Distribuzione() {
        const dest = campo("dd", "Macchina", { placeholder: "utente@indirizzo" });
        const noti = S.dispositivi.filter(d => d.ssh), vecchi = noti.filter(d => d.versione !== S.versione);
        const installa = h => fai("distribuisci", { dest: h }, "Partita");
        return [modulo("Installa deckd su una macchina", () => installa(dest.value),
            p(`Serve Linux e l'accesso SSH. Se dopo l'installazione non si ricollega, torna da sola alla versione di prima. Versione dell'hub: ${S.versione}`), dest.pezzi,
            giu(el("button", { className: "forte" }, "Installa"), vecchi.length > 0 && el("button", { type: "button", onclick: async () => { for (const d of vecchi) await installa(d.ssh); } }, `Aggiorna tutti (${vecchi.length})`)),
            el("details", { open: aperte.has("ssh"), ontoggle: e => e.target.open ? aperte.add("ssh") : aperte.delete("ssh") }, el("summary", {}, "Chiave SSH dell'hub"), p("Va aggiunta a ~/.ssh/authorized_keys della macchina."), el("pre", {}, S.chiave_ssh))),
        noti.map(d => el("div", { className: "carta riga" }, el("span", { className: "punto " + (d.vivo ? "su" : "") }), el("div", { className: "cresce" }, el("h3", {}, d.nome), p(`${d.ssh} · ${d.versione || "spento"}${d.vivo && d.versione !== S.versione ? " · da aggiornare" : ""}`)),
            el("button", { onclick: () => installa(d.ssh) }, "Aggiorna"))),
        Object.entries(S.distribuzioni).map(([h, l]) => el("div", { className: "carta" }, el("h3", {}, h + (l.fine === "ok" ? " · riuscita" : l.fine ? " · non riuscita" : " · in corso")), el("pre", {}, l.righe.join("\n"))))];
    },
    Accesso() {
        const w = campo("np", "Password, almeno 10 caratteri", { type: "password", minLength: 10, autocomplete: "new-password" });
        return modulo(S.ha_password ? "Cambia la password" : "Scegli una password", () => fai("password", { password: w.value }, "Password salvata"),
            p("Serve per entrare dal telefono o da un computer non collegato."), w.pezzi, giu(el("button", { className: "forte" }, "Salva")));
    }
};

const campi = () => [...document.querySelectorAll("#corpo input")];
const valore = i => i.type === "checkbox" ? i.checked : i.value;
function disegna() {
    document.getElementById("nav").replaceChildren(...Object.keys(SCHEDE).map(n => {
        const b = el("button", { onclick: () => { scheda = n; disegna(); } }, n);
        if (n === scheda) b.setAttribute("aria-current", "page");
        return b;
    }));
    document.getElementById("corpo").replaceChildren(...[SCHEDE[scheda]()].flat(3).filter(Boolean));
    campi().forEach(i => i.iniziale = valore(i));
}
async function carica(forza) {
    const r = await fetch("/api/stato");
    if (r.status === 401) return location.reload();
    S = await r.json();
    /* finche' si sta compilando qualcosa la pagina non si rifa' sotto le dita */
    if (forza || !(document.activeElement?.matches("#corpo input") || campi().some(i => valore(i) !== i.iniziale))) disegna();
}
carica(true);
setInterval(() => carica(false).catch(() => { }), 4000);
