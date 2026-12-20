// Finestra con le novità della versione.
"use strict";

let notesLastFocus = null;
function openNotes() {
  notesLastFocus = document.activeElement;
  $("#notes").hidden = false;
  document.body.style.overflow = "hidden";
  $("#notes-x").focus();
}
function closeNotes() {
  if ($("#notes").hidden) return;
  $("#notes").hidden = true;
  document.body.style.overflow = "";
  // Segnata come letta sul server: non ricompare né qui né sugli altri dispositivi dell'utente.
  fetch("/api/notes/seen", { method: "POST" }).catch(() => {});
  if (notesLastFocus && notesLastFocus.focus) notesLastFocus.focus();
}
function maybeShowNotes(a) {
  if (a && a.version) document.querySelectorAll(".notes-ver, .app-ver").forEach(e => { e.textContent = a.version; });
  if (a && a.show_notes) setTimeout(openNotes, 400);
}
$("#notes-x").addEventListener("click", closeNotes);
$("#notes-ok").addEventListener("click", closeNotes);
$("#notes").addEventListener("click", e => { if (e.target.id === "notes") closeNotes(); });
document.addEventListener("keydown", e => { if (e.key === "Escape") closeNotes(); });
$("#notes-open").addEventListener("click", e => { e.preventDefault(); openNotes(); });
