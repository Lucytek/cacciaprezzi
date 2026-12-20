// Accesso e uscita.
"use strict";

let loggedIn = false;
let me = { username: "", is_admin: false };
function setMe(a) {
  me = { username: a.username || "", is_admin: !!a.is_admin };
  $("#server-card").hidden = !me.is_admin;
  $("#account-name").textContent = me.username ? `Accesso come ${me.username}${me.is_admin ? " (amministratore)" : ""}` : "";
}
function showLogin() {
  loggedIn = false;
  for (const v of ["cerca", "codici", "lista", "impostazioni"]) $("#view-" + v).hidden = true;
  $("#view-login").hidden = false;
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
    setMe(d);
    maybeShowNotes(d);
    loggedIn = true;
    $("#view-login").hidden = true;
    $(".tabs").hidden = false;
    start();
  } finally { btn.disabled = false; }
});

$("#logout").addEventListener("click", async () => {
  if (!confirm("Uscire da questo dispositivo? Dovrai reinserire la password.")) return;
  await fetch("/api/logout", { method: "POST" }).catch(() => {});
  showLogin();
});
