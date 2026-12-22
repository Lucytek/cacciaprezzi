// Funzioni usate da tutte le schermate: elementi, formati, memoria del dispositivo, chiamate al server.
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const eur = n => n == null ? "—" : n.toLocaleString("it-IT", { style: "currency", currency: "EUR" });
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const safeUrl = u => /^https?:\/\//i.test(u || "") ? esc(u) : "#";
// Le foto dei prodotti sono dei negozi: nell'app per iPhone non si mostrano.
const photo = url => url && !NATIVE ? `<img src="${safeUrl(url)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : "";
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch {} },
};

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.remove("show"), 2600);
}

async function api(path, opts = {}) {
  if (NATIVE) return phoneApi(path, opts);  // iphone/app/phone-api.js
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, credentials: "same-origin", ...opts });
  const data = await r.json().catch(() => ({}));
  if (r.status === 401 && data.login) { showLogin(); throw new Error("Accesso richiesto"); }
  if (!r.ok) throw new Error(data.error || "Il server non risponde. Riprova.");
  return data;
}
