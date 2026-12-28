#!/usr/bin/env python3
"""Alpaca PAPER otomatik bot (her çalıştırmada bir tur).
AL : G, 2S, 1S ve 15dk yükselen (T3(7,0.7) AL + EMA21 üstü), 15dk sinyali yeni + haber vetosu yok
SAT: 15dk/günlük EMA21 altı, 15dk T3 SAT, ATR x1.5 stop, haber stopu; hedef x1.5/x3/x4.5 -> %33/%33/kalan
Saat: tüm log zamanları İstanbul saati (TSİ, UTC+3) ile yazılır."""
import datetime as dt
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

TRADE, DATA = "https://paper-api.alpaca.markets", "https://data.alpaca.markets"  # yalnız paper
TSI = dt.timezone(dt.timedelta(hours=3))
MAXP, RISK, HL = 8, 0.005, 6 * 3600
NEWS_VETO, NEWS_STOP = -0.2, -0.5
TF = {"G": ("1Day", 86400, 400), "2S": ("2Hour", 7200, 90), "1S": ("1Hour", 3600, 45), "15dk": ("15Min", 900, 12)}

# Emtia, endeks, ülke ve döviz ETF'leri (ABD borsasında hisse gibi işlem görür)
ETF = ("GLD SLV PPLT PALL USO BNO UNG CPER DBA CORN WEAT SOYB DBC "
       "SPY QQQ DIA IWM EWG EWU EWJ MCHI INDA EWZ TUR UUP FXE FXY FXB "
       "JO CANE NIB UGA DBB URA LIT WOOD EWH EWC EWA EWY EWT EWP EWI EWL EWN EWQ FXA FXC FXF").split()
# ETF proxy -> news.json sembol karşılıkları
NEWS_ALIAS = {
    "GLD": "XAUUSD", "SLV": "XAGUSD", "PPLT": "XPTUSD", "PALL": "XPDUSD", "USO": "WTI", "BNO": "BRENT",
    "UNG": "NATGAS", "CPER": "COPPER", "WEAT": "WHEAT", "SOYB": "SOYBEAN", "JO": "COFFEE", "CANE": "SUGAR",
    "NIB": "COCOA", "UGA": "GASOLINE", "DBB": "ALUMINUM", "URA": "URANIUM", "LIT": "LITHIUM", "WOOD": "LUMBER",
    "SPY": "SPX", "QQQ": "NDX", "DIA": "DJI", "IWM": "RUT", "EWG": "DAX", "EWU": "FTSE", "EWJ": "NIKKEI",
    "EWH": "HSI", "TUR": "XU100", "MCHI": "SHANGHAI", "INDA": "NIFTY50", "EWZ": "BOVESPA", "UUP": "DXY",
    "FXE": "EURUSD", "FXY": "USDJPY", "FXB": "GBPUSD", "FXA": "AUDUSD", "FXC": "USDCAD", "FXF": "USDCHF",
}


def now_tsi():
    return dt.datetime.now(TSI).strftime("%Y-%m-%d %H:%M:%S TSİ")


def log(*args):
    print(f"[{now_tsi()}]", *args)


def load_news_scores():
    """news.json varsa sembol bazlı güncel duygu skorunu döndürür."""
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "news.json")
    if not os.path.exists(path):
        return {}
    try:
        d = json.load(open(path, encoding="utf-8"))
        now = time.time()
        acc = {}
        for it in d.get("items", []):
            age = max(0, now - float(it.get("ts") or now))
            if age > 48 * 3600:
                continue
            w = 0.5 ** (age / HL)
            sc = float(it.get("s") or 0)
            for s in it.get("syms", []):
                a, b = acc.get(s, (0.0, 0.0))
                acc[s] = (a + w * sc, b + w)
        return {s: max(-1.0, min(1.0, a / (b + 0.5))) for s, (a, b) in acc.items()}
    except Exception:
        return {}


def news_score(sym, scores):
    key = NEWS_ALIAS.get(sym, sym.replace("/", "-"))
    return scores.get(key, 0.0)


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
    if not symbols:
        return {}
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


def make_cid(prefix, a, b, tail):
    return f"{prefix}|{a}|{b}|{tail}"[:48]


def order(sym, side, qty, cid):
    tif = "gtc" if "/" in sym else "day"
    api(TRADE + "/v2/orders", "POST", {"symbol": sym, "qty": f"{qty:.6f}".rstrip("0").rstrip("."), "side": side,
                                        "type": "market", "time_in_force": tif, "client_order_id": cid[:48]})
    log(side.upper(), sym, qty, cid[:48])


