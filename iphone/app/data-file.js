// I dati dell'app: un file nella cartella privata dell'app (iOS può svuotare localStorage, i file no).
"use strict";

const DIR = "LIBRARY";
const DATA_FILE = "cacciaprezzi.json";
const NEW_FILE = "cacciaprezzi-nuovo.json";            // scritto per intero prima di prendere il posto dell'altro
const PREVIOUS_FILE = "cacciaprezzi-precedente.json";  // com'era all'ultima apertura riuscita
const FILE_MISSING = "OS-PLUG-FILE-0008";

let phoneData = null;    // null finché il file non è letto, o se non si riesce a leggerlo: allora non si scrive nulla
let queue = Promise.resolve();

const filesystem = () => window.Capacitor.Plugins.Filesystem;
const renameFile = (from, to) => filesystem().rename({ from, to, directory: DIR, toDirectory: DIR });

async function readText(path) {
  try { return (await filesystem().readFile({ path, directory: DIR, encoding: "utf8" })).data; }
  catch (err) { if (err.code === FILE_MISSING) return null; throw err; }
}

async function writeSafely(data) {
  await filesystem().writeFile({ path: NEW_FILE, directory: DIR, data: dataText(data), encoding: "utf8" });
  await renameFile(NEW_FILE, DATA_FILE);
}

// Vero se i dati sono pronti (anche vuoti, al primo avvio). Falso se il file c'è ma non si legge.
async function loadData() {
  phoneData = null;
  try {
    let text = await readText(DATA_FILE);
    if (text === null) {
      text = await readText(NEW_FILE);  // l'app si è chiusa proprio durante la sostituzione
      if (text !== null) { phoneData = parseData(text); await renameFile(NEW_FILE, DATA_FILE); return true; }
      if (await readText(PREVIOUS_FILE) !== null) return false;
      phoneData = emptyData();
      return true;
    }
    phoneData = parseData(text);
  } catch { phoneData = null; return false; }
  queue = queue.then(keepPrevious).catch(() => {});  // è solo una sicurezza in più
  return true;
}

async function keepPrevious() {
  if (phoneData.wishlist.length) await filesystem().copy({ from: DATA_FILE, to: PREVIOUS_FILE, directory: DIR, toDirectory: DIR });
}

// Una modifica alla volta, su una copia: se il telefono non riesce a salvare, a schermo resta ciò che c'è nel file.
function changeData(edit) {
  const job = queue.then(async () => {
    if (!phoneData) throw new Error("Prima sistema il file dei dati: vai in Desideri.");
    const next = { ...phoneData, wishlist: phoneData.wishlist.map(w => ({ ...w, history: [...w.history] })) };
    const result = edit(next);
    try { await writeSafely(next); } catch { throw new Error("Non riesco a salvare: controlla lo spazio libero sul telefono."); }
    phoneData = next;
    return result;
  });
  queue = job.catch(() => {});
  return job;
}

// Mette dati nuovi al posto di quelli attuali. Un file illeggibile si sposta da parte, non si cancella.
function replaceData(data) {
  const job = queue.then(async () => {
    if (phoneData) await keepPrevious().catch(() => {});
    else await setDamagedAside();
    await writeSafely(data);
    phoneData = data;
  });
  queue = job.catch(() => {});
  return job;
}

async function setDamagedAside() {
  for (const name of [DATA_FILE, NEW_FILE]) {
    try { await renameFile(name, `cacciaprezzi-rovinato-${Date.now()}-${name === DATA_FILE ? 1 : 2}.json`); }
    catch (err) { if (err.code !== FILE_MISSING) throw err; }
  }
}

async function previousData() {
  try { const text = await readText(PREVIOUS_FILE); return text === null ? null : parseData(text); } catch { return null; }
}

function deleteAllData() {
  const job = queue.then(async () => {
    const { files } = await filesystem().readdir({ path: "", directory: DIR });
    for (const f of files) if (/^cacciaprezzi.*\.json$/.test(f.name)) await filesystem().deleteFile({ path: f.name, directory: DIR });
    localStorage.clear();
    phoneData = emptyData();
  });
  queue = job.catch(() => {});
  return job;
}
