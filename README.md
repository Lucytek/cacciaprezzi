<p align="center">
  <img src="docs/images/logo.png" alt="Logo di Cacciaprezzi" width="128">
</p>

<h1 align="center">Cacciaprezzi</h1>

<p align="center">Trova l'offerta migliore tra i negozi online che spediscono in Italia, con storico prezzi e avvisi sul telefono</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/licenza-tutti%20i%20diritti%20riservati-555?style=flat-square" alt="Tutti i diritti riservati"></a>
  <img src="https://img.shields.io/badge/Python-3.12+-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.12+">
  <img src="https://img.shields.io/badge/app-PWA-5A0FC8?style=flat-square&logo=pwa&logoColor=white" alt="Progressive Web App">
  <img src="https://img.shields.io/badge/self--hosted-Linux-FCC624?style=flat-square&logo=linux&logoColor=black" alt="Self-hosted su Linux">
</p>

<p align="center">
  <a href="#vetrina">Vetrina</a> ·
  <a href="#funzionalità">Funzionalità</a> ·
  <a href="#installazione">Installazione</a> ·
  <a href="#gestione">Gestione</a> ·
  <a href="#sviluppo">Sviluppo</a> ·
  <a href="#licenza">Licenza</a>
</p>

> [!NOTE]
> Progetto personale, pensato per girare su un piccolo server di casa e aprirsi dal telefono. Legge pagine pubbliche dei negozi: va usato solo per uso personale e nel rispetto delle condizioni d'uso dei siti.

## Vetrina

<p align="center">
  <img src="docs/images/ricerca.png" alt="Risultati di una ricerca con prezzo finale, negozio e punteggio" width="32%">
  <img src="docs/images/storico.png" alt="Storico prezzi e consiglio compra o aspetta" width="32%">
  <img src="docs/images/desideri.png" alt="Lista desideri con prezzo obiettivo" width="32%">
</p>

Da sinistra: i risultati di una ricerca, lo storico prezzi con il consiglio e la lista desideri.

## Funzionalità

