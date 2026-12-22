// Prepara www/, la cartella che finisce dentro la versione per iPhone: interfaccia della web app (static/) senza le parti
// solo web, più il codice dell'iPhone (app/). Ci scrive anche l'indirizzo del server, che non sta nel repository:
// si passa con la variabile CACCIAPREZZI_SERVER.
import { cpSync, readdirSync, readFileSync, renameSync, rmSync, writeFileSync } from "node:fs";
import { basename, dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { compatta } from "../tools/compatta.js";

const QUI = dirname(fileURLToPath(import.meta.url));
const STATIC = join(QUI, "..", "static"), WWW = join(QUI, "www"), JS = join(WWW, "js"), PAGINA = join(WWW, "index.html");
const ESCLUSI = new Set(["sw.js", "manifest.webmanifest", "badge-96.png", "privacy.html"]);  // servono solo alla web app
const SEGNAPOSTO = '"INDIRIZZO_SERVER"';

function indirizzo() {
  const s = (process.env.CACCIAPREZZI_SERVER || "").replace(/\/$/, "");
  if (!/^https:\/\/[^/\s"]+$/.test(s)) {
    console.error("Imposta CACCIAPREZZI_SERVER con l'indirizzo del server, per esempio https://nome.ts.net");
    process.exit(1);
  }
  return s;
}

// In index.html: <!--web-->…<!--/web--> esiste solo nella web app, <!--iphone … iphone--> solo qui.
function paginaIphone(html) {
  const pagina = html.replace(/<!--web-->[\s\S]*?<!--\/web-->/g, "").replace(/<!--iphone([\s\S]*?)iphone-->/g, "$1")
    .replace(/<link rel="manifest"[^>]*>\s*/, "");
  if (/<!--\/?(web|iphone)|iphone-->|type="password"/.test(pagina)) throw new Error("index.html: segni web/iphone non chiusi bene");
  return pagina;
}

function scriviIndirizzo(server) {
  const file = join(JS, "phone-api.js"), testo = readFileSync(file, "utf8");
  if (testo.split(SEGNAPOSTO).length !== 2) throw new Error("In app/phone-api.js manca il posto dell'indirizzo");
  writeFileSync(file, testo.replace(SEGNAPOSTO, JSON.stringify(server)));
}

// Solo file dell'app e chiamate al nostro server: nell'app iPhone le foto dei negozi non ci sono.
function aggiungiRegole(file, server) {
  const regole = `default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self'; ` +
    `connect-src 'self' ${server}; base-uri 'none'; form-action 'none'`;
  const testo = readFileSync(file, "utf8"), segno = '<meta charset="utf-8">';
  if (testo.split(segno).length !== 2) throw new Error("Manca il posto delle regole in " + basename(file));
  writeFileSync(file, testo.replace(segno, `${segno}\n<meta http-equiv="Content-Security-Policy" content="${regole}">`));
}

function togliScriptNonUsati(pagina) {
  const usati = new Set([...pagina.matchAll(/src="\/js\/([^"?]+)/g)].map(m => m[1])), presenti = readdirSync(JS);
  for (const f of usati) if (!presenti.includes(f)) throw new Error("Manca js/" + f);
  for (const f of presenti) if (!usati.has(f)) rmSync(join(JS, f));
}

const server = indirizzo();
rmSync(WWW, { recursive: true, force: true });
cpSync(STATIC, WWW, { recursive: true, filter: f => !ESCLUSI.has(basename(f)) });
renameSync(join(WWW, "privacy-iphone.html"), join(WWW, "privacy.html"));
cpSync(join(QUI, "app"), JS, { recursive: true });
const pagina = paginaIphone(readFileSync(PAGINA, "utf8"));
writeFileSync(PAGINA, pagina);
togliScriptNonUsati(pagina);
scriviIndirizzo(server);
for (const file of [PAGINA, join(WWW, "privacy.html")]) aggiungiRegole(file, server);
await compatta(WWW);
console.log("App copiata in www/");
