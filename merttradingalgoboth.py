#!/usr/bin/env python3
"""
MERTTRADİNGALGOBOTH - HTML simülatörünün Python karşılığı (kâğıt üstü, gerçek emir yok)

Çalıştır
  python merttradingalgoboth.py                 # arayüzlü (Tkinter) panel
  python merttradingalgoboth.py --headless 1500 # arayüzsüz, 1500 mum çalıştırıp özet yazar

Dosyalar (aynı klasörde)
  blackhole.gif     (isteğe bağlı) sol paneldeki animasyonlu kara delik
  news_server.py    (isteğe bağlı) varsa canlı haber kanalları kullanılır, yoksa simüle haber

Strateji (dosyanın sonundaki T3 MOTORU; 15dk, 1S, 2S, G ayrı ayrı pozisyon açar)
  AL    : T3(3, 0.7) üstünde 3 kapanış + kendi EMA21 üstü + günlük kapanış > günlük EMA21
  SAT   : kendi/günlük EMA21 altı kapanış, ATR x1.5 stop, 3 kapanış T3 altı, haber stopu
  Hedef : ATR x1.5 / x3 / x4.5 -> %33 / %33 / kalan %34
  Haber : olumsuz haber girişi veto eder; haber tek başına işlem açmaz.
Yalnız alış yönlüdür. Fiyatlar simülasyondur. Yatırım tavsiyesi değildir.
"""
import argparse
import datetime as dt
import math
import os
import random
import re
import sys
import threading
import time
from math import ceil, tanh

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
try:
    import news_server as NS
except Exception:  # news_server.py yoksa simüle haber
    NS = None

START, STEP, HL, LEV = 10000.0, 900, 6 * 3600, 5
FEE = {"Emtia": .0003, "Endeks": .0002, "Kripto": .0006, "Forex": .0001, "Nasdaq/ABD": .0003, "BIST": .0004}
GROUPS = {"Kripto": "Kripto", "Nasdaq/ABD": "ABD Hisse + Nasdaq", "Emtia": "Emtia", "Forex": "Forex",
          "BIST": "Borsa İstanbul", "Endeks": "Endeks"}
MK = {"Trendli": (.0018, .03), "Karışık": (.001, .08), "Yatay": (0.0, .1)}

