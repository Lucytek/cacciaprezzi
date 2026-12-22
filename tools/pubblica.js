// Crea la copia compattata di static/ che il server mostra agli utenti: npm run pubblica -- /cartella/del/servizio
// Finisce in pubblicata/<impronta di static/>: il server, quando si avvia, usa solo quella nata dai suoi stessi file
// (vedi app/published.py). Quella vecchia resta in uso fino al riavvio.
import { createHash } from "node:crypto";
import { cpSync, mkdirSync, readdirSync, readFileSync, renameSync, rmSync, statSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { compatta } from "./compatta.js";

const PROGETTO = join(dirname(fileURLToPath(import.meta.url)), "..");
const DA_TENERE = 2;  // la copia nuova e quella in uso fino al riavvio

/** Lo stesso calcolo di fingerprint() in app/published.py. */
function impronta(progetto) {
  const cartella = join(progetto, "static"), h = createHash("sha256");
  const file = readdirSync(cartella, { recursive: true, withFileTypes: true }).filter(v => v.isFile())
    .map(v => relative(cartella, join(v.parentPath, v.name))).sort();
  for (const f of file) h.update(f + "\0").update(readFileSync(join(cartella, f)));
  return h.update(readFileSync(join(progetto, "tools", "compatta.js"))).digest("hex").slice(0, 16);
}

function togliVecchie(cartella) {
  const copie = readdirSync(cartella).map(n => ({ n, quando: statSync(join(cartella, n)).ctimeMs }));
  copie.sort((a, b) => b.quando - a.quando);
  for (const { n } of copie.slice(DA_TENERE)) rmSync(join(cartella, n), { recursive: true });
}

const servizio = resolve(process.argv[2] || PROGETTO), qui = impronta(PROGETTO);
if (impronta(servizio) !== qui) {
  console.error("I file di static/ in " + servizio + " sono diversi da questi: aggiorna prima le due cartelle.");
  process.exit(1);
}
const copie = join(servizio, "pubblicata"), finale = join(copie, qui), provvisoria = join(copie, ".in-corso");
mkdirSync(copie, { recursive: true });
rmSync(provvisoria, { recursive: true, force: true });
cpSync(join(PROGETTO, "static"), provvisoria, { recursive: true });
await compatta(provvisoria);
rmSync(finale, { recursive: true, force: true });
renameSync(provvisoria, finale);
togliVecchie(copie);
console.log("Copia pronta: " + finale);