def manage_all(positions, pending, history, market_open, scores):
    """Yalnız botun açtığı pozisyonları yönetir (toplu bar çekimi ile)."""
    todo = []
    for pos in positions:
        key = pos["symbol"].replace("/", "")
        if key in pending:
            continue
        mine = [o for o in history if o["symbol"].replace("/", "") == key and float(o.get("filled_qty") or 0) > 0]
        buy = next((o for o in mine if o["side"] == "buy" and (o.get("client_order_id") or "").startswith("mt|")), None)
        if not buy:
            continue
        sym = buy["symbol"]
        if "/" not in sym and not market_open:
            continue
        todo.append((pos, key, sym, mine, buy))
    if not todo:
        return
    syms = list(dict.fromkeys(sym for _, _, sym, _, _ in todo))
    m15_all = bars(syms, "15dk")
    day_all = bars(syms, "G")
    for pos, key, sym, mine, buy in todo:
        try:
            parts = buy["client_order_id"].split("|")
            atr, mult = float(parts[1]), float(parts[2])
            entry = float(buy["filled_avg_price"])
            buy_at = buy.get("filled_at") or ""
            hit = sum(
                (o.get("client_order_id") or "").startswith("mt-tp")
                and bool(o.get("filled_at")) and bool(buy_at) and o["filled_at"] > buy_at
                for o in mine
            )
            m15, day = engine(m15_all.get(sym, [])), engine(day_all.get(sym, []))
            price, qty, stamp = float(pos["current_price"]), float(pos["qty"]), int(time.time())
            ns = news_score(sym, scores)
            why = ("stop" if price <= entry - 1.5 * atr else
                   "ema15" if m15 and m15["c"] < m15["em"] else
                   "emaG" if day and day["c"] < day["em"] else
                   "t3sat" if m15 and m15["state"] == -1 else
                   "haber" if ns < NEWS_STOP else "")
            if why:
                order(sym, "sell", qty, make_cid("mt-x", why, key, stamp))
            elif hit < 3 and price >= entry + atr * (1.5, 3.0, 4.5)[hit] * mult:
                part = qty if hit == 2 else min(qty, float(buy["filled_qty"]) * 0.33)
                order(sym, "sell", part, f"mt-tp{hit + 1}|{key}|{stamp}"[:48])
        except Exception as e:
            log("Yönetim hatası", sym, e)


def universe():
    stocks = api(DATA + "/v1beta1/screener/stocks/most-actives?top=100&by=volume")["most_actives"]
    coins = api(TRADE + "/v2/assets?status=active&asset_class=crypto")
    names = list(dict.fromkeys(ETF + [s["symbol"] for s in stocks]))
    return names, [c["symbol"] for c in coins if c["tradable"] and c["symbol"].endswith("/USD")]


def main():
    scores = load_news_scores()
    acc = api(TRADE + "/v2/account")
    market_open = api(TRADE + "/v2/clock")["is_open"]
    history = api(TRADE + "/v2/orders?status=all&limit=500&direction=desc")
    pending = {o["symbol"].replace("/", "") for o in api(TRADE + "/v2/orders?status=open&limit=500")}
    positions = api(TRADE + "/v2/positions")
    held = {p["symbol"].replace("/", "") for p in positions}
    manage_all(positions, pending, history, market_open, scores)

    free = MAXP - len(held | pending)
    stocks, coins = universe()
    cands = coins + (stocks if market_open else [])
    for tf in ("G", "2S", "1S"):  # her adımda yalnız yükselenler kalır
        data = bars(cands, tf)
        cands = [s for s in cands if rising(engine(data.get(s, [])))]
        log(tf, "yükselen:", len(cands))
    data = bars(cands, "15dk")
    cash, equity = float(acc["cash"]), float(acc["equity"])
    for sym in cands:
        x = engine(data.get(sym, []))
        key = sym.replace("/", "")
        if free <= 0 or not (rising(x) and x["fresh"]) or key in held | pending:
            continue
        ns = news_score(sym, scores)
        if ns < NEWS_VETO:
            log("HABER-VETO", sym, f"{ns:+.2f}")
            continue
        qty = min(equity * RISK / (1.5 * x["atr"] or 1), min(equity / MAXP, cash * 0.98) / x["c"])
        try:
            if "/" not in sym and not api(TRADE + "/v2/assets/" + sym)["fractionable"]:
                qty = int(qty)
            if qty * x["c"] < 10:
                continue
            cid = make_cid("mt", f"{x['atr']:.6g}", f"{1 + min(x['slope'], .5):.3f}", f"{key}{int(time.time())}")
            order(sym, "buy", qty, cid)
            free -= 1
            cash -= qty * x["c"]
        except Exception as e:
            log("Alış hatası", sym, e)
    log("Tur bitti. Varlık:", acc["equity"], "Nakit:", acc["cash"], "ABD Borsası:", "AÇIK" if market_open else "KAPALI")


if __name__ == "__main__":
    main()
