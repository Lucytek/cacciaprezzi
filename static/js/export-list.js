// Scarica la propria lista desideri in un file, che l'app per iPhone apre con "Ripristina".
"use strict";

function downloadFile(file) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(file);
  a.download = file.name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 60000);
}

$("#export-list").addEventListener("click", async e => {
  const b = e.currentTarget;
  b.disabled = true;
  try {
    const data = await api("/api/wishlist/export");
    if (!data.wishlist.length) { toast("La tua lista è vuota"); return; }
    const day = new Date().toLocaleDateString("sv-SE");  // 2026-12-31
    const file = new File([JSON.stringify(data)], `cacciaprezzi-lista-${day}.json`, { type: "application/json" });
    // Su iPhone la web app aperta dalla Home non scarica file: si passa dal pannello Condividi, "Salva su File".
    if (isIOS && navigator.canShare && navigator.canShare({ files: [file] })) {
      try { await navigator.share({ files: [file] }); return; }
      catch (err) { if (err.name === "AbortError") return; }
    }
    downloadFile(file);
    toast("Lista scaricata");
  } catch (err) { toast(err.message); }
  finally { b.disabled = false; }
});
