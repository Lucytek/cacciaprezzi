// Eliminazione definitiva dell'account, con conferma della password.
"use strict";

function closeDelete() {
  $("#del-confirm").hidden = true;
  $("#del-open").hidden = false;
  $("#del-pw").value = "";
  $("#del-err").textContent = "";
}
$("#del-open").addEventListener("click", () => { $("#del-open").hidden = true; $("#del-confirm").hidden = false; $("#del-pw").focus(); });
$("#del-no").addEventListener("click", closeDelete);
$("#del-pw").addEventListener("keydown", e => { if (e.key === "Enter") $("#del-yes").click(); });
$("#del-yes").addEventListener("click", async () => {
  const pw = $("#del-pw").value;
  if (!pw) { $("#del-err").textContent = "Scrivi la tua password per confermare"; return; }
  $("#del-yes").disabled = true;
  try {
    await postJson("/api/account/delete", { password: pw });
    closeDelete();
    // Su questo telefono non restano ricerche recenti né iscrizioni alle notifiche.
    store.set("recent", []);
    try { const reg = await swReady(1500); const sub = reg && await reg.pushManager.getSubscription(); if (sub) await sub.unsubscribe(); } catch {}
    $("#login-user").value = "";
    showLogin();
    toast("Account e dati eliminati");
  } catch (ex) {
    if (ex.status === 401) { showLogin(); return; }
    $("#del-err").textContent = ex.code === "badpwd" ? "Password errata, riprova" : ex.message;
    $("#del-pw").value = "";
  } finally { $("#del-yes").disabled = false; }
});
