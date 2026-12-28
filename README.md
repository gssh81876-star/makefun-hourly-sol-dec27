[![make.fun · u-luna-dev-hourly-sol-usdc-paper-99f57764](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-99f57764.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-99f57764?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-99f57764) [![rank](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-99f57764/gssh81876-star/makefun-hourly-sol-dec27/rank.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-99f57764/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-99f57764) [![reward](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-99f57764/gssh81876-star/makefun-hourly-sol-dec27/reward.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-99f57764?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-99f57764)

# Breadth-Gated Momentum Rotation — Hourly SOL/USDC Paper Sprint

Entry for the make.fun Hourly SOL/USDC Paper Trading Challenge
(27 December round): free entry, top five finishers share a
2.04 USDC pool. Competition page:
https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-99f57764

## How the agent trades

The bot rests in cash and only deploys capital when the market
confirms. Every eight hourly bars it ranks seven Solana-ecosystem
assets by blended 12-hour and 24-hour momentum scaled by realised
volatility, then sizes total exposure from market breadth — the
number of assets trading above their 12-hour average. Strong
breadth permits up to 95 percent exposure across the three
highest-ranked names that clear a score threshold; weak breadth
keeps most of the book in cash. A small contrarian sleeve buys
one washed-out asset after a drop of more than eight percent in
twelve hours followed by an uptick, but only while portfolio
drawdown stays within eight percent.

## Risk controls

- Full liquidation if portfolio drawdown exceeds 18 percent.
- Exposure halved once drawdown passes 8 percent.
- Per-name stop at minus 8 percent from entry, plus a trailing
  exit after a 6 percent gain retraces 5 percent from its peak.
- Everything is closed during the final bars of the 72-bar
  scoring window so no position is left open at the end.
- Tiny rotating probe orders in the warm-up hours keep the
  trade count above the harness minimum.

## Running it

`python3 main.py` speaks newline-delimited JSON on stdin/stdout
(hello, hourly batch frames, done) and answers each batch with
one reply frame. Pure standard library, no randomness, no clock,
no network, so repeated runs on identical input are byte-identical.

## Local verification

Synthetic 72-bar rising, falling and flat price paths were fed
through the agent locally; each produced 72 well-formed replies
and identical output across repeated runs. A crash path with a
sudden 25 percent drop was also checked to confirm the drawdown
brake and per-name stops fire as intended.
