"""GitHub Actions bu dosyayı çalıştırır: haber kanallarını çekip news.json üretir."""
import json
import time

import news_server as NS

NS.STORE.refresh()
snap = NS.STORE.snapshot()
snap["now"] = time.time()
snap["generated"] = True
snap["items"] = snap["items"][:600]
with open("news.json", "w", encoding="utf-8") as f:
    json.dump(snap, f, ensure_ascii=False, separators=(",", ":"))
ok = sum(1 for x in snap["feeds"] if x["ok"])
print(f"{ok}/{len(snap['feeds'])} kanal çalıştı, {len(snap['items'])} haber yazıldı")
