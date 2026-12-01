"""Uso: python scripts/extra/mercati.py tecnici|stagionalita|stagionalita_giorni
tecnici      -> data/technicals.json   (RSI 14, stocastico, medie mobili, MACD, sintesi tecnica)
stagionalita -> data/seasonality.json  (percorso medio annuale e tabella mensile su 1/3/5/10/15 anni)
stagionalita_giorni -> data/sd_<MERCATO>.json (+ data/sd_meta.json): % di anni in rialzo e rendimento medio
               per ogni giorno del calendario e per ogni settimana ISO, su 3/5/10/15 anni e anni elettorali USA
Indicatori calcolati da DemafranzFX su chiusure giornaliere pubbliche."""
import sys, time, json, os, hashlib
from collections import defaultdict
from datetime import date, datetime, timezone
from statistics import mean, median
from comune import MERCATI, prezzi, write, now_iso, r2, http_json, ROOT

MESI = ["Gen", "Feb", "Mar", "Apr", "Mag", "Giu", "Lug", "Ago", "Set", "Ott", "Nov", "Dic"]
FONTE = "Elaborazione DemafranzFX su prezzi giornalieri di chiusura"


# ---------------- tecnici ----------------
def sma(a, n):
    return mean(a[-n:]) if len(a) >= n else None


def ema_series(a, n):
    k, out, e = 2 / (n + 1), [], None
    for x in a:
        e = x if e is None else x * k + e * (1 - k)
        out.append(e)
    return out


def rsi(c, n=14):
    if len(c) < n + 1:
        return None
    g = l = 0.0
    for i in range(1, n + 1):
        d = c[i] - c[i - 1]; g += max(d, 0); l += max(-d, 0)
    ag, al = g / n, l / n
    for i in range(n + 1, len(c)):
        d = c[i] - c[i - 1]
        ag = (ag * (n - 1) + max(d, 0)) / n; al = (al * (n - 1) + max(-d, 0)) / n
    return 100.0 if al == 0 else 100 - 100 / (1 + ag / al)


def stoch(rows, n=14, ks=3, ds=3):
    k = []
    for i in range(n - 1, len(rows)):
        w = rows[i - n + 1: i + 1]
        hh = max(r[2] if r[2] is not None else r[4] for r in w)
        ll = min(r[3] if r[3] is not None else r[4] for r in w)
        k.append(50.0 if hh == ll else (rows[i][4] - ll) / (hh - ll) * 100)
    kk = [mean(k[i - ks + 1: i + 1]) for i in range(ks - 1, len(k))]
    return kk[-1], mean(kk[-ds:])


def pct(a, b):
    return round((a / b - 1) * 100, 2) if a is not None and b else None


def zona(r, k):
    if r >= 70 and k >= 80: return "Ipercomprato forte"
    if r >= 70 or k >= 80: return "Ipercomprato"
    if r <= 30 and k <= 20: return "Ipervenduto forte"
    if r <= 30 or k <= 20: return "Ipervenduto"
    return "Neutro"


SINTESI = {6: ("Rialzista", 2), 5: ("Rialzista", 2), 4: ("Lievemente rialzista", 1), 3: ("Neutrale", 0),
           2: ("Lievemente ribassista", -1), 1: ("Ribassista", -2), 0: ("Ribassista", -2)}


