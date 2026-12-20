"""
24/7 Macro + On-Chain Telegram Tracker
No fixed price targets. Sends crisp alerts for:
- War / geopolitical news (bearish for crypto)
- Macro: DXY up, US10Y yields up, Crude Oil spike (bearish)
- Fed/Macro news: GDELT se Fed/FOMC/CPI breaking news + bade financial press
  (Bloomberg/Reuters/WSJ/CoinDesk) ki crypto coverage par alerts;
  foreign-language titles auto-translate hokar English me aate hain (free, no key)
- Event calendar: FOMC + CPI dates hardcoded — 1 din pehle aur us din advance alert
- Whales: $1M+ transfers on ETH (Etherscan, free key) and BTC (blockchain.info, no key);
  optional Whale Alert API ($10M+) if key provided
- Spot: unusual volume spikes on BTC/ETH/SOL
- Futures (100% free, no keys):
  - Liquidations: Binance first (biggest volume), auto-fallback to OKX if geo-blocked
  - Funding extremes: Binance first, Hyperliquid fallback (crowded longs/shorts)
  - Liquidity: order-book bid/ask imbalance + Open Interest changes via Hyperliquid
  - L/S ratio extremes (OKX) - contrarian signal
  - Taker buy/sell pressure (OKX) - aggressive flow
  - OI + price divergence - trend strength
  - Perp premium extremes (Hyperliquid) - overheated/discount
  - Funding flips (Hyperliquid) - sentiment shift
  - Book walls radar (Hyperliquid) - scalping S/R
  - Volatility breakout 2x ATR (OKX candles) - expansion alerts
- Whale radar (v8.3): $1M+ ETH/BTC transfers (Etherscan free key / blockchain.info).
  BTC me net outflow count hota hai (change wapas sender ko = count nahi), exchange
  wallets heuristic se tag hote hain, ek block ke batch moves summary me jate hain.
  Instant alert SIRF strong directional flow ($50M+) par, seedhi action line ke saath:
  exchange se bahar = STRONG BUY, exchange ke andar = DUMP ALERT. Baaki saare flows
  (chhote, neutral, routine batch) Pulse digest me ek line ke hisaab me aate hain.
- L1/L2 Pump Radar: OKX 1H candles par SOL/AVAX/NEAR/SUI/APT/SEI/INJ/ATOM/ARB/OP/DOT/POL
  ka volume anomaly scan — 3x+ volume + shant price = "Volume Building" (pump se pehle
  wala early warning); 3x+ volume + price up = "Pump Alert". Har alert me RSI (15m/1H)
  + spot-vs-perp fakeout check (futures OI surge = high-leverage trap, OI flat = real
  spot buying). Plus: BTC dump me hold karne wale alts = relative strength alerts;
  HL perps par deeply negative funding + solid OI wale alts = short-squeeze setups.
  (Note: koi indicator pump ki 100% guarantee nahi deta — volume-leads-price hi asal edge hai.)
- Market Pulse: 0-100 bullish/bearish gauge (BTC 50% + ETH 30% + SOL 20%) from taker flow,
  L/S ratio (contrarian), funding (contrarian), 24h momentum, OI change.
  Report me verdict + main driver + flip watch + Fear&Greed/BTC.D context.
  Auto Telegram reports: extreme zone entry (>=75 / <=25), 15+ point swing in 2h,
  plus digest every PULSE_DIGEST_HOURS (default 6, 0 = off). Data: OKX + Hyperliquid.
- Big Move alerts (v8.5): BTC/ETH/SOL 1 ghante me 2%+ (ya BTC $1000 / ETH $100 /
  SOL $1.50) bhaaga to EK alert — direction + driver (short squeeze / liquidation
  cascade / taker buying / whale flow) + taker, L/S, funding, OI, 1h liquidation
  context. Prediction nahi — move shuru hote hi 10 minute ke andar pakda jata hai.
- Noise control (v8.5): book imbalance, taker pressure, walls, L/S, funding flip,
  premium, OI divergence, vol breakout turant NAHI bajte — 6h Pulse digest me ek
  line me aate hain. Instant sirf: big move, $50M+ whale, liquidation cascade,
  macro/war/FRED, Pulse extreme/swing. Ghante me max 6 instant alerts + restart
  par warm-up poll (pehle poll me kuch nahi bhejta).
- Sentiment & positioning: Fear & Greed extremes (contrarian), BTC dominance trend
  (alt pressure vs alt-friendly), Deribit BTC/ETH options put/call OI ratio + max pain.
- Macro intelligence v2: FRED official data (CPI, Core CPI, PPI, unemployment, payrolls —
  free key, no card) — naya print aate hi auto-detect aur ek line me crypto verdict
  (Bullish 🟢 / Bearish 🔴 / Neutral ⚪); DeFiLlama stablecoin supply flows (liquidity
  in/out); Polymarket ke agle-FOMC rate odds + bade shifts par alert.
  - NOTE: Binance/Bybit geo-block US IPs (regulatory). No proxy jugaad - evading it
    violates their ToS and risks IP bans. Code tries Binance directly, accepts the
    block, falls back to OKX/Hyperliquid gracefully. Non-US server par Binance
    data automatically flow hoga.

Env vars required:
  TELEGRAM_BOT_TOKEN - from BotFather
  TELEGRAM_CHAT_ID   - your chat id (get via @userinfobot)
Optional:
  WHALE_ALERT_API_KEY - free tier from whale-alert.io
  ETHERSCAN_API_KEY   - free key from etherscan.io (no card needed), enables ETH whale scan
  POLL_INTERVAL_SEC   - default 600 (10 min)
  PULSE_DIGEST_HOURS  - Market Pulse digest interval in hours, default 6 (0 = off)

Whale scan notes (free-tier honest design):
  - ETH: latest block scanned every poll via Etherscan (small blocks, cheap).
    Sampled coverage - ETH makes a block every ~12s, so this catches whales
    landing in the sampled blocks, not every single transfer.
  - BTC: latest block scanned every ~3 hours via blockchain.info rawblock
    (blocks are ~8MB, so less frequent to respect free bandwidth limits).
  - Full real-time coverage of every transfer needs a paid API - this is the
    best free-tier setup.
"""

import os
import time
import json
import threading
import requests
from datetime import datetime, timezone, timedelta, date
from http.server import BaseHTTPRequestHandler, HTTPServer

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
WHALE_KEY = os.getenv("WHALE_ALERT_API_KEY", "")
ETHERSCAN_KEY = os.getenv("ETHERSCAN_API_KEY", "")
POLL_INTERVAL = int(os.getenv("POLL_INTERVAL_SEC", "600"))

WHALE_USD_THRESHOLD = 1_000_000  # $1M+ transfers count as whale moves
WHALE_STRONG_USD = 50_000_000    # v8.3: instant whale alert SIRF $50M+ directional flow par;
                                 # chhote/neutral flows Pulse digest ke hisaab me jate hain

# ============ Whale exchange-flow radar (curated known wallets) ============
# Verified 2026-10-19 via BaseScan/Arkham labels. Curated list - sirf Binance
# (sabse bada exchange); exchanges hot wallets rotate karte hain, stale ho sakta hai.
# Inflow = whale exchange bhej raha (possible sell pressure); outflow = nikal raha (holding signal).
KNOWN_EXCHANGE_WALLETS = {
    "0xf977814e90da44bfa03b6295a0616a897441acec": "Binance",
    "0x28c6c06298d514db089934071355e5743bf21d60c": "Binance",
}
WHALE_EXCHANGE_FLOW_USD = 5_000_000  # (legacy v6 threshold — v8.3 se instant ke liye WHALE_STRONG_USD lagta hai)

# --- Futures data: 100% free, no API keys ---
# Exchange priority: Binance first (biggest volume), automatic fallback to
# OKX (liquidations) + Hyperliquid (funding/book/OI) if geo-blocked.
# NOTE: Binance/Bybit geo-block US IPs (regulatory). No proxy/VPN jugaad -
# evading that violates their ToS and risks IP bans. The code tries Binance
# directly and accepts the block, falling back gracefully. If the bot ever
# runs from a non-restricted region, Binance data flows automatically.
BINANCE_FAPI = "https://fapi.binance.com"
HL_API = "https://api.hyperliquid.xyz"
OKX_API = "https://www.okx.com"
FUT_SYMBOLS = [("BTC", "BTC-USDT", "BTC-USDT-SWAP"),
               ("ETH", "ETH-USDT", "ETH-USDT-SWAP"),
               ("SOL", "SOL-USDT", "SOL-USDT-SWAP")]
LIQ_MEGA_USD = 1_000_000    # single liquidation alert threshold
LIQ_CASCADE_USD = 2_000_000  # per-poll cascade alert threshold

_binance_blocked = None  # cached per process: True once geo-block confirmed


def binance_get(path, params=None):
    """Binance public API, no key. Returns None on geo-block/error (no evasion)."""
    global _binance_blocked
    if _binance_blocked:
        return None
    try:
        r = requests.get(BINANCE_FAPI + path, params=params or {}, timeout=12)
        j = r.json()
        if isinstance(j, dict) and "restricted location" in j.get("msg", ""):
            _binance_blocked = True
            print("[BINANCE] geo-blocked from this server, using OKX/Hyperliquid")
            return None
        return j
    except Exception as e:
        print(f"[BINANCE ERROR {path}] {e}")
        return None

STATE_FILE = "/tmp/tracker_state.json"

COINS = ["bitcoin", "ethereum", "solana"]

def send_telegram(text):
    if not BOT_TOKEN or not CHAT_ID:
        print("[WARN] Telegram not configured, skipping send")
        print(text)
        return False
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    try:
        r = requests.post(url, json={"chat_id": CHAT_ID, "text": text, "parse_mode": "Markdown"}, timeout=15)
        print(f"[TG] sent: {r.status_code}")
        return r.ok
    except Exception as e:
        print(f"[TG ERROR] {e}")
        return False

def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except:
        return {"last_alerts": {}, "prev_macro": {}}

def save_state(s):
    try:
        with open(STATE_FILE, "w") as f:
            json.dump(s, f)
    except Exception as e:
        print(f"[STATE ERROR] {e}")

def can_alert(state, key, cooldown_sec=3600):
    last = state["last_alerts"].get(key, 0)
    now = time.time()
    if now - last > cooldown_sec:
        state["last_alerts"][key] = now
        return True
    return False

DIGEST_DROP = ("Book Imbalance", "Taker Pressure")  # v8.6: flicker signals, har poll ulta
DIGEST_MAX = 6

def buffer_digest(state, items):
    """v8.6 noise cut: digest me sirf kaam ke signals, max 6.
    - Book Imbalance / Taker Pressure bilkul drop (screenshot 20 Dec: ek hi
      digest me buy wall aur sell wall dono, khud se takrate hue).
    - Ek signal type + coin ki sirf sabse taaza line (numbers badalne par
      nayi line nahi banti).
    - 6 se zyada ho to purani girti hai, taaza rehti hai."""
    import re as _re
    pend = state.get("pending_digest", [])
    if isinstance(pend, list):  # purana format -> dict me badlo
        pend = {}
    for a in items:
        first = a.split("\n")[0].replace("*", "").strip()[:120]
        if not first or any(d in first for d in DIGEST_DROP):
            continue
        key = _re.sub(r"[0-9][0-9.,x%+/\-]*", "", first)
        key = _re.sub(r"\s+", " ", key).strip().lower()
        pend[key] = first
    while len(pend) > DIGEST_MAX:
        # L/S extreme sabse kaam ka hai — pehle baaki purane girao
        victim = next((k for k, v in pend.items() if "L/S Ratio" not in v), next(iter(pend)))
        pend.pop(victim)
    state["pending_digest"] = pend

def seen_twice(state, key, sig):
    """v8.5: signal tabhi pakka jab wahi signal pichhle poll me bhi dikha ho.
    Order-book jaise flicker karne wale signals ka ek-poll ka jhatka ignore
    hota hai — spoof wall alert nahi banta."""
    now = time.time()
    prev = state.get(key)
    state[key] = {"sig": sig, "ts": now}
    return bool(prev and prev.get("sig") == sig and now - prev.get("ts", 0) <= 1500)

