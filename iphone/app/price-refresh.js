// Aggiorna i prezzi della lista quando si apre l'app: ad app chiusa il telefono non lavora.
"use strict";

const CHECK_EVERY = 6 * 3600;
let refreshing = false;

const refreshStatus = text => { $("#refresh-status").textContent = text; };

// Ridisegna solo la scheda cambiata, e non mentre ha aperto il grafico o l'obiettivo.
function redrawCard(w) {
  const card = w && $("#lista-" + w.id);
  if (card && !$("#tr-" + w.id).innerHTML && !$("#tf-" + w.id).innerHTML) card.outerHTML = wishCard(w);
}

async function refreshPrices() {
  if (refreshing || !phoneData) return;
  const due = phoneData.wishlist.filter(w => nowSeconds() - w.checked > CHECK_EVERY).sort((a, b) => a.checked - b.checked);
  if (!due.length) return;
  refreshing = true;
  let missed = 0;
  try {
    for (const [i, w] of due.entries()) {
      refreshStatus(`Aggiorno i prezzi: ${i + 1} di ${due.length}…`);
      try { if (inWishlist(w.key)) redrawCard((await checkPrice(w.id)).item); }
      catch (err) {
        if (err.stop) { refreshStatus(`${err.message} Vedi gli ultimi prezzi salvati.`); return; }
        missed++;
      }
    }
    refreshStatus(missed ? `Prezzi aggiornati, tranne ${missed}: riproverò alla prossima apertura.` : "Prezzi aggiornati adesso.");
  } finally { refreshing = false; }
}
document.addEventListener("visibilitychange", () => { if (!document.hidden) refreshPrices(); });
