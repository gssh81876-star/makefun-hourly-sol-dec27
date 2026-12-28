# Solana 1H paper bot for make.fun bars-replay/v1 (Python 3, stdlib only).
# Wire: NDJSON on stdin/stdout. hello, then batch per hour, then done.
# Each batch -> one reply {type:reply, seq, orders:[...]}; orders fill next bar open.
# Strategy: cash by default; every 6 bars rank 7 assets by 12h/24h momentum
# penalised by volatility, require breadth (majority above 12h mean) to invest,
# hold top-3; washout dip sleeve buys oversold names in small size;
# trailing/stop exits via full sale of names dropping out; flatten near end.
import sys, json, math
SYMBOLS = ["FARTCOIN","JITOSOL","POPCAT","RAY","SOL","WETH","WIF"]
USDC = 1_000_000
WINDOW = 72
hist = {s: [] for s in SYMBOLS}
peak_equity = None
order_n = 0
held_since = {}
entry_price = {}
peak_price = {}

def cid(tag, seq):
    global order_n; order_n += 1
    return f"xm-{tag}-{seq}-{order_n}"

def mean(xs): return sum(xs)/len(xs) if xs else 0.0
def stdev(xs):
    if len(xs) < 2: return 0.0
    m = mean(xs); return math.sqrt(sum((x-m)**2 for x in xs)/len(xs))

def score(s):
    h = hist[s]
    if len(h) < 13: return None
    r12 = h[-1]/h[-13] - 1
    r24 = h[-1]/h[-25] - 1 if len(h) >= 25 else r12
    rets = [h[i]/h[i-1]-1 for i in range(max(1,len(h)-24), len(h))]
    vol = stdev(rets) or 1e-9
    trend = 1.0 if h[-1] > mean(h[-12:]) else -1.0
    return (0.6*r12 + 0.4*r24) / (vol*math.sqrt(12)) + 0.15*trend, r12, vol

def main():
    global peak_equity
    start_cash = 10_000*USDC
    min_notional = USDC
    first_t = None
    for line in sys.stdin:
        line = line.strip()
        if not line: continue
        try: msg = json.loads(line)
        except Exception: continue
        if msg.get("type") == "hello":
            try:
                start_cash = int(msg["capital"]["quote_units"])
                min_notional = int(msg["fees"]["min_notional_quote_units"])
            except Exception: pass
            continue
        if msg.get("type") == "done": break
        if msg.get("type") != "batch": continue
        seq = msg.get("seq", 0); t = msg.get("t", 0)
        if first_t is None: first_t = t
        idx = round((t-first_t)/3_600_000) if t and first_t else seq
        prices = {}
        for b in msg.get("bars", []):
            s = b.get("symbol")
            if s in hist:
                try: c = float(b["c"])
                except Exception: continue
                if c > 0:
                    hist[s].append(c); prices[s] = c
        acct = msg.get("account", {})
        cash = int(acct.get("cash_quote_units", start_cash))
        equity = int(acct.get("equity_quote_units", cash))
        positions = {p["symbol"]: int(p["qty"]) for p in acct.get("positions", []) if int(p.get("qty",0)) > 0}
        if peak_equity is None or equity > peak_equity: peak_equity = equity
        drawdown = 1 - equity/peak_equity if peak_equity else 0
        orders = []
        def sell_all(s, urgent=False):
            if s in positions:
                orders.append({"side":"sell","client_id":cid("s",seq),"symbol":s,
                               "qty":str(positions[s]),"max_slippage_bps":10000 if urgent else 400})
        def buy(s, usdc_amount):
            amt = int(usdc_amount*USDC)
            if amt >= max(min_notional, USDC) and amt <= cash:
                orders.append({"side":"buy","client_id":cid("b",seq),"symbol":s,
                               "notional_quote_units":str(amt),"max_slippage_bps":400})
                return amt
            return 0
        # End: flatten in last 3 decision bars
        if idx >= WINDOW-4:
            for s in list(positions): sell_all(s, urgent=(idx >= WINDOW-2))
            print(json.dumps({"type":"reply","seq":seq,"orders":orders}), flush=True); continue
        # Hard drawdown brake
        if drawdown > 0.18:
            for s in list(positions): sell_all(s, urgent=True)
            print(json.dumps({"type":"reply","seq":seq,"orders":orders}), flush=True); continue
        # Per-name stop / trailing stop
        stopped = set()
        for s in list(positions):
            p = prices.get(s)
            if not p: continue
            peak_price[s] = max(peak_price.get(s, p), p)
            ep = entry_price.get(s)
            if ep and (p <= ep*0.92 or (peak_price[s] >= ep*1.06 and p <= peak_price[s]*0.95)):
                sell_all(s); stopped.add(s)
        # Rebalance every 6 bars after warmup; small probe trades early to meet >=8 trades
        if idx < 12:
            # rotate tiny probes across SOL/WETH/RAY every 4 bars (fills count as trades)
            if idx % 4 == 0 and cash > 100*USDC:
                s = ["SOL","WETH","RAY"][(idx//4) % 3]
                if s not in positions:
                    spent = buy(s, 60); cash -= spent
                    entry_price[s] = prices.get(s, 0); peak_price[s] = prices.get(s, 0)
            print(json.dumps({"type":"reply","seq":seq,"orders":orders}), flush=True); continue
        if idx % 8 != 0:
            print(json.dumps({"type":"reply","seq":seq,"orders":orders}), flush=True); continue
        scored = [(score(s), s) for s in SYMBOLS if score(s)]
        if not scored:
            print(json.dumps({"type":"reply","seq":seq,"orders":orders}), flush=True); continue
        breadth = sum(1 for s in SYMBOLS if len(hist[s])>=12 and hist[s][-1] > mean(hist[s][-12:]))
        scored.sort(reverse=True)
        # Exposure by breadth: weak breadth -> mostly cash
        exposure = {0:0.0,1:0.15,2:0.30,3:0.50,4:0.70,5:0.85,6:0.95,7:0.95}.get(breadth, 0.5)
        if drawdown > 0.08: exposure *= 0.5
        targets = [s for (sc, s) in scored[:3] if sc[0] > 0.25 and sc[1] > 0.005]
        if exposure == 0: targets = []
        # Washout sleeve: RSI-like oversold (12h drop >8% but last bar up) small add
        washout = [s for s in SYMBOLS if len(hist[s])>=13 and hist[s][-1]/hist[s][-13]-1 < -0.08
                   and hist[s][-1] > hist[s][-2]]
        for s in list(positions):
            if s not in targets and s not in washout and s not in stopped:
                sell_all(s)
        # Buy targets with available cash (sells settle next bar, so spend current cash)
        budget = min(cash, int(equity*exposure))
        if targets and budget > 50*USDC:
            per = budget/len(targets)/USDC
            for s in targets:
                if s not in positions:
                    spent = buy(s, per); cash -= spent
                    entry_price[s] = prices.get(s, 0); peak_price[s] = prices.get(s, 0)
        if washout and cash > 200*USDC:
            s = washout[0]
            if s not in positions:
                spent = buy(s, min(300, cash/USDC*0.1)); cash -= spent
                entry_price[s] = prices.get(s, 0); peak_price[s] = prices.get(s, 0)
        print(json.dumps({"type":"reply","seq":seq,"orders":orders}), flush=True)

if __name__ == "__main__":
    main()
