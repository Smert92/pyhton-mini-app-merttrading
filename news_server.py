"""
news_server.py - global piyasa haberlerini canlı çeker, olumlu/olumsuz skorlar,
enstrümanlara eşler ve yerel olarak sunar. Ek paket gerekmez (Python 3.9+).

Kullanım
  python news_server.py            # sunucuyu başlat: http://127.0.0.1:8765/news
  python news_server.py --check    # her haber kanalını dener, OK / FAIL yazar
  python news_server.py --once     # bir kez çeker, en güçlü haberleri listeler

Kapsam
  Emtia (altın, gümüş, petrol, doğalgaz, bakır) · Kripto · ABD endeksleri ve
  Nasdaq hisseleri · Borsa İstanbul hisseleri/BIST 100 · Forex.

Notlar
  - Sunucu yalnız 127.0.0.1'de dinler (dışarıdan erişilemez).
  - Kanal adresleri zamanla değişebilir. Çalışmayan kanal atlanır; --check ile
    hangilerinin çalıştığını gör ve FEEDS listesini düzenle.
  - Skorlama sözlük tabanlıdır (İngilizce + Türkçe). Başlığın bağlamını anlamaz.
  - Yatırım tavsiyesi değildir.
"""
import argparse
import datetime as dt
import email.utils
import json
import math
import re
import threading
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8765
REFRESH_SEC = 60
MAX_AGE = 48 * 3600
UA = {"User-Agent": "Mozilla/5.0 (merttradingalgoboth news)"}


def gn(q, tr=False):
    base = "https://news.google.com/rss/search?q=" + urllib.parse.quote(q)
    return base + ("&hl=tr&gl=TR&ceid=TR:tr" if tr else "&hl=en-US&gl=US&ceid=US:en")