def tecnico(mid, nome, grp, sym):
    rows = prezzi(sym, "2y")
    rows = [r for r in rows if r[4] is not None]
    c = [r[4] for r in rows]
    if len(c) < 210:
        raise ValueError("storico insufficiente")
    last = c[-1]
    s20, s50, s200 = sma(c, 20), sma(c, 50), sma(c, 200)
    r14 = rsi(c[-300:]); k, d = stoch(rows[-60:])
    macd = [a - b for a, b in zip(ema_series(c, 12), ema_series(c, 26))]
    sig = ema_series(macd, 9); hist = macd[-1] - sig[-1]
    seg = [("Prezzo sopra la media 20", last > s20), ("Prezzo sopra la media 50", last > s50),
           ("Prezzo sopra la media 200", last > s200), ("Media 50 sopra la media 200", s50 > s200),
           ("RSI sopra 50", r14 > 50), ("MACD sopra la linea segnale", hist > 0)]
    up = sum(1 for _, v in seg if v)
    lab, sc = SINTESI[up]
    dec = 2 if last > 50 else 5 if last < 20 else 3
    return {"id": mid, "name": nome, "grp": grp, "date": rows[-1][0], "close": round(last, dec),
            "rsi": round(r14, 1), "k": round(k, 1), "d": round(d, 1),
            "sma": {"20": round(s20, dec), "50": round(s50, dec), "200": round(s200, dec)},
            "d20": pct(last, s20), "d50": pct(last, s50), "d200": pct(last, s200),
            "ch1d": pct(last, c[-2]), "ch5d": pct(last, c[-6]), "ch21d": pct(last, c[-22]), "ch63d": pct(last, c[-64]),
            "macd": round(hist / last * 10000, 2),  # istogramma in punti base del prezzo
            "spark": [round(x, dec) for x in c[-90:]],
            "zone": zona(r14, k), "trend": lab, "score": sc, "up": up,
            "signals": [{"t": t, "ok": v} for t, v in seg]}


def tecnici():
    out, err = [], []
    for m in MERCATI:
        try: out.append(tecnico(*m))
        except Exception as e: err.append(f"{m[0]}: {e}")
        time.sleep(0.6)
    if len(out) < len(MERCATI) // 2:
        raise SystemExit("tecnici: troppe fonti non disponibili " + "; ".join(err))
    cnt = defaultdict(int)
    for a in out: cnt[a["score"]] += 1
    write("technicals", {"updated": now_iso(), "fonte": FONTE + " (timeframe giornaliero)", "assets": out,
                         "summary": {"bull": cnt[2] + cnt[1], "neutral": cnt[0], "bear": cnt[-1] + cnt[-2]},
                         "nota": "RSI 14 (Wilder), stocastico 14-3-3, medie mobili semplici 20/50/200, MACD 12-26-9 sulle chiusure giornaliere. "
                                 "La sintesi conta quanti dei 6 segnali sono positivi: è una descrizione dello stato tecnico, non un'indicazione operativa.",
                         "errors": err})
    print("tecnici:", len(out), "errori:", err)


# ---------------- stagionalita ----------------
def percorsi(rows):
    by = defaultdict(list)
    for d, o, h, l, c in rows:
        y, m, dd = map(int, d.split("-"))
        by[y].append((date(y, m, dd).timetuple().tm_yday, c))
    out = {}
    for y, pts in by.items():
        prev = by.get(y - 1)
        base = prev[-1][1] if prev else pts[0][1]
        arr = [None] * 367; arr[0] = 0.0
        for doy, c in pts: arr[doy] = (c / base - 1) * 100
        lastv = 0.0
        for i in range(1, 367):
            if arr[i] is None: arr[i] = lastv
            else: lastv = arr[i]
        out[y] = {"arr": arr, "last": pts[-1][0], "n": len(pts), "has_prev": prev is not None}
    return out


def mensili(rows):
    last = {}
    for d, o, h, l, c in rows: last[d[:7]] = c
    ks = sorted(last)
    return {ks[i]: (last[ks[i]] / last[ks[i - 1]] - 1) * 100 for i in range(1, len(ks))}


STEP = 2  # un punto ogni 2 giorni dell'anno: curva leggera per il telefono


def stag(mid, nome, grp, sym):
    rows = prezzi(sym, "20y")
    cy = int(rows[-1][0][:4])
    P = percorsi(rows)
    full = sorted(y for y in P if y < cy and P[y]["n"] > 150 and P[y]["has_prev"])
    idx = list(range(0, 367, STEP))
    if idx[-1] != 366: idx.append(366)
    avg, tab = {}, {}
    mr = mensili(rows)
    for w in (1, 3, 5, 10, 15):
        ys = full[-w:]
        if len(ys) < w: continue
        avg[str(w)] = {"y": [ys[0], ys[-1]], "p": [round(mean(P[y]["arr"][i] for y in ys), 2) for i in idx]}
        rr = []
        for mi in range(1, 13):
            v = [mr[f"{y}-{mi:02d}"] for y in ys if f"{y}-{mi:02d}" in mr]
            rr.append(None if not v else {"avg": r2(mean(v)), "med": r2(median(v)), "win": round(sum(x > 0 for x in v) / len(v) * 100),
                                          "n": len(v), "best": r2(max(v)), "worst": r2(min(v))})
        tab[str(w)] = rr
    cur = P.get(cy)
    curp = [round(cur["arr"][i], 2) for i in idx if i <= cur["last"]] if cur else []
    return {"id": mid, "name": nome, "grp": grp, "year": cy, "last": rows[-1][0], "from": rows[0][0],
            "avg": avg, "cur": curp, "months": tab,
            "cur_months": [r2(mr.get(f"{cy}-{m:02d}")) for m in range(1, 13)]}


