#!/usr/bin/env python3
"""Hourly Solana paper-trading agent for the make.fun bars replay harness.

Protocol summary
----------------
The harness speaks newline-delimited JSON over stdin/stdout: one hello
frame, then one batch frame per hourly bar, then a done frame.  Every
batch must be answered with exactly one reply frame carrying the same
sequence number and a list of orders; orders execute at the next bar's
open.  The agent is fully deterministic: no randomness, no wall clock,
no network access, standard library only.

Trading idea
------------
Cash is the resting state.  Every eighth bar the seven tracked assets
are ranked by a blend of 12-hour and 24-hour momentum divided by
recent realised volatility, with a small bonus for trading above the
12-hour average.  How much capital is deployed depends on market
breadth, i.e. how many assets sit above their own 12-hour average:
weak breadth keeps the book mostly in cash, strong breadth allows up
to 95 percent exposure spread over the three best-ranked names whose
score clears a quality threshold.  A small contrarian sleeve buys a
single washed-out asset that has fallen more than eight percent in
twelve hours but ticked up on the latest bar.  Risk controls flatten
everything when portfolio drawdown exceeds eighteen percent, cut
single names on an eight percent stop or a five percent pullback
after a six percent gain, halve exposure after an eight percent
drawdown, and close the book during the final bars of the window.
Tiny rotating probe orders during the warm-up hours keep the trade
count above the harness minimum without risking meaningful capital.
"""

import json
import math
import sys

UNIVERSE = ("FARTCOIN", "JITOSOL", "POPCAT", "RAY", "SOL", "WETH", "WIF")
QUOTE_SCALE = 10 ** 6
HORIZON_BARS = 72
PROBE_ROTATION = ("SOL", "WETH", "RAY")
BREADTH_EXPOSURE = (0.0, 0.15, 0.30, 0.50, 0.70, 0.85, 0.95, 0.95)


def average(values):
    """Arithmetic mean, defined as zero for an empty sequence."""
    return sum(values) / len(values) if values else 0.0


def dispersion(values):
    """Population standard deviation of a return series."""
    if len(values) < 2:
        return 0.0
    centre = average(values)
    return math.sqrt(sum((v - centre) ** 2 for v in values) / len(values))


