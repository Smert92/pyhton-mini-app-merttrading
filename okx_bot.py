#!/usr/bin/env python3
"""GitHub Actions üzerinde çalışan SANAL cüzdanlı OKX botu (emir göndermez).
AL: 2S ve 1S T3(7,0.7) AL + giriş diliminde T3 AL (3. mum) ve EMA21 üstü.
SAT: giriş diliminde EMA21 altı kapanış / T3 SAT (3. mum) / fiyat %1.5 stop.
Hedef: +%1.5 / +%3 / +%4.5 -> %33 / %33 / %34. Durum bot_wallet.json dosyasında tutulur."""
import ast, json, math, os, threading, time, urllib.request
from concurrent.futures import ThreadPoolExecutor

LOCK = threading.Lock()

ENTRY, FEE, SCAN = "15m", 0.0006, 1200  # ENTRY: "5m" ya da "15m"
FILE, START = "bot_wallet.json", 1000.0
CONTROL = "bot_control.json"


CFG = {"per": 7, "fac": 0.7, "conf": 3}  # uygulamadan gelir


def formula(src, rows):
    """Takipçi formülünü güvenli biçimde hesaplar (yalnız izinli ifadeler)."""
    o, h, l, c, v = ([float(r[i]) for r in rows] for i in (1, 2, 3, 4, 5))

    def emas(a, n):
        e, out = a[0], []
        for x in a:
            e += (x - e) * 2 / (n + 1)
            out.append(e)
        return out

    def t3s(n=None, f=None):
        n, f = n or CFG["per"], f or CFG["fac"]
        e = [c]
        for _ in range(6):
            e.append(emas(e[-1], n))
        k = (-f**3, 3*f*f + 3*f**3, -6*f*f - 3*f - 3*f**3, 1 + 3*f + f**3 + 3*f*f)
        return [sum(k[j] * e[6 - j][i] for j in range(4)) for i in range(len(c))]

    def rsi(n=14):
        g = d = 0.0
        for i in range(1, len(c)):
            x, k = c[i] - c[i-1], 1 / min(i, n)
            g += (max(x, 0) - g) * k
            d += (max(-x, 0) - d) * k
        return 100 - 100 / (1 + g / d) if d else 100

    def macds():
        return [a - b for a, b in zip(emas(c, 12), emas(c, 26))]

    def atr(n=14):
        return sum(max(h[i] - l[i], abs(h[i] - c[i-1]), abs(l[i] - c[i-1])) for i in range(len(c) - n, len(c))) / n

    env = {"open": o[-1], "high": h[-1], "low": l[-1], "close": c[-1], "volume": v[-1], "change": (c[-1] / c[-2] - 1) * 100,
           "ema": lambda n: emas(c, n)[-1], "sma": lambda n: sum(c[-n:]) / len(c[-n:]),
           "vsma": lambda n: sum(v[-n-1:-1]) / len(v[-n-1:-1]), "rsi": rsi, "atr": atr,
           "highest": lambda n: max(h[-n-1:-1]), "lowest": lambda n: min(l[-n-1:-1]),
           "t3": lambda n=None, f=None: t3s(n, f)[-1], "t3up": lambda: t3s()[-1] > t3s()[-2],
           "macd": lambda: macds()[-1], "macdsignal": lambda: emas(macds(), 9)[-1]}
    text = src.lower().replace("&&", " and ").replace("||", " or ").strip()
    tree = ast.parse(text, mode="eval")
    ok = (ast.Expression, ast.BoolOp, ast.And, ast.Or, ast.UnaryOp, ast.Not, ast.USub, ast.BinOp, ast.Add, ast.Sub,
          ast.Mult, ast.Div, ast.Compare, ast.Gt, ast.Lt, ast.GtE, ast.LtE, ast.Eq, ast.NotEq, ast.Call, ast.Name,
          ast.Load, ast.Constant)
    for node in ast.walk(tree):
        if (not isinstance(node, ok) or isinstance(node, ast.Name) and node.id not in env
                or isinstance(node, ast.Constant) and not isinstance(node.value, (int, float))):
            raise ValueError("Formülde izinsiz ifade")
    return bool(eval(compile(tree, "formula", "eval"), {"__builtins__": {}}, env))


