// Perché manca un prezzo, sconto Amazon e controllo AI: riquadri usati nei risultati e nella lista.
"use strict";

// Sopra i risultati: a quale prodotto corrisponde un codice a barre.
function barcodeNote(b) {
  if (!b) return "";
  return `<div class="ai-note small"><span>${b.name ? `Codice ${esc(b.code)}: <b>${esc(b.name)}</b>. Controlla che sia il tuo prodotto.`
    : `Non conosco il codice ${esc(b.code)}: prova a scrivere marca e modello.`}</span></div>`;
}

// Riquadro "Controllo AI": cosa ha verificato e scartato l'AI locale del server.
function aiNote(a) {
  if (!a) return "";
  const icon = `<svg aria-hidden="true" viewBox="0 0 24 24" class="ai-ico"><path d="M12 3l1.8 4.6L18 9.4l-4.2 1.8L12 16l-1.8-4.8L6 9.4l4.2-1.8z"/><path d="M19 15l.8 2 2 .8-2 .8-.8 2-.8-2-2-.8 2-.8z"/></svg>`;
  if (a.status === "occupato" || a.status === "non_disponibile") {
    return `<div class="ai-note muted small">${icon}<span>Controllo AI non disponibile in questo momento: risultati filtrati con le regole normali.</span></div>`;
  }
  if (!a.removed || !a.removed.length) {
    return a.checked ? `<div class="ai-note small">${icon}<span>Controllo AI: ${a.checked} ${a.checked === 1 ? "offerta dubbia verificata" : "offerte dubbie verificate"}, sono il prodotto cercato.</span></div>` : "";
  }
  const n = a.removed.length;
  return `<details class="ai-note small">
    <summary>${icon}<span>Controllo AI: ${n === 1 ? "esclusa 1 offerta" : `escluse ${n} offerte`} che non ${n === 1 ? "era" : "erano"} il prodotto cercato</span></summary>
    ${a.removed.map(x => `<div class="ai-removed"><span>${esc(x.title)}</span><span class="muted">${esc(x.shop)} · ${eur(x.total)}</span></div>`).join("")}
    <div class="muted" style="margin-top:6px">L'AI gira sul server dell'app: confronta marca, modello, variante e capacità. Può sbagliare, soprattutto con titoli molto generici.</div>
  </details>`;
}

// Perché una ricerca non ha offerte: riquadro con il motivo, i paesi fuori UE e i siti non leggibili.
function whyBox(w) {
  if (!w) return "";
  const rows = (w.abroad || []).map(c => `<a class="why-row" href="${safeUrl(c.url)}" target="_blank" rel="noopener noreferrer">
      <span>eBay · ${esc(c.country)} (${c.count})</span><span>da ${eur(c.from)}</span></a>`).join("");
  return `<div class="why" role="status">
      <h3>${esc(w.title)}</h3><p>${esc(w.text)}</p>
      ${rows ? `<div class="why-rows">${rows}</div><div class="why-note">Comprando fuori UE paghi anche IVA (22%) ed eventuale dogana all'arrivo.</div>` : ""}
    </div>` + whySites(w);
}

function whySites(w) {
  const sites = (w && w.elsewhere) || [];
  if (!sites.length) return "";
  return `<div class="why-sites">Compare anche su<br>${sites.map(s =>
      `<a href="${safeUrl(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.site)}</a>`).join("")}
    <div class="small" style="margin-top:4px">Questi siti non permettono di leggere i prezzi in automatico.</div></div>`;
}

// Versione breve per la lista desideri.
function whyLine(w) {
  if (!w) return `<div class="why-line">Nessun prezzo ancora: al prossimo controllo lo cerco.</div>`;
  const where = (w.abroad || []).length ? ` (${w.abroad.map(c => c.country).join(", ")})` : "";
  return `<div class="why-line">Nessun prezzo: ${esc(w.title.charAt(0).toLowerCase() + w.title.slice(1))}${esc(where)}</div>`;
}

// Prezzo Amazon di adesso rispetto a quello abituale (mediana degli ultimi 30 giorni visti dall'app).
function amazonLine(a) {
  if (!a) return "";
  const link = `<a href="${safeUrl(a.url)}" target="_blank" rel="noopener noreferrer">Amazon ${eur(a.price)}</a>`;
  if (a.deal) return `<div class="small" style="margin-top:4px"><span class="badge good">Sconto Amazon −${a.pct}%</span>${link} · di solito ${eur(a.usual)}${a.lowest ? " · minimo degli ultimi 30 giorni" : ""}</div>`;
  const note = a.usual == null ? `imparo il prezzo abituale: ${a.days} ${a.days === 1 ? "giorno" : "giorni"} su ${a.min_days}`
    : a.pct <= -5 ? `più caro del solito (${eur(a.usual)})` : "prezzo abituale, nessuno sconto";
  return `<div class="small muted" style="margin-top:4px">${link} · ${note}</div>`;
}
