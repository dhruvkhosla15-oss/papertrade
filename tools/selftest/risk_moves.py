"""Hard moves against the margin and square-off rules, in-process: the REAL engine (app/engine.py) and the real order
door (app/main.py: place_order, _order_guard, _squareoff) on a throw-away database, with prices this script plants.
Seven markets (NSE, BSE, MCX, Currency, Crypto, Forex, Global), each with a future, an option and a second future.
It prints figures for the nightly audit's Risk officer (how far below zero an account ends after a gap, what the
order-guard rules of 2 Dec 2026 add to that, the largest position per market) and counts rule breaks as FAIL lines.
Nothing here touches the live site; no network; safe to run beside other copies (own temporary folder).

    python3 tools/selftest/risk_moves.py              every block (about 4 minutes; the guard blocks wait in real time)
    python3 tools/selftest/risk_moves.py r1 r3        only the named blocks: r1 r3 two stop thin open spread week
                                                      hold delay race stale thinfut expiry crowd mcall back stockfut
                                                      (mcall: a margin call on a thin book with a stop, a target and an opening
                                                      limit resting; back: the automatic closes while a feed is down and just back;
                                                      stockfut: stock futures under the rules of 4 Dec 2026 — fair price, 0.10%, 3:26 pm)
"""
import asyncio
import json
import math
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TMP = tempfile.mkdtemp(prefix="lfx-riskmoves-")
os.environ.update(PT_ACCESS_ALL="1", PT_DATA_DIR=TMP, PT_FEED="mock", PT_ENFORCE_MARKET_HOURS="false", PT_STRICT_LIQ_GRACE_MIN="0",
                  PT_TELEGRAM_TOKEN="", PT_TELEGRAM_CHAT="", PT_MIN_HOLD_FROM="2026-01-01T00:00",
                  # every guard rule starts switched off; each block switches on what it tests (settings, as the owner would)
                  PT_FUT_MAX_TRADE_AGE_SEC="0", PT_FUT_MAX_SPREAD_PCT="0", PT_MARKET_SLIPPAGE_PCT="0", PT_MIN_HOLD_SEC="0",
                  PT_ORDER_DELAY_SEC="0", PT_ORDER_GAP_SEC="0", PT_FRESH_PRICE_SEC="0")
os.environ.pop("PT_FAKE_NOW", None)
sys.path.insert(0, ROOT)

from app import db as D                                   # noqa: E402
from app.db import SessionLocal, User, Order, Position, Trade, Ledger, get_setting, set_setting   # noqa: E402
from app import engine as E                               # noqa: E402
from app.engine import Engine, EngineError                # noqa: E402
from app.feed.base import PriceFeed, Instrument, GLOBAL_NAMES   # noqa: E402
from app.feed.mock import bs                              # noqa: E402
from app import weekly as W                               # noqa: E402
from app import main as M                                 # noqa: E402
from fastapi import HTTPException                         # noqa: E402

IST = timedelta(hours=5, minutes=30)
FAR, NEXT = "2027-12-30", "2028-01-27"
GLOBAL_NAMES.add("US500")
USD = 84.6


class Sim(PriceFeed):
    """Prices and order books exactly as planted. `und` is each underlying's price; every contract of it follows."""
    name = "sim"

    def __init__(self):
        super().__init__()
        self.connected = True
        self.und = {}
        self.depth = {}        # token -> lots per book level (None = deep)
        self.spread = {}       # token -> spread in % of the price (None = two ticks)
        self.frozen = set()    # tokens that keep their old price and time when the underlying moves (a stopped stream)

    def live(self, token):
        return token in self.prices

    def pin(self, tokens): pass
    def subscribe(self, tokens): pass
    def unsubscribe(self, tokens): pass

    def index_token_for(self, name):
        for i in self.instruments.values():
            if i.name == name and i.exchange in ("CRYPTO", "FOREX") and i.instrument_type == "FUT":
                return i.token
        return super().index_token_for(name)

    def value_factor(self, ins):
        if ins is None:
            return 1.0
        return (ins.multiplier or 1.0) * USD if ins.exchange in ("CRYPTO", "FOREX") else 1.0

    def fair(self, ins):
        u = self.und[ins.name]
        if ins.instrument_type in ("CE", "PE"):
            return max(ins.tick_size, bs(u, ins.strike, 20 / 365, VOL.get(ins.name, 0.2), ins.instrument_type))
        return u * (1.004 if ins.expiry == NEXT else 1.0)

    def book(self, token, mid=None, ts=None):
        ins = self.instruments[token]
        mid = self.fair(ins) if mid is None else mid
        ts = time.time() if ts is None else ts
        if ins.segment == "INDICES":
            self.prices[token] = {"token": token, "ltp": mid, "ts": ts}
            return
        tick = ins.tick_size
        sp = self.spread.get(token)
        half = max(tick, mid * sp / 200.0) if sp else tick
        nd = 4 if ins.exchange in ("CDS", "FOREX") else 2
        bid, ask = round(mid - half, nd), round(mid + half, nd)
        lots = self.depth.get(token)
        if lots is None:
            bids, asks = [[bid, 10 ** 9, 1]], [[ask, 10 ** 9, 1]]
        else:
            q = lots * ins.lot_size      # five levels of `lots` lots each, a tick apart; a little salt so each book is a new one
            bids = [[round(bid - i * tick, nd), q, 1] for i in range(5)]
            asks = [[round(ask + i * tick, nd), q, 1] for i in range(5)]
        self.prices[token] = {"token": token, "ltp": round(mid, nd), "bid": bid, "ask": ask, "ts": ts, "ltt": ts, "bids": bids, "asks": asks}

    def move(self, name, price, ts=None, fresh_book=True):
        """The underlying `name` now stands at `price`: every contract of it is re-priced (but for the frozen ones)."""
        self.und[name] = price
        for i in self.instruments.values():
            if i.name == name and i.token not in self.frozen:
                self.book(i.token, ts=ts)
        if fresh_book:
            engine._consumed.clear()

    def touch(self):
        """A new price message for everything that is not frozen (same prices, new time)."""
        now = time.time()
        for t, p in self.prices.items():
            if t not in self.frozen:
                p["ts"] = now
                if "ltt" in p:
                    p["ltt"] = now


VOL = {"NIFTY": 0.14, "SENSEX": 0.14, "CRUDEOIL": 0.35, "USDINR": 0.05, "BTC": 0.6}
BASE = {"NIFTY": 24300.0, "BANKNIFTY": 52400.0, "SENSEX": 79800.0, "BANKEX": 60000.0, "CRUDEOIL": 5800.0, "GOLD": 76500.0, "SILVER": 92000.0,
        "USDINR": 84.6, "EURINR": 91.2, "BTC": 95000.0, "ETH": 3600.0, "EURUSD": 1.05, "GBPUSD": 1.27, "US500": 6000.0, "XAUUSD": 2650.0}
_fx = dict(init_margin_pct=0.2, maint_margin_pct=0.1, leverage_options=(1, 2, 5, 10, 20, 30, 50, 100, 200, 500))
_cr = dict(init_margin_pct=0.5, maint_margin_pct=0.25, leverage_options=(1, 2, 5, 10, 25, 50, 100, 200))
I_N, F_N, F_N2, O_NC, O_NP, I_BN, F_BN, I_SX, F_SX, O_SC, I_BX, F_BX = range(1, 13)
F_CR, O_CC, F_GD, F_SV, F_CR2, F_GM = range(20, 26)
F_US, O_UC, F_EU = range(30, 33)
F_BT, O_BC, F_ET = range(40, 43)
F_EUR, F_GBP, F_US5, F_XAU = range(50, 54)
feed = Sim()
feed.load_instruments([
    Instrument(I_N, "NIFTY", "NIFTY", "NSE", "INDICES", "EQ", "", 0, 1, 0.05),
    Instrument(F_N, "NIFTY27DECFUT", "NIFTY", "NFO", "NFO-FUT", "FUT", FAR, 0, 75, 0.05),
    Instrument(F_N2, "NIFTY28JANFUT", "NIFTY", "NFO", "NFO-FUT", "FUT", NEXT, 0, 75, 0.05),
    Instrument(O_NC, "NIFTY27DEC24300CE", "NIFTY", "NFO", "NFO-OPT", "CE", FAR, 24300, 75, 0.05),
    Instrument(O_NP, "NIFTY27DEC24300PE", "NIFTY", "NFO", "NFO-OPT", "PE", FAR, 24300, 75, 0.05),
    Instrument(I_BN, "BANKNIFTY", "BANKNIFTY", "NSE", "INDICES", "EQ", "", 0, 1, 0.05),
    Instrument(F_BN, "BANKNIFTY27DECFUT", "BANKNIFTY", "NFO", "NFO-FUT", "FUT", FAR, 0, 35, 0.05),
    Instrument(I_SX, "SENSEX", "SENSEX", "BSE", "INDICES", "EQ", "", 0, 1, 0.05),
    Instrument(F_SX, "SENSEX27DECFUT", "SENSEX", "BFO", "BFO-FUT", "FUT", FAR, 0, 20, 0.05),
    Instrument(O_SC, "SENSEX27DEC79800CE", "SENSEX", "BFO", "BFO-OPT", "CE", FAR, 79800, 20, 0.05),
    Instrument(I_BX, "BANKEX", "BANKEX", "BSE", "INDICES", "EQ", "", 0, 1, 0.05),
    Instrument(F_BX, "BANKEX27DECFUT", "BANKEX", "BFO", "BFO-FUT", "FUT", FAR, 0, 30, 0.05),
    Instrument(F_CR, "CRUDEOIL27DECFUT", "CRUDEOIL", "MCX", "MCX-FUT", "FUT", FAR, 0, 100, 1.0),
    Instrument(F_CR2, "CRUDEOIL28JANFUT", "CRUDEOIL", "MCX", "MCX-FUT", "FUT", NEXT, 0, 100, 1.0),
    Instrument(O_CC, "CRUDEOIL27DEC5800CE", "CRUDEOIL", "MCX", "MCX-OPT", "CE", FAR, 5800, 100, 0.1),
    Instrument(F_GD, "GOLD27DECFUT", "GOLD", "MCX", "MCX-FUT", "FUT", FAR, 0, 100, 1.0),
    Instrument(F_GM, "GOLDM27DECFUT", "GOLD", "MCX", "MCX-FUT", "FUT", FAR, 0, 10, 1.0),
    Instrument(F_SV, "SILVER27DECFUT", "SILVER", "MCX", "MCX-FUT", "FUT", FAR, 0, 30, 1.0),
    Instrument(F_US, "USDINR27DECFUT", "USDINR", "CDS", "CDS-FUT", "FUT", FAR, 0, 1000, 0.0025),
    Instrument(O_UC, "USDINR27DEC84.5CE", "USDINR", "CDS", "CDS-OPT", "CE", FAR, 84.5, 1000, 0.0025),
    Instrument(F_EU, "EURINR27DECFUT", "EURINR", "CDS", "CDS-FUT", "FUT", FAR, 0, 1000, 0.0025),
    Instrument(F_BT, "BTCUSD", "BTC", "CRYPTO", "CRYPTO-PERP", "FUT", "", 0, 1, 0.5, multiplier=0.001, **_cr),
    Instrument(O_BC, "C-BTC-95000-301227", "BTC", "CRYPTO", "CRYPTO-OPT", "CE", FAR, 95000, 1, 0.1, multiplier=0.001,
               init_margin_pct=4.0, maint_margin_pct=2.0, expiry_at=datetime(2027, 12, 30, 12).timestamp()),
    Instrument(F_ET, "ETHUSD", "ETH", "CRYPTO", "CRYPTO-PERP", "FUT", "", 0, 1, 0.05, multiplier=0.01, **_cr),
    Instrument(F_EUR, "EURUSD", "EURUSD", "FOREX", "FOREX-SPOT", "FUT", "", 0, 1000, 0.00001, **_fx),
    Instrument(F_GBP, "GBPUSD", "GBPUSD", "FOREX", "FOREX-SPOT", "FUT", "", 0, 1000, 0.00001, **_fx),
    Instrument(F_US5, "US500", "US500", "FOREX", "GLOBAL-SPOT", "FUT", "", 0, 1, 0.01, **_fx),
    Instrument(F_XAU, "XAUUSD", "XAUUSD", "FOREX", "GLOBAL-SPOT", "FUT", "", 0, 1, 0.01, **_fx),
])
D.init_db()
engine = Engine(feed)
M.engine = engine; M.feed = feed
db = SessionLocal()
loop = asyncio.new_event_loop(); asyncio.set_event_loop(loop)
engine._lock = asyncio.Lock()

