// "Salva una copia", "Ripristina", "Cancella tutti i dati" e cosa fare se il file dei dati è rovinato.
"use strict";

const countText = n => n === 1 ? "1 prodotto" : `${n} prodotti`;
const dayText = ts => ts ? new Date(ts * 1000).toLocaleDateString("it-IT", { day: "numeric", month: "long", year: "numeric" }) : "data sconosciuta";

// Dopo un cambio di tutti i dati si ridisegna la schermata aperta.
function redrawAll() {
  $("#data-problem").hidden = !!phoneData;
  $("#data-count").textContent = phoneData ? `Ora in lista: ${countText(phoneData.wishlist.length)}.` : "I dati non si leggono: scegli cosa fare qui sopra.";
  $("#save-copy").disabled = !phoneData;
  refreshStatus("");
  renderRecent();
  if (!$("#view-lista").hidden) loadWishlist();
  if (current && !$("#view-cerca").hidden) { current.in_wishlist = inWishlist(current.key); renderResults(); }
}

// Un'app per iPhone non può salvare file da sola: si apre il pannello Condividi (File, Mail, AirDrop…).
async function shareFile(name, text) {
  const { Filesystem, Share } = window.Capacitor.Plugins, place = { path: name, directory: "CACHE" };
  const { uri } = await Filesystem.writeFile({ ...place, data: text, encoding: "utf8" });
  try { await Share.share({ title: name, files: [uri] }); return true; }
  catch { return false; }  // pannello chiuso senza scegliere
  finally { Filesystem.deleteFile(place).catch(() => {}); }
}

async function saveCopy() {
  if (!phoneData.wishlist.length) { toast("La lista è vuota: non c'è nulla da salvare"); return; }
  const day = new Date().toLocaleDateString("sv-SE");  // 2026-12-31
  try { if (await shareFile(`cacciaprezzi-copia-${day}.json`, dataText(phoneData))) toast("Copia pronta"); }
  catch { toast("Non riesco a preparare la copia"); }
}

async function useData(data, done) {
  try { await replaceData(data); redrawAll(); toast(done); refreshPrices(); }
  catch { toast("Non riesco a salvare: i dati di prima sono ancora al loro posto"); }
}

async function restoreCopy(file) {
  let data;
  try { data = parseData(await file.text()); } catch (err) { alert(`${err.message} Non è cambiato nulla.`); return; }
  const mine = phoneData ? phoneData.wishlist.length : 0;
  const question = `Il file contiene ${countText(data.wishlist.length)} (salvato: ${dayText(data.saved)}).` +
    (mine ? ` Prenderà il posto di quello che hai ora: ${countText(mine)}.` : "") + " Continuare?";
  if (confirm(question)) await useData(data, "Lista ripristinata");
}

async function eraseAll() {
  if (!confirm("Cancellare lista desideri, storico dei prezzi e ricerche recenti da questo iPhone? Non si può annullare.")) return;
  try { await deleteAllData(); current = null; $("#results").innerHTML = ""; $("#q").value = ""; redrawAll(); toast("Dati cancellati"); }
  catch { toast("Non sono riuscito a cancellare tutto: riprova"); }
}

// ---------- file rovinato ----------
let previous = null;
async function showDataProblem() {
  previous = await previousData();
  $("#use-previous").hidden = !previous;
  if (previous) $("#use-previous").textContent = `Usa la copia automatica (${countText(previous.wishlist.length)}, ${dayText(previous.saved)})`;
  redrawAll();
}

$("#data-problem").addEventListener("click", async e => {
  const action = e.target.id;
  if (action === "retry-data") { if (await loadData()) redrawAll(); else toast("Il file non si legge ancora"); }
  if (action === "use-previous") await useData(previous, "Lista recuperata");
  if (action === "restart-data" && confirm("Ricominciare con una lista vuota? Il file rovinato resta da parte sul telefono.")) await useData(emptyData(), "Lista nuova pronta");
});
$("#save-copy").addEventListener("click", saveCopy);
$("#erase-all").addEventListener("click", eraseAll);
document.querySelectorAll("[data-restore]").forEach(b => b.addEventListener("click", () => $("#restore-file").click()));
$("#restore-file").addEventListener("change", async e => {
  const [file] = e.target.files;
  if (file) await restoreCopy(file);
  e.target.value = "";  // così si può scegliere di nuovo lo stesso file
});
