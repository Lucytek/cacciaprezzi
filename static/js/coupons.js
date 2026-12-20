// Codici sconto dei negozi trovati.
"use strict";

async function loadCoupons(shops) {
  const box = $("#coupons");
  if (!box) return;
  try {
    const res = await api("/api/coupons?" + shops.map(s => "shop=" + encodeURIComponent(s)).join("&"));
    if (!$("#coupons")) return;
    const any = res.some(x => x.codes.length);
    const down = res.length && res.every(x => x.status === "non_disponibile");
    const day = d => { try { return new Date(d).toLocaleDateString("it-IT", { day: "numeric", month: "short" }); } catch { return d; } };
    const codeRow = c => `<div class="coupon">
        <button class="code" data-code="${esc(c.code)}" aria-label="Copia il codice ${esc(c.code)}">${esc(c.code)}</button>
        <span class="small">${c.discount ? `<b>${esc(c.discount)}</b> ` : ""}${esc(c.desc || "")}</span>
        <span class="small muted">${c.verified ? `Funzionava il ${esc(day(c.verified))}` : "Non verificato"}${c.used ? ` · usato ${c.used} volte` : ""} · ${esc(c.source)}</span>
      </div>`;
    const shopMsg = x => x.status === "non_disponibile" ? "Fonti dei codici non raggiungibili in questo momento"
      : "Nessun codice pubblico per questo negozio";
    $("#coupons").innerHTML = `<h3>Codici sconto</h3>
      ${down ? `<div class="small muted">Le fonti dei codici sconto non rispondono in questo momento (succede se riceviamo troppe richieste). Riprova tra una mezz'ora con “Aggiorna”.</div>`
      : res.map(x => `<div class="offer" style="display:block"><div class="row between"><span class="shop">${esc(x.shop)}</span>
          <a class="small" href="${safeUrl(x.source_url || x.search_url)}" target="_blank" rel="noopener noreferrer">${x.source_url ? "Tutti i codici" : "Cerca altri"}</a></div>
        ${x.codes.length ? x.codes.map(codeRow).join("") : `<div class="small muted" style="margin-top:4px">${shopMsg(x)}</div>`}</div>`).join("")}
      ${down ? "" : `<div class="small muted" style="margin-top:6px">${any ? "Tocca un codice per copiarlo. La data indica l'ultimo utilizzo riuscito segnalato: provalo comunque alla cassa." : "Non ho trovato codici pubblici per questi negozi."}</div>`}`;
    $("#coupons").addEventListener("click", async e => {
      const b = e.target.closest("[data-code]");
      if (!b) return;
      try { await navigator.clipboard.writeText(b.dataset.code); toast("Codice copiato"); } catch { toast(b.dataset.code); }
    });
  } catch {
    if ($("#coupons")) $("#coupons").innerHTML = `<h3>Codici sconto</h3><div class="small muted">Ricerca codici non riuscita.</div>`;
  }
}