def get_coingecko():
    try:
        url = "https://api.coingecko.com/api/v3/simple/price"
        params = {"ids": ",".join(COINS), "vs_currencies": "usd", "include_24hr_change": "true", "include_24hr_vol": "true"}
        r = requests.get(url, params=params, timeout=15)
        return r.json()
    except Exception as e:
        print(f"[CG ERROR] {e}")
        return {}

def get_yahoo(symbol):
    # Free Yahoo chart API, no key
    try:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
        params = {"interval": "1d", "range": "5d"}
        r = requests.get(url, params=params, headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
        j = r.json()
        closes = j["chart"]["result"][0]["indicators"]["quote"][0]["close"]
        closes = [c for c in closes if c]
        if len(closes) >= 2:
            prev, last = closes[-2], closes[-1]
            chg = (last - prev) / prev * 100
            return {"price": last, "chg_24h": chg}
    except Exception as e:
        print(f"[YAHOO {symbol} ERROR] {e}")
    return {}

def check_macro(state):
    alerts = []
    dxy = get_yahoo("DX-Y.NYB")   # Dollar index
    tnx = get_yahoo("%5ETNX")       # US 10Y yield
    crude = get_yahoo("CL=F")       # WTI crude

    prev = state.get("prev_macro", {})

    # DXY up = bearish for crypto
    if dxy and dxy["chg_24h"] > 0.5:
        if can_alert(state, "macro_dxy_up", 7200):
            alerts.append(f"⚠️ *Macro Bearish:* DXY +{dxy['chg_24h']:.2f}% (dollar strong, crypto par pressure)")

    # Yields up = bearish
    if tnx and tnx["chg_24h"] > 2.0:
        if can_alert(state, "macro_yield_up", 7200):
            alerts.append(f"⚠️ *Macro Bearish:* US10Y Yield +{tnx['chg_24h']:.2f}% (yields up, risk-off)")

    # Crude spike + war context = bearish
    if crude and crude["chg_24h"] > 3.0:
        if can_alert(state, "macro_crude_spike", 7200):
            alerts.append(f"🛢️ *Crude Spike:* Oil +{crude['chg_24h']:.2f}% — geopolitical tension possible, crypto ke liye bearish")

    state["prev_macro"] = {"dxy": dxy, "tnx": tnx, "crude": crude}
    return alerts

def check_war_news(state):
    # GDELT free API for conflict news, last 1 hour
    alerts = []
    try:
        q = 'war OR "missile strike" OR "military escalation" OR "geopolitical escalation"'
        url = "https://api.gdeltproject.org/api/v2/doc/doc"
        params = {"query": q, "mode": "ArtList", "maxrecords": 5, "format": "json", "timespan": "1h"}
        r = requests.get(url, params=params, timeout=20)
        j = r.json()
        articles = j.get("articles", [])
        if articles and can_alert(state, "war_news", 10800):
            top = articles[0]
            title = top.get("title", "War-related news")[:120]
            title = auto_translate(title)
            alerts.append(f"🌍 *Geopolitical Alert:* {title}\nCrypto ke liye risk-off, caution rakho.")
    except Exception as e:
        print(f"[GDELT ERROR] {e}")
    return alerts


# ============ Auto-translate: foreign-language news -> English ============
# GDELT global hai - Chinese/Japanese/Korean/Russian/Arabic titles aa sakte hain.
# Free Google endpoint (koi key/dependency nahi). Sirf non-Latin text translate hota hai.
def needs_translation(text):
    if not text:
        return False
    non_latin = sum(1 for ch in text if (
        '\u4e00' <= ch <= '\u9fff' or   # CJK (Chinese)
        '\u3040' <= ch <= '\u30ff' or   # Hiragana/Katakana (Japanese)
        '\uac00' <= ch <= '\ud7af' or   # Korean
        '\u0400' <= ch <= '\u04ff' or   # Cyrillic (Russian etc)
        '\u0600' <= ch <= '\u06ff' or   # Arabic
        '\u0e00' <= ch <= '\u0e7f'))    # Thai
    letters = sum(1 for ch in text if ch.isalpha())
    return letters > 0 and non_latin / letters > 0.3


def translate_to_english(text):
    try:
        r = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={"client": "gtx", "sl": "auto", "tl": "en", "dt": "t", "q": text},
            timeout=15)
        out = "".join(seg[0] for seg in r.json()[0] if seg and seg[0])
        return out.strip() or text
    except Exception as e:
        print(f"[TRANSLATE ERROR] {e}")
        return text  # fail ho to original bhej do, alert rukega nahi


def auto_translate(title):
    if needs_translation(title):
        return translate_to_english(title) + " 🌐"
    return title


def check_macro_news(state):
    """GDELT free API: Fed/macro breaking news + bade financial press ki crypto coverage. No key.
    NOTE: GDELT allows ~1 req / 5 sec — isliye har query se pehle 6s sleep."""
    alerts = []
    queries = [
        # (key, query, cooldown_sec, prefix)
        ("fed",
         '("Federal Reserve" OR FOMC OR Powell OR "rate decision" OR "rate cut" OR "rate hike") AND (market OR stocks OR crypto OR bitcoin) sourcelang:english',
         21600, "🏦 *Fed/Macro News:*"),
        ("press",
         '(bitcoin OR crypto) AND (ETF OR regulation OR "central bank" OR "Wall Street") sourcelang:english',
         43200, "📰 *Crypto Press:*"),
    ]
    # v8.7: Indian stock-market khabrein (Sensex/Nifty/FII/RBI, Punjabi/Hindi
    # headlines) group me aa rahi thi — title filter se roko. Fed wali khabar
    # me Fed/FOMC/Powell/rate ka zikr lazmi, press wali me bitcoin/crypto.
    junk = ("sensex", "nifty", "fii", "fiis", "rbi", "dalal street",
            "share bazaar", "stock market outlook", "indian market",
            "india market", "rupee")
    must = {"fed": ("federal reserve", "fomc", "powell", "rate cut",
                    "rate hike", "rate decision", "fed "),
            "press": ("bitcoin", "crypto", "btc", "ethereum")}
    for key, q, cd, prefix in queries:
        try:
            time.sleep(6)  # GDELT rate limit respect
            url = "https://api.gdeltproject.org/api/v2/doc/doc"
            params = {"query": q, "mode": "ArtList", "maxrecords": 10, "format": "json", "timespan": "6h"}
            r = requests.get(url, params=params, timeout=20)
            articles = r.json().get("articles", [])
            picked = None
            for a in articles:
                t = a.get("title", "")
                tl = t.lower()
                if not t or any(j in tl for j in junk):
                    continue
                if sum(1 for c in t if ord(c) > 127) > len(t) * 0.2:
                    continue  # non-English (Punjabi/Hindi script) headline
                if not any(m in tl for m in must[key]):
                    continue
                picked = a
                break
            if picked and can_alert(state, f"macronews_{key}", cd):
                title = auto_translate(picked.get("title", "Macro news")[:130])
                src = picked.get("source", "")
                alerts.append(f"{prefix} {title}\n_{src}_ — crypto par asar pad sakta hai.")
        except Exception as e:
            print(f"[GDELT MACRO ERROR {key}] {e}")
    return alerts


# ============ Macro event calendar (FOMC + CPI) ============
# Dates verified: Fed official FOMC calendar + BLS CPI schedule.
# FOMC decision 2pm ET (2nd day); CPI 8:30am ET. List saal me ek baar update karo.
MACRO_EVENTS = [
    (2026, 10, 28, "FOMC rate decision", "~11:30 PM IST"),
    (2026, 11, 10, "US CPI data", "~7:00 PM IST"),
    (2026, 12, 9, "FOMC rate decision + dot plot", "~12:30 AM IST (10 Dec)"),
    (2026, 12, 10, "US CPI data", "~7:00 PM IST"),
    (2027, 1, 13, "US CPI data", "~7:00 PM IST"),
]


def check_event_calendar(state):
    """Aane wale Fed/CPI events ke advance alerts (1 din pehle + us din). Koi API nahi."""
    alerts = []
    try:
        ist_now = datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)
        today = ist_now.date()
        for y, m, d, name, t in MACRO_EVENTS:
            delta = (date(y, m, d) - today).days
            tag = f"{y}{m:02d}{d:02d}"
            if delta == 1 and can_alert(state, f"evt_pre_{tag}", 86400):
                alerts.append(f"⏰ *Kal: {name}* ({t}) — bada volatility event, leverage sambhal ke.")
            elif delta == 0 and can_alert(state, f"evt_day_{tag}", 43200):
                alerts.append(f"📅 *Aaj: {name}* ({t}) — market me tez move aa sakta hai, caution.")
    except Exception as e:
        print(f"[CALENDAR ERROR] {e}")
    return alerts


def check_whales(state):
    alerts = []
    if not WHALE_KEY:
        return alerts
    try:
        url = "https://api.whale-alert.io/v1/transactions"
        params = {"api_key": WHALE_KEY, "min_value": 10000000}  # $10M+
        r = requests.get(url, params=params, timeout=20)
        j = r.json()
        for tx in j.get("transactions", [])[:3]:
            txid = tx.get("id", "")
            key = f"whale_{txid}"
            if txid and can_alert(state, key, 86400):
                amt = tx.get("amount_usd", 0)
                sym = tx.get("symbol", "?").upper()
                frm = tx.get("from", {}).get("owner_type", "unknown")
                to = tx.get("to", {}).get("owner_type", "unknown")
                alerts.append(f"🐋 *Whale Move:* ${amt:,.0f} {sym} | {frm} → {to}")
    except Exception as e:
        print(f"[WHALE ERROR] {e}")
    return alerts

def whale_digest_add(state, direction, usd):
    """v8.3: chhote/neutral whale flows ka hisaab — instant alert NAHI.
    Pulse digest me ek line me aata hai (exchange se bahar / andar / wallet-to-wallet)."""
    d = state.setdefault("whale_digest", {"in": 0.0, "out": 0.0, "neutral": 0.0, "n": 0})
    if direction not in ("in", "out", "neutral"):
        direction = "neutral"
    d[direction] = d.get(direction, 0.0) + usd
    d["n"] = d.get("n", 0) + 1


def check_eth_whales(state, eth_price):
    """Scan latest ETH block for $1M+ transfers. Etherscan free key, no card.
    v8.3: instant alert SIRF $50M+ verified-exchange flow par (action line ke saath);
    baaki saare flows Pulse digest ke hisaab me jate hain — koi shor nahi."""
    alerts = []
    if not ETHERSCAN_KEY or not eth_price:
        return alerts
    try:
        url = "https://api.etherscan.io/api"
        params = {"module": "proxy", "action": "eth_getBlockByNumber",
                  "tag": "latest", "boolean": "true", "apikey": ETHERSCAN_KEY}
        r = requests.get(url, params=params, timeout=30)
        block = r.json().get("result")
        if not isinstance(block, dict):
            return alerts  # e.g. Etherscan error string like "Invalid API Key"
        bnum = block.get("number", "")
        if not bnum or state.get("eth_last_block") == bnum:
            return alerts  # already scanned this block
        state["eth_last_block"] = bnum
        for tx in block.get("transactions", []):
            try:
                val_eth = int(tx.get("value", "0x0"), 16) / 1e18
            except (ValueError, TypeError):
                continue
            usd = val_eth * eth_price
            if usd >= WHALE_USD_THRESHOLD:
                h = tx.get("hash", "")
                if h and can_alert(state, f"ethw_{h}", 86400):
                    frm_full = (tx.get("from") or "").lower()
                    to_full = (tx.get("to") or "").lower()
                    if to_full in KNOWN_EXCHANGE_WALLETS:
                        direction, exch = "in", KNOWN_EXCHANGE_WALLETS[to_full]
                    elif frm_full in KNOWN_EXCHANGE_WALLETS:
                        direction, exch = "out", KNOWN_EXCHANGE_WALLETS[frm_full]
                    else:
                        direction, exch = "neutral", ""
                    if direction != "neutral" and usd >= WHALE_STRONG_USD and len(alerts) < 2:
                        frm = (tx.get("from") or "?")[:12]
                        to = (tx.get("to") or "contract")[:12]
                        if direction == "in":
                            alerts.append(
                                f"🐋 *ETH Whale:* {val_eth:,.0f} ETH (${usd:,.0f})\n"
                                f"🏦 {exch} ke ANDAR aaya — bechne ke liye\n`{frm}...` → `{to}...`\n"
                                f"⚠️ *Signal: DUMP ALERT* (Bechne ke liye exchange par aaya)\n"
                                f"[🔍 tx details](https://etherscan.io/tx/{h})")
                        else:
                            alerts.append(
                                f"🐋 *ETH Whale:* {val_eth:,.0f} ETH (${usd:,.0f})\n"
                                f"🏦 {exch} se BAHAR gaya — hold karne ke liye\n`{frm}...` → `{to}...`\n"
                                f"🔥 *Signal: STRONG BUY* (Bada maal exchange se bahar gaya)\n"
                                f"[🔍 tx details](https://etherscan.io/tx/{h})")
                    else:
                        whale_digest_add(state, direction, usd)
    except Exception as e:
        print(f"[ETH WHALE ERROR] {e}")
    return alerts


