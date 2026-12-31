#!/usr/bin/env python3
"""GitHub Actions üzerinde çalışan SANAL cüzdanlı OKX botu (emir göndermez).
AL: 2S, 1S ve giriş diliminde T3(7,0.7) AL + EMA21 üstü. SAT: giriş diliminde EMA21 altı / T3 SAT / ATR x1.5 stop.
Hedef: ATR x1.5 / x3 / x4.5 -> %33 / %33 / %34. Durum bot_wallet.json dosyasında tutulur."""
import json, os, time, urllib.request

ENTRY, MAXP, RISK, LEV, FEE, SCAN = "15m", 8, 0.005, 5, 0.0006, 300  # ENTRY: "5m" ya da "15m"
FILE, CONTROL, START = "bot_wallet.json", "bot_control.json", 1000.0



def control_state():
    try:
        with open(CONTROL, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {"paused": False, "reset_requested": False}


def reset_wallet():
    s = {"bal": START, "pos": {}, "last": {}, "n": 0, "w": 0,
         "history": ["SANAL CÜZDAN SIFIRLANDI · Başlangıç 1000 USD"],
         "equity": START, "updated": int(time.time())}
    with open(FILE, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=1)
    return s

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
    s["history"] = (s["history"] + [f"{time.strftime('%d.%m %H:%M')} SAT {sym} {why} {pnl:+.2f}"])[-30:]
    print("SAT", sym, why, round(pnl, 2))


def run():
    c = control_state()
    if c.get("reset_requested"):
        reset_wallet()
        c["reset_requested"] = False
        c["paused"] = True
        c["updated"] = int(time.time())
        c["message"] = "Sıfırlandı · duraklatıldı · yeniden başlatmaya hazır"
        with open(CONTROL, "w", encoding="utf-8") as f:
            json.dump(c, f, indent=2)
        print("CÜZDAN SIFIRLANDI; bot duraklatıldı.")
        return

    s = load()
    ticks = {}
    for kind in ("SPOT", "SWAP"):
        for t in api(f"/api/v5/market/tickers?instType={kind}"):
            if t["instId"].split("-")[1] == "USDT" and float(t["last"] or 0) > 0:
                ticks[t["instId"]] = t

    # Açık sanal pozisyonlar duraklatma sırasında da risk/TP kontrollerinden geçer.
    for sym in list(s["pos"]):
        try:
            p, x = s["pos"][sym], engine(sym, ENTRY)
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

    def volume(t):
        v = float(t["volCcy24h"] or 0)
        return v * float(t["last"]) if t["instId"].endswith("SWAP") else v

    if not c.get("paused", False):
        for sym in sorted(ticks, key=lambda i: -volume(ticks[i]))[:SCAN]:
            if len(s["pos"]) >= MAXP:
                break
            if sym in s["pos"]:
                continue
            try:
                if not (rising(engine(sym, "2H")) and rising(engine(sym, "1H"))):
                    continue
                x = engine(sym, ENTRY)
                if not rising(x) or s["last"].get(sym) == x["flip"] or x["atr"] <= 0:
                    continue
                price = float(ticks[sym]["last"])
                sd = x["atr"] * 1.5
                units = min(s["bal"] * RISK / sd, s["bal"] * LEV / MAXP / price)
                s["pos"][sym] = {"entry": price, "units": units, "units0": units, "stop": price - sd, "hit": 0, "pnl": 0.0,
                                 "tp": [price + x["atr"] * m for m in (1.5, 3.0, 4.5)]}
                s["last"][sym] = x["flip"]
                s["history"] = (s["history"] + [f"{time.strftime('%d.%m %H:%M')} AL {sym} {price}"])[-30:]
                print("AL", sym, price)
            except Exception as e:
                print("Tarama hatası", sym, e)

    for sym, p in s["pos"].items():
        p["now"] = float(ticks[sym]["last"]) if sym in ticks else p["entry"]
    s["equity"] = round(s["bal"] + sum((p["now"] - p["entry"]) * p["units"] for p in s["pos"].values()), 2)
    s["paused"] = bool(c.get("paused", False))
    s["cloud_status"] = "DURAKLATILDI" if s["paused"] else "ÇALIŞIYOR"
    s["updated"] = int(time.time())
    with open(FILE, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=1)
    print("Varlık", s["equity"], "açık", len(s["pos"]), "durum", s["cloud_status"])


if __name__ == "__main__":
    run()