# (sembol, piyasa, ad, başlangıç fiyatı, 15 dk oynaklık) - örnek değerler, gerçek veri değil
UNIVERSE = [
    # Kripto
    ('BTC-USD', 'Kripto', 'Bitcoin', 90000, 0.006), ('ETH-USD', 'Kripto', 'Ethereum', 3000, 0.007),
    ('SOL-USD', 'Kripto', 'Solana', 140, 0.009), ('XRP-USD', 'Kripto', 'XRP', 2.2, 0.008),
    ('BNB-USD', 'Kripto', 'BNB', 600, 0.006), ('DOGE-USD', 'Kripto', 'Dogecoin', 0.15, 0.01),
    ('ADA-USD', 'Kripto', 'Cardano', 0.75, 0.009), ('AVAX-USD', 'Kripto', 'Avalanche', 35, 0.009),
    ('LINK-USD', 'Kripto', 'Chainlink', 15, 0.009), ('DOT-USD', 'Kripto', 'Polkadot', 6, 0.009),
    ('LTC-USD', 'Kripto', 'Litecoin', 90, 0.008), ('TRX-USD', 'Kripto', 'Tron', 0.2, 0.008),
    ('TON-USD', 'Kripto', 'Toncoin', 5.5, 0.009), ('SHIB-USD', 'Kripto', 'Shiba Inu', 2e-05, 0.012),
    ('NEAR-USD', 'Kripto', 'NEAR Protocol', 5, 0.01), ('SUI-USD', 'Kripto', 'Sui', 3.5, 0.011),
    ('UNI-USD', 'Kripto', 'Uniswap', 12, 0.01), ('BCH-USD', 'Kripto', 'Bitcoin Cash', 440, 0.008),
    ('ETC-USD', 'Kripto', 'Ethereum Classic', 25, 0.009), ('XLM-USD', 'Kripto', 'Stellar', 0.35, 0.01),
    ('HBAR-USD', 'Kripto', 'Hedera', 0.22, 0.01), ('ALGO-USD', 'Kripto', 'Algorand', 0.28, 0.01),
    ('VET-USD', 'Kripto', 'VeChain', 0.04, 0.01), ('ATOM-USD', 'Kripto', 'Cosmos', 6.5, 0.009),
    ('ICP-USD', 'Kripto', 'Internet Computer', 10, 0.01), ('FIL-USD', 'Kripto', 'Filecoin', 5, 0.01),
    ('ARB-USD', 'Kripto', 'Arbitrum', 0.75, 0.011), ('OP-USD', 'Kripto', 'Optimism', 1.8, 0.011),
    ('POL-USD', 'Kripto', 'Polygon', 0.45, 0.01), ('APT-USD', 'Kripto', 'Aptos', 9, 0.011),
    ('SEI-USD', 'Kripto', 'Sei', 0.45, 0.012), ('INJ-USD', 'Kripto', 'Injective', 22, 0.011),
    ('AAVE-USD', 'Kripto', 'Aave', 260, 0.01), ('MKR-USD', 'Kripto', 'Maker', 1500, 0.009),
    ('LDO-USD', 'Kripto', 'Lido DAO', 1.6, 0.011), ('CRV-USD', 'Kripto', 'Curve DAO', 0.85, 0.012),
    ('RUNE-USD', 'Kripto', 'THORChain', 4.5, 0.011), ('FET-USD', 'Kripto', 'Fetch.ai', 1.3, 0.012),
    ('RENDER-USD', 'Kripto', 'Render', 7, 0.011), ('TAO-USD', 'Kripto', 'Bittensor', 480, 0.012),
    ('STX-USD', 'Kripto', 'Stacks', 1.6, 0.011), ('PEPE-USD', 'Kripto', 'Pepe', 1.5e-05, 0.014),
    # Forex
    ('EURUSD', 'Forex', 'EUR/USD', 1.06, 0.0012), ('GBPUSD', 'Forex', 'GBP/USD', 1.27, 0.0014),
    ('USDJPY', 'Forex', 'USD/JPY', 150, 0.0014), ('USDTRY', 'Forex', 'USD/TRY', 34, 0.0016),
    ('AUDUSD', 'Forex', 'AUD/USD', 0.65, 0.0013), ('USDCHF', 'Forex', 'USD/CHF', 0.88, 0.0012),
    ('USDCAD', 'Forex', 'USD/CAD', 1.4, 0.0012), ('NZDUSD', 'Forex', 'NZD/USD', 0.59, 0.0014),
    ('EURGBP', 'Forex', 'EUR/GBP', 0.83, 0.001), ('EURJPY', 'Forex', 'EUR/JPY', 159, 0.0015),
    ('GBPJPY', 'Forex', 'GBP/JPY', 190, 0.0017), ('USDCNH', 'Forex', 'USD/CNH', 7.2, 0.0008),
    ('EURTRY', 'Forex', 'EUR/TRY', 36, 0.0018), ('GBPTRY', 'Forex', 'GBP/TRY', 43, 0.0019),
    ('EURCHF', 'Forex', 'EUR/CHF', 0.94, 0.001), ('EURCAD', 'Forex', 'EUR/CAD', 1.48, 0.0013),
    ('EURAUD', 'Forex', 'EUR/AUD', 1.63, 0.0014), ('GBPAUD', 'Forex', 'GBP/AUD', 1.95, 0.0015),
    ('GBPCAD', 'Forex', 'GBP/CAD', 1.78, 0.0014), ('GBPCHF', 'Forex', 'GBP/CHF', 1.12, 0.0013),
    ('AUDJPY', 'Forex', 'AUD/JPY', 97, 0.0016), ('AUDNZD', 'Forex', 'AUD/NZD', 1.1, 0.001),
    ('AUDCAD', 'Forex', 'AUD/CAD', 0.91, 0.0012), ('CADJPY', 'Forex', 'CAD/JPY', 107, 0.0015),
    ('CHFJPY', 'Forex', 'CHF/JPY', 170, 0.0015), ('NZDJPY', 'Forex', 'NZD/JPY', 88, 0.0016),
    ('USDMXN', 'Forex', 'USD/MXN', 20, 0.0022), ('USDBRL', 'Forex', 'USD/BRL', 6.0, 0.0024),
    ('USDZAR', 'Forex', 'USD/ZAR', 18, 0.0025), ('USDINR', 'Forex', 'USD/INR', 85, 0.0009),
    # Emtia
    ('XAUUSD', 'Emtia', 'Altın', 2650, 0.0025), ('XAGUSD', 'Emtia', 'Gümüş', 31, 0.004),
    ('XPTUSD', 'Emtia', 'Platin', 950, 0.004), ('XPDUSD', 'Emtia', 'Paladyum', 980, 0.005),
    ('WTI', 'Emtia', 'WTI Ham Petrol', 70, 0.005), ('BRENT', 'Emtia', 'Brent Petrol', 74, 0.005),
    ('NATGAS', 'Emtia', 'Doğalgaz', 3, 0.008), ('COPPER', 'Emtia', 'Bakır', 4.5, 0.004),
    ('WHEAT', 'Emtia', 'Buğday', 5.5, 0.006), ('CORN', 'Emtia', 'Mısır', 4.4, 0.005),
    ('SOYBEAN', 'Emtia', 'Soya', 10, 0.005), ('COFFEE', 'Emtia', 'Kahve', 3.2, 0.008),
    ('SUGAR', 'Emtia', 'Şeker', 0.2, 0.006), ('COTTON', 'Emtia', 'Pamuk', 0.7, 0.005),
    ('COCOA', 'Emtia', 'Kakao', 9000, 0.012), ('GASOLINE', 'Emtia', 'Benzin', 2.1, 0.006),
    ('ALUMINUM', 'Emtia', 'Alüminyum', 2600, 0.0045), ('ZINC', 'Emtia', 'Çinko', 3000, 0.005),
    ('NICKEL', 'Emtia', 'Nikel', 16000, 0.0065), ('IRON', 'Emtia', 'Demir Cevheri', 105, 0.0055),
    ('LITHIUM', 'Emtia', 'Lityum', 11000, 0.009), ('URANIUM', 'Emtia', 'Uranyum', 75, 0.0065),
    ('HEATOIL', 'Emtia', 'Kalorifer Yakıtı', 2.25, 0.0055), ('OATS', 'Emtia', 'Yulaf', 3.6, 0.006),
    ('RICE', 'Emtia', 'Pirinç', 15, 0.0045), ('LUMBER', 'Emtia', 'Kereste', 550, 0.007),
    ('ORANGE', 'Emtia', 'Portakal Suyu', 4.8, 0.009), ('CATTLE', 'Emtia', 'Canlı Sığır', 1.9, 0.0035),
    ('HOGS', 'Emtia', 'Yağsız Domuz', 0.85, 0.005), ('RUBBER', 'Emtia', 'Kauçuk', 200, 0.005),
    # Nasdaq/ABD
    ('AAPL', 'Nasdaq/ABD', 'Apple', 230, 0.004), ('MSFT', 'Nasdaq/ABD', 'Microsoft', 420, 0.0035),
    ('NVDA', 'Nasdaq/ABD', 'Nvidia', 140, 0.0065), ('TSLA', 'Nasdaq/ABD', 'Tesla', 350, 0.0075),
    ('AMZN', 'Nasdaq/ABD', 'Amazon', 210, 0.0045), ('GOOGL', 'Nasdaq/ABD', 'Alphabet', 175, 0.004),
    ('META', 'Nasdaq/ABD', 'Meta', 580, 0.005), ('AMD', 'Nasdaq/ABD', 'AMD', 140, 0.0065),
    ('NFLX', 'Nasdaq/ABD', 'Netflix', 800, 0.0045), ('AVGO', 'Nasdaq/ABD', 'Broadcom', 170, 0.006),
    ('INTC', 'Nasdaq/ABD', 'Intel', 22, 0.006), ('ORCL', 'Nasdaq/ABD', 'Oracle', 170, 0.005),
    ('ADBE', 'Nasdaq/ABD', 'Adobe', 500, 0.005), ('CRM', 'Nasdaq/ABD', 'Salesforce', 330, 0.005),
    ('QCOM', 'Nasdaq/ABD', 'Qualcomm', 160, 0.005), ('PLTR', 'Nasdaq/ABD', 'Palantir', 70, 0.009),
    ('COIN', 'Nasdaq/ABD', 'Coinbase', 250, 0.009), ('PYPL', 'Nasdaq/ABD', 'PayPal', 80, 0.005),
    ('UBER', 'Nasdaq/ABD', 'Uber', 75, 0.0055), ('SMCI', 'Nasdaq/ABD', 'Super Micro', 40, 0.012),
    ('JPM', 'Nasdaq/ABD', 'JPMorgan', 230, 0.0035), ('V', 'Nasdaq/ABD', 'Visa', 300, 0.003),
    ('BA', 'Nasdaq/ABD', 'Boeing', 170, 0.005), ('DIS', 'Nasdaq/ABD', 'Disney', 100, 0.0045),
    ('WMT', 'Nasdaq/ABD', 'Walmart', 90, 0.003), ('KO', 'Nasdaq/ABD', 'Coca-Cola', 62, 0.0025),
    ('XOM', 'Nasdaq/ABD', 'Exxon Mobil', 115, 0.0035), ('COST', 'Nasdaq/ABD', 'Costco', 950, 0.0035),
    ('MCD', 'Nasdaq/ABD', "McDonald's", 295, 0.003), ('NKE', 'Nasdaq/ABD', 'Nike', 80, 0.005),
    ('PFE', 'Nasdaq/ABD', 'Pfizer', 26, 0.004), ('LLY', 'Nasdaq/ABD', 'Eli Lilly', 800, 0.005),
    ('GS', 'Nasdaq/ABD', 'Goldman Sachs', 520, 0.004), ('MSTR', 'Nasdaq/ABD', 'MicroStrategy', 380, 0.015),
    ('AMAT', 'Nasdaq/ABD', 'Applied Materials', 180, 0.006), ('LRCX', 'Nasdaq/ABD', 'Lam Research', 80, 0.0065),
    ('MU', 'Nasdaq/ABD', 'Micron', 105, 0.0075), ('ARM', 'Nasdaq/ABD', 'Arm Holdings', 145, 0.0085),
    ('TSM', 'Nasdaq/ABD', 'TSMC', 200, 0.0055), ('ASML', 'Nasdaq/ABD', 'ASML', 720, 0.0055),
    ('MRVL', 'Nasdaq/ABD', 'Marvell', 110, 0.0075), ('PANW', 'Nasdaq/ABD', 'Palo Alto Networks', 190, 0.0055),
    ('CRWD', 'Nasdaq/ABD', 'CrowdStrike', 360, 0.007), ('SNOW', 'Nasdaq/ABD', 'Snowflake', 165, 0.008),
    ('DDOG', 'Nasdaq/ABD', 'Datadog', 145, 0.007), ('NOW', 'Nasdaq/ABD', 'ServiceNow', 1050, 0.005),
    ('INTU', 'Nasdaq/ABD', 'Intuit', 650, 0.0045), ('BKNG', 'Nasdaq/ABD', 'Booking Holdings', 5000, 0.004),
    ('SHOP', 'Nasdaq/ABD', 'Shopify', 110, 0.008), ('ABNB', 'Nasdaq/ABD', 'Airbnb', 135, 0.006),
    ('MELI', 'Nasdaq/ABD', 'MercadoLibre', 1900, 0.006), ('SBUX', 'Nasdaq/ABD', 'Starbucks', 95, 0.004),
    ('PEP', 'Nasdaq/ABD', 'PepsiCo', 155, 0.0028), ('PG', 'Nasdaq/ABD', 'Procter & Gamble', 170, 0.0025),
    ('JNJ', 'Nasdaq/ABD', 'Johnson & Johnson', 150, 0.0028), ('UNH', 'Nasdaq/ABD', 'UnitedHealth', 520, 0.0038),
    ('MRK', 'Nasdaq/ABD', 'Merck', 100, 0.0038), ('ABBV', 'Nasdaq/ABD', 'AbbVie', 180, 0.0035),
    ('BAC', 'Nasdaq/ABD', 'Bank of America', 45, 0.004), ('WFC', 'Nasdaq/ABD', 'Wells Fargo', 72, 0.0042),
    ('MS', 'Nasdaq/ABD', 'Morgan Stanley', 130, 0.004), ('BLK', 'Nasdaq/ABD', 'BlackRock', 1020, 0.0038),
    ('MA', 'Nasdaq/ABD', 'Mastercard', 530, 0.0032), ('AXP', 'Nasdaq/ABD', 'American Express', 300, 0.004),
    ('CVX', 'Nasdaq/ABD', 'Chevron', 150, 0.0038), ('CAT', 'Nasdaq/ABD', 'Caterpillar', 380, 0.0042),
    ('DE', 'Nasdaq/ABD', 'John Deere', 440, 0.0042), ('HON', 'Nasdaq/ABD', 'Honeywell', 225, 0.0035),
    ('LMT', 'Nasdaq/ABD', 'Lockheed Martin', 490, 0.0038), ('RTX', 'Nasdaq/ABD', 'RTX', 120, 0.0038),
    ('GE', 'Nasdaq/ABD', 'GE Aerospace', 175, 0.0045), ('GM', 'Nasdaq/ABD', 'General Motors', 52, 0.0048),
    ('HOOD', 'Nasdaq/ABD', 'Robinhood', 42, 0.011), ('SPOT', 'Nasdaq/ABD', 'Spotify', 480, 0.0065),
    # BIST
    ('THYAO', 'BIST', 'Türk Hava Yolları', 300, 0.0055), ('ASELS', 'BIST', 'Aselsan', 110, 0.0055),
    ('GARAN', 'BIST', 'Garanti BBVA', 130, 0.0055), ('AKBNK', 'BIST', 'Akbank', 65, 0.005),
    ('BIMAS', 'BIST', 'BİM', 540, 0.0045), ('EREGL', 'BIST', 'Ereğli Demir Çelik', 26, 0.0055),
    ('KCHOL', 'BIST', 'Koç Holding', 180, 0.005), ('TUPRS', 'BIST', 'Tüpraş', 160, 0.005),
    ('SISE', 'BIST', 'Şişecam', 45, 0.005), ('PGSUS', 'BIST', 'Pegasus', 250, 0.006),
    ('SASA', 'BIST', 'Sasa Polyester', 4, 0.007), ('FROTO', 'BIST', 'Ford Otosan', 1000, 0.0045),
    ('TCELL', 'BIST', 'Turkcell', 90, 0.005), ('ISCTR', 'BIST', 'İş Bankası', 14, 0.005),
    ('YKBNK', 'BIST', 'Yapı Kredi', 30, 0.0055), ('HALKB', 'BIST', 'Halkbank', 20, 0.0065),
    ('VAKBN', 'BIST', 'Vakıfbank', 25, 0.0055), ('TOASO', 'BIST', 'Tofaş', 250, 0.005),
    ('ARCLK', 'BIST', 'Arçelik', 140, 0.005), ('PETKM', 'BIST', 'Petkim', 20, 0.0055),
    ('KRDMD', 'BIST', 'Kardemir', 28, 0.0055), ('EKGYO', 'BIST', 'Emlak Konut', 18, 0.005),
    ('SAHOL', 'BIST', 'Sabancı Holding', 100, 0.005), ('KOZAL', 'BIST', 'Koza Altın', 18, 0.006),
    ('ENKAI', 'BIST', 'Enka İnşaat', 65, 0.0045), ('TTKOM', 'BIST', 'Türk Telekom', 55, 0.005),
    ('MGROS', 'BIST', 'Migros', 480, 0.005), ('ASTOR', 'BIST', 'Astor Enerji', 120, 0.007),
    ('AEFES', 'BIST', 'Anadolu Efes', 220, 0.005), ('ALARK', 'BIST', 'Alarko Holding', 95, 0.0055),
    ('AYGAZ', 'BIST', 'Aygaz', 165, 0.005), ('BRSAN', 'BIST', 'Borusan Boru', 450, 0.007),
    ('CCOLA', 'BIST', 'Coca-Cola İçecek', 60, 0.0048), ('CIMSA', 'BIST', 'Çimsa', 45, 0.0055),
    ('DOAS', 'BIST', 'Doğuş Otomotiv', 210, 0.0055), ('DOHOL', 'BIST', 'Doğan Holding', 16, 0.0055),
    ('ECILC', 'BIST', 'Eczacıbaşı İlaç', 50, 0.0055), ('GUBRF', 'BIST', 'Gübretaş', 240, 0.0075),
    ('HEKTS', 'BIST', 'Hektaş', 4.5, 0.007), ('KONTR', 'BIST', 'Kontrolmatik', 42, 0.008),
    ('KOZAA', 'BIST', 'Koza Anadolu', 75, 0.0065), ('MAVI', 'BIST', 'Mavi Giyim', 90, 0.0055),
    ('ODAS', 'BIST', 'Odaş Elektrik', 7, 0.007), ('OTKAR', 'BIST', 'Otokar', 460, 0.006),
    ('OYAKC', 'BIST', 'Oyak Çimento', 26, 0.0055), ('SOKM', 'BIST', 'Şok Marketler', 42, 0.0055),
    ('TAVHL', 'BIST', 'TAV Havalimanları', 260, 0.0052), ('VESTL', 'BIST', 'Vestel', 70, 0.006),
    # Endeks
    ('SPX', 'Endeks', 'S&P 500', 5900, 0.002), ('NDX', 'Endeks', 'Nasdaq 100', 20500, 0.0025),
    ('DJI', 'Endeks', 'Dow Jones', 43500, 0.0018), ('RUT', 'Endeks', 'Russell 2000', 2300, 0.0025),
    ('DAX', 'Endeks', 'DAX 40', 19500, 0.0025), ('FTSE', 'Endeks', 'FTSE 100', 8200, 0.002),
    ('NIKKEI', 'Endeks', 'Nikkei 225', 38500, 0.0028), ('HSI', 'Endeks', 'Hang Seng', 20000, 0.003),
    ('XU100', 'Endeks', 'BIST 100', 9800, 0.004), ('XU030', 'Endeks', 'BIST 30', 10500, 0.004),
    ('VIX', 'Endeks', 'VIX Korku Endeksi', 16, 0.012), ('DXY', 'Endeks', 'Dolar Endeksi (DXY)', 107, 0.0015),
    ('STOXX50', 'Endeks', 'Euro Stoxx 50', 4950, 0.0022), ('CAC40', 'Endeks', 'CAC 40', 7350, 0.0023),
    ('IBEX35', 'Endeks', 'IBEX 35', 11700, 0.0024), ('FTSEMIB', 'Endeks', 'FTSE MIB', 34500, 0.0025),
    ('SMI', 'Endeks', 'Swiss Market (SMI)', 11600, 0.0019), ('AEX', 'Endeks', 'AEX Hollanda', 890, 0.0022),
    ('ASX200', 'Endeks', 'ASX 200 Avustralya', 8300, 0.0021), ('KOSPI', 'Endeks', 'KOSPI Güney Kore', 2450, 0.003),
    ('TAIEX', 'Endeks', 'TAIEX Tayvan', 23000, 0.0032), ('SENSEX', 'Endeks', 'BSE Sensex', 79000, 0.0028),
    ('NIFTY50', 'Endeks', 'Nifty 50 Hindistan', 24000, 0.0028), ('BOVESPA', 'Endeks', 'Bovespa Brezilya', 122000, 0.0035),
    ('TSX', 'Endeks', 'S&P/TSX Kanada', 25000, 0.002), ('SHANGHAI', 'Endeks', 'Shanghai Composite', 3350, 0.0032),
]

