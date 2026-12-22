// Accesso e uscita.
"use strict";

let loggedIn = false;
let me = { username: "", is_admin: false, has_recovery: false };
function setMe(a) {
  me = { username: a.username || "", is_admin: !!a.is_admin, has_recovery: !!a.has_recovery };
  $("#server-card").hidden = !me.is_admin;
  $("#account-name").textContent = me.username ? `Accesso come ${me.username}${me.is_admin ? " (amministratore)" : ""}` : "";
  $("#rec-status").textContent = me.has_recovery ? "Ce l'hai già. Se l'hai perso puoi crearne uno nuovo."
    : "Non ce l'hai ancora: crealo adesso, ti serve se dimentichi la password.";
}
// Dopo un accesso riuscito (con la password o con il codice di recupero).
function enterApp(d) {
  setMe(d);
  maybeShowNotes(d);
  loggedIn = true;
  $("#view-login").hidden = true;
  $(".tabs").hidden = false;
  start();
}
function showLogin() {
  loggedIn = false;
  for (const v of ["cerca", "codici", "lista", "impostazioni"]) $("#view-" + v).hidden = true;
  $("#view-login").hidden = false;
  $("#login-form").hidden = false;
  $("#recover-form").hidden = true;
  $("#signup-form").hidden = true;
  $(".tabs").hidden = true;
  $("#page-title").textContent = "Cacciaprezzi";
  setMe({});
  setTimeout(() => ($("#login-user").value ? $("#login-pw") : $("#login-user")).focus(), 50);
}
for (const id of ["#login-user", "#login-pw"]) $(id).addEventListener("input", () => { $("#login-err").textContent = ""; });
$("#login-form").addEventListener("submit", async e => {
  e.preventDefault();
  const user = $("#login-user").value.trim(), pw = $("#login-pw").value;
  if (!user) { $("#login-err").textContent = "Inserisci il nome utente"; $("#login-user").focus(); return; }
  if (!pw) { $("#login-err").textContent = "Inserisci la password"; $("#login-pw").focus(); return; }
  const btn = $("#login-form button");
  btn.disabled = true;
  try {
    const r = await fetch("/api/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username: user, password: pw }) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) { $("#login-err").textContent = d.error || "Accesso non riuscito"; return; }
    $("#login-pw").value = "";
    enterApp(d);
  } finally { btn.disabled = false; }
});

$("#logout").addEventListener("click", async () => {
  if (!confirm("Uscire da questo dispositivo? Dovrai reinserire la password.")) return;
  await fetch("/api/logout", { method: "POST" }).catch(() => {});
  showLogin();
});
