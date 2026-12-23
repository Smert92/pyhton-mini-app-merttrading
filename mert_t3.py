#!/usr/bin/env python3
"""T3 motoru eklentisi. merttradingalgoboth.py ile aynı klasöre koy, bunu çalıştır:
   python mert_t3.py            |  python mert_t3.py --headless 1500
Kurallar (15dk, 1S, 2S, G ayrı ayrı pozisyon açar):
  AL   : T3(3, 0.7) üstünde üst üste 3 kapanış + kendi EMA21 üstü + günlük kapanış > günlük EMA21
  STOP : kendi EMA21 veya günlük EMA21 altı kapanış, ya da ATR x1.5
  SAT  : 3 kapanış T3 altında
  Hedef: ATR x1.5 / x3 / x4.5 -> %33 / %33 / kalan %34
"""
import random
from math import ceil
import merttradingalgoboth as base

TFS = {"15dk": 1, "1S": 4, "2S": 8, "G": 96}


class TF:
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
        s.tf = {k: TF(s.price, s.vol, m) for k, m in TFS.items()}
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