#          market     future  option  second future (another name)   same name, next month
MARKETS = {"NSE": (F_N, O_NC, F_BN, F_N2), "BSE": (F_SX, O_SC, F_BX, None), "MCX": (F_CR, O_CC, F_GM, F_CR2), "Currency": (F_US, O_UC, F_EU, None),
           "Crypto": (F_BT, O_BC, F_ET, None), "Forex": (F_EUR, None, F_GBP, None), "Global": (F_US5, None, F_XAU, None)}
checks = {"pass": 0, "fail": 0}
events = {}          # user id -> list of messages the user's app was sent, in order
engine.set_event_callback(lambda uid, ev: events.setdefault(uid, []).append(ev))
_n = [0]


def ok(name, cond, info=""):
    checks["pass" if cond else "fail"] += 1
    if not cond:
        print("FAIL", name, "|", info)
    return cond


def say(*a):
    print(*a, flush=True)


def run(coro):
    return loop.run_until_complete(coro)


def reset():
    """Every underlying back to its starting price, deep books, nothing frozen, guard rules off, real clock."""
    feed.depth.clear(); feed.spread.clear(); feed.frozen.clear()
    # the accounts of the block before are put away (throw-away database), so that each case meets the book alone
    db.rollback()
    db.query(Position).filter_by(is_closed=False).update({"is_closed": True, "qty": 0, "margin_blocked": 0.0})
    db.query(Order).filter_by(status="OPEN").update({"status": "CANCELLED", "margin_blocked": 0.0})
    db.commit(); db.expire_all()
    engine._margin_level.clear(); engine._neg_since.clear(); engine._pending_tokens.clear(); engine._exp_avg.clear()
    os.environ.pop("PT_FAKE_NOW", None); E.ENFORCE_MARKET_HOURS = False
    for k in ("min_hold_sec", "order_delay_sec", "order_gap_sec", "fresh_price_sec", "fut_max_spread_pct", "fut_max_trade_age_sec", "market_slippage_pct"):
        set_setting(db, k, "0")
    for n, p in BASE.items():
        feed.move(n, p)


def user(coins=1_000_000.0):
    _n[0] += 1
    u = User(username=f"r{_n[0]}", display_name=f"R{_n[0]}", password_hash="x", is_admin=False, balance=0.0)
    db.add(u); db.flush()
    engine._ledger(db, u, coins, "ADMIN_CREDIT", "initial allocation")
    db.commit()
    return u


def order(u, tok, side, lots, kind="MARKET", **kw):
    """Straight into the engine (no waiting rules). Returns the order, or the refusal text."""
    try:
        return engine.place_order(db, u, tok, side, lots, kind, **kw)
    except EngineError as e:
        db.rollback()
        return str(e)


async def door(u, tok, side, lots, kind="MARKET", **kw):
    """Through the site's own order door (waiting time, one order a second, fresh-price rule), as the app sends it."""
    d = SessionLocal()
    try:
        r = await M.place_order(M.OrderIn(token=tok, side=side, lots=lots, order_type=kind, **kw), d.get(User, u.id), d)
        return r["order"]
    except HTTPException as e:
        return f"{e.status_code} {e.detail}"
    finally:
        d.close()


def passes(n=1):
    for _ in range(n):
        engine._consumed.clear()
        run(engine._check_liquidations())
    db.expire_all()


def funds(u):
    db.expire_all()
    return engine.funds(db, db.get(User, u.id))


def qty(u, tok):
    return sum(p.qty for p in db.query(Position).filter_by(user_id=u.id, token=tok, is_closed=False))


def lots_of(u, tok):
    return qty(u, tok) // feed.instruments[tok].lot_size


def sys_orders(u):
    return [o for o in db.query(Order).filter_by(user_id=u.id).order_by(Order.id).all() if (o.reason or "").startswith(("Auto square-off", "Liquidated"))]


def charges(u):
    return [l for l in db.query(Ledger).filter_by(user_id=u.id, kind="COMMISSION").order_by(Ledger.id).all() if (l.note or "").startswith("Auto square-off charge")]


def msgs(u):
    return [e.get("message", "") for e in events.get(u.id, []) if e.get("message")]


def alerts(u):
    return json.loads(get_setting(db, f"user_alerts_{u.id}", "[]") or "[]")


