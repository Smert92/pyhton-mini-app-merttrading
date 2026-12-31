// Scriptable widget: bulut botunun sanal cüzdanı
const URL_ = "https://raw.githubusercontent.com/Smert92/pyhton-mini-app-merttrading/main/bot_wallet.json";
const w = new ListWidget();
w.backgroundColor = new Color("#080d1c");
function text(t, size, color) {
  const x = w.addText(t);
  x.font = Font.boldSystemFont(size);
  x.textColor = new Color(color || "#dbe7ff");
}
try {
  const s = await new Request(URL_ + "?t=" + Date.now()).loadJSON();
  let equity = s.bal;
  for (const [sym, p] of Object.entries(s.pos)) {
    let now = p.now;
    try {
      const r = await new Request("https://www.okx.com/api/v5/market/ticker?instId=" + sym).loadJSON();
      now = +r.data[0].last;
    } catch (e) {}
    equity += (now - p.entry) * p.units;
  }
  const change = (equity / 1000 - 1) * 100;
  text("MertAlgo · sanal", 11, "#7080aa");
  text("$" + equity.toFixed(2), 24, change >= 0 ? "#27f5a0" : "#ff4d6d");
  text((change >= 0 ? "+" : "") + change.toFixed(2) + "%", 14, change >= 0 ? "#27f5a0" : "#ff4d6d");
  text("Açık " + Object.keys(s.pos).length + " · işlem " + s.n, 12);
  text("Bot: " + new Date(s.updated * 1000).toLocaleTimeString("tr-TR"), 10, "#7080aa");
} catch (e) {
  text("Cüzdan okunamadı", 14, "#ffb347");
}
w.refreshAfterDate = new Date(Date.now() + 5 * 60 * 1000);
Script.setWidget(w);
if (!config.runsInWidget) await w.presentSmall();
Script.complete();
