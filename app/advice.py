"""Consiglio 'compra ora o aspetta' da storico prezzi e calendario italiano degli sconti."""
import datetime as dt


def _black_friday(year):
    d = dt.date(year, 11, 30)
    while d.weekday() != 4:
        d -= dt.timedelta(days=1)
    return d


def _first_saturday(year, month):
    d = dt.date(year, month, 1)
    while d.weekday() != 5:
        d += dt.timedelta(days=1)
    return d


def upcoming_events(today=None):
    today = today or dt.date.today()
    ev = []
    for y in (today.year, today.year + 1):
        bf = _black_friday(y)
        ev += [
            (bf, "Black Friday"),
            (bf + dt.timedelta(days=3), "Cyber Monday"),
            (dt.date(y, 11, 11), "Single's Day"),
            (_first_saturday(y, 1), "Saldi invernali"),
            (_first_saturday(y, 7), "Saldi estivi"),
            (dt.date(y, 7, 8), "Prime Day (indicativo, metà luglio)"),
            (dt.date(y, 10, 7), "Offerte autunnali Amazon (indicativo, inizio ottobre)"),
        ]
    out = []
    for d, name in sorted(ev):
        days = (d - today).days
        if -2 <= days <= 45:
            out.append({"name": name, "date": d.isoformat(), "days": days})
    return out


def _slope(points):
    n = len(points)
    if n < 3:
        return 0.0
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    mx, my = sum(xs) / n, sum(ys) / n
    den = sum((x - mx) ** 2 for x in xs) or 1
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den


def advise(history, current):
    events = upcoming_events()
    res = {"events": events, "min": None, "avg": None, "max": None, "points": len(history),
           "verdict": "neutro", "text": ""}
    if current is None:
        res["text"] = "Nessun prezzo disponibile."
        return res
    if len(history) >= 2:
        vals = [h["total"] for h in history]
        lo, hi, avg = min(vals + [current]), max(vals + [current]), sum(vals) / len(vals)
        res.update(min=round(lo, 2), max=round(hi, 2), avg=round(avg, 2))
        recent = [((h["ts"] - history[-1]["ts"]) / 86400, h["total"]) for h in history[-30:]]
        per_day = _slope(recent)
        span_days = (history[-1]["ts"] - history[0]["ts"]) / 86400
        if current <= lo * 1.02:
            res["verdict"], res["text"] = "compra", "Prezzo al minimo rilevato finora."
        elif current >= avg * 1.08:
            res["verdict"], res["text"] = "aspetta", f"Più alto della media ({avg:.2f} €)."
        else:
            res["text"] = f"In linea con la media ({avg:.2f} €)."
        if span_days >= 5 and abs(per_day) * 7 >= current * 0.01:
            res["text"] += " Tendenza recente: " + ("in calo." if per_day < 0 else "in aumento.")
        if span_days < 14:
            res["text"] += f" Storico breve ({max(1, round(span_days))} giorni): la previsione migliora col tempo."
    else:
        res["text"] = "Primo rilevamento: lo storico si crea da adesso, a ogni ricerca e controllo."
    soon = [e for e in events if 0 <= e["days"] <= 14]
    if soon and res["verdict"] != "compra":
        e = soon[0]
        when = "oggi" if e["days"] == 0 else f"tra {e['days']} giorni"
        res["text"] += f" {e['name']} {when}: spesso i prezzi scendono."
        if res["verdict"] == "neutro":
            res["verdict"] = "aspetta"
    return res
