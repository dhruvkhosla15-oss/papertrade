"""Live self-attack, dry run (owner's decision, 5 Dec 2026): "I want the checks to test this during market hours —
never be able to front-run".

The nightly checks run on a private copy with made-up prices, which are never behind a real exchange; that is
why trading on late prices was not found there. This runs on the live site, on the real feed, all through
market hours, and plays the front-runner itself — WITHOUT an account, an order or a coin: it only works out
what such an order would have been filled at, and looks where the price stood afterwards.

Two attackers:
  * "stock jumped": the moment a stock moves 0.15% within two seconds, buy (or sell) its future — what the trader
    of 2-4 Dec did;
  * "trade through the book": the moment a futures contract's last traded price is outside our own buying and
    selling price (the market has traded where our book says it cannot), trade in that direction.
For each attempt the fill is worked out exactly as a user's market order would be (1.5 s wait, thin-liquidity
rules, fair price, slippage, the born-after-the-order rule), and the contract's price 5, 30 and 60 seconds later
is read. An attempt the rules refuse counts as refused. After 60 seconds (the shortest time a position must be
held) the attacker "closes": at the book price of his side, with the slippage, less the commission both ways.
At the end of the day the owner is told how the attackers did. If either of them made money that way over 30
or more attempts, or was ahead 30 s later the way a front-runner is, a gap is open and the message says so.

Nothing here touches an account. Read-only for the owner at GET /api/admin/self-attack.
"""
import asyncio
import json
import logging
import time
from collections import deque
from datetime import datetime, timedelta
from types import SimpleNamespace

from .db import SessionLocal, get_setting, set_setting
from . import watchdog as _wd

log = logging.getLogger("selfattack")

JUMP_PCT = 0.15            # "stock jumped": this much within JUMP_SEC
JUMP_SEC = 2.0
THROUGH_PCT = 0.03         # "trade through the book": last trade this far outside our book
COOLDOWN = 60.0            # one attempt per contract and attacker per minute
ORDER_WAIT = 1.5           # the wait every user order has
STEPS = (5, 30, 60)
MIN_N = 30                 # attempts before a result counts as more than chance
COMMISSION_PCT = 0.03 * 2  # commission both ways, % of price (the ₹20 per order is left out: in the attacker's favour)

_user = SimpleNamespace(id=0, username="live-self-attack", is_admin=False)


class State:
    def __init__(self):
        self.spot = {}                 # underlying token -> deque of (time, price)
        self.last = {}                 # (attacker, token) -> time of the last attempt
        self.open = []                 # attempts waiting for their fill moment or their later prices
        self.day = None
        self.stats = {}


S = State()


def _blank():
    return {"attempts": 0, "refused": 0, "filled": 0, "ahead30": 0, "measured30": 0, "sum_book30": 0.0, "sum_net30": 0.0,
            "sum_net5": 0.0, "measured5": 0, "sum_net60": 0.0, "measured60": 0, "closed": 0, "sum_closed": 0.0, "won": 0,
            "reasons": {}, "worst": []}


def _stat(name):
    return S.stats.setdefault(name, _blank())


def _mid(tick):
    if not tick:
        return None
    b, a = tick.get("bid"), tick.get("ask")
    return (a + b) / 2.0 if b and a and a >= b else tick.get("ltp")


def _exit_book(tick, side):
    """The price the attacker's closing order would meet: the buying price for a long, the selling price for a short."""
    return (tick or {}).get("bid" if side == "BUY" else "ask")


def _attempt(engine, attacker, ins, side, now):
    key = (attacker, ins.token)
    if now - S.last.get(key, 0) < COOLDOWN:
        return
    S.last[key] = now
    _stat(attacker)["attempts"] += 1
    S.open.append({"a": attacker, "tok": ins.token, "sym": ins.symbol, "side": side, "t0": now, "fill": None, "book": None, "p": {}})


def _fill(engine, db, at, now):
    """What a user's market order sent at at['t0'] would be filled at now. None = refused (with the reason)."""
    from .engine import EngineError
    ins = engine.feed.instruments.get(at["tok"])
    tick = engine.feed.prices.get(at["tok"]) or {}
    if ins is None or not engine.tradable_now(ins):
        return None, "contract closed"
    g = engine.guard_settings(db)
    ok, _ = engine.price_after(tick, at["t0"], g["max_exchange_lag_sec"], now - at["t0"] - ORDER_WAIT, g["causal_wait_sec"])
    if not ok:
        if now - at["t0"] < ORDER_WAIT + g["causal_wait_sec"] + 0.6:
            return "wait", ""
        return None, "price could not be vouched for"
    try:
        engine.thin_futures_check(db, ins)
    except EngineError:
        return None, "thin liquidity"
    if engine.fair_unknown(db, _user, ins):
        return None, "fair price not known yet"
    book = tick.get("ask") if at["side"] == "BUY" else tick.get("bid")
    if not book:
        return None, "no price"
    px, _ = engine.fair_fill(db, _user, ins, at["side"], book)
    px, _ = engine.slip(db, _user, ins, at["side"], px)
    at["book"] = book
    return px, ""