# (ad, adres, grup etiketleri) - grup etiketi o gruptaki tüm enstrümanlara genel haber olarak gider
FEEDS = [
    ("Yahoo Finance", "https://finance.yahoo.com/news/rssindex", ["Endeks", "Nasdaq/ABD"]),
    ("CNBC Top News", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114", ["Endeks", "Nasdaq/ABD"]),
    ("CNBC Finance", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664", ["Endeks", "Nasdaq/ABD"]),
    ("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories", ["Endeks", "Nasdaq/ABD"]),
    ("Investing.com", "https://www.investing.com/rss/news.rss", ["Endeks", "Forex", "Emtia"]),
    ("BBC Business", "http://feeds.bbci.co.uk/news/business/rss.xml", ["Endeks"]),
    ("Federal Reserve", "https://www.federalreserve.gov/feeds/press_all.xml", ["Forex", "Endeks"]),
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/", ["Kripto"]),
    ("Cointelegraph", "https://cointelegraph.com/rss", ["Kripto"]),
    ("OilPrice", "https://oilprice.com/rss/main", ["Emtia"]),
    ("Bloomberg HT", "https://www.bloomberght.com/rss", ["BIST", "Forex"]),
    ("AA Ekonomi", "https://www.aa.com.tr/tr/rss/default?cat=ekonomi", ["BIST", "Forex"]),
    ("GN Emtia", gn("gold OR silver OR crude oil OR natural gas OR copper price when:1d"), ["Emtia"]),
    ("GN Kripto", gn("bitcoin OR ethereum OR solana OR XRP OR crypto when:1d"), ["Kripto"]),
    ("GN ABD Endeks", gn("S&P 500 OR Nasdaq OR Dow Jones when:1d"), ["Endeks", "Nasdaq/ABD"]),
    ("GN ABD Hisse", gn("Apple OR Microsoft OR Nvidia OR Tesla OR Amazon OR Alphabet OR Meta OR AMD stock when:1d"), ["Nasdaq/ABD"]),
    ("GN Forex", gn("forex OR dollar OR euro OR yen OR pound when:1d"), ["Forex"]),
    ("GN BIST", gn("Borsa İstanbul OR BIST 100 when:1d", True), ["BIST"]),
    ("GN BIST Hisse", gn("THY OR Aselsan OR Garanti OR Akbank OR BİM OR Ereğli OR Koç Holding OR Tüpraş hisse when:1d", True), ["BIST"]),
]

# sembol -> (grup, anahtar kelimeler)  [simülatördeki listeyle aynı semboller]
SYMS = {
    "BTC-USD": ("Kripto", ["bitcoin", "btc"]), "ETH-USD": ("Kripto", ["ethereum", "ether"]),
    "SOL-USD": ("Kripto", ["solana"]), "XRP-USD": ("Kripto", ["xrp", "ripple"]),
    "BNB-USD": ("Kripto", ["bnb", "binance coin"]), "DOGE-USD": ("Kripto", ["dogecoin", "doge"]),
    "EURUSD": ("Forex", ["euro", "eur/usd", "ecb"]), "GBPUSD": ("Forex", ["pound", "sterling", "bank of england"]),
    "USDJPY": ("Forex", ["yen", "bank of japan", "boj"]), "USDTRY": ("Forex", ["lira", "türk lirası", "tcmb", "merkez bankası"]),
    "AUDUSD": ("Forex", ["australian dollar", "rba"]),
    "XAUUSD": ("Emtia", ["gold", "altın", "bullion"]), "XAGUSD": ("Emtia", ["silver", "gümüş"]),
    "WTI": ("Emtia", ["wti", "crude", "oil", "petrol"]), "BRENT": ("Emtia", ["brent"]),
    "NATGAS": ("Emtia", ["natural gas", "doğalgaz", "lng"]), "COPPER": ("Emtia", ["copper", "bakır"]),
    "SPX": ("Endeks", ["s&p 500", "s&p500"]), "NDX": ("Endeks", ["nasdaq 100", "nasdaq composite", "nasdaq"]),
    "DJI": ("Endeks", ["dow jones", "dow"]), "XU100": ("Endeks", ["bist 100", "bist100", "borsa istanbul", "borsa i̇stanbul"]),
    "AAPL": ("Nasdaq/ABD", ["apple", "aapl"]), "MSFT": ("Nasdaq/ABD", ["microsoft", "msft"]),
    "NVDA": ("Nasdaq/ABD", ["nvidia", "nvda"]), "TSLA": ("Nasdaq/ABD", ["tesla", "tsla"]),
    "AMZN": ("Nasdaq/ABD", ["amazon", "amzn"]), "GOOGL": ("Nasdaq/ABD", ["alphabet", "google", "googl"]),
    "META": ("Nasdaq/ABD", ["meta platforms", "facebook", "meta"]), "AMD": ("Nasdaq/ABD", ["amd", "advanced micro devices"]),
    "THYAO": ("BIST", ["türk hava yolları", "thy", "thyao"]), "ASELS": ("BIST", ["aselsan", "asels"]),
    "GARAN": ("BIST", ["garanti", "garan"]), "AKBNK": ("BIST", ["akbank", "akbnk"]),
    "BIMAS": ("BIST", ["bim", "bimas"]), "EREGL": ("BIST", ["ereğli", "erdemir", "eregl"]),
    "KCHOL": ("BIST", ["koç holding", "kchol"]), "TUPRS": ("BIST", ["tüpraş", "tuprs"]),
}
_PAT = {s: re.compile(r"(?<!\w)(?:" + "|".join(re.escape(k) for k in kws) + r")(?!\w)") for s, (g, kws) in SYMS.items()}

POS_W = {"beats": 1.0, "beat": 0.8, "surge": 1.0, "surges": 1.2, "soars": 1.2, "jumps": 0.9, "rally": 0.8, "rallies": 0.9,
         "record": 0.8, "upgrade": 1.0, "upgrades": 1.0, "raises": 0.7, "profit": 0.6, "growth": 0.6, "approval": 0.9,
         "approved": 0.9, "partnership": 0.6, "wins": 0.7, "strong": 0.5, "gains": 0.6, "rises": 0.5, "buyback": 0.7,
         "dividend": 0.4, "breakthrough": 0.9, "boost": 0.6, "optimistic": 0.6, "recovery": 0.5, "ceasefire": 0.5,
         "rekor": 0.8, "artış": 0.6, "yükseldi": 0.7, "yükseliş": 0.6, "kâr": 0.6, "onay": 0.8, "büyüme": 0.6,
         "temettü": 0.4, "anlaşma": 0.4}
NEG_W = {"misses": 1.0, "miss": 0.8, "plunge": 1.0, "plunges": 1.2, "tumbles": 1.1, "slumps": 1.0, "falls": 0.6,
         "drops": 0.6, "crash": 1.2, "downgrade": 1.0, "downgrades": 1.0, "lawsuit": 0.8, "probe": 0.8,
         "investigation": 0.8, "fraud": 1.3, "bankruptcy": 1.4, "layoffs": 0.8, "recall": 0.9, "warning": 0.7,
         "warns": 0.7, "loss": 0.7, "losses": 0.7, "ban": 0.8, "sanctions": 0.8, "default": 1.1, "hack": 0.9,
         "breach": 0.9, "cuts": 0.6, "weak": 0.5, "fears": 0.6, "selloff": 0.9, "recession": 0.8, "tariffs": 0.6,
         "decline": 0.5, "shutdown": 0.8, "düştü": 0.7, "düşüş": 0.6, "zarar": 0.7, "soruşturma": 0.8, "dava": 0.7,
         "iflas": 1.4, "ceza": 0.6, "uyarı": 0.6, "yaptırım": 0.8, "çöktü": 1.1, "geriledi": 0.6}
NEGATORS = {"not", "no", "fails", "denies", "without", "avoids", "değil", "yok"}


def headline_score(title):
    toks = re.findall(r"[\wçğıöşü]+", title.lower())
    sc = 0.0
    for i, t in enumerate(toks):
        w = POS_W.get(t, 0.0) - NEG_W.get(t, 0.0)
        if w and any(x in NEGATORS for x in toks[max(0, i - 2):i]):
            w = -0.8 * w
        sc += w
    return math.tanh(sc / 1.5)


def _ts(txt):
    if not txt:
        return time.time()
    try:
        return email.utils.parsedate_to_datetime(txt).timestamp()
    except (TypeError, ValueError):
        pass
    try:
        return dt.datetime.fromisoformat(txt.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return time.time()


def parse_feed(xml_bytes):
    """RSS 2.0 ve Atom."""
    root = ET.fromstring(xml_bytes)
    out = []
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        if title:
            out.append({"title": title, "ts": _ts(it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date"))})
    for en in root.iter("{http://www.w3.org/2005/Atom}entry"):
        title = (en.findtext("{http://www.w3.org/2005/Atom}title") or "").strip()
        if title:
            out.append({"title": title, "ts": _ts(en.findtext("{http://www.w3.org/2005/Atom}updated"))})
    return out


def http_get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=12) as r:
        return r.read(2_000_000)


def fetch_feed(feed):
    name, url, groups = feed
    try:
        items = parse_feed(http_get(url))
        return name, groups, items, None
    except Exception as e:
        return name, groups, [], str(e)[:120]


def enrich(title, ts, source, groups):
    t = title.lower()
    syms = [s for s, p in _PAT.items() if p.search(t)]
    g = set(groups) | {SYMS[s][0] for s in syms}
    return {"title": title, "ts": ts, "source": source, "s": round(headline_score(title), 3),
            "syms": syms, "groups": sorted(g)}


class Store:
    def __init__(self):
        self.lock = threading.Lock()
        self.items, self.feeds, self.updated = [], [], 0

    def refresh(self):
        with ThreadPoolExecutor(8) as ex:
            res = list(ex.map(fetch_feed, FEEDS))
        now, seen, items, status = time.time(), set(), [], []
        for name, groups, its, err in res:
            status.append({"name": name, "ok": err is None and bool(its), "n": len(its), "err": err})
            for it in its:
                key = re.sub(r"\W+", " ", it["title"].lower()).strip()
                if key in seen or now - it["ts"] > MAX_AGE or it["ts"] > now + 600:
                    continue
                seen.add(key)
                items.append(enrich(it["title"], it["ts"], name, groups))
        items.sort(key=lambda i: -i["ts"])
        with self.lock:
            self.items, self.feeds, self.updated = items[:700], status, now

    def snapshot(self):
        with self.lock:
            return {"updated": self.updated, "now": time.time(), "feeds": self.feeds, "items": self.items}


STORE = Store()


class H(BaseHTTPRequestHandler):
    def _send(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.end_headers()

    def do_GET(self):
        if self.path.startswith("/news"):
            self._send(200, STORE.snapshot())
        elif self.path.startswith("/health"):
            self._send(200, {"ok": True})
        else:
            self._send(404, {"error": "yok"})

    def log_message(self, *a):
        pass


def loop():
    while True:
        try:
            STORE.refresh()
        except Exception as e:
            print("yenileme hatası:", e)
        time.sleep(REFRESH_SEC)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--once", action="store_true")
    a = ap.parse_args()
    if a.check or a.once:
        STORE.refresh()
        snap = STORE.snapshot()
        if a.check:
            for f in snap["feeds"]:
                print(("OK  " if f["ok"] else "FAIL"), f"{f['name']:<16}", f["n"], f["err"] or "")
        else:
            top = sorted(snap["items"], key=lambda i: -abs(i["s"]))[:15]
            for i in top:
                print(f"{i['s']:+.2f} [{i['source']}] {','.join(i['syms']) or '/'.join(i['groups'])}: {i['title'][:90]}")
        return
    threading.Thread(target=loop, daemon=True).start()
    print(f"Haber sunucusu: http://127.0.0.1:{PORT}/news  (durdurmak için Ctrl+C)")
    try:
        ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
    except KeyboardInterrupt:
        print("kapatıldı")


if __name__ == "__main__":
    main()
