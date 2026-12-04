# BUILD LOG — Five-Minute Forecast (solana-5m-predict)

Solana Perps & Prediction Markets Hackathon, main track.
Deadline: Wed 9 Dec 04:00 WIB. Everything below was built during the
hackathon window.

## Day 1 — 5 Dec 2026: data layer + round engine + settlement + UI v1

**Built end-to-end:**

- `server.py` (Python stdlib only): GeckoTerminal/CoinGecko onchain API
  client with LongTail Scout's pacing (≥1.2 s public tier) and 429/5xx
  backoff; market discovery (trending/new pools filtered to ≥ $100k
  liquidity and ≥ $100k 24h volume, top 4 by volume); per-pool price
  polling with an in-memory price history seeded from minute OHLCV;
  LongTail Scout's 7-rule WATCH/SKIP scoring computed live per pool
  (hourly-OHLCV volume trend refreshed on a 15 min cadence).
- Round engine: wall-clock-aligned rounds (`ROUND_SECONDS`, default 300),
  start price locked at round open, betting closes 70% through the round,
  settlement at the boundary against the latest real pool price.
  Parimutuel payouts (winners split the losing pool); one-sided rounds
  pay a fixed 1.9× house price; exact ties and void rounds refund.
- Players: cookie sessions, 1,000 starting play credits, faucet top-up
  for broke players, score = profit + 10 per win, win streaks, persistent
  leaderboard — all in SQLite (`data/game.db`).
- `index.html`: one page, no build step, no external assets. Live round
  countdowns, canvas sparklines with the round-start price marked,
  UP/DOWN bet buttons with stake chips, estimated multipliers, open bets,
  last-round results, Scout signal badges with per-rule reasons,
  leaderboard, settlement history, my-bets feed.
- No wallet, signing, swap or real-money code anywhere — play credits
  only, as a hard design boundary.

**Tests run (5 Dec):**

1. Live end-to-end, `ROUND_SECONDS=20 PORT=8791 python3 server.py`:
   - Discovery picked 4 real markets (ZEC/SOL, TRUMP/USDC, Pois/SOL,
     STONK/SOL), sparklines seeded with 60 points each, signals scored
     WATCH 72–76/100.
   - Placed two real bets via the HTTP API (25 UP on ZEC/SOL, 25 DOWN on
     TRUMP/USDC). Both settled at the round boundary: ZEC round was a
     PUSH (start == end polled price) → full 25 refund; TRUMP round
     settled UP → DOWN bet lost, payout 0. Balance 1000 → 975 exactly as
     expected; score/W-L-P counters and the settlement history (all 4
     markets) recorded correctly. **Passed.**
2. Payout-math unit tests against an isolated store (all passed):
   - Two-sided parimutuel: 100 UP vs 50 DOWN, price rises → winner
     receives 150 (stake × total/winning side), loser loses stake,
     score +60 (50 profit + 10).
   - One-sided round: lone 100 DOWN bet wins → 190 paid (house 1.9×).
   - Tie: stake refunded in full, push counted.

**Known day-1 simplifications** (also in the README): start/end prices
come from the polling feed so they can be a few seconds stale at the
boundary; a round in progress at server start locks its start price at
first sight; the tracked pool set is chosen at startup and not rotated.

## Left for days 2–3

- Day 2 (6 Dec): UI polish pass, check 3–5 concurrent markets under the
  public rate limit over a longer soak, market rotation if a pool dies,
  bigger price-history window, sound-free round-end flash on the page.
- Day 3 (7 Dec): hardening + soak test at the real 300 s round length,
  demo video (≤ 3 min) with the existing pipeline, submission copy
  (what was built this week, why Solana, how it works).
- Day 4 (8 Dec): buffer, submit on hackathons.solana.com during WIB
  daytime (repo + demo video links; live-demo link if hosting cooperates).
  Registration/submission is Idan's account step.
- Kill criterion (from scoping): if the round engine + settlement were
  not demonstrably working end-to-end by end of 7 Dec, do not submit.
  Day-1 status: engine + settlement verified working on 5 Dec.