POS = {"beats": 1, "beat": .8, "surge": 1, "surges": 1.2, "soars": 1.2, "jumps": .9, "rally": .8, "record": .8,
       "upgrade": 1, "upgrades": 1, "raises": .7, "profit": .6, "growth": .6, "approval": .9, "partnership": .6,
       "wins": .7, "strong": .5, "buyback": .7, "dividend": .4, "breakthrough": .9, "demand": .3, "contract": .4,
       "rekor": .8, "kâr": .6, "onay": .8, "büyüme": .6, "rallies": .9, "approved": .9, "gains": .6, "rises": .5, "bullish": .7, "outperform": .7}
NEG = {"misses": 1, "miss": .8, "plunge": 1, "plunges": 1.2, "tumbles": 1.1, "crash": 1.2, "downgrade": 1,
       "downgrades": 1, "lawsuit": .8, "probe": .8, "investigation": .8, "fraud": 1.3, "bankruptcy": 1.4,
       "layoffs": .8, "recall": .9, "warning": .7, "loss": .7, "losses": .7, "ban": .8, "sanctions": .8,
       "default": 1.1, "breach": .9, "cuts": .6, "weak": .5, "fears": .6, "selloff": .9, "zarar": .7,
       "soruşturma": .8, "dava": .7, "iflas": 1.4, "düştü": .7, "recession": .8, "tariffs": .6, "bearish": .7, "underperform": .7}
NOT = {"not", "no", "fails", "denies", "without", "değil"}
TP = ["{c} beats expectations, outlook raised", "{c} surges on record demand", "Analysts upgrade {c} after strong results",
      "{c} wins major contract as partnership expands", "{c} receives regulatory approval", "{c} rekor kâr açıkladı"]
TN = ["{c} misses expectations, cuts outlook", "{c} plunges amid fraud investigation", "Analysts downgrade {c} on weak demand",
      "{c} faces lawsuit and recall", "{c} hit by data breach, regulators open probe", "{c} hakkında soruşturma ve dava"]
TU = ["{c} to present at industry conference", "{c} schedules annual meeting", "{c} names new regional head"]


def ema(p, v, n):
    return p + (v - p) * 2 / (n + 1)


def t3coef(b):
    return (-(b ** 3), 3 * b * b + 3 * b ** 3, -6 * b * b - 3 * b - 3 * b ** 3, 1 + 3 * b + b ** 3 + 3 * b * b)


def fp(p):
    return f"{p:,.0f}" if p >= 1000 else f"{p:.2f}" if p >= 100 else f"{p:.4f}" if p >= 1 else f"{p:.5f}"


def money(v):
    return ("-" if v < 0 else "+") + f"${abs(v):,.2f}"


def hscore(title):
    toks = re.findall(r"[\wçğıöşü]+", title.lower())
    s = 0.0
    for i, w in enumerate(toks):
        v = POS.get(w, 0) - NEG.get(w, 0)
        if v and any(x in NOT for x in toks[max(0, i - 2):i]):
            v *= -.8
        s += v
    return tanh(s / 1.5)


class Params:
    def __init__(self):
        self.per, self.fac, self.conf, self.eexit = 8, 0.7, 3, 1
        self.risk, self.maxp, self.mkt = 0.5, 6, "Karışık"
        self.nthr, self.nstop = 0.6, 0.5
        self.newson = self.newsent = self.mtf = True
        self.univ = {"Kripto", "Nasdaq/ABD", "Emtia"}


class TF:
    """Bir zaman dilimi (1S, 2S, G) için T3 + EMA21 durum makinesi."""
    def __init__(s, p):
        s.e, s.em, s.t3 = [p] * 6, p, p
        s.bull = s.bT3 = s.bE = 0
        s.long = False

    def update(s, c, per, b, N, xe):
        x, e = c, s.e
        for i in range(6):
            e[i] = ema(e[i], x, per)
            x = e[i]
        k = t3coef(b)
        s.t3 = k[0] * e[5] + k[1] * e[4] + k[2] * e[3] + k[3] * e[2]
        s.em = ema(s.em, c, 21)
        s.bull = s.bull + 1 if (c > s.t3 and c > s.em) else 0
        s.bT3 = s.bT3 + 1 if c < s.t3 else 0
        s.bE = s.bE + 1 if c < s.em else 0
        if s.long:
            if s.bE >= xe or s.bT3 >= N:
                s.long = False
        elif s.bull >= N:
            s.long = True


class Inst:
    def __init__(s, u):
        s.sym, s.g, s.name, s.price, s.vol = u[0], u[1], u[2], u[3], u[4]
        p = u[3]
        s.open0, s.reg, s.e, s.em21 = p, 0, [p] * 6, p
        s.atr, s.bull, s.bT3, s.bE, s.k = p * s.vol * .5, 0, 0, 0, 0
        s.wait = s.nwait = False
        s.d1, s.h1, s.h2 = TF(p), TF(p), TF(p)
        s.px, s.t3, s.em, s.mk = [], [], [], []
        s.news, s.shock, s.veto, s.limit, s.pos, s.t3v = [], 0, 0, 0, None, p
        kws = {u[2].lower()}
        tk = re.sub(r"-usd$", "", u[0].lower())
        if len(tk) >= 3 and tk.isalnum():
            kws.add(tk)
        s.pat = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(k) for k in kws) + r")(?!\w)")


