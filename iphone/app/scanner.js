// Lettura del codice a barre con la fotocamera.
"use strict";

const ANY_CODE = 17, BACK_CAMERA = 1, PORTRAIT = 1;
const SCAN_CANCELLED = "OS-PLUG-BARC-0006", CAMERA_DENIED = "OS-PLUG-BARC-0007";

async function scanBarcode() {
  let code;
  try {
    const r = await window.Capacitor.Plugins.CapacitorBarcodeScanner.scanBarcode({
      hint: ANY_CODE, cameraDirection: BACK_CAMERA, scanOrientation: PORTRAIT, vibrateOnScan: true,
      scanInstructions: "Inquadra il codice a barre del prodotto", scanButton: false, scanText: " ",
      cancelButtonAccessibilityLabel: "Annulla",
      torchButtonOnAccessibilityLabel: "Spegni la torcia", torchButtonOffAccessibilityLabel: "Accendi la torcia",
    });
    code = String(r.ScanResult || "").trim();
  } catch (err) {
    if (err.code === SCAN_CANCELLED) return;
    toast(err.code === CAMERA_DENIED ? "Consenti la fotocamera in Impostazioni → Cacciaprezzi" : "Lettura non riuscita, riprova");
    return;
  }
  if (!/^(\d{8}|\d{12,14})$/.test(code)) { toast("Questo non è il codice a barre di un prodotto"); return; }
  $("#q").value = code;
  runSearch(code);
}
$("#scan").addEventListener("click", scanBarcode);