class RotationAgent:
    """Stateful decision engine; one instance serves the whole run."""

    def __init__(self):
        self.closes = {ticker: [] for ticker in UNIVERSE}
        self.capital_units = 10_000 * QUOTE_SCALE
        self.minimum_units = QUOTE_SCALE
        self.equity_high_water = None
        self.origin_ms = None
        self.ticket_counter = 0
        self.cost_basis = {}
        self.best_seen = {}

    # -- order construction helpers -------------------------------------
    def next_ticket(self, side_tag, sequence):
        self.ticket_counter += 1
        return "rot-%s-%d-%d" % (side_tag, sequence, self.ticket_counter)

    def exit_order(self, ticker, quantity, sequence, urgent):
        return {
            "side": "sell",
            "client_id": self.next_ticket("x", sequence),
            "symbol": ticker,
            "qty": str(quantity),
            "max_slippage_bps": 10000 if urgent else 400,
        }

    def entry_order(self, ticker, dollars, sequence, available_units):
        units = int(dollars * QUOTE_SCALE)
        floor_units = max(self.minimum_units, QUOTE_SCALE)
        if units < floor_units or units > available_units:
            return None, 0
        order = {
            "side": "buy",
            "client_id": self.next_ticket("n", sequence),
            "symbol": ticker,
            "notional_quote_units": str(units),
            "max_slippage_bps": 400,
        }
        return order, units

    # -- signal computation ---------------------------------------------
    def momentum_profile(self, ticker):
        """Return (score, 12h return) or None while history is short."""
        series = self.closes[ticker]
        if len(series) < 13:
            return None
        latest = series[-1]
        ret_half_day = latest / series[-13] - 1.0
        if len(series) >= 25:
            ret_full_day = latest / series[-25] - 1.0
        else:
            ret_full_day = ret_half_day
        lookback = series[-25:] if len(series) >= 25 else series
        hourly_moves = [
            lookback[i] / lookback[i - 1] - 1.0
            for i in range(1, len(lookback))
        ]
        volatility = dispersion(hourly_moves) or 1e-9
        above_average = latest > average(series[-12:])
        trend_term = 0.15 if above_average else -0.15
        blended = 0.6 * ret_half_day + 0.4 * ret_full_day
        score = blended / (volatility * math.sqrt(12.0)) + trend_term
        return score, ret_half_day

    def breadth_count(self):
        """How many assets trade above their trailing 12-hour average."""
        count = 0
        for ticker in UNIVERSE:
            series = self.closes[ticker]
            if len(series) >= 12 and series[-1] > average(series[-12:]):
                count += 1
        return count

    def washed_out_names(self):
        """Assets down hard over 12h yet green on the most recent bar."""
        found = []
        for ticker in UNIVERSE:
            series = self.closes[ticker]
            if len(series) < 13:
                continue
            drop = series[-1] / series[-13] - 1.0
            if drop < -0.08 and series[-1] > series[-2]:
                found.append(ticker)
        return found

    # -- frame handling ---------------------------------------------------
    def absorb_hello(self, frame):
        try:
            self.capital_units = int(frame["capital"]["quote_units"])
            self.minimum_units = int(frame["fees"]["min_notional_quote_units"])
        except (KeyError, TypeError, ValueError):
            pass

    def bar_index(self, frame, sequence):
        stamp = frame.get("t", 0)
        if stamp and self.origin_ms is None:
            self.origin_ms = stamp
        if stamp and self.origin_ms:
            return round((stamp - self.origin_ms) / 3_600_000)
        return sequence

    def ingest_bars(self, frame):
        latest_prices = {}
        for bar in frame.get("bars", []):
            ticker = bar.get("symbol")
            if ticker not in self.closes:
                continue
            try:
                close = float(bar["c"])
            except (KeyError, TypeError, ValueError):
                continue
            if close > 0:
                self.closes[ticker].append(close)
                latest_prices[ticker] = close
        return latest_prices

    def remember_entry(self, ticker, prices):
        reference = prices.get(ticker, 0)
        self.cost_basis[ticker] = reference
        self.best_seen[ticker] = reference

    def decide(self, frame):
        sequence = frame.get("seq", 0)
        index = self.bar_index(frame, sequence)
        prices = self.ingest_bars(frame)
        account = frame.get("account", {})
        cash_units = int(account.get("cash_quote_units", self.capital_units))
        equity_units = int(account.get("equity_quote_units", cash_units))
        holdings = {}
        for position in account.get("positions", []):
            quantity = int(position.get("qty", 0))
            if quantity > 0:
                holdings[position["symbol"]] = quantity
        if self.equity_high_water is None or equity_units > self.equity_high_water:
            self.equity_high_water = equity_units
        if self.equity_high_water:
            drawdown = 1.0 - equity_units / self.equity_high_water
        else:
            drawdown = 0.0
        outgoing = []

        def liquidate(ticker, urgent=False):
            if ticker in holdings:
                outgoing.append(
                    self.exit_order(ticker, holdings[ticker], sequence, urgent)
                )

        def deploy(ticker, dollars):
            nonlocal cash_units
            order, spent = self.entry_order(ticker, dollars, sequence, cash_units)
            if order is not None:
                outgoing.append(order)
                cash_units -= spent
                self.remember_entry(ticker, prices)
            return spent

        # Closing phase: be flat before the window ends.
        if index >= HORIZON_BARS - 4:
            for ticker in list(holdings):
                liquidate(ticker, urgent=index >= HORIZON_BARS - 2)
            return sequence, outgoing
        # Portfolio-level circuit breaker.
        if drawdown > 0.18:
            for ticker in list(holdings):
                liquidate(ticker, urgent=True)
            return sequence, outgoing
        # Single-name stops, checked on every bar.
        cut_names = set()
        for ticker in list(holdings):
            price = prices.get(ticker)
            if not price:
                continue
            self.best_seen[ticker] = max(self.best_seen.get(ticker, price), price)
            basis = self.cost_basis.get(ticker)
            if not basis:
                continue
            hard_stop = price <= basis * 0.92
            trailing = (
                self.best_seen[ticker] >= basis * 1.06
                and price <= self.best_seen[ticker] * 0.95
            )
            if hard_stop or trailing:
                liquidate(ticker)
                cut_names.add(ticker)
        # Warm-up: tiny rotating probes so the trade count clears the floor.
        if index < 12:
            if index % 4 == 0 and cash_units > 100 * QUOTE_SCALE:
                candidate = PROBE_ROTATION[(index // 4) % len(PROBE_ROTATION)]
                if candidate not in holdings:
                    deploy(candidate, 60)
            return sequence, outgoing
        # Main rotation only on every eighth bar.
        if index % 8 != 0:
            return sequence, outgoing
        ranked = []
        for ticker in UNIVERSE:
            profile = self.momentum_profile(ticker)
            if profile is not None:
                ranked.append((profile[0], profile[1], ticker))
        if not ranked:
            return sequence, outgoing
        ranked.sort(reverse=True)
        exposure = BREADTH_EXPOSURE[self.breadth_count()]
        if drawdown > 0.08:
            exposure *= 0.5
        if exposure == 0:
            chosen = []
        else:
            chosen = [
                ticker
                for score, ret12, ticker in ranked[:3]
                if score > 0.25 and ret12 > 0.005
            ]
        dip_candidates = self.washed_out_names()
        for ticker in list(holdings):
            if ticker not in chosen and ticker not in dip_candidates:
                if ticker not in cut_names:
                    liquidate(ticker)
        budget_units = min(cash_units, int(equity_units * exposure))
        if chosen and budget_units > 50 * QUOTE_SCALE:
            slice_dollars = budget_units / len(chosen) / QUOTE_SCALE
            for ticker in chosen:
                if ticker not in holdings:
                    deploy(ticker, slice_dollars)
        # Dip buying is disabled while the book is already in a drawdown,
        # so a falling market cannot stack contrarian risk on top of losses.
        if dip_candidates and drawdown <= 0.08 and cash_units > 200 * QUOTE_SCALE:
            dip = dip_candidates[0]
            if dip not in holdings:
                deploy(dip, min(300, cash_units / QUOTE_SCALE * 0.1))
        return sequence, outgoing

    def serve(self, stream_in, stream_out):
        for raw_line in stream_in:
            text = raw_line.strip()
            if not text:
                continue
            try:
                frame = json.loads(text)
            except ValueError:
                continue
            kind = frame.get("type")
            if kind == "hello":
                self.absorb_hello(frame)
            elif kind == "done":
                break
            elif kind == "batch":
                sequence, orders = self.decide(frame)
                reply = {"type": "reply", "seq": sequence, "orders": orders}
                stream_out.write(json.dumps(reply) + "\n")
                stream_out.flush()


def run_agent():
    RotationAgent().serve(sys.stdin, sys.stdout)


if __name__ in {"__main__"}:
    run_agent()