def btc_addr_is_exchange(state, addr):
    """v8.3 heuristic: bohat zyada transactions/volume wala BTC address kisi
    individual whale ka nahi ho sakta — exchange/service wallet hai.
    blockchain.info se check, result state me cache. Fail = False (retry next time)."""
    if not addr:
        return False
    cache = state.setdefault("btc_addr_tags", {})
    if addr in cache:
        return cache[addr]
    try:
        r = requests.get(f"https://blockchain.info/address/{addr}?format=json&limit=0", timeout=15)
        j = r.json()
        n_tx = j.get("n_tx", 0) or 0
        recv_btc = (j.get("total_received", 0) or 0) / 1e8
        tag = bool(n_tx >= 1000 or recv_btc >= 5000)
    except Exception as e:
        print(f"[BTC ADDR TAG ERROR] {e}")
        return False  # cache mat karo — agle scan me phir try hoga
    if len(cache) > 500:
        cache.clear()
    cache[addr] = tag
    return tag


def check_btc_whales(state, btc_price):
    """Scan latest BTC block for $1M+ NET outflows. blockchain.info, no key needed.
    v8.3: (1) sirf bahar gaya paisa count hota hai — change wapas sender ko = exclude;
    (2) exchange wallets heuristic se tag; (3) ek hi sender ke 3+ moves ek block me =
    routine batch, koi instant alert nahi; (4) instant alert SIRF $50M+ directional
    flow par, seedhi action line ke saath. Baaki sab Pulse digest ke hisaab me."""
    alerts = []
    if not btc_price:
        return alerts
    try:
        tip = requests.get("https://blockchain.info/latestblock", timeout=15).json()
        h = tip.get("hash", "")
        if not h or state.get("btc_last_block") == h:
            return alerts  # already scanned this block
        block = None
        for _ in range(2):  # retry once on transient failure
            r = requests.get(f"https://blockchain.info/rawblock/{h}?format=json", timeout=60)
            j = r.json()
            if isinstance(j, dict) and "tx" in j:
                block = j
                break
            time.sleep(5)
        if not block:
            print("[BTC WHALE] rawblock fetch failed, will retry next run")
            return alerts
        state["btc_last_block"] = h  # mark scanned only after successful fetch
        # Paso 1: saare bade tx parse karo — net outflow (change exclude) ke saath
        moves = []  # (usd, net_btc, sender, top_receiver, txid)
        sender_count = {}
        for tx in block.get("tx", []):
            in_addrs = set()
            in_by_addr = {}
            for i in tx.get("inputs", []):
                po = i.get("prev_out") or {}
                a, v = po.get("addr", ""), po.get("value", 0) or 0
                if a:
                    in_addrs.add(a)
                    in_by_addr[a] = in_by_addr.get(a, 0) + v
            if not in_addrs:
                continue  # coinbase tx (miner reward) — whale move nahi
            net_sat, top_addr, top_val = 0, "", 0
            for o in tx.get("out", []):
                a, v = o.get("addr", ""), o.get("value", 0) or 0
                if a and a not in in_addrs:  # apne hi address par wapas = change, count nahi
                    net_sat += v
                    if v > top_val:
                        top_addr, top_val = a, v
            usd = net_sat / 1e8 * btc_price
            if usd < WHALE_USD_THRESHOLD:
                continue
            th = tx.get("hash", "")
            if not th or not can_alert(state, f"btcw_{th}", 86400):
                continue
            sender = max(in_by_addr, key=in_by_addr.get)
            moves.append((usd, net_sat / 1e8, sender, top_addr, th))
            sender_count[sender] = sender_count.get(sender, 0) + 1
        # Paso 2: har move ka verdict — exchange tag lookups per-scan max 8 (rate limit safety)
        lookups = [0]

        def is_exch(addr):
            if not addr:
                return False
            cache = state.setdefault("btc_addr_tags", {})
            if addr in cache:
                return cache[addr]
            if lookups[0] >= 8:
                return False
            lookups[0] += 1
            return btc_addr_is_exchange(state, addr)

        for usd, net_btc, sender, recv, th in sorted(moves, reverse=True):
            s_ex = is_exch(sender)
            r_ex = is_exch(recv) if recv else False
            if s_ex and not r_ex:
                direction = "out"   # exchange se bahar
            elif r_ex and not s_ex:
                direction = "in"    # exchange ke andar
            else:
                direction = "neutral"
            batch = sender_count.get(sender, 0) >= 3  # ek hi sender, kai moves = routine batch
            strong = direction != "neutral" and not batch and usd >= WHALE_STRONG_USD
            if not strong:
                whale_digest_add(state, direction, usd)  # shor nahi — sirf hisaab
                continue
            if len(alerts) >= 2:  # ek scan me max 2 instant whale alerts
                whale_digest_add(state, direction, usd)
                continue
            link = f"[🔍 tx details](https://blockchain.info/tx/{th})"
            if direction == "out":
                alerts.append(
                    f"🐋 *BTC Whale:* {net_btc:,.1f} BTC (${usd:,.0f})\n"
                    f"🏦 Exchange se BAHAR gaya — hold karne ke liye\n`{sender[:14]}...` → `{recv[:14]}...`\n"
                    f"🔥 *Signal: STRONG BUY* (Bada maal exchange se bahar gaya)\n{link}")
            else:
                alerts.append(
                    f"🐋 *BTC Whale:* {net_btc:,.1f} BTC (${usd:,.0f})\n"
                    f"🏦 Exchange ke ANDAR aaya — bechne ke liye\n`{sender[:14]}...` → `{recv[:14]}...`\n"
                    f"⚠️ *Signal: DUMP ALERT* (Bechne ke liye exchange par aaya)\n{link}")
    except Exception as e:
        print(f"[BTC WHALE ERROR] {e}")
    return alerts


def check_volume_spike(state, data):
    alerts = []
    for coin in COINS:
        info = data.get(coin, {})
        chg = info.get("usd_24h_change", 0)
        # Large 24h move without fixed target: flag unusual momentum
        if abs(chg) > 8:
            # v8.5: key me chg tha — har poll naya key, cooldown bekaar tha.
            key = f"vol_{coin}_{'up' if chg > 0 else 'down'}"
            if can_alert(state, key, 7200):
                direction = "up" if chg > 0 else "down"
                alerts.append(f"📊 *{coin.upper()} Momentum:* {chg:+.1f}% in 24h — bada move, whales/exchange flow check karo.")
    return alerts


def hl_post(payload):
    try:
        r = requests.post(HL_API + "/info", json=payload, timeout=20)
        return r.json()
    except Exception as e:
        print(f"[HL ERROR] {e}")
        return None


def get_hl_ctx():
    """Hyperliquid perps: {coin: {funding (per hour), oi_usd, mid}} for BTC/ETH/SOL."""
    d = hl_post({"type": "metaAndAssetCtxs"})
    if not d or not isinstance(d, list) or len(d) < 2:
        return {}
    meta, ctxs = d[0], d[1]
    out = {}
    for m, c in zip(meta.get("universe", []), ctxs):
        name = m.get("name")
        if name in ("BTC", "ETH", "SOL"):
            try:
                mid = float(c.get("midPx") or 0)
                oi_usd = float(c.get("openInterest") or 0) * mid
                out[name] = {"funding": float(c.get("funding") or 0),
                             "oi_usd": oi_usd, "mid": mid}
            except (ValueError, TypeError):
                continue
    return out


def get_okx_ctval(uly, state):
    """Contract value for OKX SWAP (cached in state)."""
    key = f"ctval_{uly}"
    if state.get(key):
        return state[key]
    try:
        r = requests.get(OKX_API + "/api/v5/public/instruments",
                         params={"instType": "SWAP", "uly": uly}, timeout=15).json()
        data = r.get("data", [])
        if data:
            v = float(data[0].get("ctVal", 0))
            if v:
                state[key] = v
                return v
    except Exception as e:
        print(f"[OKX CTVAL ERROR {uly}] {e}")
    return 0


def fetch_liquidations(coin, uly, mid, state):
    """Unified liquidation feed: (ts_ms, usd, posSide, venue, uid).
    Tries Binance first (biggest volume); falls back to OKX if geo-blocked."""
    sym = coin + "USDT"
    bj = binance_get("/fapi/v1/allForceOrders", {"symbol": sym, "limit": 100})
    if isinstance(bj, list):
        out = []
        for o in bj:
            try:
                usd = float(o.get("origQty") or 0) * float(o.get("price") or 0)
                ts = int(o.get("time") or 0)
            except (ValueError, TypeError):
                continue
            if ts and usd > 0:
                # Binance force-order side SELL = long liquidated, BUY = short liquidated
                pos = "long" if o.get("side") == "SELL" else "short"
                out.append((ts, usd, pos, "Binance", f"bn_{o.get('orderId')}"))
        if out:
            return out
    # OKX fallback (public API, no key, not geo-blocked)
    ctval = get_okx_ctval(uly, state)
    if not ctval or not mid:
        return []
    try:
        r = requests.get(OKX_API + "/api/v5/public/liquidation-orders",
                         params={"instType": "SWAP", "uly": uly, "state": "filled"},
                         timeout=20).json()
    except Exception as e:
        print(f"[OKX LIQ ERROR {uly}] {e}")
        return []
    out = []
    for row in r.get("data", []):
        for d in row.get("details", []):
            try:
                ts = int(d.get("ts") or 0)
                usd = float(d.get("sz") or 0) * ctval * mid
            except (ValueError, TypeError):
                continue
            if ts and usd > 0:
                out.append((ts, usd, d.get("posSide") or "unknown", "OKX",
                            f"ok_{ts}_{d.get('sz')}"))
    return out


def check_liquidations(state, hl_ctx):
    """Liquidation cascades + mega liquidations. Binance first, OKX fallback."""
    alerts = []
    now_ms = int(time.time() * 1000)
    for coin, uly, instId in FUT_SYMBOLS:
        mid = (hl_ctx.get(coin) or {}).get("mid", 0)
        items = fetch_liquidations(coin, uly, mid, state)
        last_key = f"liq_last_{coin}"
        last_ts = state.get(last_key, 0)
        if not last_ts:
            state[last_key] = now_ms  # first run: baseline, skip backlog
            continue
        new = [(ts, usd, pos, venue, uid) for (ts, usd, pos, venue, uid) in items
               if ts > last_ts]
        if new:
            state[last_key] = max(ts for ts, _, _, _, _ in new)
        long_usd = short_usd = 0.0
        venue = new[0][3] if new else ""
        for ts, usd, pos, venue, uid in new:
            if pos == "long":
                long_usd += usd
            else:
                short_usd += usd
            if usd >= LIQ_MEGA_USD and can_alert(state, f"liqm_{uid}", 86400):
                side_txt = "LONG rekt 🔻" if pos == "long" else "SHORT rekt 🔺"
                alerts.append(f"💥 *Mega Liquidation ({coin}):* ${usd:,.0f} {side_txt} on {venue}")
        total = long_usd + short_usd
        if total >= LIQ_CASCADE_USD and can_alert(
                state, f"liqc_{coin}_{now_ms // 3600000}", 3600):
            alerts.append(
                f"🔥 *Liquidation Cascade ({coin}):* ${total:,.0f} liquidated on {venue} "
                f"(last ~10 min) — Longs ${long_usd:,.0f} / Shorts ${short_usd:,.0f}")
    return alerts


