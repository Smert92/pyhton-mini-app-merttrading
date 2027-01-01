import asyncio
import json
import time
import traceback

from js import fetch
from pyodide.ffi import jsnull, to_js
from workers import Response, WorkerEntrypoint


START_BALANCE = 1000.0
MAX_POSITIONS = 8
RISK = 0.005
LEVERAGE = 5
BATCH_SIZE = 40
SCAN_UNIVERSE = 200


def stamp():
    return time.strftime("%d.%m %H:%M", time.gmtime(time.time() + 3 * 3600))


def to_python(value):
    if hasattr(value, "to_py"):
        value = value.to_py()
    return value


async def js_json(url):
    options = to_js({"headers": {"User-Agent": "merttrading-cloudflare-bot"}})
    primary_url = url.replace("https://www.okx.com/", "https://aws.okx.com/", 1)
    response = await fetch(primary_url, options)
    if not response.ok and response.status != 429:
        fallback_url = primary_url.replace("https://aws.okx.com/", "https://www.okx.com/", 1)
        if fallback_url != primary_url:
            response = await fetch(fallback_url, options)
    if not response.ok:
        detail = to_python(await response.text())
        raise RuntimeError(
            f"OKX request failed: {response.status} {str(detail)[:200]}"
        )
    return to_python(await response.json())


async def kv_get(kv, key, default):
    value = await kv.get(key)
    if value is None or value is jsnull:
        return default
    value = to_python(value)
    if value is None or value is jsnull:
        return default
    if isinstance(value, (bytes, bytearray)):
        value = bytes(value).decode("utf-8")
    if not isinstance(value, str):
        raise TypeError(
            f"KV value for {key} must be a string, got "
            f"{type(value).__module__}.{type(value).__name__}"
        )
    if not value:
        raise ValueError(f"KV value for {key} is empty")
    return json.loads(value)


async def kv_put(kv, key, value):
    await kv.put(key, json.dumps(value, ensure_ascii=False))


def ema(values, period):
    result = []
    current = values[0]
    for value in values:
        current += (value - current) * 2 / (period + 1)
        result.append(current)
    return result


