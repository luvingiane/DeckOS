document.getElementById("f").onsubmit = async ev => {
    ev.preventDefault();
    const r = await fetch("/api/enter", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ password: document.getElementById("pw").value }) });
    if (r.ok) location.reload(); else document.getElementById("e").textContent = (await r.json()).e;
};