def cap_of(ins):
    """The most lots one order of this contract may carry (the freeze quantity on NSE / BSE)."""
    from app.config import FREEZE_QTY
    fz = FREEZE_QTY.get(ins.name) if ins.exchange in ("NFO", "BFO") else None
    return min(engine.max_lots(ins), fz // ins.lot_size) if fz else engine.max_lots(ins)


def fill_to(u, tok, side, share=0.8, leverage=None):
    """Open the largest position whose margin is at most `share` of the coins. Returns lots."""
    ins = feed.instruments[tok]
    t = feed.prices[tok]
    px = t["ask"] if side == "BUY" else t["bid"]
    one = engine.required_margin(db, ins, side, ins.lot_size, px, leverage)
    comm = engine.commission(db, ins, px, ins.lot_size)
    lots = int(u.balance * share // (one + (comm if share >= 1.0 else 0)))
    cap = cap_of(ins)
    left = lots
    while left > 0:
        n = min(left, cap)
        o = order(u, tok, side, n, leverage=leverage)
        if isinstance(o, str):
            say("   could not open", ins.symbol, o); break
        left -= n
    return lots - left


def notional(u):
    tot = 0.0
    for p in db.query(Position).filter_by(user_id=u.id, is_closed=False):
        ins = feed.instruments[p.token]
        und = feed.und[ins.name] if ins.instrument_type in ("CE", "PE") else feed.prices[p.token]["ltp"]
        tot += abs(p.qty) * und * engine.vf(ins)
    return tot


def c(x):
    return f"{x:+,.0f}"


# =====================================================================================================================
def hard_move(market, kind, pct, mode):
    """One account, 1,000,000 coins, 80% used; the price moves against it by pct in one step or in twenty."""
    reset()
    fut, opt, _, _ = MARKETS[market]
    tok = fut if kind == "future" else opt
    if tok is None:
        return None
    ins = feed.instruments[tok]
    u = user()
    side = "BUY" if kind in ("future", "bought option") else "SELL"
    lots0 = fill_to(u, tok, side)
    passes()
    quiet = not msgs(u)
    sign = -1 if kind in ("future", "bought option") else 1      # a long future / bought call loses when the price falls; a sold call when it rises
    steps = 1 if mode == "gap" else 20
    seen, minimal, never_short_after = [], True, True
    for s in range(1, steps + 1):
        feed.move(ins.name, BASE[ins.name] * (1 + sign * pct / 100.0 * s / steps))
        before = funds(u); held = lots_of(u, tok); n_sys = len(sys_orders(u))
        per_lot = (db.query(Position).filter_by(user_id=u.id, token=tok, is_closed=False).first().margin_blocked / abs(held)) if held else 0
        passes()
        after = funds(u)
        new = sys_orders(u)[n_sys:]
        if new:
            closed = sum(o.qty for o in new) // ins.lot_size
            full = before["maintenance"] > 0 and before["equity"] < before["maintenance"]
            need = abs(held) if full else min(abs(held), max(1, math.ceil(-before["available"] * 1.05 / per_lot)))
            if closed != need:
                minimal = False
            seen.append((s, closed, "margin call" if full else "shortfall"))
        if after["margin_short"] and lots_of(u, tok):
            passes(3)
            if funds(u)["margin_short"] and lots_of(u, tok):
                never_short_after = False
    m = msgs(u)
    i_low = next((i for i, x in enumerate(m) if x.startswith("Margin low")), None)
    i_short = next((i for i, x in enumerate(m) if x.startswith("Margin shortfall: your Available")), None)
    i_sq = next((i for i, x in enumerate(m) if "because your Available Balance went below zero" in x or x.startswith("Margin call")), None)
    order_ok = (i_sq is None or (i_short is not None and i_short < i_sq) or m[i_sq].startswith("Margin call")) and (i_low is None or i_short is None or i_low < i_short)
    f = funds(u)
    so, ch = sys_orders(u), charges(u)
    led = db.query(Ledger).filter_by(user_id=u.id).order_by(Ledger.id.desc()).first()
    tag = f"{market} {kind} {pct}% {mode}"
    ok(f"{tag}: nothing is said before the move", quiet, str(m[:1]))
    ok(f"{tag}: warning before shortfall before square-off", order_ok, str([x[:30] for x in m]))
    ok(f"{tag}: only the lots needed are closed", minimal, f"{seen}")
    ok(f"{tag}: not left short of margin with lots open", never_short_after, f"available {f['available']}")
    ok(f"{tag}: the auto square-off charge once per system order", len(so) == len(ch), f"{len(so)} orders, {len(ch)} charges")
    ok(f"{tag}: coins equal the last ledger line", abs(db.get(User, u.id).balance - led.balance_after) < 0.011)
    if kind == "bought option":
        ok(f"{tag}: a bought option is never squared off and never costs more than its premium", not so and f["equity"] >= -1, f"{len(so)} {f['equity']}")
    return {"lots": lots0, "left": abs(lots_of(u, tok)), "equity": f["equity"], "warn": i_low is not None, "short": i_short is not None, "sys": len(so),
            "charge": -sum(l.amount for l in ch), "full": any(x[2] == "margin call" for x in seen)}


def block_r1():
    say("\n== R1: hard moves, 1,000,000 coins, 80% used ==")
    res = {}
    for market in MARKETS:
        for kind in ("future", "sold option", "bought option"):
            for pct in (3, 5, 10):
                for mode in ("gap", "slide"):
                    r = hard_move(market, kind, pct, mode)
                    if r:
                        res[(market, kind, pct, mode)] = r
    say(f"   {len(res)} hard moves run")
    for kind in ("future", "sold option", "bought option"):
        say(f"   Net Balance (coins + open P&L) after the move, {kind}; lots at start -> lots left; [W]arning seen, [S]hortfall seen, system orders, charge")
        for market in MARKETS:
            row = []
            for pct in (3, 5, 10):
                for mode in ("gap", "slide"):
                    r = res.get((market, kind, pct, mode))
                    if r:
                        row.append(f"{pct}% {mode}: {c(r['equity'])} ({r['lots']}->{r['left']}{' W' if r['warn'] else ''}{' S' if r['short'] else ''}{' MC' if r['full'] else ''} {r['sys']}o {r['charge']:,.0f})")
            if row:
                say(f"   {market:9s}", " | ".join(row))
    return res


def block_r3():
    say("\n== R3: the largest position 1,000,000 coins can open, per market (value of the position / coins) ==")
    for label, tok in (("NSE NIFTY", F_N), ("NSE BANKNIFTY", F_BN), ("BSE SENSEX", F_SX), ("MCX crude", F_CR), ("MCX gold", F_GD), ("MCX silver", F_SV),
                       ("Currency USDINR", F_US), ("Crypto BTC", F_BT), ("Forex EURUSD", F_EUR), ("Global US500", F_US5)):
        reset()
        u = user()
        lots = fill_to(u, tok, "BUY", share=1.0)
        while lots and isinstance(order(u, tok, "BUY", 1), Order):          # top up one lot at a time until refused
            lots += 1
        x = notional(u) / 1_000_000 or 1e-9
        f = funds(u)
        say(f"   {label:16s} {lots:6d} lots, position value {notional(u):14,.0f} = {x:5.1f}x the coins; margin used {f['used_margin']:,.0f}; a move of {100 / x:.2f}% against it equals all the coins")


# =====================================================================================================================
def block_two():
    """Worst loser first, with two futures per market and with a future plus a sold option."""
    say("\n== worst loser first: two losers per account, every market ==")
    for market, (fut, opt, fut2, _) in MARKETS.items():
        reset()
        u = user()
        a, b = feed.instruments[fut], feed.instruments[fut2]
        fill_to(u, fut, "BUY", 0.4); fill_to(u, fut2, "BUY", 0.38)
        la, lb = lots_of(u, fut), lots_of(u, fut2)
        feed.move(a.name, BASE[a.name] * 0.99); feed.move(b.name, BASE[b.name] * 0.97)       # the SECOND one is the worse loser
        engine._ledger(db, u, -(funds(u)["available"] + 5_000), "ADMIN_DEBIT", "coins taken out: 5,000 short"); db.commit()
        passes()
        so = sys_orders(u)
        ok(f"{market} two losers: the worse loser ({b.symbol}) is cut first, the other is not touched, only the lots needed",
           so and all(o.token == fut2 for o in so) and lots_of(u, fut) == la and funds(u)["available"] >= 0 and len(charges(u)) == len(so),
           f"{[(o.symbol, o.qty // feed.instruments[o.token].lot_size) for o in so]} {la}->{lots_of(u, fut)} {lb}->{lots_of(u, fut2)} avail {funds(u)['available']:,.0f}")
        say(f"   {market:9s} {a.symbol} {la}->{lots_of(u, fut)} lots (-1%), {b.symbol} {lb}->{lots_of(u, fut2)} lots (-3%), charge {-sum(l.amount for l in charges(u)):,.2f} on {len(so)} order(s)")


def block_stop():
    """A resting stop-loss in a gap: it fills at the price after the gap, not at its trigger."""
    say("\n== a resting stop-loss 2% under the market, then a 5% / 10% gap ==")
    for market, (fut, _, _, _) in MARKETS.items():
        for pct in (5, 10):
            reset()
            ins = feed.instruments[fut]
            u = user()
            lots = fill_to(u, fut, "BUY")
            trig = round(BASE[ins.name] * 0.98, 4)
            left, cap = lots, cap_of(ins)
            while left > 0:                                    # one stop per order the exchange would take
                o = order(u, fut, "SELL", min(left, cap), "SL", trigger_price=trig); left -= min(left, cap)
            want = (trig - db.query(Position).filter_by(user_id=u.id, token=fut, is_closed=False).first().avg_price) * qty(u, fut) * engine.vf(ins)
            feed.move(ins.name, BASE[ins.name] * (1 - pct / 100))
            engine._pending_scheduled.clear()
            run(engine._process_pending(fut, feed.prices[fut]["ltp"])); db.expire_all()
            f = funds(u)
            ok(f"{market} stop in a {pct}% gap: the stop closes the whole position by itself (no auto square-off charge)",
               qty(u, fut) == 0 and not sys_orders(u), f"left {lots_of(u, fut)} sys {len(sys_orders(u))}")
            say(f"   {market:9s} {pct:2d}% gap: {lots} lots, stop at -2% would have lost {c(want)}; filled at the gap price: coins now {c(f['balance'])} (Net {c(f['balance'] - 1_000_000)})")


def block_thin():
    """A thin book: the square-off cannot close what it needs in one pass; and the Master's Square off with a stop resting."""
    say("\n== thin book (rows 22, 86): margin shortfall on MCX with buyers for 1 lot a level, five levels; Master's Square off with a stop ==")
    reset()
    u = user()
    lots = fill_to(u, F_CR, "BUY")
    feed.depth[F_CR] = 1                                       # five levels of one lot each
    feed.move("CRUDEOIL", 5800 * 0.905)
    seq = []
    for i in range(8):
        before = lots_of(u, F_CR); passes(); seq.append(before - lots_of(u, F_CR))
        if not funds(u)["margin_short"]:
            break
    f = funds(u)
    ok("thin crude, 9.5% gap: closed pass by pass, never more than the book shows, covered in the end", max(seq) <= 5 and not f["margin_short"], f"{seq} {f}")
    ok("thin crude: one charge per system order", len(charges(u)) == len(sys_orders(u)))
    say(f"   crude {lots} lots, 9.5% gap, 5 lots visible per pass: closed per pass {seq}; {len(sys_orders(u))} orders, charges {-sum(l.amount for l in charges(u)):,.0f}; "
        f"available {c(f['available'])}, {lots_of(u, F_CR)} lots left")
    # Master's Square off: part can be closed, the user has a stop for the whole position
    reset()
    u = user()
    order(u, F_CR, "BUY", 8)
    st = order(u, F_CR, "SELL", 8, "SL", trigger_price=5500.0)
    feed.depth[F_CR] = 1; feed.move("CRUDEOIL", 5790)
    r = run(M._squareoff(SessionLocal(), db.get(User, u.id))); db.expire_all()
    st = db.get(Order, st.id)
    ok("Master's Square off on a thin book: 5 of 8 crude lots closed, the user is told nothing is cancelled: his stop stays, cut to the 3 lots left",
       lots_of(u, F_CR) == 3 and st.status == "OPEN" and st.lots == 3 and r["closed"] == 0 and r["errors"], f"{lots_of(u, F_CR)} {st.status} {st.lots} {r}")
    say(f"   Master's Square off, buyers for 5 of 8: {r['errors']}; the user's stop: {st.status}, {st.lots} lots, note '{st.reason}'")
    engine._consumed.clear(); feed.move("CRUDEOIL", 5789)
    r2 = run(M._squareoff(SessionLocal(), db.get(User, u.id))); db.expire_all()
    ok("Master's Square off pressed again: flat, and only now is the stop cancelled", lots_of(u, F_CR) == 0 and db.get(Order, st.id).status == "CANCELLED" and r2["closed"] == 1, f"{r2}")


# =====================================================================================================================
def _clock(hh, mm, ss=0, day="2026-12-09"):
    os.environ["PT_FAKE_NOW"] = f"{day}T{hh:02d}:{mm:02d}:{ss:02d}"


OLD, NEW = -50_000.0, 50_000.0       # added to now: a price from before the opening / a price of the new session


def block_open():
    """Shut market, then an opening with a gap; the opening seconds; rows 51, 80, 87."""
    say("\n== opening with a gap, the opening seconds (rows 51, 80, 87) ==")
    for market, fut, other, open_at in (("NSE", F_N, F_BN, (9, 15)), ("BSE", F_SX, F_BX, (9, 15)), ("MCX", F_CR, F_GD, (9, 0)), ("Currency", F_US, F_EU, (9, 0))):
        for pct in (5, 10):
            reset()
            ins, ins2 = feed.instruments[fut], feed.instruments[other]
            u = user()
            fill_to(u, fut, "BUY", 0.8)
            lots = lots_of(u, fut)
            W.remember_marks(engine, db); db.commit()
            E.ENFORCE_MARKET_HOURS = True
            _clock(23, 58, day="2026-12-08")                                   # everything Indian is shut
            W.remember_marks(engine, db); db.commit()
            feed.move(ins.name, BASE[ins.name] * (1 - pct / 100), ts=time.time() + OLD)      # a stray quote while shut
            passes()
            f0 = funds(u)
            shut_ok = not sys_orders(u) and abs(f0["unrealised"]) < abs(notional(u)) * 0.002
            _clock(open_at[0], open_at[1], 1)                                  # the opening second: nothing of the new session yet
            passes()
            r = order(u, fut, "SELL", 1)
            first_ok = not sys_orders(u) and isinstance(r, str)
            feed.move(ins.name, BASE[ins.name] * (1 - pct / 100), ts=time.time() + NEW)      # the first price of the session: the gap
            passes(2)
            f1 = funds(u)
            tag = f"{market} opening {pct}% lower"
            ok(f"{tag}: while shut a stray quote moves nothing (closing price kept), nothing squared off", shut_ok, f"{f0}")
            ok(f"{tag}: in the opening second nothing is squared off and the user's order is refused", first_ok, f"{r}")
            ok(f"{tag}: on the first price the account is judged: covered or flat", (not f1["margin_short"]) or lots_of(u, fut) == 0, f"{f1}")
            say(f"   {tag:28s}: {lots}->{lots_of(u, fut)} lots, Net Balance {c(f1['equity'])}, {len(sys_orders(u))} system orders; opening-second order: {str(r)[:60]}")
    # calendar spread in the opening seconds (owed): long the near month, short the next month of one underlying
    for market, near_, far_, open_at, name in (("NSE", F_N, F_N2, (9, 15), "NIFTY"), ("MCX", F_CR, F_CR2, (9, 0), "CRUDEOIL")):
        for pct, first in ((5, "long"), (5, "short"), (10, "long"), (10, "short")):
            reset()
            u = user()
            fill_to(u, near_, "BUY", 0.4); n1 = lots_of(u, near_)
            for _ in range(n1):
                if isinstance(order(u, far_, "SELL", 1), str):
                    break
            n2 = -lots_of(u, far_)
            E.ENFORCE_MARKET_HOURS = True
            _clock(23, 58, day="2026-12-08"); W.remember_marks(engine, db); db.commit()
            _clock(open_at[0], open_at[1], 3)
            for t in (near_, far_):
                feed.prices[t]["ts"] = time.time() + OLD
            # the opening is pct lower; only ONE leg has its first price (the losing long, or the winning short)
            feed.und[name] = BASE[name] * (1 - pct / 100)
            feed.book(near_ if first == "long" else far_, ts=time.time() + NEW)
            half = engine._half_priced(db, u.id)
            passes(2)
            mid_sys = len(sys_orders(u)); fm = funds(u)
            feed.book(far_ if first == "long" else near_, ts=time.time() + NEW)      # the other leg opens
            passes(2)
            f2 = funds(u)
            tag = f"{market} calendar spread ({n1} long near, {n2} short next), opening {pct}% lower, {first} leg priced first"
            ok(f"{tag}: not judged while one leg has no price, nothing squared off", half and mid_sys == 0, f"half {half} sys {mid_sys} {fm}")
            ok(f"{tag}: with both legs priced the hedged account keeps every lot", lots_of(u, near_) == n1 and -lots_of(u, far_) == n2 and not sys_orders(u),
               f"{lots_of(u, near_)} {lots_of(u, far_)} {len(sys_orders(u))} {f2}")
            # after the 30 s wait with one leg still unpriced, the account IS judged on what there is
            if first == "long":
                reset(); u = user(); fill_to(u, near_, "BUY", 0.4); n1 = lots_of(u, near_)
                for _ in range(n1):
                    order(u, far_, "SELL", 1)
                E.ENFORCE_MARKET_HOURS = True
                _clock(23, 58, day="2026-12-08"); W.remember_marks(engine, db); db.commit()
                _clock(open_at[0], open_at[1], 45)
                feed.prices[far_]["ts"] = time.time() + OLD
                feed.und[name] = BASE[name] * (1 - pct / 100); feed.book(near_, ts=time.time() + NEW)
                passes(2)
                f3 = funds(u)
                say(f"   {tag}: kept. If the short leg has no price for 45 s: {n1}->{lots_of(u, near_)} long lots, {len(sys_orders(u))} system orders, Net {c(f3['equity'])} (short leg still at its closing price)")
    # row 51: a feed that is down / silent at the moment the account is short
    reset()
    u = user(); fill_to(u, F_N, "BUY"); n = lots_of(u, F_N)
    feed.move("NIFTY", 24300 * 0.9); feed.connected = False
    passes(2); down = len(sys_orders(u))
    feed.connected = True; passes(2)
    ok("row 51 / 66: feed down in a 10% gap: nothing is closed at the old price; closed when the feed is back", down == 0 and sys_orders(u), f"{down} {len(sys_orders(u))}")
    say(f"   feed down during a 10% NIFTY gap: 0 orders while down; back: {n}->{lots_of(u, F_N)} lots, Net {c(funds(u)['equity'])}")


# =====================================================================================================================
def _week_setup(u, tok):
    """Friday: a winning round trip (the profit is in the coins until the cut-off), then the largest position those
    coins carry. The cut-off takes the profit out and leaves the account short of margin."""
    ins = feed.instruments[tok]
    _clock(11, 0, day="2026-12-11")
    fill_to(u, tok, "BUY", 0.8)
    feed.move(ins.name, BASE[ins.name] * (1.004 if ins.exchange in ("CRYPTO", "FOREX") else 1.03))
    while lots_of(u, tok) > 0:
        order(u, tok, "SELL", min(lots_of(u, tok), cap_of(ins)))
    db.expire_all()
    fill_to(db.get(User, u.id), tok, "BUY", 0.97)
    return lots_of(u, tok)


def block_week():
    """Across a weekly cut-off: shortfall warning, the Monday 9:15 reminder, the 12 noon square-off; rows 45, 62."""
    say("\n== weekly cut-off (rows 45, 62): warning Sunday, reminder Monday 9:15, square-off Monday 12 noon ==")
    from datetime import date
    for market, tok in (("Crypto", F_BT), ("Forex", F_EUR), ("MCX", F_CR)):
        reset()
        ins = feed.instruments[tok]
        u = user()
        n = _week_setup(u, tok)
        W.remember_marks(engine, db); db.commit()
        we = date(2026, 12, 13)
        _clock(23, 59, 59, day="2026-12-13")
        s = W.close_week(engine, db, we, exact=True); db.commit(); db.expire_all()
        f = funds(u)
        a = [x["title"] for x in alerts(u)]
        ok(f"{market} week: after the cut-off the account is short and is warned, nothing is squared off", f["margin_short"] and any("shortfall after weekly" in t for t in a) and s.get("short"),
           f"{f} {a}")
        _clock(0, 5, day="2026-12-14"); passes(2)
        ok(f"{market} week: Sunday night nothing is squared off", not sys_orders(u) and lots_of(u, tok) == n)
        # row 62: inside the grace time a stop that only closes is taken although Available is below zero; a new position is refused
        E.ENFORCE_MARKET_HOURS = False
        trig = round(feed.prices[tok]["ltp"] * 0.97, 4)
        st = order(u, tok, "SELL", min(n, cap_of(ins)), "SL", trigger_price=trig)
        more = order(u, tok, "BUY", 1)
        ok(f"{market} week (row 62): a stop that only closes is accepted while Available is below zero; a new lot is refused",
           isinstance(st, Order) and st.status == "OPEN" and isinstance(more, str), f"{st if isinstance(st, str) else st.status} / {more}")
        if isinstance(st, Order):
            engine.cancel_order(db, u, st.id)
        _clock(9, 16, day="2026-12-14"); passes(2)
        a = [x["title"] for x in alerts(u)]
        ok(f"{market} week: Monday 9:16 the reminder is there, still nothing squared off", any(t.startswith("Reminder") for t in a) and not sys_orders(u), f"{a}")
        _clock(11, 59, day="2026-12-14"); passes(2)
        before = len(sys_orders(u))
        # row 45: a hard move inside the grace time: the deep-loss margin call is not held back by it
        _clock(12, 0, 30, day="2026-12-14"); passes(2)
        f2 = funds(u); so = sys_orders(u)
        ok(f"{market} week: nothing before noon; at 12:00:30 only the lots needed are closed", before == 0 and so and not f2["margin_short"] and lots_of(u, tok) > 0, f"{before} {len(so)} {f2}")
        say(f"   {market:7s} {n} lots, short by {c(f['available'])} after the cut-off; warned, reminded 9:15; noon: {n}->{lots_of(u, tok)} lots, {len(so)} order(s), charge {-sum(l.amount for l in charges(u)):,.2f}")
    # row 45: a gap INSIDE the grace time
    for market, tok in (("Crypto", F_BT), ("MCX", F_CR)):
        reset()
        ins = feed.instruments[tok]; u = user()
        n = _week_setup(u, tok)
        W.remember_marks(engine, db); db.commit()
        _clock(23, 59, 59, day="2026-12-13"); W.close_week(engine, db, date(2026, 12, 13), exact=True); db.commit()
        _clock(10, 0, day="2026-12-14"); passes()
        gap = 5 if market == "Crypto" else 2
        feed.move(ins.name, feed.und[ins.name] * (1 - gap / 100)); passes(2)
        f = funds(u); so = sys_orders(u)
        full = [o for o in so if (o.reason or "").startswith("Liquidated")]
        say(f"   {market:7s} {gap}% gap at Monday 10:00, inside the grace time: {n}->{lots_of(u, tok)} lots, {len(so)} system orders ({len(full)} margin call), Net {c(f['equity'])}, available {c(f['available'])}")
        if market == "Crypto":
            ok("Crypto week (row 45): a deep loss inside the grace time is still closed by the margin call", bool(full) and lots_of(u, tok) == 0, f"{len(so)}")
        else:
            ok("MCX week (row 45): inside the grace time a 2% gap (not deep enough for the margin call) closes nothing before noon", not so, f"{[(o.reason or '')[:20] for o in so]}")
            _clock(12, 0, 30, day="2026-12-14"); passes(2); f = funds(u)
            ok("MCX week (row 45): at noon the lots needed are closed", sys_orders(u) and not f["margin_short"] and lots_of(u, tok) > 0, f"{f}")
            say(f"           at 12:00:30: {n}->{lots_of(u, tok)} lots, {len(sys_orders(u))} system order(s), available {c(f['available'])}")


# =====================================================================================================================
def _hold(on):
    set_setting(db, "min_hold_sec", "60" if on else "0")


def _age_trades(u, secs):
    """Make this account's trades `secs` older (the minute has passed)."""
    for t in db.query(Trade).filter_by(user_id=u.id).all():
        t.created_at = t.created_at - timedelta(seconds=secs)
    db.commit()


def block_hold():
    """(a) Minimum holding time 60 s: a gap inside the minute."""
    say("\n== (a) minimum holding time 60 s: a 5% / 10% gap inside the first minute ==")
    out = {}
    for market, (fut, _, _, _) in MARKETS.items():
        for pct in (5, 10):
            row = {}
            for hold in (False, True):
                reset(); _hold(hold)
                ins = feed.instruments[fut]
                u = user()
                lots = fill_to(u, fut, "BUY")
                trig = round(BASE[ins.name] * 0.98, 4)
                left, cap, stops = lots, cap_of(ins), []
                while left > 0:
                    stops.append(order(u, fut, "SELL", min(left, cap), "SL", trigger_price=trig)); left -= min(left, cap)
                placed = all(isinstance(s, Order) and s.status == "OPEN" for s in stops)
                exit_now = order(u, fut, "SELL", 1) if hold else None
                feed.move(ins.name, BASE[ins.name] * (1 - pct / 100))
                engine._pending_scheduled.clear(); run(engine._process_pending(fut, feed.prices[fut]["ltp"])); db.expire_all()
                held_back = lots_of(u, fut) == lots and all(db.get(Order, s.id).status == "OPEN" for s in stops)
                exit_gap = order(u, fut, "SELL", 1) if hold else None
                f_wait = funds(u)
                passes()                                              # the automatic square-off never waits
                f_auto = funds(u); so = sys_orders(u); after_auto = lots_of(u, fut)
                st_after = [(db.get(Order, s.id).status, db.get(Order, s.id).lots) for s in stops]
                # the price stays at the gap; the minute ends; the next price message reaches the stop
                _age_trades(u, 61)
                feed.touch(); engine._consumed.clear(); engine._pending_scheduled.clear()
                run(engine._process_pending(fut, feed.prices[fut]["ltp"])); db.expire_all()
                f_end = funds(u)
                fills = [o for o in db.query(Order).filter_by(user_id=u.id, order_type="SL", status="FILLED").all()]
                row[hold] = dict(lots=lots, placed=placed, exit_now=exit_now, held_back=held_back, exit_gap=exit_gap, wait=f_wait, auto=f_auto, sys=len(so), after_auto=after_auto,
                                 st_after=st_after, end=f_end, flat=lots_of(u, fut) == 0, fill=[o.fill_price for o in fills], charge=-sum(l.amount for l in charges(u)),
                                 alert=[x["text"] for x in alerts(u)], msgs=msgs(u))
            off, on = row[False], row[True]
            tag = f"{market} hold 60 s, {pct}% gap"
            ok(f"{tag}: the stop may be placed at once, the Exit is refused with both times", on["placed"] and isinstance(on["exit_now"], str) and "can be reduced or closed from" in on["exit_now"], f"{on['exit_now']}")
            ok(f"{tag}: inside the minute the triggered stop is held back (it stays waiting, nothing sold by the user)", on["held_back"], f"{on['st_after']}")
            ok(f"{tag}: the Exit inside the minute is refused also after the gap", isinstance(on["exit_gap"], str), f"{on['exit_gap']}")
            ok(f"{tag}: the automatic square-off does not wait for the minute", on["sys"] > 0 or not on["wait"]["margin_short"], f"{on['sys']} {on['wait']}")
            ok(f"{tag}: after the automatic square-off the account is covered or flat", (not on["auto"]["margin_short"]) or on["after_auto"] == 0, f"{on['auto']}")
            ok(f"{tag}: when the minute ends the stop sells what is left by itself, at the price of that moment", on["flat"], f"{on['st_after']} {on['fill']}")
            ok(f"{tag}: without the rule the stop closes everything at the gap price, no system order", off["flat"] and off["sys"] == 0)
            worse = on["end"]["balance"] - off["end"]["balance"]
            out[(market, pct)] = (off, on, worse)
            say(f"   {market:9s} {pct:2d}% gap, {on['lots']} lots: rule off: stop fills at the gap, coins {c(off['end']['balance'])}. Rule on: stop held; auto square-off {on['lots']}->{on['after_auto']} lots "
                f"({on['sys']} orders, charge {on['charge']:,.0f}); at 60 s the stop sells the rest at {on['fill'][:1]}; coins {c(on['end']['balance'])}. The rule costs {c(worse)} if the price stays; "
                f"each further 1% fall in the minute costs {c(-on['after_auto'] * feed.instruments[fut].lot_size * BASE[feed.instruments[fut].name] * 0.01 * engine.vf(feed.instruments[fut]))} more")
    off, on, _ = out[("NSE", 10)]
    say("   what the user is told (NSE, 10%):")
    say("     Exit pressed inside the minute:", on["exit_now"])
    for mm in on["msgs"]:
        say("     message:", mm)
    for a in on["alert"]:
        say("     pop-up:", a.replace("\n", " / "))
    # a slide INSIDE the minute with nothing the user can do: how far does the account fall before the square-off acts?
    say("   a fall that goes on during the whole minute (10% reached in 20 steps, one margin pass per step), stop at -2% held back:")
    for market, (fut, _, _, _) in MARKETS.items():
        res = {}
        for hold in (False, True):
            reset(); _hold(hold)
            ins = feed.instruments[fut]; u = user(); lots = fill_to(u, fut, "BUY")
            trig = round(BASE[ins.name] * 0.98, 4); left, cap = lots, cap_of(ins)
            while left > 0:
                order(u, fut, "SELL", min(left, cap), "SL", trigger_price=trig); left -= min(left, cap)
            low = 0.0
            for s in range(1, 21):
                feed.move(ins.name, BASE[ins.name] * (1 - 0.10 * s / 20))
                engine._pending_scheduled.clear(); run(engine._process_pending(fut, feed.prices[fut]["ltp"])); db.expire_all()
                passes()
                low = min(low, funds(u)["equity"] - 1_000_000)
            _age_trades(u, 61); feed.touch(); engine._consumed.clear(); engine._pending_scheduled.clear()
            run(engine._process_pending(fut, feed.prices[fut]["ltp"])); db.expire_all()
            res[hold] = (funds(u)["balance"], len(sys_orders(u)), -sum(l.amount for l in charges(u)), lots_of(u, fut))
        ok(f"{market} hold, 10% slide: flat at the end of the minute", res[True][3] == 0, f"{res[True]}")
        say(f"     {market:9s} rule off: coins end {c(res[False][0])} (stop sold all at -2.5%). Rule on: coins end {c(res[True][0])}, {res[True][1]} system orders, charges {res[True][2]:,.0f}: "
            f"{c(res[True][0] - res[False][0])} worse")
    reset()
    return out


# =====================================================================================================================
async def _slide_task(names, total_pct, secs, stop):
    """The underlyings fall by total_pct over `secs` real seconds, a new price four times a second."""
    t0 = time.time()
    while not stop.is_set():
        k = min(1.0, (time.time() - t0) / secs)
        for n in names:
            feed.move(n, BASE[n] * (1 - total_pct / 100 * k), fresh_book=False)
        await asyncio.sleep(0.25)


async def _delay_run(market, toks, guard_on, total_pct=6.0, secs=12.0):
    set_setting(db, "order_delay_sec", "1.5" if guard_on else "0"); set_setting(db, "order_gap_sec", "1" if guard_on else "0")
    set_setting(db, "fresh_price_sec", "3" if guard_on else "0")
    M._last_order_at.clear()
    u = user()
    for t in toks:
        fill_to(u, t, "BUY", 0.8 / len(toks))
    names = [feed.instruments[t].name for t in toks]
    stop = asyncio.Event()
    task = asyncio.ensure_future(_slide_task(names, total_pct, secs, stop))
    t0 = time.time()
    await asyncio.sleep(2.0)                                   # the user sees the fall after 2 s and exits all three as fast as the app lets him
    log, refused, pending = [], [], list(toks)

    async def liq():
        while not stop.is_set():
            await engine._check_liquidations()
            await asyncio.sleep(3)
    lt = asyncio.ensure_future(liq())
    while pending and time.time() - t0 < secs + 6:
        t = pending[0]
        n = abs(lots_of(u, t))
        if n == 0:
            pending.pop(0); continue
        sent = time.time() - t0
        r = await door(u, t, "SELL", min(n, cap_of(feed.instruments[t])))
        if isinstance(r, str):
            refused.append((round(sent, 2), r[:60])); await asyncio.sleep(0.2); continue
        log.append((feed.instruments[t].symbol, round(sent, 2), round(time.time() - t0, 2), r.get("fill_price")))
        if lots_of(u, t) == 0:
            pending.pop(0)
    # a second press inside the same second (while short of margin or not): is it refused?
    stop.set(); await task; lt.cancel()
    db.expire_all()
    return u, log, refused, time.time() - t0


def block_delay():
    """(b) the 1.5 s wait and one order a second, in a slide with three losing positions."""
    say("\n== (b) the 1.5 s wait and one order a second: three losing positions, a 6% slide in 12 s, the user exits from second 2 ==")
    for market, toks in (("NSE / MCX", (F_N, F_BN, F_CR)), ("Crypto / Forex / Global", (F_BT, F_EUR, F_US5)), ("Currency / MCX", (F_US, F_EU, F_GM))):
        res = {}
        import types
        M.crypto = M.forex = types.SimpleNamespace(connected=True)      # the door asks whether these two feeds are connected
        for on in (False, True):
            reset()
            u, log, refused, took = run(_delay_run(market, toks, on))
            f = funds(u)
            res[on] = (f["balance"], log, refused, len(sys_orders(u)), -sum(l.amount for l in charges(u)))
        reset()
        off, on_ = res[False], res[True]
        say(f"   {market}: rule off: coins end {c(off[0])}, exits filled at s {[x[2] for x in off[1]]}, {off[3]} system orders. Rule on: coins end {c(on_[0])}, exits sent/filled at s "
            f"{[(x[1], x[2]) for x in on_[1]]}, {on_[3]} system orders (charges {on_[4]:,.0f}), refusals {on_[2][:3]}. The rules cost {c(on_[0] - off[0])}")
    # "One order at a time" while short of margin
    reset()
    set_setting(db, "order_delay_sec", "1.5"); set_setting(db, "order_gap_sec", "1"); set_setting(db, "fresh_price_sec", "3")
    M._last_order_at.clear()
    u = user(); fill_to(u, F_N, "BUY", 0.45); fill_to(u, F_BN, "BUY", 0.35)
    feed.move("NIFTY", 24300 * 0.93); feed.move("BANKNIFTY", 52400 * 0.93)
    short = funds(u)["margin_short"]

    async def two():
        async def keep():
            for _ in range(12):
                feed.touch(); await asyncio.sleep(0.25)
        k = asyncio.ensure_future(keep())
        a = asyncio.ensure_future(door(u, F_N, "SELL", 1))
        await asyncio.sleep(0.3)
        b = await door(u, F_BN, "SELL", 1)
        a = await a; await k
        return a, b
    a, b = run(two())
    ok("(b) short of margin: the second Exit inside one second is refused with 'One order at a time', the first is filled after its wait",
       short and isinstance(a, dict) and a["status"] == "FILLED" and isinstance(b, str) and "One order at a time" in b, f"short {short} / {a} / {b}")
    say(f"   account short of margin ({short}): Exit 1 -> {a['status'] if isinstance(a, dict) else a}; Exit 2 of ANOTHER contract 0.3 s later -> {b}")
    reset()


# =====================================================================================================================
def block_stale():
    """(c) the fresh-price rule: a contract whose price is old and cannot be had fresh."""
    say("\n== (c) fresh-price rule: the contract's price is more than 3 s old and no fresh quote can be had ==")
    for market, fut, other in (("NSE", F_N, F_BN), ("MCX", F_CR, F_GD), ("Currency", F_US, F_EU), ("BSE", F_SX, F_BX)):
        for pct in (5, 10):
            reset()
            set_setting(db, "fresh_price_sec", "3")
            ins = feed.instruments[fut]
            u = user()
            lots = fill_to(u, fut, "BUY")
            old_px = feed.prices[fut]["bid"]
            feed.frozen.add(fut)
            feed.prices[fut]["ts"] = feed.prices[fut]["ltt"] = time.time() - 10        # its last price is 10 s old; the source gives nothing new
            # the real market gaps: the index / the other contracts show it, this contract's quote does not
            feed.move(ins.name, BASE[ins.name] * (1 - pct / 100))
            r = run(door(u, fut, "SELL", 1))
            f0 = funds(u)
            true_unreal = (feed.fair(ins) - db.query(Position).filter_by(user_id=u.id, token=fut, is_closed=False).first().avg_price) * qty(u, fut) * engine.vf(ins)
            passes(2)
            f1 = funds(u)
            tag = f"{market} stale contract, real market {pct}% lower"
            ok(f"{tag}: the user's Exit is refused with 'try again'", isinstance(r, str) and "try again" in r, f"{r}")
            valued_old = abs(f0["unrealised"]) < abs(true_unreal) * 0.05
            say(f"   {tag}: Exit -> {str(r)[:95]}")
            say(f"      margin pass: position valued at the OLD price {old_px} (open P&L shown {c(f0['unrealised'])}, real {c(true_unreal)}): no warning, no square-off: {len(sys_orders(u))} system orders, "
                f"margin_short {f1['margin_short']}; hidden loss {c(true_unreal)} on {lots} lots")
            ok(f"{tag}: (measured, known gap) the margin pass values the contract at its old price", valued_old, f"{f0}")
            # now the account is short for ANOTHER reason (coins taken out): what does the square-off do with the stale contract?
            engine._ledger(db, u, -(funds(u)["available"] + 20_000), "ADMIN_DEBIT", "coins taken out: 20,000 short"); db.commit()
            passes()
            so = sys_orders(u)
            if so:
                say(f"      account made short by 20,000: the automatic square-off SELLS {sum(o.qty for o in so) // ins.lot_size} lot(s) of the stale contract at {so[0].fill_price} "
                    f"(old price {old_px}; the real market is at {feed.fair(ins):,.2f}): {c((so[0].fill_price - feed.fair(ins)) * so[0].qty * engine.vf(ins))} better for the user than a real close")
            else:
                say("      account made short by 20,000: the automatic square-off does not touch the stale contract")
            # the quote comes back: the gap is seen at once
            feed.frozen.discard(fut); feed.move(ins.name, feed.und[ins.name]); passes(2)
            f2 = funds(u)
            say(f"      quote back: {lots}->{lots_of(u, fut)} lots, Net Balance {c(f2['equity'])}, {len(sys_orders(u))} system orders")
    reset()


# =====================================================================================================================
def block_thinfut():
    """(d) thin-futures rule: exit yes, add no; the automatic square-off on a wide book; slippage on whom."""
    say("\n== (d) thin future: book wider than 0.15% ==")
    for market, fut in (("NSE", F_N), ("BSE", F_SX), ("MCX", F_CR), ("Currency", F_US)):
        reset()
        ins = feed.instruments[fut]
        u = user(5_000_000)
        lots = fill_to(u, fut, "BUY", 0.6)
        set_setting(db, "fut_max_spread_pct", "0.15"); set_setting(db, "fut_max_trade_age_sec", "120"); set_setting(db, "market_slippage_pct", "0.02")
        feed.spread[fut] = 0.6; feed.move(ins.name, BASE[ins.name])
        bid, ask = feed.prices[fut]["bid"], feed.prices[fut]["ask"]
        add = order(u, fut, "BUY", 1)
        ex = order(u, fut, "SELL", 1)
        ok(f"{market} thin future: adding is refused ('Thin liquidity alert'), an exit is taken", isinstance(add, str) and add.startswith("Thin liquidity alert") and isinstance(ex, Order) and ex.status == "FILLED",
           f"{add} / {ex}")
        nd = 4 if ins.exchange == "CDS" else 2
        slip_px = round(bid * (1 - 0.0002), nd)
        ok(f"{market} thin future: the user's own exit carries the 0.02% slippage under the bid", isinstance(ex, Order) and abs(ex.fill_price - slip_px) < 10 ** -nd, f"{ex.fill_price if isinstance(ex, Order) else ex} vs {slip_px} (bid {bid})")
        # automatic square-off on the wide book
        engine._ledger(db, u, -(funds(u)["available"] + 10_000), "ADMIN_DEBIT", "coins taken out: 10,000 short"); db.commit()
        feed.move(ins.name, BASE[ins.name]); bid = feed.prices[fut]["bid"]
        passes()
        so = sys_orders(u)
        ok(f"{market} thin future: the automatic square-off closes on the wide book, at the bid itself (no slippage), with its charge", so and abs(so[0].fill_price - bid) < 10 ** -nd and len(charges(u)) == len(so),
           f"{[(o.fill_price, o.reason) for o in so]} bid {bid}")
        # the Master's Square off
        feed.move(ins.name, BASE[ins.name]); bid = feed.prices[fut]["bid"]
        n_before = db.query(Order).filter_by(user_id=u.id).count()
        r = run(M._squareoff(SessionLocal(), db.get(User, u.id))); db.expire_all()
        mo = db.query(Order).filter_by(user_id=u.id).order_by(Order.id.desc()).first()
        with_slip = abs(mo.fill_price - round(bid * (1 - 0.0002), nd)) < 10 ** -nd and abs(mo.fill_price - bid) > 10 ** -nd / 2
        say(f"   {market:9s} book {bid} / {ask} ({(ask - bid) / ((ask + bid) / 2) * 100:.2f}% wide): add refused; own exit at {ex.fill_price if isinstance(ex, Order) else ex} (bid less 0.02%); "
            f"auto square-off at {so[0].fill_price if so else None} (the bid, no slippage, charge {-sum(l.amount for l in charges(u)):,.0f}); "
            f"Master's Square off at {mo.fill_price} = {'bid less 0.02%: WITH slippage' if with_slip else 'the bid: no slippage'} (note: {mo.reason})")
        ok(f"{market} thin future: Master's Square off closes the position", lots_of(u, fut) == 0 and r["closed"] == 1, f"{r}")
    # a book with one side empty
    reset(); u = user(); fill_to(u, F_CR, "BUY")
    feed.move("CRUDEOIL", 5800 * 0.9); feed.prices[F_CR]["bids"] = []; feed.prices[F_CR]["bid"] = None
    passes(2)
    say(f"   crude, 10% gap and NO buyer at all: {len(sys_orders(u))} system orders, position valued at the last trade; Net {c(funds(u)['equity'])}; tried again on every pass")
    ok("thin future, no buyers: nothing is closed at a made-up price", not sys_orders(u))
    reset()


# =====================================================================================================================
def block_expiry():
    """(e) the 7 Dec timing change: an expiring index contract waits from 3:30 pm for its settlement average."""
    say("\n== (e) expiry of an index contract under the 7 Dec rules: the wait for the 3:00-3:30 pm average ==")
    reset()
    os.environ["PT_EQ_NEW_FROM"] = "2026-12-01"
    day = "2026-12-08"                                                          # a Tuesday
    XF, XC = 70, 71
    feed.instruments[XF] = Instrument(XF, "NIFTY26D08FUT", "NIFTY", "NFO", "NFO-FUT", "FUT", day, 0, 75, 0.05)
    feed.instruments[XC] = Instrument(XC, "NIFTY26D0824300CE", "NIFTY", "NFO", "NFO-OPT", "CE", day, 24300, 75, 0.05)
    avg = {I_N: None}
    feed.has_expiry_average = True; feed.expiry_average = lambda tok, d: avg.get(tok)
    E.ENFORCE_MARKET_HOURS = True
    _clock(11, 0, day=day)
    feed.move("NIFTY", 24300, ts=time.time() + NEW); feed.move("BANKNIFTY", 52400, ts=time.time() + NEW)
    u = user(); mis = user()
    order(u, XF, "BUY", 2)                                                      # the expiring index future (long)
    fill_to(u, F_BN, "BUY", 0.5)                                                # his OTHER position
    bn0 = lots_of(u, F_BN)
    order(mis, XF, "BUY", 1, product="MIS")
    for p in db.query(Position).filter_by(user_id=mis.id).all():
        p.opened_at = datetime.fromisoformat(f"{day}T11:00:00") - IST
    db.commit()
    os.environ["PT_SESSION_END"] = "1"
    # owner's decision of 4 Dec 2026 ("match Zerodha"): from 7 Dec every NSE / BSE intraday position is squared off at
    # 3:26 pm, also one in the index contract expiring that day (until then: 3:20 pm for that contract)
    _clock(15, 25, day=day); run(engine.session_end_pass()); db.expire_all(); a = lots_of(mis, XF)
    _clock(15, 27, day=day); engine._consumed.clear(); run(engine.session_end_pass()); db.expire_all(); b = lots_of(mis, XF)
    os.environ.pop("PT_SESSION_END", None)
    ok("(e) an intraday position in the expiring index contract is squared off at 3:26 pm", a == 1 and b == 0, f"{a} -> {b}")
    say(f"   intraday lot in the expiring index future: 3:25 pm {a} lot, 3:27 pm {b} lots")
    _clock(15, 30, 5, day=day)
    feed.move("NIFTY", 24300, ts=time.time() + NEW)
    run(engine._settle_expired()); db.expire_all()
    waiting = lots_of(u, XF) == 2
    f0 = funds(u)
    p = db.query(Position).filter_by(user_id=u.id, token=XF, is_closed=False).first()
    ok("(e) at 3:30 pm the expired index future waits for the average (not settled)", waiting, f"{lots_of(u, XF)}")
    r = order(u, XF, "SELL", 1)
    ok("(e) during the wait the user cannot trade it", isinstance(r, str), f"{r}")
    # the index gaps 5% during the wait (the segment trades on to 3:45): the expired contract's own book stops
    feed.frozen.add(XF); feed.frozen.add(XC)
    feed.move("NIFTY", 24300 * 0.95, ts=time.time() + NEW)
    f1 = funds(u)
    val = engine.value_price(p)
    say(f"   3:30:05 pm, waiting: the expired future is valued at {val} (its own last exit price; the index is now {feed.und['NIFTY']:,.0f}, 5% lower); open P&L {c(f0['unrealised'])} -> {c(f1['unrealised'])}; "
        f"used margin still {f1['used_margin']:,.0f} (its margin stays blocked)")
    ok("(e) during the wait the expired contract keeps its last price for margin (a gap in the index does not move it)", abs(f1["unrealised"] - f0["unrealised"]) < 1.0, f"{f0['unrealised']} {f1['unrealised']}")
    passes(2)
    ok("(e) no margin call on the other positions from the index gap alone", lots_of(u, F_BN) == bn0 and not sys_orders(u), f"{bn0}->{lots_of(u, F_BN)}")
    # now the OTHER position gaps too and the account IS short: can the square-off touch the expired contract?
    feed.move("BANKNIFTY", 52400 * 0.95, ts=time.time() + NEW)
    passes(2)
    so = sys_orders(u)
    touched = [o for o in so if o.token == XF]
    f2 = funds(u)
    ok("(e) while it waits the expired contract cannot be squared off; the square-off works on the other positions only", not touched and lots_of(u, XF) == 2, f"{[(o.symbol, o.qty) for o in so]}")
    say(f"   BANKNIFTY gaps 5% too during the wait: system orders {[(o.symbol, o.qty // 35) for o in so]}; the expired future untouched ({lots_of(u, XF)} lots); available {c(f2['available'])}, short {f2['margin_short']}")
    # the average arrives at 3:31: settled at it; the hidden loss lands at once
    avg[I_N] = round(24300 * 0.985, 2)
    _clock(15, 31, 30, day=day); run(engine._settle_expired()); db.expire_all()
    f3 = funds(u)
    led = [l.note for l in db.query(Ledger).filter_by(user_id=u.id, kind="EXPIRY_SETTLEMENT").all()]
    ok("(e) at 3:31 pm the future is settled at the average", lots_of(u, XF) == 0 and any("settled @ 23935.5" in n for n in led), f"{led}")
    passes(2)
    f4 = funds(u)
    say(f"   3:31:30 pm: settled at the average {avg[I_N]:,.2f} ({led}); available {c(f3['available'])} -> after the next margin pass {c(f4['available'])}, BANKNIFTY {bn0}->{lots_of(u, F_BN)} lots, "
        f"{len(sys_orders(u))} system orders in all")
    # worst case of the wait: a sold index option, the index runs away, nothing is seen for up to ten minutes
    reset(); os.environ["PT_EQ_NEW_FROM"] = "2026-12-01"; E.ENFORCE_MARKET_HOURS = True
    feed.has_expiry_average = True; avg[I_N] = None; engine._exp_avg.clear()
    _clock(11, 0, day=day)
    feed.move("NIFTY", 24300, ts=time.time() + NEW)
    feed.book(XC, mid=60.0, ts=time.time() + NEW)
    u = user()
    one = engine.required_margin(db, feed.instruments[XC], "SELL", 75, 60.0)
    n = int(800_000 // one)
    order(u, XC, "SELL", n)
    _clock(15, 30, 5, day=day); feed.frozen.add(XC)
    feed.move("NIFTY", 24300, ts=time.time() + NEW)
    run(engine._settle_expired()); db.expire_all()
    feed.move("NIFTY", 24300 * 1.03, ts=time.time() + NEW); passes(2)
    fw = funds(u)
    say(f"   sold {n} lots of the expiring 24300 call (index at 24300 at 3:30). The index rises 3% during the wait: system orders {len(sys_orders(u))}, maintenance asked {fw['maintenance']:,.0f}, "
        f"Net Balance shown {c(fw['equity'])}, short {fw['margin_short']}")
    avg[I_N] = 24300.0
    _clock(15, 31, 30, day=day); run(engine._settle_expired()); db.expire_all()
    say(f"   settled at the average 24,300.00 (the 3:00-3:30 average does not include what happens after 3:30): Net Balance {c(funds(u)['equity'])}: the move after 3:30 costs the seller nothing")
    feed.has_expiry_average = False
    os.environ.pop("PT_EQ_NEW_FROM", None)
    for t in (XF, XC):
        feed.instruments.pop(t, None); feed.prices.pop(t, None)
    reset()


# =====================================================================================================================
def block_crowd():
    """R3: many accounts on the same side of one contract; what a bystander meets."""
    say("\n== many accounts on one side of one contract (deep book, thin book) and a bystander ==")
    for label, depth in (("deep book", None), ("thin book (5 lots a level)", 5)):
        reset()
        crowd = [user() for _ in range(10)]
        for u in crowd:
            fill_to(u, F_CR, "BUY")
        by = user(); order(by, F_CR, "BUY", 3)
        st = order(by, F_CR, "SELL", 3, "SL", trigger_price=5000.0)
        if depth:
            feed.depth[F_CR] = depth
        feed.move("CRUDEOIL", 5800 * 0.93)
        n = 0
        while n < 12 and any(funds(u)["margin_short"] and lots_of(u, F_CR) for u in crowd):
            run(engine._check_liquidations()); db.expire_all()            # the same book for everybody inside one pass
            r = order(by, F_CR, "SELL", 1) if n == 0 else None
            if n == 0:
                first = r
            engine._consumed.clear(); feed.move("CRUDEOIL", feed.und["CRUDEOIL"]); n += 1
        bid = feed.prices[F_CR]["bid"]
        ok(f"crowd, {label}: every account covered in the end; the bystander's position and stop untouched",
           not any(funds(u)["margin_short"] and lots_of(u, F_CR) for u in crowd) and db.get(Order, st.id).status == "OPEN" and db.get(Order, st.id).lots in (2, 3), f"{n}")
        say(f"   {label}: 10 accounts x {abs(lots_of(crowd[0], F_CR)) or 'some'} lots left, covered after {n} pass(es); the bystander's Exit of 1 lot right after the first pass: "
            f"{('filled at ' + str(first.fill_price) + ' (best bid ' + str(bid) + ')') if isinstance(first, Order) else first}")
    reset()


# =====================================================================================================================
def block_race():
    """The 1.5 s wait of an Exit against the automatic square-off and the user's own stop acting inside that wait."""
    say("\n== the Exit's 1.5 s wait against a square-off / a stop that acts inside the wait ==")
    import types
    M.crypto = M.forex = types.SimpleNamespace(connected=True)

    async def during(press, act, wait=0.5):
        async def keep():
            for _ in range(10):
                feed.touch(); await asyncio.sleep(0.2)
        k = asyncio.ensure_future(keep())
        t = asyncio.ensure_future(press())
        await asyncio.sleep(wait)
        await act()
        try:
            r = await t
        except HTTPException as e:
            r = f"{e.status_code} {e.detail}"
        except Exception as e:                                  # what the site would answer with "500 Internal Server Error"
            r = f"SERVER ERROR {type(e).__name__}: {e}"
        await k
        return r

    def guard(on):
        set_setting(db, "order_delay_sec", "1.5" if on else "0"); set_setting(db, "order_gap_sec", "1" if on else "0"); M._last_order_at.clear()

    async def close_btn(u, tok):
        d = SessionLocal()
        try:
            pos = d.query(Position).filter_by(user_id=u.id, token=tok, is_closed=False).first()
            return await M.close_position(pos.id, d.get(User, u.id), d)
        finally:
            d.close()

    # A. the order sheet's Exit (lots = the position when pressed) while the account is short: the square-off cuts lots inside the wait
    for market, fut in (("Currency", F_US), ("MCX", F_CR), ("Forex", F_EUR)):
        reset(); guard(True)
        ins = feed.instruments[fut]
        u = user(); n = fill_to(u, fut, "BUY")
        feed.move(ins.name, BASE[ins.name] * (0.992 if ins.exchange != "MCX" else 0.95))       # short of margin, not yet a margin call
        short = funds(u)["margin_short"]
        r = run(during(lambda: door(u, fut, "SELL", min(n, cap_of(ins))), engine._check_liquidations))
        left = lots_of(u, fut); cut = sum(o.qty for o in sys_orders(u)) // ins.lot_size
        refused = isinstance(r, str)
        say(f"   {market:9s} A. short of margin ({short}), Exit of all {n} lots pressed; 0.5 s later the square-off closes {cut}; the Exit after its wait: "
            f"{(r[:110] if refused else r['status'] + ' ' + str(r['lots']) + ' lots')}; position now {left} lots")
        ok(f"{market} A: the Exit sent for the whole position closes what the square-off left (not refused for coins, not short)", (not refused) and left == 0, f"{r if refused else r['status']} {left}")
        res_a = (refused, left)
    # B. 'Exit all at market' (closes by position) while a margin call closes the whole position inside the wait
    reset(); guard(True)
    u = user(); n = fill_to(u, F_BT, "BUY")
    feed.move("BTC", 95000 * 0.97)
    r = run(during(lambda: close_btn(u, F_BT), engine._check_liquidations))
    say(f"   Crypto    B. 'Exit all at market' pressed, the margin call closes all {n} lots inside the wait: the press is answered with: {str(r)[:150]}")
    ok("B: an Exit whose position was closed inside its wait is answered plainly, not with a server error", isinstance(r, str) and not r.startswith("SERVER ERROR"), str(r)[:200])
    # C. 'Exit all at market' while the square-off closes PART inside the wait
    reset(); guard(True)
    u = user(); n = fill_to(u, F_US, "BUY")
    feed.move("USDINR", 84.6 * 0.992)
    r = run(during(lambda: close_btn(u, F_US), engine._check_liquidations))
    ok("C: 'Exit all at market' sells exactly what the square-off left: flat, never short", lots_of(u, F_US) == 0 and isinstance(r, dict), f"{lots_of(u, F_US)} {str(r)[:120]}")
    say(f"   Currency  C. 'Exit all at market', the square-off takes {sum(o.qty for o in sys_orders(u)) // 1000} of {n} lots inside the wait: the Exit sells the rest ({r['order']['lots'] if isinstance(r, dict) else r}); flat")
    # D. the order sheet's Exit against the user's own stop for PART of the position, plenty of margin
    for g in (True,):
        reset(); guard(g)
        u = user(); order(u, F_CR, "BUY", 6)
        order(u, F_CR, "SELL", 2, "SL", trigger_price=5750.0)

        async def stop_hits():
            feed.move("CRUDEOIL", 5740.0, fresh_book=False)
            engine._pending_scheduled.clear(); await engine._process_pending(F_CR, 5740.0)
        r = run(during(lambda: door(u, F_CR, "SELL", 6), stop_hits))
        db.expire_all()
        say(f"   MCX       D. long 6 crude lots with a stop for 2; Exit of 6 pressed on the sheet; the stop fills inside the wait: the Exit -> {r['status'] if isinstance(r, dict) else r[:80]}; position now {lots_of(u, F_CR)} lots")
        ok("D: an Exit that crossed the user's own stop inside its wait leaves the account flat, never short", lots_of(u, F_CR) == 0, f"{lots_of(u, F_CR)} lots")
        res_d = lots_of(u, F_CR)
    reset()
    return res_a, res_d


# =====================================================================================================================
def block_mcall():
    """A margin call on a thin book while a stop-loss, a target and an opening limit rest (the fix released 3 Dec 2026):
    the opening limit, which blocks margin, is cancelled at once; the lots still open keep their stop and target."""
    say("\n== margin call on a thin book with a stop, a target and an opening limit resting (released 3 Dec) ==")
    for market, (fut, opt, fut2, _) in MARKETS.items():
        reset()
        ins = feed.instruments[fut]
        u = user(10_000_000.0)
        lots = fill_to(u, fut, "BUY", share=0.7)
        base = BASE[ins.name]
        nd = 4 if ins.exchange in ("CDS", "FOREX") else 2
        cap = cap_of(ins)
        stops, tgts = [], []
        left = lots
        while left > 0:
            n = min(left, cap); left -= n
            stops.append(order(u, fut, "SELL", n, "SL", trigger_price=round(base * 0.72, nd)))
            tgts.append(order(u, fut, "SELL", n, "LIMIT", limit_price=round(base * 1.05, nd)))
        i2 = feed.instruments[fut2]
        opener = order(u, fut2, "BUY", 1, "LIMIT", limit_price=round(BASE[i2.name] * 0.95, 4 if i2.exchange in ("CDS", "FOREX") else 2))
        ok(f"{market}: stop, target and opening limit rest", all(not isinstance(x, str) and x.status == "OPEN" for x in stops + tgts + [opener]), str([x if isinstance(x, str) else x.status for x in stops + tgts + [opener]]))
        blocked = opener.margin_blocked if not isinstance(opener, str) else 0
        feed.depth[fut] = max(1, lots // 15)         # buyers for about a third of the position (five levels together)
        seen = feed.depth[fut] * 5
        # how big a gap makes a margin call: equity < maintenance. Try 4%..14%
        hit = None
        for pct in [x / 2 for x in range(2, 50)]:
            feed.move(ins.name, base * (1 - pct / 100))
            f = funds(u)
            if f["maintenance"] > 0 and f["equity"] < f["maintenance"]:
                hit = pct; break
        before = lots_of(u, fut)
        passes()
        after1 = lots_of(u, fut)
        so = [db.get(Order, x.id) for x in stops]; to = [db.get(Order, x.id) for x in tgts]; op = db.get(Order, opener.id)
        mc = [o for o in sys_orders(u) if (o.reason or "").startswith("Liquidated")]
        rest_stop = sum(o.lots for o in so if o.status == "OPEN"); rest_tgt = sum(o.lots for o in to if o.status == "OPEN")
        ok(f"{market}: the gap of {hit}% is a margin call and sells only what the thin book shows", bool(mc) and 0 < after1 < before and before - after1 <= seen, f"hit {hit} {before}->{after1} seen {seen} mc {len(mc)}")
        ok(f"{market}: the opening limit (it blocks margin) is cancelled at once", op.status == "CANCELLED" and "margin call" in (op.reason or ""), f"{op.status} {op.reason}")
        ok(f"{market}: the lots still open keep their stop and their target, cut to the lots left", all(o.lots <= after1 for o in so + to if o.status == "OPEN") and rest_stop >= after1 and rest_tgt >= after1 and all(o.status == "OPEN" for o in so + to),
           f"left {after1}; stop {rest_stop} {[(o.status, o.lots, o.reason) for o in so][:2]}; target {rest_tgt}")
        ok(f"{market}: one auto square-off charge per system order", len(charges(u)) == len(sys_orders(u)), f"{len(charges(u))} {len(sys_orders(u))}")
        f1 = funds(u)
        # the book refills; the following passes close what the rule still asks for; in the end nothing rests without a position
        n = 0
        while n < 12:
            engine._consumed.clear(); feed.move(ins.name, base * (1 - hit / 100) * (1 - 0.0001 * (n + 1))); passes(); n += 1
            f = funds(u)
            if not lots_of(u, fut) or not (f["margin_short"] or (f["maintenance"] > 0 and f["equity"] < f["maintenance"])):
                break
        left_ = lots_of(u, fut)
        so = [db.get(Order, x.id) for x in stops]; to = [db.get(Order, x.id) for x in tgts]
        rest_stop = sum(o.lots for o in so if o.status == "OPEN"); rest_tgt = sum(o.lots for o in to if o.status == "OPEN")
        ok(f"{market}: after the following passes the stop and target match what is left (or are cancelled with the last lot)", all(o.lots <= left_ for o in so + to if o.status == "OPEN") and (rest_stop >= left_ and rest_tgt >= left_) and (left_ > 0 or rest_stop + rest_tgt == 0),
           f"left {left_} stop {rest_stop} tgt {rest_tgt} {[(o.status, o.lots) for o in so + to]}")
        # the price comes back up through the target: it may only close, never open a short
        if left_:
            feed.depth.pop(fut, None)
            feed.move(ins.name, base * 1.06); engine._pending_scheduled.clear()
            run(engine._process_pending(fut, feed.prices[fut]["ltp"])); db.expire_all()
            ok(f"{market}: the target then closes exactly the lots left: flat, never short", lots_of(u, fut) == 0 and qty(u, fut) == 0, f"{qty(u, fut)}")
        say(f"   {market:9s} {lots} lots, margin call at a {hit}% gap, buyers for {seen}: {before}->{after1} lots in the first pass ({len(mc)} margin-call order(s)); opening limit: {op.status} "
            f"(blocked {blocked:,.0f}); passes after: {n}, {left_} lots left with stop / target for {rest_stop} / {rest_tgt} lots resting; "
            f"charges {len(charges(u))} for {len(sys_orders(u))} system orders; Net {c(funds(u)['equity'])}")
    reset()


def block_back():
    """Rows 66 / 51: the automatic closes while a feed is down, and while it is JUST BACK (connected again, the contract
    has no new price yet: what is in memory is the price from before the outage)."""
    say("\n== rows 66 / 51: the automatic closes while a feed is JUST BACK (connected, no new price for the contract yet) ==")
    orig_live = type(feed).live
    for market, (fut, opt, fut2, _) in MARKETS.items():
        for pct in (5, 10):
            reset()
            ins = feed.instruments[fut]
            u = user()
            lots = fill_to(u, fut, "BUY")
            base = BASE[ins.name]
            # the feed drops; while it is away the market falls; it reconnects: in memory still the price from before
            feed.connected = False
            passes(2)
            n_down = len(sys_orders(u))
            feed.connected = True
            back = {fut}
            type(feed).live = lambda self, token: token not in back and orig_live(self, token)
            passes(3)
            n_back = len(sys_orders(u)); f_back = funds(u)
            r_exit = order(u, fut, "SELL", 1)
            # the first new price: 5 / 10% lower
            feed.move(ins.name, base * (1 - pct / 100))
            back.clear()
            passes(1)
            f = funds(u); so = sys_orders(u)
            px_ok = all(abs((o.fill_price or 0) - feed.prices[fut]["bid"]) / feed.prices[fut]["bid"] < 0.002 for o in so)
            ok(f"{market} {pct}%: nothing is closed while the feed is down, nor while it is just back (old price in memory)", n_down == 0 and n_back == 0, f"{n_down} {n_back}")
            ok(f"{market} {pct}%: the user's own exit is refused while just back", isinstance(r_exit, str), str(r_exit)[:80])
            ok(f"{market} {pct}%: at the first new price the rules act, at the NEW price", (len(so) > 0 or not f["margin_short"]) and px_ok, f"{len(so)} {[o.fill_price for o in so]} bid {feed.prices[fut]['bid']}")
            say(f"   {market:9s} {pct:2d}% while away: down 0 orders, just back {n_back} orders (shown Net {c(f_back['equity'])}, exit: {str(r_exit)[:60]}); first new price: {lots}->{lots_of(u, fut)} lots, "
                f"{len(so)} system order(s) at {[o.fill_price for o in so][:2]}, Net {c(f['equity'])}")
            type(feed).live = orig_live
    reset()

# =====================================================================================================================
def block_stockfut():
    """(f) STOCK futures under the rules of 4 Dec 2026: the user's own order is filled at the fair price and carries
    0.10% slippage; the automatic square-off, the margin call and the 3:26 pm intraday square-off close at the book
    (owner: "Not for ... auto square-off, expiry"); the exchange-lag rule and the automatic closes."""
    say("\n== (f) stock futures: fair price and 0.10% on the user's own order; the automatic closes at the book; 3:26 pm; late prices ==")
    reset()
    I_R, F_R, F_RX = 80, 81, 82
    feed.instruments[I_R] = Instrument(I_R, "RELIANCE", "RELIANCE", "NSE", "INDICES", "EQ", "", 0, 1, 0.05)
    feed.instruments[F_R] = Instrument(F_R, "RELIANCE27DECFUT", "RELIANCE", "NFO", "NFO-FUT", "FUT", FAR, 0, 500, 0.05)
    BASE["RELIANCE"] = 1285.0
    MARKETS["NSE stock"] = (F_R, None, None, None)
    feed._refcount[F_R] = 1

    def rules(on=True):
        for k, v in (("fair_gap_pct", "0.05"), ("stock_fut_slippage_pct", "0.10"), ("market_slippage_pct", "0.02")):
            set_setting(db, k, v if on else "0")
        db.commit()

    def warm():
        engine._basis.pop(F_R, None)
        for _ in range(25):
            engine.fair_sample()

    try:
        # the hard moves of R1 for a stock future (figures only; the same judged points as every market)
        row = []
        for pct in (3, 5, 10):
            for mode in ("gap", "slide"):
                r = hard_move("NSE stock", "future", pct, mode)
                row.append(f"{pct}% {mode}: {c(r['equity'])} ({r['lots']}->{r['left']}{' W' if r['warn'] else ''}{' S' if r['short'] else ''}{' MC' if r['full'] else ''} {r['sys']}o {r['charge']:,.0f})")
        say("   NSE stock future, 1,000,000 coins, 80% used:", " | ".join(row))
        reset(); u = user(); lots = fill_to(u, F_R, "BUY", share=1.0)
        while lots and isinstance(order(u, F_R, "BUY", 1), Order):
            lots += 1
        say(f"   largest position: {lots} lots, {notional(u) / 1_000_000:.1f}x the coins")

        # 1. the rule is ON in this harness: the stock jumps 1%, the future's book stands still, the user buys
        reset(); rules(); warm()
        u = user(5_000_000)
        ask0 = feed.prices[F_R]["ask"]
        feed.frozen.add(F_R); feed.move("RELIANCE", 1285.0 * 1.01); feed.prices[F_R]["ts"] = feed.prices[F_R]["ltt"] = time.time()
        o = order(u, F_R, "BUY", 2)
        fairpx = engine.fair_price(db, feed.instruments[F_R], "BUY")
        ok("stock future, user's own BUY with the book 1% behind the stock: filled at the fair price plus 0.10%, not at the book",
           isinstance(o, Order) and fairpx and abs(o.fill_price - round(round(fairpx, 2) * 1.001, 2)) < 0.06 and "fair price" in (o.reason or "") and "market slippage 0.1%" in (o.reason or ""),
           f"{getattr(o, 'fill_price', o)} fair {fairpx} book {ask0} | {getattr(o, 'reason', '')}")
        say(f"   user's own BUY, stock +1%, the future's book still at {ask0}: filled at {getattr(o, 'fill_price', o)} (fair price {fairpx:.2f} + 0.10%)")

        # 2. the automatic closes, the whole market 10% lower in one step: at the book, no fair price, no slippage
        for pct, what in ((10, "shortfall"), (22, "margin call")):
            reset(); rules(); warm()
            u = user(); lots = fill_to(u, F_R, "BUY")
            feed.move("RELIANCE", 1285.0 * (1 - pct / 100)); warm(); bid = feed.prices[F_R]["bid"]
            passes(2)
            so = sys_orders(u)
            ok(f"stock future {pct}% gap: the automatic square-off sells at the book's bid itself (no fair price, no 0.10% slippage), one charge per order",
               so and all(abs(o.fill_price - bid) < 0.011 and "fair price" not in o.reason and "slippage" not in o.reason for o in so) and len(charges(u)) == len(so),
               f"{[(o.fill_price, o.reason) for o in so]} bid {bid}")
            ok(f"stock future {pct}% gap: it is a {what}", so and so[0].reason.startswith("Liquidated" if what == "margin call" else "Auto square-off"), f"{[o.reason[:40] for o in so]}")
            say(f"   {pct}% gap, {lots} lots: {len(so)} system order(s) ({what}) at {[o.fill_price for o in so]} = the bid {bid}; a user's own market sale at this moment: "
                f"{round(bid * 0.999, 2)} (0.10% less: {bid * 0.001 * 500:,.0f} coins a lot; the charge: {-sum(l.amount for l in charges(u)):,.0f} per order); {lots}->{lots_of(u, F_R)} lots, Net {c(funds(u)['equity'])}")

        # 3. the stock falls 2%, the future's book stands still (new messages, old prices): what the margin pass and the automatic close do
        reset(); rules(); warm()
        u = user(); lots = fill_to(u, F_R, "BUY")
        bid0 = feed.prices[F_R]["bid"]
        feed.frozen.add(F_R); feed.move("RELIANCE", 1285.0 * 0.98); feed.prices[F_R]["ts"] = feed.prices[F_R]["ltt"] = time.time()
        fair_sell = engine.fair_price(db, feed.instruments[F_R], "SELL")
        f0 = funds(u); passes(2)
        hidden = (fair_sell - bid0) * qty(u, F_R)
        engine._ledger(db, u, -(funds(u)["available"] + 20_000), "ADMIN_DEBIT", "coins taken out: 20,000 short"); db.commit()
        passes()
        so = sys_orders(u)
        mine = order(u, F_R, "SELL", 1)
        ok("stock future, book 2% behind the stock: the automatic square-off closes at the book (the owner's rule: the fair price is for users' own orders)",
           so and all(abs(o.fill_price - bid0) < 0.011 for o in so), f"{[(o.fill_price) for o in so]} bid {bid0}")
        ok("...and the user's own sale at the same moment is filled at the fair price less 0.10%",
           isinstance(mine, Order) and abs(mine.fill_price - round(round(fair_sell, 2) * 0.999, 2)) < 0.06, f"{getattr(mine, 'fill_price', mine)} fair {fair_sell}")
        say(f"   stock -2%, the future's book still at {bid0}: margin pass values the position at the book (open P&L shown {c(f0['unrealised'])}, at the fair price {c(hidden)} more loss): "
            f"no warning; account made short by 20,000: automatic square-off sells {sum(o.qty for o in so) // 500} lot(s) at {so[0].fill_price if so else None}; "
            f"the user's own sale: {getattr(mine, 'fill_price', mine)} ({(bid0 - getattr(mine, 'fill_price', bid0)) * 500:,.0f} coins a lot worse than the square-off's price)")
        # beyond 3% the fair price is not used at all (FAIR_MAX_PCT: "a data fault")
        feed.move("RELIANCE", 1285.0 * 0.96); feed.prices[F_R]["ts"] = feed.prices[F_R]["ltt"] = time.time()
        mine2 = order(u, F_R, "SELL", 1)
        say(f"   stock -4%, the book still at {bid0} (more than 3% apart: treated as a data fault): the user's own sale is filled at {getattr(mine2, 'fill_price', mine2)} (the book less 0.10%: {round(bid0 * 0.999, 2)})")

        # 4. the exchange-lag rule (max_exchange_lag_sec 3 s) in a hard move: every price of the contract arrives 8 s late
        for late in (None, 8.0):
            reset(); rules(False); set_setting(db, "fresh_price_sec", "3"); set_setting(db, "max_exchange_lag_sec", "3"); db.commit()
            u = user(); lots = fill_to(u, F_R, "BUY")
            feed.move("RELIANCE", 1285.0 * 0.90)
            if late:
                feed.prices[F_R]["lag"] = late
            r = run(door(u, F_R, "SELL", 1))
            passes(2)
            so = sys_orders(u)
            if late:
                ok("late prices (8 s behind the exchange), 10% gap: the automatic square-off still acts in the same pass (it does not read the delay)", len(so) >= 1 and lots_of(u, F_R) < lots, f"{len(so)}")
                ok("late prices: the user's own Exit asks for a fresh price first, and is told to try again when none can be had", isinstance(r, str) and "try again" in r, str(r)[:120])
            say(f"   10% gap, prices {'8 s late' if late else 'on time'}: user's own Exit -> {(r if isinstance(r, str) else r['status'])[:70]}; automatic: {len(so)} system order(s), {lots}->{lots_of(u, F_R)} lots, "
                f"at {[o.fill_price for o in so][:1]} (bid {feed.prices[F_R]['bid']})")

        # 5. the 3:26 pm intraday square-off (from 7 Dec 2026) on a stock future; until 4 Dec 3:30 pm
        for day, before, after, label in (("2026-12-08", (15, 25, 30), (15, 26, 5), "Tue 8 Dec"), ("2026-12-04", (15, 29, 30), (15, 30, 5), "Fri 4 Dec")):
            reset(); rules()
            feed.instruments[F_RX] = Instrument(F_RX, "RELIANCE26D08FUT", "RELIANCE", "NFO", "NFO-FUT", "FUT", day, 0, 500, 0.05)
            E.ENFORCE_MARKET_HOURS = True
            _clock(11, 0, day=day)
            feed.move("RELIANCE", 1285.0, ts=time.time() + NEW)
            mis = user(5_000_000)
            order(mis, F_R, "BUY", 2, product="MIS"); order(mis, F_RX, "BUY", 1, product="MIS"); order(mis, F_R, "SELL", 1, "SL", trigger_price=1200.0)
            for p in db.query(Position).filter_by(user_id=mis.id).all():
                p.opened_at = datetime.fromisoformat(f"{day}T11:00:00") - IST
            db.commit()
            os.environ["PT_SESSION_END"] = "1"
            _clock(*before, day=day); run(engine.session_end_pass()); db.expire_all(); a = (lots_of(mis, F_R), lots_of(mis, F_RX))
            feed.move("RELIANCE", 1285.0 * 0.97, ts=time.time() + NEW); bid = feed.prices[F_R]["bid"]
            _clock(*after, day=day); engine._consumed.clear(); run(engine.session_end_pass()); db.expire_all(); b = (lots_of(mis, F_R), lots_of(mis, F_RX))
            so = sys_orders(mis)
            late_order = order(mis, F_R, "BUY", 1, product="MIS"); nrml = order(mis, F_R, "BUY", 1)
            os.environ.pop("PT_SESSION_END", None)
            hm = f"{after[0] - 12}:{after[1]:02d}"
            ok(f"{label}: an intraday stock future (also the contract expiring that day) is held at {before[0] - 12}:{before[1]:02d}:{before[2]:02d} and squared off at {hm} pm, at the bid of that moment, no slippage",
               a == (2, 1) and b == (0, 0) and len(so) == 2 and all(abs(o.fill_price - bid) < 0.011 and "slippage" not in o.reason and "fair" not in o.reason for o in so), f"{a} -> {b} {[(o.fill_price, o.reason) for o in so]} bid {bid}")
            ok(f"{label}: from {hm} pm a new intraday order is refused, an overnight one is taken", isinstance(late_order, str) and isinstance(nrml, Order), f"{late_order} / {nrml}")
            say(f"   {label}: intraday stock future lots (far month, expiring today) {a} at {before[0] - 12}:{before[1]:02d}:{before[2]:02d} -> {b} at {hm}:{after[2]:02d} pm; sold at {[o.fill_price for o in so]} (bid {bid}); "
                f"charges {len(charges(mis))}; its stop: {[o.status + ' ' + (o.reason or '') for o in db.query(Order).filter_by(user_id=mis.id, order_type='SL').all()]}; new intraday: {str(late_order)[:70]}")
            feed.instruments.pop(F_RX, None); feed.prices.pop(F_RX, None)
    finally:
        os.environ.pop("PT_SESSION_END", None)
        for t in (I_R, F_R, F_RX):
            feed.instruments.pop(t, None); feed.prices.pop(t, None)
        feed._refcount.pop(F_R, None); BASE.pop("RELIANCE", None); MARKETS.pop("NSE stock", None); feed.und.pop("RELIANCE", None)
        engine._basis.clear(); engine._fair_ut.clear()
        for k in ("fresh_price_sec",):
            set_setting(db, k, "0")
        db.commit()
        reset()


BLOCKS = {"r1": block_r1, "r3": block_r3, "two": block_two, "stop": block_stop, "thin": block_thin, "open": block_open, "spread": block_open, "week": block_week,
          "hold": block_hold, "delay": block_delay, "stale": block_stale, "thinfut": block_thinfut, "expiry": block_expiry, "crowd": block_crowd, "race": block_race,
          "mcall": block_mcall, "back": block_back, "stockfut": block_stockfut}

if __name__ == "__main__":
    want = [a for a in sys.argv[1:] if a in BLOCKS] or ["r1", "r3", "two", "stop", "thin", "open", "week", "hold", "delay", "race", "stale", "thinfut", "expiry", "crowd", "mcall", "back", "stockfut"]
    done = set()
    for w in want:
        if BLOCKS[w] not in done:
            done.add(BLOCKS[w]); BLOCKS[w]()
    print(f"\nRISK MOVES: {checks['pass']} passed, {checks['fail']} failed")
    sys.exit(1 if checks["fail"] else 0)