def fetch_funding_hourly(coin, hl_ctx):
    """Hourly funding rate (decimal) + venue. Binance first, Hyperliquid fallback."""
    bj = binance_get("/fapi/v1/premiumIndex", {"symbol": coin + "USDT"})
    if isinstance(bj, dict) and bj.get("lastFundingRate") is not None:
        try:
            return float(bj["lastFundingRate"]) / 8.0, "Binance"  # 8h -> hourly
        except (ValueError, TypeError):
            pass
    c = hl_ctx.get(coin) or {}
    if c.get("funding") is not None:
        return c["funding"], "Hyperliquid"
    return None, ""


def check_funding(state, hl_ctx):
    """Funding extremes: crowded longs = contrarian bearish, crowded shorts = bullish."""
    alerts = []
    for coin, _, _ in FUT_SYMBOLS:
        fr, venue = fetch_funding_hourly(coin, hl_ctx)
        if fr is None:
            continue
        if abs(fr) >= 0.0001:  # >= 0.01%/h ≈ 87% APR, genuinely extreme
            bucket = "pos" if fr > 0 else "neg"
            if can_alert(state, f"fund_{coin}_{bucket}", 21600):
                apr = fr * 24 * 365 * 100
                crowd = ("longs crowded (contrarian bearish 📉)"
                         if fr > 0 else "shorts crowded (contrarian bullish 📈)")
                alerts.append(f"💰 *Funding Extreme ({coin}):* {fr*100:+.4f}%/h "
                              f"(~{apr:+.0f}% APR) on {venue} — {crowd}")
    return alerts


def check_liquidity_hl(state, hl_ctx):
    """Hyperliquid: order-book bid/ask imbalance + Open Interest changes."""
    alerts = []
    for coin, _, _ in FUT_SYMBOLS:
        c = hl_ctx.get(coin)
        if not c:
            continue
        book = hl_post({"type": "l2Book", "coin": coin})
        if isinstance(book, dict) and "levels" in book:
            try:
                bids, asks = book["levels"][0], book["levels"][1]
                bv = sum(float(l["px"]) * float(l["sz"]) for l in bids[:20])
                av = sum(float(l["px"]) * float(l["sz"]) for l in asks[:20])
            except (ValueError, TypeError, KeyError):
                bv = av = 0
            if bv + av > 0:
                imb = (bv - av) / (bv + av)
                if abs(imb) > 0.3 and can_alert(
                        state, f"book_{coin}_{'bid' if imb > 0 else 'ask'}", 7200):
                    side = "BID-heavy 🟢 (buy wall)" if imb > 0 else "ASK-heavy 🔴 (sell wall)"
                    alerts.append(f"📚 *Book Imbalance ({coin}):* {side} — "
                                  f"bids {bv/(bv+av):.0%} vs asks {av/(bv+av):.0%}")
        oi = c["oi_usd"]
        prev = state.get(f"oi_{coin}", 0)
        if prev and oi:
            chg = (oi - prev) / prev
            if abs(chg) > 0.08 and can_alert(state, f"oichg_{coin}", 14400):
                if chg > 0:
                    alerts.append(f"📈 *Open Interest ({coin}):* UP {chg:.0%} → "
                                  f"${oi/1e9:.2f}B (leverage building)")
                else:
                    alerts.append(f"📉 *Open Interest ({coin}):* DOWN {abs(chg):.0%} → "
                                  f"${oi/1e9:.2f}B (deleverage)")
        if oi:
            state[f"oi_{coin}"] = oi
    return alerts


# ================= Futures pack v2: 7 advanced features (all free, no keys) =================

def check_ls_ratio(state):
    """OKX long/short account ratio extremes - contrarian signal."""
    alerts = []
    for coin, _, _ in FUT_SYMBOLS:
        try:
            r = requests.get(OKX_API + "/api/v5/rubik/stat/contracts/long-short-account-ratio",
                             params={"ccy": coin}, timeout=15).json()
        except Exception as e:
            print(f"[OKX LSR ERROR {coin}] {e}")
            continue
        data = r.get("data", [])
        if not data:
            continue
        try:
            ratio = float(data[0][1])
        except (ValueError, TypeError, IndexError):
            continue
        if ratio >= 2.5 and can_alert(state, f"lsr_{coin}_hi", 21600):
            alerts.append(f"⚖️ *L/S Ratio Extreme ({coin}):* {ratio:.2f} — bheed long me ghusi hai (contrarian bearish 📉)")
        elif ratio <= 0.7 and can_alert(state, f"lsr_{coin}_lo", 21600):
            alerts.append(f"⚖️ *L/S Ratio Extreme ({coin}):* {ratio:.2f} — bheed short me ghusi hai (contrarian bullish 📈)")
    return alerts


def check_binance_top_traders(state):
    """v8.7 (user request 20 Dec): Binance top traders kya kar rahe hain.
    Top-trader position ratio (bade accounts ka paisa kis taraf) vs global
    account ratio (aam bheed). Dono ulta ho to wahi asli signal hai.
    NOTE: Binance kuch regions se block hai (451/restricted) — wahan ye
    chup-chaap kuch nahi bhejega, OKX L/S pehle se hai hi."""
    alerts = []
    for coin, _, _ in FUT_SYMBOLS:
        sym = coin + "USDT"
        try:
            top = requests.get("https://fapi.binance.com/futures/data/topLongShortPositionRatio",
                               params={"symbol": sym, "period": "1h", "limit": 1}, timeout=15).json()
            glob = requests.get("https://fapi.binance.com/futures/data/globalLongShortAccountRatio",
                                params={"symbol": sym, "period": "1h", "limit": 1}, timeout=15).json()
            top_r = float(top[0]["longShortRatio"])
            glob_r = float(glob[0]["longShortRatio"])
        except Exception as e:
            print(f"[BINANCE TOP ERROR {coin}] {e}")
            continue
        if top_r >= 1.3 and glob_r <= 0.9 and can_alert(state, f"bintop_{coin}_bull", 21600):
            alerts.append(f"🐋 *Binance Top Traders ({coin}):* bade trader long {top_r:.2f} vs bheed {glob_r:.2f} — smart money long, bheed short (bullish 📈)")
        elif top_r <= 0.75 and glob_r >= 1.2 and can_alert(state, f"bintop_{coin}_bear", 21600):
            alerts.append(f"🐋 *Binance Top Traders ({coin}):* bade trader short {top_r:.2f} vs bheed {glob_r:.2f} — smart money short, bheed long (bearish 📉)")
        elif top_r >= 2.0 and can_alert(state, f"bintop_{coin}_hi", 21600):
            alerts.append(f"🐋 *Binance Top Traders ({coin}):* top trader bahut zyada long {top_r:.2f} (bheed {glob_r:.2f})")
        elif top_r <= 0.5 and can_alert(state, f"bintop_{coin}_lo", 21600):
            alerts.append(f"🐋 *Binance Top Traders ({coin}):* top trader bahut zyada short {top_r:.2f} (bheed {glob_r:.2f})")
    return alerts


def check_taker_pressure(state):
    """OKX taker buy/sell volume - kaun aggressive hai.
    NOTE: columns [ts, buyVol, sellVol] - direction empirically verified."""
    alerts = []
    for coin, _, _ in FUT_SYMBOLS:
        try:
            r = requests.get(OKX_API + "/api/v5/rubik/stat/taker-volume",
                             params={"ccy": coin, "instType": "CONTRACTS"}, timeout=15).json()
        except Exception as e:
            print(f"[OKX TAKER ERROR {coin}] {e}")
            continue
        data = r.get("data", [])
        if len(data) < 6:
            continue
        buy = sell = 0.0
        for row in data[:6]:  # last ~30 min
            try:
                buy += float(row[1])
                sell += float(row[2])
            except (ValueError, TypeError, IndexError):
                continue
        if sell <= 0:
            continue
        ratio = buy / sell
        if ratio >= 1.5 and can_alert(state, f"taker_{coin}_buy", 14400):
            alerts.append(f"🟢 *Taker Pressure ({coin}):* buyers aggressive — buy/sell {ratio:.2f}x (30 min)")
        elif ratio <= 0.67 and can_alert(state, f"taker_{coin}_sell", 14400):
            alerts.append(f"🔴 *Taker Pressure ({coin}):* sellers aggressive — buy/sell {ratio:.2f}x (30 min)")
    return alerts


def get_funding_hist(coin, hours=3):
    """Hyperliquid hourly funding+premium history."""
    d = hl_post({"type": "fundingHistory", "coin": coin,
                 "startTime": int((time.time() - hours * 3600) * 1000),
                 "endTime": int(time.time() * 1000)})
    return d if isinstance(d, list) else []


def check_premium(state):
    """Perp premium extremes vs spot (Hyperliquid)."""
    alerts = []
    for coin, _, _ in FUT_SYMBOLS:
        hist = get_funding_hist(coin, 2)
        if not hist:
            continue
        try:
            prem = float(hist[-1].get("premium", 0))
        except (ValueError, TypeError):
            continue
        if abs(prem) >= 0.001:  # 0.1%
            bucket = "pos" if prem > 0 else "neg"
            if can_alert(state, f"prem_{coin}_{bucket}", 21600):
                txt = "perp overheated vs spot 🔥" if prem > 0 else "perp discount — panic selling? 😨"
                alerts.append(f"💹 *Premium Extreme ({coin}):* {prem*100:+.3f}% — {txt}")
    return alerts


def check_funding_flip(state):
    """Funding sign flips - sentiment shift ka sabse pehla ishara."""
    alerts = []
    for coin, _, _ in FUT_SYMBOLS:
        hist = get_funding_hist(coin, 3)
        if len(hist) < 2:
            continue
        try:
            prev = float(hist[-2].get("fundingRate", 0))
            cur = float(hist[-1].get("fundingRate", 0))
        except (ValueError, TypeError):
            continue
        if prev == 0 or cur == 0:
            continue
        if (prev > 0) != (cur > 0) and abs(cur) >= 0.00002:
            if can_alert(state, f"fflip_{coin}", 21600):
                direction = "bearish → bullish 📈" if cur < 0 else "bullish → bearish 📉"
                alerts.append(f"🔄 *Funding Flip ({coin}):* {prev*100:+.5f}% → {cur*100:+.5f}%/h — sentiment shift ({direction})")
    return alerts


def check_book_walls(state, hl_ctx):
    """Badi single-level bid/ask walls (mid ke 2% andar) - scalping S/R."""
    alerts = []
    for coin, _, _ in FUT_SYMBOLS:
        mid = (hl_ctx.get(coin) or {}).get("mid", 0)
        if not mid:
            continue
        book = hl_post({"type": "l2Book", "coin": coin})
        if not isinstance(book, dict) or "levels" not in book:
            continue
        try:
            bids, asks = book["levels"][0], book["levels"][1]
        except (IndexError, TypeError):
            continue
        for is_bid, levels, name in ((True, bids, "BID"), (False, asks, "ASK")):
            best_px, best_usd = 0, 0
            for l in levels:
                try:
                    px, sz = float(l["px"]), float(l["sz"])
                except (ValueError, TypeError, KeyError):
                    continue
                dist = (mid - px) / mid if is_bid else (px - mid) / mid
                if 0 <= dist <= 0.02:
                    usd = px * sz
                    if usd > best_usd:
                        best_px, best_usd = px, usd
            # v8.5: key me price tha — har poll naya key, cooldown kabhi lagta hi
            # nahi tha. Ab key sirf coin+side; $10M+ aur do poll lagatar tabhi alert.
            wall_bucket = int(best_px / (mid * 0.005)) if mid else 0
            if best_usd >= 10_000_000 and seen_twice(state, f"wall_seen_{coin}_{name}", wall_bucket) and can_alert(
                    state, f"wall_{coin}_{name}", 14400):
                side = "support 🟢" if is_bid else "resistance 🔴"
                alerts.append(f"🧱 *Book Wall ({coin}):* ${best_usd/1e6:.1f}M {name} wall "
                              f"@ ${best_px:,.2f} ({side})")
    return alerts


