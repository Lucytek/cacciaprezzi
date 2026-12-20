// Codici sconto dei negozi trovati.
"use strict";

function couponDay(d) {
  try { return new Date(d).toLocaleDateString("it-IT", { day: "numeric", month: "short" }); } catch { return d; }
}

// Se si conoscono solo le ultime lettere, il codice intero si prende sul sito che lo pubblica.
function codeButton(c) {
  if (c.code) return `<button class="code" data-code="${esc(c.code)}" aria-label="Copia il codice ${esc(c.code)}">${esc(c.code)}</button>`;
  return `<a class="code" href="${safeUrl(c.url)}" target="_blank" rel="noopener noreferrer" aria-label="Apri ${esc(c.sources[0])} per prendere il codice che finisce con ${esc(c.tail)}">…${esc(c.tail)} · prendi su ${esc(c.sources[0])} ↗</a>`;
}

function couponProof(c) {
  const parts = [];
  if (c.verified) parts.push(`usato con successo il ${couponDay(c.verified)}`, c.used === 1 ? "1 utilizzo" : `${c.used} utilizzi`, `risparmio medio ${eur(c.saving)}`);
  if (c.checked) parts.push(`verificato il ${couponDay(c.checked)}`);
  if (c.expires) parts.push(`scade il ${couponDay(c.expires)}`);
  const text = parts.join(" · ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function couponRow(c) {
  return `<div class="coupon">
        ${codeButton(c)}
        <span class="small">${c.discount ? `<b>${esc(c.discount)}</b> ` : ""}${esc(c.desc || "")}</span>
        <span class="small muted">${esc(couponProof(c))} · ${c.sources.length > 1 ? `<b class="good-t">${c.sources.length} fonti:</b> ` : ""}${esc(c.sources.join(", "))}</span>
      </div>`;
}

async function copyCoupon(e) {
  const b = e.target.closest("[data-code]");
  if (!b) return;
  try { await navigator.clipboard.writeText(b.dataset.code); toast("Codice copiato"); } catch { toast(b.dataset.code); }
}

async function loadCoupons(shops) {
  const box = $("#coupons");
  if (!box) return;
  try {
    const res = await api("/api/coupons?" + shops.map(s => "shop=" + encodeURIComponent(s)).join("&"));
    if (!$("#coupons")) return;
    const any = res.some(x => x.codes.length);
    const down = res.length && res.every(x => x.status === "non_disponibile");
    const shopMsg = x => x.status === "non_disponibile" ? "Fonti dei codici non raggiungibili in questo momento"
      : "Nessun codice confermato di recente";
    $("#coupons").innerHTML = `<h3>Codici sconto</h3>
      ${down ? `<div class="small muted">Le fonti dei codici sconto non rispondono in questo momento (succede se riceviamo troppe richieste). Riprova tra qualche ora.</div>`
      : res.map(x => `<div class="offer" style="display:block"><div class="row between"><span class="shop">${esc(x.shop)}</span>
          <a class="small" href="${safeUrl(x.search_url)}" target="_blank" rel="noopener noreferrer">Cerca altri</a></div>
        ${x.codes.length ? x.codes.map(couponRow).join("") : `<div class="small muted" style="margin-top:4px">${shopMsg(x)}</div>`}</div>`).join("")}
      ${down ? "" : `<div class="small muted" style="margin-top:6px">${any ? "Tocca un codice per copiarlo. Solo codici usati o verificati negli ultimi 14 giorni." : "Mostro solo codici usati o verificati negli ultimi 14 giorni."}</div>`}`;
    $("#coupons").addEventListener("click", copyCoupon);
  } catch {
    if ($("#coupons")) $("#coupons").innerHTML = `<h3>Codici sconto</h3><div class="small muted">Ricerca codici non riuscita.</div>`;
  }
}
