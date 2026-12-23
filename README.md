# MERTTRADİNGALGOBOTH

Tillson T3 (8, 0.7), EMA21, çoklu zaman dilimi (`G / 1S / 2S`) ve haber skoru destekli kâğıt üstü alım-satım simülatörü (**gerçek emir yok, yatırım tavsiyesi değildir**).

## Canlı Uygulama (PWA)
Tarayıcıdan açın veya cihazınıza uygulama olarak kurun:

**https://smert92.github.io/pyhton-mini-app-merttrading/**

### Kurulum
- **Android (Chrome / Edge):** Bağlantıyı açın, üst çubuktaki **Uygulamayı Kur** butonuna veya tarayıcı menüsündeki **Ana ekrana ekle / Uygulamayı yükle** seçeneğine dokunun.
- **iPhone / iPad (Safari):** Bağlantıyı Safari'de açın, **Paylaş (↑) → Ana Ekrana Ekle** adımlarını izleyin.
- **Windows / macOS / Linux (Chrome / Edge):** Adres çubuğundaki yükle simgesine veya üst çubuktaki **Uygulamayı Kur** butonuna tıklayın.

Ayarlar tarayıcıda (`localStorage`) saklanır ve `sw.js` sayesinde çevrimdışı açılışta son arayüz ile son `news.json` verisi kullanılır.

## Yerel Python Kullanımı
```bash
# Masaüstü arayüzlü (Tkinter) simülatör
python3 merttradingalgoboth.py

# Arayüzsüz hızlı test (ör. 1500 mum)
python3 merttradingalgoboth.py --headless 1500

# İsteğe bağlı yerel canlı haber sunucusu (http://127.0.0.1:8765/news)
python3 news_server.py
```

## Dosyalar
- `index.html`, `manifest.webmanifest`, `sw.js`, `icon-*.png` — Kurulabilir PWA arayüzü
- `merttradingalgoboth.py` — Tkinter arayüzlü / `--headless` Python karşılığı
- `news_server.py` — Yerel canlı RSS haber & skorlama sunucusu
- `fetch_news.py` & `.github/workflows/news.yml` — Her 2 saatte bir `news.json` güncelleyen GitHub Actions akışı