def check_oi_divergence(state, hl_ctx):
    """Price vs Open Interest divergence - trend me kitna dum hai."""
    alerts = []
    now = time.time()
    for coin, _, _ in FUT_SYMBOLS:
        c = hl_ctx.get(coin)
        if not c or not c["mid"]:
            continue
        key = f"oidiv_hist_{coin}"
        hist = state.get(key, [])
        hist.append([now, c["mid"], c["oi_usd"]])
        hist = [h for h in hist if now - h[0] <= 7200][-13:]
        state[key] = hist
        if len(hist) < 7:
            continue
        old, new = hist[0], hist[-1]
        if not old[1] or not old[2]:
            continue
        px_chg = (new[1] - old[1]) / old[1]
        oi_chg = (new[2] - old[2]) / old[2]
        if px_chg > 0.02 and oi_chg < -0.03:
            if can_alert(state, f"oidiv_{coin}_bear", 21600):
                alerts.append(f"⚠️ *OI Divergence ({coin}):* price +{px_chg:.1%}, OI {oi_chg:.1%} — rally me dum nahi, short-covering lag raha hai")
        elif px_chg < -0.02 and oi_chg > 0.03:
            if can_alert(state, f"oidiv_{coin}_bull", 21600):
                alerts.append(f"⚠️ *OI Divergence ({coin}):* price {px_chg:.1%}, OI +{oi_chg:.1%} — fresh shorts ban rahe, aur girawat possible")
    return alerts


def check_vol_breakout(state):
    """15m candle range > 2x ATR(14) - volatility expansion (OKX candles)."""
    alerts = []
    for coin, _, instId in FUT_SYMBOLS:
        try:
            r = requests.get(OKX_API + "/api/v5/market/candles",
                             params={"instId": instId, "bar": "15m", "limit": "20"},
                             timeout=15).json()
        except Exception as e:
            print(f"[OKX CANDLES ERROR {instId}] {e}")
            continue
        candles = r.get("data", [])
        done = [c for c in reversed(candles) if len(c) > 8 and c[8] == "1"]
        if len(done) < 15:
            continue
        trs = []
        for i in range(1, len(done)):
            try:
                h, l, pc = float(done[i][2]), float(done[i][3]), float(done[i-1][4])
            except (ValueError, TypeError, IndexError):
                continue
            trs.append(max(h - l, abs(h - pc), abs(l - pc)))
        if len(trs) < 14:
            continue
        atr = sum(trs[-14:]) / 14
        try:
            last = done[-1]
            rng = float(last[2]) - float(last[3])
            o, cl = float(last[1]), float(last[4])
        except (ValueError, TypeError, IndexError):
            continue
        if atr > 0 and rng > 2.0 * atr:
            if can_alert(state, f"volbrk_{coin}", 7200):
                chg = (cl - o) / o * 100 if o else 0
                # v8.1: direction context — taker pressure + book imbalance isi message me
                tr = get_taker_ratio_now(coin)
                imb = get_book_imb_now(coin)
                bits = [f"⚡ *Volatility Breakout ({coin}):* 15m range {rng/atr:.1f}x ATR ({chg:+.1f}%)"]
                if tr is not None:
                    tside = "buyers 🟢" if tr >= 1.2 else "sellers 🔴" if tr <= 0.83 else "mixed ⚪"
                    bits.append(f"taker {tr:.2f}x {tside}")
                if imb is not None:
                    bside = "BID-heavy 🟢" if imb > 0.1 else "ASK-heavy 🔴" if imb < -0.1 else "balanced ⚪"
                    bits.append(f"book {bside} ({imb:+.0%})")
                up = (chg > 0) + (tr is not None and tr >= 1.2) + (imb is not None and imb > 0.1)
                dn = (chg < 0) + (tr is not None and tr <= 0.83) + (imb is not None and imb < -0.1)
                bits.append("📈 *UP move*" if up > dn else "📉 *DOWN move*" if dn > up else "↔️ direction mixed")
                alerts.append(" — ".join(bits))
    return alerts


# ============ v8.1 helpers: RSI, taker, book imbalance, OI change, 1h change ============
def rsi_wilder(closes, period=14):
    """Wilder's RSI from oldest-first closes. None if not enough data."""
    if len(closes) < period + 1:
        return None
    gains, losses = [], []
    for i in range(1, len(closes)):
        d = closes[i] - closes[i - 1]
        gains.append(max(d, 0.0))
        losses.append(max(-d, 0.0))
    ag = sum(gains[:period]) / period
    al = sum(losses[:period]) / period
    for g, l in zip(gains[period:], losses[period:]):
        ag = (ag * (period - 1) + g) / period
        al = (al * (period - 1) + l) / period
    if al == 0:
        return 100.0
    return 100.0 - 100.0 / (1.0 + ag / al)


def get_rsi(instId, bar):
    """RSI(14) for OKX instId on bar (15m/1H). None on failure."""
    try:
        r = requests.get(OKX_API + "/api/v5/market/candles",
                         params={"instId": instId, "bar": bar, "limit": "30"},
                         timeout=15).json()
        cs = r.get("data", [])
        closes = [float(c[4]) for c in reversed(cs[1:]) if len(c) > 4]  # skip forming candle
        return rsi_wilder(closes)
    except Exception as e:
        print(f"[RSI ERROR {instId} {bar}] {e}")
        return None


def get_taker_ratio_now(coin):
    """OKX taker buy/sell ratio, last ~30 min (CONTRACTS). None on failure."""
    try:
        r = requests.get(OKX_API + "/api/v5/rubik/stat/taker-volume",
                         params={"ccy": coin, "instType": "CONTRACTS"}, timeout=15).json()
        data = r.get("data", [])
        if len(data) < 6:
            return None
        buy = sell = 0.0
        for row in data[:6]:
            try:
                buy += float(row[1]); sell += float(row[2])
            except (ValueError, TypeError, IndexError):
                continue
        return buy / sell if sell > 0 else None
    except Exception as e:
        print(f"[TAKER NOW ERROR {coin}] {e}")
        return None


def get_book_imb_now(coin):
    """Hyperliquid l2Book bid/ask imbalance in [-1, 1]. None on failure."""
    try:
        book = hl_post({"type": "l2Book", "coin": coin})
        if isinstance(book, dict) and "levels" in book:
            bids, asks = book["levels"][0], book["levels"][1]
            bv = sum(float(l["px"]) * float(l["sz"]) for l in bids[:20])
            av = sum(float(l["px"]) * float(l["sz"]) for l in asks[:20])
            if bv + av > 0:
                return (bv - av) / (bv + av)
    except Exception as e:
        print(f"[BOOK NOW ERROR {coin}] {e}")
    return None


def get_oi_change_pct(coin, hours=24):
    """OKX futures OI % change over `hours` — rubik open-interest-volume (server-side history, no warmup)."""
    try:
        r = requests.get(OKX_API + "/api/v5/rubik/stat/contracts/open-interest-volume",
                         params={"ccy": coin, "period": "1H"}, timeout=15).json()
        d = r.get("data", [])  # newest-first: [ts, oi, volume]
        if len(d) < hours + 1:
            return None
        now_oi = float(d[0][1]); old_oi = float(d[hours][1])
        return (now_oi - old_oi) / old_oi if old_oi else None
    except Exception as e:
        print(f"[OI HIST ERROR {coin}] {e}")
        return None


def get_chg_1h(instId):
    """Last completed 1H candle % change. None on failure."""
    try:
        r = requests.get(OKX_API + "/api/v5/market/candles",
                         params={"instId": instId, "bar": "1H", "limit": "3"},
                         timeout=15).json()
        cs = r.get("data", [])
        if len(cs) < 3:
            return None
        return (float(cs[1][4]) / float(cs[2][4]) - 1) * 100
    except Exception as e:
        print(f"[CHG1H ERROR {instId}] {e}")
        return None


# ============ L1/L2 Pump Radar: volume anomaly = early warning ============
# Solid Layer-1 / Layer-2 projects (meme coins hata diye gaye). Volume aksar price se
# PEHLE bolta hai. OKX 1H candles par har coin ka volume scan:
# pichhle 1H ka volume vs pichhle 24H ka average. 3x+ volume + price abhi shant =
# "Volume Building" (pump se pehle wala signal). 3x+ volume + price up = "Pump Alert".
# Free, koi key nahi.
PUMP_WATCHLIST = ["SOL-USDT", "AVAX-USDT", "NEAR-USDT", "SUI-USDT", "APT-USDT",
                  "SEI-USDT", "INJ-USDT", "ATOM-USDT", "ARB-USDT", "OP-USDT",
                  "DOT-USDT", "POL-USDT"]


def check_pump_radar(state):
    alerts = []
    for sym in PUMP_WATCHLIST:
        try:
            r = requests.get(OKX_API + "/api/v5/market/candles",
                             params={"instId": sym, "bar": "1H", "limit": "25"},
                             timeout=15).json()
            cs = r.get("data", [])
            if len(cs) < 25:
                continue
            vols = [float(c[5]) for c in cs]  # newest-first; cs[0] = forming candle
            cur_vol = vols[1]
            avg_vol = sum(vols[2:]) / 23
            if avg_vol <= 0:
                continue
            vratio = cur_vol / avg_vol
            last_close = float(cs[1][4])
            chg_1h = (last_close / float(cs[2][4]) - 1) * 100
            chg_24h = (last_close / float(cs[24][4]) - 1) * 100
            coin = sym.split("-")[0]
            if vratio >= 3:
                # v8.1: RSI filter + spot-vs-perp fakeout check (sirf alert par, extra calls)
                rsi15 = get_rsi(sym, "15m")
                rsi1h = get_rsi(sym, "1H")
                rsi_txt = ""
                if rsi15 is not None or rsi1h is not None:
                    rb = []
                    if rsi15 is not None:
                        rb.append(f"15m {rsi15:.0f}")
                    if rsi1h is not None:
                        rb.append(f"1H {rsi1h:.0f}")
                    ob = ((rsi15 is not None and rsi15 >= 70) or
                          (rsi1h is not None and rsi1h >= 70))
                    rsi_txt = f" | RSI {'/'.join(rb)}{' ⚠️ OVERBOUGHT' if ob else ''}"
                oi_chg = get_oi_change_pct(coin, 24)
                fake_txt = ""
                if oi_chg is not None:
                    if oi_chg > 0.15:
                        fake_txt = (f" | ⚠️ *High-Leverage Fakeout* risk "
                                    f"(futures OI +{oi_chg:.0%}/24h — leverage pile ho raha hai, bull trap se bacho)")
                    elif oi_chg < 0.05:
                        fake_txt = (f" | ✅ *Real Spot Buying* "
                                    f"(futures OI {oi_chg:+.0%}/24h — leverage nahi badh raha)")
                    else:
                        fake_txt = f" | OI {oi_chg:+.0%}/24h (mixed)"
                if chg_1h >= 8 or chg_24h >= 20:
                    if can_alert(state, f"pumpgo_{coin}", 10800):
                        alerts.append(
                            f"🚀 *Pump Alert ({coin}):* {chg_1h:+.1f}% (1h) / {chg_24h:+.1f}% (24h), "
                            f"volume {vratio:.1f}x average — momentum chal raha hai!"
                            f"{rsi_txt}{fake_txt}")
                elif chg_1h < 5 and chg_24h < 15:
                    if can_alert(state, f"pumpbuild_{coin}", 21600):
                        alerts.append(
                            f"👀 *Volume Building ({coin}):* 1H volume {vratio:.1f}x average, "
                            f"price {chg_1h:+.1f}% (1h) / {chg_24h:+.1f}% (24h) — "
                            f"pump se pehle wala signal, nazar rakho."
                            f"{rsi_txt}{fake_txt}")
        except Exception as e:
            print(f"[PUMP RADAR ERROR {sym}] {e}")
    return alerts


def check_relative_strength(state):
    """BTC tez gire (1h <= -2.5%) lekin watchlist coin hold kare (1h >= -0.5%)
    = relative strength — market rukte hi ye sabse tez bhag sakta hai. Top 3 hi alert."""
    alerts = []
    btc_chg = get_chg_1h("BTC-USDT")
    if btc_chg is None or btc_chg > -2.5:
        return alerts  # BTC tez nahi gir raha
    strong = []
    for sym in PUMP_WATCHLIST:
        c = get_chg_1h(sym)
        if c is not None and c >= -0.5:
            strong.append((sym.split("-")[0], c))
    strong.sort(key=lambda x: x[1], reverse=True)
    for coin, c in strong[:3]:
        if can_alert(state, f"rs_{coin}", 21600):
            alerts.append(
                f"💪 *Relative Strength ({coin}):* BTC 1h {btc_chg:+.1f}% gira lekin "
                f"{coin} {c:+.1f}% — dump me hold kar raha hai. Market rukte hi "
                f"ye sabse tez bhag sakta hai.")
    return alerts