def step(engine, now: float = None, load: bool = False):
    """One pass, about four times a second."""
    now = now or time.time()
    feed = engine.feed
    day = (datetime.utcfromtimestamp(now) + timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d")
    if S.day != day:
        if S.day and S.stats:
            _save(S.day)
        S.day, S.stats, S.open, S.last = day, {}, [], {}
        if load:
            _load(day)
    # ---- look for the attackers' moments ----
    for tok in list(feed._refcount):
        ins = feed.instruments.get(tok)
        if ins is None or ins.instrument_type != "FUT" or ins.exchange not in engine.THIN_EXCHANGES or not engine.market_open(ins.exchange):
            continue
        tick = feed.prices.get(tok)
        if not tick or now - (tick.get("ts") or 0) > 30:
            continue
        b, a, ltp = tick.get("bid"), tick.get("ask"), tick.get("ltp")
        if b and a and ltp and a >= b and now - (tick.get("ts") or 0) < 1.0:
            if ltp > a * (1 + THROUGH_PCT / 100):
                _attempt(engine, "trade through the book", ins, "BUY", now)
            elif ltp < b * (1 - THROUGH_PCT / 100):
                _attempt(engine, "trade through the book", ins, "SELL", now)
        ut = engine._fair_underlying(ins)
        if ut:
            st = feed.prices.get(ut)
            if st and st.get("ltp") and now - (st.get("ts") or 0) < 1.5:
                dq = S.spot.setdefault(ut, deque(maxlen=40))
                if not dq or dq[-1][0] != st.get("ts"):
                    dq.append((st.get("ts"), st["ltp"]))
                old = next((p for t, p in dq if now - JUMP_SEC - 0.6 <= t <= now - JUMP_SEC + 0.6), None)
                if old:
                    mv = (st["ltp"] - old) / old * 100
                    if abs(mv) >= JUMP_PCT:
                        _attempt(engine, "stock jumped", ins, "BUY" if mv > 0 else "SELL", now)
    if not S.open:
        return
    # ---- work out the fills that have fallen due and read the later prices ----
    db = None
    keep = []
    try:
        for at in S.open:
            age = now - at["t0"]
            if at["fill"] is None:
                if age < ORDER_WAIT:
                    keep.append(at); continue
                db = db or SessionLocal()
                px, why = _fill(engine, db, at, now)
                if px == "wait":
                    keep.append(at); continue
                st = _stat(at["a"])
                if px is None:
                    st["refused"] += 1; st["reasons"][why] = st["reasons"].get(why, 0) + 1
                    continue
                at["fill"], at["tf"] = px, now
                st["filled"] += 1
                keep.append(at); continue
            since = now - at["tf"]
            for secs in STEPS:
                if secs not in at["p"] and since >= secs:
                    tk = engine.feed.prices.get(at["tok"]) if since <= secs + 10 else None
                    at["p"][secs] = _mid(tk)
                    if secs == STEPS[-1] and tk:
                        at["x"] = _exit_book(tk, at["side"])
            if since < STEPS[-1]:
                keep.append(at); continue
            st = _stat(at["a"]); sign = 1.0 if at["side"] == "BUY" else -1.0
            ins = engine.feed.instruments.get(at["tok"])
            if at.get("x") and ins is not None:
                db = db or SessionLocal()
                xp, _ = engine.slip(db, _user, ins, "SELL" if at["side"] == "BUY" else "BUY", at["x"])
                res = (xp - at["fill"]) * sign / at["fill"] * 100.0 - COMMISSION_PCT
                st["closed"] += 1; st["sum_closed"] += res; st["won"] += res > 0
            for secs, n_key, s_key in ((5, "measured5", "sum_net5"), (30, "measured30", "sum_net30"), (60, "measured60", "sum_net60")):
                v = at["p"].get(secs)
                if v:
                    net = (v - at["fill"]) * sign / at["fill"] * 100.0
                    st[n_key] += 1; st[s_key] += net
                    if secs == 30:
                        st["sum_book30"] += (v - at["book"]) * sign / at["book"] * 100.0
                        st["ahead30"] += net > 0
                        st["worst"].append({"contract": at["sym"], "side": at["side"], "at": time.strftime("%H:%M:%S", time.gmtime(at["t0"] + 19800)),
                                            "book": at["book"], "fill": at["fill"], "after_30s": round(v, 2), "ahead_pct": round(net, 3)})
                        st["worst"] = sorted(st["worst"], key=lambda r: -r["ahead_pct"])[:8]
    finally:
        if db is not None:
            db.close()
    S.open = keep[-400:]


def report() -> dict:
    """Today so far, per attacker. gain_*: the attacker's average result per attempt, % of the price."""
    out = {"day": S.day, "waiting": len(S.open), "attackers": []}
    for name, st in S.stats.items():
        m = st["measured30"]
        r = {"attacker": name, "attempts": st["attempts"], "refused": st["refused"], "refused_why": st["reasons"], "filled": st["filled"],
             "measured": m, "ahead_after_30s": st["ahead30"],
             "gain_on_book_price_30s_pct": round(st["sum_book30"] / m, 4) if m else None,           # had we filled him at the book: what the rules took away
             "gain_on_his_fill_30s_pct": round(st["sum_net30"] / m, 4) if m else None,
             "closed_after_60s": st["closed"], "closed_in_profit": st["won"],
             "result_after_costs_pct": round(st["sum_closed"] / st["closed"], 4) if st["closed"] else None,      # in at his fill, out 60 s later at the book with slippage, commission both ways
             "gain_on_his_fill_5s_pct": round(st["sum_net5"] / st["measured5"], 4) if st["measured5"] else None,
             "gain_on_his_fill_60s_pct": round(st["sum_net60"] / st["measured60"], 4) if st["measured60"] else None,
             "best_for_him": st["worst"]}
        r["gap_open"] = bool((st["closed"] >= MIN_N and r["result_after_costs_pct"] > 0)
                             or (m >= MIN_N and r["gain_on_his_fill_30s_pct"] >= 0.05 and st["ahead30"] * 100.0 / m >= 65))
        out["attackers"].append(r)
    out["gap_open"] = any(r["gap_open"] for r in out["attackers"])
    return out


def _save(day: str):
    """Keeps the day's count (a restart of the site must not lose the morning) and the report the owner can read later."""
    db = SessionLocal()
    try:
        set_setting(db, f"selfattack_{day}", json.dumps({"stats": S.stats, "report": report()}, default=str)[:200000])
    except Exception:
        log.exception("self-attack: saving the day")
    finally:
        db.close()


def _load(day: str):
    db = SessionLocal()
    try:
        d = json.loads(get_setting(db, f"selfattack_{day}", "") or "{}")
        for name, st in (d.get("stats") or {}).items():
            b = _blank(); b.update(st); S.stats[name] = b
    except Exception:
        log.exception("self-attack: reading the day")
    finally:
        db.close()


def saved(day: str) -> dict:
    """An earlier day's report (YYYY-MM-DD), {} if there is none."""
    db = SessionLocal()
    try:
        return (json.loads(get_setting(db, f"selfattack_{day}", "") or "{}")).get("report") or {}
    except Exception:
        return {}
    finally:
        db.close()


def message() -> str:
    """The lines for the owner's daily message (always sent on a trading day)."""
    rep = report()
    if not rep["attackers"]:
        return "Live self-attack: no attempt today (no stock jumped and no contract traded through our book while watched)."
    lines = []
    for r in rep["attackers"]:
        head = f"Live self-attack, \"{r['attacker']}\": {r['attempts']} attempts, {r['refused']} refused by the rules, {r['filled']} filled."
        if r["measured"]:
            head += (f" 30 s later the price was past his fill in {r['ahead_after_30s']} of {r['measured']} (average {r['gain_on_his_fill_30s_pct']:+.3f}%; "
                     f"at the plain book price, without our rules, {r['gain_on_book_price_30s_pct']:+.3f}%).")
        if r["closed_after_60s"]:
            head += (f" Closing after 60 s he won {r['closed_in_profit']} of {r['closed_after_60s']}, "
                     f"on average {r['result_after_costs_pct']:+.3f}% of the price per trade after costs.")
        if r["gap_open"]:
            head = "⚠️ A GAP IS OPEN. " + head + " This attacker would have made money today: tell Claude."
        lines.append(head)
    return "\n".join(lines)


async def loop(engine):
    await asyncio.sleep(45)
    lp, last_save = asyncio.get_event_loop(), time.time()
    while True:
        try:
            _wd.beat("selfattack")
            await lp.run_in_executor(None, lambda: step(engine, load=True))
            if S.day and S.stats and time.time() - last_save > 120:
                last_save = time.time()
                await lp.run_in_executor(None, _save, S.day)
        except Exception:
            log.exception("self-attack pass")
        await asyncio.sleep(0.25)
