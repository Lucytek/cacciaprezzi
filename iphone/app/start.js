// Avvio dell'app per iPhone: si entra subito, senza account. Va caricato per ultimo.
"use strict";

const loggedIn = true;       // le schermate in comune lo chiedono: qui non c'è nessun accesso da fare
const maybeAskPush = () => {};  // nessuna notifica ad app chiusa
const loadSettings = () => redrawAll();

(async () => {
  const ready = await loadData();
  renderRecent();
  if (!ready) location.hash = "#lista";  // è lì che si vede cosa fare
  show(location.hash.slice(1).split("-")[0] || "cerca");
  if (ready) refreshPrices();
  else showDataProblem();
})();
