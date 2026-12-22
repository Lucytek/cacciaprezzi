// Creazione di un account dalla schermata di accesso.
"use strict";

function toggleSignup(open) {
  $("#login-form").hidden = open;
  $("#signup-form").hidden = !open;
  $("#new-err").textContent = "";
  if (open) setTimeout(() => $("#new-user").focus(), 50);
}
$("#signup-open").addEventListener("click", e => { e.preventDefault(); toggleSignup(true); });
$("#signup-close").addEventListener("click", e => { e.preventDefault(); toggleSignup(false); });

$("#signup-form").addEventListener("submit", async e => {
  e.preventDefault();
  const err = $("#new-err"), user = $("#new-user").value.trim(), pw = $("#new-pw").value;
  if (!user) { err.textContent = "Scegli un nome utente"; return; }
  if (pw.length < 10) { err.textContent = "La password deve avere almeno 10 caratteri"; return; }
  if (pw !== $("#new-pw2").value) { err.textContent = "Le due password non coincidono"; return; }
  const btn = $("#signup-form button[type=submit]");
  btn.disabled = true;
  err.textContent = "";
  try {
    const d = await postJson("/api/signup", { username: user, password: pw });
    for (const id of ["#new-user", "#new-pw", "#new-pw2"]) $(id).value = "";
    await showCode(d.recovery);
    enterApp({ ...d, has_recovery: true });
  } catch (ex) { err.textContent = ex.message; }
  finally { btn.disabled = false; }
});
