// Avvio: va caricato per ultimo, usa le funzioni di tutti gli altri file.
"use strict";

function start() {
  renderRecent();
  show(location.hash.slice(1).split("-")[0] || "cerca");
  const qp = new URLSearchParams(location.search).get("q");
  if (qp && !current) { $("#q").value = qp; runSearch(qp); }
}

if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
fetch("/api/auth", { credentials: "same-origin" }).then(r => r.json()).then(a => {
  $("#signup-line").hidden = !a.signup;
  if (a.logged) { setMe(a); loggedIn = true; start(); maybeShowNotes(a); }
  else {
    showLogin();
    if (!a.configured) $("#login-err").textContent = "Nessun account creato sul server.";
  }
}).catch(() => { $("#results").innerHTML = ""; toast("Server non raggiungibile"); showLogin(); });
