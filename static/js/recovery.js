// Codice di recupero: si usa nell'accesso se si dimentica la password, si rifà da Impostazioni → Codice di recupero.
"use strict";

// Chiamata al server che restituisce anche il tipo di errore (es. "badpwd"), non solo il messaggio.
async function postJson(path, body) {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin", body: JSON.stringify(body) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(d.error || "Il server non risponde. Riprova."); e.code = d.code; e.status = r.status; throw e; }
  return d;
}

// Mostra il codice e aspetta che l'utente dica di averlo salvato.
function showCode(code) {
  $("#code-val").textContent = code;
  $("#code").hidden = false;
  document.body.style.overflow = "hidden";
  $("#code-ok").focus();
  return new Promise(done => {
    $("#code-ok").onclick = () => {
      $("#code").hidden = true;
      $("#code-val").textContent = "";
      document.body.style.overflow = "";
      done();
    };
  });
}
$("#code-copy").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText($("#code-val").textContent); toast("Codice copiato"); }
  catch { toast("Tieni premuto sul codice per copiarlo"); }
});

// ----- nell'accesso: password dimenticata -----
function toggleRecover(open) {
  $("#login-form").hidden = open;
  $("#recover-form").hidden = !open;
  $("#rec-err").textContent = "";
  if (open) { $("#rec-user").value = $("#login-user").value.trim(); setTimeout(() => ($("#rec-user").value ? $("#rec-code") : $("#rec-user")).focus(), 50); }
}
$("#forgot-open").addEventListener("click", e => { e.preventDefault(); toggleRecover(true); });
$("#forgot-close").addEventListener("click", e => { e.preventDefault(); toggleRecover(false); });

$("#recover-form").addEventListener("submit", async e => {
  e.preventDefault();
  const err = $("#rec-err"), user = $("#rec-user").value.trim(), code = $("#rec-code").value.trim();
  const pw = $("#rec-pw").value, pw2 = $("#rec-pw2").value;
  if (!user || !code) { err.textContent = "Scrivi nome utente e codice di recupero"; return; }
  if (pw.length < 10) { err.textContent = "La nuova password deve avere almeno 10 caratteri"; return; }
  if (pw !== pw2) { err.textContent = "Le due password non coincidono"; return; }
  const btn = $("#recover-form button[type=submit]");
  btn.disabled = true;
  try {
    const d = await postJson("/api/recover", { username: user, code, password: pw });
    for (const id of ["#rec-code", "#rec-pw", "#rec-pw2"]) $(id).value = "";
    toast("Password cambiata");
    await showCode(d.recovery);   // il codice usato non vale più: ecco quello nuovo
    d.has_recovery = true;
    enterApp(d);
  } catch (ex) { err.textContent = ex.message; }
  finally { btn.disabled = false; }
});

// ----- in Impostazioni: codice nuovo -----
function closeNewCode() {
  $("#rec-confirm").hidden = true;
  $("#rec-open").hidden = false;
  $("#rec-new-pw").value = "";
  $("#rec-new-err").textContent = "";
}
$("#rec-open").addEventListener("click", () => { $("#rec-open").hidden = true; $("#rec-confirm").hidden = false; $("#rec-new-pw").focus(); });
$("#rec-no").addEventListener("click", closeNewCode);
$("#rec-new-pw").addEventListener("keydown", e => { if (e.key === "Enter") $("#rec-yes").click(); });
$("#rec-yes").addEventListener("click", async () => {
  const pw = $("#rec-new-pw").value;
  if (!pw) { $("#rec-new-err").textContent = "Scrivi la tua password per confermare"; return; }
  $("#rec-yes").disabled = true;
  try {
    const d = await postJson("/api/account/recovery", { password: pw });
    closeNewCode();
    await showCode(d.recovery);
    setMe({ ...me, has_recovery: true });
  } catch (ex) {
    if (ex.status === 401) { showLogin(); return; }
    $("#rec-new-err").textContent = ex.code === "badpwd" ? "Password errata, riprova" : ex.message;
    $("#rec-new-pw").value = "";
  } finally { $("#rec-yes").disabled = false; }
});