def check_alt_squeeze(state):
    """HL perps: deeply negative funding + solid OI wale alts = short-squeeze fuel."""
    alerts = []
    try:
        d = hl_post({"type": "metaAndAssetCtxs"})
        if not d or not isinstance(d, list) or len(d) < 2:
            return alerts
        for m, c in zip(d[0].get("universe", []), d[1]):
            name = m.get("name")
            if not name or name in ("BTC", "ETH", "SOL"):
                continue
            try:
                fr = float(c.get("funding") or 0)
                mid = float(c.get("midPx") or 0)
                oi = float(c.get("openInterest") or 0) * mid
            except (ValueError, TypeError):
                continue
            if fr <= -0.0005 and oi >= 10_000_000:  # -0.05%/h ya zyada negative, $10M+ OI
                if can_alert(state, f"squeeze_{name}", 43200):
                    alerts.append(
                        f"🗜️ *Squeeze Setup ({name}):* funding {fr*100:.4f}%/h (shorts crowded), "
                        f"OI ${oi/1e6:.0f}M — short squeeze ka fuel taiyaar hai.")
    except Exception as e:
        print(f"[SQUEEZE ERROR] {e}")
    return alerts


# ============ v8: Fear & Greed + BTC Dominance + Deribit Options ============
def check_fear_greed(state):
    """Fear & Greed index (alternative.me, free, no key). Extremes = contrarian signal."""
    alerts = []
    try:
        r = requests.get("https://api.alternative.me/fng/", params={"limit": "1"}, timeout=15).json()
        d = (r.get("data") or [{}])[0]
        v = int(d.get("value", 50))
        cls = d.get("value_classification", "")
        state["fng_value"] = v
        state["fng_class"] = cls
        if v <= 25 and can_alert(state, "fng_fear", 86400):
            alerts.append(f"😨 *Fear & Greed: {v}/100 ({cls})* — extreme fear, contrarian bullish setup (bheed darr rahi hai).")
        elif v >= 75 and can_alert(state, "fng_greed", 86400):
            alerts.append(f"🤑 *Fear & Greed: {v}/100 ({cls})* — extreme greed, contrarian caution (bheed lalchi hai).")
    except Exception as e:
        print(f"[FNG ERROR] {e}")
    return alerts


def check_btc_dominance(state):
    """BTC dominance trend (CoinGecko /global, free). Rising = alts par pressure, falling = alt-friendly."""
    alerts = []
    try:
        now = time.time()
        r = requests.get("https://api.coingecko.com/api/v3/global", timeout=20).json()
        dom = float(r["data"]["market_cap_percentage"]["btc"])
        hist = state.get("btcd_hist", [])
        hist.append([now, dom])
        hist = [h for h in hist if now - h[0] <= 48 * 3600][-50:]
        state["btcd_hist"] = hist
        state["btc_dominance"] = dom
        target = now - 24 * 3600
        old = min(hist, key=lambda h: abs(h[0] - target)) if hist else None
        if old and abs(now - old[0] - 24 * 3600) < 3600:
            chg = dom - old[1]
            if abs(chg) >= 1.5 and can_alert(state, "btcd_move", 86400):
                d = "up — alts (SOL) par pressure" if chg > 0 else "down — alt-friendly mahol"
                alerts.append(f"👑 *BTC Dominance:* {dom:.1f}% ({chg:+.1f}pp / 24h) — {d}.")
    except Exception as e:
        print(f"[BTCD ERROR] {e}")
    return alerts


def check_deribit_options(state):
    """Deribit BTC/ETH options: put/call OI ratio + aggregate max pain. Free public API."""
    alerts = []
    for curr in ("BTC", "ETH"):
        try:
            r = requests.get("https://www.deribit.com/api/v2/public/get_book_summary_by_currency",
                             params={"currency": curr, "kind": "option"}, timeout=25).json()
            call_oi = put_oi = 0.0
            strikes = {}
            for o in r.get("result", []):
                p = o.get("instrument_name", "").split("-")  # BTC-27DEC26-80000-C
                if len(p) < 4:
                    continue
                try:
                    k = float(p[2])
                except ValueError:
                    continue
                t = p[3]
                if t not in ("C", "P"):
                    continue
                oi = float(o.get("open_interest") or 0)
                if t == "C":
                    call_oi += oi
                else:
                    put_oi += oi
                s = strikes.setdefault(k, [0.0, 0.0])
                s[0 if t == "C" else 1] += oi
            if call_oi <= 0 or not strikes:
                continue
            pc = put_oi / call_oi
            ks = sorted(strikes)
            def _pain(s):
                tot = 0.0
                for k, (c, pp) in strikes.items():
                    if s > k:
                        tot += c * (s - k)
                    elif s < k:
                        tot += pp * (k - s)
                return tot
            mp = min(ks, key=_pain)
            state[f"derib_pc_{curr}"] = round(pc, 2)
            state[f"derib_mp_{curr}"] = mp
            if pc >= 1.3 and can_alert(state, f"derib_pc_high_{curr}", 86400):
                alerts.append(f"🎯 *Options ({curr}):* Put/Call OI {pc:.2f} — heavy hedging/fear, contrarian bullish setup. Max pain ~${mp:,.0f}.")
            elif pc <= 0.5 and can_alert(state, f"derib_pc_low_{curr}", 86400):
                alerts.append(f"🎯 *Options ({curr}):* Put/Call OI {pc:.2f} — complacency (hedge nahi), contrarian caution. Max pain ~${mp:,.0f}.")
        except Exception as e:
            print(f"[DERIBIT ERROR {curr}] {e}")
    return alerts


# ============ v8.2: FRED macro releases + DeFiLlama stables + Polymarket Fed odds ============
# FRED_API_KEY: fred.stlouisfed.org par free me banta hai (sirf email, NO card).
# Render env vars me FRED_API_KEY dalo. Key na ho to ye checks silently skip.
FRED_API_KEY = os.getenv("FRED_API_KEY", "")
FRED_SERIES = {
    "CPIAUCSL": ("CPI (headline)", "inflation"),
    "CPILFESL": ("Core CPI", "inflation"),
    "PPIFIS": ("PPI final demand", "inflation"),
    "UNRATE": ("Unemployment rate", "jobs"),
    "PAYEMS": ("Nonfarm payrolls", "jobs"),
}


def fred_observations(series_id, limit=14):
    """FRED series observations, newest-first [(date, value)]. [] if no key/failure."""
    if not FRED_API_KEY:
        return []
    try:
        r = requests.get("https://api.stlouisfed.org/fred/series/observations",
                         params={"series_id": series_id, "api_key": FRED_API_KEY,
                                 "file_type": "json", "sort_order": "desc",
                                 "limit": str(limit)}, timeout=20).json()
        obs = [(o["date"], o["value"]) for o in r.get("observations", [])
               if o.get("value") not in (None, ".", "")]
        return [(d, float(v)) for d, v in obs]
    except Exception as e:
        print(f"[FRED ERROR {series_id}] {e}")
        return []


def fred_verdict(kind, name, obs):
    """Naye macro print ka crypto verdict. obs: newest-first [(date, value)]."""
    if len(obs) < 3:
        return None
    (d0, v0), (d1, v1), (d2, v2) = obs[0], obs[1], obs[2]
    if kind == "inflation":
        mom = (v0 / v1 - 1) * 100
        prev_mom = (v1 / v2 - 1) * 100
        yoy = (v0 / obs[12][1] - 1) * 100 if len(obs) > 12 else None
        yoy_txt = f", YoY {yoy:.1f}%" if yoy is not None else ""
        if mom > prev_mom + 0.05:
            return (f"*{name}:* MoM {mom:.2f}% (pichhle mahine {prev_mom:.2f}%){yoy_txt} — "
                    f"inflation tez ho rahi hai → crypto ke liye *Bearish* 🔴 (Fed hawkish rahega)")
        elif mom < prev_mom - 0.05:
            return (f"*{name}:* MoM {mom:.2f}% (pichhle mahine {prev_mom:.2f}%){yoy_txt} — "
                    f"inflation thandi ho rahi hai → crypto ke liye *Bullish* 🟢 (rate-cut ki ummeed)")
        else:
            return (f"*{name}:* MoM {mom:.2f}% (pichhle mahine {prev_mom:.2f}%){yoy_txt} — "
                    f"koi khaas change nahi → *Neutral* ⚪")
    elif kind == "jobs":
        if name.startswith("Unemployment"):
            chg = v0 - v1  # percentage points
            if chg >= 0.4:
                return (f"*Unemployment {v0:.1f}%* ({chg:+.1f}pp) — tez jump, recession ka khatra → "
                        f"crypto ke liye *Bearish* 🔴")
            elif chg >= 0.1:
                return (f"*Unemployment {v0:.1f}%* ({chg:+.1f}pp) — labor market soft, Fed dovish ho sakta hai → "
                        f"crypto ke liye *Bullish* 🟢")
            elif chg <= -0.1:
                return (f"*Unemployment {v0:.1f}%* ({chg:+.1f}pp) — labor strong, Fed hawkish rahega → "
                        f"crypto ke liye *Bearish* 🔴")
            else:
                return f"*Unemployment {v0:.1f}%* (stable) → *Neutral* ⚪"
        else:  # PAYEMS, thousands of jobs
            chg = v0 - v1
            prev_chg = v1 - v2
            if chg < prev_chg - 50:
                return (f"*Payrolls {chg:+.0f}K* (pichhle mahine {prev_chg:+.0f}K) — jobs weak pad rahe hain, "
                        f"rate-cut odds badhengi → crypto ke liye *Bullish* 🟢")
            elif chg > prev_chg + 50:
                return (f"*Payrolls {chg:+.0f}K* (pichhle mahine {prev_chg:+.0f}K) — jobs strong, "
                        f"Fed hawkish rahega → crypto ke liye *Bearish* 🔴")
            else:
                return f"*Payrolls {chg:+.0f}K* (stable trend) → *Neutral* ⚪"
    return None


def check_fred_releases(state):
    """FRED: CPI/PPI/jobs ka naya print aate hi detect → bullish/bearish verdict ke saath alert."""
    alerts = []
    if not FRED_API_KEY:
        return alerts
    seen = state.get("fred_seen", {})
    for sid, (name, kind) in FRED_SERIES.items():
        obs = fred_observations(sid)
        if not obs:
            continue
        d0 = obs[0][0]
        if seen.get(sid) is None:
            seen[sid] = d0  # first run: baseline, backlog spam nahi
            continue
        if seen.get(sid) == d0:
            continue
        seen[sid] = d0
        txt = fred_verdict(kind, name, obs)
        if txt:
            poly = ""
            if state.get("poly_cut_pct") is not None:
                poly = f" (Polymarket: agle FOMC me cut ke {state['poly_cut_pct']:.0f}% odds)"
            alerts.append(f"🏛️ *Macro Release — {name}* ({d0[:7]}){poly}\n{txt}")
    state["fred_seen"] = seen
    return alerts


def check_stablecoin_flows(state):
    """DeFiLlama: total stablecoin supply ka 7d change — crypto me liquidity aa/ja rahi hai. Free, no key."""
    alerts = []
    try:
        r = requests.get("https://stablecoins.llama.fi/stablecoins", timeout=20).json()
        assets = r.get("peggedAssets", [])
        total = sum(float(a.get("circulating", {}).get("peggedUSD", 0) or 0) for a in assets)
        prev = sum(float(a.get("circulatingPrevWeek", {}).get("peggedUSD", 0) or 0) for a in assets)
        if total <= 0 or prev <= 0:
            return alerts
        chg = total - prev
        state["stable_mcap"] = total
        if abs(chg) >= 3e9 and can_alert(state, "stable_flow", 172800):
            if chg > 0:
                alerts.append(f"💵 *Stablecoin Liquidity:* supply 7d me +${chg/1e9:.1f}B "
                              f"(total ${total/1e9:.0f}B) — fresh paisa crypto me aa raha hai → *Bullish* 🟢")
            else:
                alerts.append(f"💵 *Stablecoin Liquidity:* supply 7d me ${chg/1e9:.1f}B "
                              f"(total ${total/1e9:.0f}B) — liquidity bahar nikal rahi hai → *Bearish* 🔴")
    except Exception as e:
        print(f"[STABLE ERROR] {e}")
    return alerts


