# Five-Minute Forecast — a Solana 5-minute prediction terminal (play credits only)

A live prediction-market game/terminal for Solana memecoin pools. Every
5 minutes a new round opens on each tracked pool: the round locks the pool's
**real price** at the start, players stake **play credits** on UP or DOWN,
and the round settles automatically against the pool's real price at the end.

Built for the Solana Perps & Prediction Markets Hackathon (main track).
Everything in this repo was built during the hackathon week.

## Play credits only — by design

There is **no wallet, no signing, no swap, and no real money anywhere in
this code**. Credits are minted by the server, balances live in a local
SQLite file, and a broke player refills from a faucet. The point is the
market design, the live data, and the game loop — the same loop a real
prediction product runs, with the money risk removed so anyone can play.

## How it works

- **Markets** — the server discovers liquid, actively traded Solana pools
  (≥ $100k liquidity, ≥ $100k 24h volume) from the CoinGecko onchain API
  via GeckoTerminal's public keyless endpoints, and tracks the top few.
- **Rounds** — rounds are aligned to the wall clock (round = `now / 300s`).
  The start price locks from the live feed when the round opens; betting
  closes 70% through the round; at the boundary the round settles against
  the latest real pool price. UP wins if the price rose, DOWN if it fell,
  an exact tie refunds everyone.
- **Payouts** — parimutuel: winners split the losing side's pool in
  proportion to their stake, so the multiplier moves with the crowd. If
  only one side has bets and it wins, the "house" pays a fixed 1.9×
  (play credits are free — the house is a faucet, not a business).
- **Score** — wins add your profit + 10 to your score, streaks are tracked,
  and a persistent leaderboard (SQLite) ranks every player who has played
  from this server.
- **Scout signals** — each market card shows a WATCH/SKIP score from
  LongTail Scout's published 7-rule scoring (age, liquidity, 24h volume,
  volume trend, buy/sell balance, liquidity change, FDV sanity), computed
  live from the same pool data. It is research colour — a reason to look
  closer at a pool, not a betting recommendation.
- **Data discipline** — the API client uses the same pacing (≥1.2 s
  between calls on the public tier) and 429/5xx backoff as LongTail Scout,
  so the game degrades gracefully under rate limits instead of dying.

## Run it

Python 3.10+, standard library only. No installs, no build step.

```bash
python3 server.py
# open http://localhost:8765
```

Options via environment:

| Variable        | Default | Meaning                                   |
|-----------------|---------|-------------------------------------------|
| `PORT`          | `8765`  | HTTP port                                 |
| `ROUND_SECONDS` | `300`   | Round length (use `20` for a quick test)  |
| `MARKETS`       | `4`     | How many pools to track                   |
| `COINGECKO_API_KEY` | —   | Optional: use the CoinGecko Pro onchain API instead of the public GeckoTerminal tier |

Players are identified by a cookie; each browser gets its own balance,
score and bet history. Rename yourself from the header — the leaderboard
is shared by everyone playing on the same server.

## Layout

- `server.py` — everything server-side: API client, Scout scoring, market
  polling, round engine, SQLite store, HTTP API.
- `index.html` — the whole terminal: live countdowns, canvas sparklines
  with the round-start line marked, bet panel, signals, leaderboard,
  settlement history. Vanilla JS, no external assets.
- `data/game.db` — created at runtime (players, bets, settled rounds).
- `BUILD-LOG.md` — what was built and tested, day by day.

## Honest limitations (day-1 prototype)

- Start/end prices come from the polling feed, so they can be a few
  seconds stale relative to the exact round boundary.
- A round already in progress when the server restarts locks its start
  price at the first price the new process sees.
- One server = one leaderboard. There is no anti-sybil anything; it is a
  play-money game.
- Pool set is chosen at startup from the trending list; pools are not
  rotated mid-session in this version.

## Why Solana

Every market is a real Solana DEX pool with live Solana data — the long
tail of Solana memecoins is where five-minute price moves are actually
interesting, and the Scout scoring layer exists because most of those
pools are noise. The game is the on-ramp: play the loop with credits,
learn which pools are real, then graduate to real markets informed.
