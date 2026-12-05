#!/usr/bin/env python3
"""Five-Minute Forecast - a play-credit prediction terminal for Solana pools.

Every ROUND_SECONDS (default 300 = 5 minutes) a new UP/DOWN round opens on
each tracked Solana DEX pool. The round locks the pool's real price at the
start and settles against its real price at the end. Players stake PLAY
CREDITS ONLY - there is no wallet, no signing, no swap and no real money
anywhere in this code, by design.

Prices and pool metrics come from the CoinGecko onchain API via
GeckoTerminal's public keyless endpoints, using the same pacing / backoff
discipline as LongTail Scout. The "signals" panel reuses LongTail Scout's
published 7-rule WATCH/SKIP scoring.

Python 3 standard library only - no dependencies.

Usage:
    python3 server.py                 # http://localhost:8765
    ROUND_SECONDS=20 python3 server.py   # short rounds, for testing
    PORT=9000 python3 server.py
"""

import json
import os
import secrets
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PUBLIC_BASE = "https://api.geckoterminal.com/api/v2"
PRO_BASE = "https://pro-api.coingecko.com/api/v3/onchain"
NETWORK = "solana"

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
DB_FILE = DATA_DIR / "game.db"
INDEX_FILE = ROOT / "index.html"

ROUND_SECONDS = int(os.environ.get("ROUND_SECONDS", "300"))
PORT = int(os.environ.get("PORT", "8765"))
MARKET_COUNT = int(os.environ.get("MARKETS", "4"))
START_BALANCE = 1000
HOUSE_MULTIPLIER = 1.9      # paid by the "house" when only one side has bets
BET_CLOSE_FRACTION = 0.7    # betting closes this far through the round
MIN_LIQUIDITY_USD = 100_000
MIN_VOLUME_H24_USD = 100_000
WATCH_THRESHOLD = 60


# --------------------------------------------------------------------------
# CoinGecko onchain API client (same discipline as LongTail Scout)
# --------------------------------------------------------------------------

