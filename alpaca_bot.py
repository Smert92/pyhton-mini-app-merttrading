#!/usr/bin/env python3
"""Alpaca PAPER otomatik bot (her çalıştırmada bir tur).
AL : G, 2S, 1S ve 15dk yükselen (T3(7,0.7) AL + EMA21 üstü), 15dk sinyali yeni
SAT: 15dk/günlük EMA21 altı, 15dk T3 SAT, ATR x1.5 stop; hedef x1.5/x3/x4.5 -> %33/%33/kalan"""
import datetime as dt
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

TRADE, DATA = "https://paper-api.alpaca.markets", "https://data.alpaca.markets"  # yalnız paper
MAXP, RISK = 8, 0.005
TF = {"G": ("1Day", 86400, 400), "2S": ("2Hour", 7200, 90), "1S": ("1Hour", 3600, 45), "15dk": ("15Min", 900, 12)}

# Emtia, endeks, ülke ve döviz ETF'leri (ABD borsasında hisse gibi işlem görür)
ETF = ("GLD SLV PPLT PALL USO BNO UNG CPER DBA CORN WEAT SOYB DBC "
       "SPY QQQ DIA IWM EWG EWU EWJ MCHI INDA EWZ TUR UUP FXE FXY FXB").split()


def api(url, method="GET", body=None):
    head = {"APCA-API-KEY-ID": os.environ["ALPACA_KEY"], "APCA-API-SECRET-KEY": os.environ["ALPACA_SECRET"],
            "Content-Type": "application/json"}
    req = urllib.request.Request(url, data=json.dumps(body).encode() if body else None, headers=head, method=method)
    for i in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read() or "{}")
        except urllib.error.HTTPError as e:
            if e.code != 429 or i == 2:
                raise RuntimeError(f"Alpaca {e.code}: {e.read().decode()[:200]}")
            time.sleep(20)