def api(path):
    with LOCK:  # saniyede en çok ~16 istek
        time.sleep(0.06)
    req = urllib.request.Request("https://www.okx.com" + path, headers={"User-Agent": "mert-bot"})
    with urllib.request.urlopen(req, timeout=20) as r:
        j = json.load(r)
    if j.get("code") != "0":
        raise RuntimeError(j.get("msg"))
    return j["data"]


def engine(sym, bar):
    rows = [x for x in api(f"/api/v5/market/candles?instId={sym}&bar={bar}&limit=200") if x[8] == "1"][::-1]
    if len(rows) < 40:
        return None
    b, per, conf = CFG["fac"], CFG["per"], CFG["conf"]
    k = (-b**3, 3*b*b + 3*b**3, -6*b*b - 3*b - 3*b**3, 1 + 3*b + b**3 + 3*b*b)
    c = float(rows[0][4])
    e, em, atr, pc, up, dn, state, flip = [c] * 6, c, 0.0, c, 0, 0, 0, 0
    t3, age = c, 99
    for x in rows:
        h, l, c = float(x[2]), float(x[3]), float(x[4])
        atr += (max(h - l, abs(h - pc), abs(l - pc)) - atr) / 14
        pc = v = c
        for i in range(6):
            e[i] += (v - e[i]) * 2 / (per + 1)
            v = e[i]
        t3 = k[0]*e[5] + k[1]*e[4] + k[2]*e[3] + k[3]*e[2]
        em += (c - em) * 2 / 22
        up = up + 1 if c > t3 else 0
        dn = dn + 1 if c < t3 else 0
        age += 1
        if up >= conf and state != 1:
            state, flip, age = 1, int(x[0]), 0
        elif dn >= conf and state != -1:
            state, flip = -1, int(x[0])
    return {"t3": t3, "age": age, "c": c, "em": em, "atr": atr, "state": state, "flip": flip}


def rising(x):
    return bool(x) and x["state"] == 1 and x["c"] > x["em"]


def load():
    if os.path.exists(FILE):
        with open(FILE) as f:
            return json.load(f)
    return {"bal": START, "pos": {}, "last": {}, "n": 0, "w": 0, "vol": 0.0, "history": []}


def ensure_volume(s):
    if "vol" not in s:
        s["vol"] = sum(
            float(p.get("units0", p.get("units", 0))) * float(p.get("entry", 0))
            for p in s.get("pos", {}).values()
        )


def add_volume(s, price, units):
    s["vol"] = float(s.get("vol", 0)) + float(price) * float(units)


def allocation_percent(value):
    try:
        percent = float(value)
    except (TypeError, ValueError):
        return 25.0
    if not math.isfinite(percent):
        return 25.0
    return max(5.0, min(100.0, percent))


def position_limit(percent):
    return max(1, int(100 / percent))


def position_units(balance, percent, price):
    if price <= 0:
        return 0.0
    return max(0.0, balance) * percent / 100 / price


def risk_levels(price, atr):
    stop_distance = atr * 1.5
    targets = [price + atr * multiple for multiple in (1.5, 3, 4.5)]
    return stop_distance, targets


def apply_risk_levels(position, atr):
    entry = float(position["entry"])
    stop_distance, targets = risk_levels(entry, atr)
    if not 0 < stop_distance < entry:
        return False
    position.update(atr=atr, stop=entry - stop_distance, tp=targets)
    return True


def recent_range(sym, since_ms):
    rows = api(
        f"/api/v5/market/candles?instId={sym}&bar=1m&limit=200"
    )
    rows = [row for row in rows if int(row[0]) + 60_000 > since_ms]
    if not rows:
        return None
    return min(float(row[3]) for row in rows), max(float(row[2]) for row in rows)