def get_polymarket_fed_odds():
    """Agle FOMC rate decision ke Polymarket odds. Dict ya None. Free, no key."""
    try:
        r = requests.get("https://gamma-api.polymarket.com/public-search",
                         params={"q": "Fed decision"}, timeout=20).json()
        evs = r if isinstance(r, list) else r.get("events", [])
        today = datetime.now(timezone.utc).date().isoformat()
        best = None
        for e in evs:
            title = (e.get("title") or "").lower()
            if "dissent" in title or "how many" in title:
                continue
            if "fed" not in title or "decision" not in title:
                continue
            end = (e.get("endDate") or "")[:10]
            if not end or end < today:
                continue
            if best is None or end < best[0]:
                best = (end, e)
        if not best:
            return None
        end, e = best
        odds = {"cut50": 0.0, "cut25": 0.0, "hold": 0.0, "hike": 0.0, "end": end}
        for m in e.get("markets", []):
            q = (m.get("question") or "").lower()
            try:
                px = float(json.loads(m.get("outcomePrices", "[0,0]"))[0])
            except (ValueError, TypeError):
                continue
            if "50" in q and ("decrease" in q or "cut" in q):
                odds["cut50"] = px
            elif "25" in q and ("decrease" in q or "cut" in q):
                odds["cut25"] = px
            elif "no change" in q or "unchanged" in q:
                odds["hold"] = px
            elif "increase" in q or "hike" in q or "raise" in q:
                odds["hike"] = px
        return odds
    except Exception as e:
        print(f"[POLY ERROR] {e}")
        return None


def check_polymarket_fed(state):
    """Polymarket: agle FOMC ke rate-cut odds me bada shift → alert."""
    alerts = []
    o = get_polymarket_fed_odds()
    if not o:
        return alerts
    cut = (o["cut25"] + o["cut50"]) * 100
    prev = state.get("poly_cut_pct")
    state["poly_cut_pct"] = cut
    if prev is not None and abs(cut - prev) >= 10 and can_alert(state, "poly_shift", 86400):
        d = "cut odds badh rahe — dovish shift 🟢" if cut > prev else "cut odds gir rahe — hawkish shift 🔴"
        alerts.append(f"🎲 *Polymarket Fed Odds ({o['end']}):* rate-cut odds {prev:.0f}% → {cut:.0f}% — {d} "
                      f"(hold {o['hold']*100:.0f}%, hike {o['hike']*100:.0f}%)")
    return alerts


# ============ Market Pulse: 0-100 bullish/bearish gauge + auto Telegram reports ============
# Har poll me BTC(50%)+ETH(30%)+SOL(20%) se score banta hai: taker flow, L/S (contrarian),
# funding (contrarian), 24h momentum, OI change. Data: OKX + Hyperliquid (free, no keys).
# Binance/Bybit US se geo-blocked hain isliye nahi - OKX top-3 futures exchange hai,
# Hyperliquid sabse bada perp DEX; signals market-wide hote hain.
PULSE_DIGEST_HOURS = float(os.getenv("PULSE_DIGEST_HOURS", "6"))  # 0 = digest off


def pulse_label(score):
    if score >= 75:
        return "Strong Bullish 🟢🟢"
    if score >= 60:
        return "Bullish 🟢"
    if score >= 40:
        return "Neutral ⚪"
    if score >= 25:
        return "Bearish 🔴"
    return "Strong Bearish 🔴🔴"


def pulse_verdict(score, subs):
    """Ek nazar me verdict: bullish/bearish, sabse bada driver, aur flip watch."""
    if score >= 75:
        v = "Verdict: 🟢🟢 STRONG BULLISH — buyers ka clear control"
    elif score >= 60:
        v = "Verdict: 🟢 BULLISH LEAN — buyers halke aage"
    elif score >= 40:
        v = "Verdict: ⚪ NEUTRAL — koi clear edge nahi, wait-and-watch"
    elif score >= 25:
        v = "Verdict: 🔴 BEARISH LEAN — sellers halke aage"
    else:
        v = "Verdict: 🔴🔴 STRONG BEARISH — sellers ka clear control"
    contrib = {}
    for coin, w in (("BTC", 0.5), ("ETH", 0.3), ("SOL", 0.2)):
        _, p = subs[coin]
        for k, name in (("taker", "taker flow"), ("ls", "L/S positioning"),
                        ("fund", "funding"), ("mom", "momentum"), ("oim", "OI change")):
            contrib[name] = contrib.get(name, 0) + p[k] * w
    top = max(contrib.items(), key=lambda x: abs(x[1]))
    d = f"Main driver: {top[0]} ({top[1]:+.0f} pts)"
    if score >= 60:
        f = "Flip watch: L/S 2.5+ ya funding extreme hua to score gir sakta hai"
    elif score <= 40:
        f = "Flip watch: taker buyers laute ya shorts squeeze ho to score uth sakta hai"
    else:
        f = "Clear edge ke liye 60+ (bullish) ya 40- (bearish) ka break dekho"
    return v, d, f


def coin_subscore(coin, hl_ctx, chg24, state):
    """Ek coin ka sub-score (-50..+50). Components transparent rakhe hain."""
    parts = {}
    # 1. taker flow (30m)
    try:
        r = requests.get(OKX_API + "/api/v5/rubik/stat/taker-volume",
                         params={"ccy": coin, "instType": "CONTRACTS"}, timeout=15).json()
        data = r.get("data", [])
        b = sum(float(x[1]) for x in data[:6])
        s = sum(float(x[2]) for x in data[:6])
        tr = b / s if s > 0 else 1.0
    except Exception:
        tr = 1.0
    parts["taker_ratio"] = tr
    parts["taker"] = 15 if tr >= 1.3 else 7 if tr >= 1.1 else 0 if tr >= 0.9 else -7 if tr >= 0.77 else -15
    # 2. L/S ratio (contrarian: bheed long = bearish)
    try:
        r = requests.get(OKX_API + "/api/v5/rubik/stat/contracts/long-short-account-ratio",
                         params={"ccy": coin}, timeout=15).json()
        lsr = float(r["data"][0][1])
    except Exception:
        lsr = 1.5
    parts["lsr"] = lsr
    parts["ls"] = -10 if lsr >= 2.5 else -5 if lsr >= 2.0 else 10 if lsr <= 0.7 else 5 if lsr <= 1.0 else 0
    # 3. funding (contrarian: zyada positive = crowded longs)
    fr = (hl_ctx.get(coin) or {}).get("funding", 0) or 0
    parts["funding"] = fr
    parts["fund"] = -10 if fr >= 0.0001 else -5 if fr >= 0.00005 else 10 if fr <= -0.0001 else 5 if fr <= -0.00005 else 0
    # 4. 24h momentum
    parts["mom24"] = chg24
    parts["mom"] = 10 if chg24 >= 3 else 5 if chg24 >= 1 else 0 if chg24 > -1 else -5 if chg24 > -3 else -10
    # 5. OI change (pichhle poll se; check_liquidity_hl state me oi_{coin} rakhta hai)
    oi = (hl_ctx.get(coin) or {}).get("oi_usd", 0) or 0
    prev_oi = state.get(f"oi_{coin}", 0)
    oi_chg = (oi - prev_oi) / prev_oi if prev_oi and oi else 0
    parts["oi_chg"] = oi_chg
    parts["oim"] = 5 if oi_chg > 0.03 else -5 if oi_chg < -0.03 else 0
    sub = parts["taker"] + parts["ls"] + parts["fund"] + parts["mom"] + parts["oim"]
    return sub, parts


def pulse_report_text(score, label, subs, hl_ctx, header, extra=""):
    v, d, f = pulse_verdict(score, subs)
    lines = [header, f"*Market Pulse: {score}/100 — {label}*",
             f"_{v}_", f"_{d}_", f"_{f}_", ""]
    for coin in ("BTC", "ETH", "SOL"):
        sub, p = subs[coin]
        mid = (hl_ctx.get(coin) or {}).get("mid", 0) or 0
        arrow = "▲" if sub > 5 else "▼" if sub < -5 else "●"
        tk = "🟢 buyers" if p["taker"] > 0 else "🔴 sellers" if p["taker"] < 0 else "⚪ neutral"
        lines.append(f"{arrow} *{coin}* ${mid:,.0f} (sub {sub:+d}): {tk} {p['taker_ratio']:.2f}x | "
                     f"L/S {p['lsr']:.2f} | fund {p['funding']*100:.4f}%/h | "
                     f"24h {p['mom24']:+.1f}% | OI {p['oi_chg']:+.1%}")
    lines += ["", "_Score = taker flow + L/S (contrarian) + funding (contrarian) + 24h momentum + OI change. "
              "Ye signal hai, financial advice nahi._"]
    if extra:
        lines.append(f"_{extra}_")
    return "\n".join(lines)


def check_market_pulse(state, hl_ctx, prices):
    """Market Pulse score + auto Telegram reports: extreme zone entry, bada swing, digest."""
    alerts = []
    now = time.time()
    subs = {}
    for coin, cg in (("BTC", "bitcoin"), ("ETH", "ethereum"), ("SOL", "solana")):
        chg24 = (prices.get(cg) or {}).get("usd_24h_change", 0) or 0
        subs[coin] = coin_subscore(coin, hl_ctx, chg24, state)
    score = max(0, min(100, round(50 + 0.5 * subs["BTC"][0] + 0.3 * subs["ETH"][0] + 0.2 * subs["SOL"][0])))
    label = pulse_label(score)
    # digest extra: Fear & Greed + BTC dominance (agar available)
    bits = []
    if state.get("fng_value") is not None:
        bits.append(f"F&G {state['fng_value']}/100 ({state.get('fng_class', '')})")
    if state.get("btc_dominance"):
        bits.append(f"BTC.D {state['btc_dominance']:.1f}%")
    extra = " | ".join(bits)
    hist = state.get("pulse_hist", [])
    hist.append([now, score])
    hist = [h for h in hist if now - h[0] <= 4 * 3600][-25:]
    state["pulse_hist"] = hist
    state["pulse_score"] = score
    # trigger 1: extreme zone me entry
    prev_zone = state.get("pulse_zone", "mid")
    zone = "ext_bull" if score >= 75 else "ext_bear" if score < 25 else "mid"
    if zone != prev_zone and zone != "mid" and can_alert(state, f"pulse_zone_{zone}", 21600):
        alerts.append(pulse_report_text(
            score, label, subs, hl_ctx,
            "🚨 *Market Pulse Alert:* market extreme zone me enter hua", extra))
        state["pulse_digest_ts"] = now  # v8.5: digest ka timer yahin se — same cheez dobara na aaye
    state["pulse_zone"] = zone
    # trigger 2: 2 ghante me 15+ points ka swing
    target = now - 2 * 3600
    old = min(hist, key=lambda h: abs(h[0] - target)) if hist else None
    if old and abs(now - old[0] - 2 * 3600) < 1800:
        swing = score - old[1]
        if abs(swing) >= 15 and can_alert(state, "pulse_swing", 7200):
            d = "tez bullish shift 📈" if swing > 0 else "tez bearish shift 📉"
            alerts.append(pulse_report_text(
                score, label, subs, hl_ctx,
                f"⚡ *Market Pulse Swing:* 2 ghante me {swing:+.0f} points — {d}", extra))
            state["pulse_digest_ts"] = now  # v8.5: digest ka timer yahin se — same cheez dobara na aaye
    # trigger 3: periodic digest
    if PULSE_DIGEST_HOURS > 0 and now - state.get("pulse_digest_ts", 0) >= PULSE_DIGEST_HOURS * 3600:
        state["pulse_digest_ts"] = now
        dextra = extra
        # v8.3: chhote/neutral whale flows ka hisaab ek line me (instant shor ki jagah)
        wd = state.get("whale_digest") or {}
        if wd.get("n"):
            wbits = []
            if wd.get("out"):
                wbits.append(f"exchange se bahar ${wd['out'] / 1e6:,.0f}M")
            if wd.get("in"):
                wbits.append(f"exchange me andar ${wd['in'] / 1e6:,.0f}M")
            if wd.get("neutral"):
                wbits.append(f"wallet-to-wallet ${wd['neutral'] / 1e6:,.0f}M")
            if wbits:
                dextra = (extra + " | " if extra else "") + "🐋 Whale flows: " + " • ".join(wbits)
            state["whale_digest"] = {"in": 0.0, "out": 0.0, "neutral": 0.0, "n": 0}
        # v8.5: ghante bhar ke roke gaye digest-only signals yahin flush hote hain
        pend = state.get("pending_digest") or {}
        lines = list(pend.values()) if isinstance(pend, dict) else list(pend)
        if lines:
            dextra = (dextra + "\n" if dextra else "") + "🔇 Khaas signals:\n" + "\n".join("• " + l for l in lines[:6])
            state["pending_digest"] = {}
        alerts.append(pulse_report_text(score, label, subs, hl_ctx, "🎯 *Market Pulse Digest*", dextra))
    return alerts


