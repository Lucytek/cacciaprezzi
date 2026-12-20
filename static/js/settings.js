// Impostazioni: notifiche push e stato del server.
"use strict";

const isIOS = /iphone|ipad|ipod/i.test(navigator.userAgent);
const standalone = matchMedia("(display-mode: standalone)").matches || navigator.standalone;
const pushSupported = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;

function b64ToBytes(b64) {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from(raw, c => c.charCodeAt(0));
}

async function enablePush() {
  if (!pushSupported) { toast(isIOS && !standalone ? "Apri l'app dall'icona sulla Home per attivare le notifiche" : "Questo browser non supporta le notifiche"); return false; }
  const perm = await Notification.requestPermission();
  if (perm !== "granted") { toast("Notifiche non autorizzate"); return false; }
  const reg = await swReady();
  if (!reg) { toast("Notifiche non disponibili in questo browser"); return false; }
  const { key } = await api("/api/push/key");
  let sub = await reg.pushManager.getSubscription();
  if (!sub) sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToBytes(key) });
  await api("/api/push/subscribe", { method: "POST", body: JSON.stringify(sub.toJSON()) });
  toast("Notifiche attive");
  return true;
}

function maybeAskPush() {
  if (pushSupported && Notification.permission === "default" && !store.get("pushAsked", false)) {
    store.set("pushAsked", true);
    setTimeout(() => { if (confirm("Vuoi ricevere una notifica quando il prezzo scende?")) enablePush().then(loadSettingsStatus); }, 400);
  }
}

function swReady(ms = 4000) {
  return Promise.race([navigator.serviceWorker.ready, new Promise(r => setTimeout(() => r(null), ms))]);
}

async function loadSettingsStatus() {
  const st = $("#push-status");
  $("#ios-hint").hidden = !(isIOS && !standalone);
  if (!pushSupported) { st.textContent = isIOS && !standalone ? "Aggiungi l'app alla schermata Home per usare le notifiche." : "Questo browser non supporta le notifiche."; return; }
  if (Notification.permission === "denied") { st.textContent = "Notifiche bloccate: riattivale dalle impostazioni del browser."; return; }
  const reg = await swReady();
  if (!reg) { st.textContent = "Notifiche non disponibili: apri l'app dall'indirizzo https:// di Tailscale."; return; }
  const sub = await reg.pushManager.getSubscription();
  st.textContent = Notification.permission === "denied" ? "Notifiche bloccate: riattivale dalle impostazioni del browser."
    : sub ? "Attive su questo dispositivo." : "Non attive su questo dispositivo.";
  $("#push-enable").hidden = !!sub;
}

async function loadSettings() {
  loadSettingsStatus();
  if (!me.is_admin) return;
  try {
    const h = await api("/api/health");
    const aiTxt = !h.ai ? "" : !h.ai.enabled ? " · Controllo AI spento" : h.ai.ok ? ` · Controllo AI attivo (${h.ai.model})` : ` · Controllo AI non raggiungibile (${h.ai.model})`;
    const ebTxt = !h.ebay ? "" : !h.ebay.configured ? " · eBay non configurato" : h.ebay.error ? ` · eBay: errore (${h.ebay.error})` : " · eBay attivo";
    $("#health").textContent = `Attivo · RAM massima usata ${h.max_ram_mb} MB · ${h.users} account · ${h.wishlist} prodotti seguiti in totale · controllo ogni ${h.check_hours} ore${aiTxt}${ebTxt}`;
  } catch { $("#health").textContent = "Server non raggiungibile"; }
}

$("#push-enable").addEventListener("click", () => enablePush().then(loadSettingsStatus));
$("#push-test").addEventListener("click", async () => {
  try { const r = await api("/api/push/test", { method: "POST" }); toast(r.sent ? "Notifica di prova inviata" : "Nessun dispositivo iscritto: attiva prima le notifiche"); }
  catch (err) { toast(err.message); }
});