def stamp():  # Türkiye saati
    return time.strftime("%d.%m %H:%M", time.gmtime(time.time() + 3 * 3600))


def sell(s, sym, price, qty, why):
    p = s["pos"][sym]
    pnl = (price - p["entry"]) * qty - (price + p["entry"]) * qty * FEE
    s["bal"] += pnl
    add_volume(s, price, qty)
    p["pnl"] += pnl
    p["units"] -= qty
    if p["units"] <= p["units0"] * 1e-9:
        s["n"] += 1
        s["w"] += p["pnl"] > 0
        del s["pos"][sym]
    s["history"] = (s["history"] + [f"{stamp()} SAT {sym} {why} @{price} {pnl:+.2f}"])[-60:]
    print("SAT", sym, why, round(pnl, 2))


def manage_position(s, sym, price, low, high, analysis):
    p = s["pos"][sym]
    reason = (
        "stop" if low <= p["stop"]
        else "EMA21" if analysis and analysis["c"] < analysis["em"]
        else "T3 SAT" if analysis and analysis["state"] == -1
        else ""
    )
    if reason:
        fill = min(price, p["stop"]) if reason == "stop" else price
        sell(s, sym, fill, p["units"], reason)
        return

    while sym in s["pos"] and p["hit"] < len(p["tp"]) and high >= p["tp"][p["hit"]]:
        p["hit"] += 1
        qty = p["units"] if p["hit"] == 3 else p["units0"] * 0.33
        sell(s, sym, p["tp"][p["hit"] - 1], qty, f"TP{p['hit']}")