class Sim:
    def __init__(self, P):
        self.p = P
        self.t = 0
        self.bal = self.peak = START
        self.dd = 0.0
        self.n = self.w = self.l = 0
        self.eq = [START]
        self.feed, self.logs, self.log_total = [], [], 0
        self.I = [Inst(u) for u in UNIVERSE]
        self.by = {i.sym: i for i in self.I}
        self.live = False
        self.seen = set()
        self.last_trade = None

    # ---------------- yardımcılar
    def on(self):
        return self.p.newson

    def nscore(self, I):
        a = b = 0.0
        for it in I.news:
            age = max(0, self.t - it["ts"])
            if age > 48 * 3600:
                continue
            w = .5 ** (age / HL) * (.35 if it.get("m") else 1)
            a += w * it["s"]
            b += w
        return max(-1.0, min(1.0, a / (b + .5)))

    def ns(self, I):
        return self.nscore(I) if self.on() else 0.0

    def in_univ(self, I):
        return I.g in self.p.univ

    def open_n(self):
        return sum(1 for i in self.I if i.pos)

    def equity(self):
        return self.bal + sum((i.price - i.pos["entry"]) * i.pos["units"] for i in self.I if i.pos)

    def log(self, tag, sym, val, why, cls=""):
        self.logs.append((self.t // STEP, tag, sym, val, why, cls))
        self.log_total += 1
        if tag in ("AL", "SAT"):
            self.last_trade = sym
        del self.logs[:-400]

    def regime(self, I):
        if not self.p.mtf:
            return True, "filtre kapalı"
        if I.d1.long:
            return True, "G al → 15dk"
        return (I.h1.long and I.h2.long,
                "G sat · 1S " + ("al" if I.h1.long else "sat") + " · 2S " + ("al" if I.h2.long else "sat"))

    # ---------------- haber
    def sim_news(self, I):
        if self.live or random.random() >= .02:
            return False
        r = random.random()
        sg, pool = (1, TP) if r < .35 else (-1, TN) if r < .70 else (0, TU)
        it = {"title": random.choice(pool).replace("{c}", I.name), "ts": self.t}
        it["s"] = hscore(it["title"])
        I.news.append(it)
        del I.news[:-30]
        I.shock = sg
        self.feed.append({"sym": I.sym, "title": it["title"], "s": it["s"], "src": "sim"})
        del self.feed[:-60]
        if abs(it["s"]) >= .3:
            self.log("HABER", I.sym, f"{it['s']:+.2f}", it["title"], "up" if it["s"] > 0 else "dn")
        return True

    def take_shock(self, I):
        sg, I.shock = I.shock, 0
        if not sg:
            return 0.0
        if random.random() < .3:
            sg = -sg
        if random.random() < .5:
            I.reg = sg
        return sg * (.004 + random.random() * .008) * I.vol / .006

    def ingest_live(self, snap):
        """news_server anlık görüntüsünü haber ajanına işler."""
        if not self.live:
            for i in self.I:
                i.news = [x for x in i.news if x.get("src")]
            self.feed = [f for f in self.feed if f.get("src") != "sim"]
            self.seen = set()
        new = 0
        for it in reversed(snap["items"]):
            key = it["source"] + "|" + it["title"]
            if key in self.seen:
                continue
            self.seen.add(key)
            new += 1
            age = max(0, snap["now"] - it["ts"])
            rec = {"title": it["title"], "ts": self.t - age, "s": it["s"], "src": it["source"]}
            tl = it["title"].lower()
            tg = {self.by[s] for s in it.get("syms", []) if s in self.by} | {i for i in self.I if i.pat.search(tl)}
            macro = not tg
            if macro:
                tg = [i for i in self.I if i.g in it.get("groups", [])]
            for I in tg:
                I.news.append(dict(rec, m=macro))
                del I.news[:-60]
            first = (list(tg)[0].sym if tg and not macro else (it.get("groups") or ["GENEL"])[0])
            self.feed.append({"sym": first, "title": it["title"], "s": it["s"], "src": it["source"]})
            del self.feed[:-60]
            if age < 900 and abs(it["s"]) >= .5:
                self.log("HABER", first, f"{it['s']:+.2f}", f"{it['title']} [{it['source']}]", "up" if it["s"] > 0 else "dn")
        self.live = True
        ok = sum(1 for f in snap["feeds"] if f["ok"])
        return f"Kanal {ok}/{len(snap['feeds'])} · {len(snap['items'])} haber · yeni {new}"

    # ---------------- fiyat + gösterge
    def step_inst(self, I, warm):
        P = self.p
        mu, sw = MK[P.mkt]
        per, b = P.per, P.fac
        sh = self.take_shock(I)
        if random.random() < sw:
            I.reg = random.choice((-1, 0, 1, 1, -1))
        pv = I.price
        I.price = max(pv * .2, pv * (1 + I.reg * mu * I.vol / .006 + (random.random() - .5) * 2 * I.vol + sh))
        c = I.price
        hn = self.sim_news(I)
        I.atr = ema(I.atr, abs(c - pv) * 1.2, 14)
        x, e = c, I.e
        for i in range(6):
            e[i] = ema(e[i], x, per)
            x = e[i]
        k = t3coef(b)
        t3 = k[0] * e[5] + k[1] * e[4] + k[2] * e[3] + k[3] * e[2]
        I.em21 = ema(I.em21, c, 21)
        I.t3v = t3
        bl = c > t3 and c > I.em21
        I.bull = I.bull + 1 if bl else 0
        I.bT3 = I.bT3 + 1 if c < t3 else 0
        I.bE = I.bE + 1 if c < I.em21 else 0
        if not bl:
            I.wait = False
        I.k += 1
        N, xe = P.conf, P.eexit
        if I.k % 4 == 0:
            I.h1.update(c, per, b, N, xe)
        if I.k % 8 == 0:
            I.h2.update(c, per, b, N, xe)
        if I.k % 96 == 0:
            I.d1.update(c, per, b, N, xe)
        I.px.append(c)
        I.t3.append(t3)
        I.em.append(I.em21)
        if len(I.px) > 80:
            I.px.pop(0)
            I.t3.pop(0)
            I.em.pop(0)
            I.mk = [[i - 1, d] for i, d in I.mk if i - 1 >= 0]
        if hn:
            I.mk.append([len(I.px) - 1, 0])
        if warm:
            return
        self.trade(I, c, t3)

    def bar(self, warm=False):
        self.t += STEP
        order = self.I[:]
        random.shuffle(order)
        for I in order:
            self.step_inst(I, warm)
        if warm:
            return
        e = self.equity()
        self.eq.append(e)
        self.peak = max(self.peak, e)
        self.dd = max(self.dd, (self.peak - e) / self.peak)
        del self.eq[:-400]

    def warm(self, bars=2400, cb=None):
        for k in range(bars):
            self.bar(True)
            if cb and k % 100 == 0:
                cb(k / bars)
        N = self.p.conf
        for i in self.I:
            i.wait = i.bull >= N
            i.open0 = i.price
            i.news = []
            i.mk = []
        self.feed, self.logs, self.eq, self.log_total = [], [], [START], 0

    # ---------------- işlem
    def close(self, I, px, why):
        p = I.pos
        sl = random.random() * I.vol * .7
        f = px * (1 - sl)
        pnl = (f - p["entry"]) * p["units"] - (p["entry"] + f) * p["units"] * FEE[I.g]
        self.bal += pnl
        self.n += 1
        if pnl > 0:
            self.w += 1
        else:
            self.l += 1
        I.mk.append([len(I.px) - 1, -1])
        self.log("SAT", I.sym, money(pnl), f"{why} @ {fp(f)}", "up" if pnl > 0 else "dn")
        I.pos, I.wait, I.nwait = None, True, True

    def trade(self, I, c, t3):
        P = self.p
        N, n, xe = P.conf, self.ns(I), P.eexit
        ok, rtxt = self.regime(I)
        thr, stp = P.nthr, P.nstop
        if not I.pos and not I.bull:
            I.veto = I.limit = 0
        if n < thr:
            I.nwait = False
        p = I.pos
        if p:
            if c <= p["stop"]:
                self.close(I, c, "stop")
            elif I.bE >= xe:
                self.close(I, c, "15dk fiyat EMA21 altına indi" + (f" ({xe} mum)" if xe > 1 else ""))
            elif I.bT3 >= N:
                self.close(I, c, f"{N} mum üst üste fiyat T3 altında")
            elif not ok and not p["news"]:
                self.close(I, c, "rejim SAT: " + rtxt)
        if I.pos and self.on() and n < -stp:
            self.close(I, c, f"haber stopu (skor {n:.2f})")
        tech = ok and I.bull >= N and not I.wait
        via = self.on() and P.newsent and n >= thr and I.bull >= 1 and not I.nwait
        by_news = via and not tech
        if I.pos is None and self.in_univ(I) and (tech or via):
            if not by_news and self.on() and n < -.2:
                if not I.veto:
                    I.veto = 1
                    self.log("HABER-VETO", I.sym, "", f"AL onaylı ama haber skoru {n:.2f}", "dn")
                return
            cap = ceil(P.maxp / max(1, len(P.univ)))
            if self.open_n() >= P.maxp or sum(1 for x in self.I if x.pos and x.g == I.g) >= cap:
                if not I.limit:
                    I.limit = 1
                    self.log("LİMİT", I.sym, "", "pozisyon limiti dolu (toplam veya piyasa başına), AL bekliyor")
                return
            I.veto = I.limit = 0
            risk = P.risk / 100
            sl = random.random() * I.vol * .7
            sd = max(I.atr * 2, c * I.vol * .4)
            boost = 1.5 if (self.on() and n >= .4 and not by_news) else 1.0
            units = min(self.bal * risk * boost / sd, self.bal * LEV / c)
            f = c * (1 + sl)
            I.pos = {"entry": f, "units": units, "stop": f - sd, "news": by_news}
            I.mk.append([len(I.px) - 1, 1])
            why = (f"HABER GİRİŞİ: skor {n:.2f} · fiyat T3 ve EMA21 üstünde" if by_news else
                   f"{N} mum 15dk fiyat > T3 ve > EMA21 · {rtxt} · haber {n:.2f}" + (" ONAY x1.5" if boost > 1 else ""))
            self.log("AL", I.sym, f"${units * f:,.0f}", f"{why} @ {fp(f)} · stop {fp(I.pos['stop'])}", "up")


# ======================================================================
# Arayüzsüz mod
# ======================================================================
def headless(bars):
    P = Params()
    sim = Sim(P)
    t0 = time.time()
    sim.warm(2400)
    print(f"Isınma {time.time() - t0:.1f} sn · {len(sim.I)} enstrüman · seçili piyasalar: {', '.join(sorted(P.univ))}")
    for _ in range(bars):
        sim.bar()
    al = [l for l in sim.logs if l[1] == "AL"]
    print(f"{bars} mum sonra bakiye ${sim.equity():,.2f} ({(sim.equity() / START - 1) * 100:+.1f}%) · işlem {sim.n} · "
          f"kazanç {sim.w} · kayıp {sim.l} · maks. düşüş {sim.dd * 100:.1f}% · açık {sim.open_n()}")
    for l in sim.logs[-12:]:
        print(f"#{l[0]:<5}{l[1]:<11}{l[2]:<9}{l[3]:>12}  {l[4][:90]}")


# ======================================================================
# Tkinter arayüzü
# ======================================================================
try:
    import tkinter as tk
    from tkinter import ttk
    HAS_TK = True
except Exception:
    HAS_TK = False

BG, PANEL, PANEL2, LINE = "#04060d", "#080d1c", "#0b1226", "#1a2744"
INK, MUTE, UP, DN, ACC, BLUE, VIO = "#dbe7ff", "#7080aa", "#27f5a0", "#ff4d6d", "#ffb347", "#35d4ff", "#a98bff"
MONO = "Menlo" if sys.platform == "darwin" else "Consolas" if sys.platform.startswith("win") else "DejaVu Sans Mono"
TABS = ["Hepsi", "Kripto", "Emtia", "Endeks", "Forex", "Nasdaq/ABD", "BIST", "Açık"]


def num(var, default, lo, hi, cast=float):
    try:
        return min(hi, max(lo, cast(float(str(var.get()).replace(",", ".")))))
    except Exception:
        return default


if HAS_TK:
    class App(tk.Tk):
        def __init__(self):
            super().__init__()
            self.title("MERTTRADİNGALGOBOTH")
            self.geometry("1400x900")
            self.configure(bg=BG)
            self.P, self.sim = Params(), None
            self.running, self.sel, self.tab = False, "BTC-USD", "Hepsi"
            self.log_n, self.tk_txt, self.tk_x, self.warm_pct = 0, "", 0, 0.0
            self.snap, self.news_msg, self.cells = None, "", []
            self.frames, self.fi = [], 0
            self._vars()
            self._style()
            self._build()
            self._load_gif()
            self.after(200, self._start_warm)
            self.after(1000, self._clock)
            self.after(40, self._marquee)

        # ---------- değişkenler
        def _vars(self):
            S = tk.StringVar
            self.v_per, self.v_fac, self.v_conf = S(value="8"), S(value="0.7"), S(value="3")
            self.v_eexit, self.v_risk, self.v_maxp = S(value="1"), S(value="0.5"), S(value="6")
            self.v_nthr, self.v_nstop = S(value="0.6"), S(value="0.5")
            self.v_mkt, self.v_spd = S(value="Karışık"), S(value="Normal")
            B = tk.BooleanVar
            self.v_newson, self.v_newsent, self.v_mtf = B(value=True), B(value=True), B(value=True)
            self.v_live, self.v_follow = B(value=True), B(value=True)
            self.v_g = {g: B(value=g in self.P.univ) for g in GROUPS}
            self.v_filter = S(value="Hepsi")

        def sync(self):
            P = self.P
            P.per, P.fac = num(self.v_per, 8, 2, 50, int), num(self.v_fac, .7, .1, 1)
            P.conf, P.eexit = num(self.v_conf, 3, 1, 10, int), (3 if self.v_eexit.get() == "3" else 1)
            P.risk, P.maxp = num(self.v_risk, .5, .1, 5), num(self.v_maxp, 6, 1, 30, int)
            P.nthr, P.nstop = num(self.v_nthr, .6, .3, 1), num(self.v_nstop, .5, .3, 1)
            P.mkt = self.v_mkt.get() if self.v_mkt.get() in MK else "Karışık"
            P.newson, P.newsent, P.mtf = self.v_newson.get(), self.v_newsent.get(), self.v_mtf.get()

        def _toggle_g(self, g):
            on = [k for k, v in self.v_g.items() if v.get()]
            if len(on) > 3:
                self.v_g[g].set(False)
                self.pnote.config(text="En fazla 3 piyasa seçilebilir. Önce birini kapat.")
                return
            self.P.univ = set(on)
            self.pnote.config(text=f"Seçili: {' + '.join(GROUPS[k] for k in on) or 'hiçbiri'} · piyasa başına en fazla "
                                   f"{ceil(self.P.maxp / max(1, len(on)))} pozisyon")

        # ---------- stil + arayüz
        def _style(self):
            st = ttk.Style(self)
            st.theme_use("clam")
            st.configure("Treeview", background=PANEL, fieldbackground=PANEL, foreground=INK, rowheight=19,
                         borderwidth=0, font=(MONO, 9))
            st.configure("Treeview.Heading", background=PANEL2, foreground=MUTE, font=(MONO, 8, "bold"), borderwidth=0)
            st.map("Treeview", background=[("selected", "#12315a")])
            st.configure("TCombobox", fieldbackground="#050912", background=PANEL2, foreground=INK)
            st.configure("TSpinbox", fieldbackground="#050912", background=PANEL2, foreground=INK)

        def _panel(self, parent, title):
            f = tk.Frame(parent, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
            f.pack(fill="x", pady=(0, 8))
            tk.Label(f, text="● " + title.upper(), bg=PANEL, fg="#8fb2ff", font=(MONO, 8, "bold"),
                     anchor="w").pack(fill="x", padx=8, pady=(6, 2))
            return f

        def _build(self):
            hd = tk.Frame(self, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
            hd.pack(fill="x", padx=8, pady=(8, 4))
            tk.Label(hd, text="MT", bg=BLUE, fg=BG, font=(MONO, 12, "bold"), width=3).pack(side="left", padx=8, pady=6)
            tk.Label(hd, text="MERTTRADİNGALGOBOTH", bg=PANEL, fg=BLUE, font=(MONO, 16, "bold")).pack(side="left")
            self.chip = tk.Label(hd, text="PAPER · SİM HABER", bg=PANEL, fg=ACC, font=(MONO, 8, "bold"))
            self.chip.pack(side="left", padx=12)
            self.kp = {}
            for key, lab in [("clk", "UTC"), ("pos", "POZİSYON"), ("dd", "MAKS. DÜŞÜŞ"), ("wr", "KAZANMA"), ("l", "KAYIP"),
                             ("w", "KAZANÇ"), ("n", "İŞLEM"), ("pnl", "GETİRİ"), ("bal", "BAKİYE")]:
                f = tk.Frame(hd, bg=PANEL)
                f.pack(side="right", padx=9)
                tk.Label(f, text=lab, bg=PANEL, fg=MUTE, font=(MONO, 7)).pack(anchor="e")
                self.kp[key] = tk.Label(f, text="—", bg=PANEL, fg=INK, font=(MONO, 15 if key == "bal" else 11, "bold"))
                self.kp[key].pack(anchor="e")
            self.tkc = tk.Canvas(self, height=24, bg=PANEL2, highlightbackground=LINE, highlightthickness=1)
            self.tkc.pack(fill="x", padx=8, pady=(0, 6))
            self.tk_item = self.tkc.create_text(10, 12, text="Isınıyor…", anchor="w", fill=INK, font=(MONO, 9))
            # alt: kayıt (önce paketlenir, hep görünür)
            p = tk.Frame(self, bg=PANEL, highlightbackground=LINE, highlightthickness=1)
            p.pack(side="bottom", fill="x", padx=8, pady=(0, 8))
            tk.Label(p, text="● KARAR İZİ · İŞLEM KAYDI (en yeni üstte)", bg=PANEL, fg="#8fb2ff",
                     font=(MONO, 8, "bold"), anchor="w").pack(fill="x", padx=8, pady=(4, 0))
            self.logt = tk.Text(p, height=9, bg=PANEL, fg=INK, font=(MONO, 8), bd=0, highlightthickness=0, wrap="none")
            self.logt.pack(fill="x", padx=6, pady=4)
            for tag, col in [("up", UP), ("dn", DN), ("mute", MUTE)]:
                self.logt.tag_configure(tag, foreground=col)

            body = tk.Frame(self, bg=BG)
            body.pack(fill="both", expand=True, padx=8)
            L = tk.Frame(body, bg=BG, width=340)
            C = tk.Frame(body, bg=BG)
            R = tk.Frame(body, bg=BG, width=390)
            L.pack(side="left", fill="y")
            R.pack(side="right", fill="y")
            C.pack(side="left", fill="both", expand=True, padx=8)
            L.pack_propagate(False)
            R.pack_propagate(False)
            # sol
            self.bh = tk.Label(L, bg="#000", fg=ACC, text="blackhole.gif bulunamadı\n(aynı klasöre koy)",
                               highlightbackground="#6b3010", highlightthickness=1)
            self.bh.pack(fill="x", pady=(0, 8))
            r = tk.Frame(L, bg=BG)
            r.pack(fill="x", pady=(0, 8))
            self.go = tk.Button(r, text="BAŞLAT", bg=BLUE, fg=BG, relief="flat", font=(MONO, 9, "bold"),
                                command=self.toggle, state="disabled")
            self.go.pack(side="left", expand=True, fill="x", padx=(0, 4), ipady=4)
            tk.Button(r, text="SIFIRLA", bg=PANEL2, fg=BLUE, relief="flat", font=(MONO, 9, "bold"),
                      command=self.reset).pack(side="left", expand=True, fill="x", ipady=4)
            self.status = tk.Label(L, text="Isınıyor…", bg=BG, fg=MUTE, font=(MONO, 8), anchor="w")
            self.status.pack(fill="x")
            p = self._panel(L, "Bakiye eğrisi")
            self.eqc = tk.Canvas(p, height=70, bg=PANEL, highlightthickness=0)
            self.eqc.pack(fill="x", padx=6, pady=4)
            p = self._panel(L, "İşlem yapılacak piyasalar (en fazla 3)")
            for g, name in GROUPS.items():
                tk.Checkbutton(p, text=name, variable=self.v_g[g], command=lambda g=g: self._toggle_g(g), bg=PANEL,
                               fg=INK, selectcolor=PANEL2, activebackground=PANEL, font=(MONO, 9),
                               anchor="w").pack(fill="x", padx=8)
            self.pnote = tk.Label(p, text="", bg=PANEL, fg=MUTE, font=(MONO, 7), wraplength=300, justify="left")
            self.pnote.pack(fill="x", padx=8, pady=(0, 4))
            self.pnote.config(text="Seçili: Kripto + ABD Hisse + Nasdaq + Emtia · en fazla 3 piyasa")
            p = self._panel(L, "Parametreler")
            g = tk.Frame(p, bg=PANEL)
            g.pack(fill="x", padx=8, pady=4)
            items = [("T3 periyot", ttk.Spinbox, dict(from_=2, to=50, textvariable=self.v_per, width=6)),
                     ("T3 faktör", ttk.Spinbox, dict(from_=.1, to=1, increment=.1, textvariable=self.v_fac, width=6)),
                     ("Onay mum", ttk.Spinbox, dict(from_=1, to=10, textvariable=self.v_conf, width=6)),
                     ("Risk %", ttk.Spinbox, dict(from_=.1, to=5, increment=.1, textvariable=self.v_risk, width=6)),
                     ("Maks. pozisyon", ttk.Spinbox, dict(from_=1, to=30, textvariable=self.v_maxp, width=6)),
                     ("Haber giriş ≥", ttk.Spinbox, dict(from_=.3, to=1, increment=.05, textvariable=self.v_nthr, width=6)),
                     ("Haber stop ≤ −", ttk.Spinbox, dict(from_=.3, to=1, increment=.05, textvariable=self.v_nstop, width=6)),
                     ("Piyasa rejimi", ttk.Combobox, dict(values=list(MK), textvariable=self.v_mkt, width=8)),
                     ("Hız", ttk.Combobox, dict(values=["Normal", "Hızlı", "Çok hızlı", "Maksimum"], textvariable=self.v_spd, width=8))]
            for i, (lab, cls, kw) in enumerate(items):
                tk.Label(g, text=lab, bg=PANEL, fg=MUTE, font=(MONO, 7)).grid(row=(i // 2) * 2, column=i % 2, sticky="w", padx=4)
                cls(g, **kw).grid(row=(i // 2) * 2 + 1, column=i % 2, sticky="w", padx=4, pady=(0, 3))
            for txt, var in [("Haber ajanı açık", self.v_newson), ("Canlı haber (news_server.py)", self.v_live), ("Grafik işlemi takip etsin", self.v_follow)]:
                tk.Checkbutton(p, text=txt, variable=var, bg=PANEL, fg=INK, selectcolor=PANEL2, activebackground=PANEL,
                               font=(MONO, 8), anchor="w").pack(fill="x", padx=8)
            # orta
            p = self._panel(C, "Canlı grafik")
            self.title_l = tk.Label(p, text="", bg=PANEL, fg=INK, font=(MONO, 9, "bold"), anchor="w")
            self.title_l.pack(fill="x", padx=8)
            self.cv = tk.Canvas(p, height=250, bg=PANEL, highlightthickness=0)
            self.cv.pack(fill="x", padx=6, pady=4)
            tk.Label(p, text="Fiyat (beyaz) · T3 (turuncu) · EMA21 (mavi) · ▲ al · ▼ sat · ◆ haber · kesik: giriş/stop",
                     bg=PANEL, fg=MUTE, font=(MONO, 7), anchor="w").pack(fill="x", padx=8)
            p = self._panel(C, "Piyasa ısı haritası")
            self.hm = tk.Canvas(p, height=170, bg=PANEL, highlightthickness=0)
            self.hm.pack(fill="x", padx=6, pady=4)
            self.hm.bind("<Button-1>", self._heat_click)
            p = self._panel(C, "Enstrüman listesi")
            fr = tk.Frame(p, bg=PANEL)
            fr.pack(fill="x", padx=8)
            for t in TABS:
                tk.Button(fr, text=t, relief="flat", bg=PANEL2, fg=BLUE, font=(MONO, 7, "bold"),
                          command=lambda t=t: self._set_tab(t)).pack(side="left", padx=1)
            cols = ("sym", "g", "price", "chg", "trend", "rejim", "haber", "durum")
            self.tree = ttk.Treeview(p, columns=cols, show="headings", height=9)
            for c, t, w in zip(cols, ["Sembol", "Piyasa", "Fiyat", "Değ.", "Trend", "Rejim", "Haber", "Durum"],
                               [70, 70, 80, 55, 55, 95, 50, 45]):
                self.tree.heading(c, text=t)
                self.tree.column(c, width=w, anchor="w" if c in ("sym", "g") else "e")
            sb = ttk.Scrollbar(p, command=self.tree.yview)
            self.tree.configure(yscrollcommand=sb.set)
            sb.pack(side="right", fill="y")
            self.tree.pack(fill="both", expand=True, padx=(6, 0), pady=4)
            for tag, col in [("up", UP), ("dn", DN), ("held", ACC), ("off", "#4a5578")]:
                self.tree.tag_configure(tag, foreground=col)
            self.tree.bind("<<TreeviewSelect>>", self._tree_sel)
            # sağ
            p = self._panel(R, "Açık pozisyonlar")
            self.pt = ttk.Treeview(p, columns=("sym", "entry", "now", "pl", "src"), show="headings", height=6)
            for c, t, w in zip(("sym", "entry", "now", "pl", "src"), ["Sembol", "Giriş", "Şimdi", "K/Z", "Kaynak"],
                               [70, 75, 75, 80, 55]):
                self.pt.heading(c, text=t)
                self.pt.column(c, width=w, anchor="w" if c == "sym" else "e")
            self.pt.pack(fill="x", padx=6, pady=4)
            self.pt.tag_configure("up", foreground=UP)
            self.pt.tag_configure("dn", foreground=DN)
            p = self._panel(R, "Açık pozisyon grafikleri")
            self.mc = tk.Canvas(p, height=200, bg=PANEL, highlightthickness=0)
            self.mc.pack(fill="x", padx=6, pady=4)
            p = self._panel(R, "Global haber akışı")
            self.newsl = tk.Label(p, text="", bg=PANEL, fg=MUTE, font=(MONO, 7), anchor="w", wraplength=360, justify="left")
            self.newsl.pack(fill="x", padx=8)
            self.nlist = tk.Listbox(p, height=9, bg=PANEL, fg=INK, font=(MONO, 8), bd=0, highlightthickness=0)
            self.nlist.pack(fill="x", padx=6, pady=4)
        # ---------- gif / saat / kayan yazı
        def _load_gif(self):
            path = os.path.join(HERE, "blackhole.gif")
            if not os.path.exists(path):
                return
            for i in range(200):
                try:
                    self.frames.append(tk.PhotoImage(file=path, format=f"gif -index {i}"))
                except tk.TclError:
                    break
            if self.frames:
                self.bh.config(image=self.frames[0], text="")
                self.after(100, self._anim)

        def _anim(self):
            self.fi = (self.fi + 1) % len(self.frames)
            self.bh.config(image=self.frames[self.fi])
            self.after(100, self._anim)

        def _clock(self):
            self.kp["clk"].config(text=dt.datetime.now(dt.timezone.utc).strftime("%H:%M:%S"))
            self.after(1000, self._clock)

        def _marquee(self):
            self.tk_x -= 2
            bb = self.tkc.bbox(self.tk_item)
            if bb and self.tk_x < -(bb[2] - bb[0]):
                self.tk_x = self.tkc.winfo_width()
            self.tkc.coords(self.tk_item, self.tk_x, 12)
            self.after(40, self._marquee)

        # ---------- ısınma / çalıştırma
        def _start_warm(self):
            self.sync()
            self.sim = None
            self.go.config(state="disabled")

            def work():
                s = Sim(self.P)
                s.warm(2400, lambda f: setattr(self, "warm_pct", f))
                self.sim = s
            threading.Thread(target=work, daemon=True).start()
            self.after(300, self._warm_wait)

        def _warm_wait(self):
            if self.sim is None:
                self.status.config(text=f"Isınıyor (günlük/saatlik göstergeler)… %{self.warm_pct * 100:.0f}")
                self.after(300, self._warm_wait)
                return
            self.status.config(text="Hazır. BAŞLAT'a bas.")
            self.go.config(state="normal", text="BAŞLAT")
            self.refresh()
            self._news_thread()

        def reset(self):
            self.running = False
            self.log_n = 0
            self.logt.delete("1.0", "end")
            self.go.config(text="BAŞLAT")
            self._start_warm()

        def toggle(self):
            if not self.sim:
                return
            self.running = not self.running
            self.go.config(text="DURAKLAT" if self.running else "BAŞLAT")
            if self.running:
                self.tick()

        def tick(self):
            if not self.running:
                return
            self.sync()
            delay, steps = {"Normal": (700, 1), "Hızlı": (250, 1), "Çok hızlı": (60, 4), "Maksimum": (10, 20)}.get(
                self.v_spd.get(), (700, 1))
            for _ in range(steps):
                self.sim.bar()
            if self.snap is not None:
                snap, self.snap = self.snap, None
                self.news_msg = self.sim.ingest_live(snap)
            self.refresh()
            if self.sim.bal < START * .05:
                self.running = False
                self.go.config(text="BAŞLAT")
                self.status.config(text="Bakiye %95 eridi, bot durdu.")
                return
            self.after(delay, self.tick)

        def _news_thread(self):
            if NS is None or getattr(self, "_nt", False):
                self.news_msg = self.news_msg or "news_server.py bulunamadı: simüle haber"
                return
            self._nt = True

            def loop():
                while True:
                    if self.v_live.get():
                        try:
                            NS.STORE.refresh()
                            snap = NS.STORE.snapshot()
                            if any(f["ok"] for f in snap["feeds"]):
                                self.snap = snap
                        except Exception as e:
                            self.news_msg = f"Haber hatası: {e}"
                    time.sleep(60)
            threading.Thread(target=loop, daemon=True).start()

        # ---------- seçimler
        def _set_tab(self, t):
            self.tab = t
            self._fill_tree()
            self.refresh()

        def _tree_sel(self, _e):
            s = self.tree.selection()
            if s:
                self.sel = s[0]
                self.refresh(light=True)

        def _heat_click(self, e):
            for x0, y0, x1, y1, sym in self.cells:
                if x0 <= e.x <= x1 and y0 <= e.y <= y1:
                    self.sel = sym
                    self.refresh(light=True)
                    return

        def _visible(self):
            I = self.sim.I
            return [i for i in I if self.tab == "Hepsi" or (i.pos if self.tab == "Açık" else i.g == self.tab)]

        def _fill_tree(self):
            self.tree.delete(*self.tree.get_children())
            for i in self._visible():
                self.tree.insert("", "end", iid=i.sym, values=("",) * 8)

        # ---------- çizim
        @staticmethod
        def _poly(cv, data, lo, hi, x0, y0, w, h, color, width=1):
            rg = (hi - lo) or 1
            n = max(len(data) - 1, 1)
            pts = []
            for k, v in enumerate(data):
                pts += [x0 + k / n * w, y0 + h - 4 - (v - lo) / rg * (h - 8)]
            if len(pts) >= 4:
                cv.create_line(*pts, fill=color, width=width)

        def _draw_chart(self, I):
            cv = self.cv
            cv.delete("all")
            w, h = max(cv.winfo_width(), 300), 250
            vals = I.px + I.t3 + I.em + ([I.pos["entry"], I.pos["stop"]] if I.pos else [])
            lo, hi = min(vals), max(vals)
            rg = (hi - lo) or 1
            y = lambda v: h - 4 - (v - lo) / rg * (h - 8)
            if I.pos:
                cv.create_line(0, y(I.pos["entry"]), w, y(I.pos["entry"]), fill=BLUE, dash=(4, 3))
                cv.create_line(0, y(I.pos["stop"]), w, y(I.pos["stop"]), fill=DN, dash=(4, 3))
            self._poly(cv, I.px, lo, hi, 0, 0, w, h, INK, 1)
            self._poly(cv, I.em, lo, hi, 0, 0, w, h, BLUE, 2)
            self._poly(cv, I.t3, lo, hi, 0, 0, w, h, ACC, 2)
            n = max(len(I.px) - 1, 1)
            for i, d in I.mk:
                if 0 <= i < len(I.px):
                    x = i / n * w
                    if d == 0:
                        cv.create_text(x, 10, text="◆", fill=ACC, font=(MONO, 9))
                    else:
                        cv.create_text(x, y(I.px[i]) + (10 if d > 0 else -10), text="▲" if d > 0 else "▼",
                                       fill=UP if d > 0 else DN, font=(MONO, 9))
            tag = "POZİSYON AÇIK" if I.pos else ""
            rg_t = "G▲" if I.d1.long else f"G▼ 1S{'▲' if I.h1.long else '▼'} 2S{'▲' if I.h2.long else '▼'}"
            self.title_l.config(text=f"{I.sym} · {I.name} · {GROUPS.get(I.g, I.g)} · {rg_t} {tag}")

        def _draw_heat(self):
            cv = self.hm
            cv.delete("all")
            I = self.sim.I
            w = max(cv.winfo_width(), 300)
            cols = max(1, w // 46)
            cw, ch = w / cols, 24
            self.cells = []
            N = self.P.conf
            for k, i in enumerate(I):
                x0, y0 = (k % cols) * cw, (k // cols) * ch
                st = "#0f4d38" if i.bull >= N else "#4d1a26" if i.price < i.em21 else "#111a33"
                off = i.g not in self.P.univ
                cv.create_rectangle(x0 + 1, y0 + 1, x0 + cw - 1, y0 + ch - 1, fill=st,
                                    outline=ACC if i.pos else LINE, width=2 if i.pos else 1)
                cv.create_text(x0 + cw / 2, y0 + ch / 2, text=i.sym.replace("-USD", "")[:6],
                               fill="#4a5578" if off else INK, font=(MONO, 7))
                self.cells.append((x0, y0, x0 + cw, y0 + ch, i.sym))
            hh = int(ceil(len(I) / cols) * ch) + 4
            if int(cv.cget("height")) != hh:
                cv.config(height=hh)

        def _draw_minis(self):
            cv = self.mc
            cv.delete("all")
            held = [i for i in self.sim.I if i.pos][:6]
            w = max(cv.winfo_width(), 300)
            cw, ch = w / 2, 66
            if not held:
                cv.create_text(10, 12, anchor="w", fill=MUTE, font=(MONO, 8), text="Açık pozisyon yok.")
            for k, i in enumerate(held):
                x0, y0 = (k % 2) * cw, (k // 2) * ch
                px, t3, em = i.px[-60:], i.t3[-60:], i.em[-60:]
                p = i.pos
                vals = px + t3 + em + [p["entry"], p["stop"]]
                lo, hi = min(vals), max(vals)
                rg = (hi - lo) or 1
                yy = lambda v: y0 + 16 + (ch - 22) - (v - lo) / rg * (ch - 22)
                cv.create_rectangle(x0 + 2, y0 + 2, x0 + cw - 2, y0 + ch - 2, outline=BLUE if i.sym == self.sel else LINE)
                pl = (i.price - p["entry"]) * p["units"]
                cv.create_text(x0 + 6, y0 + 9, anchor="w", text=i.sym, fill=INK, font=(MONO, 8, "bold"))
                cv.create_text(x0 + cw - 6, y0 + 9, anchor="e", text=money(pl), fill=UP if pl >= 0 else DN, font=(MONO, 8))
                cv.create_line(x0 + 4, yy(p["entry"]), x0 + cw - 4, yy(p["entry"]), fill=BLUE, dash=(3, 3))
                cv.create_line(x0 + 4, yy(p["stop"]), x0 + cw - 4, yy(p["stop"]), fill=DN, dash=(3, 3))
                self._poly(cv, px, lo, hi, x0 + 4, y0 + 14, cw - 8, ch - 18, INK, 1)
                self._poly(cv, t3, lo, hi, x0 + 4, y0 + 14, cw - 8, ch - 18, ACC, 1)

        def _draw_eq(self):
            cv = self.eqc
            cv.delete("all")
            w = max(cv.winfo_width(), 300)
            e = self.sim.eq[-200:]
            lo, hi = min(e + [START]), max(e + [START])
            y0 = 70 - 4 - (START - lo) / ((hi - lo) or 1) * 62
            cv.create_line(0, y0, w, y0, fill=LINE, dash=(3, 3))
            self._poly(cv, e, lo, hi, 0, 0, w, 70, UP if e[-1] >= START else DN, 2)

        # ---------- ekranı yenile
        def refresh(self, light=False):
            s = self.sim
            if not s:
                return
            eq = s.equity()
            pc = (eq / START - 1) * 100
            k = self.kp
            k["bal"].config(text=f"${eq:,.2f}")
            k["pnl"].config(text=f"{pc:+.2f}%", fg=UP if pc >= 0 else DN)
            k["n"].config(text=str(s.n))
            k["w"].config(text=str(s.w), fg=UP)
            k["l"].config(text=str(s.l), fg=DN)
            k["wr"].config(text=f"{round(s.w / s.n * 100)}%" if s.n else "—")
            k["dd"].config(text=f"{s.dd * 100:.1f}%")
            k["pos"].config(text=f"{s.open_n()} / {self.P.maxp}")
            self.chip.config(text="PAPER · " + ("CANLI HABER" if s.live else "SİM HABER"),
                             fg=UP if s.live else ACC)
            if self.v_follow.get() and s.last_trade:
                self.sel = s.last_trade
                s.last_trade = None
            I = s.by.get(self.sel) or s.I[0]
            self._draw_chart(I)
            if light:
                return
            self._draw_eq()
            self._draw_heat()
            self._draw_minis()
            # tablo
            if not self.tree.get_children():
                self._fill_tree()
            N = self.P.conf
            vis = {i.sym for i in self._visible()}
            if vis != set(self.tree.get_children()):
                self._fill_tree()
            for i in self._visible():
                n = s.nscore(i)
                ch = (i.price / i.open0 - 1) * 100
                trend = "▲✓" if i.bull >= N else f"△{i.bull}/{N}" if i.bull > 0 else "▼" if i.price < i.em21 else "•"
                rg = "G▲" if i.d1.long else f"G▼ 1S{'▲' if i.h1.long else '▼'} 2S{'▲' if i.h2.long else '▼'}"
                tags = ("held",) if i.pos else ("off",) if i.g not in self.P.univ else ()
                self.tree.item(i.sym, values=(i.sym, GROUPS.get(i.g, i.g), fp(i.price), f"{ch:+.1f}%", trend, rg,
                                              f"{n:+.2f}", "L" if i.pos else "—"), tags=tags)
            # pozisyonlar
            self.pt.delete(*self.pt.get_children())
            for i in s.I:
                if i.pos:
                    pl = (i.price - i.pos["entry"]) * i.pos["units"]
                    self.pt.insert("", "end", values=(i.sym, fp(i.pos["entry"]), fp(i.price), money(pl),
                                                      "haber" if i.pos["news"] else "teknik"),
                                   tags=("up" if pl >= 0 else "dn",))
            # haber
            self.newsl.config(text=self.news_msg or ("simüle haber" if not s.live else ""))
            self.nlist.delete(0, "end")
            for f in reversed(s.feed[-9:]):
                m = "▲" if f["s"] > .15 else "▼" if f["s"] < -.15 else "•"
                self.nlist.insert("end", f"{m} {f['s']:+.2f} {f['sym']}: {f['title'][:70]}")
            # kayan yazı
            ev = [f"◆ {f['sym']} {f['s']:+.2f} {f['title'][:70]}" for f in reversed(s.feed[-8:])]
            op = [f"▲ {i.sym} AÇIK {fp(i.pos['entry'])}" for i in s.I if i.pos]
            txt = "   ·   ".join(op + ev) or "Başlat'a bas, akış burada görünür…"
            if txt != self.tk_txt:
                self.tk_txt = txt
                self.tkc.itemconfig(self.tk_item, text=txt)
            # kayıt
            k_new = max(0, min(s.log_total - self.log_n, len(s.logs)))
            new = s.logs[len(s.logs) - k_new:] if k_new else []
            for b, tag, sym, val, why, cls in new:
                self.logt.insert("1.0", f"#{b:<5}{tag:<11}{sym:<10}{val:>11}  {why}\n", cls or "mute")
            self.log_n = s.log_total
            if int(self.logt.index("end-1c").split(".")[0]) > 300:
                self.logt.delete("300.0", "end")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--headless", type=int, metavar="MUM", help="arayüzsüz çalıştır")
    a = ap.parse_args()
    if a.headless:
        headless(a.headless)
        return
    if not HAS_TK:
        print("Tkinter bulunamadı. Arayüzsüz dene: python merttradingalgoboth.py --headless 1500")
        return
    App().mainloop()


# ===== T3 MOTORU =====
import random
from math import ceil
base = sys.modules[__name__]

TFS = {"15dk": 1, "1S": 4, "2S": 8, "G": 96}


class T3TF:
    def __init__(s, p, vol, m):
        s.m = m
        s.e, s.t3, s.em, s.c = [p] * 6, p, p, p
        s.atr = p * vol * m ** .5
        s.hi = s.lo = None
        s.up = s.dn = s.state = 0
        s.fresh, s.slope = False, 0.0

    @property
    def long(s):
        return s.state == 1

    def add(s, h, l):
        s.hi = h if s.hi is None else max(s.hi, h)
        s.lo = l if s.lo is None else min(s.lo, l)

    def close_bar(s, c, per, b, N):
        tr = max(s.hi - s.lo, abs(s.hi - s.c), abs(s.lo - s.c))
        s.atr += (tr - s.atr) / 14
        s.hi = s.lo = None
        x = c
        for i in range(6):
            s.e[i] = base.ema(s.e[i], x, per)
            x = s.e[i]
        k, prev = base.t3coef(b), s.t3
        s.t3 = sum(k[j] * s.e[5 - j] for j in range(4))
        s.em = base.ema(s.em, c, 21)
        s.c = c
        s.slope = abs(s.t3 - prev) / s.atr if s.atr else 0
        s.up = s.up + 1 if c > s.t3 else 0
        s.dn = s.dn + 1 if c < s.t3 else 0
        if s.up >= N and s.state != 1:
            s.state, s.fresh = 1, True
        elif s.dn >= N and s.state != -1:
            s.state, s.fresh = -1, False


class Inst(base.Inst):
    def __init__(s, u):
        s.poz = {}
        super().__init__(u)
        s.tf = {k: T3TF(s.price, s.vol, m) for k, m in TFS.items()}
        s.h1, s.h2, s.d1 = s.tf["1S"], s.tf["2S"], s.tf["G"]

    @property
    def pos(s):  # arayüz için sembolün toplam pozisyonu
        if not s.poz:
            return None
        u = sum(p["units"] for p in s.poz.values())
        return {"units": u, "news": False,
                "entry": sum(p["entry"] * p["units"] for p in s.poz.values()) / u,
                "stop": max(p["stop"] for p in s.poz.values())}

    @pos.setter
    def pos(s, v):
        pass


class Params(base.Params):
    def __init__(self):
        super().__init__()
        self.per = 3


class Sim(base.Sim):
    def open_n(self):
        return sum(len(i.poz) for i in self.I)

    def warm(self, bars=2400, cb=None):
        super().warm(bars, cb)
        for i in self.I:
            for t in i.tf.values():
                t.fresh = False

    def step_inst(self, I, warm):
        P = self.p
        mu, sw = base.MK[P.mkt]
        sh = self.take_shock(I)
        if random.random() < sw:
            I.reg = random.choice((-1, 0, 1, 1, -1))
        pv = I.price
        c = I.price = max(pv * .2, pv * (1 + I.reg * mu * I.vol / .006 + (random.random() - .5) * 2 * I.vol + sh))
        hi = max(pv, c) * (1 + random.random() * I.vol * .5)
        lo = min(pv, c) * (1 - random.random() * I.vol * .5)
        news = self.sim_news(I)
        I.k += 1
        closed = []
        for name, t in I.tf.items():
            t.add(hi, lo)
            if I.k % t.m == 0:
                t.close_bar(c, P.per, P.fac, P.conf)
                closed.append(name)
        f = I.tf["15dk"]
        I.bull, I.em21, I.t3v = (f.up if c > f.em else 0), f.em, f.t3
        I.px.append(c)
        I.t3.append(f.t3)
        I.em.append(f.em)
        if len(I.px) > 80:
            del I.px[0], I.t3[0], I.em[0]
            I.mk = [[i - 1, d] for i, d in I.mk if i >= 1]
        if news:
            I.mk.append([len(I.px) - 1, 0])
        if not warm:
            self.trade(I, closed)

    def sell(self, I, name, why, part=None):
        p = I.poz[name]
        qty = p["units"] if part is None else min(part, p["units"])
        f = I.price * (1 - random.random() * I.vol * .7)
        pnl = (f - p["entry"]) * qty - (p["entry"] + f) * qty * base.FEE[I.g]
        self.bal += pnl
        p["pnl"] += pnl
        p["units"] -= qty
        if p["units"] <= p["units0"] * 1e-9:
            self.n += 1
            if p["pnl"] > 0:
                self.w += 1
            else:
                self.l += 1
            del I.poz[name]
        I.mk.append([len(I.px) - 1, -1])
        self.log("SAT", I.sym, base.money(pnl), f"[{name}] {why} @ {base.fp(f)}", "up" if pnl > 0 else "dn")

    def trade(self, I, closed):
        P, c, d = self.p, I.price, I.tf["G"]
        n = self.ns(I)
        for name in list(I.poz):
            p, t = I.poz[name], I.tf[name]
            why = None
            if c <= p["stop"]:
                why = "ATR stop"
            elif name in closed and t.c < t.em:
                why = "EMA21 altı kapanış"
            elif d.c < d.em:
                why = "günlük EMA21 altı kapanış"
            elif name in closed and t.state == -1:
                why = "T3 SAT"
            elif self.on() and n < -P.nstop:
                why = "haber stopu"
            if why:
                self.sell(I, name, why)
                continue
            while name in I.poz and c >= p["tp"][p["hit"]]:
                p["hit"] += 1
                part = None if p["hit"] == 3 else p["units0"] * .33
                self.sell(I, name, f"TP{p['hit']}", part)
                if p["hit"] == 3:
                    break
        for name in closed:
            t = I.tf[name]
            if not (t.fresh and t.state == 1 and name not in I.poz and self.in_univ(I)):
                continue
            if not (t.c > t.em and d.c > d.em) or (self.on() and n < -.2):
                continue  # sinyal beklemede, şartlar sağlanırsa girilir
            cap = ceil(P.maxp / max(1, len(P.univ)))
            if self.open_n() >= P.maxp or sum(len(x.poz) for x in self.I if x.g == I.g) >= cap:
                continue
            fill = c * (1 + random.random() * I.vol * .7)
            sd = t.atr * 1.5
            units = min(self.bal * P.risk / 100 / sd, self.bal * base.LEV / P.maxp / c)
            mult = 1 + min(t.slope, .5)
            I.poz[name] = {"entry": fill, "units": units, "units0": units, "stop": fill - sd, "pnl": 0.0, "hit": 0,
                           "tp": [fill + t.atr * x * mult for x in (1.5, 3.0, 4.5)]}
            t.fresh = False
            I.mk.append([len(I.px) - 1, 1])
            tps = " / ".join(base.fp(x) for x in I.poz[name]["tp"])
            self.log("AL", I.sym, f"${units * fill:,.0f}",
                     f"[{name}] T3 onaylı @ {base.fp(fill)} · stop {base.fp(fill - sd)} · TP {tps}", "up")


base.Inst, base.Sim, base.Params = Inst, Sim, Params

if base.HAS_TK:
    class App(base.App):
        def _vars(self):
            super()._vars()
            self.v_per.set("3")

    base.App = App

if __name__ == "__main__":
    base.main()