def stagionalita():
    out, err = [], []
    for m in MERCATI:
        try: out.append(stag(*m))
        except Exception as e: err.append(f"{m[0]}: {e}")
        time.sleep(0.8)
    if len(out) < len(MERCATI) // 2:
        raise SystemExit("stagionalita: troppe fonti non disponibili " + "; ".join(err))
    write("seasonality", {"updated": now_iso(), "fonte": FONTE + " (fino a 20 anni di storico)", "step": STEP,
                          "months_labels": MESI, "assets": out,
                          "nota": "Percorso = variazione % cumulata dall'ultima chiusura dell'anno precedente. Media sugli anni solari completi, anno in corso escluso. "
                                  "La stagionalità descrive il comportamento medio passato: non garantisce i movimenti futuri.",
                          "errors": err})
    print("stagionalita:", len(out), "errori:", err)


# ---------------- stagionalita giornaliera e settimanale ----------------
# Per ogni giorno del calendario (366, con il 29 febbraio) e per ogni settimana ISO (1-53):
#   % di anni in cui quel giorno/quella settimana e' chiuso in rialzo, rendimento medio, numero di casi.
# Finestre "ultimi N anni" = N anni solari che finiscono con l'ultimo anno in cui quel giorno e' gia' passato.
# Un anno conta solo se quel giorno ha avuto una seduta (nel weekend e nei festivi il caso non esiste: n < N).
# "el" = anni elettorali USA (elezioni presidenziali: 2000, 2004, ... ) su tutto lo storico disponibile.
SD_PER = ("3", "5", "10", "15", "el")
SD_VER = 1
SD_START = 946684800  # 2000-01-01: storico giornaliero di ~26 anni dove la fonte lo ha


def prezzi_lungo(sym):
    """Chiusure giornaliere dal 2000 (interval=1d anche oltre i 20 anni)."""
    import urllib.parse
    host = "query1" if hash(sym) % 2 else "query2"
    url = (f"https://{host}.finance.yahoo.com/v8/finance/chart/" + urllib.parse.quote(sym)
           + f"?period1={SD_START}&period2={int(time.time()) + 86400}&interval=1d&includeAdjustedClose=false")
    d = http_json(url)["chart"]["result"][0]
    q, off = d["indicators"]["quote"][0], d["meta"].get("gmtoffset", 0)
    rows = {}
    for i, t in enumerate(d.get("timestamp") or []):
        c = q["close"][i]
        if c is None or c <= 0:
            continue
        rows[datetime.fromtimestamp(t + off, timezone.utc).strftime("%Y-%m-%d")] = c
    return [(k, rows[k]) for k in sorted(rows)]


def _stat(vals):
    n = len(vals)
    if not n:
        return [-1, 0, 0]
    return [round(100 * sum(1 for v in vals if v > 0) / n), round(sum(vals) / n * 100, 2), n]


def _ref_year(m, d, ly, last_date):
    """Ultimo anno in cui il giorno m/d e' gia' passato (il 29 febbraio solo negli anni bisestili)."""
    y = ly
    while True:
        try:
            if date(y, m, d) <= last_date: return y
        except ValueError:
            pass
        y -= 1


