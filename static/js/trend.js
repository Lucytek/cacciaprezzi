// Andamento del prezzo: grafico e statistiche di un prodotto della lista.
"use strict";

const PERIODS = [[30, "30 giorni"], [180, "6 mesi"], [365, "1 anno"]];
const fmtDay = ts => new Date(ts * 1000).toLocaleDateString("it-IT", { day: "numeric", month: "short" });

// series: [{pts, cls, area}] – la prima serie è quella principale (punti min/max).
function trendChart(series, days) {
  const W = 320, H = 150, L = 4, R = 4, T = 12, B = 22;
  const now = Date.now() / 1000, t0 = now - days * 86400;
  const all = series.flatMap(s => s.pts.map(p => p.total));
  let lo = Math.min(...all), hi = Math.max(...all);
  const pad = (hi - lo) * 0.15 || hi * 0.05 || 1;
  lo -= pad; hi += pad;
  const x = ts => L + ((Math.max(ts, t0) - t0) / (now - t0)) * (W - L - R);
  const y = v => T + (1 - (v - lo) / (hi - lo)) * (H - T - B);
  // Linea a gradini: il prezzo resta quello fino al rilevamento successivo, poi prosegue fino a oggi.
  const path = pts => {
    let d = "";
    pts.forEach((p, i) => {
      const px = x(p.ts).toFixed(1), py = y(p.total).toFixed(1);
      d += i === 0 ? `M${px} ${py}` : ` H${px} V${py}`;
    });
    return d + ` H${x(now).toFixed(1)}`;
  };
  const main = series[0].pts;
  const minP = main.reduce((a, p) => (p.total < a.total ? p : a));
  const maxP = main.reduce((a, p) => (p.total > a.total ? p : a));
  const grid = [0.25, 0.5, 0.75].map(f => `<line x1="${L}" x2="${W - R}" y1="${(T + f * (H - T - B)).toFixed(1)}" y2="${(T + f * (H - T - B)).toFixed(1)}" class="grid"/>`).join("");
  return `<svg class="trend" viewBox="0 0 ${W} ${H}" role="img" aria-label="Andamento del prezzo negli ultimi ${days} giorni: minimo ${eur(minP.total)}, massimo ${eur(maxP.total)}">
    ${grid}
    ${series.filter(s => s.area).map(s => `<path d="${path(s.pts)} V${H - B} H${x(s.pts[0].ts).toFixed(1)} Z" class="area"/>`).join("")}
    ${series.map(s => `<path d="${path(s.pts)}" class="${s.cls}"/>`).join("")}
    <circle cx="${x(minP.ts).toFixed(1)}" cy="${y(minP.total).toFixed(1)}" r="4" class="dot-min"/>
    <circle cx="${x(maxP.ts).toFixed(1)}" cy="${y(maxP.total).toFixed(1)}" r="4" class="dot-max"/>
    <text x="${L}" y="${H - 6}" class="axis">${fmtDay(t0)}</text>
    <text x="${W - R}" y="${H - 6}" class="axis" text-anchor="end">oggi</text>
  </svg>`;
}

function statsBox(s, label) {
  const up = s.change > 0.009, down = s.change < -0.009;
  return `<div class="stats">
    <div><span class="small muted">Minimo${label}</span><b class="good-t">${eur(s.min)}</b><span class="small muted">${fmtDay(s.min_ts)}${s.min_shop ? " · " + esc(s.min_shop) : ""}</span></div>
    <div><span class="small muted">Massimo${label}</span><b class="bad-t">${eur(s.max)}</b><span class="small muted">${fmtDay(s.max_ts)}</span></div>
    <div><span class="small muted">Media</span><b>${eur(s.avg)}</b><span class="small muted">${s.count} rilevamenti</span></div>
    <div><span class="small muted">Variazione</span><b class="${down ? "good-t" : up ? "bad-t" : ""}">${up ? "+" : ""}${eur(s.change)}</b><span class="small muted">${up ? "+" : ""}${s.change_pct}% nel periodo</span></div>
  </div>`;
}

async function loadTrend(id, days) {
  const box = $("#tr-" + id);
  if (!box) return;
  box.innerHTML = `<div class="loading"><div class="spinner"></div>Carico l'andamento…</div>`;
  try {
    const h = await api(`/api/wishlist/${id}/history?days=${days}`);
    const tabs = `<div class="chips period" role="group" aria-label="Periodo">${PERIODS.map(([d, l]) =>
      `<button class="chip ${d === h.days ? "on" : ""}" data-act="period" data-id="${id}" data-days="${d}" aria-pressed="${d === h.days}">${l}</button>`).join("")}</div>`;
    const sinceDays = Math.max(1, Math.round((Date.now() / 1000 - h.since) / 86400));
    const note = sinceDays < h.days
      ? `<div class="small muted">Prezzi registrati dal ${fmtDay(h.since)} (da ${sinceDays} ${sinceDays === 1 ? "giorno" : "giorni"}), ${alertText(`ogni ${h.check_hours} ore`, "quando apri l'app")}. Il grafico si completa col passare del tempo.</div>` : "";
    const refresh = `<button class="small" data-act="check" data-id="${id}" style="margin-top:8px">Aggiorna ora</button>`;
    const amz = h.amazon && h.amazon.points.length >= 2 ? h.amazon : null;
    const mine = h.points.length >= 2 ? h.points : null;
    if (amz) {
      // Storico passato disponibile: linea piena = Amazon.it, tratteggiata = miglior prezzo trovato dall'app.
      const series = [{ pts: amz.points, cls: "line", area: true }];
      if (h.points.length) series.push({ pts: h.points, cls: "line2" });
      box.innerHTML = `<div class="trendbox">${tabs}
        ${trendChart(series, h.days)}
        <div class="legend small"><span><i class="lg lg1"></i>Prezzo Amazon.it</span>${h.points.length ? `<span><i class="lg lg2"></i>Miglior prezzo trovato dall'app</span>` : ""}</div>
        ${statsBox(amz.stats, " Amazon")}
        ${h.stats ? `<div class="small" style="margin-bottom:6px">Oggi il miglior prezzo tra tutti i negozi è <b>${eur(h.stats.last)}</b>.</div>` : ""}
        <div class="small muted">Storico Amazon.it dal ${new Date(amz.since * 1000).toLocaleDateString("it-IT", { month: "short", year: "numeric" })}, fonte <a href="${safeUrl(amz.url)}" target="_blank" rel="noopener noreferrer">tracciaprezzo.it</a>.</div>
        ${refresh}</div>`;
      return;
    }
    if (!mine) {
      box.innerHTML = `<div class="trendbox">${tabs}
        <div class="small" style="margin:8px 0">Non ho trovato uno storico pubblico dei prezzi passati per questo prodotto (c'è solo per i prodotti venduti su Amazon.it).
        ${h.points.length ? `Il primo prezzo registrato dall'app è ${eur(h.points[0].total)} del ${fmtDay(h.points[0].ts)}.` : ""}
        Da ora il prezzo viene salvato ${alertText(`ogni ${h.check_hours} ore`, "quando apri l'app")}, quindi il grafico si riempirà nei prossimi giorni.</div>${refresh}</div>`;
      return;
    }
    box.innerHTML = `<div class="trendbox">${tabs}
      ${trendChart([{ pts: mine, cls: "line", area: true }], h.days)}
      ${statsBox(h.stats, "")}
      ${note}${refresh}</div>`;
  } catch (err) {
    box.innerHTML = `<div class="small muted">${esc(err.message)}</div>`;
  }
}