class Api:
    """Minimal client with pacing and backoff.

    Uses the free public GeckoTerminal base unless COINGECKO_API_KEY is
    set, in which case requests go to the CoinGecko Pro base with the
    x-cg-pro-api-key header.
    """

    def __init__(self):
        self.key = os.environ.get("COINGECKO_API_KEY", "").strip()
        self.base = PRO_BASE if self.key else PUBLIC_BASE
        self.min_gap = 0.25 if self.key else 1.2  # public API asks for pacing
        self._last_call = 0.0
        self._lock = threading.Lock()
        self.calls = 0
        self.failures = []

    def get(self, path, params=None):
        """GET a JSON document. Returns parsed JSON or None on failure.

        Retries on 429 / 5xx / network errors with backoff, so a rate
        limit degrades the feed instead of killing the game.
        """
        url = self.base + path
        if params:
            qs = "&".join(f"{k}={v}" for k, v in params.items())
            url = f"{url}?{qs}"
        headers = {"Accept": "application/json;version=20230302",
                   "User-Agent": "solana-5m-predict/0.1"}
        if self.key:
            headers["x-cg-pro-api-key"] = self.key
        backoff = [3, 8, 20]
        for attempt in range(len(backoff) + 1):
            with self._lock:
                wait = self.min_gap - (time.time() - self._last_call)
                if wait > 0:
                    time.sleep(wait)
                self._last_call = time.time()
            req = urllib.request.Request(url, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    self.calls += 1
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                self.calls += 1
                if e.code in (429, 500, 502, 503, 504) and attempt < len(backoff):
                    time.sleep(backoff[attempt])
                    continue
                self.failures.append(f"{path}: HTTP {e.code}")
                return None
            except (urllib.error.URLError, TimeoutError, OSError) as e:
                self.calls += 1
                if attempt < len(backoff):
                    time.sleep(backoff[attempt])
                    continue
                self.failures.append(f"{path}: {e}")
                return None
        return None


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

def fnum(value, default=0.0):
    """Parse an API numeric (often a string) into a float."""
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def inum(value, default=0):
    return int(fnum(value, default))


def utcnow():
    return datetime.now(timezone.utc)


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(text):
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(
            tzinfo=timezone.utc)
    except ValueError:
        return None


def fmt_usd(v):
    if v is None:
        return "n/a"
    if v >= 1_000_000:
        return f"${v / 1_000_000:.2f}M"
    if v >= 1_000:
        return f"${v / 1_000:.1f}k"
    return f"${v:.0f}"


# --------------------------------------------------------------------------
# Pool records + LongTail Scout's 7-rule scoring (adapted)
# --------------------------------------------------------------------------

def pool_metrics(item):
    """Metrics dict from a GeckoTerminal pool object (list or single)."""
    a = item.get("attributes", {})
    tx = a.get("transactions", {})
    vol = a.get("volume_usd", {})
    created = parse_ts(a.get("pool_created_at"))
    age_min = None
    if created:
        age_min = max(0.0, (utcnow() - created).total_seconds() / 60.0)
    return {
        "price_usd": fnum(a.get("base_token_price_usd")),
        "age_minutes": round(age_min, 1) if age_min is not None else None,
        "liquidity_usd": fnum(a.get("reserve_in_usd")),
        "liquidity_reported": a.get("reserve_in_usd") is not None,
        "volume_h1_usd": fnum((vol or {}).get("h1")),
        "volume_h24_usd": fnum((vol or {}).get("h24")),
        "buys_h1": inum((tx.get("h1") or {}).get("buys")),
        "sells_h1": inum((tx.get("h1") or {}).get("sells")),
        "buys_h24": inum((tx.get("h24") or {}).get("buys")),
        "sells_h24": inum((tx.get("h24") or {}).get("sells")),
        "fdv_usd": fnum(a.get("fdv_usd")) if a.get("fdv_usd") else None,
        "price_change_h24_pct": fnum(
            (a.get("price_change_percentage") or {}).get("h24")),
    }


def rule_age(m):
    age = m["age_minutes"]
    if age is None:
        return 0, 15, "creation time unknown - no age credit"
    if age < 10:
        return 0, 15, f"only {age:.0f} min old - no track record yet"
    if age < 60:
        return 5, 15, f"{age:.0f} min old - still proving itself"
    if age < 360:
        return 10, 15, f"{age / 60:.1f} h old - past the first minutes"
    if age < 2880:
        return 15, 15, f"{age / 60:.0f} h old - survived the early window"
    if age < 10080:
        return 12, 15, f"{age / 1440:.1f} d old - established for a new pool"
    return 8, 15, f"{age / 1440:.0f} d old - older, less of a fresh find"


def rule_liquidity(m):
    liq = m["liquidity_usd"]
    if not m["liquidity_reported"]:
        return 0, 25, "API reports no reserve for this pool (e.g. bonding curve)"
    if liq < 1_000:
        return 0, 25, f"liquidity {fmt_usd(liq)} - under the $1k floor"
    if liq < 10_000:
        return 6, 25, f"liquidity {fmt_usd(liq)} - thin"
    if liq < 50_000:
        return 13, 25, f"liquidity {fmt_usd(liq)} - workable"
    if liq < 250_000:
        return 20, 25, f"liquidity {fmt_usd(liq)} - solid for the long tail"
    return 25, 25, f"liquidity {fmt_usd(liq)} - deep for the long tail"


def rule_volume_h24(m):
    v = m["volume_h24_usd"]
    if v < 1_000:
        return 0, 20, f"24h volume {fmt_usd(v)} - barely traded"
    if v < 10_000:
        return 5, 20, f"24h volume {fmt_usd(v)} - light"
    if v < 100_000:
        return 11, 20, f"24h volume {fmt_usd(v)} - real activity"
    if v < 1_000_000:
        return 16, 20, f"24h volume {fmt_usd(v)} - strong"
    return 20, 20, f"24h volume {fmt_usd(v)} - very heavy"


def rule_volume_trend(trend):
    if trend is None:
        return 7, 15, "no OHLCV history available - neutral"
    recent, prev = trend
    if prev <= 0:
        if recent > 0:
            return 12, 15, "volume appeared in the last 3 h after a quiet spell"
        return 4, 15, "no hourly volume in the last 6 h"
    ratio = recent / prev
    if ratio < 0.4:
        return 2, 15, f"volume fading (last 3 h is {ratio:.0%} of prior 3 h)"
    if ratio < 0.8:
        return 6, 15, f"volume cooling (last 3 h is {ratio:.0%} of prior 3 h)"
    if ratio <= 1.25:
        return 10, 15, f"volume steady (last 3 h is {ratio:.0%} of prior 3 h)"
    if ratio <= 2.5:
        return 13, 15, f"volume rising (last 3 h is {ratio:.0%} of prior 3 h)"
    return 15, 15, f"volume accelerating (last 3 h is {ratio:.0%} of prior 3 h)"


def rule_buy_sell(m):
    buys, sells = m["buys_h1"], m["sells_h1"]
    total = buys + sells
    if total < 5:
        return 4, 15, f"only {total} trades in the last hour - too few to read"
    share = buys / total
    if share < 0.35:
        return 1, 15, f"sellers dominate the last hour ({buys} buys / {sells} sells)"
    if share < 0.45:
        return 5, 15, f"sell-leaning last hour ({buys} buys / {sells} sells)"
    if share < 0.55:
        return 9, 15, f"balanced last hour ({buys} buys / {sells} sells)"
    if share <= 0.70:
        return 13, 15, f"buy-leaning last hour ({buys} buys / {sells} sells)"
    return 15, 15, f"buyers dominate the last hour ({buys} buys / {sells} sells)"


def rule_liquidity_change(m, prev_liquidity):
    if prev_liquidity is None:
        return 3, 5, "first sighting - no liquidity history yet"
    if prev_liquidity <= 0:
        return 3, 5, "previous sighting had no measurable liquidity"
    change = (m["liquidity_usd"] - prev_liquidity) / prev_liquidity * 100
    if change <= -30:
        return 0, 5, f"liquidity down {abs(change):.0f}% since last sighting"
    if change <= -10:
        return 2, 5, f"liquidity down {abs(change):.0f}% since last sighting"
    if change <= 10:
        return 4, 5, f"liquidity roughly flat ({change:+.0f}%) since last sighting"
    return 5, 5, f"liquidity up {change:.0f}% since last sighting"


def rule_fdv_sanity(m):
    fdv, liq = m["fdv_usd"], m["liquidity_usd"]
    if not fdv or liq <= 0:
        return 1, 5, "cannot sanity-check FDV against liquidity (data missing)"
    ratio = fdv / liq
    if ratio <= 3:
        return 5, 5, f"FDV is {ratio:.1f}x liquidity - closely backed"
    if ratio <= 8:
        return 4, 5, f"FDV is {ratio:.1f}x liquidity - reasonable"
    if ratio <= 20:
        return 2, 5, f"FDV is {ratio:.1f}x liquidity - thin backing"
    return 0, 5, f"FDV is {ratio:.0f}x liquidity - mostly air"


def score_pool(m, trend, prev_liquidity):
    rules = [
        ("age",) + rule_age(m),
        ("liquidity",) + rule_liquidity(m),
        ("volume_h24",) + rule_volume_h24(m),
        ("volume_trend",) + rule_volume_trend(trend),
        ("buy_sell_balance",) + rule_buy_sell(m),
        ("liquidity_change",) + rule_liquidity_change(m, prev_liquidity),
        ("fdv_sanity",) + rule_fdv_sanity(m),
    ]
    total = sum(r[1] for r in rules)
    gated = (m["buys_h24"] + m["sells_h24"] == 0)
    verdict = "WATCH" if (total >= WATCH_THRESHOLD and not gated) else "SKIP"
    return {
        "score": total,
        "verdict": verdict,
        "rules": [{"rule": r[0], "points": r[1], "max": r[2], "reason": r[3]}
                  for r in rules],
    }


# --------------------------------------------------------------------------
# Store - players, bets and settled rounds in SQLite (stdlib)
# --------------------------------------------------------------------------

class Store:
    def __init__(self, path):
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self._lock, self.db:
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS players (
                    session_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    balance INTEGER NOT NULL,
                    score INTEGER NOT NULL DEFAULT 0,
                    wins INTEGER NOT NULL DEFAULT 0,
                    losses INTEGER NOT NULL DEFAULT 0,
                    pushes INTEGER NOT NULL DEFAULT 0,
                    streak INTEGER NOT NULL DEFAULT 0,
                    best_streak INTEGER NOT NULL DEFAULT 0,
                    last_faucet REAL NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rounds (
                    pool TEXT NOT NULL,
                    round_id INTEGER NOT NULL,
                    start_price REAL,
                    end_price REAL,
                    result TEXT,
                    up_total INTEGER NOT NULL DEFAULT 0,
                    down_total INTEGER NOT NULL DEFAULT 0,
                    settled_at TEXT,
                    PRIMARY KEY (pool, round_id)
                );
                CREATE TABLE IF NOT EXISTS bets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    pool TEXT NOT NULL,
                    round_id INTEGER NOT NULL,
                    side TEXT NOT NULL,
                    amount INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'open',
                    payout INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    settled_at TEXT
                );
                CREATE TABLE IF NOT EXISTS markets (
                    address TEXT PRIMARY KEY,
                    name TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_bets_round
                    ON bets (pool, round_id);
                CREATE INDEX IF NOT EXISTS idx_bets_session
                    ON bets (session_id);
            """)

    def get_or_create_player(self, session_id):
        with self._lock, self.db:
            row = self.db.execute(
                "SELECT * FROM players WHERE session_id = ?",
                (session_id,)).fetchone()
            if row is None:
                name = "Player-" + session_id[:4].upper()
                self.db.execute(
                    "INSERT INTO players (session_id, name, balance, "
                    "created_at) VALUES (?, ?, ?, ?)",
                    (session_id, name, START_BALANCE, iso(utcnow())))
                row = self.db.execute(
                    "SELECT * FROM players WHERE session_id = ?",
                    (session_id,)).fetchone()
            return dict(row)

    def set_name(self, session_id, name):
        with self._lock, self.db:
            self.db.execute(
                "UPDATE players SET name = ? WHERE session_id = ?",
                (name, session_id))

    def faucet(self, session_id):
        """Top up a broke player: +1000 when balance < 200, 1 h cooldown."""
        now = time.time()
        with self._lock, self.db:
            row = self.db.execute(
                "SELECT balance, last_faucet FROM players "
                "WHERE session_id = ?", (session_id,)).fetchone()
            if row is None:
                return None, "no player"
            if row["balance"] >= 200:
                return None, "balance still healthy - faucet is for broke players"
            if now - row["last_faucet"] < 3600:
                return None, "faucet already used in the last hour"
            self.db.execute(
                "UPDATE players SET balance = balance + 1000, "
                "last_faucet = ? WHERE session_id = ?", (now, session_id))
            return 1000, None

    def place_bet(self, session_id, pool, round_id, side, amount):
        with self._lock, self.db:
            row = self.db.execute(
                "SELECT balance FROM players WHERE session_id = ?",
                (session_id,)).fetchone()
            if row is None:
                return None, "no player"
            if amount > row["balance"]:
                return None, "insufficient play credits"
            self.db.execute(
                "UPDATE players SET balance = balance - ? "
                "WHERE session_id = ?", (amount, session_id))
            cur = self.db.execute(
                "INSERT INTO bets (session_id, pool, round_id, side, "
                "amount, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (session_id, pool, round_id, side, amount, iso(utcnow())))
            return cur.lastrowid, None

    def round_totals(self, pool, round_id):
        with self._lock:
            rows = self.db.execute(
                "SELECT side, COALESCE(SUM(amount), 0) AS total FROM bets "
                "WHERE pool = ? AND round_id = ? GROUP BY side",
                (pool, round_id)).fetchall()
        totals = {"UP": 0, "DOWN": 0}
        for r in rows:
            totals[r["side"]] = r["total"]
        return totals

    def my_bets(self, session_id, pool=None, round_id=None, limit=20):
        q = "SELECT * FROM bets WHERE session_id = ?"
        args = [session_id]
        if pool is not None:
            q += " AND pool = ?"
            args.append(pool)
        if round_id is not None:
            q += " AND round_id = ?"
            args.append(round_id)
        q += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with self._lock:
            return [dict(r) for r in self.db.execute(q, args).fetchall()]

    def ensure_round(self, pool, round_id, start_price):
        with self._lock, self.db:
            self.db.execute(
                "INSERT OR IGNORE INTO rounds (pool, round_id, start_price) "
                "VALUES (?, ?, ?)", (pool, round_id, start_price))

    def get_round(self, pool, round_id):
        with self._lock:
            row = self.db.execute(
                "SELECT * FROM rounds WHERE pool = ? AND round_id = ?",
                (pool, round_id)).fetchone()
            return dict(row) if row else None

    def settle_round(self, pool, round_id, end_price):
        """Settle every open bet on a round. Returns a summary dict."""
        with self._lock, self.db:
            rnd = self.db.execute(
                "SELECT * FROM rounds WHERE pool = ? AND round_id = ?",
                (pool, round_id)).fetchone()
            if rnd is None or rnd["result"] is not None:
                return None
            start_price = rnd["start_price"]
            if end_price is None or start_price is None:
                result = "VOID"
            elif end_price > start_price:
                result = "UP"
            elif end_price < start_price:
                result = "DOWN"
            else:
                result = "PUSH"
            bets = self.db.execute(
                "SELECT * FROM bets WHERE pool = ? AND round_id = ? "
                "AND status = 'open'", (pool, round_id)).fetchall()
            up_total = sum(b["amount"] for b in bets if b["side"] == "UP")
            down_total = sum(b["amount"] for b in bets if b["side"] == "DOWN")
            total = up_total + down_total
            now_iso = iso(utcnow())
            paid_out = 0
            for b in bets:
                stake = b["amount"]
                if result in ("PUSH", "VOID"):
                    payout, status = stake, "refunded"
                elif b["side"] == result:
                    win_total = up_total if result == "UP" else down_total
                    lose_total = total - win_total
                    if lose_total == 0:
                        # one-sided round: the house covers a fixed price
                        payout = int(stake * HOUSE_MULTIPLIER)
                    else:
                        payout = int(stake * total / win_total)
                    status = "won"
                else:
                    payout, status = 0, "lost"
                paid_out += payout
                self.db.execute(
                    "UPDATE bets SET status = ?, payout = ?, settled_at = ? "
                    "WHERE id = ?", (status, payout, now_iso, b["id"]))
                if payout:
                    self.db.execute(
                        "UPDATE players SET balance = balance + ? "
                        "WHERE session_id = ?", (payout, b["session_id"]))
                if status == "won":
                    profit = payout - stake
                    self.db.execute(
                        "UPDATE players SET wins = wins + 1, "
                        "streak = streak + 1, "
                        "best_streak = MAX(best_streak, streak + 1), "
                        "score = score + ? + 10 WHERE session_id = ?",
                        (max(profit, 0), b["session_id"]))
                elif status == "lost":
                    self.db.execute(
                        "UPDATE players SET losses = losses + 1, streak = 0 "
                        "WHERE session_id = ?", (b["session_id"],))
                elif status == "refunded":
                    self.db.execute(
                        "UPDATE players SET pushes = pushes + 1 "
                        "WHERE session_id = ?", (b["session_id"],))
            self.db.execute(
                "UPDATE rounds SET end_price = ?, result = ?, up_total = ?, "
                "down_total = ?, settled_at = ? WHERE pool = ? AND "
                "round_id = ?",
                (end_price, result, up_total, down_total, now_iso,
                 pool, round_id))
            return {"pool": pool, "round_id": round_id,
                    "start_price": start_price, "end_price": end_price,
                    "result": result, "up_total": up_total,
                    "down_total": down_total, "bets": len(bets),
                    "paid_out": paid_out}

    def stale_open_rounds(self, before_round_id):
        """Rounds from an earlier process that never settled.

        Returns [(pool, round_id)] with no result and round_id older
        than the given one. Their bets are still 'open' with stakes
        deducted, so the caller should VOID-refund them at startup.
        """
        with self._lock:
            rows = self.db.execute(
                "SELECT pool, round_id FROM rounds WHERE result IS NULL "
                "AND round_id < ? ORDER BY round_id", (before_round_id,)
            ).fetchall()
            return [(r["pool"], r["round_id"]) for r in rows]

    def leaderboard(self, limit=15):
        with self._lock:
            rows = self.db.execute(
                "SELECT name, balance, score, wins, losses, pushes, "
                "best_streak FROM players ORDER BY score DESC, "
                "balance DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]

    def recent_rounds(self, limit=20):
        with self._lock:
            rows = self.db.execute(
                "SELECT r.*, p.name AS pool_name FROM rounds r "
                "LEFT JOIN (SELECT address, name FROM markets) p "
                "ON p.address = r.pool WHERE r.result IS NOT NULL "
                "ORDER BY r.settled_at DESC LIMIT ?", (limit,)).fetchall()
            return [dict(r) for r in rows]

    def save_market_names(self, markets):
        with self._lock, self.db:
            for m in markets:
                self.db.execute(
                    "INSERT OR REPLACE INTO markets (address, name) "
                    "VALUES (?, ?)", (m["address"], m["name"]))


# --------------------------------------------------------------------------
# Game engine - market polling and the round lifecycle
# --------------------------------------------------------------------------

class Market:
    def __init__(self, item):
        a = item.get("attributes", {})
        rel = item.get("relationships", {})
        self.address = a.get("address", "")
        self.name = a.get("name", "?")
        self.dex = (rel.get("dex", {}).get("data") or {}).get("id", "")
        self.metrics = pool_metrics(item)
        self.price = self.metrics["price_usd"]
        self.history = []            # [(epoch, price)] oldest first
        self.trend = None            # (recent_vol, prev_vol) from hourly OHLCV
        self.prev_liquidity = None   # liquidity at the previous signal pass
        self.signal = None
        self.last_poll = 0.0
        self.last_trend_at = 0.0
        self.last_signal_at = 0.0
        self.current_round_id = None
        self.failed_polls = 0

    def record_price(self, price):
        now = time.time()
        self.price = price
        self.history.append((now, price))
        cutoff = now - 3600
        while self.history and self.history[0][0] < cutoff:
            self.history.pop(0)


class Game:
    def __init__(self, api, store):
        self.api = api
        self.store = store
        self.markets = []
        self.lock = threading.Lock()
        self.started_at = time.time()
        self.last_settlements = []

    # -- market discovery -------------------------------------------------

    def discover_markets(self):
        """Pick the tracked pools: liquid, actively traded Solana pools."""
        items = []
        for path in (f"/networks/{NETWORK}/trending_pools",
                     f"/networks/{NETWORK}/new_pools"):
            doc = self.api.get(path)
            if doc:
                items.extend(doc.get("data", []))
            if len(items) >= 20:
                break
        best = {}
        for item in items:
            m = pool_metrics(item)
            addr = item.get("attributes", {}).get("address", "")
            if not addr or m["price_usd"] <= 0:
                continue
            if m["liquidity_usd"] < MIN_LIQUIDITY_USD:
                continue
            if m["volume_h24_usd"] < MIN_VOLUME_H24_USD:
                continue
            if addr not in best or \
                    m["volume_h24_usd"] > best[addr][1]["volume_h24_usd"]:
                best[addr] = (item, m)
        ranked = sorted(best.values(),
                        key=lambda t: t[1]["volume_h24_usd"], reverse=True)
        chosen = [Market(item) for item, _ in ranked[:MARKET_COUNT]]
        return chosen

    def seed_history(self, market):
        """Seed the sparkline with the last hour of minute OHLCV closes."""
        doc = self.api.get(
            f"/networks/{NETWORK}/pools/{market.address}/ohlcv/minute",
            {"aggregate": 1, "limit": 60})
        if not doc:
            return
        rows = (doc.get("data", {}).get("attributes", {}) or {}).get(
            "ohlcv_list") or []
        points = []
        for r in rows:
            if isinstance(r, list) and len(r) >= 5:
                points.append((fnum(r[0]), fnum(r[4])))
        points.sort()
        now = time.time()
        market.history = [(t, p) for t, p in points if p > 0][-60:]
        if market.history:
            market.price = market.history[-1][1]
        market.last_poll = now

    def fetch_trend(self, market):
        """Hourly-OHLCV volume trend: last 3 hours vs the 3 before."""
        doc = self.api.get(
            f"/networks/{NETWORK}/pools/{market.address}/ohlcv/hour",
            {"aggregate": 1, "limit": 12})
        if not doc:
            return None
        rows = (doc.get("data", {}).get("attributes", {}) or {}).get(
            "ohlcv_list") or []
        vols = [fnum(r[5]) for r in rows
                if isinstance(r, list) and len(r) >= 6]
        if len(vols) < 2:
            return None
        return (sum(vols[:3]), sum(vols[3:6]))

    # -- polling ----------------------------------------------------------

    def poll_market(self, market):
        doc = self.api.get(f"/networks/{NETWORK}/pools/{market.address}")
        now = time.time()
        if not doc or not doc.get("data"):
            market.failed_polls += 1
            return
        item = doc["data"]
        market.metrics = pool_metrics(item)
        if market.metrics["price_usd"] > 0:
            market.record_price(market.metrics["price_usd"])
        market.last_poll = now
        market.failed_polls = 0
        # signals: trend call is expensive, refresh it on a slow cadence
        if now - market.last_trend_at > 900:
            trend = self.fetch_trend(market)
            if trend is not None:
                market.trend = trend
            market.last_trend_at = now
        if now - market.last_signal_at > 60:
            market.signal = score_pool(market.metrics, market.trend,
                                       market.prev_liquidity)
            market.prev_liquidity = market.metrics["liquidity_usd"]
            market.last_signal_at = now

    # -- rounds -----------------------------------------------------------

    @staticmethod
    def round_id_now():
        return int(time.time() // ROUND_SECONDS)

    @staticmethod
    def round_window(round_id):
        start = round_id * ROUND_SECONDS
        return start, start + ROUND_SECONDS

    def tick_rounds(self):
        """Open rounds, lock start prices, settle finished rounds."""
        rid = self.round_id_now()
        for market in self.markets:
            if market.price is None or market.price <= 0:
                continue
            if market.current_round_id is None:
                market.current_round_id = rid
                self.store.ensure_round(market.address, rid, market.price)
            elif rid > market.current_round_id:
                # settle every round that has fully elapsed
                for old in range(market.current_round_id, rid):
                    summary = self.store.settle_round(
                        market.address, old, market.price)
                    if summary:
                        self.last_settlements.append(summary)
                        self.last_settlements = self.last_settlements[-30:]
                market.current_round_id = rid
                self.store.ensure_round(market.address, rid, market.price)

    def betting_open(self, round_id):
        start, end = self.round_window(round_id)
        close_at = start + ROUND_SECONDS * BET_CLOSE_FRACTION
        return time.time() < close_at

    # -- background loop ----------------------------------------------------

    def run(self):
        while not self.markets:
            try:
                self.markets = self.discover_markets()
            except Exception as e:  # discovery must never kill the server
                print(f"market discovery failed: {e}")
            if not self.markets:
                print("no markets yet - retrying discovery in 20 s")
                time.sleep(20)
        self.store.save_market_names(
            [{"address": m.address, "name": m.name} for m in self.markets])
        # Restart recovery: rounds a previous process left unsettled
        # (elapsed while the server was down) can never get an honest
        # end price - VOID them so open stakes are refunded, not lost.
        stale = self.store.stale_open_rounds(self.round_id_now())
        for pool, rid in stale:
            summary = self.store.settle_round(pool, rid, None)
            if summary and summary["bets"]:
                print(f"recovered stale round {pool[:8]}.. #{rid}: "
                      f"VOID, refunded {summary['bets']} bet(s)")
        for m in self.markets:
            try:
                self.seed_history(m)
                m.signal = score_pool(m.metrics, None, None)
            except Exception as e:
                print(f"seed failed for {m.name}: {e}")
        print(f"tracking {len(self.markets)} markets: "
              + ", ".join(m.name for m in self.markets))
        idx = 0
        while True:
            try:
                market = self.markets[idx % len(self.markets)]
                idx += 1
                self.poll_market(market)
                with self.lock:
                    self.tick_rounds()
            except Exception as e:  # one bad pass must not kill the loop
                print(f"poll loop error: {e}")
                time.sleep(2)

    # -- views --------------------------------------------------------------

    def market_view(self, market, session_id):
        rid = self.round_id_now()
        start, end = self.round_window(rid)
        rnd = self.store.get_round(market.address, rid)
        totals = self.store.round_totals(market.address, rid)
        up, down = totals["UP"], totals["DOWN"]
        total = up + down

        def mult(side_total):
            if side_total == 0:
                return None
            if total - side_total == 0:
                # only this side has bets: the house price applies
                return HOUSE_MULTIPLIER
            return round(total / side_total, 2)

        prev = self.store.get_round(market.address, rid - 1)
        hist = market.history[-90:]
        return {
            "pool": market.address,
            "name": market.name,
            "dex": market.dex,
            "price": market.price,
            "price_history": [[round(t), p] for t, p in hist],
            "liquidity_usd": market.metrics["liquidity_usd"],
            "volume_h24_usd": market.metrics["volume_h24_usd"],
            "price_change_h24_pct": market.metrics["price_change_h24_pct"],
            "signal": market.signal,
            "round": {
                "id": rid,
                "starts_at": start,
                "ends_at": end,
                "betting_closes_at": start + int(
                    ROUND_SECONDS * BET_CLOSE_FRACTION),
                "betting_open": self.betting_open(rid),
                "start_price": rnd["start_price"] if rnd else market.price,
                "up_total": up,
                "down_total": down,
                "up_multiplier": mult(up),
                "down_multiplier": mult(down),
                "my_bets": self.store.my_bets(
                    session_id, pool=market.address, round_id=rid, limit=10),
            },
            "last_round": ({
                "id": prev["round_id"],
                "start_price": prev["start_price"],
                "end_price": prev["end_price"],
                "result": prev["result"],
                "up_total": prev["up_total"],
                "down_total": prev["down_total"],
            } if prev and prev["result"] else None),
            "last_poll_age_s": round(time.time() - market.last_poll, 1)
            if market.last_poll else None,
        }

    def state_view(self, session_id):
        player = self.store.get_or_create_player(session_id)
        return {
            "now": time.time(),
            "round_seconds": ROUND_SECONDS,
            "house_multiplier": HOUSE_MULTIPLIER,
            "player": player,
            "markets": [self.market_view(m, session_id)
                        for m in self.markets],
            "leaderboard": self.store.leaderboard(),
            "history": self.store.recent_rounds(15),
            "my_recent_bets": self.store.my_bets(session_id, limit=15),
            "api_calls": self.api.calls,
            "markets_live": len(self.markets) > 0,
        }


# --------------------------------------------------------------------------
# HTTP layer
# --------------------------------------------------------------------------

GAME = None  # set in main()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass  # keep the console clean

    # -- plumbing -----------------------------------------------------------

    def session_id(self):
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        morsel = cookie.get("fmf_session")
        if morsel and morsel.value:
            return morsel.value, False
        return secrets.token_hex(16), True

    def send_json(self, obj, status=200, new_session=None):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if new_session:
            self.send_header(
                "Set-Cookie",
                f"fmf_session={new_session}; Path=/; Max-Age=2592000; "
                "SameSite=Lax")
        self.end_headers()
        self.wfile.write(body)

    def read_body(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length == 0:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode())
        except (ValueError, UnicodeDecodeError):
            return {}

    # -- routes -------------------------------------------------------------

    def do_GET(self):
        sid, is_new = self.session_id()
        new_cookie = sid if is_new else None
        try:
            if self.path in ("/", "/index.html"):
                body = INDEX_FILE.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                if new_cookie:
                    self.send_header(
                        "Set-Cookie",
                        f"fmf_session={new_cookie}; Path=/; "
                        "Max-Age=2592000; SameSite=Lax")
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/api/state":
                with GAME.lock:
                    view = GAME.state_view(sid)
                self.send_json(view, new_session=new_cookie)
            elif self.path == "/api/leaderboard":
                self.send_json({"leaderboard": GAME.store.leaderboard()},
                               new_session=new_cookie)
            elif self.path == "/api/history":
                self.send_json({
                    "history": GAME.store.recent_rounds(25),
                    "my_bets": GAME.store.my_bets(sid, limit=25),
                }, new_session=new_cookie)
            elif self.path == "/healthz":
                self.send_json({"ok": True, "markets": len(GAME.markets),
                                "round_seconds": ROUND_SECONDS})
            else:
                self.send_json({"error": "not found"}, status=404)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            try:
                self.send_json({"error": str(e)}, status=500)
            except Exception:
                pass

    def do_POST(self):
        sid, is_new = self.session_id()
        new_cookie = sid if is_new else None
        GAME.store.get_or_create_player(sid)
        body = self.read_body()
        try:
            if self.path == "/api/bet":
                pool = str(body.get("pool", ""))
                side = str(body.get("side", "")).upper()
                amount = inum(body.get("amount"))
                market = next((m for m in GAME.markets
                               if m.address == pool), None)
                if market is None:
                    return self.send_json(
                        {"error": "unknown market"}, status=400,
                        new_session=new_cookie)
                if side not in ("UP", "DOWN"):
                    return self.send_json(
                        {"error": "side must be UP or DOWN"}, status=400,
                        new_session=new_cookie)
                if amount < 1:
                    return self.send_json(
                        {"error": "amount must be at least 1 credit"},
                        status=400, new_session=new_cookie)
                rid = GAME.round_id_now()
                if not GAME.betting_open(rid):
                    return self.send_json(
                        {"error": "betting is closed for this round"},
                        status=400, new_session=new_cookie)
                rnd = GAME.store.get_round(pool, rid)
                if rnd is None and market.price and market.price > 0:
                    # The poll loop may not have ticked yet in the
                    # first moments of a round; open it lazily with
                    # the market's latest price (the same price the
                    # tick would lock) instead of bouncing the bet.
                    GAME.store.ensure_round(pool, rid, market.price)
                    rnd = GAME.store.get_round(pool, rid)
                if rnd is None or rnd["start_price"] is None:
                    return self.send_json(
                        {"error": "round not open yet - try again in a "
                                  "second"}, status=409,
                        new_session=new_cookie)
                bet_id, err = GAME.store.place_bet(sid, pool, rid, side,
                                                   amount)
                if err:
                    return self.send_json({"error": err}, status=400,
                                          new_session=new_cookie)
                return self.send_json({"ok": True, "bet_id": bet_id},
                                      new_session=new_cookie)
            if self.path == "/api/name":
                name = str(body.get("name", "")).strip()[:24]
                if not name:
                    return self.send_json({"error": "name is empty"},
                                          status=400,
                                          new_session=new_cookie)
                GAME.store.set_name(sid, name)
                return self.send_json({"ok": True, "name": name},
                                      new_session=new_cookie)
            if self.path == "/api/faucet":
                amount, err = GAME.store.faucet(sid)
                if err:
                    return self.send_json({"error": err}, status=400,
                                          new_session=new_cookie)
                return self.send_json({"ok": True, "granted": amount},
                                      new_session=new_cookie)
            return self.send_json({"error": "not found"}, status=404)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            try:
                self.send_json({"error": str(e)}, status=500)
            except Exception:
                pass


def main():
    global GAME
    # stdout is block-buffered when redirected to a file; line-buffer
    # it so startup/recovery log lines actually appear in real time.
    try:
        sys.stdout.reconfigure(line_buffering=True)
    except Exception:
        pass
    api = Api()
    store = Store(DB_FILE)
    GAME = Game(api, store)
    thread = threading.Thread(target=GAME.run, daemon=True)
    thread.start()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Five-Minute Forecast on http://localhost:{PORT} "
          f"(rounds: {ROUND_SECONDS}s, play credits only)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nstopped")


if __name__ == "__main__":
    main()
