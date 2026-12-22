// Compatta i file di una cartella pronta da pubblicare: via commenti, rientri e nomi interni leggibili.
// Rallenta chi copia, non lo impedisce. Nel repository il codice resta leggibile.
import { readdirSync, readFileSync, writeFileSync } from "node:fs";
import { extname, join } from "node:path";
import { transform } from "esbuild";

// Gli script non sono moduli e si chiamano tra loro con nomi globali: si compattano uno per uno, senza "bundle"
// né "format", così esbuild lascia stare i nomi globali e accorcia solo quelli interni alle funzioni.
const codice = tipo => async testo => (await transform(testo, { loader: tipo, minify: true, legalComments: "none" })).code;

const PER_TIPO = {
  ".js": codice("js"),
  ".css": codice("css"),
  ".webmanifest": testo => JSON.stringify(JSON.parse(testo)),
  // Gli a capo restano: tra due elementi valgono come uno spazio, toglierli sposterebbe i pulsanti.
  ".html": testo => testo.replace(/<!--[\s\S]*?-->/g, "").split("\n").map(r => r.trim()).filter(Boolean).join("\n"),
};

export async function compatta(cartella) {
  for (const voce of readdirSync(cartella, { recursive: true, withFileTypes: true })) {
    const riduci = voce.isFile() && PER_TIPO[extname(voce.name)];
    if (!riduci) continue;
    const file = join(voce.parentPath, voce.name);
    writeFileSync(file, await riduci(readFileSync(file, "utf8")));
  }
}
