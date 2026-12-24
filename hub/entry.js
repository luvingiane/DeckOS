/* The hub's entry page: Italian unless English was chosen on the main page. */
const IT = { "Wrong password": "Password sbagliata", "Password not chosen yet: log in from the computer": "Password non ancora scelta: entra dal computer",
             "Too many attempts: try again in five minutes": "Troppi tentativi: riprova tra cinque minuti" };
const it = (localStorage.getItem("lang") || "it") === "it";
if (it) {
    document.getElementById("hint").textContent = "Da un computer collegato si entra senza password, col lanciatore «casa-hub».";
    document.getElementById("go").textContent = "Entra";
}
document.getElementById("f").onsubmit = async ev => {
    ev.preventDefault();
    const r = await fetch("/api/enter", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password: document.getElementById("pw").value }) });
    if (r.ok) location.reload();
    else { const e = (await r.json()).e; document.getElementById("e").textContent = it ? IT[e] || e : e; }
};
