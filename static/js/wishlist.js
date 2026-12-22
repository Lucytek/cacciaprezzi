// Lista desideri: schede dei prodotti e loro pulsanti.
"use strict";

async function loadWishlist() {
  const box = $("#wishlist");
  box.innerHTML = `<div class="loading"><div class="spinner"></div>Carico la lista…</div>`;
  try {
    const items = await api("/api/wishlist");
    if (!items.length) {
      box.innerHTML = `<div class="empty"><h2>La tua lista è vuota</h2>Cerca un prodotto e tocca “Aggiungi ai desideri”: ${alertText("ti avviso quando il prezzo scende", "qui vedrai se il prezzo scende")}.<br><br><a href="#cerca"><button class="primary">Cerca un prodotto</button></a></div>`;
      return;
    }
    box.innerHTML = items.map(wishCard).join("");
    const id = location.hash.match(/lista-(\d+)/);
    if (id && $("#lista-" + id[1])) $("#lista-" + id[1]).scrollIntoView({ block: "center" });
  } catch (err) {
    box.innerHTML = `<div class="empty">${esc(err.message)}</div>`;
  }
}

function wishCard(w) {
  const diff = w.last_price != null && w.added_price != null ? w.last_price - w.added_price : 0;
  const hit = w.target != null && w.last_price != null && w.last_price <= w.target;
  return `<div class="card" id="lista-${w.id}">
    <div class="product">
      ${photo(w.image)}
      <div style="flex:1;min-width:0">
        <h3>${esc(w.title)}</h3>
        ${w.last_price == null ? whyLine(w.why) : `<div class="row between"><span class="price">${eur(w.last_price)}</span>
          ${diff < -0.009 ? `<span class="badge good">−${eur(-diff)}</span>` : diff > 0.009 ? `<span class="badge bad">+${eur(diff)}</span>` : `<span class="badge">invariato</span>`}</div>`}
        <div class="small muted">${esc(w.best_shop || "")}${w.target != null ? ` · obiettivo ${eur(w.target)}` : ""}${hit ? " · obiettivo raggiunto" : ""}</div>
        ${amazonLine(w.amazon)}
      </div>
    </div>
    ${sparkline(w.history)}
    <div class="small muted">${w.checked ? `Controllato ${new Date(w.checked * 1000).toLocaleString("it-IT", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}` : "In attesa del primo controllo"}</div>
    <div class="row gap wrap" style="margin-top:8px">
      ${w.best_url ? `<a href="${safeUrl(w.best_url)}" target="_blank" rel="noopener noreferrer"><button class="small primary">Vai al negozio</button></a>` : ""}
      <button class="small" data-act="open" data-q="${esc(w.query)}">Confronta</button>
      <button class="small" data-act="trend" data-id="${w.id}" aria-expanded="false">Andamento</button>
      <button class="small" data-act="target" data-id="${w.id}" data-t="${w.target ?? ""}">Obiettivo</button>
      <button class="small" data-act="del" data-id="${w.id}" aria-label="Rimuovi ${esc(w.title)}">Rimuovi</button>
    </div>
    <div id="tr-${w.id}"></div>
    <div id="tf-${w.id}"></div>
  </div>`;
}

$("#wishlist").addEventListener("click", async e => {
  const b = e.target.closest("[data-act]");
  if (!b) return;
  const id = b.dataset.id;
  if (b.dataset.act === "open") {
    location.hash = "#cerca";
    $("#q").value = b.dataset.q;
    runSearch(b.dataset.q);
  } else if (b.dataset.act === "trend") {
    const box = $("#tr-" + id);
    const open = b.getAttribute("aria-expanded") === "true";
    b.setAttribute("aria-expanded", String(!open));
    b.classList.toggle("on", !open);
    if (open) { box.innerHTML = ""; return; }
    loadTrend(id, store.get("trendDays", 30));
  } else if (b.dataset.act === "period") {
    store.set("trendDays", +b.dataset.days);
    loadTrend(id, +b.dataset.days);
  } else if (b.dataset.act === "check") {
    b.disabled = true; b.textContent = "Aggiorno…";
    try {
      const r = await api(`/api/wishlist/${id}/check`, { method: "POST" });
      toast(r.price != null ? `Prezzo attuale ${eur(r.price)}${r.notified ? " · notifica inviata" : ""}` : r.why ? r.why.title : "Nessuna offerta trovata ora");
      loadWishlist();
    } catch (err) { toast(err.message); b.disabled = false; b.textContent = "Aggiorna ora"; }
  } else if (b.dataset.act === "del") {
    if (!confirm(alertText("Rimuovere dalla lista desideri? Lo storico prezzi resta salvato.", "Rimuovere dalla lista desideri? Si cancella anche il suo storico dei prezzi."))) return;
    await api(`/api/wishlist/${id}`, { method: "DELETE" }).catch(() => {});
    toast("Rimosso");
    loadWishlist();
  } else if (b.dataset.act === "target") {
    editTarget(id, b.dataset.t);
  }
});

function editTarget(id, target) {
  const box = $("#tf-" + id);
  box.innerHTML = `<form class="target-form" novalidate><input type="number" inputmode="decimal" step="0.01" min="0" value="${esc(target)}" placeholder="Prezzo obiettivo" aria-label="Prezzo obiettivo in euro"><button class="primary" type="submit">Salva</button></form><div class="err"></div>`;
  const f = box.querySelector("form"), inp = f.querySelector("input"), er = box.querySelector(".err");
  inp.addEventListener("input", () => { er.textContent = ""; });
  f.addEventListener("submit", async ev => {
    ev.preventDefault();
    const v = inp.value.trim().replace(",", ".");
    if (v && (isNaN(+v) || +v <= 0)) { er.textContent = "Inserisci un importo valido"; return; }
    await api(`/api/wishlist/${id}`, { method: "PATCH", body: JSON.stringify({ target: v || null }) });
    toast(v ? "Obiettivo salvato" : "Obiettivo rimosso");
    loadWishlist();
  });
  inp.focus();
}
