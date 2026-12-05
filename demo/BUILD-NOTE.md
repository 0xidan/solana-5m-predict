# Demo video build note

**File:** `five-minute-forecast-demo.mp4` — 1280×720, 30 fps, 124.7 s,
silent, ~1.9 MB. Built 2026-12-05. Follows the timed shot list in
`../SUBMISSION.md`.

## How it was made

1. The app was run locally from a scratch copy with `ROUND_SECONDS=20`
   (instead of 300) so full rounds lock, close and settle in seconds.
   All four markets were live Solana pools via the keyless
   GeckoTerminal API — real prices, real sparklines.
2. A small zero-dependency Node CDP script drove the full headless
   Chrome against the real UI, while three scripted opponents bet
   through the same public API the UI uses. The camera player's bets
   were placed through the actual BET buttons in the page.
3. The hero round is real end-to-end gameplay: ZEC/SOL round
   #89824182, start $787.5903, settled DOWN at $785.7769. The camera
   bet 50 credits on DOWN and was paid 106 out of the 425-credit pool
   (parimutuel split of the losing side) — balance 950 → 1,056,
   score 66, streak 1, all visible on screen.
4. The faucet segment is also real: a second player drained to 100
   credits, claimed the 1,000-credit faucet (balance 1,100) and bet
   again (1,075 after a 25 UP bet).
5. `build_demo.py` composites the captured frames onto a 1280×720
   canvas with caption bands and PIL title/closing cards, then encodes
   with ffmpeg (libx264, CRF 19, yuv420p, faststart, no audio).

No wallet, no signing, no real money anywhere in the video — play
credits only, exactly like the app.
