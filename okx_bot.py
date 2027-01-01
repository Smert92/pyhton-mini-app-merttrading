#!/usr/bin/env python3
"""GitHub Actions üzerinde çalışan SANAL cüzdanlı OKX botu (emir göndermez).
AL: 2S ve 1S T3(7,0.7) AL + giriş diliminde T3 AL (3. mum) ve EMA21 üstü.
SAT: giriş diliminde EMA21 altı kapanış / T3 SAT (3. mum) / fiyat %1.5 stop.
Hedef: +%1.5 / +%3 / +%4.5 -> %33 / %33 / %34. Durum bot_wallet.json dosyasında tutulur."""
import json, os, time, urllib.request

ENTRY, MAXP, RISK, LEV, FEE, SCAN = "15m", 8, 0.005, 5, 0.0006, 300  # ENTRY: "5m" ya da "15m"
FILE, START = "bot_wallet.json", 1000.0
CONTROL = "bot_control.json"


def api(path):
    time.sleep(0.11)  # OKX istek sınırı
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
    b = 0.7
    k = (-b**3, 3*b*b + 3*b**3, -6*b*b - 3*b - 3*b**3, 1 + 3*b + b**3 + 3*b*b)
    c = float(rows[0][4])
    e, em, atr, pc, up, dn, state, flip = [c] * 6, c, 0.0, c, 0, 0, 0, 0
    for x in rows:
        h, l, c = float(x[2]), float(x[3]), float(x[4])
        atr += (max(h - l, abs(h - pc), abs(l - pc)) - atr) / 14
        pc = v = c
        for i in range(6):
            e[i] += (v - e[i]) * 0.25
            v = e[i]
        t3 = k[0]*e[5] + k[1]*e[4] + k[2]*e[3] + k[3]*e[2]
        em += (c - em) * 2 / 22
        up = up + 1 if c > t3 else 0
        dn = dn + 1 if c < t3 else 0
        if up >= 3 and state != 1:
            state, flip = 1, int(x[0])
        elif dn >= 3 and state != -1:
            state, flip = -1, int(x[0])
    return {"c": c, "em": em, "atr": atr, "state": state, "flip": flip}


def rising(x):
    return bool(x) and x["state"] == 1 and x["c"] > x["em"]


def load():
    if os.path.exists(FILE):
        with open(FILE) as f:
            return json.load(f)
    return {"bal": START, "pos": {}, "last": {}, "n": 0, "w": 0, "history": []}


def stamp():  # Türkiye saati
    return time.strftime("%d.%m %H:%M", time.gmtime(time.time() + 3 * 3600))


def sell(s, sym, price, qty, why):
    p = s["pos"][sym]
    pnl = (price - p["entry"]) * qty - (price + p["entry"]) * qty * FEE
    s["bal"] += pnl
    p["pnl"] += pnl
    p["units"] -= qty
    if p["units"] <= p["units0"] * 1e-9:
        s["n"] += 1
        s["w"] += p["pnl"] > 0
        del s["pos"][sym]
    s["history"] = (s["history"] + [f"{stamp()} SAT {sym} {why} @{price} {pnl:+.2f}"])[-60:]
    print("SAT", sym, why, round(pnl, 2))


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
        s = {"bal": START, "pos": {}, "last": {}, "n": 0, "w": 0, "history": [], "reset_id": reset}
        print("SIFIRLANDI")
    s["paused"] = bool(c.get("paused"))  # duraklatılınca yalnız yeni alış durur
    entry = c.get("entry") if c.get("entry") in ("5m", "15m") else ENTRY
    ticks = {}
    for kind in ("SPOT", "SWAP"):
        for t in api(f"/api/v5/market/tickers?instType={kind}"):
            if t["instId"].split("-")[1] == "USDT" and float(t["last"] or 0) > 0:
                ticks[t["instId"]] = t
    for sym in list(s["pos"]):
        try:
            p, x = s["pos"][sym], engine(sym, entry)
            price = float(ticks[sym]["last"])
            why = ("stop" if price <= p["stop"] else "EMA21" if x and x["c"] < x["em"]
                   else "T3 SAT" if x and x["state"] == -1 else "")
            if why:
                sell(s, sym, price, p["units"], why)
                continue
            while sym in s["pos"] and price >= p["tp"][p["hit"]]:
                p["hit"] += 1
                sell(s, sym, price, p["units"] if p["hit"] == 3 else p["units0"] * .33, f"TP{p['hit']}")
        except Exception as e:
            print("Yönetim hatası", sym, e)

    def volume(t):  # spot: USDT hacmi; swap: coin hacmi x fiyat
        v = float(t["volCcy24h"] or 0)
        return v * float(t["last"]) if t["instId"].endswith("SWAP") else v

    for sym in sorted(ticks, key=lambda i: -volume(ticks[i]))[:SCAN]:
        if s["paused"] or len(s["pos"]) >= MAXP:
            break
        if sym in s["pos"]:
            continue
        try:
            if not all((engine(sym, bar) or {}).get("state") == 1 for bar in ("2H", "1H")):
                continue
            x = engine(sym, entry)
            if not rising(x) or s["last"].get(sym) == x["flip"]:
                continue
            price = float(ticks[sym]["last"])
            sd = price * 0.015
            units = min(s["bal"] * RISK / sd, s["bal"] * LEV / MAXP / price)
            s["pos"][sym] = {"entry": price, "units": units, "units0": units, "stop": price - sd, "hit": 0, "pnl": 0.0,
                             "tp": [price * m for m in (1.015, 1.03, 1.045)]}
            s["last"][sym] = x["flip"]
            s["history"] = (s["history"] + [f"{stamp()} AL {sym} {price}"])[-60:]
            print("AL", sym, price)
        except Exception as e:
            print("Tarama hatası", sym, e)

    for sym, p in s["pos"].items():
        p["now"] = float(ticks[sym]["last"]) if sym in ticks else p["entry"]
    s["equity"] = round(s["bal"] + sum((p["now"] - p["entry"]) * p["units"] for p in s["pos"].values()), 2)
    s["updated"] = int(time.time())
    with open(FILE, "w") as f:
        json.dump(s, f, indent=1)
    print("Varlık", s["equity"], "açık", len(s["pos"]))


if __name__ == "__main__":
    run()
