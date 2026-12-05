# Hackathon Submission — Five-Minute Forecast

Solana Perps & Prediction Markets Hackathon · main track
Submission fields for hackathons.solana.com (registration/submission is
done by the project owner from his own account).

---

## Project name

**Five-Minute Forecast**

## One-liner

A live 5-minute UP/DOWN prediction terminal for real Solana DEX pools —
real prices, real pool data, play credits instead of real money.

## Description

Five-Minute Forecast turns live Solana pool data into a fast, readable
prediction game. Every 5 minutes a new round opens on each tracked pool:
the round locks the pool's **real price** at the start, players stake
play credits on UP or DOWN, betting closes 70% through the round, and at
the boundary the round settles automatically against the pool's real
price.

Payouts are **parimutuel** — winners split the losing side's pool in
proportion to their stake, so the multiplier moves with the crowd. If
only one side has bets and it wins, the "house" pays a fixed 1.9× (play
credits are free; the house is a faucet, not a business). An exact tie
refunds everyone. Players get a persistent identity (cookie session), a
score (profit + 10 per win), win streaks, a broke-player faucet, and a
SQLite-backed leaderboard that survives restarts.

Each market card also shows a **Scout signal**: a WATCH/SKIP score with
per-rule reasons from LongTail Scout's published 7-rule scoring (pool
age, liquidity, 24h volume, volume trend, buy/sell balance, liquidity
change, FDV sanity), computed live from the same pool data — research
colour that teaches players *why* a pool might be worth a closer look.

**Play credits only — by design.** There is no wallet, no signing, no
swap and no real money anywhere in the code. The point is the market
design, the live data pipeline and the game loop: the same loop a real
prediction product runs, with the money risk removed so anyone can play
it, judge it, and learn from it.

## How it works

1. **Discover** — the server scans Solana trending/new pools on the
   CoinGecko onchain API and keeps liquid, actively traded ones
   (≥ $100k liquidity, ≥ $100k 24h volume; top 4 by volume).
2. **Poll** — each pool's real price is polled on a paced cadence and
   kept as an in-memory price history (seeded with the last hour of
   minute OHLCV), drawn as a sparkline with the round-start price marked.
3. **Round** — rounds are wall-clock aligned (`now / 300s`). The start
   price locks at round open; bets are accepted until 70% through.
4. **Settle** — at the boundary the round settles against the latest
   real price: UP if it rose, DOWN if it fell, PUSH (full refund) on an
   exact tie. Settlement, payouts, score and streaks are written to
   SQLite in one transaction.
5. **Recover** — if the server restarts, rounds that elapsed while it
   was down are VOID-refunded at startup, so no stake is ever silently
   lost; a round still in progress keeps its original locked start
   price and settles normally.

## How CoinGecko / GeckoTerminal data is used

All market data comes from the **CoinGecko onchain API via
GeckoTerminal's public keyless endpoints** (the Pro base + API key is
used automatically if `COINGECKO_API_KEY` is set):

- `GET /networks/solana/trending_pools` and `/new_pools` — market
  discovery and pool metrics (price, liquidity, volume, transactions).
- `GET /networks/solana/pools/{address}` — live price polling that
  drives round start/end prices and the sparklines.
- `GET /networks/solana/pools/{address}/ohlcv/minute` — seeds the
  price history so a fresh server shows a real chart immediately.
- `GET /networks/solana/pools/{address}/ohlcv/hour` — the volume-trend
  rule in the Scout signal (last 3 h vs the 3 h before).

The client reuses LongTail Scout's data discipline: ≥ 1.2 s pacing on
the public tier and exponential backoff on 429/5xx, so a rate limit
degrades the feed instead of killing the game.

## Tech notes

- **Python 3 standard library only** — server, API client, round
  engine, SQLite store and HTTP API are all in one `server.py`
  (~1,100 lines); the UI is a single dependency-free `index.html`.
  No installs, no build step: `python3 server.py`.
- Rounds are configurable (`ROUND_SECONDS`, default 300) which made
  the engine testable at 20 s rounds during development.
- Verified by an automated soak suite: unit tests for payout math
  (parimutuel split, one-sided 1.9×, tie/void refunds, streak and
  score accounting, faucet rules) plus live end-to-end rounds against
  real pools, bet-close enforcement at 70%, restart persistence, and
  stale-round refund recovery.

## Links

- Repo: https://github.com/0xidan/solana-5m-predict
- Demo video: *(link added once recorded — see shot list below)*
- Live demo: run locally, `python3 server.py` → http://localhost:8765

## Demo video shot list (≤ 3 min)

1. **Cold open (0:00–0:15)** — terminal loading: four live Solana pool
   cards appear with real prices and sparklines. Voice/text: "Every
   five minutes, a new prediction round on real Solana pools."
2. **A round, live (0:15–0:50)** — zoom one card: round-start price
   locks, countdown runs, pool-split bar and multipliers move as bets
   land on UP and DOWN. Place a bet on camera.
3. **Betting closes (0:50–1:05)** — at 70% the phase badge flips to
   BETTING CLOSED, buttons disable, the last 30% is pure suspense.
4. **Settlement (1:05–1:30)** — boundary hits: card flashes, result
   lands, payout math shown (winners split the losing pool), balance
   and streak update, round appears in settlement history.
5. **Signals (1:30–2:00)** — open a Scout signal: WATCH badge, score
   bar, and the seven rule-by-rule reasons. "The same scoring as
   LongTail Scout, computed live."
6. **Leaderboard + faucet (2:00–2:25)** — leaderboard standings, a
   broke player claiming the faucet and jumping back in.
7. **Close (2:25–3:00)** — the design boundary on screen: "No wallet.
   No signing. No real money. Just the market loop, live on Solana
   data." Repo URL.