| Funzione | Cosa fa |
|---|---|
| Confronto prezzi | Legge Idealo (decine di negozi) e i negozi che pubblicano dati strutturati (MediaWorld, PC Componentes, Conrad, Kaufland…) |
| Prezzo finale reale | Prezzo con spedizione per l'Italia e IVA inclusa; segnala i negozi UE ed extra UE (possibile dogana) |
| Risultati puliti | Esclude usato, ricondizionato e accessori, a meno che non li cerchi esplicitamente |
| Punteggio | Prezzo 66%, affidabilità del negozio 18%, provenienza 10%, spedizione nota 6% |
| Compra o aspetta | Storico prezzi e consiglio basato sul calendario italiano (Black Friday, saldi, Prime Day…) |
| Codici sconto | Sezione dedicata: tocchi un negozio pronto o scrivi il nome del sito. Solo codici usati con successo o verificati negli ultimi 14 giorni, incrociando hotdeals.com, Topnegozi e Picodi; compaiono anche sotto i risultati di una ricerca |
| Lista desideri | Controllo automatico ogni 6 ore e notifica push quando il prezzo scende o raggiunge l'obiettivo |
| Più utenti | Ogni account ha la sua lista desideri e le sue notifiche; gli amministratori gestiscono il server |
| Account | Codice di recupero per la password dimenticata (senza email), eliminazione dell'account dall'app, pagina Privacy e assistenza (`/privacy`). Registrazione dal sito, senza email: massimo `MAX_UTENTI` account (100 se non indicato), si chiude con `REGISTRAZIONE=chiusa` |
| Copia della lista | Scarica in un file i prodotti seguiti e il loro storico |
| App per iPhone | Senza account: lista e storico stanno sul telefono, il server cerca solo prezzi e codici |
| Codice a barre | Scrivi il numero (o inquadralo, nell'app per iPhone) e l'app riconosce il prodotto |
| Leggera | Circa 50–90 MB di RAM, processore fermo quando non cerchi |

## Installazione

Testato su **Ubuntu 26.04**, con [Tailscale](https://tailscale.com) per aprire l'app dal telefono in HTTPS.

1. Clona il repo e crea l'ambiente Python:
   ```sh
   git clone https://github.com/Lucytek/cacciaprezzi.git ~/prezzi && cd ~/prezzi
   python3 -m venv venv
   ```
2. Nel pannello di Tailscale, in **DNS**, attiva **HTTPS Certificates**.
3. Installa il servizio (dipendenze, icone, servizio systemd e HTTPS dentro Tailscale):
   ```sh
   sudo bash installa-servizio.sh
   ```
4. Sul telefono, con Tailscale attivo, apri `https://<nome-del-server>.<tua-tailnet>.ts.net` → **Aggiungi a schermata Home** → Impostazioni → **Attiva notifiche**.

### Accesso da internet senza Tailscale (facoltativo)

```sh
sudo bash attiva-funnel.sh
```

Chiede una password per l'app (almeno 10 caratteri), verifica che le API siano protette e solo dopo attiva Tailscale Funnel. Protezioni incluse: sessione di 90 giorni con cookie sicuro, blocco di 15 minuti dopo 5 password sbagliate, richieste da altri siti rifiutate.

Per tornare solo privato:

```sh
sudo tailscale funnel reset && sudo tailscale serve --bg --https=443 http://127.0.0.1:8787
```

## Gestione

| Cosa | Comando |
|---|---|
| Stato | `systemctl status cacciaprezzi` |
| Log | `journalctl -u cacciaprezzi -n 50` |
| Riavvio dopo modifiche | `sudo systemctl restart cacciaprezzi` |
| Account | `./venv/bin/python -m app.utenti elenco \| aggiungi NOME [--admin] \| password NOME \| codice NOME \| elimina NOME` |
| Rinominare il server in Tailscale | `sudo bash rinomina.sh NUOVO_NOME` |

Opzioni del servizio: `CHECK_HOURS` (ogni quante ore ricontrollare la lista desideri), `NOTIFY_WEBHOOK` (inoltro facoltativo delle notifiche, per esempio verso n8n), `HOST` e `PORT`. Per l'app iPhone: `APP_IPHONE=spenta` la mette in pausa, `LIMITI_IPHONE` alza o abbassa i limiti (`2` = doppio).

I dati restano in `data/` (database e chiavi delle notifiche), che non fa parte del repo.

## Sviluppo

| Percorso | Ruolo |
|---|---|
| `app/main.py` | Avvio del server, elenco degli indirizzi e file statici |
| `app/api/` | Risposte alle richieste, un file per argomento (accesso, ricerca, lista, importazione, notifiche, stato) |
| `app/config.py` | Impostazioni del server e versione dell'app |
| `app/published.py` | Sceglie l'interfaccia da mostrare: la copia compattata, oppure `static/` se manca |
| `app/cached_search.py` | Ricerca con cache in memoria, storico e consiglio |
| `app/wish_check.py` | Controllo di un prodotto della lista e notifiche di ribasso |
| `app/scheduler.py` | Controllo periodico della lista e avviso di nuova versione |
| `app/importer.py` | Lettura della lista desideri di Amazon |
| `app/search/engine.py` | Flusso completo di una ricerca: da qui conviene iniziare a leggere |
| `app/search/web.py` | Download delle pagine e motori di ricerca |
| `app/search/public_web.py` | Apre le pagine esterne solo se portano a siti pubblici, anche dopo un rinvio |
| `app/search/shops.py` | Lettura di Idealo e delle pagine dei negozi |
| `app/search/matching.py` | Riconosce se un'offerta è del prodotto cercato |
| `app/search/ranking.py` | Doppioni, prezzi sospetti e punteggio |
| `app/search/ai_check.py`, `app/search/explain.py` | Controllo delle offerte dubbie e spiegazione dei risultati vuoti |
| `app/search/price_history.py` | Storico dei prezzi Amazon |
| `app/search/shop_codes.py` | Codici sconto: lettura delle fonti, con pausa se una ci blocca |
| `app/search/discounts.py`, `app/search/editorial_codes.py` | Lettura delle pagine di hotdeals.com, Topnegozi e Picodi |
| `app/confirmed_codes.py` | Incrocia le fonti e sceglie i codici da proporre |
| `app/codes.py` | Codici salvati, negozi pronti da toccare e aggiornamento graduale |
| `app/advice.py` | Consiglio "compra o aspetta" in base a storico e calendario |
| `app/db.py` | Database SQLite (storico e liste) |
| `app/auth.py`, `app/utenti.py`, `app/setpass.py` | Login e gestione degli account |
| `app/recovery.py`, `app/api/self_service.py` | Registrazione, codice di recupero della password ed eliminazione dell'account dall'app |
| `app/barcode.py` | Dal codice a barre al nome del prodotto (Open Food Facts, poi ricerca web) |
| `app/api/phone.py`, `app/phone_check.py` | Indirizzi `/api/phone/`, usati dall'app iPhone senza account |
| `app/limits.py` | Quante richieste può fare l'app iPhone, per indirizzo e in totale |
| `app/signed_urls.py` | Firma le pagine dei negozi affidate al telefono: il server apre solo quelle scelte da lui |
| `app/push.py` | Notifiche push (Web Push) e webhook |
| `static/` | Interfaccia web installabile (PWA): `index.html`, `style.css`, `sw.js`, `privacy.html` |
| `static/js/` | Codice dell'interfaccia, un file per schermata o argomento; `native.js` e `base.js` vanno per primi e `app.js` per ultimo |
| `iphone/` | Versione per l'App Store fatta con Capacitor: `prepara.js` unisce l'interfaccia di `static/` e il codice di `iphone/app/`, e ci scrive l'indirizzo del server preso dalla variabile `CACCIAPREZZI_SERVER` |
| `iphone/app/` | Solo per iPhone: file dei dati (`data-file.js`, `data-format.js`), lista e storico (`phone-wishlist.js`), chiamate al server (`phone-api.js`), aggiornamento dei prezzi, copie, codice a barre |
| `codemagic.yaml` | Compilazione della versione per iPhone su un Mac online |
| `tools/compatta.js`, `tools/pubblica.js` | Compattano l'interfaccia per la pubblicazione e per l'app iPhone |
| `tools/make_icons.py` | Genera le icone dell'app |

A ogni nuova versione aggiorna `APP_VERSION` in `app/config.py` e, in `static/index.html`, testi e data della finestra `#notes`: compare una volta a ogni utente. Il testo della notifica di aggiornamento si scrive in `UPDATE_PUSH` (`app/scheduler.py`) e parte da sola al riavvio del servizio.

In `static/index.html` le parti tra `<!--web-->` e `<!--/web-->` esistono solo nella web app, quelle in `<!--iphone … iphone-->` solo nell'app per iPhone.

Quando modifichi un file in `static/`, aumenta il numero `?v=` in `index.html` e quello in `sw.js`: i telefoni scaricano così la versione nuova.

Il codice in `static/` resta leggibile: agli utenti arriva una copia compattata, che non sta nel repository. Per aggiornare il servizio, dopo `git pull` nella sua cartella, da un clone con gli stessi file:

```sh
npm ci && npm run pubblica -- ~/prezzi
sudo systemctl restart cacciaprezzi
```

La copia ha come nome l'impronta dei file di partenza. Al riavvio il server usa solo quella giusta; se manca mostra `static/` e lo scrive nel log. Per controllare cosa è online si ricrea la copia e si confrontano i file.

**Limiti noti:** Amazon, eBay, Trovaprezzi ed Euronics bloccano le letture automatiche senza browser, quindi i loro prezzi arrivano solo quando compaiono su Idealo. Se un sito cambia grafica, va aggiornata la parte che lo legge in `app/search/shops.py`.

## Licenza

Copyright (c) 2026 Lucytek. [Tutti i diritti riservati](LICENSE). Le librerie di altri autori restano soggette alle loro licenze.

Sviluppato da [Lucytek](https://github.com/Lucytek).
