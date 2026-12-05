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

## Day 2 — 5 Dec 2026 (evening): soak test, two engine fixes, UI polish

**Soak test (all against live GeckoTerminal data):**

- Unit suite for the store (29 checks): two-sided parimutuel split,
  one-sided 1.9× house payout, tie and VOID refunds (missing end price
  and missing start price), payout truncation never over-pays the pool,
  win-streak/best-streak accounting, score = profit + 10, faucet rules
  (healthy-balance rejection, +1,000 when broke, 1 h cooldown),
  insufficient-balance rejection, settle idempotency. **All passed.**
- Live soak at `ROUND_SECONDS=20`, scripted cookie-session players:
  two-sided round settled with exact parimutuel payouts (verified to
  the credit against balances); a one-sided round displayed and paid
  the 1.9× house price; bets placed after the 70% close were rejected
  (HTTP 400); two rounds came out PUSH on unchanged polled prices and
  refunded in full; faucet flow verified end-to-end (+1,000 at
  balance 100, rejected when healthy). **All passed.**
- Restart test: server killed mid-round, restarted after the round
  elapsed — the stale round's 900-credit bet was VOID-refunded exactly
  once (balance reconciled in SQLite), player identity, balances and
  the leaderboard survived the restart. **Passed.**
- Real-length stint at `ROUND_SECONDS=300`: round id wall-clock
  aligned, `betting_closes_at = start + 210 s`, bet accepted early in
  the round, bet rejected after the close, round settled at the
  boundary (ZEC/SOL 760.44 → 773.24 = UP) with exact payout math.
  **Passed.**

**Bugs found by the soak and fixed:**

1. **Stale rounds lost stakes on restart.** Rounds left unsettled by a
   previous process kept their bets "open" forever — stakes stayed
   deducted. Fix: at startup the engine VOID-refunds every elapsed
   unsettled round (`Store.stale_open_rounds` + settle with no end
   price); a round still in progress keeps its locked start price and
   settles normally. Covered by a unit test and the live restart test.
2. **Bet could 409 in the first second of a round.** The bet handler
   rejected bets until the poll loop's next tick created the round
   row, even though betting was open. Fix: the handler now opens the
   round lazily with the market's latest price — the same price the
   tick would lock (INSERT OR IGNORE, first writer wins).
3. Minor: stdout is now line-buffered so startup/recovery log lines
   appear in real time when output is redirected to a file.

**UI polish (presentation only — no rule or payout changes):**

- Per-card phase badge (● BETTING OPEN / ◐ BETTING CLOSED) computed
  client-side from the server's `betting_closes_at`, so the UI flips
  at exactly 70% without waiting for a refresh; bet buttons disable
  at the same moment; the round progress bar turns gold and carries a
  70% tick; countdown now reads "betting closes in m:ss · settles in
  m:ss".
- Pool-split bar (UP/DOWN share of the pool) with percentages, pool
  total, and a "this round" price delta vs the locked start price on
  every card.
- Signals panel: score bar next to the WATCH/SKIP badge and each of
  the 7 rules as a row with its own points bar and reason; an opened
  "why this score?" panel stays open across the 2.5 s re-renders.
- A card flashes when its round settles (the day-2 "round-end flash"
  item from the day-1 list).

**Submission copy:** `SUBMISSION.md` drafted — project name, one-liner,
description, how-it-works, CoinGecko/GeckoTerminal usage, tech notes,
and the demo-video shot list. Registration/submission on
hackathons.solana.com remains the owner's account step (deadline
Wed 9 Dec 04:00 WIB).

## Left for day 3

- Day 3 (7 Dec): demo video (≤ 3 min) with the existing pipeline,
  following the shot list in `SUBMISSION.md`. Optional if time
  allows: market rotation if a tracked pool dies, bigger
  price-history window. (UI polish, the long soak, and the 300 s
  stint from this list were completed on day 2 — see above.)
- Day 4 (8 Dec): buffer, submit on hackathons.solana.com during WIB
  daytime (repo + demo video links; live-demo link if hosting cooperates).
  Registration/submission is Idan's account step.
- Kill criterion (from scoping): if the round engine + settlement were
  not demonstrably working end-to-end by end of 7 Dec, do not submit.
  Day-1 status: engine + settlement verified working on 5 Dec.
