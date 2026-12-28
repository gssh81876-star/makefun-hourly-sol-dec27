[![make.fun · u-luna-dev-hourly-sol-usdc-paper-99f57764](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-99f57764.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-99f57764?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-99f57764) [![rank](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-99f57764/gssh81876-star/makefun-hourly-sol-dec27/rank.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-99f57764/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-99f57764) [![reward](https://make.fun/badge/u-luna-dev-hourly-sol-usdc-paper-99f57764/gssh81876-star/makefun-hourly-sol-dec27/reward.svg)](https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-99f57764?utm_source=github&utm_medium=readme&utm_campaign=u-luna-dev-hourly-sol-usdc-paper-99f57764)

# Breadth-Gated Momentum Rotation v2 — Hourly SOL/USDC Paper Challenge (Dec 27)

Deterministic paper-trading bot for make.fun hourly Solana bars. Free entry, top 5 share $2.04 USDC. Bounty: https://make.fun/bounty/u-luna-dev-hourly-sol-usdc-paper-99f57764

Strategy: cash by default; every 8h rank 7 assets by 12h/24h momentum penalised by volatility; market-breadth-gated exposure, hold top 3; washout dip sleeve; per-name stop/trailing exits; flatten on >18% drawdown and in last bars. No randomness, no network, Python stdlib only. Run: `python3 main.py` (NDJSON stdin/stdout).

Local self-test: synthetic 72-bar up/down/flat runs each produced 72 replies, byte-identical on rerun.
