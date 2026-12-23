"""
news_server.py - global piyasa haberlerini canlı çeker, olumlu/olumsuz skorlar,
enstrümanlara eşler ve yerel olarak sunar. Ek paket gerekmez (Python 3.9+).

Kullanım
  python news_server.py            # sunucuyu başlat: http://127.0.0.1:8765/news
  python news_server.py --check    # her haber kanalını dener, OK / FAIL yazar
  python news_server.py --once     # bir kez çeker, en güçlü haberleri listeler

Kapsam
  Emtia · Kripto · ABD endeksleri ve Nasdaq hisseleri · Borsa İstanbul / BIST · Forex · Global Endeksler.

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
REFRESH_SEC = 30
MAX_AGE = 48 * 3600
UA = {"User-Agent": "Mozilla/5.0 (merttradingalgoboth news)"}


def gn(q, tr=False):
    base = "https://news.google.com/rss/search?q=" + urllib.parse.quote(q)
    return base + ("&hl=tr&gl=TR&ceid=TR:tr" if tr else "&hl=en-US&gl=US&ceid=US:en")


# (ad, adres, grup etiketleri) - tümü doğrulanmış canlı global haber kaynakları
FEEDS = [
    ("WSJ Markets", "https://feeds.content.dowjones.io/public/rss/RSSMarketsMain", ["Endeks", "Nasdaq/ABD", "Forex"]),
    ("CNBC Top News", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114", ["Endeks", "Nasdaq/ABD"]),
    ("CNBC Finance", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664", ["Endeks", "Nasdaq/ABD", "Forex"]),
    ("CNBC Tech", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=19854910", ["Nasdaq/ABD"]),
    ("CNBC Economy", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258", ["Endeks", "Forex", "Emtia"]),
    ("MarketWatch", "https://feeds.content.dowjones.io/public/rss/mw_topstories", ["Endeks", "Nasdaq/ABD"]),
    ("MW Realtime", "https://feeds.content.dowjones.io/public/rss/mw_realtimeheadlines", ["Endeks", "Nasdaq/ABD"]),
    ("FT Markets", "https://www.ft.com/markets?format=rss", ["Endeks", "Forex", "Emtia"]),
    ("Seeking Alpha", "https://seekingalpha.com/market_currents.xml", ["Nasdaq/ABD", "Endeks"]),
    ("Investing.com", "https://www.investing.com/rss/news.rss", ["Endeks", "Forex", "Emtia"]),
    ("Investing TR", "https://tr.investing.com/rss/news.rss", ["BIST", "Forex", "Emtia"]),
    ("BBC Business", "https://feeds.bbci.co.uk/news/business/rss.xml", ["Endeks", "Forex"]),
    ("Federal Reserve", "https://www.federalreserve.gov/feeds/press_all.xml", ["Forex", "Endeks"]),
    ("ECB Press", "https://www.ecb.europa.eu/rss/press.html", ["Forex", "Endeks"]),
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss", ["Kripto"]),
    ("Cointelegraph", "https://cointelegraph.com/rss", ["Kripto"]),
    ("Decrypt", "https://decrypt.co/feed", ["Kripto"]),
    ("The Block", "https://www.theblock.co/rss.xml", ["Kripto"]),
    ("Bitcoin Mag", "https://bitcoinmagazine.com/.rss/full/", ["Kripto"]),
    ("OilPrice", "https://oilprice.com/rss/main", ["Emtia"]),
    ("Bloomberg HT", "https://www.bloomberght.com/rss", ["BIST", "Forex", "Emtia"]),
    ("AA Ekonomi", "https://www.aa.com.tr/tr/rss/default?cat=ekonomi", ["BIST", "Forex"]),
    ("Dünya Ekonomi", "https://www.dunya.com/rss", ["BIST", "Forex", "Emtia"]),
    ("Ekonomim", "https://www.ekonomim.com/rss", ["BIST", "Forex"]),
    ("GN Reuters Biz", gn("Reuters markets OR stocks OR Federal Reserve OR ECB when:1d"), ["Endeks", "Nasdaq/ABD", "Forex"]),
    ("GN Kripto", gn("bitcoin OR ethereum OR solana OR XRP OR BNB OR cardano OR avalanche OR chainlink OR crypto when:1d"), ["Kripto"]),
    ("GN Kripto TR", gn("bitcoin OR ethereum OR solana OR kripto para when:1d", True), ["Kripto"]),
    ("GN Emtia", gn("gold OR silver OR platinum OR crude oil OR brent OR natural gas OR copper price when:1d"), ["Emtia"]),
    ("GN Metal Tarım", gn("wheat OR corn OR soybean OR coffee OR cocoa OR sugar OR aluminum OR uranium OR lithium price when:1d"), ["Emtia"]),
    ("GN ABD Endeks", gn("S&P 500 OR Nasdaq OR Dow Jones OR Russell 2000 OR VIX OR DXY when:1d"), ["Endeks", "Nasdaq/ABD"]),
    ("GN Global Endeks", gn("DAX OR FTSE OR Nikkei OR Hang Seng OR KOSPI OR SENSEX OR STOXX 50 OR CAC 40 OR BOVESPA when:1d"), ["Endeks"]),
    ("GN ABD Hisse", gn("Apple OR Microsoft OR Nvidia OR Tesla OR Amazon OR Alphabet OR Meta OR AMD OR Netflix OR JPMorgan stock when:1d"), ["Nasdaq/ABD"]),
    ("GN Nasdaq Tech", gn("Broadcom OR Intel OR Qualcomm OR Palantir OR Coinbase OR MicroStrategy OR Micron OR ARM OR ASML OR TSMC OR CrowdStrike stock when:1d"), ["Nasdaq/ABD"]),
    ("GN Forex", gn("forex OR EUR/USD OR GBP/USD OR USD/JPY OR USD/TRY OR dolar OR euro OR yen OR pound when:1d"), ["Forex"]),
    ("GN TR Piyasa", gn("dolar OR euro OR altın OR TCMB OR faiz OR enflasyon OR BIST 100 when:1d", True), ["BIST", "Forex", "Emtia"]),
    ("GN BIST Hisse", gn("THY OR Aselsan OR Garanti OR Akbank OR BİM OR Ereğli OR Koç Holding OR Tüpraş OR Pegasus OR Turkcell OR Ford Otosan hisse when:1d", True), ["BIST"]),
]

# sembol -> (grup, anahtar kelimeler)  [simülatördeki genişletilmiş listeyle uyumlu]
SYMS = {
    # Kripto
    "BTC-USD": ("Kripto", ["bitcoin", "btc"]), "ETH-USD": ("Kripto", ["ethereum", "ether", "eth"]),
    "SOL-USD": ("Kripto", ["solana", "sol"]), "XRP-USD": ("Kripto", ["xrp", "ripple"]),
    "BNB-USD": ("Kripto", ["bnb", "binance coin"]), "DOGE-USD": ("Kripto", ["dogecoin", "doge"]),
    "ADA-USD": ("Kripto", ["cardano", "ada"]), "AVAX-USD": ("Kripto", ["avalanche", "avax"]),
    "LINK-USD": ("Kripto", ["chainlink"]), "DOT-USD": ("Kripto", ["polkadot"]),
    "LTC-USD": ("Kripto", ["litecoin", "ltc"]), "TRX-USD": ("Kripto", ["tron", "trx"]),
    "TON-USD": ("Kripto", ["toncoin"]), "SHIB-USD": ("Kripto", ["shiba inu", "shib"]),
    "NEAR-USD": ("Kripto", ["near protocol"]), "SUI-USD": ("Kripto", ["sui network", "sui token"]),
    "UNI-USD": ("Kripto", ["uniswap"]), "BCH-USD": ("Kripto", ["bitcoin cash", "bch"]),
    "ETC-USD": ("Kripto", ["ethereum classic"]), "XLM-USD": ("Kripto", ["stellar", "xlm"]),
    "HBAR-USD": ("Kripto", ["hedera", "hbar"]), "ALGO-USD": ("Kripto", ["algorand"]),
    "VET-USD": ("Kripto", ["vechain"]), "ATOM-USD": ("Kripto", ["cosmos"]),
    "ICP-USD": ("Kripto", ["internet computer", "icp"]), "FIL-USD": ("Kripto", ["filecoin"]),
    "ARB-USD": ("Kripto", ["arbitrum"]), "OP-USD": ("Kripto", ["optimism"]),
    "POL-USD": ("Kripto", ["polygon", "matic"]), "APT-USD": ("Kripto", ["aptos"]),
    "SEI-USD": ("Kripto", ["sei network"]), "INJ-USD": ("Kripto", ["injective"]),
    "AAVE-USD": ("Kripto", ["aave"]), "MKR-USD": ("Kripto", ["makerdao", "maker"]),
    "LDO-USD": ("Kripto", ["lido"]), "CRV-USD": ("Kripto", ["curve dao"]),
    "RUNE-USD": ("Kripto", ["thorchain"]), "FET-USD": ("Kripto", ["fetch.ai", "artificial superintelligence"]),
    "RENDER-USD": ("Kripto", ["render token", "render network"]), "TAO-USD": ("Kripto", ["bittensor"]),
    "STX-USD": ("Kripto", ["stacks"]), "PEPE-USD": ("Kripto", ["pepe"]),
    # Forex
    "EURUSD": ("Forex", ["eur/usd", "eurusd", "euro", "ecb"]),
    "GBPUSD": ("Forex", ["gbp/usd", "gbpusd", "pound", "sterling", "bank of england"]),
    "USDJPY": ("Forex", ["usd/jpy", "usdjpy", "yen", "bank of japan", "boj"]),
    "USDTRY": ("Forex", ["usd/try", "usdtry", "dolar/tl", "türk lirası", "lira", "tcmb", "merkez bankası"]),
    "EURTRY": ("Forex", ["eur/try", "eurtry", "euro/tl"]),
    "GBPTRY": ("Forex", ["gbp/try", "gbptry", "sterlin/tl"]),
    "AUDUSD": ("Forex", ["aud/usd", "audusd", "australian dollar", "rba"]),
    "USDCHF": ("Forex", ["usd/chf", "usdchf", "swiss franc", "snb"]),
    "USDCAD": ("Forex", ["usd/cad", "usdcad", "canadian dollar", "loonie", "bank of canada"]),
    "NZDUSD": ("Forex", ["nzd/usd", "nzdusd", "new zealand dollar", "rbnz"]),
    "USDCNH": ("Forex", ["usd/cnh", "usdcnh", "yuan", "renminbi", "pboc"]),
    "USDMXN": ("Forex", ["usd/mxn", "mexican peso"]),
    "USDBRL": ("Forex", ["usd/brl", "brazilian real"]),
    "USDZAR": ("Forex", ["usd/zar", "south african rand"]),
    "USDINR": ("Forex", ["usd/inr", "indian rupee", "rbi"]),
    # Emtia
    "XAUUSD": ("Emtia", ["gold", "altın", "bullion", "ons altın"]),
    "XAGUSD": ("Emtia", ["silver", "gümüş"]),
    "XPTUSD": ("Emtia", ["platinum", "platin"]),
    "XPDUSD": ("Emtia", ["palladium", "paladyum"]),
    "WTI": ("Emtia", ["wti", "crude oil", "oil price", "ham petrol", "petrol", "opec"]),
    "BRENT": ("Emtia", ["brent"]),
    "NATGAS": ("Emtia", ["natural gas", "doğalgaz", "lng"]),
    "COPPER": ("Emtia", ["copper", "bakır"]),
    "WHEAT": ("Emtia", ["wheat", "buğday"]),
    "CORN": ("Emtia", ["corn", "mısır"]),
    "SOYBEAN": ("Emtia", ["soybean", "soybeans", "soya"]),
    "COFFEE": ("Emtia", ["coffee", "kahve"]),
    "SUGAR": ("Emtia", ["sugar", "şeker"]),
    "COTTON": ("Emtia", ["cotton", "pamuk"]),
    "COCOA": ("Emtia", ["cocoa", "kakao"]),
    "GASOLINE": ("Emtia", ["gasoline", "benzin"]),
    "ALUMINUM": ("Emtia", ["aluminum", "aluminium", "alüminyum"]),
    "ZINC": ("Emtia", ["zinc", "çinko"]),
    "NICKEL": ("Emtia", ["nickel", "nikel"]),
    "IRON": ("Emtia", ["iron ore", "demir cevheri"]),
    "LITHIUM": ("Emtia", ["lithium", "lityum"]),
    "URANIUM": ("Emtia", ["uranium", "uranyum"]),
    "LUMBER": ("Emtia", ["lumber", "kereste"]),
    "ORANGE": ("Emtia", ["orange juice", "portakal suyu"]),
    "CATTLE": ("Emtia", ["live cattle"]),
    "RUBBER": ("Emtia", ["rubber", "kauçuk"]),
    # Endeks
    "SPX": ("Endeks", ["s&p 500", "s&p500"]), "NDX": ("Endeks", ["nasdaq 100", "nasdaq composite", "nasdaq"]),
    "DJI": ("Endeks", ["dow jones", "dow"]), "RUT": ("Endeks", ["russell 2000"]),
    "DAX": ("Endeks", ["dax", "dax 40"]), "FTSE": ("Endeks", ["ftse 100", "ftse"]),
    "NIKKEI": ("Endeks", ["nikkei", "nikkei 225"]), "HSI": ("Endeks", ["hang seng"]),
    "XU100": ("Endeks", ["bist 100", "bist100", "borsa istanbul", "borsa i̇stanbul"]),
    "XU030": ("Endeks", ["bist 30", "bist30"]),
    "VIX": ("Endeks", ["vix", "fear gauge"]), "DXY": ("Endeks", ["dxy", "dollar index", "dolar endeksi"]),
    "STOXX50": ("Endeks", ["stoxx 50", "euro stoxx"]), "CAC40": ("Endeks", ["cac 40"]),
    "ASX200": ("Endeks", ["asx 200"]), "KOSPI": ("Endeks", ["kospi"]),
    "TAIEX": ("Endeks", ["taiex"]), "SENSEX": ("Endeks", ["sensex"]),
    "NIFTY50": ("Endeks", ["nifty 50", "nifty"]), "BOVESPA": ("Endeks", ["bovespa", "ibovespa"]),
    "SHANGHAI": ("Endeks", ["shanghai composite", "csi 300"]),
    # Nasdaq / ABD
    "AAPL": ("Nasdaq/ABD", ["apple", "aapl"]), "MSFT": ("Nasdaq/ABD", ["microsoft", "msft"]),
    "NVDA": ("Nasdaq/ABD", ["nvidia", "nvda"]), "TSLA": ("Nasdaq/ABD", ["tesla", "tsla"]),
    "AMZN": ("Nasdaq/ABD", ["amazon", "amzn"]), "GOOGL": ("Nasdaq/ABD", ["alphabet", "google", "googl"]),
    "META": ("Nasdaq/ABD", ["meta platforms", "facebook", "meta"]), "AMD": ("Nasdaq/ABD", ["amd", "advanced micro devices"]),
    "NFLX": ("Nasdaq/ABD", ["netflix", "nflx"]), "AVGO": ("Nasdaq/ABD", ["broadcom", "avgo"]),
    "INTC": ("Nasdaq/ABD", ["intel", "intc"]), "ORCL": ("Nasdaq/ABD", ["oracle", "orcl"]),
    "ADBE": ("Nasdaq/ABD", ["adobe", "adbe"]), "CRM": ("Nasdaq/ABD", ["salesforce"]),
    "QCOM": ("Nasdaq/ABD", ["qualcomm", "qcom"]), "PLTR": ("Nasdaq/ABD", ["palantir", "pltr"]),
    "COIN": ("Nasdaq/ABD", ["coinbase"]), "PYPL": ("Nasdaq/ABD", ["paypal", "pypl"]),
    "UBER": ("Nasdaq/ABD", ["uber"]), "SMCI": ("Nasdaq/ABD", ["super micro", "smci"]),
    "JPM": ("Nasdaq/ABD", ["jpmorgan", "jp morgan"]), "V": ("Nasdaq/ABD", ["visa"]),
    "BA": ("Nasdaq/ABD", ["boeing"]), "DIS": ("Nasdaq/ABD", ["disney"]),
    "WMT": ("Nasdaq/ABD", ["walmart"]), "KO": ("Nasdaq/ABD", ["coca-cola"]),
    "XOM": ("Nasdaq/ABD", ["exxon", "exxonmobil"]), "COST": ("Nasdaq/ABD", ["costco"]),
    "MCD": ("Nasdaq/ABD", ["mcdonald's", "mcdonalds"]), "NKE": ("Nasdaq/ABD", ["nike"]),
    "PFE": ("Nasdaq/ABD", ["pfizer"]), "LLY": ("Nasdaq/ABD", ["eli lilly", "lilly"]),
    "GS": ("Nasdaq/ABD", ["goldman sachs"]), "MSTR": ("Nasdaq/ABD", ["microstrategy", "strategy inc", "mstr"]),
    "AMAT": ("Nasdaq/ABD", ["applied materials"]), "LRCX": ("Nasdaq/ABD", ["lam research"]),
    "MU": ("Nasdaq/ABD", ["micron"]), "ARM": ("Nasdaq/ABD", ["arm holdings"]),
    "TSM": ("Nasdaq/ABD", ["tsmc", "taiwan semiconductor"]), "ASML": ("Nasdaq/ABD", ["asml"]),
    "MRVL": ("Nasdaq/ABD", ["marvell"]), "PANW": ("Nasdaq/ABD", ["palo alto networks"]),
    "CRWD": ("Nasdaq/ABD", ["crowdstrike"]), "SNOW": ("Nasdaq/ABD", ["snowflake"]),
    "DDOG": ("Nasdaq/ABD", ["datadog"]), "NOW": ("Nasdaq/ABD", ["servicenow"]),
    "INTU": ("Nasdaq/ABD", ["intuit"]), "BKNG": ("Nasdaq/ABD", ["booking holdings"]),
    "SHOP": ("Nasdaq/ABD", ["shopify"]), "ABNB": ("Nasdaq/ABD", ["airbnb"]),
    "MELI": ("Nasdaq/ABD", ["mercadolibre"]), "SBUX": ("Nasdaq/ABD", ["starbucks"]),
    "PEP": ("Nasdaq/ABD", ["pepsico"]), "PG": ("Nasdaq/ABD", ["procter & gamble"]),
    "JNJ": ("Nasdaq/ABD", ["johnson & johnson"]), "UNH": ("Nasdaq/ABD", ["unitedhealth"]),
    "MRK": ("Nasdaq/ABD", ["merck"]), "ABBV": ("Nasdaq/ABD", ["abbvie"]),
    "BAC": ("Nasdaq/ABD", ["bank of america"]), "WFC": ("Nasdaq/ABD", ["wells fargo"]),
    "MS": ("Nasdaq/ABD", ["morgan stanley"]), "BLK": ("Nasdaq/ABD", ["blackrock"]),
    "MA": ("Nasdaq/ABD", ["mastercard"]), "AXP": ("Nasdaq/ABD", ["american express"]),
    "CVX": ("Nasdaq/ABD", ["chevron"]), "CAT": ("Nasdaq/ABD", ["caterpillar"]),
    "DE": ("Nasdaq/ABD", ["john deere", "deere"]), "HON": ("Nasdaq/ABD", ["honeywell"]),
    "LMT": ("Nasdaq/ABD", ["lockheed martin"]), "RTX": ("Nasdaq/ABD", ["raytheon", "rtx"]),
    "GE": ("Nasdaq/ABD", ["ge aerospace", "general electric"]), "GM": ("Nasdaq/ABD", ["general motors"]),
    "HOOD": ("Nasdaq/ABD", ["robinhood"]), "SPOT": ("Nasdaq/ABD", ["spotify"]),
    # BIST
    "THYAO": ("BIST", ["türk hava yolları", "thy", "thyao"]), "ASELS": ("BIST", ["aselsan", "asels"]),
    "GARAN": ("BIST", ["garanti", "garan"]), "AKBNK": ("BIST", ["akbank", "akbnk"]),
    "BIMAS": ("BIST", ["bim", "bimas"]), "EREGL": ("BIST", ["ereğli", "erdemir", "eregl"]),
    "KCHOL": ("BIST", ["koç holding", "kchol"]), "TUPRS": ("BIST", ["tüpraş", "tuprs"]),
    "SISE": ("BIST", ["şişecam", "sise"]), "PGSUS": ("BIST", ["pegasus", "pgsus"]),
    "SASA": ("BIST", ["sasa polyester", "sasa"]), "FROTO": ("BIST", ["ford otosan", "froto"]),
    "TCELL": ("BIST", ["turkcell", "tcell"]), "ISCTR": ("BIST", ["iş bankası", "isctr"]),
    "YKBNK": ("BIST", ["yapı kredi", "ykbnk"]), "HALKB": ("BIST", ["halkbank", "halkb"]),
    "VAKBN": ("BIST", ["vakıfbank", "vakbn"]), "TOASO": ("BIST", ["tofaş", "toaso"]),
    "ARCLK": ("BIST", ["arçelik", "arclk"]), "PETKM": ("BIST", ["petkim", "petkm"]),
    "KRDMD": ("BIST", ["kardemir", "krdmd"]), "EKGYO": ("BIST", ["emlak konut", "ekgyo"]),
    "SAHOL": ("BIST", ["sabancı holding", "sahol"]), "KOZAL": ("BIST", ["koza altın", "kozal"]),
    "ENKAI": ("BIST", ["enka inşaat", "enkai"]), "TTKOM": ("BIST", ["türk telekom", "ttkom"]),
    "MGROS": ("BIST", ["migros", "mgros"]), "ASTOR": ("BIST", ["astor enerji", "astor"]),
    "AEFES": ("BIST", ["anadolu efes", "aefes"]), "ALARK": ("BIST", ["alarko", "alark"]),
    "AYGAZ": ("BIST", ["aygaz"]), "BRSAN": ("BIST", ["borusan", "brsan"]),
    "CCOLA": ("BIST", ["coca-cola içecek", "ccola"]), "CIMSA": ("BIST", ["çimsa", "cimsa"]),
    "DOAS": ("BIST", ["doğuş otomotiv", "doas"]), "DOHOL": ("BIST", ["doğan holding", "dohol"]),
    "ECILC": ("BIST", ["eczacıbaşı ilaç", "ecilc"]), "GUBRF": ("BIST", ["gübre taş", "gübretaş", "gubrf"]),
    "HEKTS": ("BIST", ["hektaş", "hekts"]), "KONTR": ("BIST", ["kontrolmatik", "kontr"]),
    "KOZAA": ("BIST", ["koza anadolu", "kozaa"]), "MAVI": ("BIST", ["mavi giyim", "mavi"]),
    "ODAS": ("BIST", ["odaş", "odas"]), "OTKAR": ("BIST", ["otokar", "otkar"]),
    "OYAKC": ("BIST", ["oyak çimento", "oyakc"]), "SOKM": ("BIST", ["şok marketler", "sokm"]),
    "TAVHL": ("BIST", ["tav havalimanları", "tavhl"]), "VESTL": ("BIST", ["vestel", "vestl"]),
}
_PAT = {s: re.compile(r"(?<!\w)(?:" + "|".join(re.escape(k) for k in kws) + r")(?!\w)") for s, (g, kws) in SYMS.items()}

POS_W = {"beats": 1.0, "beat": 0.8, "surge": 1.0, "surges": 1.2, "soars": 1.2, "jumps": 0.9, "rally": 0.8, "rallies": 0.9,
         "record": 0.8, "upgrade": 1.0, "upgrades": 1.0, "raises": 0.7, "profit": 0.6, "growth": 0.6, "approval": 0.9,
         "approved": 0.9, "partnership": 0.6, "wins": 0.7, "strong": 0.5, "gains": 0.6, "rises": 0.5, "buyback": 0.7,
         "dividend": 0.4, "breakthrough": 0.9, "boost": 0.6, "optimistic": 0.6, "recovery": 0.5, "ceasefire": 0.5,
         "bullish": 0.7, "outperform": 0.7, "demand": 0.3, "contract": 0.4,
         "rekor": 0.8, "artış": 0.6, "yükseldi": 0.7, "yükseliş": 0.6, "kâr": 0.6, "onay": 0.8, "büyüme": 0.6,
         "temettü": 0.4, "anlaşma": 0.4}
NEG_W = {"misses": 1.0, "miss": 0.8, "plunge": 1.0, "plunges": 1.2, "tumbles": 1.1, "slumps": 1.0, "falls": 0.6,
         "drops": 0.6, "crash": 1.2, "downgrade": 1.0, "downgrades": 1.0, "lawsuit": 0.8, "probe": 0.8,
         "investigation": 0.8, "fraud": 1.3, "bankruptcy": 1.4, "layoffs": 0.8, "recall": 0.9, "warning": 0.7,
         "warns": 0.7, "loss": 0.7, "losses": 0.7, "ban": 0.8, "sanctions": 0.8, "default": 1.1, "hack": 0.9,
         "breach": 0.9, "cuts": 0.6, "weak": 0.5, "fears": 0.6, "selloff": 0.9, "recession": 0.8, "tariffs": 0.6,
         "decline": 0.5, "shutdown": 0.8, "bearish": 0.7, "underperform": 0.7,
         "düştü": 0.7, "düşüş": 0.6, "zarar": 0.7, "soruşturma": 0.8, "dava": 0.7,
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
        with ThreadPoolExecutor(12) as ex:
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
            self.items, self.feeds, self.updated = items[:1200], status, now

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