# ============ v8.5 Big Move alerts: 2%+ ya BTC $1000 / ETH $100 / SOL $1.50 in 1h ============
BIG_MOVE_PCT = 0.02
BIG_MOVE_USD = {"BTC": 1000.0, "ETH": 100.0, "SOL": 1.50}

def check_big_move(state, hl_ctx, prices):
    """Bada move pakdo + samjhao kya hua: 1 ghante me 2%+ (ya BTC $1000 /
    ETH $100 / SOL $1.50) bhaaga to EK alert — direction, driver, taker,
    L/S, funding, OI, 1h liquidation, whale flow sab ek jagah. Prediction
    nahi hai — move shuru hote hi 10 minute ke andar pakda jata hai."""
    alerts = []
    now = time.time()
    cg = {"BTC": "bitcoin", "ETH": "ethereum", "SOL": "solana"}
    for coin, uly, instId in FUT_SYMBOLS:
        mid = (hl_ctx.get(coin) or {}).get("mid", 0)
        if not mid:
            continue
        key = f"bigmove_hist_{coin}"
        hist = state.get(key, [])
        hist.append([now, mid])
        hist = [h for h in hist if now - h[0] <= 2 * 3600][-25:]
        state[key] = hist
        target = now - 3600
        old = min(hist, key=lambda h: abs(h[0] - target)) if hist else None
        if not old or abs(now - old[0] - 3600) > 900:
            continue  # 1 ghante ka baseline abhi nahi bana
        prev_px = old[1]
        chg = (mid - prev_px) / prev_px if prev_px else 0
        usd_move = mid - prev_px
        if abs(chg) < BIG_MOVE_PCT and abs(usd_move) < BIG_MOVE_USD[coin]:
            continue
        direction = "up" if chg > 0 else "down"
        if not can_alert(state, f"bigmove_{coin}_{direction}", 3600):
            continue
        # ---- context: move ke peeche kya hua ----
        taker = get_taker_ratio_now(coin)
        try:
            r = requests.get(OKX_API + "/api/v5/rubik/stat/contracts/long-short-account-ratio",
                             params={"ccy": coin}, timeout=15).json()
            lsr = float(r["data"][0][1])
        except Exception:
            lsr = None
        fr = (hl_ctx.get(coin) or {}).get("funding", 0) or 0
        oi_chg = get_oi_change_pct(coin, 1)
        long_liq = short_liq = 0.0
        try:
            items = fetch_liquidations(coin, uly, mid, state)
            cutoff = int((now - 3600) * 1000)
            for ts, usd, pos, venue, uid in items:
                if ts >= cutoff:
                    if pos == "long":
                        long_liq += usd
                    elif pos == "short":
                        short_liq += usd
        except Exception as e:
            print(f"[BIGMOVE LIQ ERROR {coin}] {e}")
        wd = state.get("whale_digest") or {}
        # ---- driver: sabse bada kaaran ek line me ----
        if chg > 0 and short_liq > 2 * max(long_liq, 1) and short_liq >= 1_000_000:
            driver = f"Short squeeze — ${short_liq/1e6:.1f}M shorts rekt"
        elif chg < 0 and long_liq > 2 * max(short_liq, 1) and long_liq >= 1_000_000:
            driver = f"Long liquidation cascade — ${long_liq/1e6:.1f}M longs rekt"
        elif chg > 0 and taker and taker >= 1.5:
            driver = f"Taker buyers aggressive {taker:.2f}x — strong buying"
        elif chg < 0 and taker and taker <= 0.67:
            driver = f"Taker sellers aggressive {taker:.2f}x — strong selling"
        elif chg > 0 and (wd.get("out") or 0) > 0:
            driver = f"Whales exchange se bahar ${wd['out']/1e6:.0f}M — accumulation"
        elif chg < 0 and (wd.get("in") or 0) > 0:
            driver = f"Whales exchange me andar ${wd['in']/1e6:.0f}M — selling pressure"
        else:
            driver = "Koi ek clear driver nahi — momentum move"
        arrow = "🚀" if chg > 0 else "🔻"
        lines = [f"{arrow} *BIG MOVE ({coin}):* {chg:+.1%} in 1h — ${prev_px:,.2f} → ${mid:,.2f}",
                 f"_{driver}_"]
        ctx = []
        if taker:
            ctx.append(f"Taker {'buyers' if taker >= 1 else 'sellers'} {taker:.2f}x (30m)")
        if lsr is not None:
            ctx.append(f"L/S {lsr:.2f}")
        ctx.append(f"fund {fr*100:+.4f}%/h")
        if oi_chg is not None:
            ctx.append(f"OI {oi_chg:+.1%} (1h)")
        if long_liq + short_liq > 0:
            ctx.append(f"Liq 1h: longs ${long_liq/1e6:.1f}M / shorts ${short_liq/1e6:.1f}M")
        if ctx:
            lines.append(" • ".join(ctx))
        chg24 = (prices.get(cg[coin]) or {}).get("usd_24h_change", 0) or 0
        lines.append(f"24h: {chg24:+.1f}%")
        alerts.append("\n".join(lines))
    return alerts


class HealthHandler(BaseHTTPRequestHandler):
    # Render Free Web Service + UptimeRobot keep-alive endpoint
    def do_GET(self):
        if self.path in ("/", "/health"):
            body = b"OK - tracker alive"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *args):
        pass  # keep logs clean


def start_health_server():
    port = int(os.getenv("PORT", "10000"))  # Render sets PORT automatically
    try:
        server = HTTPServer(("0.0.0.0", port), HealthHandler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        print(f"[HEALTH] listening on port {port}")
    except Exception as e:
        print(f"[HEALTH ERROR] {e}")


def main_loop():
    start_health_server()  # keep Render free service awake via UptimeRobot pings
    print(f"[START] Tracker running, poll every {POLL_INTERVAL}s")
    state = load_state()
    # v8.7: har restart/deploy par "Tracker Online" group me spam ban raha tha
    # (20 Dec: 5 min me 2 baar). Ab sirf tab bhejo jab purana state mile aur
    # tracker sach me 30+ min band raha ho (outage se wapas aaya). Fresh
    # deploy par /tmp khaali hota hai — chup raho.
    last_poll = state.get("last_poll_ts", 0)
    if last_poll and time.time() - last_poll > 1800:
        gap_min = int((time.time() - last_poll) / 60)
        send_telegram(f"✅ *Tracker wapas online* — takreeban {gap_min} min band raha tha.\nMacro + Whale + Futures full pack 24/7 jaari hai.")
    poll_count = state.get("poll_count", 0)
    while True:
        try:
            poll_count += 1
            state["poll_count"] = poll_count
            alerts = []
            prices = get_coingecko()  # fetched once per loop, shared by checks
            eth_price = prices.get("ethereum", {}).get("usd", 0)
            btc_price = prices.get("bitcoin", {}).get("usd", 0)
            hl_ctx = get_hl_ctx()     # Hyperliquid futures data, shared by checks

            # v8.5: turant sirf badi cheez — baaki sab digest me.
            alerts += check_macro(state)
            alerts += check_war_news(state)
            alerts += check_event_calendar(state)  # FOMC/CPI advance alerts, no API
            if poll_count % 3 == 1:  # every ~30 min (GDELT: 1 req / 5 sec)
                alerts += check_macro_news(state)  # Fed news + financial press crypto coverage
                alerts += check_fear_greed(state)  # Fear & Greed extremes
            if poll_count % 6 == 1:  # every ~1 hour
                alerts += check_fred_releases(state)  # CPI/PPI/jobs prints → bullish/bearish verdict
            alerts += check_whales(state)
            alerts += check_eth_whales(state, eth_price)      # every poll (~10 min)
            alerts += check_liquidations(state, hl_ctx)       # every poll
            alerts += check_funding(state, hl_ctx)             # every poll
            alerts += check_market_pulse(state, hl_ctx, prices) # every poll (OI momentum ke liye liquidity se pehle)
            alerts += check_big_move(state, hl_ctx, prices)    # v8.5: 2%+ / 1h move + driver
            # Digest-only: ye signals turant nahi bajenge — 6h Pulse digest
            # me ek line me aayenge. Inka kaam big-move ka context dena hai.
            digest_items = []
            if poll_count % 3 == 1:
                digest_items += check_pump_radar(state)  # L1/L2 volume anomaly (OKX 1H)
                digest_items += check_alt_squeeze(state)  # HL alt funding squeeze setups
                digest_items += check_relative_strength(state)  # BTC dump me hold karne wale alts
            if poll_count % 6 == 1:
                digest_items += check_btc_dominance(state)  # BTC.D trend (CoinGecko global)
                digest_items += check_deribit_options(state)  # put/call ratio + max pain
            if poll_count % 36 == 1:  # every ~6 hours
                digest_items += check_stablecoin_flows(state)  # DeFiLlama stablecoin liquidity
                digest_items += check_polymarket_fed(state)  # Polymarket FOMC odds shifts
            digest_items += check_volume_spike(state, prices)
            digest_items += check_liquidity_hl(state, hl_ctx)        # every poll
            digest_items += check_ls_ratio(state)                   # every poll
            if poll_count % 6 == 1:
                digest_items += check_binance_top_traders(state)    # v8.7: Binance top traders, hourly
            digest_items += check_taker_pressure(state)             # every poll
            digest_items += check_premium(state)                    # every poll
            digest_items += check_funding_flip(state)               # every poll
            digest_items += check_book_walls(state, hl_ctx)         # every poll
            digest_items += check_oi_divergence(state, hl_ctx)      # every poll
            digest_items += check_vol_breakout(state)               # every poll
            buffer_digest(state, digest_items)

            if poll_count % 18 == 1:                           # every ~3 hours
                # v8.3 rule andar hi hai: instant SIRF $50M+ flow par, baaki digest
                alerts += check_btc_whales(state, btc_price)   # BTC blocks are ~8MB

            if poll_count == 1:
                # Warm-up poll: sirf baseline bharo, kuch mat bhejo — restart ke
                # baad /tmp state wipe hone par saare alerts ek saath na barsein.
                alerts = []
            # v8.5 safety cap: ek ghante me zyada se zyada 6 instant alerts;
            # digest hamesha jata hai (wahi flush karta hai).
            now = time.time()
            hour = state.get("alert_hour", {})
            if now - hour.get("start", 0) >= 3600:
                hour = {"start": now, "n": 0}
                state["alert_hour"] = hour
            for a in alerts:
                if a.startswith("🎯") or hour["n"] < 6:
                    if send_telegram(a):
                        hour["n"] += 1
                else:
                    buffer_digest(state, [a])

            state["last_poll_ts"] = time.time()
            save_state(state)
            print(f"[{datetime.now(timezone.utc).isoformat()}] checked, {len(alerts)} alerts")
        except Exception as e:
            print(f"[LOOP ERROR] {e}")
        time.sleep(POLL_INTERVAL)

if __name__ == "__main__":
    main_loop()