def sd_calcola(rows):
    """rows = [(YYYY-MM-DD, close)] -> dict con d (366 giorni) e w (53 settimane) per periodo."""
    ds = [(date.fromisoformat(d), c) for d, c in rows]
    last_date, first_date = ds[-1][0], ds[0][0]
    ret = {ds[i][0]: ds[i][1] / ds[i - 1][1] - 1 for i in range(1, len(ds))}
    # settimane ISO: chiusura dell'ultimo giorno di borsa della settimana
    wk_close = {}
    for dt, c in ds:
        iy, iw, _ = dt.isocalendar()
        wk_close[(iy, iw)] = c
    wk_keys = sorted(wk_close)
    wret = {wk_keys[i]: wk_close[wk_keys[i]] / wk_close[wk_keys[i - 1]] - 1 for i in range(1, len(wk_keys))}
    last_wk = last_date.isocalendar()[:2]
    ly, fy = last_date.year, first_date.year
    ys = ly - fy  # anni interi di storico (l'anno iniziale e quello corrente sono parziali)
    avail = [w for w in SD_PER if w == "el" or ys >= int(w)]
    out_d, out_w = {w: [] for w in avail}, {w: [] for w in avail}
    ref = date(2000, 1, 1)
    for k in range(366):
        dd = date.fromordinal(ref.toordinal() + k)
        m, dm_ = dd.month, dd.day
        ref_y = _ref_year(m, dm_, ly, last_date)
        for w in avail:
            yrs = [y for y in range(fy, ref_y + 1) if y % 4 == 0] if w == "el" else list(range(ref_y - int(w) + 1, ref_y + 1))
            vals = []
            for y in yrs:
                try: r = ret.get(date(y, m, dm_))
                except ValueError: r = None
                if r is not None: vals.append(r)
            out_d[w] += _stat(vals)
    for wn in range(1, 54):
        ref_y = None
        for y in range(ly, fy - 1, -1):
            if (y, wn) in wret and (y, wn) < last_wk:
                ref_y = y; break
        for w in avail:
            if ref_y is None: out_w[w] += [-1, 0, 0]; continue
            yrs = [y for y in range(fy, ref_y + 1) if y % 4 == 0] if w == "el" else list(range(ref_y - int(w) + 1, ref_y + 1))
            vals = [wret[(y, wn)] for y in yrs if (y, wn) in wret and (y, wn) < last_wk]
            out_w[w] += _stat(vals)
    return {"p": avail, "d": out_d, "w": out_w, "last": last_date.isoformat(), "from": first_date.isoformat(), "ys": ys}


def stagionalita_giorni():
    meta_p = os.path.join(ROOT, "data", "sd_meta.json")
    try:
        with open(meta_p) as f: old = json.load(f)
    except Exception:
        old = {}
    lic = hashlib.sha256(open(os.path.join(ROOT, "licenses.json"), "rb").read()).hexdigest()[:16]
    same_cfg = old.get("v") == SD_VER and old.get("lic") == lic
    meta, err, done = {"v": SD_VER, "lic": lic, "last": {}}, [], 0
    for mid, nome, grp, sym in MERCATI:
        try:
            rows = prezzi_lungo(sym)
            if len(rows) < 300 * 5:
                raise ValueError("storico giornaliero troppo breve")
            r = sd_calcola(rows)
            meta["last"][mid] = r["last"]
            fp = os.path.join(ROOT, "data", f"sd_{mid}.json")
            if same_cfg and old.get("last", {}).get(mid) == r["last"] and os.path.exists(fp):
                print("invariato", mid, r["last"]); done += 1; continue
            write(f"sd_{mid}", {"updated": now_iso(), "fonte": FONTE + " (storico giornaliero dal 2000, dove disponibile)",
                                "id": mid, "name": nome, "grp": grp, "v": SD_VER, **r,
                                "nota": "Per ogni giorno/settimana: % di anni chiusi in rialzo, rendimento medio e numero di casi (stagionalità giornaliera). "
                                        "Nei weekend e nei festivi manca la seduta, quindi i casi possono essere meno degli anni. Dato storico, non previsione."})
            done += 1
        except Exception as e:
            err.append(f"{mid}: {e}")
            if mid in old.get("last", {}): meta["last"][mid] = old["last"][mid]
        time.sleep(0.8)
    if done < len(MERCATI) // 2:
        raise SystemExit("stagionalita_giorni: troppe fonti non disponibili " + "; ".join(err))
    with open(meta_p, "w") as f: json.dump({**meta, "updated": now_iso(), "errors": err}, f, separators=(",", ":"))
    print("stagionalita_giorni:", done, "mercati, errori:", err)


if __name__ == "__main__":
    {"tecnici": tecnici, "stagionalita": stagionalita, "stagionalita_giorni": stagionalita_giorni}[sys.argv[1]]()