def bars(symbols, tf):
    """Yalnız kapanmış mumlar, eskiden yeniye."""
    name, secs, days = TF[tf]
    now = time.time()
    start = dt.datetime.fromtimestamp(now - days * 86400, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {}
    for crypto in (False, True):
        group = [s for s in symbols if ("/" in s) == crypto]
        for i in range(0, len(group), 25):
            q = {"symbols": ",".join(group[i:i + 25]), "timeframe": name, "start": start, "limit": 10000}
            if not crypto:
                q["feed"] = "iex"
            path = "/v1beta3/crypto/us/bars?" if crypto else "/v2/stocks/bars?"
            while True:
                j = api(DATA + path + urllib.parse.urlencode(q))
                for s, rows in (j.get("bars") or {}).items():
                    out.setdefault(s, []).extend(
                        b for b in rows
                        if dt.datetime.fromisoformat(b["t"].replace("Z", "+00:00")).timestamp() + secs <= now)
                if not j.get("next_page_token"):
                    break
                q["page_token"] = j["next_page_token"]
    return out


def engine(rows):
    if len(rows) < 40:
        return None
    v = 0.7
    k = (-v**3, 3*v*v + 3*v**3, -6*v*v - 3*v - 3*v**3, 1 + 3*v + v**3 + 3*v*v)
    c = rows[0]["c"]
    e, em, t3, atr, pc = [c] * 6, c, c, rows[0]["h"] - rows[0]["l"], c
    up = dn = state = flip = 0
    slope = 0.0
    for i, b in enumerate(rows):
        c = b["c"]
        atr += (max(b["h"] - b["l"], abs(b["h"] - pc), abs(b["l"] - pc)) - atr) / 14
        pc = x = c
        for n in range(6):
            e[n] += (x - e[n]) * 0.25  # EMA, periyot 7
            x = e[n]
        prev = t3
        t3 = k[0]*e[5] + k[1]*e[4] + k[2]*e[3] + k[3]*e[2]
        em += (c - em) * 2 / 22
        slope = abs(t3 - prev) / (atr or 1)
        up = up + 1 if c > t3 else 0
        dn = dn + 1 if c < t3 else 0
        if up >= 3 and state != 1:
            state, flip = 1, i
        elif dn >= 3 and state != -1:
            state, flip = -1, i
    return {"c": c, "em": em, "atr": atr, "slope": slope, "state": state,
            "fresh": state == 1 and flip >= len(rows) - 2}


def rising(x):
    return bool(x) and x["state"] == 1 and x["c"] > x["em"]


def order(sym, side, qty, cid):
    tif = "gtc" if "/" in sym else "day"
    api(TRADE + "/v2/orders", "POST", {"symbol": sym, "qty": f"{qty:.6f}".rstrip("0").rstrip("."), "side": side,
                                        "type": "market", "time_in_force": tif, "client_order_id": cid})
    print(side.upper(), sym, qty, cid)


def manage(pos, history, market_open):
    """Yalnız botun açtığı pozisyonları yönetir (durum emir kimliğinde saklanır)."""
    key = pos["symbol"].replace("/", "")
    mine = [o for o in history if o["symbol"].replace("/", "") == key and float(o.get("filled_qty") or 0) > 0]
    buy = next((o for o in mine if o["side"] == "buy" and o["client_order_id"].startswith("mt|")), None)
    if not buy:
        return
    sym = buy["symbol"]
    if "/" not in sym and not market_open:
        return
    _, atr, mult, _ = buy["client_order_id"].split("|")
    atr, mult, entry = float(atr), float(mult), float(buy["filled_avg_price"])
    hit = sum(o["client_order_id"].startswith("mt-tp") and o["filled_at"] > buy["filled_at"] for o in mine)
    m15, day = engine(bars([sym], "15dk").get(sym, [])), engine(bars([sym], "G").get(sym, []))
    price, qty, stamp = float(pos["current_price"]), float(pos["qty"]), int(time.time())
    why = ("stop" if price <= entry - 1.5 * atr else
           "ema15" if m15 and m15["c"] < m15["em"] else
           "emaG" if day and day["c"] < day["em"] else
           "t3sat" if m15 and m15["state"] == -1 else "")
    if why:
        order(sym, "sell", qty, f"mt-x|{why}|{key}|{stamp}")
    elif hit < 3 and price >= entry + atr * (1.5, 3.0, 4.5)[hit] * mult:
        part = qty if hit == 2 else min(qty, float(buy["filled_qty"]) * 0.33)
        order(sym, "sell", part, f"mt-tp{hit + 1}|{key}|{stamp}")


def universe():
    stocks = api(DATA + "/v1beta1/screener/stocks/most-actives?top=100&by=volume")["most_actives"]
    coins = api(TRADE + "/v2/assets?status=active&asset_class=crypto")
    names = list(dict.fromkeys(ETF + [s["symbol"] for s in stocks]))
    return names, [c["symbol"] for c in coins if c["tradable"] and c["symbol"].endswith("/USD")]


def main():
    acc = api(TRADE + "/v2/account")
    market_open = api(TRADE + "/v2/clock")["is_open"]
    history = api(TRADE + "/v2/orders?status=all&limit=500&direction=desc")
    pending = {o["symbol"].replace("/", "") for o in api(TRADE + "/v2/orders?status=open&limit=500")}
    positions = api(TRADE + "/v2/positions")
    held = {p["symbol"].replace("/", "") for p in positions}
    for p in positions:
        if p["symbol"].replace("/", "") not in pending:
            try:
                manage(p, history, market_open)
            except Exception as e:
                print("Yönetim hatası", p["symbol"], e)

    free = MAXP - len(held | pending)
    stocks, coins = universe()
    cands = coins + (stocks if market_open else [])
    for tf in ("G", "2S", "1S"):  # her adımda yalnız yükselenler kalır
        data = bars(cands, tf)
        cands = [s for s in cands if rising(engine(data.get(s, [])))]
        print(tf, "yükselen:", len(cands))
    data = bars(cands, "15dk")
    cash, equity = float(acc["cash"]), float(acc["equity"])
    for sym in cands:
        x = engine(data.get(sym, []))
        key = sym.replace("/", "")
        if free <= 0 or not (rising(x) and x["fresh"]) or key in held | pending:
            continue
        qty = min(equity * RISK / (1.5 * x["atr"] or 1), min(equity / MAXP, cash * 0.98) / x["c"])
        try:
            if "/" not in sym and not api(TRADE + "/v2/assets/" + sym)["fractionable"]:
                qty = int(qty)
            if qty * x["c"] < 10:
                continue
            order(sym, "buy", qty, f"mt|{x['atr']:.8g}|{1 + min(x['slope'], .5):.3f}|{key}{int(time.time())}")
            free -= 1
            cash -= qty * x["c"]
        except Exception as e:
            print("Alış hatası", sym, e)
    print("Tur bitti. Varlık:", acc["equity"])


if __name__ == "__main__":
    main()