def control():
    try:
        with open(CONTROL) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def run():
    s, c = load(), control()
    reset = int(c.get("reset", 0))
    if reset > s.get("reset_id", 0):  # uygulamadan sıfırlama komutu
        s = {"bal": START, "pos": {}, "last": {}, "n": 0, "w": 0, "vol": 0.0, "history": [], "reset_id": reset}
        print("SIFIRLANDI")
    ensure_volume(s)
    s["paused"] = bool(c.get("paused"))  # duraklatılınca yalnız yeni alış durur
    entry = c.get("entry") if c.get("entry") in ("5m", "15m") else ENTRY
    allocation = allocation_percent(c.get("allocation", 25))
    max_positions = position_limit(allocation)
    CFG.update(per=int(c.get("per") or 7), fac=float(c.get("fac") or 0.7), conf=int(c.get("conf") or 3))
    rule = c.get("formula") if c.get("fbot") else ""
    ftf = c.get("ftf") if c.get("ftf") in ("1D", "4H", "2H", "1H", "30m", "15m", "5m") else "1H"
    try:
        lev = min(20.0, max(1.0, float(c.get("lev") or 1)))
    except (TypeError, ValueError):
        lev = 1.0
    crypto = set()  # kaldıraç yalnız kripto sürekli swaplarda
    if lev > 1:
        try:
            crypto = {i["instId"] for i in api("/api/v5/public/instruments?instType=SWAP") if i.get("instCategory") == "1"}
        except Exception as e:
            print("Kripto listesi alınamadı, kaldıraçsız", e)
    ticks = {}
    for kind in ("SPOT", "SWAP"):
        for t in api(f"/api/v5/market/tickers?instType={kind}"):
            if t["instId"].split("-")[1] == "USDT" and float(t["last"] or 0) > 0:
                ticks[t["instId"]] = t
    for sym in list(s["pos"]):
        try:
            p = s["pos"][sym]
            try:
                x = engine(sym, entry)
            except Exception as e:  # mum alınamasa da stop ve hedefler çalışır
                print("Mum alınamadı", sym, e)
                x = None
            if x and "atr" not in p:
                apply_risk_levels(p, x["atr"])
            price = float(ticks[sym]["last"])
            since = int(p.get("exit_checked_at", s.get("updated", 0) * 1000))
            price_range = recent_range(sym, since)
            low, high = price_range or (price, price)
            p["exit_checked_at"] = int(time.time() * 1000)
            # tasfiye: fiyat teminatın yaklaşık %90'ı kadar ters giderse pozisyon kapanır
            liq = p["entry"] * (1 - 0.9 / p.get("lev", 1))
            if p.get("lev", 1) > 1 and low <= liq and liq > float(p.get("stop", 0)):
                sell(s, sym, min(price, liq), p["units"], "TASFİYE")
                continue
            manage_position(s, sym, price, low, high, x)
        except Exception as e:
            print("Yönetim hatası", sym, e)

    def volume(t):  # spot: USDT hacmi; swap: coin hacmi x fiyat
        v = float(t["volCcy24h"] or 0)
        return v * float(t["last"]) if t["instId"].endswith("SWAP") else v

    def big(sym):  # büyük dilimler AL mı?
        try:
            return all((engine(sym, bar) or {}).get("state") == 1 for bar in ("2H", "1H"))
        except Exception:
            return False

    top = sorted(ticks, key=lambda i: -volume(ticks[i]))[:SCAN]
    watch = [w for w in (c.get("watch") or []) if w in ticks][:60]  # uygulamadaki tarama eşleşmeleri
    top = watch + [i for i in top if i not in watch]
    if s["paused"] or len(s["pos"]) >= max_positions:
        top = []
    with ThreadPoolExecutor(8) as pool:
        top = [sym for sym, good in zip(top, pool.map(big, top)) if good]
    info = {
        "buyuk": len(top),
        "sinyal": 0,
        "formul": 0,
        "alinan": 0,
        "allocation": allocation,
        "maxPositions": max_positions,
    }
    for sym in top:
        if s["paused"] or len(s["pos"]) >= max_positions:
            break
        if sym in s["pos"]:
            continue
        try:
            x = engine(sym, entry)
            price = float(ticks[sym]["last"])
            # AL durumunda, kapanış ve anlık fiyat T3 üstünde ise hemen al (aynı sinyalle bir kez)
            if not (rising(x) and x["c"] > x["t3"] and price > x["t3"]) or s["last"].get(sym) == x["flip"]:
                continue
            info["sinyal"] += 1
            if rule:
                rows = [r for r in api(f"/api/v5/market/candles?instId={sym}&bar={ftf}&limit=200") if r[8] == "1"][::-1]
                if len(rows) < 40 or not formula(rule, rows):
                    continue
            info["formul"] += 1
            now_ms = int(time.time() * 1000)
            position = {"entry": price, "units": 0, "units0": 0, "stop": 0, "hit": 0, "pnl": 0.0, "scan": "Takipçi" if rule else "",
                        "entry_ts": now_ms, "exit_checked_at": now_ms}
            if not apply_risk_levels(position, x["atr"]):
                continue
            use = lev if sym in crypto else 1.0
            position["lev"] = use
            units = position_units(s["bal"], allocation, price) * use
            if units <= 0:
                continue
            position["units"] = position["units0"] = units
            s["pos"][sym] = position
            add_volume(s, price, units)
            s["last"][sym] = x["flip"]
            info["alinan"] += 1
            s["history"] = (s["history"] + [
                f"{stamp()} AL {sym} {price} {units} {price * units}"
            ])[-60:]
            print("AL", sym, price)
        except Exception as e:
            print("Tarama hatası", sym, e)

    for sym, p in s["pos"].items():
        p["now"] = float(ticks[sym]["last"]) if sym in ticks else p["entry"]
    s["equity"] = round(s["bal"] + sum((p["now"] - p["entry"]) * p["units"] for p in s["pos"].values()), 2)
    s["updated"] = int(time.time())
    s["info"] = dict(info, formulAcik=bool(rule), ftf=ftf)
    print("Tur:", s["info"])
    with open(FILE, "w") as f:
        json.dump(s, f, indent=1)
    print("Varlık", s["equity"], "açık", len(s["pos"]))


if __name__ == "__main__":
    run()
