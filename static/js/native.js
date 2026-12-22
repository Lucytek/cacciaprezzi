// Cosa cambia tra la web app e la versione per iPhone (cartella iphone/). Va caricato per primo.
"use strict";

const NATIVE = !!(window.Capacitor && window.Capacitor.isNativePlatform && window.Capacitor.isNativePlatform());

// Nell'app per iPhone gli avvisi ad app chiusa non ci sono: non vanno promessi.
const alertText = (web, iphone) => NATIVE ? iphone : web;

// Pannello Condividi del telefono, dove c'è.
const canShare = NATIVE || !!navigator.share;
async function shareText(title, text, url) {
  const share = NATIVE ? d => window.Capacitor.Plugins.Share.share(d) : d => navigator.share(d);
  try { await share({ title, text, url }); } catch {}  // pannello chiuso senza scegliere
}
