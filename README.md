# MERTTRADİNGALGOBOTH

Tillson T3 (7, 0.7), EMA21 ve çoklu zaman dilimi (`G / 2S / 1S → 15dk`) onaylı kâğıt üstü alım-satım simülatörü (**gerçek emir yok, yatırım tavsiyesi değildir**). OKX bağlantısında canlı verilerle yalnızca ekranda seçilen ürün, uygulama içindeki $1.000 sanal cüzdan üzerinden simüle edilir.

## Canlı Uygulama (PWA)
Tarayıcıdan açın veya cihazınıza uygulama olarak kurun:

**https://smert92.github.io/pyhton-mini-app-merttrading/**

### Kurulum
- **Android (Chrome / Edge):** Bağlantıyı açın, üst çubuktaki **Uygulamayı Kur** butonuna veya tarayıcı menüsündeki **Ana ekrana ekle / Uygulamayı yükle** seçeneğine dokunun.
- **iPhone / iPad (Safari):** Bağlantıyı Safari'de açın, **Paylaş (↑) → Ana Ekrana Ekle** adımlarını izleyin.
- **Windows / macOS / Linux (Chrome / Edge):** Adres çubuğundaki yükle simgesine veya üst çubuktaki **Uygulamayı Kur** butonuna tıklayın.

Ayarlar tarayıcıda (`localStorage`) saklanır ve `sw.js` sayesinde çevrimdışı açılışta son arayüz ile son `news.json` verisi kullanılır.

## Strateji
- **T3 Girdileri:** Periyot `7`, faktör `0.7`, onay `3` mum.
- **Tek işlem zaman dilimi:** Pozisyonlar yalnızca **15 dk** zaman diliminde açılır (1S, 2S ve G'de ayrı pozisyon açılmaz).
- **Önce büyük zaman dilimi kontrolü:** **G**, **2S** ve **1S** üçü birden T3 AL konumunda ve kendi EMA21 üstündeyken, 15 dk'da da 3 mum T3 AL onayı + EMA21 üstü oluşursa pozisyon açılır.
- **Çıkış ve hedefler:** `ATR×1.5` stop, 15 dk veya günlük EMA21 altı kapanış, 15 dk T3 SAT ya da haber stopu. Kademeli kâr alma hedefleri `ATR×1.5 / ×3.0 / ×4.5` (`%33 / %33 / kalan %34`).
- **OKX sanal işlem:** Bot başlatıldığında seçili Spot, Swap veya Vadeli ürün için OKX'in kapanmış mumları kullanılır. Sinyal için yeni 15 dk mum kapanışı beklenir; bakiye ve pozisyonlar uygulama içinde kalır, OKX hesabına emir gönderilmez.

## Yerel Python Kullanımı
```bash
# Masaüstü arayüzlü (Tkinter) simülatör
python3 merttradingalgoboth.py

# Arayüzsüz hızlı test (ör. 1500 mum)
python3 merttradingalgoboth.py --headless 1500

# İsteğe bağlı yerel canlı haber sunucusu (http://127.0.0.1:8765/news)
python3 news_server.py
```

## Kapsam
- **Çevrimdışı simülasyon listesi (250 enstrüman):** Kripto (42), ABD Hisse / Nasdaq (74), Emtia (30), Forex (30), BIST (48), Global Endeks (26)
- **OKX canlı liste ve sanal işlem:** API bağlantısında OKX'in Spot, Sürekli Swap ve Vadeli ticker'ları dinamik yüklenir. Canlı fiyatlar 10 saniyede yenilenir; seçilen ürünün grafiği ve dört zaman dilimi mumları yüklenir. Başlatıldığında yalnızca seçili üründe mevcut strateji koşullarıyla sanal pozisyon açılır/kapatılır; gerçek emir gönderilmez. Nasdaq hisseleri ve emtialar yalnızca OKX API'sinde ürün olarak sunuluyorsa listede görünür.
- **Anlık canlı haber:** PWA açıkken 10 büyük küresel kaynaktan doğrudan (`rss2json`) anlık çekim + GitHub Actions üzerinden planlanan (`news.yml`, fiili aralık GitHub kısıtlamasına bağlı olarak ~4–7 saat) **36 kaynaklı** `news.json` arşivi + yerel `news_server.py` desteği (30 sn yenileme).

## Dosyalar
- `index.html`, `manifest.webmanifest`, `sw.js`, `icon-*.png` — Kurulabilir PWA arayüzü (arama kutulu, tıklanabilir haber bağlantılı)
- `merttradingalgoboth.py` — Tkinter arayüzlü / `--headless` Python karşılığı (250 enstrüman)
- `news_server.py` — Yerel canlı RSS haber & skorlama sunucusu (36 kaynak)
- `fetch_news.py` & `.github/workflows/news.yml` — `news.json` güncelleyen GitHub Actions akışı