def engine(rows):
    rows = [row for row in rows if len(row) > 8 and row[8] == "1"][::-1]
    if len(rows) < 40:
        return None

    closes = [float(row[4]) for row in rows]
    period = 7
    factor = 0.7
    conf = 3
    coefficient = (
        -(factor ** 3),
        3 * factor * factor + 3 * factor ** 3,
        -6 * factor * factor - 3 * factor - 3 * factor ** 3,
        1 + 3 * factor + factor ** 3 + 3 * factor * factor,
    )
    e = [closes[0] for _ in range(6)]
    state = 0
    flip = 0
    age = 99
    up = 0
    down = 0
    previous_close = closes[0]
    atr = 0.0
    t3 = closes[0]

    for row in rows:
        high = float(row[2])
        low = float(row[3])
        close = float(row[4])
        atr += (max(high - low, abs(high - previous_close), abs(low - previous_close)) - atr) / 14
        previous_close = close
        value = close
        for index in range(6):
            e[index] += (value - e[index]) * 2 / (period + 1)
            value = e[index]
        t3 = coefficient[0] * e[5] + coefficient[1] * e[4] + coefficient[2] * e[3] + coefficient[3] * e[2]
        age += 1
        up = up + 1 if close > t3 else 0
        down = down + 1 if close < t3 else 0
        if up >= conf and state != 1:
            state = 1
            flip = int(row[0])
            age = 0
        elif down >= conf and state != -1:
            state = -1
            flip = int(row[0])

    ema21 = ema(closes, 21)[-1]
    return {
        "c": closes[-1],
        "t3": t3,
        "ema": ema21,
        "atr": atr,
        "state": state,
        "flip": flip,
        "age": age,
    }


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        path = str(request.url).split("?", 1)[0].split("//", 1)[-1].split("/", 1)
        route = "/" + path[1] if len(path) > 1 else "/"

        if route.startswith("/health"):
            return Response(json.dumps({"ok": True}, ensure_ascii=False), {
                "headers": {"content-type": "application/json"},
            })

        wallet = await kv_get(self.env.BOT_KV, "bot_wallet", {
            "bal": START_BALANCE,
            "pos": {},
            "last": {},
            "n": 0,
            "w": 0,
            "history": [],
        })
        control = await kv_get(self.env.BOT_KV, "bot_control", {})
        wallet["paused"] = bool(control.get("paused"))
        return Response(json.dumps(wallet, ensure_ascii=False), {
            "headers": {
                "content-type": "application/json",
                "access-control-allow-origin": "*",
                "cache-control": "no-store",
            },
        })

    async def scheduled(self, controller, env=None, ctx=None):
        print("CLOUD_CRON_START", str(controller.cron))
        try:
            await self._run_scheduled(self.env)
        except Exception:
            print("CLOUD_CRON_EXCEPTION")
            traceback.print_exc()
            raise

    async def _run_scheduled(self, env):
        wallet = await kv_get(env.BOT_KV, "bot_wallet", {
            "bal": START_BALANCE,
            "pos": {},
            "last": {},
            "n": 0,
            "w": 0,
            "history": [],
        })
        print("CLOUD_CRON_WALLET_LOADED")
        control = await kv_get(env.BOT_KV, "bot_control", {})

        if int(control.get("reset", 0)) > int(wallet.get("reset_id", 0)):
            wallet = {
                "bal": START_BALANCE,
                "pos": {},
                "last": {},
                "n": 0,
                "w": 0,
                "history": [],
                "reset_id": int(control["reset"]),
            }

        wallet["paused"] = bool(control.get("paused"))
        cursor = int(await kv_get(env.BOT_KV, "scan_cursor", 0))
        print("CLOUD_CRON_CONTROL_LOADED")

        ticker_data = await js_json("https://www.okx.com/api/v5/market/tickers?instType=SPOT")
        print("CLOUD_CRON_TICKERS_FETCHED")
        ticks = {}
        if ticker_data.get("code") == "0":
            for item in ticker_data["data"]:
                symbol = item["instId"]
                if symbol.endswith("-USDT") and float(item.get("last") or 0) > 0:
                    ticks[symbol] = item

        candidates = sorted(
            ticks,
            key=lambda symbol: -float(ticks[symbol].get("volCcy24h") or 0),
        )[:SCAN_UNIVERSE]

        for symbol in list(wallet["pos"]):
            position = wallet["pos"][symbol]
            if symbol not in ticks:
                continue
            price = float(ticks[symbol]["last"])
            if price <= position["stop"]:
                pnl = (price - position["entry"]) * position["units"]
                wallet["bal"] += pnl
                position["pnl"] += pnl
                del wallet["pos"][symbol]
                wallet["history"] = (wallet["history"] + [
                    f"{stamp()} SAT {symbol} stop @{price} {pnl:+.2f}"
                ])[-60:]

        if not wallet["paused"] and len(wallet["pos"]) < MAX_POSITIONS and candidates:
            start = cursor % len(candidates)
            batch = (candidates + candidates)[start:start + BATCH_SIZE]
            await kv_put(env.BOT_KV, "scan_cursor", (start + BATCH_SIZE) % len(candidates))
            examined = 0

            for symbol in batch:
                if len(wallet["pos"]) >= MAX_POSITIONS:
                    break
                if symbol in wallet["pos"]:
                    continue
                examined += 1
                try:
                    await asyncio.sleep(0.1)
                    candle_data = await js_json(
                        "https://www.okx.com/api/v5/market/candles"
                        "?instId=" + symbol + "&bar=15m&limit=200"
                    )
                    if candle_data.get("code") != "0":
                        continue
                    analysis = engine(candle_data["data"])
                    if not analysis:
                        continue
                    price = float(ticks[symbol]["last"])
                    if not (analysis["state"] == 1 and analysis["c"] > analysis["ema"] and price > analysis["t3"]):
                        continue

                    stop_distance = price * 0.015
                    units = min(
                        wallet["bal"] * RISK / stop_distance,
                        wallet["bal"] * LEVERAGE / MAX_POSITIONS / price,
                    )
                    if units <= 0:
                        continue
                    wallet["pos"][symbol] = {
                        "entry": price,
                        "units": units,
                        "units0": units,
                        "stop": price - stop_distance,
                        "hit": 0,
                        "pnl": 0.0,
                        "scan": "",
                        "tp": [price * 1.015, price * 1.03, price * 1.045],
                    }
                    wallet["history"] = (wallet["history"] + [
                        f"{stamp()} AL {symbol} {price}"
                    ])[-60:]
                except Exception as error:
                    print("Tarama hatası", symbol, str(error))

            wallet["info"] = {
                "buyuk": examined,
                "sinyal": examined,
                "formul": 0,
                "alinan": len(wallet["pos"]),
            }

        wallet["updated"] = int(time.time())
        wallet["equity"] = round(
            wallet["bal"] + sum(
                (float(ticks[symbol]["last"]) - position["entry"]) * position["units"]
                for symbol, position in wallet["pos"].items()
                if symbol in ticks
            ),
            2,
        )
        await kv_put(env.BOT_KV, "bot_wallet", wallet)
        print("CLOUD_CRON_WALLET_SAVED")
