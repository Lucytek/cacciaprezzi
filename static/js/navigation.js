// Passaggio tra le schede Cerca, Codici, Desideri e Impostazioni.
"use strict";

const TITLES = { cerca: "Cerca", codici: "Codici sconto", lista: "Lista desideri", impostazioni: "Impostazioni" };
function show(view) {
  if (!loggedIn) return;
  if (!TITLES[view]) view = "cerca";
  if (!NATIVE) $("#view-login").hidden = true;
  for (const v of Object.keys(TITLES)) $("#view-" + v).hidden = v !== view;
  document.querySelectorAll(".tab").forEach(t => t.classList.toggle("on", t.dataset.view === view));
  $("#page-title").textContent = TITLES[view];
  if (view === "codici") loadCodeShops();
  if (view === "lista") loadWishlist();
  if (view === "impostazioni") loadSettings();
}
window.addEventListener("hashchange", () => show(location.hash.slice(1).split("-")[0]));
