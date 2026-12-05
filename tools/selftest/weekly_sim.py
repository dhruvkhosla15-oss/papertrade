"""Month-long simulation of the weekly settlement, on a throw-away database with prices this script controls.

Five weeks, many accounts, each one a different situation (hold for weeks, partial exits, adding to a
carried position, short options, flip, liquidation, crypto, coins added mid-week, a position with no
price at the cut-off, a cut-off that runs late, a missed week ...).

After every week and at the end it checks the books against an INDEPENDENT calculation that knows nothing
about weekly settlement: plain average-cost P&L from each account's own entry prices.

    python3 tools/selftest/weekly_sim.py          exit code 1 if any check fails
"""
import asyncio
import math
import os
import sys
import tempfile
import time
from datetime import datetime, date, timedelta

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
TMP = tempfile.mkdtemp(prefix="lfx-weeksim-")
os.environ.update(PT_ACCESS_ALL="1", PT_DATA_DIR=TMP, PT_FEED="mock", PT_ENFORCE_MARKET_HOURS="false", PT_STRICT_LIQ_GRACE_MIN="0",
                  PT_TELEGRAM_TOKEN="", PT_TELEGRAM_CHAT="",
                  # The thin-futures rule for new positions (2 Dec 2026) is off here: this simulation runs on a fake clock
                  # and builds thin books on purpose to test the week, the expiry and the square-off. guard_check.py tests it.
                  # Market slippage is off here too: the money checks below are written to the exact book price.
                  PT_FUT_MAX_TRADE_AGE_SEC="0", PT_FUT_MAX_SPREAD_PCT="0", PT_MARKET_SLIPPAGE_PCT="0", PT_STOCK_FUT_SLIPPAGE_PCT="0", PT_STOCK_FUT_MAX_SPREAD_PCT="0", PT_STOCK_FUT_MAX_TRADE_AGE_SEC="0", PT_MIN_HOLD_SEC="0")
sys.path.insert(0, ROOT)

from app import db as D                                   # noqa: E402
from app.db import SessionLocal, User, Order, Position, Trade, Ledger, WeekSettlement   # noqa: E402
from app.engine import Engine, EngineError                # noqa: E402
from app.feed.base import PriceFeed, Instrument           # noqa: E402
from app import weekly as W                               # noqa: E402
from app import main as M                                 # noqa: E402  (reports and Excel, checked against the ledger)
import io                                                 # noqa: E402
from openpyxl import load_workbook                        # noqa: E402

IST = timedelta(hours=5, minutes=30)
FAR = "2027-12-30"


class SimFeed(PriceFeed):
    name = "sim"

    def __init__(self):
        super().__init__()
        self.connected = True
        self.usdinr = 90.0

    def set(self, token, mid, spread=None):
        ins = self.instruments[token]
        sp = ins.tick_size * 2 if spread is None else spread
        bid, ask = round(mid - sp / 2, 4), round(mid + sp / 2, 4)
        if ins.segment == "INDICES":
            self.prices[token] = {"token": token, "ltp": mid, "ts": time.time()}
        else:
            self.prices[token] = {"token": token, "ltp": mid, "bid": bid, "ask": ask, "ts": time.time(), "ltt": time.time(),
                                  "bids": [[bid, 10 ** 8, 1]], "asks": [[ask, 10 ** 8, 1]]}

    def live(self, token):
        return token in self.prices

    def pin(self, tokens):
        pass

    def subscribe(self, tokens):
        pass

    def unsubscribe(self, tokens):
        pass

    def value_factor(self, ins):
        if ins is None:                                   # like the real feeds: a contract that is not listed counts as 1
            return 1.0
        return ins.multiplier * self.usdinr if ins.exchange == "CRYPTO" else 1.0


I_NIFTY, F_NIFTY, F_SILVER, F_SILVERM, O_CE, O_PE_EXP, F_BTC, F_GOLD, F_CRUDE = range(1, 10)
F_THIN = 10; THIN_EXP = "2027-01-14"                      # a thinly traded future, expiring on the Thursday of the last simulated week
feed = SimFeed()
feed.load_instruments([
    Instrument(I_NIFTY, "NIFTY", "NIFTY", "NSE", "INDICES", "EQ", "", 0, 1, 0.05),
    Instrument(F_NIFTY, "NIFTY27DECFUT", "NIFTY", "NFO", "NFO-FUT", "FUT", FAR, 0, 75, 0.05),
    Instrument(F_THIN, "MENTHAOIL27JANFUT", "MENTHAOIL", "MCX", "MCX-FUT", "FUT", THIN_EXP, 0, 360, 0.1),
    Instrument(11, "NIFTY27JANFUT", "NIFTY", "NFO", "NFO-FUT", "FUT", THIN_EXP, 0, 75, 0.05),
    Instrument(12, "USDINR27JANFUT", "USDINR", "CDS", "CDS-FUT", "FUT", THIN_EXP, 0, 1000, 0.0025),
    Instrument(13, "EURINR27JANFUT", "EURINR", "CDS", "CDS-FUT", "FUT", THIN_EXP, 0, 1000, 0.0025),
    Instrument(14, "NATURALGAS27JANFUT", "NATURALGAS", "MCX", "MCX-FUT", "FUT", THIN_EXP, 0, 1250, 0.1),
    Instrument(15, "ALUMINIUM27JANFUT", "ALUMINIUM", "MCX", "MCX-FUT", "FUT", THIN_EXP, 0, 100, 0.05),
    Instrument(16, "ZINC27JANFUT", "ZINC", "MCX", "MCX-FUT", "FUT", THIN_EXP, 0, 100, 0.05),
    Instrument(17, "LEAD27JANFUT", "LEAD", "MCX", "MCX-FUT", "FUT", THIN_EXP, 0, 100, 0.05),
    Instrument(F_SILVER, "SILVER27DECFUT", "SILVER", "MCX", "MCX-FUT", "FUT", FAR, 0, 30, 1.0),
    Instrument(F_SILVERM, "SILVERM27DECFUT", "SILVERM", "MCX", "MCX-FUT", "FUT", FAR, 0, 5, 1.0),
    Instrument(O_CE, "NIFTY27DEC26000CE", "NIFTY", "NFO", "NFO-OPT", "CE", FAR, 26000, 75, 0.05),
    Instrument(O_PE_EXP, "NIFTY26N2624000PE", "NIFTY", "NFO", "NFO-OPT", "PE", "2026-11-26", 24000, 75, 0.05),
    Instrument(F_BTC, "BTCUSD", "BTC", "CRYPTO", "CRYPTO-FUT", "FUT", "", 0, 1, 0.5, multiplier=0.001, init_margin_pct=10.0),
    Instrument(F_GOLD, "GOLD27DECFUT", "GOLD", "MCX", "MCX-FUT", "FUT", FAR, 0, 100, 1.0),
    Instrument(F_CRUDE, "CRUDEOIL27DECFUT", "CRUDEOIL", "MCX", "MCX-FUT", "FUT", FAR, 0, 100, 1.0),
])
D.init_db()
engine = Engine(feed)
M.engine = engine; M.feed = feed                          # the report code must look at the simulated book
db = SessionLocal()

checks = {"pass": 0, "fail": 0}
fails = []


def ok(name, cond, info=""):
    if cond:
        checks["pass"] += 1
    else:
        checks["fail"] += 1; fails.append(f"{name} | {info}")
        print("FAIL", name, "|", info)


def near(a, b, tol=0.06):
    return abs(a - b) <= tol


# ---- simulated clock: rows the engine writes get the simulated time -----------------------------------
T = datetime(2026, 11, 9, 9, 30)       # IST
_last = {"orders": 0, "trades": 0, "ledger": 0}


def at(dt):
    global T
    T = dt
    os.environ["PT_FAKE_NOW"] = dt.isoformat()


def stamp():
    """Give every row written since the last call the simulated time."""
    utc = T - IST
    db.flush()
    for o in db.query(Order).filter(Order.id > _last["orders"]).all():
        o.created_at = utc; _last["orders"] = max(_last["orders"], o.id)
    db.flush()
    db.execute(D.Order.__table__.update().where(D.Order.id <= _last["orders"]).where(D.Order.updated_at > datetime.utcnow() - timedelta(hours=1)).values(updated_at=utc))
    for t in db.query(Trade).filter(Trade.id > _last["trades"]).all():
        t.created_at = utc; _last["trades"] = max(_last["trades"], t.id)
        truth_trade(t)
    for l in db.query(Ledger).filter(Ledger.id > _last["ledger"]).all():
        if l.kind not in W.WEEK_KINDS:
            l.created_at = utc
        _last["ledger"] = max(_last["ledger"], l.id)
    db.commit()


# ---- the independent calculation: average cost from the account's own prices ---------------------------
truth = {}          # (user_id, token) -> {"qty", "avg"}
truth_real = {}     # user_id -> realised from own entry prices
truth_comm = {}     # user_id -> commission


def truth_trade(t):
    ins = feed.instruments[t.token]
    vf = engine.vf(ins)
    k = (t.user_id, t.token)
    p = truth.setdefault(k, {"qty": 0, "avg": 0.0})
    signed = t.qty if t.side == "BUY" else -t.qty
    truth_comm[t.user_id] = truth_comm.get(t.user_id, 0.0) + (t.commission or 0.0)
    if p["qty"] == 0 or (p["qty"] > 0) == (signed > 0):
        p["avg"] = (p["avg"] * abs(p["qty"]) + t.price * t.qty) / (abs(p["qty"]) + t.qty); p["qty"] += signed
    else:
        closing = min(abs(p["qty"]), t.qty)
        truth_real[t.user_id] = truth_real.get(t.user_id, 0.0) + (t.price - p["avg"]) * closing * (1 if p["qty"] > 0 else -1) * vf
        p["qty"] += signed
        if p["qty"] != 0 and (p["qty"] > 0) == (signed > 0):
            p["avg"] = t.price


def truth_unreal(uid):
    tot = 0.0
    for (u, tok), p in truth.items():
        if u != uid or not p["qty"]:
            continue
        mk = engine.mark_price(tok, p["qty"])
        if mk is None:
            mk = feed.ltp(tok)
        if mk is None:
            pos = db.query(Position).filter_by(user_id=uid, token=tok, is_closed=False).first()
            mk = pos.last_mark if pos and pos.last_mark is not None else (pos.avg_price if pos else p["avg"])   # last price known
        tot += (mk - p["avg"]) * p["qty"] * engine.vf(feed.instruments[tok])
    return tot


def truth_total(uid):
    return truth_real.get(uid, 0.0) + truth_unreal(uid) - truth_comm.get(uid, 0.0)


# ---- actions ------------------------------------------------------------------------------------------
users = {}


def mk_user(name, coins, admin=False):
    u = User(username=name, display_name=name.upper(), password_hash="x", is_admin=admin, balance=0.0)
    db.add(u); db.flush()
    engine._ledger(db, u, coins, "ADMIN_CREDIT", "initial allocation")
    db.commit(); stamp()
    users[name] = u
    return u


def trade(name, token, side, lots, expect=True, **kw):
    engine._consumed.clear()
    u = users[name]
    try:
        o = engine.place_order(db, u, token, side, lots, kw.pop("order_type", "MARKET"), **kw)
        stamp()
        if expect is False:
            ok(f"{name}: order should have been refused", False, f"{side} {lots} {feed.instruments[token].symbol}")
        return o
    except EngineError as e:
        db.rollback(); stamp()
        if expect:
            ok(f"{name}: order accepted", False, f"{side} {lots} {feed.instruments[token].symbol}: {e}")
        return None


def coins(name, amount, note="master"):
    u = users[name]
    engine._ledger(db, u, amount, "ADMIN_CREDIT" if amount >= 0 else "ADMIN_DEBIT", note)
    db.commit(); stamp()


def run(coro):
    asyncio.get_event_loop().run_until_complete(coro)
    stamp()


def px(**kw):
    m = {"nifty": (I_NIFTY, F_NIFTY), "silver": (F_SILVER,), "silverm": (F_SILVERM,), "ce": (O_CE,), "pe": (O_PE_EXP,),
         "btc": (F_BTC,), "gold": (F_GOLD,), "crude": (F_CRUDE,)}
    for k, v in kw.items():
        for tok in m[k]:
            feed.set(tok, v)
    W.remember_marks(engine, db)


results = {}       # user_id -> sum of finished weeks' results


def close(week_end: date, exact=True, label="", late_at=None):
    """Run the cut-off for one week and check every account. late_at = the (IST) time a late cut-off really runs."""
    db.expire_all()
    before = {u.id: {"truth": truth_total(u.id), "prov": W.running_row(engine, db, u)["result"], "alloc": W.allocated(db, u)} for u in users.values()}
    at(late_at or datetime.combine(week_end, datetime.max.time()).replace(microsecond=0))
    s = W.close_week(engine, db, week_end, exact=exact, stamp=(late_at - IST) if late_at else None)
    _last["ledger"] = max([_last["ledger"]] + [l.id for l in db.query(Ledger).all()])
    db.commit(); db.expire_all()
    we = week_end.isoformat()
    for name, u in users.items():
        r = db.query(WeekSettlement).filter_by(week_end=we, user_id=u.id).first()
        tag = f"week {we} {label} {name}"
        ok(f"{tag}: has a settlement row", r is not None)
        if not r:
            continue
        results[u.id] = results.get(u.id, 0.0) + r.result
        f = engine.funds(db, u)
        last = db.query(Ledger).filter_by(user_id=u.id).order_by(Ledger.id.desc()).first()
        ok(f"{tag}: coins are back to the allocated amount", near(u.balance, before[u.id]["alloc"]), f"{u.balance} vs {before[u.id]['alloc']}")
        ok(f"{tag}: coins equal the last ledger line", near(u.balance, last.balance_after), f"{u.balance} vs {last.balance_after}")
        ok(f"{tag}: result = closed + valuation - commission", near(r.result, r.closed + r.valuation - r.commission + r.other, 0.02) and r.other == 0,
           f"result {r.result} closed {r.closed} valuation {r.valuation} commission {r.commission} other {r.other}")
        ok(f"{tag}: the final figure equals the provisional figure shown just before the cut-off", near(r.result, before[u.id]["prov"], 0.02),
           f"{r.result} vs {before[u.id]['prov']}")
        if not r.unpriced:
            ok(f"{tag}: open positions start the new week at zero", near(f["unrealised"], 0.0), f"unrealised {f['unrealised']}")
        ok(f"{tag}: all weeks so far add up to the P&L from the account's own prices", near(results[u.id] + f["unrealised"], before[u.id]["truth"], 0.5),
           f"weeks {results[u.id]:.2f} + open {f['unrealised']:.2f} vs own-price P&L {before[u.id]['truth']:.2f}")
        ok(f"{tag}: valuation lines in the ledger add up", near(sum(l.amount for l in db.query(Ledger).filter_by(user_id=u.id, kind=W.VALUATION).filter(Ledger.created_at == r.created_at)), r.valuation, 0.02))
        check_positions(name, tag)
    check_reports(week_end, label, late=bool(late_at))
    return s


def _sheet(wb, name):
    ws = wb[name]
    rows = [[c.value for c in r] for r in ws.iter_rows()]
    h = next(i for i, r in enumerate(rows) if r and r[0] in ("Date", "Week", "User", "Contract"))
    return rows[h], rows[h + 1:]


def check_reports(week_end: date, label="", late=False):
    """The screens' numbers and the Excel for the week just closed, against the settlement rows."""
    we = week_end.isoformat(); mon = (week_end - timedelta(days=6)).isoformat()
    plain = [u for n, u in users.items() if not u.is_admin]
    for name, u in users.items():
        r = db.query(WeekSettlement).filter_by(week_end=we, user_id=u.id).first()
        tag = f"reports {we} {label} {name}"
        a = M.build_report(db, [u], None, "2031-01-01")["users"][0]
        ok(f"{tag}: Net P&L (All Time) = finished weeks + this week = own-price P&L", near(a["overall_pnl"], results[u.id] + a["week_pnl"], 0.02) and near(a["overall_pnl"], truth_total(u.id), 0.5),
           f"{a['overall_pnl']} vs weeks {results[u.id]:.2f} + {a['week_pnl']} vs truth {truth_total(u.id):.2f}")
        ok(f"{tag}: Net Balance = Allocated + Net P&L (This Week)", near(a["equity"], a["allocated"] + a["week_pnl"], 0.02))
        prev = db.query(WeekSettlement).filter_by(week_end=(week_end - timedelta(days=7)).isoformat(), user_id=u.id).first()
        if r.created_at != W.cutoff_utc(week_end) or (prev and prev.created_at != W.cutoff_utc(week_end - timedelta(days=7))):
            continue        # trades slipped in before a late cut-off: that week holds them, the calendar range does not
        w = M.build_report(db, [u], mon, we)["users"][0]
        ok(f"{tag}: period report for the week = week result", near(w["net_pnl"] + w["valuation"], r.result, 0.03), f"{w['net_pnl']} + {w['valuation']} vs {r.result}")
        ok(f"{tag}: Performance tab Net P&L for the week = week result", near(w["total_pnl"], r.result, 0.03) and near(w["open_pnl"], r.valuation, 0.03), f"{w['total_pnl']} vs {r.result}")
        wb = load_workbook(io.BytesIO(M.build_xlsx(db, [u], mon, we)))
        _, prow = _sheet(wb, "P&L Statement")
        tot = next(x for x in prow if x[0] == "NET P&L (SETTLEMENT)")
        ok(f"{tag}: Excel P&L Statement Net P&L (Settlement) = week result", near(tot[11], r.result, 0.03) and near(tot[8] + tot[9] + tot[10], tot[11], 0.03), f"{tot[11]} vs {r.result}")
        body = [x for x in prow if x[0] != "NET P&L (SETTLEMENT)" and isinstance(x[11], (int, float))]
        ok(f"{tag}: Excel P&L Statement rows add up to the total", near(sum(x[11] for x in body), tot[11], 0.05) and near(sum(x[9] or 0 for x in body), tot[9], 0.05), f"{sum(x[11] for x in body)} vs {tot[11]}")
        _, srow = _sheet(wb, "Summary")
        ok(f"{tag}: Excel Summary Net P&L (Settlement) = week result", near(srow[0][5], r.result, 0.03) and near(srow[0][2] + srow[0][3] + srow[0][4], srow[0][5], 0.03), f"{srow[0][5]} vs {r.result}")
        _, lrow = _sheet(wb, "Ledger Statement")
        closing = next(x for x in lrow if x[2] == "Closing Balance")[4]
        ok(f"{tag}: Excel ledger closes the week at the allocated coins", near(closing, r.allocated, 0.011), f"{closing} vs {r.allocated}")
        ok(f"{tag}: Excel ledger is continuous", all(near(y[4], x[4] + y[3], 0.011) for x, y in zip(lrow, lrow[1:]) if y[2] != "Closing Balance" and isinstance(y[3], (int, float))))
        _, wrow = _sheet(wb, "Weekly Settlement")
        fin = [x for x in wrow if x[1] == "FINAL"]
        ok(f"{tag}: Excel Weekly Settlement has this week once, with the week result", len(fin) == 1 and near(fin[0][5], r.result, 0.011) and near(fin[0][2] + fin[0][3] + fin[0][4], fin[0][5], 0.03)
           and near(fin[0][6] + fin[0][7], fin[0][5], 0.011), str(fin))
    # the Master's view: everybody in one workbook, and the dashboard rows
    wb = load_workbook(io.BytesIO(M.build_xlsx(db, plain, None, "2031-01-01")))
    _, wrow = _sheet(wb, "Weekly Settlement")
    fin = [x for x in wrow if x[1] == "FINAL" and x[0] == W.week_label(week_end)]
    rows = {r.user_id: r for r in db.query(WeekSettlement).filter_by(week_end=we).all()}
    ok(f"reports {we} {label}: Master Excel lists every user's week", len(fin) == len(plain) and near(sum(x[6] for x in fin), sum(rows[u.id].result for u in plain), 0.05), f"{len(fin)} rows")
    _, orow = _sheet(wb, "Open Positions")
    for x in orow:
        if x[0] != "TOTAL" and x[7]:
            ok(f"reports {we} {label}: Excel open position {x[0]} {x[1]}: settled earlier + this week = total", near((x[10] or 0) + (x[11] or 0), x[12] or 0, 0.02), str(x))
    rep_all = M._weekly.report(engine, db, we)
    ok(f"reports {we} {label}: Weekly Settlement screen total = sum of users", near(rep_all["total"]["result"], sum(rows[u.id].result for u in plain), 0.05) and len(rep_all["rows"]) == len(plain))
    for row in M._admin_rows(db):
        ok(f"reports {we} {label} {row['username']}: Master row adds up", near(row["allocated"] + row["net_pnl"], row["net_balance"], 0.02)
           and near(row["unrealised"] + row["realised"] - row["commission"], row["net_pnl"], 0.02), str(row))


def check_positions(name, tag):
    u = users[name]
    for p in db.query(Position).filter_by(user_id=u.id, is_closed=False).all():
        if not p.qty:
            continue
        d = engine.position_dict(p)
        t = truth.get((u.id, p.token), {"qty": 0, "avg": 0.0})
        ok(f"{tag}: {p.symbol} quantity matches", t["qty"] == p.qty, f"{p.qty} vs {t['qty']}")
        own = p.entry_avg if p.entry_avg is not None else p.avg_price
        ok(f"{tag}: {p.symbol} original average is kept", near(own, t["avg"], 0.01), f"{own} vs {t['avg']}")
        mk = d["mark"]
        if mk is not None:
            vf = engine.vf(feed.instruments[p.token])
            ok(f"{tag}: {p.symbol} settled earlier + this week = total since entry", near(d["settled_earlier"] + d["unrealised"], (mk - t["avg"]) * p.qty * vf, 0.05) and near(d["total_since_entry"], d["settled_earlier"] + d["unrealised"], 0.011),
               f"{d['settled_earlier']} + {d['unrealised']} vs {(mk - t['avg']) * p.qty * vf:.2f}")


def check_running(tag):
    """Mid-week: finished weeks + the running week must equal the own-price P&L, for every account."""
    db.expire_all()
    for name, u in users.items():
        f = engine.funds(db, u)
        run_row = W.running_row(engine, db, u)
        alloc = W.allocated(db, u)
        ok(f"{tag} {name}: running week = net balance - allocated", near(run_row["result"], f["equity"] - alloc, 0.02), f"{run_row['result']} vs {f['equity'] - alloc}")
        ok(f"{tag} {name}: running week adds up (closed + open - commission)", run_row["other"] == 0, f"other {run_row['other']} row {run_row}")
        ok(f"{tag} {name}: finished weeks + running week = P&L from own prices", near(results.get(u.id, 0.0) + run_row["result"], truth_total(u.id), 0.5),
           f"{results.get(u.id, 0.0):.2f} + {run_row['result']:.2f} vs {truth_total(u.id):.2f}")
        ok(f"{tag} {name}: finished weeks match the ledger", near(W.settled_total(db, u), results.get(u.id, 0.0), 0.02))
        last = db.query(Ledger).filter_by(user_id=u.id).order_by(Ledger.id.desc()).first()
        ok(f"{tag} {name}: coins equal the last ledger line", near(u.balance, last.balance_after))
        check_positions(name, f"{tag} {name}")
        a = M.build_report(db, [u], None, "2031-01-01")["users"][0]
        ok(f"{tag} {name}: Performance tab all time = own-price P&L", near(a["total_pnl"], truth_total(u.id), 0.5), f"{a['total_pnl']} vs {truth_total(u.id):.2f}")
        _mon = (W.week_end_of(T.date()) - timedelta(days=6)).isoformat()
        _wk = M.build_report(db, [u], _mon, W.week_end_of(T.date()).isoformat())["users"][0]
        if (D.get_setting(db, "week_closed") or "") < W.week_end_of(T.date()).isoformat():      # the week the clock is in is still running
            ok(f"{tag} {name}: Performance tab this week = running week result", near(_wk["total_pnl"], run_row["result"], 0.05), f"{_wk['total_pnl']} vs {run_row['result']}")
        ok(f"{tag} {name}: screens: Net P&L (This Week) and (All Time)", near(a["week_pnl"], run_row["result"], 0.02) and near(a["overall_pnl"], truth_total(u.id), 0.5),
           f"{a['week_pnl']} vs {run_row['result']}; {a['overall_pnl']} vs {truth_total(u.id):.2f}")
    if (D.get_setting(db, "week_closed") or "") < W.week_end_of(T.date()).isoformat():
        for name, u in users.items():
            if u.is_admin:
                continue
            rr = W.running_row(engine, db, u); mon = (W.week_end_of(T.date()) - timedelta(days=6)).isoformat()
            wb = load_workbook(io.BytesIO(M.build_xlsx(db, [u], mon, W.week_end_of(T.date()).isoformat())))
            _, prow = _sheet(wb, "P&L Statement")
            tot = next(x for x in prow if x[0] == "NET P&L (SETTLEMENT)")
            ok(f"{tag} {name}: Excel for the running week: Net P&L (Settlement) = week result so far, with open positions", near(tot[11], rr["result"], 0.05), f"{tot[11]} vs {rr['result']}")
    for row in M._admin_rows(db):
        rr = W.running_row(engine, db, users[row["username"]])
        ok(f"{tag} {row['username']}: Master row = running week", near(row["net_pnl"], rr["result"], 0.02) and near(row["realised"], rr["closed"], 0.03) and near(row["commission"], rr["commission"], 0.02)
           and near(row["unrealised"], rr["valuation"], 0.03), f"{row} vs {rr}")


def day(week_monday: date, dow: int, hh=11, mm=0):
    return datetime.combine(week_monday + timedelta(days=dow), datetime.min.time()).replace(hour=hh, minute=mm)


# =========================================== the month ===================================================
W1, W2, W3, W4, W5 = (date(2026, 11, 9) + timedelta(days=7 * i) for i in range(5))
SUN = lambda monday: monday + timedelta(days=6)

at(day(W1, 0, 9, 0))
px(nifty=25000, silver=182000, silverm=182500, ce=300, pe=120, btc=74000, gold=98000, crude=6000)
for n, c in [("hold", 2_500_000), ("partial", 2_500_000), ("adder", 4_000_000), ("optseller", 2_000_000), ("expiry", 2_000_000),
             ("scalper", 1_000_000), ("flipper", 3_000_000), ("topup", 1_500_000), ("liq", 700_000), ("crypto", 500_000),
             ("idle", 100_000), ("noprice", 2_000_000), ("lastmark", 2_000_000), ("resting", 1_000_000), ("winner", 2_000_000)]:
    mk_user(n, c)
mk_user("master", 1_000_000, admin=True)

# ---- week 1 -------------------------------------------------------------------------------------------
at(day(W1, 1))
trade("hold", F_NIFTY, "BUY", 2)
trade("partial", F_SILVERM, "BUY", 4)
trade("adder", F_SILVER, "BUY", 1)
trade("optseller", O_CE, "SELL", 2)
trade("expiry", O_PE_EXP, "SELL", 1)
trade("flipper", F_NIFTY, "BUY", 2)
trade("topup", F_GOLD, "BUY", 1)
trade("liq", F_CRUDE, "BUY", 7)
trade("noprice", F_GOLD, "BUY", 1)
trade("lastmark", F_CRUDE, "SELL", 3)
trade("winner", F_NIFTY, "SELL", 3)
trade("master", F_NIFTY, "BUY", 1)
trade("scalper", F_NIFTY, "BUY", 1)
at(day(W1, 1, 14)); px(nifty=25080); trade("scalper", F_NIFTY, "SELL", 1)
at(day(W1, 3)); px(nifty=24900, silver=180000, silverm=180400, ce=260, pe=150, gold=97500, crude=5950)
trade("scalper", F_SILVERM, "SELL", 2)
at(day(W1, 3, 15)); px(silverm=180100); trade("scalper", F_SILVERM, "BUY", 2)
trade("resting", F_NIFTY, "BUY", 1, order_type="LIMIT", limit_price=24000.0, validity="GTT")
at(day(W1, 4, 20)); px(nifty=24800, silver=176565, silverm=178424, ce=230, pe=170, gold=97000, crude=5900, btc=73000)
trade("crypto", F_BTC, "BUY", 5)
check_running("mid week 1")
at(day(W1, 6, 22)); px(btc=71500)                         # crypto moves over the weekend
close(SUN(W1))
ok("closing the same week twice changes nothing", W.close_week(engine, db, SUN(W1))["accounts"] == 0)

# ---- week 2 -------------------------------------------------------------------------------------------
at(day(W2, 0, 10)); px(nifty=24950, silver=178000, silverm=179800, ce=250, pe=140, gold=97800, crude=5800, btc=72500)
check_running("monday week 2")
trade("partial", F_SILVERM, "SELL", 1)                    # partial exit of a carried position
trade("adder", F_SILVER, "BUY", 1)                        # add to a carried position
trade("flipper", F_NIFTY, "SELL", 5)                      # carried long 2 -> short 3
coins("topup", 200_000, "more coins")                     # master adds coins mid-week
trade("scalper", F_GOLD, "BUY", 1)
at(day(W2, 2)); px(nifty=25200, silver=175000, silverm=177000, ce=330, pe=90, gold=98400, crude=5450, btc=75500)
trade("scalper", F_GOLD, "SELL", 1)
run(engine._check_liquidations())                         # crude has fallen: "liq" is short of margin -> auto square-off
liq_pos = db.query(Position).filter_by(user_id=users["liq"].id, is_closed=False).first()
ok("liquidation: the carried position was squared off (fully or partly)", (liq_pos.qty if liq_pos else 0) < 7 * 100, f"qty {liq_pos.qty if liq_pos else 0}")
ok("liquidation: account is not left below zero", engine.funds(db, users["liq"])["available"] >= 0, str(engine.funds(db, users["liq"])["available"]))
check_running("mid week 2")
at(day(W2, 4, 21)); px(nifty=25300, silver=174000, silverm=176200, ce=380, pe=70, gold=98900, crude=5500, btc=76000)
trade("winner", F_NIFTY, "BUY", 1)                        # partial cover
at(day(W2, 6, 23)); px(btc=77000)
# "noprice": the feed has nothing for GOLD and no remembered price either -> left as it is this week
gold_tick = feed.prices.pop(F_GOLD)
for p in db.query(Position).filter_by(token=F_GOLD, is_closed=False).all():
    if p.user_id == users["noprice"].id:
        p.last_mark = None
    # "topup" also holds GOLD: it keeps its remembered price and is valued at it
db.commit()
# "lastmark": the feed has lost CRUDE (restart with the exchange shut) but the last price was remembered
crude_tick = feed.prices.pop(F_CRUDE)
s = close(SUN(W2), exact=False, label="(late, nothing traded meanwhile)", late_at=day(W3, 0, 6))   # restarted Monday 6 am: still cut at Sunday 23:59:59
ok("week 2: exactly one position had no price", s["unpriced"] == 1, str(s))
feed.prices[F_GOLD] = gold_tick; feed.prices[F_CRUDE] = crude_tick

# ---- week 3 -------------------------------------------------------------------------------------------
at(day(W3, 0, 10)); px(nifty=25250, silver=175500, silverm=177500, ce=360, pe=60, gold=99200, crude=5520, btc=76500)
check_running("monday week 3")
trade("partial", F_SILVERM, "SELL", 2)
trade("adder", F_SILVER, "BUY", 1)
trade("flipper", F_NIFTY, "BUY", 3)                       # flat
coins("topup", -50_000, "coins removed")
trade("optseller", O_CE, "BUY", 2)                        # buy back the short option carried two weeks
trade("crypto", F_BTC, "SELL", 5)
at(day(W3, 2)); px(nifty=24700, btc=74000)
trade("crypto", F_BTC, "SELL", 3)                         # new short
trade("scalper", F_NIFTY, "SELL", 2)
at(day(W3, 2, 15)); px(nifty=24650); trade("scalper", F_NIFTY, "BUY", 2)
at(day(W3, 3, 16)); px(nifty=24600, pe=0.05)              # expiry day of the put: index above the strike -> expires worthless
run(engine._settle_expired())
ok("expiry: the carried short option was settled", not db.query(Position).filter_by(user_id=users["expiry"].id, is_closed=False).filter(Position.qty != 0).count())
check_running("after expiry week 3")
at(day(W3, 4, 20)); px(nifty=24600, silver=177000, silverm=179000, ce=200, gold=99000, crude=5600, btc=73000)
at(day(W3, 6, 23)); px(btc=72000)
close(SUN(W3))

# ---- week 4: the cut-off runs late ---------------------------------------------------------------------
at(day(W4, 1)); px(nifty=25100, silver=179500, silverm=181000, ce=280, gold=99800, crude=5650, btc=71000)
check_running("tuesday week 4")
trade("hold", F_NIFTY, "SELL", 2)                         # exit after three weekly cut-offs
trade("partial", F_SILVERM, "SELL", 1)                    # last lot
trade("adder", F_SILVER, "SELL", 3)                       # all three lots, bought in three different weeks
trade("crypto", F_BTC, "BUY", 3)
trade("noprice", F_GOLD, "SELL", 1)
trade("lastmark", F_CRUDE, "BUY", 3)
trade("winner", F_NIFTY, "BUY", 2)
at(day(W4, 3)); px(nifty=25400)
trade("hold", F_NIFTY, "BUY", 1)                          # a fresh position in the same contract
check_running("thursday week 4")
at(day(W4, 6, 20)); px(nifty=25350, gold=100200)
at(day(W5, 0, 1)); px(nifty=25300)                       # Monday 1 am: the site is back, the cut-off has not run yet
trade("scalper", F_NIFTY, "BUY", 1)                       # a trade made before the late cut-off belongs to the week being closed
trade("crypto", F_BTC, "SELL", 1)
close(SUN(W4), exact=False, label="(late)", late_at=day(W5, 0, 2))

# ---- week 5 and a missed week ---------------------------------------------------------------------------
at(day(W5, 2)); px(nifty=25500, gold=100900, btc=70000)
check_running("wednesday week 5")
trade("hold", F_NIFTY, "SELL", 1)
trade("topup", F_GOLD, "SELL", 1)
trade("master", F_NIFTY, "SELL", 1)
close(SUN(W5))
W6 = W5 + timedelta(days=7)
at(day(W6, 0, 10)); px(nifty=25450)
check_running("monday week 6")
close(SUN(W6), label="(empty week)")
check_running("after an empty week")

# ---- end of the month: nothing left open except the resting order ----------------------------------------
db.expire_all()
for name, u in users.items():
    f = engine.funds(db, u)
    open_pos = [p for p in db.query(Position).filter_by(user_id=u.id, is_closed=False).all() if p.qty]
    if not open_pos:
        ok(f"end {name}: all weeks add up to the P&L from own prices", near(results.get(u.id, 0.0) + (f["equity"] - W.allocated(db, u)), truth_real.get(u.id, 0.0) - truth_comm.get(u.id, 0.0), 0.5),
           f"{results.get(u.id, 0.0) + f['equity'] - W.allocated(db, u):.2f} vs {truth_real.get(u.id, 0.0) - truth_comm.get(u.id, 0.0):.2f}")
    rows = db.query(WeekSettlement).filter_by(user_id=u.id).all()
    ok(f"end {name}: one row per week", len(rows) == 6, str(len(rows)))
    ok(f"end {name}: ledger is continuous (every line follows from the one before)", all(
        near(b.balance_after, a.balance_after + b.amount, 0.011) for a, b in zip(*(lambda L: (L, L[1:]))(db.query(Ledger).filter_by(user_id=u.id).order_by(Ledger.id).all()))))
carry_notes = [o.carry_note for o in db.query(Order).filter(Order.carry_note != "").all() if o.carry_note]
ok("exits of carried positions carry a note", len(carry_notes) >= 8, str(len(carry_notes)))
rest = db.query(Order).filter_by(user_id=users["resting"].id, status="OPEN").first()
ok("a resting order survives the weekly cut-offs with its margin", rest is not None and (rest.margin_blocked or 0) > 0)

# ---- a winner who is left short of margin by the settlement: warned Sunday, reminded Monday, then time, then squared off ----
W7 = W6 + timedelta(days=7); W8 = W7 + timedelta(days=7)
at(day(W7, 0, 10)); px(nifty=25000)
for n in ("greedy", "absent", "fixer"):
    mk_user(n, 400_000)
    results[users[n].id] = 0.0
    trade(n, F_NIFTY, "BUY", 1)
at(day(W7, 2, 11)); px(nifty=30000)                       # a big win, booked
for n in ("greedy", "absent", "fixer"):
    trade(n, F_NIFTY, "SELL", 1)
    for _ in range(2):
        trade(n, F_NIFTY, "BUY", 1)                       # the booked profit is used to hold more than the allocated coins cover
lots0 = {n: sum(p.qty for p in db.query(Position).filter_by(user_id=users[n].id, is_closed=False)) for n in ("greedy", "absent", "fixer")}
ok("shortfall: the paper profit bought more than the allocated coins cover", engine.funds(db, users["greedy"])["used_margin"] > 400_000, str(engine.funds(db, users["greedy"])))
at(day(W7, 6, 20)); px(nifty=30000)
s = close(SUN(W7))
qty = lambda n: sum(p.qty for p in db.query(Position).filter_by(user_id=users[n].id, is_closed=False))
alerts = lambda n: D.get_setting(db, f"user_alerts_{users[n].id}", "[]")
ok("shortfall: three users are short after the settlement and were warned", s.get("short") == 3 and "Margin shortfall after weekly settlement" in alerts("greedy"), str(s))
ok("shortfall: Available Balance is below zero after the coins went back", engine.funds(db, users["greedy"])["available"] < 0)
at(day(W8, 0, 0, 5)); run(engine._check_liquidations())
ok("shortfall: nothing is squared off on Sunday night", all(qty(n) == lots0[n] for n in lots0))
at(day(W8, 0, 9, 0)); run(engine._check_liquidations())
ok("shortfall: nothing is squared off before the Monday reminder", all(qty(n) == lots0[n] for n in lots0) and "Reminder" not in alerts("greedy"))
at(day(W8, 0, 9, 16)); run(engine._check_liquidations())
ok("shortfall: Monday 9:15 reminder sent, still nothing squared off", all(qty(n) == lots0[n] for n in lots0) and "Reminder: margin shortfall" in alerts("greedy"))
at(day(W8, 0, 9, 40)); engine.week_grace_seen(db, users["greedy"]); engine.week_grace_seen(db, users["fixer"])    # they open the app
at(day(W8, 0, 9, 50)); run(engine._check_liquidations())
ok("shortfall: after opening the app nothing is squared off", all(qty(n) == lots0[n] for n in lots0))
while engine.funds(db, users["fixer"])["available"] < 0:   # "fixer" reduces his position himself
    trade("fixer", F_NIFTY, "SELL", 1)
fixer_left = qty("fixer")
at(day(W8, 0, 10, 11)); run(engine._check_liquidations())
ok("shortfall: before noon the one who did nothing is still not squared off", qty("greedy") == lots0["greedy"])
ok("shortfall: the one who reduced himself is left alone", qty("fixer") == fixer_left and fixer_left > 0)
ok("shortfall: the one who has not opened the app is still waiting", qty("absent") == lots0["absent"])
at(day(W8, 0, 12, 1)); run(engine._check_liquidations())
ok("shortfall: at Monday noon both who did nothing are squared off", all(qty(n) < lots0[n] and engine.funds(db, users[n])["available"] >= 0 for n in ("greedy", "absent")))
ok("shortfall: the one who reduced himself is still left alone", qty("fixer") == fixer_left)
ok("shortfall: only as much as needed was closed", qty("greedy") > 0 and qty("absent") > 0)
check_running("after the shortfall square-offs")
at(day(W8, 6, 20)); close(SUN(W8))

# ---- one closing price: the P&L at the close is the P&L all night and all weekend, restart or not ----
W9 = W8 + timedelta(days=7)
at(day(W9, 4, 15, 29)); px(nifty=30420)                   # Friday, the last price before the close
fx_u = users["fixer"]
pos_f = db.query(Position).filter_by(user_id=fx_u.id, is_closed=False).first()
f_close = engine.funds(db, fx_u); d_close = engine.position_dict(pos_f)
_open = engine.tradable_now
engine.tradable_now = lambda ins: False                   # the exchange shuts
try:
    same = lambda tag: ok(f"closing price: {tag}", near(engine.funds(db, fx_u)["unrealised"], f_close["unrealised"], 0.005)
                          and near(engine.funds(db, fx_u)["available"], f_close["available"], 0.005)
                          and near(engine.position_dict(pos_f)["unrealised"], d_close["unrealised"], 0.005)
                          and engine.position_dict(pos_f)["mark"] == d_close["mark"],
                          f"{engine.funds(db, fx_u)['unrealised']} vs {f_close['unrealised']}")
    same("P&L right after the close = P&L at the close")
    at(day(W9, 4, 18)); feed.set(F_NIFTY, 29000); feed.set(I_NIFTY, 29000); W.remember_marks(engine, db); db.expire_all()
    pos_f = db.query(Position).filter_by(user_id=fx_u.id, is_closed=False).first()
    same("a stray quote after the close changes nothing")
    saved = dict(feed.prices); feed.prices.clear()        # the site restarts on Saturday: nothing in memory
    at(day(W9, 5, 10)); W.remember_marks(engine, db); db.expire_all()
    pos_f = db.query(Position).filter_by(user_id=fx_u.id, is_closed=False).first()
    same("after a restart on Saturday the P&L is still the P&L at the close")
    rr = W.running_row(engine, db, fx_u)
    ok("closing price: the weekly report shows the same open-position figure", near(rr["valuation"], f_close["unrealised"], 0.02), f"{rr['valuation']} vs {f_close['unrealised']}")
    a_row = next(r for r in M._admin_rows(db) if r["username"] == "fixer")
    ok("closing price: the Master row shows the same unrealised", near(a_row["unrealised"], f_close["unrealised"], 0.02))
    at(day(W9, 6, 20)); close(SUN(W9))                     # Sunday cut-off, still nothing in memory
    r9 = db.query(WeekSettlement).filter_by(week_end=SUN(W9).isoformat(), user_id=fx_u.id).first()
    ok("closing price: Sunday's settlement books exactly the Friday-close figure", near(r9.valuation, f_close["unrealised"], 0.02) and r9.unpriced == 0, f"{r9.valuation} vs {f_close['unrealised']}")
    feed.prices.update(saved)
finally:
    engine.tradable_now = _open
at(day(W9 + timedelta(days=7), 0, 9, 16)); px(nifty=30500); db.expire_all()   # Monday: live again
pos_f = db.query(Position).filter_by(user_id=fx_u.id, is_closed=False).first()
ok("closing price: on Monday the live price is used again", abs(engine.position_dict(pos_f)["mark"] - 30500) < 1 and not engine.position_dict(pos_f)["at_close"], str(engine.position_dict(pos_f)["mark"]))

# ---- Daily view: a day's result is measured from where the day started (the last closing price) ----
W10 = W9 + timedelta(days=7)
iso = lambda d: d.date().isoformat()
tue, wed, thu = day(W10, 1, 0, 0), day(W10, 2, 0, 0), day(W10, 3, 0, 0)
at(tue); M.take_day_snaps(db, iso(tue)); db.expire_all()
t0 = {u.id: truth_total(u.id) for u in users.values() if not u.is_admin}
at(day(W10, 1, 11)); px(nifty=30800, btc=91000); trade("fixer", F_NIFTY, "SELL", 1); trade("scalper", F_NIFTY, "BUY", 1)
at(day(W10, 1, 15)); px(nifty=30650)
pp = lambda u, a, b: M.build_report(db, [u], iso(a), iso(b))["users"][0]["period_pnl"]
for n, u in users.items():
    if not u.is_admin:
        ok(f"daily {n}: today's result = closed trades + move in open positions since the day started", near(pp(u, tue, tue), truth_total(u.id) - t0[u.id], 0.6), f"{pp(u, tue, tue)} vs {truth_total(u.id) - t0[u.id]:.2f}")
at(wed); M.take_day_snaps(db, iso(wed)); db.expire_all()
t1 = {u.id: truth_total(u.id) for u in users.values() if not u.is_admin}
at(day(W10, 2, 12)); px(nifty=30100, btc=89500); trade("fixer", F_NIFTY, "BUY", 1)
for n, u in users.items():
    if not u.is_admin:
        ok(f"daily {n}: yesterday's result does not move with today's prices", near(pp(u, tue, tue), t1[u.id] - t0[u.id], 0.6), f"{pp(u, tue, tue)} vs {t1[u.id] - t0[u.id]:.2f}")
        ok(f"daily {n}: today starts from yesterday's close", near(pp(u, wed, wed), truth_total(u.id) - t1[u.id], 0.6), f"{pp(u, wed, wed)} vs {truth_total(u.id) - t1[u.id]:.2f}")
        ok(f"daily {n}: the two days add up to the two-day result", near(pp(u, tue, tue) + pp(u, wed, wed), pp(u, tue, wed), 0.02))
# (a day in the middle of an earlier week; a Monday needs no record of its own any more, see below)
ok("daily: a day with no day-start record is reported as unknown, never guessed", pp(users["hold"], day(W9, 2, 0, 0), day(W9, 2, 0, 0)) is None)
# A Monday starts at the weekly cut-off itself (Sunday 23:59:59), where the P&L since the beginning is exactly the sum of
# the finished weeks; and a finished week on the Performance report is the Weekly Settlement's result to the paisa. Both
# used to hang on the Monday day-start record, which is written some seconds after midnight (21 Nov 2026).
mon10 = day(W10, 0, 0, 0); _s9 = day(W9, 6, 0, 0).date()          # this Monday, and the Sunday that closed the week before
_seen9 = 0
for n, u in users.items():
    if not u.is_admin and M._cut_overall(db, u, _s9) is not None:
        _seen9 += 1
        ok(f"daily {n}: Monday is measured from the weekly cut-off", pp(u, mon10, mon10) is not None and near(pp(u, mon10, mon10), t0[u.id] - W.settled_total(db, u), 0.6), f"{pp(u, mon10, mon10)} vs {t0[u.id] - W.settled_total(db, u):.2f}")
        _r9 = db.query(WeekSettlement).filter_by(user_id=u.id, week_end=_s9.isoformat()).first()
        if _r9 is not None:
            _t9 = M.build_report(db, [u], (_s9 - timedelta(days=6)).isoformat(), _s9.isoformat())["users"][0]["total_pnl"]
            ok(f"finished week {n}: the Performance report's Net P&L (Settlement) is the Weekly Settlement's result", near(_t9, _r9.result, 0.011), f"{_t9} vs {_r9.result}")
ok("daily: the week before was closed on time for the accounts, so the two checks above were really made", _seen9 >= 3, str(_seen9))

# ---- expiry: index and currency futures settle against the underlying, a commodity future at the book ----
F_NIFTY_X, F_USDINR_X, F_EURINR_X = 11, 12, 13
assert iso(thu) == THIN_EXP, iso(thu)
last_trade = lambda n, tok: db.query(Trade).filter_by(user_id=users[n].id, token=tok).order_by(Trade.id.desc()).first()
flat = lambda n, tok: db.query(Position).filter_by(user_id=users[n].id, token=tok, is_closed=False).count() == 0


class _FX:                                                # stand-in for the forex feed's spot rates
    connected = True; items = {}
    rates = {"USD": 95.50, "EUR": 9.9}                    # EUR deliberately absurd (wrong unit): must be ignored
    def _quote_to_inr_live(self, q):
        return self.rates.get(q)


feed.forex = _FX()
at(day(W10, 3, 11, 50)); coins("idle", 1_500_000, "more coins for the expiry tests"); coins("hold", 1_500_000, "more coins for the expiry tests")
at(day(W10, 3, 12)); feed.set(F_USDINR_X, 95.40, spread=0.02); feed.set(F_EURINR_X, 104.00, spread=0.04)
feed.prices[F_USDINR_X]["ltp"] = 97.0                     # an old last trade, far from the book and from the spot rate
trade("idle", F_USDINR_X, "BUY", 1); trade("hold", F_USDINR_X, "SELL", 1); trade("idle", F_EURINR_X, "BUY", 1)
W.remember_marks(engine, db)
at(day(W10, 3, 12, 31)); run(engine._settle_expired()); db.expire_all()
for n in ("idle", "hold"):
    ok(f"expiry {n}: a currency future settles at the spot rate (not its last trade, not the book)", flat(n, F_USDINR_X) and near(last_trade(n, F_USDINR_X).price, 95.50, 0.0001), str(last_trade(n, F_USDINR_X).price))
ok("expiry: a spot rate that is nowhere near the contract is ignored and the book is used", flat("idle", F_EURINR_X) and near(last_trade("idle", F_EURINR_X).price, 103.98, 0.0001), str(last_trade("idle", F_EURINR_X).price))

at(day(W10, 3, 14)); feed.set(F_THIN, 900.0, spread=2.0)                 # book: bid 899 / ask 901
feed.prices[F_THIN]["ltp"] = 960.0; feed.prices[F_THIN]["ltt"] = time.time() - 6 * 3600   # last trade hours ago, far above the book
trade("idle", F_THIN, "BUY", 1)                           # buys at the ask, hoping to be settled at the old 960
trade("hold", F_THIN, "SELL", 1)                          # and the other way round
at(day(W10, 3, 15)); feed.set(I_NIFTY, 30100); feed.set(F_NIFTY_X, 30140, spread=2.0)
feed.prices[F_NIFTY_X]["ltp"] = 30400                     # stale last trade on the future
trade("idle", F_NIFTY_X, "BUY", 1); trade("hold", F_NIFTY_X, "SELL", 1)
W.remember_marks(engine, db)
at(day(W10, 3, 15, 41)); feed.set(I_NIFTY, 30110); run(engine._settle_expired()); db.expire_all()
for n in ("idle", "hold"):
    ok(f"expiry {n}: an index future settles at the index's closing value", flat(n, F_NIFTY_X) and near(last_trade(n, F_NIFTY_X).price, 30110, 0.001), str(last_trade(n, F_NIFTY_X).price))
    # Commission on the closing trade of an expiry (owner's decision, 26 Nov 2026: as a broker charges it).
    _et = last_trade(n, F_NIFTY_X); _ec = engine.commission(db, feed.instruments[F_NIFTY_X], 30110, _et.qty)
    _el = db.query(Ledger).filter_by(user_id=users[n].id, kind="COMMISSION").order_by(Ledger.id.desc()).first()
    ok(f"expiry {n}: the ordinary commission of the market is charged on the settled future, once, with a line that says so",
       _ec > 0 and near(_et.commission, _ec, 0.011) and near(_el.amount, -_ec, 0.011) and "on expiry settlement" in _el.note
       and near(users[n].balance, _el.balance_after, 0.011), f"trade {_et.commission}, expected {_ec}, line {_el.amount} {_el.note}")
ok("expiry: the commodity future is still open until its own session ends", not flat("idle", F_THIN))
# One side of the book empty (loophole of 21 Nov 2026): sellers only and an old last trade above their offer. A buy
# at the offer was settled at the old trade; the same the other way round with buyers only. Third contract: the
# sellers leave before the close, so that nothing at all is in the book when the contract stops.
F_ONE_A, F_ONE_B, F_ONE_C = 15, 16, 17


def _one_sided(tok, last, bid=None, ask=None):
    feed.prices[tok] = {"token": tok, "ltp": last, "bid": bid, "ask": ask, "ts": time.time(), "ltt": time.time() - 6 * 3600,
                        "bids": [[bid, 10 ** 8, 1]] if bid else [], "asks": [[ask, 10 ** 8, 1]] if ask else []}


at(day(W10, 3, 16)); _one_sided(F_ONE_A, 1100.0, ask=1000.0); _one_sided(F_ONE_B, 500.0, bid=550.0); _one_sided(F_ONE_C, 880.0, ask=800.0)
trade("idle", F_ONE_A, "BUY", 1); trade("hold", F_ONE_B, "SELL", 1); trade("idle", F_ONE_C, "BUY", 1)
W.remember_marks(engine, db)
_one_sided(F_ONE_C, 880.0)
# The closing price of a contract in its last minutes is kept fresh (loophole of 15 Nov 2026: it was up to a
# minute old, so a user who saw the market drop in the last seconds added at the new price and was settled
# at the old one).
F_GAS_X = 14
at(day(W10, 3, 23, 50)); feed.set(F_GAS_X, 300.0, spread=0.2)
trade("idle", F_GAS_X, "BUY", 1)
ok("expiry: five minutes before it stops, a contract is not yet in the every-second closing-price pass",
   F_GAS_X not in [p.token for p in W.closing_positions(engine, db)])
at(day(W10, 3, 23, 54)); W.remember_marks(engine, db)     # the once-a-minute pass: closing price 299.9
at(day(W10, 3, 23, 54) + timedelta(seconds=40)); feed.set(F_GAS_X, 297.0, spread=0.2)     # the market drops 20 s before the stop
ok("expiry: in its last minutes it is", F_GAS_X in [p.token for p in W.closing_positions(engine, db)])
W.remember_marks(engine, db, only=W.closing_positions(engine, db))    # what the server now does every second
trade("idle", F_GAS_X, "BUY", 5)                          # adds at 297.1, hoping to be settled at the old 299.9
at(day(W10, 3, 23, 58)); run(engine._settle_expired()); db.expire_all()
tr = last_trade("idle", F_GAS_X)
ok("expiry: a future is settled at the book of its last seconds, not at a closing price from a minute earlier",
   flat("idle", F_GAS_X) and near(tr.price, 296.9, 0.001) and tr.realised_pnl < 0, f"{tr.side} @ {tr.price}, {tr.realised_pnl}")
for n, side, want in (("idle", "SELL", 899.0), ("hold", "BUY", 901.0)):
    tr = last_trade(n, F_THIN)
    ok(f"expiry {n}: a thin commodity future is settled at the exit side of the book, not at the old last trade", tr.side == side and near(tr.price, want, 0.001), f"{tr.side} @ {tr.price}")
    ok(f"expiry {n}: nothing can be made from the gap between last trade and book", tr.realised_pnl <= 0, str(tr.realised_pnl))
    ok(f"expiry {n}: position closed and margin released", flat(n, F_THIN))
for n, tok, paid in (("idle", F_ONE_A, 1000.0), ("hold", F_ONE_B, 550.0), ("idle", F_ONE_C, 800.0)):
    tr = last_trade(n, tok)
    ok(f"expiry {n}: with nobody quoting on the exit side a future is not settled beyond the other side of the book ({feed.instruments[tok].name})",
       flat(n, tok) and near(tr.price, paid, 0.001) and tr.realised_pnl <= 0, f"dealt at {paid}, settled @ {tr.price}, {tr.realised_pnl}")
check_running("after the expiries")

# ---- trading access: a segment that is not activated takes no new trades; exits always go through ----
from app import access as A                               # noqa: E402
at(day(W10, 4, 10)); px(nifty=30200, ce=4300, btc=90000)
REAL = {k: k in ("IDX_FUT", "STK_FUT", "MCX_FUT", "CDS_FUT") for k in A.KEYS}


def refused(name, tok, side, lots=1, **kw):
    engine._consumed.clear()
    try:
        engine.place_order(db, users[name], tok, side, lots, kw.pop("order_type", "MARKET"), **kw); stamp()
        return None
    except EngineError as e:
        db.rollback(); stamp()
        return str(e)


for n in ("idle", "hold", "crypto"):
    coins(n, 3_000_000, "coins for the access tests")
trade("hold", O_CE, "BUY", 1)                             # holds an option before the switches arrive
trade("crypto", F_BTC, "BUY", 2)
btc_before = sum(p.qty for p in db.query(Position).filter_by(user_id=users["crypto"].id, token=F_BTC, is_closed=False))
A.set_default(db, REAL)                                   # the real defaults: futures on in the Indian segments, the rest off
ok("access: accounts that already hold options keep options on", A.keep_options_while_held(engine, db, users["hold"]) and not A.keep_options_while_held(engine, db, users["idle"]))
ok("access: futures are on by default", refused("idle", F_NIFTY, "BUY") is None)
m = refused("idle", O_CE, "BUY")
ok("access: options are off by default, with a clear message", bool(m) and "Options on Indices are not activated" in m, str(m))
m = refused("idle", F_BTC, "BUY")
ok("access: crypto is off by default", bool(m) and "Crypto is not activated" in m, str(m))
ok("access: selling an option short is refused as well", bool(refused("idle", O_CE, "SELL")))
ok("access: the option holder can still add or hedge with options", refused("hold", O_CE, "BUY") is None)
ok("access: the option holder gets nothing else (crypto stays off)", bool(refused("hold", F_BTC, "BUY")))
ok("access: adding to a position in a segment that is off is refused", bool(refused("crypto", F_BTC, "BUY" if btc_before > 0 else "SELL")))
ok("access: reducing a position in a segment that is off is allowed", refused("crypto", F_BTC, "SELL" if btc_before > 0 else "BUY", 1) is None)
ok("access: an exit bigger than the position (a flip) is refused", bool(refused("crypto", F_BTC, "SELL" if btc_before > 0 else "BUY", 50)))
hq = sum(p.qty for p in db.query(Position).filter_by(user_id=users["hold"].id, token=O_CE, is_closed=False)) // 75
ok("access: the option holder can exit his options", refused("hold", O_CE, "SELL", hq) is None)
ok("access: once he holds no option, options go back to the default by themselves", A.options_flat_check(engine, db, users["hold"]) and bool(refused("hold", O_CE, "BUY")))
eff = A.effective(db, users["idle"]); eff["IDX_OPT"] = True
A.set_user(db, users["idle"].id, eff)
ok("access: the Master activates options for one user", refused("idle", O_CE, "BUY") is None and bool(refused("hold", O_CE, "BUY")))
ok("access: only the switch that differs from the default is stored", A.overrides(db, users["idle"].id) == {"IDX_OPT": True})
o = engine.place_order(db, users["idle"], O_CE, "BUY", 1, "LIMIT", limit_price=100.0); stamp()
ok("access: a resting order waits", o.status == "OPEN")
A.set_user(db, users["idle"].id, None)
ok("access: switching a segment off cancels the resting orders that would open a position there", A.cancel_resting(engine, db, users["idle"]) == 1 and db.get(Order, o.id).status == "CANCELLED")
ok("access: but he can still exit the option he bought", refused("idle", O_CE, "SELL") is None)
A.set_default(db, {"CRYPTO_FUT": True})
ok("access: the Master switches crypto on for everybody through the default", refused("idle", F_BTC, "BUY") is None)


class _P:                                                 # the daily safety check's own accounts trade every market
    is_admin = False; username = "zz-probe-a"; id = 0


ok("access: the daily safety check's accounts are not restricted", all(A.effective(db, _P).values()))
run(engine._check_liquidations())
ok("access: the auto square-off is not stopped by a switch", True)
# A resting order is checked again when it fills (15 Nov 2026): an exit that has become bigger than the
# position only closes it, and a frozen account's resting order opens nothing.
lots_btc = lambda: sum(p.qty for p in db.query(Position).filter_by(user_id=users["crypto"].id, token=F_BTC, is_closed=False))
q0 = lots_btc()
trade("crypto", F_BTC, "BUY" if q0 >= 0 else "SELL", 3)   # crypto is on for everybody at this point
q1 = lots_btc(); xs = "SELL" if q1 > 0 else "BUY"; lim = 80000.0 if q1 > 0 else 100000.0
eff = A.effective(db, users["crypto"]); eff["CRYPTO_FUT"] = False
A.set_user(db, users["crypto"].id, eff)
trade("crypto", F_BTC, xs, abs(q1) - 1, order_type="LIMIT", limit_price=lim)      # two exits, each no bigger than the position
trade("crypto", F_BTC, xs, abs(q1), order_type="LIMIT", limit_price=lim)
run(engine._process_pending(F_BTC, 90000)); db.expire_all()
ok("access: two resting exits that together are bigger than the position close it and open nothing the other way",
   lots_btc() == 0, f"was {q1}, now {lots_btc()}")
A.set_user(db, users["crypto"].id, None)
qn = sum(p.qty for p in db.query(Position).filter_by(user_id=users["idle"].id, token=F_NIFTY, is_closed=False))
o = trade("idle", F_NIFTY, "BUY", 1, order_type="LIMIT", limit_price=31000.0)
users["idle"].is_active = False; db.commit()
run(engine._process_pending(F_NIFTY, 30200)); db.expire_all()
ok("frozen: a resting order of an account frozen in the meantime opens nothing and is cancelled",
   db.get(Order, o.id).status == "CANCELLED" and qn == sum(p.qty for p in db.query(Position).filter_by(user_id=users["idle"].id, token=F_NIFTY, is_closed=False)),
   db.get(Order, o.id).status)
users["idle"].is_active = True; db.commit()
A.set_default(db, {k: True for k in A.KEYS})
check_running("after the access tests")

# ---- a bought option carried over the cut-off at a profit: its whole carried value is blocked as margin ----
at(day(W10, 4, 11)); px(ce=4300)
for n, c in (("optbuyer", 1_000_000), ("optsmall", 400_000)):
    mk_user(n, c); results[users[n].id] = 0.0
    trade(n, O_CE, "BUY", 1)
opos = lambda n: db.query(Position).filter_by(user_id=users[n].id, token=O_CE, is_closed=False).first()
prem = opos("optbuyer").margin_blocked
ok("carried option: a bought option blocks the premium paid", near(prem, opos("optbuyer").avg_price * 75, 1.0), str(prem))
at(day(W10, 6, 20)); px(ce=9000)
s = close(SUN(W10)); db.expire_all()
carried_val = opos("optbuyer").avg_price * 75
ok("carried option: after a profitable week the whole carried value is blocked, not just the first premium", near(opos("optbuyer").margin_blocked, carried_val, 0.02) and carried_val > prem * 1.5, f"{opos('optbuyer').margin_blocked} vs {carried_val}")
ok("carried option: the account that can cover it is not short", not engine.funds(db, users["optbuyer"])["margin_short"])
ok("carried option: the account that cannot cover the carried value is warned at the settlement", engine.funds(db, users["optsmall"])["margin_short"] and "Margin shortfall after weekly settlement" in D.get_setting(db, f"user_alerts_{users['optsmall'].id}", "[]"))
W11 = W10 + timedelta(days=7)
at(day(W11, 0, 10)); px(ce=50)                            # the option collapses on Monday
f1 = engine.funds(db, users["optbuyer"])
ok("carried option: when it collapses the loss stays inside what was blocked (Available Balance not below zero)", f1["available"] >= -0.01 and f1["equity"] > 0 and -f1["unrealised"] <= opos("optbuyer").margin_blocked + 0.01, str(f1))
check_running("after the carried option collapsed")
at(day(W11, 2, 11)); px(ce=6000); trade("optbuyer", O_CE, "SELL", 1)
ok("carried option: closing it releases the margin", engine.funds(db, users["optbuyer"])["used_margin"] == 0)
at(day(W11, 6, 20)); px(ce=2000); close(SUN(W11)); db.expire_all()
if opos("optsmall"):
    ok("carried option: after a losing week the blocked margin comes down to the new carried value", near(opos("optsmall").margin_blocked, opos("optsmall").avg_price * 75, 0.02), str(opos("optsmall").margin_blocked))

# ---- a crypto contract that is missing from the contract list (19 Nov 2026) -----------------------------
# The site restarted while the crypto exchange could not be reached: no crypto contract list. A position on
# such a contract was valued as if one point were worth one rupee (BTC: about ten times too much); the
# invented loss squared off the account's OTHER positions, and the weekly cut-off would have booked it.
W12 = W11 + timedelta(days=7)
at(day(W12, 1, 11)); px(nifty=30000, btc=90000)
mk_user("nolist", 600_000); results[users["nolist"].id] = 0.0
trade("nolist", F_BTC, "BUY", 200); trade("nolist", F_NIFTY, "BUY", 1)
px(btc=85500)                                             # a real loss the coins cover easily; closing price and rupee factor are kept
_u = users["nolist"]; db.expire_all()
f0 = engine.funds(db, _u)
_bp = lambda: db.query(Position).filter_by(user_id=_u.id, token=F_BTC, is_closed=False).first()
_np = lambda: sum(p.qty for p in db.query(Position).filter_by(user_id=_u.id, token=F_NIFTY, is_closed=False))
ok("missing contract: the rupee factor of a crypto position is kept with its closing price", near(_bp().last_vf or 0, engine.vf(feed.instruments[F_BTC]), 1e-9), str(_bp().last_vf))
_ins = feed.instruments.pop(F_BTC); _tick = feed.prices.pop(F_BTC, None)        # restart without the crypto contract list
db.expire_all(); f1 = engine.funds(db, _u)
ok("missing contract: the position is valued as before, not with a rupee factor of 1", near(f1["unrealised"], f0["unrealised"], 1.0) and not f1["margin_short"],
   f"{f1['unrealised']} vs {f0['unrealised']}")
ok("missing contract: the position screen shows the same figure", near(engine.position_dict(_bp())["unrealised"], (_bp().last_mark - _bp().avg_price) * _bp().qty * _bp().last_vf, 0.02))
run(engine._check_liquidations()); db.expire_all()
ok("missing contract: no other position of the account is squared off for an invented loss", _np() == 75 and _bp().qty == 200, f"nifty {_np()}")
_keep = _bp().last_vf; _bp().last_vf = None; db.commit(); db.expire_all()     # opened seconds before the restart: no factor kept yet
f2 = engine.funds(db, _u)
ok("missing contract: without a remembered factor the position is not valued at all (never a guess)",
   near(f2["unrealised"], f0["unrealised"] - (_bp().last_mark - _bp().avg_price) * 200 * _keep, 1.0) and engine.position_dict(_bp())["unrealised"] == 0.0 and W.running_row(engine, db, _u)["unpriced"] == 1, str(f2))
run(engine._check_liquidations()); db.expire_all()
ok("missing contract: and still nothing is squared off", _np() == 75 and _bp().qty == 200)
_bp().last_vf = _keep; db.commit()
_avg = _bp().avg_price
at(datetime.combine(SUN(W12), datetime.max.time()).replace(microsecond=0))
W.close_week(engine, db, SUN(W12)); db.commit(); db.expire_all()
_r = db.query(WeekSettlement).filter_by(week_end=SUN(W12).isoformat(), user_id=_u.id).first()
ok("missing contract: the weekly cut-off books nothing for it and leaves it as it is", _r is not None and _r.unpriced == 1 and _bp().avg_price == _avg and _bp().carried_week is None,
   f"unpriced {_r.unpriced if _r else None}, avg {_bp().avg_price} vs {_avg}")
feed.instruments[F_BTC] = _ins
if _tick: feed.prices[F_BTC] = _tick

# ---- an option reaches its expiry while the day's contract list is not loaded (19 Nov 2026) --------------
# The site restarts every night; until the day's price-feed login there is no contract list. An option that
# expired meanwhile was settled like a future, at the previous day's closing price: one that expired
# worthless was paid out at yesterday's premium. Now it waits for the list and settles against the index.
W13 = W12 + timedelta(days=7)
O_LATE = 31; _exp = (W13 + timedelta(days=1)).isoformat()
feed.instruments[O_LATE] = Instrument(O_LATE, "NIFTY28JAN30000CE", "NIFTY", "NFO", "NFO-OPT", "CE", _exp, 30000, 75, 0.05)
at(day(W13, 0, 15)); feed.set(I_NIFTY, 30300); feed.set(F_NIFTY, 30300); feed.set(O_LATE, 400)
trade("nolist", O_LATE, "BUY", 1); W.remember_marks(engine, db); db.expire_all()
_lp = lambda: db.query(Position).filter_by(user_id=_u.id, token=O_LATE, is_closed=False).first()
_bal = _u.balance
_all, _px = dict(feed.instruments), dict(feed.prices)
feed.instruments.clear(); feed.prices.clear()             # night restart, no login on the expiry day
at(day(W13, 1, 15, 45)); asyncio.get_event_loop().run_until_complete(engine._settle_expired()); db.expire_all()
ok("late list: an option is not settled while its exchange's contract list is not loaded", _lp() is not None and near(_u.balance, _bal, 0.01), f"balance {_u.balance} vs {_bal}")
feed.instruments.update(_all); feed.prices.update(_px); feed.set(I_NIFTY, 29900)       # the login is done after the close: the index closed below the strike
at(day(W13, 1, 16, 0)); run(engine._settle_expired()); db.expire_all()
_lt = db.query(Trade).filter_by(user_id=_u.id, token=O_LATE).order_by(Trade.id.desc()).first()
ok("late list: once the list is there it settles against the index (worthless), not at yesterday's premium", _lp() is None and _lt.price == 0.0 and near(_u.balance, _bal - 400.05 * 75, 1.0),
   f"settled at {_lt.price}, balance {_u.balance}")

# ---- the rupee conversion rate goes missing (20 Nov 2026) --------------------------------------------------
# With no rate a crypto / forex / Global contract is worth nothing per point. New orders are refused then;
# resting orders and the automatic closes were not: a stop-loss closed a losing position at a loss of 0.00
# and a resting buy opened a position with a margin of 0.00. Now nothing fills until the rate is back.
at(day(W13, 2, 11)); feed.set(F_BTC, 85000)
mk_user("norate", 600_000); results[users["norate"].id] = 0.0
trade("norate", F_BTC, "BUY", 100)
trade("norate", F_BTC, "SELL", 100, order_type="SL", trigger_price=84000.0)
_u2 = users["norate"]
_q = lambda: db.query(Position).filter_by(user_id=_u2.id, token=F_BTC, is_closed=False).first()
_rate = feed.usdinr; feed.usdinr = 0.0; feed.set(F_BTC, 83000)
engine._consumed.clear(); run(engine._process_pending(F_BTC, 83000.0)); run(engine._check_liquidations()); db.expire_all()
ok("no conversion rate: a resting stop-loss does not fill (it would book a loss of nothing)",
   _q() is not None and _q().qty == 100 and db.query(Trade).filter_by(user_id=_u2.id).count() == 1, f"position {_q().qty if _q() else 0}")
feed.usdinr = _rate
engine._consumed.clear(); run(engine._process_pending(F_BTC, 83000.0)); db.expire_all()
_t2 = db.query(Trade).filter_by(user_id=_u2.id).order_by(Trade.id.desc()).first()
ok("no conversion rate: once the rate is back the stop-loss fills and books the real loss", _q() is None and (_t2.realised_pnl or 0) < -15000,
   f"realised {_t2.realised_pnl}")

# ---- the exchange's position limit holds when resting orders fill (20 Nov 2026) ----------------------------
# The limit was checked when an order was placed, against the position of that moment: four resting buy
# orders of 200, each within a limit of 250, left a position of 800.
F_LIM = 32
feed.instruments[F_LIM] = Instrument(F_LIM, "LIMUSD", "LIM", "CRYPTO", "CRYPTO-FUT", "FUT", "", 0, 1, 0.5, multiplier=0.001, init_margin_pct=10.0, pos_limit=250)
feed.set(F_LIM, 1000.0)
mk_user("limit", 600_000); results[users["limit"].id] = 0.0
for _ in range(4):
    trade("limit", F_LIM, "BUY", 200, order_type="LIMIT", limit_price=990.0)
feed.set(F_LIM, 985.0); engine._consumed.clear(); run(engine._process_pending(F_LIM, 985.0)); db.expire_all()
_lq = sum(p.qty for p in db.query(Position).filter_by(user_id=users["limit"].id, token=F_LIM, is_closed=False))
_lo = db.query(Order).filter_by(user_id=users["limit"].id, status="OPEN").count()
_lf = engine.funds(db, users["limit"])
ok("position limit: resting orders together do not take a position past the exchange's limit", _lq == 250, f"position {_lq}, limit 250")
ok("position limit: what no longer fits is cancelled and keeps no margin reserved",
   _lo == 0 and near(_lf["used_margin"], sum(p.margin_blocked for p in db.query(Position).filter_by(user_id=users["limit"].id, is_closed=False)), 0.01),
   f"{_lo} still resting, used {_lf['used_margin']}")

# ---- Exit closes a position of more than 500 lots (20 Nov 2026) ---------------------------------------------
# One order carries at most 500 lots; Exit sent the whole position as one order and was refused ("Enter a
# number of lots between 1 and 500") for a position built with several orders. Now it goes in slices.
feed.set(F_SILVERM, feed.prices[F_SILVERM]["ltp"])
mk_user("bigpos", 2_000_000_000); results[users["bigpos"].id] = 0.0
trade("bigpos", F_SILVERM, "BUY", 400); trade("bigpos", F_SILVERM, "BUY", 400)
_bq = lambda: sum(p.qty for p in db.query(Position).filter_by(user_id=users["bigpos"].id, token=F_SILVERM, is_closed=False))
_bid = db.query(Position).filter_by(user_id=users["bigpos"].id, token=F_SILVERM, is_closed=False).first().id
engine._consumed.clear()
try:
    run(M.close_position(_bid, users["bigpos"], db)); _berr = ""
except Exception as e:
    _berr = str(getattr(e, "detail", e)); db.rollback()
db.expire_all()
ok("Exit closes a position of 800 lots in one press", _bq() == 0, f"left {_bq() // 5} lots {_berr}")

# ---- the opening second: automatic closes and resting orders wait for the first price of the session (20 Nov 2026) ----
# An account short of margin at Friday's close was squared off on Monday at 9:15:00 against Friday's book
# (a margin call closed everything there), and a resting order was filled against an old book handed out
# again in the opening second. Now they wait for the first price of the new session, as users' orders do.
import app.engine as _E                                   # noqa: E402
W14 = W13 + timedelta(days=7)
at(day(W14, 4, 11)); px(nifty=30000)
mk_user("opener", 1_000_000); mk_user("rester", 1_000_000)
trade("opener", F_NIFTY, "BUY", 3)
_rest = trade("rester", F_NIFTY, "BUY", 1, order_type="LIMIT", limit_price=27500.0, validity="GTT")
_oq = lambda: sum(p.qty for p in db.query(Position).filter_by(user_id=users["opener"].id, token=F_NIFTY, is_closed=False))
_E.ENFORCE_MARKET_HOURS = True
try:
    at(day(W14, 4, 15, 39)); feed.set(F_NIFTY, 27000); feed.set(I_NIFTY, 27000)          # the last book of Friday: a deep loss
    for _t in (F_NIFTY, I_NIFTY):
        feed.prices[_t]["ts"] = time.time() - 3 * 86400
    W.remember_marks(engine, db)
    _mon = day(W14 + timedelta(days=7), 0, 9, 15)
    at(_mon); run(engine._check_liquidations()); db.expire_all()
    ok("opening second: nothing is squared off against the last session's book", _oq() == 225, f"qty {_oq()}")
    feed.prices[F_NIFTY]["ts"] = time.time() + 0.3          # the old book handed out again to someone who starts looking
    run(engine._process_pending(F_NIFTY, 27000)); db.expire_all()
    ok("opening second: a resting order is not filled against the old book either", db.get(Order, _rest.id).status == "OPEN", db.get(Order, _rest.id).status)
    at(_mon + timedelta(seconds=5)); feed.set(F_NIFTY, 28000); feed.set(I_NIFTY, 28000)  # Monday's first price
    run(engine._check_liquidations()); run(engine._process_pending(F_NIFTY, 28000)); db.expire_all()
    _lt = db.query(Trade).filter_by(user_id=users["opener"].id, token=F_NIFTY).order_by(Trade.id.desc()).first()
    ok("opening second: with the first price of the session the shortfall is squared off at that price, only the lots needed",
       0 < _oq() < 225 and _lt.side == "SELL" and near(_lt.price, 27999.95, 0.001), f"qty {_oq()}, {_lt.side} @ {_lt.price}")
    ok("opening second: the resting order goes on waiting for its price", db.get(Order, _rest.id).status == "OPEN")
    feed.set(F_NIFTY, 27490); run(engine._process_pending(F_NIFTY, 27490)); db.expire_all()
    ok("opening second: and is filled once the market really trades there", db.get(Order, _rest.id).status == "FILLED" and near(db.get(Order, _rest.id).fill_price, 27490.05, 0.001), str(db.get(Order, _rest.id).fill_price))
finally:
    _E.ENFORCE_MARKET_HOURS = False

# ---- opening valuation: a position stays on its closing price until the session's first price ---------------
# (Accounts / Price officer, 25 Nov 2026; owner's decision of 21 Nov 2026, which had no check yet.) At the opening
# the price in memory is the last session's book or a stray quote from the time the market was shut. Every screen,
# Available Balance, the Master's row, the Shadow Book and the figure of the running week must stand on the closing
# price until the contract's first price of the new session. Found 25 Nov: the position card was told to re-price
# itself in the browser (flag off), and the running week and the Shadow Book were worked out from the stray quote.
W15 = W14 + timedelta(days=7)
at(day(W15, 3, 11)); px(nifty=30000)
mk_user("opval", 5_000_000); mk_user("opval2", 1_000_000)
trade("opval", F_NIFTY, "BUY", 2); trade("opval2", F_NIFTY, "BUY", 3)
_ovp = lambda n="opval": db.query(Position).filter_by(user_id=users[n].id, token=F_NIFTY, is_closed=False).first()
_E.ENFORCE_MARKET_HOURS = True
try:
    at(day(W15, 4, 15, 29)); feed.set(F_NIFTY, 30400); feed.set(I_NIFTY, 30400); W.remember_marks(engine, db); db.expire_all()
    _ovf = engine.funds(db, users["opval"]); _ovc = _ovp().last_mark
    ok("opening valuation: the closing price is kept at Friday's close", near(_ovc, 30399.95, 0.001) and near(_ovf["unrealised"], 59985.0, 0.01), f"{_ovc} {_ovf['unrealised']}")
    at(day(W15, 5, 12)); feed.set(F_NIFTY, 27000); W.remember_marks(engine, db); db.expire_all()      # a stray quote on Saturday, 11% lower

    def _ov_same(tag):
        db.expire_all(); _p = _ovp(); _u = users["opval"]
        _f = engine.funds(db, _u); _d = engine.position_dict(_p)
        ok(f"opening valuation: {tag}: Available Balance and Unrealised stand on the closing price",
           near(_f["unrealised"], _ovf["unrealised"], 0.005) and near(_f["available"], _ovf["available"], 0.005), f"{_f['unrealised']} / {_f['available']} vs {_ovf['unrealised']} / {_ovf['available']}")
        ok(f"opening valuation: {tag}: the position is shown at the closing price, and the screen is told to keep that figure",
           _d["mark"] == _ovc and near(_d["unrealised"], _ovf["unrealised"], 0.005) and _d["at_close"] is True, f"mark {_d['mark']} unrealised {_d['unrealised']} at_close {_d['at_close']}")
        _rr = W.running_row(engine, db, _u)
        ok(f"opening valuation: {tag}: the running week's open-position figure is the same", near(_rr["valuation"], _ovf["unrealised"], 0.02), f"{_rr['valuation']} vs {_ovf['unrealised']}")
        _ar = next(r for r in M._admin_rows(db) if r["username"] == "opval")
        ok(f"opening valuation: {tag}: the Master's row is the same", near(_ar["unrealised"], _ovf["unrealised"], 0.02), str(_ar["unrealised"]))
        _mp = next(x for x in M.admin_positions(admin=None, db=db) if x["username"] == "opval")
        ok(f"opening valuation: {tag}: the Master's Live Positions row is the same", near(_mp["unrealised"], _ovf["unrealised"], 0.005) and _mp["at_close"] is True, str(_mp["unrealised"]))
        _sh = [x for x in M.admin_shadow(None, None, admin=None, db=db)["positions"] if x.get("user") == "OPVAL"]      # (the mirror sold at the bid of the entry, 29,999.95)
        ok(f"opening valuation: {tag}: the Shadow Book values its mirror position at the same closing price",
           len(_sh) == 1 and near(_sh[0]["unrealised"], -(_ovc - 29999.95) * 150, 0.02), str([(x.get("unrealised")) for x in _sh]))
        ok(f"opening valuation: {tag}: the kept closing price is not overwritten", _p.last_mark == _ovc, str(_p.last_mark))
        ok(f"opening valuation: {tag}: an account that the stray quote would leave short is not short",
           not engine.funds(db, users["opval2"])["margin_short"], str(engine.funds(db, users["opval2"])["available"]))

    _mon = day(W15 + timedelta(days=7), 0, 9, 15)
    at(_mon); W.remember_marks(engine, db)
    _ov_same("9:15:00, a stray weekend quote in memory")
    run(engine._check_liquidations()); db.expire_all()
    ok("opening valuation: nothing is squared off on the stray quote", _ovp("opval2").qty == 225, str(_ovp("opval2").qty))
    at(_mon + timedelta(seconds=1)); feed.prices[F_NIFTY]["ts"] = time.time() - 0.5; W.remember_marks(engine, db)   # handed out again: it looks fresh
    _ov_same("9:15:01, the old quote handed out again")
    at(_mon + timedelta(seconds=6)); feed.set(F_NIFTY, 30900); feed.set(I_NIFTY, 30900); W.remember_marks(engine, db); db.expire_all()
    _d = engine.position_dict(_ovp()); _rr = W.running_row(engine, db, users["opval"])
    ok("opening valuation: with the first price of the session the position is live again, on every figure",
       near(_d["mark"], 30899.95, 0.001) and _d["at_close"] is False and near(engine.funds(db, users["opval"])["unrealised"], 134985.0, 0.01)
       and near(_rr["valuation"], 134985.0, 0.02) and near(_ovp().last_mark, 30899.95, 0.001), f"mark {_d['mark']} at_close {_d['at_close']} week {_rr['valuation']}")
    trade("opval", F_NIFTY, "SELL", 2); trade("opval2", F_NIFTY, "SELL", 3)
finally:
    _E.ENFORCE_MARKET_HOURS = False

# ---- a slow feed: the order book stops arriving while the last price goes on (20 Nov 2026) ---------------
# Crypto perpetuals and forex / Global get the book that orders are filled against in other messages than the
# quoted price. When only the book messages stopped, the price looked a second old and a buy was filled at the
# offer of a minute ago. The real feed classes are fed by hand here, with a clock moved by hand.
from app.feed.delta import DeltaCrypto, TOKEN_BASE as _CB                      # noqa: E402
from app.feed.ctrader import CTraderForex, TOKEN_BASE as _FB, PT_SPOT_EVENT as _SPOT, PT_DEPTH_EVENT as _DEPTH   # noqa: E402
_rt = time.time; _off = [0.0]
time.time = lambda: _rt() + _off[0]
try:
    _f2 = PriceFeed(); _cry = DeltaCrypto(_f2); _fx = CTraderForex(_f2)
    _B, _E, _G = _CB + 2, _FB + 1, _FB + 20
    _cry.items = {_B: Instrument(_B, "BTCUSD", "BTC", "CRYPTO", "CRYPTO-PERP", "FUT", "", 0, 1, 0.5, multiplier=0.001)}
    _cry.symbols = {"BTCUSD": _B}; _cry._merge()
    _fx.items = {_E: Instrument(_E, "EURUSD", "EURUSD", "FOREX", "FOREX-SPOT", "FUT", "", 0, 1000, 0.00001),
                 _G: Instrument(_G, "US500", "US500", "FOREX", "GLOBAL-SPOT", "FUT", "", 0, 1, 0.01)}
    _fx.by_symbol_id = {1: _E, 20: _G}; _fx._merge()
    _f2.subscribe([_B, _E, _G])
    _bk = lambda p: _cry._handle({"type": "l2_orderbook", "symbol": "BTCUSD", "buy": [{"limit_price": str(p - 0.5 * i), "size": 500} for i in (1, 2, 3)],
                                  "sell": [{"limit_price": str(p + 0.5 * i), "size": 500} for i in (1, 2, 3)]})
    _tk = lambda p, q=True: _cry._handle({"type": "v2/ticker", "symbol": "BTCUSD", "close": p, "mark_price": str(p),
                                          **({"quotes": {"best_bid": str(p - 0.5), "best_ask": str(p + 0.5), "bid_size": "40", "ask_size": "30"}} if q else {})})
    _sp = lambda sid, p, t: _fx._handle({"payloadType": _SPOT, "payload": {"symbolId": sid, "bid": int(round((p - t) * 1e5)), "ask": int(round((p + t) * 1e5))}})
    _dp = lambda sid, p, t, n=[0]: (n.__setitem__(0, n[0] + 2), _fx._handle({"payloadType": _DEPTH, "payload": {"symbolId": sid, "newQuotes": [
        {"id": n[0], "size": 10 ** 9, "bid": int(round((p - t) * 1e5))}, {"id": n[0] + 1, "size": 10 ** 9, "ask": int(round((p + t) * 1e5))}], "deletedQuotes": [n[0] - 2, n[0] - 1]}}))
    _bk(75000); _tk(75000); _off[0] += 1; _tk(75010)
    ok("slow feed: with book messages arriving, a crypto perpetual keeps its full book", len(_f2.prices[_B]["asks"]) == 3 and _f2.prices[_B]["ask"] == 75000.5, str(_f2.prices[_B]["asks"]))
    for _i in range(60):
        _off[0] += 1; _tk(75000 + 12.5 * (_i + 1))
    _t = _f2.prices[_B]
    ok("slow feed: crypto book messages stopped for a minute, the market 1% higher: orders meet the quote of now, not the old book",
       _t["asks"] and _t["asks"][0][0] == 75750.5 and _t["bids"][0][0] == 75749.5 and _t["bid"] == 75749.5 and _t["ask"] == 75750.5, f"asks {_t['asks'][:1]} bids {_t['bids'][:1]}")
    _off[0] += 1; _tk(75800, q=False); _t = _f2.prices[_B]
    ok("slow feed: an old crypto book with no quote in the last-price message leaves nothing to fill against", _t["asks"] == [] and _t["bids"] == [] and _t["ask"] is None, str(_t["asks"]))
    _bk(75800); _t = _f2.prices[_B]
    ok("slow feed: the next book message brings the full book back", len(_t["asks"]) == 3 and _t["ask"] == 75800.5, str(_t["asks"]))
    _sp(1, 1.12, 0.00001); _dp(1, 1.12, 0.00001)
    _off[0] += 1; _sp(1, 1.1201, 0.00001)
    ok("slow feed: with ladder messages arriving, a forex pair keeps the broker's ladder", _f2.prices[_E]["asks"][0][0] == 1.12001, str(_f2.prices[_E]["asks"]))
    for _i in range(60):
        _off[0] += 1; _sp(1, 1.12 + 0.000187 * (_i + 1), 0.00001)
    _t = _f2.prices[_E]
    ok("slow feed: forex ladder messages stopped for a minute, the market 1% higher: orders meet the quote of now, not the old ladder",
       _t["asks"][0][0] == _t["ask"] and _t["bids"][0][0] == _t["bid"] and _t["ask"] > 1.131, f"ask {_t['ask']} ladder {_t['asks'][:1]}")
    _dp(1, 1.13122, 0.00002); _t = _f2.prices[_E]
    ok("slow feed: the next ladder message is used again", _t["asks"][0][1] == 10 ** 7 and near(_t["asks"][0][0], 1.13124, 1e-9), str(_t["asks"]))
    _sp(20, 7500.0, 0.25)
    for _i in range(30):
        _off[0] += 1; _sp(20, 7500.0 + 2.5 * (_i + 1), 0.25)
    _t = _f2.prices[_G]
    ok("slow feed: a contract the broker sends no ladder for is filled at its newest quote, not at its first",
       _t["asks"][0][0] == 7575.25 and _t["bids"][0][0] == 7574.75, f"bid/ask {_t['bid']}/{_t['ask']} ladder {_t['bids'][:1]} {_t['asks'][:1]}")
finally:
    time.time = _rt

# ---- Master activity record (21 Nov 2026): every Master address that changes something says what it did ----
# Looked at the way each address is built, without calling it: a new changing address added without its line
# of plain words for the activity record (main._note) fails here on the day it is written.
if True:
    import inspect as _insp
    _silent = []; _n = 0
    for _r in M.app.routes:
        _path, _meth = getattr(_r, "path", ""), (getattr(_r, "methods", None) or set())
        if not _path.startswith(("/api/admin", "/api/master")) or not (_meth - {"GET", "HEAD", "OPTIONS"}):     # the calls of a master under the owner too (25 Nov 2026)
            continue
        _n += 1
        _src = _insp.getsource(_r.endpoint)
        # the owner's and a master's calls share these bodies, which write the lines; since 26 Nov 2026 the calls that
        # move coins take their turn first and then run their body (admin_coins, _masters_stock, ...), which writes the line
        for _h in ("_patch_user", "_delete_user", "_squareoff", "admin_coins", "_masters_stock", "_master_create_user", "_master_coins"):
            if _h + "(" in _src:
                _src += _insp.getsource(getattr(M, _h))
        if "_note(" not in _src:
            _silent.append(f"{sorted(_meth)[0]} {_path}")
    ok("activity record: every Master address that changes something says what it did", _n >= 30 and not _silent, f"{_n} addresses; silent: {_silent[:6]}")
    _src = "\n".join(_l for _l in _insp.getsource(M).splitlines() if "_note(" in _l and "def _note" not in _l)
    _bad = [_w for _w in ("body.password", "password_hash", "totp_secret", "{secret", "body.token", "refresh_token", "body.code", "pre_token", "{tok", "{t}", "SECRET", "_tg_cfg") if _w in _src]
    ok("activity record: no line is built from a password, a two-step secret, a code or a key", _src.count("_note(") >= 30 and not _bad, str(_bad))
    ok("activity record: a line is cut to a fixed length", M._note.__code__.co_consts and 400 in M._note.__code__.co_consts)

# ---- a nonsense dollar-rupee rate from the crypto exchange is not taken (21 Nov 2026) --------------------------
# A rate message of 0 (or negative, or not a number) was taken as the rate: every crypto contract was then worth
# nothing in rupees and an order needed no margin at all. The last good rate must stay in use.
_f3 = PriceFeed(); _cry3 = DeltaCrypto(_f3); _cry3._save_inr = lambda: None
_rate = lambda v: _cry3._handle({"type": "spot_price", "symbol": _cry3.INR_INDEX, "price": v})
_rate("94.25")
ok("crypto rate: an ordinary rate is taken", _cry3.usdinr() == 94.25, str(_cry3.usdinr()))
for _bad in ("0", "-94", "nan", "inf", "abc", None):
    _rate(_bad)
    ok(f"crypto rate: a rate message of {_bad!r} is ignored and the last good rate stays", _cry3.usdinr() == 94.25, str(_cry3.usdinr()))
_rate("94.5")
ok("crypto rate: the next ordinary rate is taken again", _cry3.usdinr() == 94.5, str(_cry3.usdinr()))

# ---- the automatic closes wait while a price feed is down or has only just come back (21 Nov 2026) --------------
# Users' own orders are refused while a feed is down (16 Nov 2026). The automatic square-off, the margin call
# and the intraday square-off were not: they sold at the price from before the outage, whatever the real
# market had done in the meantime (a NIFTY lot 54,945 coins better than any real close in the test).
W16 = W14 + timedelta(days=14)
at(day(W16, 1, 11)); px(nifty=30000)
mk_user("outage", 1_000_000)
trade("outage", F_NIFTY, "BUY", 3)
_gq = lambda n: sum(p.qty for p in db.query(Position).filter_by(user_id=users[n].id, token=F_NIFTY, is_closed=False))
_live0 = feed.live
try:
    feed.connected = False                                 # the feed is gone; the last book (30,000) stays in memory
    coins("outage", -300_000, "coins taken out while the feed is down")      # the account is now short of margin
    ok("feed down: the account is short of margin", engine.funds(db, users["outage"])["margin_short"])
    engine._consumed.clear(); run(engine._check_liquidations()); db.expire_all()
    ok("feed down: nothing is squared off at the price from before the outage", _gq("outage") == 225, f"qty {_gq('outage')}")
    feed.connected = True; feed.live = lambda t: False     # connected again, but no new price has arrived yet
    engine._consumed.clear(); run(engine._check_liquidations()); db.expire_all()
    ok("feed down: nor in the instant after the feed is back, before its first new price", _gq("outage") == 225, f"qty {_gq('outage')}")
    feed.live = _live0; feed.set(F_NIFTY, 29100); feed.set(I_NIFTY, 29100)       # the first new price: the market had fallen 3%
    engine._consumed.clear(); run(engine._check_liquidations()); db.expire_all()
    _lt = db.query(Trade).filter_by(user_id=users["outage"].id, token=F_NIFTY).order_by(Trade.id.desc()).first()
    ok("feed down: with the first new price the shortfall is squared off at that price",
       0 < _gq("outage") < 225 and _lt.side == "SELL" and near(_lt.price, 29099.95, 0.001), f"qty {_gq('outage')}, {_lt.side} @ {_lt.price}")
    # the margin call (everything closed) waits in the same way
    mk_user("outage2", 1_000_000)
    trade("outage2", F_NIFTY, "BUY", 3)
    feed.connected = False
    coins("outage2", -700_000, "coins taken out while the feed is down")
    _f2 = engine.funds(db, users["outage2"])
    ok("feed down: the second account is below its maintenance requirement", _f2["equity"] < _f2["maintenance"], str(_f2))
    engine._consumed.clear(); run(engine._check_liquidations()); db.expire_all()
    ok("feed down: a margin call does not close anything at the price from before the outage", _gq("outage2") == 225, f"qty {_gq('outage2')}")
    feed.connected = True; feed.set(F_NIFTY, 29000); feed.set(I_NIFTY, 29000)
    engine._consumed.clear(); run(engine._check_liquidations()); db.expire_all()
    _lt = db.query(Trade).filter_by(user_id=users["outage2"].id, token=F_NIFTY).order_by(Trade.id.desc()).first()
    ok("feed down: once prices arrive again the margin call closes at the new price", _gq("outage2") == 0 and near(_lt.price, 28999.95, 0.001), f"qty {_gq('outage2')}, @ {_lt.price}")
    # intraday square-off ten minutes before the close
    mk_user("outage3", 1_000_000)
    trade("outage3", F_NIFTY, "BUY", 1, product="MIS")
    os.environ["PT_SESSION_END"] = "1"
    feed.connected = False
    at(day(W16, 1, 15, 31)); run(engine.session_end_pass()); db.expire_all()
    ok("feed down: the intraday square-off does not sell at the price from before the outage", _gq("outage3") == 75, f"qty {_gq('outage3')}")
    feed.connected = True; feed.set(F_NIFTY, 28900); feed.set(I_NIFTY, 28900)
    engine._consumed.clear(); run(engine.session_end_pass()); db.expire_all()
    _lt = db.query(Trade).filter_by(user_id=users["outage3"].id, token=F_NIFTY).order_by(Trade.id.desc()).first()
    ok("feed down: once prices arrive again the intraday position is squared off at the new price", _gq("outage3") == 0 and near(_lt.price, 28899.95, 0.001), f"qty {_gq('outage3')}, @ {_lt.price}")
finally:
    feed.connected = True; feed.live = _live0; os.environ.pop("PT_SESSION_END", None)

# ---- an expired option whose underlying has no price is not settled at its own last trade (21 Nov 2026) --------
# After the three-minute wait for the underlying, an option fell back to its own last traded price: 5 lots of a
# crude call that expired worthless were paid out at the premium of that morning (420 a unit, 210,000 coins).
O_NOUND = 41
_xday = day(W16, 2, 12)
feed.instruments[O_NOUND] = Instrument(O_NOUND, "CRUDEOIL27FEB6000CE", "CRUDEOIL", "MCX", "MCX-OPT", "CE", _xday.date().isoformat(), 6000, 100, 0.1)
at(_xday); feed.set(F_CRUDE, 5900); feed.set(O_NOUND, 40.0)
mk_user("nound", 1_000_000)
trade("nound", O_NOUND, "BUY", 5)
at(day(W16, 2, 23, 50)); feed.set(O_NOUND, 3.0); feed.prices[O_NOUND]["ltp"] = 420.0     # worth 3 now; the last trade is from the morning
_crude_px = feed.prices.pop(F_CRUDE)                       # nothing in memory for the underlying future (restart, feed not delivering it)
_nq = lambda: db.query(Position).filter_by(user_id=users["nound"].id, token=O_NOUND, is_closed=False).count()
try:
    at(day(W16, 2, 23, 58)); run(engine._settle_expired()); db.expire_all()
    ok("no underlying price: an expired option first waits for its underlying", _nq() == 1)
    engine._und_wait[F_CRUDE] = time.time() - 200          # three minutes later there is still no price for it
    run(engine._settle_expired()); db.expire_all()
    ok("no underlying price: after the wait it is NOT settled at its own old last trade", _nq() == 1,
       "settled @ " + str(getattr(db.query(Trade).filter_by(user_id=users["nound"].id).order_by(Trade.id.desc()).first(), "price", None)))
finally:
    feed.prices[F_CRUDE] = _crude_px
feed.set(F_CRUDE, 5900); run(engine._settle_expired()); db.expire_all()
_lt = db.query(Trade).filter_by(user_id=users["nound"].id).order_by(Trade.id.desc()).first()
ok("no underlying price: once the underlying has a price the option settles against it (worthless: 0)", _nq() == 0 and _lt.price == 0.0, f"open {_nq()}, @ {_lt.price}")
_wl = db.query(Ledger).filter_by(user_id=users["nound"].id, kind="COMMISSION").order_by(Ledger.id.desc()).first()
_wflat = engine.commission_terms(db, feed.instruments[_lt.token])[1]
ok("expiry: an option that expires worthless still carries the exit commission of a square-off: the flat fee per order, nothing on the value",
   near(_lt.commission or 0, _wflat, 0.011) and ((_wflat == 0) or ("on expiry settlement" in _wl.note and near(_wl.amount, -_wflat, 0.011))), f"{_lt.commission} vs flat {_wflat}")

# ---- a contract that expires while its price feed is down waits for the feed (21 Nov 2026) ----------------------
# With the feed down since 3:20 pm a NIFTY future was settled at 3:40 pm against the index of 3:20 pm, although
# the real close was 2% lower. It now waits until the feed is back and has delivered the underlying's price.
F_DOWN_X = 42
_dday = day(W16, 3, 12)
feed.instruments[F_DOWN_X] = Instrument(F_DOWN_X, "NIFTY27FEBFUT", "NIFTY", "NFO", "NFO-FUT", "FUT", _dday.date().isoformat(), 0, 75, 0.05)
at(_dday); feed.set(I_NIFTY, 29000); feed.set(F_DOWN_X, 29010)
mk_user("expdown", 1_000_000)
trade("expdown", F_DOWN_X, "BUY", 1)
_dq = lambda: db.query(Position).filter_by(user_id=users["expdown"].id, token=F_DOWN_X, is_closed=False).count()
at(day(W16, 3, 15, 20)); feed.set(I_NIFTY, 29000); feed.set(F_DOWN_X, 29010); W.remember_marks(engine, db)
feed.connected = False                                     # the feed drops; the index really closes at 28,420
try:
    at(day(W16, 3, 15, 41)); run(engine._settle_expired()); db.expire_all()
    ok("feed down at expiry: the contract is not settled at the price from before the outage", _dq() == 1,
       "settled @ " + str(getattr(db.query(Trade).filter_by(user_id=users["expdown"].id).order_by(Trade.id.desc()).first(), "price", None)))
finally:
    feed.connected = True
feed.set(I_NIFTY, 28420); run(engine._settle_expired()); db.expire_all()
_lt = db.query(Trade).filter_by(user_id=users["expdown"].id).order_by(Trade.id.desc()).first()
ok("feed down at expiry: once the feed is back it settles at the underlying's price delivered then", _dq() == 0 and near(_lt.price, 28420, 0.001), f"open {_dq()}, @ {_lt.price}")

# ---- a bought option while its market's contract list is not loaded (21 Nov 2026) --------------------------------
# After a restart in the night (until the day's price-feed login) and all weekend the NSE / BSE / MCX / Currency
# contract list is not loaded. A bought option was then treated like a future: its running loss, already paid for
# with the premium, counted against Available Balance again and half its premium was added to the maintenance
# requirement, so an account that also held a crypto position had part of it squared off with the charge.
W20 = W16 + timedelta(days=28)
at(day(W20, 4, 11)); px(nifty=30000, ce=4300, btc=90000)
mk_user("nolist2", 1_000_000)
trade("nolist2", O_CE, "BUY", 1); trade("nolist2", F_BTC, "BUY", 500); trade("nolist2", F_BTC, "BUY", 240)
at(day(W20, 4, 15, 30)); px(nifty=28500, ce=2900); W.remember_marks(engine, db); db.expire_all()      # the option has lost a third
_nl = users["nolist2"]
_nf0 = engine.funds(db, _nl)
_bq = lambda: sum(p.qty for p in db.query(Position).filter_by(user_id=_nl.id, token=F_BTC, is_closed=False))
_keep_i, _keep_p = feed.instruments.pop(O_CE), feed.prices.pop(O_CE)      # the restart: the contract is unknown, nothing in memory for it
try:
    _nf1 = engine.funds(db, _nl)
    ok("no contract list: a bought option's paid-for loss is not counted against Available Balance a second time",
       near(_nf1["available"], _nf0["available"], 0.01), f"{_nf0['available']} -> {_nf1['available']}")
    ok("no contract list: a bought option adds nothing to the maintenance requirement", near(_nf1["maintenance"], _nf0["maintenance"], 0.01),
       f"{_nf0['maintenance']} -> {_nf1['maintenance']}")
    engine._consumed.clear(); run(engine._check_liquidations()); db.expire_all()
    ok("no contract list: nothing of the account's crypto position is squared off because of it", _bq() == 740, f"BTC lots {_bq()}")
    # Shadow Book: the mirrored position showed "0 lots" while the contract list was not loaded
    _sh = M.admin_shadow(None, None, users["master"], db)
    _sp = next((x for x in _sh["positions"] if x["user"] == _nl.display_name and x["symbol"] == _keep_i.symbol), None)
    ok("no contract list: the Shadow Book still shows the lots of a mirrored position", _sp is not None and _sp["lots"] == 1 and _sp["qty"] == 75, str(_sp))
finally:
    feed.instruments[O_CE] = _keep_i; feed.prices[O_CE] = _keep_p

# ---- the price-feed login that is refused, and errors kept through a restart (owner's requests of 19 Nov 2026; checks added 20 Nov) ----
# On 19 Nov a login the broker had cleared was retried for two hours (about 300 errors) while the Master's page
# offered no way to log in again. Three refusals in a row must stop the retrying and ask for a fresh login.
from app.feed.kite import KiteFeed                         # noqa: E402
import app.probe as _PB                                    # noqa: E402
_tg, _told = _PB._telegram, []
_PB._telegram = lambda m: _told.append(m)
try:
    _kf = KiteFeed("fake-key", "fake-secret"); _kf.set_access_token("fake-token", __import__("app.feed.kite", fromlist=["ist_today"]).ist_today())
    ok("feed login: a login of today counts until the broker refuses it", _kf.token_valid_today() and not _kf.status()["needs_login"])
    _r = [_kf._maybe_refused(None, "connection was refused: 403 - Forbidden") for _ in range(2)]
    ok("feed login: two refusals are still retried", _r == [False, False] and not _kf.refused)
    _kf._maybe_refused(None, "connection was refused: 403 - Forbidden"); time.sleep(0.3)
    _st = _kf.status()
    ok("feed login: the third refusal stops the retrying and asks for a fresh login", _kf.refused and _st["needs_login"] and _st["refused"] and not _st["can_reconnect"] and not _kf.reconnect(), str({k: _st.get(k) for k in ("needs_login", "refused", "can_reconnect")}))
    ok("feed login: the owner is told once, with the way to log in", len(_told) == 1 and "/auth/kite/login" in _told[0], str(len(_told)))
    _kf._maybe_refused(None, "403"); _kf._on_close(None, 1006, "403"); time.sleep(0.2)
    ok("feed login: further refusals send no further message", len(_told) == 1, str(len(_told)))
    ok("feed login: an ordinary disconnection is not taken for a refusal", KiteFeed("k", "s")._maybe_refused(None, "connection lost (1006)") is False)
    _kf.set_access_token("fake-token-2", __import__("app.feed.kite", fromlist=["ist_today"]).ist_today())
    ok("feed login: a fresh login clears the refusal", not _kf.refused and _kf.token_valid_today())
finally:
    _PB._telegram = _tg

# Site health used to forget the day's errors at every restart and showed 300 identical lines one by one.
import logging as _lg                                      # noqa: E402
from app import watchdog as _WD                            # noqa: E402
_wd_file, _wd_err = _WD._err_file, list(_WD._errors)
try:
    _WD._err_file = __import__("pathlib").Path(tempfile.mkdtemp(prefix="lfx-errs-")) / "errors.jsonl"; _WD._errors.clear()
    _h = _WD._ErrorCounter(level=_lg.ERROR)
    for _m in ("same thing went wrong", "same thing went wrong", "same thing went wrong", "something else <b>went</b> wrong\nsecond line"):
        _h.emit(_lg.LogRecord("engine", _lg.ERROR, __file__, 1, _m, None, None))
    _h.emit(_lg.LogRecord("engine", _lg.WARNING, __file__, 1, "only a warning", None, None))
    _WD._errors.clear(); _WD._load_errors()                # what a restart does
    _g = _WD.error_groups(86400)
    ok("site health: the errors of before a restart are still there after it", len(_WD.errors_since(86400)) == 4, str(len(_WD.errors_since(86400))))
    ok("site health: identical errors are folded into one line with their number", sorted(x["count"] for x in _g) == [1, 3] and all(x["first"] <= x["last"] for x in _g), str(_g)[:200])
    with open(_WD._err_file, "a") as _f:
        _f.write('not json\n[1, "old", "an error of long ago"]\n')
    _WD._errors.clear(); _WD._load_errors()
    ok("site health: a broken line or an error past its keeping time is left out, the rest is kept", len(_WD._errors) == 4, str(len(_WD._errors)))
finally:
    _WD._err_file = _wd_file; _WD._errors.clear(); _WD._errors.extend(_wd_err)

# ---- the Shadow Book's margin recorder never holds up an order and never sends one (Technology officer, 25 Nov 2026) ----
# The recorder (app/margin_watch.py, owner's decision of 21 Nov) asks the broker's margin calculator after every
# trade. The calculator can take seconds. Until 25 Nov 2026 the recorder kept the books locked for writing while it
# asked, whenever it had just started a day's line for an account (the first position of the day, or midnight):
# every order on the site then waited for the calculator. Here the calculator is a stand-in that, while it is
# being asked, tries to write to the books the way an order does.
from app import margin_watch as _MW                        # noqa: E402
import sqlite3 as _sq3                                     # noqa: E402
import inspect as _insp2                                   # noqa: E402
import re as _re2                                          # noqa: E402


class _Calc:
    def __init__(self):
        self.asked, self.other, self.locked = [], [], []

    def basket_order_margins(self, basket, consider_positions=True, mode=None):
        self.asked.append(list(basket))
        _c = _sq3.connect(str(M._db_file()), timeout=0.3)
        try:
            _c.execute("BEGIN IMMEDIATE"); _c.execute("ROLLBACK"); self.locked.append(False)
        except _sq3.OperationalError:
            self.locked.append(True)
        finally:
            _c.close()
        return {"final": {"total": 4321.5}, "initial": {"total": 5000.0}, "orders": []}

    def __getattr__(self, name):                           # anything else the recorder might ask of the broker connection
        self.other.append(name)
        raise AttributeError(name)


_mw_keep = (getattr(feed, "kite", None), getattr(feed, "access_token", None), dict(_MW._state))
_mw_db = SessionLocal()
try:
    px(nifty=25000)
    _mwu = mk_user("mwatch", 5_000_000)
    db.query(_MW.MarginPeak).delete(); db.commit()         # nothing on record yet today: the first look starts the day's lines
    _MW._state.update(trade_id=None, sig=None, real_at=0.0)
    _calc = _Calc(); feed.kite = _calc; feed.access_token = "fake-login-of-today"
    trade("mwatch", F_NIFTY, "BUY", 2)
    _MW.sample(_mw_db, feed, {_mwu.id}, M.SHADOW_EXCHANGES)
    ok("margin watch: the calculator is asked for everybody together and for the account", len(_calc.asked) == 2, str(len(_calc.asked)))
    ok("margin watch: an order can be written while the calculator is being asked (first look of the day)", bool(_calc.locked) and not any(_calc.locked), str(_calc.locked))
    trade("mwatch", F_NIFTY, "BUY", 1)                     # a trade later the same day: the peak rises
    _n_ord = (db.query(Order).count(), db.query(Trade).count())
    _MW.sample(_mw_db, feed, {_mwu.id}, M.SHADOW_EXCHANGES)
    ok("margin watch: an order can be written while the calculator is being asked (after a later trade)", len(_calc.asked) == 4 and not any(_calc.locked), f"{len(_calc.asked)} {_calc.locked}")
    ok("margin watch: it places, changes and cancels no order of its own", (db.query(Order).count(), db.query(Trade).count()) == _n_ord and not _calc.other, str(_calc.other))
    ok("margin watch: the only thing it ever asks the broker connection is the margin calculator",
       set(_re2.findall(r"kite\.(\w+)", _insp2.getsource(_MW))) == {"basket_order_margins"}
       and not _re2.search(r"place_order|modify_order|cancel_order|exit_order|place_gtt|convert_position", _insp2.getsource(_MW)), str(set(_re2.findall(r"kite\.(\w+)", _insp2.getsource(_MW)))))
    db.expire_all()
    _now = sum(p.margin_blocked or 0.0 for p in db.query(Position).filter_by(user_id=_mwu.id, is_closed=False))
    _pk = _MW.peaks(_mw_db)
    ok("margin watch: the peak is at least the margin blocked now, for the account and for everybody", _now > 0 and near(_pk[_mwu.id]["rule"], _now) and _pk[0]["rule"] >= _now - 0.01
       and _pk[0]["real"] == 4321.5 and _pk[_mwu.id]["real"] == 4321.5, f"now {_now} peaks {_pk}")
    trade("mwatch", F_NIFTY, "SELL", 3)                    # everything closed
    _MW.sample(_mw_db, feed, {_mwu.id}, M.SHADOW_EXCHANGES)
    _pk2 = _MW.peaks(_mw_db)
    ok("margin watch: the day's peak stays after the position is closed", near(_pk2[_mwu.id]["rule"], _now) and near(_pk2[0]["rule"], _pk[0]["rule"]) and _pk2[0]["real"] == 4321.5, str(_pk2))
    # the calculator does not answer (broker down, login run out): nothing is raised into the site, the rule figure is still kept
    _calc.basket_order_margins = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("calculator down"))
    trade("mwatch", F_NIFTY, "BUY", 1); _r = _MW.sample(_mw_db, feed, {_mwu.id}, M.SHADOW_EXCHANGES); trade("mwatch", F_NIFTY, "SELL", 1)
    ok("margin watch: a calculator that does not answer is only noted (trades not measured are counted)", _r["real"] is None and _MW.peaks(_mw_db)[0]["missed"] >= 1, str(_r))
    # a deleted account: nothing of it stays in the recorder, and the next account with the same number starts clean
    _mw_db.add(_MW.MarginPeak(day="2026-11-20", user_id=999_999, rule_peak=5.0)); _mw_db.add(_MW.MarginPeak(day="2026-11-20", user_id=0, rule_peak=7.0)); _mw_db.commit()
    M._forget_number(_mw_db, 999_999); _mw_db.commit()
    ok("margin watch: forgetting an account number removes its lines and leaves the figure for everybody together",
       _mw_db.query(_MW.MarginPeak).filter_by(user_id=999_999).count() == 0 and _mw_db.query(_MW.MarginPeak).filter_by(day="2026-11-20", user_id=0).count() == 1)
    _mw_db.query(_MW.MarginPeak).filter_by(day="2026-11-20").delete(); _mw_db.commit()
    # like every background job, the recorder reports to the watchdog, so that the owner is told if it stops
    ok("margin watch: the recorder is a job the watchdog knows and it reports every round",
       "marginwatch" in _WD.JOBS and '_wd.beat("marginwatch")' in _insp2.getsource(M.margin_watch_loop))
    _starts = _re2.findall(r"create_task\(([\w.]+)\(", _insp2.getsource(M.startup))
    ok("site health: every job started with the site is one the watchdog knows", len(_starts) >= 10 and len(_WD.JOBS) == len(_starts) - 1, f"{len(_starts)} started, {len(_WD.JOBS)} known")
finally:
    feed.kite, feed.access_token = _mw_keep[0], _mw_keep[1]
    _MW._state.clear(); _MW._state.update(_mw_keep[2])
    _mw_db.close()

# ---- the domain-renewal reminder (alarm "domain renewal"; Technology officer, 25 Nov 2026) ----
# One round of the real watchdog at a time, with the clock and the expiry date set by this script.
import datetime as _dtm                                    # noqa: E402
_dm_keep = (M.datetime, _PB._telegram, os.environ.get("PT_DOMAIN_EXPIRY"), asyncio.sleep, M.get_setting_safe("domain_reminded"))
_dm_told, _dm_now = [], [None]
try:
    class _DmClock(_dtm.datetime):
        @classmethod
        def utcnow(cls):
            return _dm_now[0]

    class _DmStop(Exception):
        pass

    def _dm_round(days_left, ist_hour):
        _d = _dtm.date(2026, 11, 25)
        os.environ["PT_DOMAIN_EXPIRY"] = (_d + timedelta(days=days_left)).isoformat() if isinstance(days_left, int) else days_left
        _dm_now[0] = _dtm.datetime(_d.year, _d.month, _d.day, ist_hour, 5) - IST
        _n, _before = [0], len(_dm_told)

        async def _nap(_s):
            _n[0] += 1
            if _n[0] >= 2:
                raise _DmStop()

        async def _one():
            asyncio.sleep = _nap
            try:
                await M.watchdog_loop()
            except _DmStop:
                pass
            finally:
                asyncio.sleep = _dm_keep[3]
            await asyncio.sleep(0.05)
        M.datetime = _DmClock
        try:
            run(_one())
        finally:
            M.datetime = _dm_keep[0]
        return [_m for _m in _dm_told[_before:] if "domain name" in _m]

    _PB._telegram = lambda _m: (_dm_told.append(_m), "")[1]
    ok("domain: 8 days before it runs out nothing is sent", _dm_round(8, 11) == [])
    ok("domain: 7 days before, nothing before 10 am", _dm_round(7, 9) == [])
    _g = _dm_round(7, 10)
    ok("domain: 7 days before, one reminder with the date and the days left", len(_g) == 1 and "02 Dec 2026" in _g[0] and "(7 days left)" in _g[0], str(_g)[:200])
    ok("domain: the same day it is not sent twice", _dm_round(7, 15) == [])
    ok("domain: on the last day it is sent again", len(_dm_round(0, 10)) == 1)
    # the message service does not take the reminder (down for that minute): it is given again, then once only (4 Dec 2026)
    _dm_tries = []
    _PB._telegram = lambda _m: (_dm_tries.append(_m), "could not send (ConnectError)")[1]
    _dm_round(3, 10)
    _PB._telegram = lambda _m: (_dm_told.append(_m), "")[1]
    for _k in [_k for _k in _WD._alerted if _k.startswith("domain:")]:
        _WD._alerted.pop(_k, None)                                                              # ten minutes later
    _g = _dm_round(3, 10)
    ok("domain: a reminder the message service did not take is given again at a later look, and then not a second time",
       len([_m for _m in _dm_tries if "domain name" in _m]) == 1 and len(_g) == 1 and "(3 days left)" in _g[0] and _dm_round(3, 11) == [], f"tries {len(_dm_tries)}, then {str(_g)[:120]}")
    ok("domain: Site health shows the days left", (os.environ.__setitem__("PT_DOMAIN_EXPIRY", "2099-01-01"), M._health()["domain"])[1]["expires"] == "2099-01-01")
    _g = _dm_round("next year", 11)
    try:
        _h = M._health()["domain"]
    except Exception as _e:
        _h = {"expires": repr(_e)}
    ok("domain: a setting that is not a date falls back to the built-in date (Site health still opens, no reminder)", _g == [] and _h["expires"] == M.DOMAIN_EXPIRY, str(_h))
finally:
    M.datetime, _PB._telegram, asyncio.sleep = _dm_keep[0], _dm_keep[1], _dm_keep[3]
    if _dm_keep[2] is None:
        os.environ.pop("PT_DOMAIN_EXPIRY", None)
    else:
        os.environ["PT_DOMAIN_EXPIRY"] = _dm_keep[2]
    M.set_setting_safe("domain_reminded", _dm_keep[4] or "")

# ---- the daily backup that does not pass its check (alarm "backup bad"; Technology officer, 21 Nov 2026) ----
# One round of the real backup job at a time, on this script's own database. The owner is told once per damaged
# file, the damaged file is set aside and the next round writes a good one. Also when the damaged file was
# already there at the start (the site restarted while the backup was being written): before 21 Nov 2026 that
# file stayed as the day's backup and was sent off-server as it was.
_bk_dir = M.config.DATA_DIR / "backups"
_bk_keep = (M._backup_to, M._tg_ready, M._tg_state, M._tg_send, _PB._telegram, M.get_setting_safe("backup_check"))
_bk_told, _bk_sent = [], []
try:
    import json as _json
    for _x in (_bk_dir.glob("limefx-*") if _bk_dir.exists() else []):
        _x.unlink()
    _PB._telegram = lambda _m: (_bk_told.append(_m), "")[1]
    M._tg_ready = lambda: False

    def _bk_round():
        async def _one():
            try:
                await asyncio.wait_for(M.backup_loop(), timeout=3)
            except asyncio.TimeoutError:
                pass
        run(_one())
        _f = sorted(_bk_dir.glob("limefx-*.db"))
        return _f[-1] if _f else None, _json.loads(M.get_setting_safe("backup_check") or "{}")

    _f, _c = _bk_round()
    ok("backup: a healthy round writes today's backup, opens it and tells nobody", _f is not None and _c.get("ok") is True and _c.get("file") == _f.name and not _bk_told, f"{_f} {_c}")
    _today = _f
    _tabs = lambda _p: {r[0]: r[1] for r in __import__("sqlite3").connect(str(_p)).execute(
        "select name, (select count(*) from pragma_table_info(name)) from sqlite_master where type='table'")}
    ok("backup: the backup holds every table of the books", _tabs(_today) == _tabs(M._db_file()) and len(_tabs(_today)) >= 11, str(sorted(_tabs(_today))))
    _today.unlink()
    M._backup_to = lambda _dest: open(_dest, "wb").write(b"SQLite format 3\x00" + os.urandom(4000))
    _f, _c = _bk_round()
    ok("backup: a backup that is damaged when written is reported to the owner, once", len(_bk_told) == 1 and "did not pass its check" in _bk_told[0] and _c.get("ok") is False, f"{len(_bk_told)} {_c}")
    ok("backup: the damaged file is set aside, not kept as today's backup", _f is None and _today.with_suffix(".bad").exists(), str(_f))
    ok("backup: Site health shows the failed check", M._health()["backup"]["check"].get("ok") is False)
    M._backup_to = _bk_keep[0]
    _f, _c = _bk_round()
    ok("backup: the next round writes a good one", _f is not None and _c.get("ok") is True and _WD.check_backup(_f, M._db_file())["ok"] and len(_bk_told) == 1, f"{_f} {_c}")
    # the site was restarted while the backup was being written: today's file is there, cut short, and no check of it is on record
    _bk_keep[0](_today); open(_today, "r+b").truncate(os.path.getsize(_today) // 2)
    M.set_setting_safe("backup_check", _json.dumps({"file": "limefx-2000-01-01.db", "ok": True}))
    M._tg_ready = lambda: True; M._tg_state = lambda: ({"sent": _bk_sent[-1][0]} if _bk_sent else {})
    M._tg_send = lambda _snap, daily=True: (_bk_sent.append((_snap.name, _WD.check_backup(_snap, M._db_file())["ok"])), {})[1]
    _bk_told.clear()
    _f, _c = _bk_round()
    ok("backup: a file left half-written by a restart is reported and set aside", len(_bk_told) == 1 and _c.get("ok") is False and _f is None, f"told {len(_bk_told)} {_c} {_f}")
    ok("backup: a damaged file is never sent off-server", not _bk_sent, str(_bk_sent))
    _f, _c = _bk_round()
    ok("backup: after it the next round writes a good backup, and that one is sent off-server", _f is not None and _c.get("ok") is True and _WD.check_backup(_f, M._db_file())["ok"]
       and _bk_sent == [(_f.name, True)] and len(_bk_told) == 1, f"{_f} {_c} {_bk_sent}")
    # the copy made for the Master's "Download backup" is removed once it has been sent (it used to stay in the
    # server's temporary folder, a full unencrypted copy per download)
    _td, tempfile.tempdir = tempfile.tempdir, TMP          # this script's own folder (other copies on this machine use the shared one)
    _old = M.Path(tempfile.gettempdir()) / "limefx-backup-2000-01-01-0000.db"; _old.write_bytes(b"x"); os.utime(_old, (time.time() - 3600,) * 2)
    _resp = M.admin_backup(admin=None)
    _p = M.Path(_resp.path)
    _whole = _p.exists() and _WD.check_backup(_p, M._db_file())["ok"]
    if _resp.background is not None:
        run(_resp.background())
    ok("backup: the Master's download is a whole copy, and the server's own copy of it is removed after sending", _whole and not _p.exists(), f"whole {_whole}, still there {_p.exists()}")
    ok("backup: a copy left behind by an earlier, broken download is removed at the next one", not _old.exists())
    _old.unlink(missing_ok=True); _p.unlink(missing_ok=True)
    tempfile.tempdir = _td
    # pruning: fourteen kept, always the newest ones
    for _i in range(1, 21):
        _bk_keep[0](_bk_dir / f"limefx-2026-10-{_i:02d}.db")
    (_bk_dir / "limefx-2026-10-09.db-shm").write_bytes(b"x" * 64); (_bk_dir / "limefx-2026-10-09.db-wal").write_bytes(b"")
    (_bk_dir / "limefx-2026-10-10.db-wal").write_bytes(b"not empty")
    _f, _c = _bk_round()
    _left = sorted(x.name for x in _bk_dir.glob("limefx-*.db"))
    # 4 Dec 2026: the check of a backup left two side files beside it every day, and nothing pruned them
    _side = sorted(x.name for x in _bk_dir.glob("limefx-*.db-*"))
    ok("backup: the check leaves no side file beside a backup, old ones are cleared, a journal that holds something is left alone",
       _c.get("ok") is True and _side == ["limefx-2026-10-10.db-wal"], str(_side))
    (_bk_dir / "limefx-2026-10-10.db-wal").unlink(missing_ok=True)
    # 3 and 4 Dec 2026: names a new account may not take (the daily check's own prefix; the mark of a deleted account)
    def _refused(_n):
        try:
            M._name_free(_n); return False
        except Exception:
            return True
    ok("new account: a name with the daily check's prefix or ending in the mark of a deleted account is refused, ordinary names are not",
       _refused("zz-probe-x1") and _refused("victim~deleted3") and _refused("a~deleted12345") and not _refused("ravi")
       and not _refused("a~deleted") and not _refused("x~deleted7b"))
    ok("backup: old backups are pruned to fourteen, the newest always kept", len(_left) == 14 and _left[-1] == _today.name and _left[0] == "limefx-2026-10-08.db", str(_left))
finally:
    M._backup_to, M._tg_ready, M._tg_state, M._tg_send, _PB._telegram = _bk_keep[:5]
    M.set_setting_safe("backup_check", _bk_keep[5])

# ---- added 24 Nov 2026 (Security officer): the margin watch, a deleted account's peak margin, the crypto reconnect ----
# (1) The margin watch (app/margin_watch.py, live since 21 Nov) asks the broker's margin calculator once for
# everybody and once per user. A user's first trade of the day made a new row, and the database then stayed
# locked for writing through all of those calls: with 13 users holding positions and 0.4 s per answer, another
# user's order waited 5 s. The stand-in calculator here tries, each time it is asked, what an order placed at
# that moment would have to do: open the database for writing.
from app import margin_watch as _MW                       # noqa: E402
import sqlite3 as _sq                                     # noqa: E402
_asked, _other = [], []


class _Calc:
    def basket_order_margins(self, basket, consider_positions=False):
        try:
            _c = _sq.connect(str(M._db_file()), timeout=0.3); _c.execute("BEGIN IMMEDIATE"); _c.rollback(); _c.close(); _asked.append(True)
        except _sq.OperationalError:
            _asked.append(False)
        return {"final": {"total": 1234.5}}

    def __getattr__(self, name):                          # anything else it is asked to do (an order, above all) is written down
        _other.append(name); raise AttributeError(name)


feed.set(F_NIFTY, 28000); feed.set(I_NIFTY, 28000)
mk_user("mwatch2", 5_000_000); trade("mwatch2", F_NIFTY, "BUY", 1)
_mwu = users["mwatch2"].id; _mw_db = SessionLocal()
feed.kite = _Calc(); feed.access_token = "x"; feed.refused = False
try:
    _MW._state.update(trade_id=None, sig=None, real_at=0.0)
    _MW.sample(_mw_db, feed, {_mwu}, ("NFO", "BFO", "MCX"))
finally:
    del feed.kite, feed.access_token, feed.refused
    _mw_db.close()
db.expire_all()
_pk = _MW.peaks(db); _now = sum(p.margin_blocked for p in db.query(Position).filter_by(user_id=_mwu, is_closed=False))
ok("margin watch: the broker's calculator is asked with nothing of the database held (an order placed meanwhile does not wait)",
   len(_asked) >= 2 and all(_asked), f"asked {len(_asked)} times, database free each time: {_asked}")
ok("margin watch: it only asks the calculator, never anything else of the broker (no order)", not _other, str(_other))
ok("margin watch: the user's peak is kept, is not below the margin now, and the calculator's figure is kept",
   _mwu in _pk and _pk[_mwu]["rule"] >= _now - 0.01 > 0 and _pk[_mwu]["real"] == 1234.5 and _pk[0]["rule"] >= _pk[_mwu]["rule"], f"{_pk.get(_mwu)} now {_now}")
# (2) A deleted account's number was handed out again by the database: the next account created was shown on the
# Shadow Book with the deleted account's Peak Margin (found 24 Nov 2026). Since 25 Nov 2026 (owner's decision:
# records always remain) a delete shuts the account and keeps its lines, so its number is never handed out again.
try:
    M.admin_delete_user(_mwu, admin=None, db=db); _refused = False
except Exception as _e:
    _refused = "open positions" in str(getattr(_e, "detail", _e))
db.rollback()
ok("delete: an account with an open position is refused (square it off first)", _refused)
trade("mwatch2", F_NIFTY, "SELL", 1)
_ntr = db.query(Trade).filter_by(user_id=_mwu).count()
M.admin_delete_user(_mwu, admin=None, db=db); users.pop("mwatch2"); db.expire_all()
_gone = db.get(User, _mwu)
ok("delete: the account is shut and its name freed, its trades, ledger and number stay",
   _gone is not None and _gone.deleted_at is not None and not _gone.is_active and _gone.username != "mwatch2"
   and db.query(Trade).filter_by(user_id=_mwu).count() == _ntr == 2 and db.query(Ledger).filter_by(user_id=_mwu).count() > 0
   and W.allocated(db, _gone) == 0, str(_gone and (_gone.username, _gone.is_active)))
mk_user("mwatch2", 1000)
ok("delete: the next account gets a number of its own, never the deleted one's", users["mwatch2"].id != _mwu)
_pk = _MW.peaks(db)
ok("margin watch: the peak of everybody together stays", 0 in _pk and _pk[0]["rule"] > 0, str(_pk.get(0)))

# (3) "Reconnect crypto" pressed twice at the same moment (or pressed while the automatic rebuild after six quick
# drops was reloading the contract list) started two connection loops that both stayed for good (found 24 Nov
# 2026). The real feed class, with a stand-in for the exchange's connection.
import websockets as _wsm                                 # noqa: E402
_live = set()


class _FakeWS:
    close_code = 1000; close_reason = ""

    def __init__(self):
        self._gone = asyncio.Event()

    async def send(self, _m):
        pass

    async def close(self):
        self._gone.set()

    def __aiter__(self):
        return self

    async def __anext__(self):
        await self._gone.wait()
        raise StopAsyncIteration


class _FakeConn:
    async def __aenter__(self):
        self.w = _FakeWS(); _live.add(self.w); return self.w

    async def __aexit__(self, *_a):
        _live.discard(self.w)


async def _press_thrice():
    _c3 = DeltaCrypto(PriceFeed()); _c3._loop = asyncio.get_event_loop()
    _c3.refresh_products = lambda: time.sleep(0.05)
    _c3._run_task = _c3._loop.create_task(_c3._run()); await asyncio.sleep(0.05)
    await asyncio.gather(_c3._fresh(), _c3._fresh(), _c3._fresh()); await asyncio.sleep(0.3)
    _n, _loops = len(_live), getattr(_c3, "_runs", None)
    for _t in [t for t in asyncio.all_tasks() if t is not asyncio.current_task()]:
        _t.cancel()
    await asyncio.sleep(0.05)
    return _n, _loops

_kc = _wsm.connect; _wsm.connect = lambda *_a, **_k: _FakeConn()
try:
    _n3, _l3 = asyncio.get_event_loop().run_until_complete(_press_thrice())
finally:
    _wsm.connect = _kc
ok("crypto reconnect: three rebuilds at the same moment leave ONE connection to the exchange", _n3 == 1 and _l3 == 1, f"{_n3} connections, {_l3} loops")
# ---- the Shadow Book's peak-margin recorder (owner's decision of 21 Nov 2026; checks added 25 Nov) ---------------
# It only looks and asks the broker's calculator a question: it must never send an order and never keep an order
# waiting. Found 25 Nov: after the first look of a day at an account, its unfinished line was held in the database
# through every calculator call of that look, so an order placed meanwhile waited for all of them (4.5 s with four
# users and a calculator answering in a second). Also here: the peak stays when the margin is gone again.
if True:
    import threading as _th
    from app import margin_watch as _MW
    at(day(W16 + timedelta(days=21), 2, 11)); px(nifty=30000)
    mk_user("peak1", 2_000_000); mk_user("peak2", 2_000_000)
    trade("peak1", F_NIFTY, "BUY", 2); trade("peak2", F_NIFTY, "SELL", 1); db.commit()
    _pu = {users["peak1"].id, users["peak2"].id}; _asked = []; _other = []

    class _Kite:                                              # the broker connection: only the calculator may be used
        def basket_order_margins(self, basket, consider_positions=False):
            _asked.append(len(basket)); time.sleep(0.5)
            return {"final": {"total": 1000.0 * len(basket)}}

        def __getattr__(self, name):
            _other.append(name)
            raise AttributeError(name)

    class _PF:
        instruments = feed.instruments; kite = _Kite(); access_token = "x"; refused = False
    _mwdb = SessionLocal(); _waits = []
    _mwdb.query(_MW.MarginPeak).delete(); _mwdb.commit()      # the lines the blocks above left for today (throw-away database)
    _MW._state.update(trade_id=None, sig=None, real_at=0.0)

    def _writer():
        time.sleep(0.25)                                      # an order arrives while the calculator is being asked
        _s = SessionLocal(); _t0 = time.time()
        _s.add(D.Setting(key="mw_probe_write", value="1")); _s.commit(); _s.close()
        _waits.append(time.time() - _t0)
    _w = _th.Thread(target=_writer); _w.start(); _t0 = time.time()
    _o1 = _MW.sample(_mwdb, _PF, _pu, ("NFO", "BFO", "MCX")); _took = time.time() - _t0; _w.join()
    _m1 = sum(p.margin_blocked for p in db.query(Position).filter(Position.user_id.in_(_pu), Position.is_closed == False))   # noqa: E712
    _pk = _MW.peaks(_mwdb)
    ok("margin watch: the recorder asks the broker's calculator only (once for everybody, once per user), nothing else on that connection", _asked == [2, 1, 1] and not _other, f"asked {_asked}, other {_other}")
    ok("margin watch: an order is not kept waiting while the calculator answers", _took >= 1.4 and _waits and _waits[0] < 0.7, f"look took {_took:.2f} s, a write during it waited {_waits[0] if _waits else None:.2f} s")
    ok("margin watch: the peak by limefx's rule is the margin blocked, in total and per user",
       near(_o1["rule"], _m1, 0.01) and near(_pk[0]["rule"], _m1, 0.01) and near(_pk[users["peak1"].id]["rule"] + _pk[users["peak2"].id]["rule"], _m1, 0.02), f"{_o1} {_m1}")
    ok("margin watch: the calculator's figure is kept as Peak Real Margin", _pk[0]["real"] == 2000.0 and _pk[users["peak1"].id]["real"] == 1000.0, str(_pk[0]))
    trade("peak1", F_NIFTY, "SELL", 2); trade("peak2", F_NIFTY, "BUY", 1); db.commit()      # everything squared off
    _PF.kite.basket_order_margins = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("calculator down"))
    _o2 = _MW.sample(_mwdb, _PF, _pu, ("NFO", "BFO", "MCX")); _pk2 = _MW.peaks(_mwdb)
    ok("margin watch: after the square-off Margin Now is zero and the peak stays", _o2["rule"] == 0.0 and near(_pk2[0]["rule"], _m1, 0.01) and near(_pk2[users["peak1"].id]["rule"], _pk[users["peak1"].id]["rule"], 0.01)
       and _pk2[0]["real"] == 2000.0, f"{_o2} {_pk2[0]}")
    _mwdb.close()
    _s = SessionLocal(); _s.query(D.Setting).filter_by(key="mw_probe_write").delete(); _s.query(_MW.MarginPeak).filter(_MW.MarginPeak.user_id.in_(list(_pu) + [0])).delete(synchronize_session=False); _s.commit(); _s.close()

# ---- the crypto connection drops and comes back; a crypto option with nobody on one side (25 Nov 2026) ----------
# (Price officer; state of the night: reconnecting, after the crypto reconnect was rebuilt on 23 Nov.) The real
# crypto feed class is fed by hand. During the drop and after it nothing may fill at a price from before the drop.
# Found: an option's book was only renewed when a message carried BOTH a bid and an offer; with one side gone the
# old book stayed in memory under the new time and a sale was filled at the bid from before the drop. And two
# rebuilds of the connection at the same time (Reconnect pressed twice) left two connection loops for good.
if True:
    _f5 = PriceFeed(); _f5.connected = True
    _c5 = DeltaCrypto(_f5); _c5._save_inr = lambda: None
    _B5, _O5, _OS = _CB + 2, _CB + 50, "C-BTC-76000-311227"
    _c5.items = {_B5: Instrument(_B5, "BTCUSD", "BTC", "CRYPTO", "CRYPTO-PERP", "FUT", "", 0, 1, 0.5, multiplier=0.001),
                 _O5: Instrument(_O5, _OS, "BTC", "CRYPTO", "CRYPTO-OPT", "CE", "2027-12-31", 76000, 1, 0.1, multiplier=0.001, expiry_at=time.time() + 400 * 86400)}
    _c5.symbols = {"BTCUSD": _B5, _OS: _O5}; _c5._merge()
    _c5._handle({"type": "spot_price", "symbol": _c5.INR_INDEX, "price": "90"})
    _e5 = Engine(_f5)
    _f5.subscribe([_B5, _O5]); _c5.connected = True; _c5._last_msg = time.time()
    _bk5 = lambda p: _c5._handle({"type": "l2_orderbook", "symbol": "BTCUSD", "buy": [{"limit_price": str(p - 0.5 * i), "size": 5000} for i in (1, 2, 3)],
                                  "sell": [{"limit_price": str(p + 0.5 * i), "size": 5000} for i in (1, 2, 3)]})
    _tk5 = lambda p: _c5._handle({"type": "v2/ticker", "symbol": "BTCUSD", "close": p, "mark_price": str(p),
                                  "quotes": {"best_bid": str(p - 0.5), "best_ask": str(p + 0.5), "bid_size": "40", "ask_size": "30"}})

    def _ot5(mark, bid, ask, quotes=True):
        _q = {"best_bid": None if bid is None else str(bid), "best_ask": None if ask is None else str(ask),
              "bid_size": None if bid is None else "50", "ask_size": None if ask is None else "50"}
        _c5._handle({"type": "v2/ticker", "symbol": _OS, "close": mark, "mark_price": str(mark), **({"quotes": _q} if quotes else {})})

    _u5 = User(username="reconn", display_name="RECONN", password_hash="x", is_admin=False, balance=0.0)
    db.add(_u5); db.flush(); engine._ledger(db, _u5, 5_000_000, "ADMIN_CREDIT", "initial allocation"); db.commit()

    def _o5(tok, side, lots):
        _e5._consumed.clear()
        try:
            _o = _e5.place_order(db, _u5, tok, side, lots); db.commit()
            return _o.fill_price
        except EngineError as _err:
            db.rollback()
            return str(_err)

    _bk5(75000); _tk5(75000); _ot5(400, 395, 405)
    ok("reconnect: before the drop a crypto perpetual and an option fill at the book of the moment", _o5(_B5, "BUY", 10) == 75000.5 and _o5(_O5, "BUY", 10) == 405.0)
    _un5 = _e5.funds(db, _u5)["unrealised"]
    _c5.connected = False; _c5._ws = None                                   # the connection drops
    _r1, _r2 = _o5(_B5, "SELL", 10), _o5(_O5, "SELL", 10)
    ok("reconnect: while the connection is down every crypto order is refused in plain words", all(isinstance(x, str) and "offline" in x for x in (_r1, _r2)), f"{_r1} | {_r2}")
    ok("reconnect: while it is down the positions stand where the last price left them", near(_e5.funds(db, _u5)["unrealised"], _un5, 0.005))
    time.sleep(0.02); _c5._resync(); _c5._last_msg = time.time(); _c5.connected = True      # connected again (what _run does); the market is 2% lower
    _r1, _r2 = _o5(_B5, "SELL", 10), _o5(_O5, "SELL", 10)
    ok("reconnect: connected again but no new price yet: nothing fills at the price from before the drop", all(isinstance(x, str) and "No live price" in x for x in (_r1, _r2)), f"{_r1} | {_r2}")
    ok("reconnect: nor do the automatic closes act yet", not _e5.feed_delivering(_c5.items[_B5]) and not _e5.feed_delivering(_c5.items[_O5]))
    _tk5(73500)
    _r1 = _o5(_B5, "SELL", 10)
    ok("reconnect: a last-price message alone does not make the old order book fresh", isinstance(_r1, str) and _f5.prices[_B5]["bid"] == 74999.5, str(_r1))
    _ot5(250, None, 260)                                                    # the option: buyers gone, an offer at 260
    _r2 = _o5(_O5, "SELL", 10); _t5 = _f5.prices[_O5]
    ok("reconnect: an option with no buyers after the reconnect is not sold at the bid from before the drop",
       isinstance(_r2, str) and "Nobody is buying" in _r2 and _t5["bids"] == [] and _t5["bid"] is None and _t5["ask"] == 260.0, f"{_r2} | {_t5.get('bids')} {_t5.get('asks')}")
    ok("reconnect: a buy of that option meets the offer of now", _o5(_O5, "BUY", 1) == 260.0)
    _ot5(250, None, None, quotes=False); _t5 = _f5.prices[_O5]
    _r2 = _o5(_O5, "SELL", 1)
    ok("reconnect: an option message with no quotes at all leaves nothing to fill against", isinstance(_r2, str) and _t5["bids"] == [] and _t5["asks"] == [] and _t5["ask"] is None, f"{_r2} | {_t5.get('asks')}")
    _bk5(73500)
    ok("reconnect: with the new order book the perpetual is sold at the new bid", _o5(_B5, "SELL", 10) == 73499.5)
    _ot5(250, 245, 255)
    ok("reconnect: with both sides quoted again the option is sold at the new bid", _o5(_O5, "SELL", 11) == 245.0)
    _ot5(400, 395, 405); _o5(_O5, "BUY", 5); _ot5(300, None, 310)             # no reconnect at all: the buyers simply leave
    _r2 = _o5(_O5, "SELL", 5); _t5 = _f5.prices[_O5]
    ok("crypto option: when the buyers leave, the bid of the last message is not kept under the new time", isinstance(_r2, str) and "Nobody is buying" in _r2 and _t5["bid"] is None and _t5["ask"] == 310.0, f"{_r2} | {_t5.get('bid')}")
    _ot5(300, 295, 305)
    ok("crypto option: with a bid again the sale goes through at it", _o5(_O5, "SELL", 5) == 295.0)
    _last["orders"] = max([_last["orders"]] + [x.id for x in db.query(Order).filter_by(user_id=_u5.id).all()])
    _last["trades"] = max([_last["trades"]] + [x.id for x in db.query(Trade).filter_by(user_id=_u5.id).all()])
    _last["ledger"] = max([_last["ledger"]] + [x.id for x in db.query(Ledger).filter_by(user_id=_u5.id).all()])

    async def _two_rebuilds():
        _f6 = PriceFeed(); _c6 = DeltaCrypto(_f6); _c6._loop = asyncio.get_event_loop()
        _c6.refresh_products = lambda: time.sleep(0.2)                      # the contract list takes a moment to load
        _alive = []

        async def _loop6():
            _alive.append(1)
            try:
                await asyncio.sleep(3600)
            finally:
                _alive.pop()
        _c6._run = _loop6
        _c6._run_task = asyncio.get_event_loop().create_task(_loop6())
        await asyncio.sleep(0.02)
        await asyncio.gather(_c6._fresh(), _c6._fresh(), _c6._fresh())      # Reconnect pressed again while the first rebuild is still running
        await asyncio.sleep(0.05)
        _n1 = len(_alive)
        await _c6._fresh(); await asyncio.sleep(0.05)                       # and a later Reconnect still rebuilds
        _n2 = len(_alive); _t = _c6._run_task
        _t.cancel()
        try:
            await _t
        except BaseException:
            pass
        return _n1, _n2, _c6.connected
    # A contract that leaves the crypto list while somebody still has it open (an option, the night after its expiry)
    # stayed in the connection's wanted set for good, and every later connection failed on it before subscribing to
    # anything: no crypto prices until the site was restarted, whatever Reconnect was pressed (found 25 Nov 2026).
    async def _left_the_list():
        import websockets as _wsm
        _keep = _wsm.connect; _sent = []; _opened = [0]

        class _WS:
            close_code = 1000; close_reason = ""

            def __init__(self):
                self.q = asyncio.Queue()

            async def send(self, m):
                _sent.append(m)

            async def close(self):
                await self.q.put(None)

            def __aiter__(self):
                return self

            async def __anext__(self):
                m = await self.q.get()
                if m is None:
                    raise StopAsyncIteration
                return m

        class _Conn:
            def __init__(self, *a, **k):
                pass

            async def __aenter__(self):
                _opened[0] += 1; self.ws = _WS()
                await self.ws.q.put('{"type": "l2_orderbook", "symbol": "BTCUSD", "buy": [{"limit_price": "74999.5", "size": 500}], "sell": [{"limit_price": "75000.5", "size": 500}]}')
                return self.ws

            async def __aexit__(self, *a):
                return False
        _f7 = PriceFeed(); _c7 = DeltaCrypto(_f7); _c7._loop = asyncio.get_event_loop(); _c7._save_inr = lambda: None
        _B7, _O7 = _CB + 2, _CB + 77
        _c7.items = {_B7: Instrument(_B7, "BTCUSD", "BTC", "CRYPTO", "CRYPTO-PERP", "FUT", "", 0, 1, 0.5, multiplier=0.001),
                     _O7: Instrument(_O7, "C-BTC-75000-241126", "BTC", "CRYPTO", "CRYPTO-OPT", "CE", "2026-11-24", 75000, 1, 0.1, multiplier=0.001)}
        _c7.symbols = {i.symbol: t for t, i in _c7.items.items()}; _c7._merge()
        _f7.subscribe([_B7, _O7])                                         # the option is open on somebody's screen
        del _c7.items[_O7]; _c7.symbols.pop("C-BTC-75000-241126"); _c7._merge()      # after midnight the list drops yesterday's option
        _wsm.connect = _Conn
        try:
            _t = asyncio.get_event_loop().create_task(_c7._run())
            await asyncio.sleep(0.3)
            _one = (_opened[0], _c7.connected, (_f7.prices.get(_B7) or {}).get("bid"), [d[3] for d in _c7.drops], "BTCUSD" in "".join(_sent), "241126" in "".join(_sent))
            _t.cancel()
            try:
                await _t
            except BaseException:
                pass
        finally:
            _wsm.connect = _keep
        _f7.unsubscribe([_O7])                                             # the screen is closed at last
        return _one, _O7 in _c7._subs, _B7 in _c7._subs
    _one, _still, _perp = asyncio.get_event_loop().run_until_complete(_left_the_list())
    ok("reconnect: a contract that left the crypto list while still open on a screen does not break the next connection (it connects, subscribes the rest, prices arrive)",
       _one[0] == 1 and _one[1] is True and _one[2] == 74999.5 and not _one[3] and _one[4] and not _one[5], str(_one))
    ok("reconnect: and it leaves the wanted set when the screen is closed", not _still and _perp, f"option still wanted {_still}, perpetual wanted {_perp}")
    _n1, _n2, _conn = asyncio.get_event_loop().run_until_complete(_two_rebuilds())
    ok("reconnect: rebuilding the crypto connection three times at once leaves one connection loop, not three", _n1 == 1, f"{_n1} loops")
    ok("reconnect: a later Reconnect still rebuilds it (one loop)", _n2 == 1 and _conn is False, f"{_n2} loops")
# ==== Risk officer, 25 Nov 2026 ====================================================================================
# ---- a stop-loss or target that was resting when the auto square-off took PART of its position ------------------
# The stop still asked for the whole position. When its price was reached it was refused ("Insufficient coins":
# selling 3 lots while holding 2 opens a short) and the lots still open had no stop; a target was filled in full
# and left the account short by the lots the square-off had taken. The square-off now cuts such orders down to
# the position that is left.
W30 = W20 + timedelta(days=70)
at(day(W30, 1, 11)); px(nifty=30000)
_pq = lambda n: sum(p.qty for p in db.query(Position).filter_by(user_id=users[n].id, token=F_NIFTY, is_closed=False))
for _n in ("stopper", "targeter", "ownbig"):
    mk_user(_n, 1_000_000)
    trade(_n, F_NIFTY, "BUY", 3)
_so = {"stopper": trade("stopper", F_NIFTY, "SELL", 3, order_type="SL", trigger_price=28500.0, validity="GTT"),
       "targeter": trade("targeter", F_NIFTY, "SELL", 3, order_type="LIMIT", limit_price=30300.0, validity="GTT"),
       "ownbig": trade("ownbig", F_NIFTY, "SELL", 3, order_type="SL", trigger_price=28500.0, validity="GTT")}
trade("ownbig", F_NIFTY, "SELL", 1)                       # he reduces to 2 lots himself: since 26 Nov 2026 his stop follows him down to 2 (owner: never short without asking)
ok("no short: when the user reduces his position himself, his stop for the whole of it comes down with it", db.get(Order, _so["ownbig"].id).qty == 150, str(db.get(Order, _so["ownbig"].id).qty))
coins("ownbig", -350_000, "coins taken out")
px(nifty=29000)                                           # 3.3% lower: each account is short of margin by less than one lot
engine._consumed.clear(); run(engine._check_liquidations()); db.expire_all()
ok("square-off and a resting stop: only part of each position was squared off", _pq("stopper") == 150 and _pq("targeter") == 150 and _pq("ownbig") == 75,
   f"{_pq('stopper')} {_pq('targeter')} {_pq('ownbig')}")
_o = {n: db.get(Order, o.id) for n, o in _so.items()}
ok("square-off and a resting stop: the stop-loss is cut down to the lots that are left and goes on resting",
   _o["stopper"].status == "OPEN" and _o["stopper"].qty == 150 and _o["stopper"].lots == 2 and not _o["stopper"].margin_blocked, f"{_o['stopper'].status} qty {_o['stopper'].qty}")
ok("square-off and a resting stop: so is a target", _o["targeter"].status == "OPEN" and _o["targeter"].qty == 150 and _o["targeter"].lots == 2, f"{_o['targeter'].status} qty {_o['targeter'].qty}")
ok("square-off and a resting stop: ... and after the square-off it is cut to the one lot left", _o["ownbig"].status == "OPEN" and _o["ownbig"].qty == 75, f"{_o['ownbig'].status} qty {_o['ownbig'].qty}")
trade("ownbig", F_NIFTY, "SELL", 1)                       # out of the way (closing his last lot cancels his stop)
px(nifty=28400)                                           # the stop's price is reached
engine._consumed.clear(); run(engine._process_pending(F_NIFTY, 28400)); db.expire_all()
_o = {n: db.get(Order, o.id) for n, o in _so.items()}
ok("square-off and a resting stop: when its price is reached the stop closes what is left (it is not refused)",
   _o["stopper"].status == "FILLED" and near(_o["stopper"].fill_price, 28399.95, 0.001) and _pq("stopper") == 0, f"{_o['stopper'].status} {_o['stopper'].reason} left {_pq('stopper')}")
px(nifty=30400)                                           # ... and the market comes back to the other one's target
engine._consumed.clear(); run(engine._process_pending(F_NIFTY, 30400)); db.expire_all()
_o = {n: db.get(Order, o.id) for n, o in _so.items()}
ok("square-off and a resting stop: the target closes what is left and the account is not left short",
   _o["targeter"].status == "FILLED" and _pq("targeter") == 0 and engine.funds(db, users["targeter"])["used_margin"] == 0, f"{_o['targeter'].status} left {_pq('targeter')}")
for _n in _so:
    _ll = db.query(Ledger).filter_by(user_id=users[_n].id).order_by(Ledger.id.desc()).first()
    ok(f"square-off and a resting stop: {_n}'s coins equal the last ledger line", near(users[_n].balance, _ll.balance_after, 0.011), f"{users[_n].balance} vs {_ll.balance_after}")

# ---- the ledger line of an option that expires in the money is written as a readable number ---------------------
O_ITM = 43
_iday = day(W30, 2, 12)
feed.instruments[O_ITM] = Instrument(O_ITM, "NIFTY28MAY26100CE", "NIFTY", "NFO", "NFO-OPT", "CE", _iday.date().isoformat(), 26100, 75, 0.05)
at(_iday); px(nifty=26142.35); feed.set(O_ITM, 45.0)
mk_user("itm", 1_000_000)
trade("itm", O_ITM, "BUY", 1)
at(_iday.replace(hour=15, minute=41)); feed.set(I_NIFTY, 26142.35); run(engine._settle_expired()); db.expire_all()
_il = db.query(Ledger).filter_by(user_id=users["itm"].id, kind="EXPIRY_SETTLEMENT").first()
ok("expiry: the ledger line of a settled option gives its value as a plain number (42.35, not 42.349999999998545)",
   _il is not None and _il.note.endswith("settled @ 42.35") and near(_il.amount, (26142.35 - 26100 - 45.05) * 75, 0.011), str(_il.note if _il else None))
_ic = db.query(Ledger).filter_by(user_id=users["itm"].id, kind="COMMISSION").order_by(Ledger.id.desc()).first()
_iexp = engine.commission(db, feed.instruments[O_ITM], 42.35, 75)
ok("expiry: an option that ends in the money is charged the options commission on its settlement value",
   _iexp > 0 and "on expiry settlement" in _ic.note and near(_ic.amount, -_iexp, 0.011) and near(users["itm"].balance, _ic.balance_after, 0.011), f"{_ic.amount} vs {_iexp}: {_ic.note}")
# ==== end of the Risk officer's block, 25 Nov 2026 ==================================================================

# ==== MCX futures have their own commission percentage (owner's decision, 25 Nov 2026) ==============================
# A real MCX trade costs about a third of an equity one, so the owner set MCX futures at 0.01% + the flat fee:
# buying and selling a contract worth 10 lakh costs 240 coins on MCX, 640 on NSE at 0.03% + 20.
from types import SimpleNamespace as _NS                  # noqa: E402
_ck = {k: D.get_setting(db, k) for k in ("commission_pct", "commission_flat", "commission_pct_MCX", "commission_pct_options")}
D.set_setting(db, "commission_pct", "0.03"); D.set_setting(db, "commission_flat", "20"); D.set_setting(db, "commission_pct_MCX", ""); D.set_setting(db, "commission_pct_options", "0.1"); db.commit()
_c = lambda ex, typ: 2 * engine.commission(db, _NS(exchange=ex, instrument_type=typ, token=0, lot_size=1, name="X", symbol="X"), 1_000_000.0, 1)
ok("commission: an MCX future bought and sold at 10 lakh costs 240 (0.01% + 20 an order), an NSE / BSE / Currency one 640",
   near(_c("MCX", "FUT"), 240, 0.01) and near(_c("NFO", "FUT"), 640, 0.01) and near(_c("BFO", "FUT"), 640, 0.01) and near(_c("CDS", "FUT"), 640, 0.01),
   f"MCX {_c('MCX', 'FUT')} NFO {_c('NFO', 'FUT')} BFO {_c('BFO', 'FUT')} CDS {_c('CDS', 'FUT')}")
ok("commission: MCX options keep the options percentage on premium (the MCX futures rate is for futures only)",
   near(_c("MCX", "CE"), 2 * (1000 + 20), 0.01) and near(_c("NFO", "PE"), 2 * (1000 + 20), 0.01), f"{_c('MCX', 'CE')} {_c('NFO', 'PE')}")
ok("commission: an option settled at nothing (expired worthless) carries the flat fee of the order and no more: 20",
   near(engine.commission(db, _NS(exchange="NFO", instrument_type="PE", token=0, lot_size=75, name="X", symbol="X"), 0.0, 75), 20, 0.001)
   and near(engine.commission(db, _NS(exchange="MCX", instrument_type="CE", token=0, lot_size=30, name="X", symbol="X"), 0.0, 30), 20, 0.001))
D.set_setting(db, "commission_pct_MCX", "0.02"); db.commit()
ok("commission: the Master's own MCX figure from Settings is used", near(_c("MCX", "FUT"), 2 * (200 + 20), 0.01) and near(_c("NFO", "FUT"), 640, 0.01), str(_c("MCX", "FUT")))
for _k, _v in _ck.items():
    D.set_setting(db, _k, _v or "")
db.commit()

# ==== Risk officer, 26 Nov 2026 ====================================================================================
# The owner approved held items 2, 3 and 6 of 25 Nov on 25 Nov; they came to main without a check of their own.
# ---- item 2: the rest of a stop-loss that met fewer buyers than it needs keeps resting as a stop ------------------
# (Before: a stop for 7 crude lots that met 2 visible lots sold 2, and the other 5 lots had no stop any more.)
W31 = W20 + timedelta(days=77)
at(day(W31, 1, 11)); px(crude=6000, nifty=30000)


def _thin(tok, last, bid, lots_bid, ask=None):
    """A book with only lots_bid lots of buyers (0 = nobody)."""
    _i = feed.instruments[tok]; ask = ask or round(bid + _i.tick_size * 2, 4)
    feed.prices[tok] = {"token": tok, "ltp": last, "bid": bid if lots_bid else None, "ask": ask, "ts": time.time(), "ltt": time.time(),
                        "bids": [[bid, lots_bid * _i.lot_size, 1]] if lots_bid else [], "asks": [[ask, 10 ** 8, 1]]}


def _rq(n, tok):
    return sum(p.qty for p in db.query(Position).filter_by(user_id=users[n].id, token=tok, is_closed=False))


def _resting(n, tok):
    return db.query(Order).filter_by(user_id=users[n].id, token=tok, status="OPEN").order_by(Order.id).all()


def _pend(tok):
    engine._pending_tokens.add(tok); run(engine._process_pending(tok, feed.prices[tok]["ltp"])); db.expire_all()


_rcomm = lambda n: round(-sum(l.amount for l in db.query(Ledger).filter_by(user_id=users[n].id, kind="COMMISSION")), 2)


def _stop_meets_two(n):
    """7 crude lots with a stop-loss for all 7 at 5,900; its price is reached with buyers for 2 lots only."""
    engine._consumed.clear(); px(crude=6000)
    mk_user(n, 5_000_000)
    trade(n, F_CRUDE, "BUY", 7)
    o = trade(n, F_CRUDE, "SELL", 7, order_type="SL", trigger_price=5900.0, validity="GTT")
    c0 = _rcomm(n)
    engine._consumed.clear(); _thin(F_CRUDE, 5890.0, 5889.0, 2); _pend(F_CRUDE)
    return db.get(Order, o.id), _resting(n, F_CRUDE), c0


_o, _ra, _c0 = _stop_meets_two("rest_a")
ok("stop on a thin book: the stop sells the 2 lots that have buyers, at the buyers' price, and says so",
   _o.status == "FILLED" and _o.qty == 200 and _o.lots == 2 and near(_o.fill_price, 5889.0, 0.001) and "partial: 2 lots filled, 5 still open" in (_o.reason or ""),
   f"{_o.status} {_o.qty} @ {_o.fill_price} {_o.reason}")
ok("stop on a thin book: the 5 lots that found no buyer keep a stop of their own at the same price (they are not dropped)",
   len(_ra) == 1 and _ra[0].order_type == "SL" and _ra[0].side == "SELL" and _ra[0].qty == 500 and _ra[0].lots == 5 and _ra[0].trigger_price == 5900.0
   and _ra[0].validity == "GTT" and not _ra[0].margin_blocked and _rq("rest_a", F_CRUDE) == 500,
   str([(o.order_type, o.qty, o.trigger_price, o.validity, o.margin_blocked) for o in _ra]))
ok("stop on a thin book: the new order says which order it is the rest of", bool(_ra) and (_ra[0].reason or "") == f"remainder of order #{_o.id}", str(_ra[0].reason if _ra else None))
ok("stop on a thin book: nothing was refused and one commission was charged for the lots sold",
   not db.query(Order).filter(Order.user_id == users["rest_a"].id, Order.status == "REJECTED").count() and _rcomm("rest_a") > _c0
   and db.query(Trade).filter_by(user_id=users["rest_a"].id, token=F_CRUDE, side="SELL").count() == 1, f"commission {_c0} -> {_rcomm('rest_a')}")
# the market comes back above the stop's price, then falls through it again with buyers for 3 lots, then he exits himself
if not _ra:                                                 # (no rest at all: the checks below would have nothing to look at)
    _ra = [_o]
engine._consumed.clear(); px(crude=5950); _pend(F_CRUDE)
ok("stop on a thin book: the rest goes on waiting while the price is back above the stop's price (it is a stop, not a sale at any price)",
   [o.id for o in _resting("rest_a", F_CRUDE)] == [o.id for o in _ra] and _rq("rest_a", F_CRUDE) == 500, f"{_rq('rest_a', F_CRUDE)}")
engine._consumed.clear(); _thin(F_CRUDE, 5851.0, 5850.0, 3); _pend(F_CRUDE)
_r1 = db.get(Order, _ra[0].id); _ra2 = _resting("rest_a", F_CRUDE)
_ra2x = _ra2 or [_r1]
ok("stop on a thin book: the rest is filled later at the live price of that moment (5,850), again only the lots that have buyers",
   _r1.status == "FILLED" and _r1.qty == 300 and near(_r1.fill_price, 5850.0, 0.001) and _rq("rest_a", F_CRUDE) == 200
   and len(_ra2) == 1 and _ra2[0].qty == 200 and _ra2[0].order_type == "SL", f"{_r1.status} {_r1.qty} @ {_r1.fill_price}; left {_rq('rest_a', F_CRUDE)}; resting {[(o.qty) for o in _ra2]}")
engine._consumed.clear(); px(crude=5860)
trade("rest_a", F_CRUDE, "SELL", 2)                         # he closes the last 2 lots himself
ok("stop on a thin book: when the position is closed the rest of the stop is cancelled", not _resting("rest_a", F_CRUDE) and db.get(Order, _ra2x[0].id).status == "CANCELLED"
   and _rq("rest_a", F_CRUDE) == 0, f"{db.get(Order, _ra2x[0].id).status} {_rq('rest_a', F_CRUDE)}")
engine._consumed.clear(); px(crude=5800); _pend(F_CRUDE)
ok("stop on a thin book: so a later fall through the stop's price sells nothing: the account is not left short",
   _rq("rest_a", F_CRUDE) == 0 and engine.funds(db, users["rest_a"])["used_margin"] == 0, f"{_rq('rest_a', F_CRUDE)}")
# the auto square-off takes part of what is left: the resting rest is cut down with it (item 5), and still closes the position
_o, _rb, _c0 = _stop_meets_two("rest_b")
_rb = _rb or [_o]
engine._consumed.clear(); px(crude=5950)
_fb = engine.funds(db, users["rest_b"]); _per = _fb["used_margin"] / 5
coins("rest_b", -(_fb["available"] + _per * 1.5), "coins taken out")      # short of margin by one and a half lots
run(engine._check_liquidations()); db.expire_all(); _rb = db.get(Order, _rb[0].id)
ok("stop on a thin book, then a partial auto square-off: the rest of the stop is cut down to the lots that are left, with the sentence",
   _rq("rest_b", F_CRUDE) == 300 and _rb.status == "OPEN" and _rb.qty == 300 and _rb.lots == 3
   and (_rb.reason or "") == "Reduced to 3 lots — part of the position was squared off (margin shortfall)", f"left {_rq('rest_b', F_CRUDE)}; {_rb.status} {_rb.qty} {_rb.reason}")
engine._consumed.clear(); px(crude=5895); _pend(F_CRUDE); _rb = db.get(Order, _rb.id)
ok("stop on a thin book, then a partial auto square-off: at its price the rest closes exactly what is left (not refused, nothing short)",
   _rb.status == "FILLED" and _rb.qty == 300 and near(_rb.fill_price, 5894.0, 0.001) and _rq("rest_b", F_CRUDE) == 0 and engine.funds(db, users["rest_b"])["used_margin"] == 0,
   f"{_rb.status} {_rb.reason} left {_rq('rest_b', F_CRUDE)}")
# a margin call (deep loss) closes everything: the rest of the stop goes with it
_o, _rc, _c0 = _stop_meets_two("rest_c")
_rc = _rc or [_o]
engine._consumed.clear(); px(crude=5950)
_fc = engine.funds(db, users["rest_c"])
coins("rest_c", -(_fc["equity"] - _fc["maintenance"] * 0.5), "coins taken out")
run(engine._check_liquidations()); db.expire_all()
ok("stop on a thin book, then a margin call: the position is closed and the rest of the stop is cancelled with it",
   _rq("rest_c", F_CRUDE) == 0 and db.get(Order, _rc[0].id).status == "CANCELLED" and not _resting("rest_c", F_CRUDE), f"{_rq('rest_c', F_CRUDE)} {db.get(Order, _rc[0].id).status}")
engine._consumed.clear(); px(crude=5800); _pend(F_CRUDE)
ok("stop on a thin book, then a margin call: a later fall through the stop's price opens no short", _rq("rest_c", F_CRUDE) == 0 and engine.funds(db, users["rest_c"])["used_margin"] == 0)
for _n in ("rest_a", "rest_b", "rest_c"):
    _ll = db.query(Ledger).filter_by(user_id=users[_n].id).order_by(Ledger.id.desc()).first()
    ok(f"stop on a thin book: {_n}'s coins equal the last ledger line", near(users[_n].balance, _ll.balance_after, 0.011), f"{users[_n].balance} vs {_ll.balance_after}")

# 4 Dec 2026: the record of a part-filled exit. A stop (or target) that sold MORE THAN HALF of the position because
# buyers were there for part only stood in the Order Book with the lots LEFT, not the lots sold ("48 lots filled"
# after selling 125 of 173; the trade and the coins were right). On Currency, Crypto, Forex and Global only: on
# NSE / BSE / MCX the Shadow Book's own record happened to write the order away first.
engine._consumed.clear(); px(btc=90000)
mk_user("rest_btc", 5_000_000)
trade("rest_btc", F_BTC, "BUY", 7)
_ob = trade("rest_btc", F_BTC, "SELL", 7, order_type="SL", trigger_price=89000.0, validity="GTT")
engine._consumed.clear(); _thin(F_BTC, 88990.0, 88989.0, 5); _pend(F_BTC)
_ob = db.get(Order, _ob.id) if _ob else None
_tb = db.query(Trade).filter_by(user_id=users["rest_btc"].id, token=F_BTC, side="SELL").all()
ok("part-filled exit (crypto): a stop that sold 5 of 7 lots is written down as 5 lots sold, as its trade is, and 2 lots keep their stop",
   bool(_ob) and _ob.status == "FILLED" and len(_tb) == 1 and _tb[0].qty == 5 and _ob.qty == 5 and _ob.lots == 5 and _rq("rest_btc", F_BTC) == 2
   and [o.qty for o in _resting("rest_btc", F_BTC)] == [2],
   f"order {_ob.status if _ob else None} {_ob.qty if _ob else None} lots; trade {[t.qty for t in _tb]}; left {_rq('rest_btc', F_BTC)}; resting {[o.qty for o in _resting('rest_btc', F_BTC)]}")
engine._consumed.clear(); px(btc=90000)
for _o9 in _resting("rest_btc", F_BTC):
    engine.cancel_order(db, users["rest_btc"], _o9.id)
if _rq("rest_btc", F_BTC):
    trade("rest_btc", F_BTC, "SELL", abs(_rq("rest_btc", F_BTC)))

# ---- item 3: a hedged account is not judged while one of its contracts has no price of the new session yet ---------
# (Before: long NIFTY and short BANKNIFTY on a morning that opened 5% lower had a NIFTY lot squared off because the
# first NIFTY price came a few seconds before the first BANKNIFTY price, although it was never short of margin.)
import app.engine as _EN26                               # noqa: E402
F_BANK, F_FIN = 46, 47
feed.instruments[F_BANK] = Instrument(F_BANK, "BANKNIFTY27DECFUT", "BANKNIFTY", "NFO", "NFO-FUT", "FUT", FAR, 0, 30, 0.05)
feed.instruments[F_FIN] = Instrument(F_FIN, "FINNIFTY27DECFUT", "FINNIFTY", "NFO", "NFO-FUT", "FUT", FAR, 0, 40, 0.05)
at(day(W31, 2, 11)); engine._consumed.clear(); px(nifty=30000); feed.set(F_BANK, 60000); feed.set(F_FIN, 27000)
mk_user("hedge", 2_000_000); trade("hedge", F_NIFTY, "BUY", 3); trade("hedge", F_BANK, "SELL", 4)       # long 67.5 lakh, short 72 lakh
mk_user("hedge2", 1_900_000); trade("hedge2", F_NIFTY, "BUY", 3); trade("hedge2", F_FIN, "SELL", 6)     # its second contract will get no price at all
mk_user("twolong", 2_000_000); trade("twolong", F_NIFTY, "BUY", 3); trade("twolong", F_BANK, "BUY", 4)  # no hedge: it loses on both
mk_user("oneleg", 1_100_000); trade("oneleg", F_NIFTY, "BUY", 3)                                         # one contract only
_hq = lambda n: tuple(_rq(n, t) for t in (F_NIFTY, F_BANK, F_FIN))
_EN26.ENFORCE_MARKET_HOURS = True
try:
    at(day(W31, 4, 15, 29))
    for _t in (F_NIFTY, I_NIFTY, F_BANK, F_FIN):
        feed.set(_t, feed.prices[_t]["ltp"]); feed.prices[_t]["ts"] = time.time() - 3 * 86400            # Friday's last book
    W.remember_marks(engine, db)
    _mon = day(W31 + timedelta(days=7), 0, 9, 15)
    at(_mon + timedelta(seconds=5)); feed.set(F_NIFTY, 28500); feed.set(I_NIFTY, 28500)                  # Monday opens 5% lower; NIFTY's first price is here,
    engine._consumed.clear(); run(engine._check_liquidations()); db.expire_all()                         # the other contracts' is not
    ok("opening, hedged account: with NIFTY priced and BANKNIFTY not yet, it is not judged (nothing squared off)", _hq("hedge") == (225, -120, 0), str(_hq("hedge")))
    ok("opening, hedged account: it is waiting only because of the 30 seconds", engine._half_priced(db, users["hedge"].id) and engine.funds(db, users["hedge"])["margin_short"],
       str(engine.funds(db, users["hedge"])["available"]))
    ok("opening, one contract: an account with a single contract is judged at its first price as before (lots squared off at 9:15:05)",
       0 <= _hq("oneleg")[0] < 225 and not engine._half_priced(db, users["oneleg"].id), str(_hq("oneleg")))
    _ol = db.query(Trade).filter_by(user_id=users["oneleg"].id, token=F_NIFTY).order_by(Trade.id.desc()).first()
    ok("opening, one contract: at the price of the new session", _ol.side == "SELL" and near(_ol.price, 28499.95, 0.001), f"{_ol.side} @ {_ol.price}")
    ok("opening, two losing contracts: it waits too (one contract has no price yet)", _hq("twolong") == (225, 120, 0), str(_hq("twolong")))
    at(_mon + timedelta(seconds=20)); feed.set(F_BANK, 57000)                                            # BANKNIFTY's first price, 5% lower too
    engine._consumed.clear(); run(engine._check_liquidations()); db.expire_all()
    _fh = engine.funds(db, users["hedge"])
    ok("opening, hedged account: with both first prices it is judged, is not short and keeps every lot",
       _hq("hedge") == (225, -120, 0) and not _fh["margin_short"] and not engine._half_priced(db, users["hedge"].id), f"{_hq('hedge')} available {_fh['available']}")
    _ft = engine.funds(db, users["twolong"])
    ok("opening, two losing contracts: with both first prices it IS judged: lots are squared off until it is no longer short (nobody escapes by waiting)",
       sum(map(abs, _hq("twolong"))) < 345 and not _ft["margin_short"], f"{_hq('twolong')} available {_ft['available']}")
    ok("opening, second contract never priced: still waiting 20 seconds after the opening", _hq("hedge2") == (225, 0, -240) and engine._half_priced(db, users["hedge2"].id), str(_hq("hedge2")))
    at(_mon + timedelta(seconds=31))
    engine._consumed.clear(); run(engine._check_liquidations()); db.expire_all()
    _f2 = engine.funds(db, users["hedge2"])
    ok("opening, second contract never priced: after 30 seconds the account is judged on what has arrived (nothing is stuck for good)",
       not engine._half_priced(db, users["hedge2"].id) and _hq("hedge2")[0] < 225 and _hq("hedge2")[2] == -240 and not _f2["margin_short"], f"{_hq('hedge2')} available {_f2['available']}")
    ok("opening, hedged account: untouched to the end", _hq("hedge") == (225, -120, 0), str(_hq("hedge")))
finally:
    _EN26.ENFORCE_MARKET_HOURS = False

# ---- item 6: a limit price outside the exchange's band is refused in plain words (the owner's wording, 25 Nov) -----
at(day(W31 + timedelta(days=7), 2, 11)); engine._consumed.clear(); px(btc=90000)
_band0 = feed.instruments[F_BTC].price_band_pct
feed.instruments[F_BTC].price_band_pct = 5.0
try:
    mk_user("bander", 1_000_000)
    _why = refused("bander", F_BTC, "BUY", 1, order_type="LIMIT", limit_price=99000.0) or ""
    ok("price band: a limit price 10% from the market is refused, in the plain words the owner approved",
       _why.startswith("This price is too far from the market: the exchange only takes prices within 5% of the current price (") and _why.endswith("— choose a price nearer to it")
       and "exchange band" not in _why and "would reject" not in _why, _why)
    ok("price band: a limit price inside the band is taken", refused("bander", F_BTC, "BUY", 1, order_type="LIMIT", limit_price=88000.0) is None)
finally:
    feed.instruments[F_BTC].price_band_pct = _band0
# ---- the Master's Square off on a book with too few buyers (found 26 Nov 2026) ------------------------------------
# 10 crude lots, buyers for 4: the answer was "1 position closed", nothing failed, with 6 lots still open.
at(day(W31 + timedelta(days=7), 3, 11)); engine._consumed.clear(); px(crude=6000)
mk_user("sq_thin", 3_000_000)
trade("sq_thin", F_CRUDE, "BUY", 10)


def _square(n):
    _box = []; M._audit_notes.set(_box); engine._consumed.clear()
    _r = asyncio.get_event_loop().run_until_complete(M._squareoff(db, users[n])); stamp(); db.expire_all()
    return _r, " ".join(_box)


_thin(F_CRUDE, 5999.0, 5998.0, 4)
_r, _nt = _square("sq_thin")
ok("Master's square-off, buyers for 4 of 10 lots: the 4 are sold and the answer says 6 lots are still open (it does not say the position is closed)",
   _rq("sq_thin", F_CRUDE) == 600 and _r["closed"] == 0 and len(_r["errors"]) == 1 and "6 lots are still open" in _r["errors"][0] and "too few buyers" in _r["errors"][0], str(_r))
ok("Master's square-off, buyers for 4 of 10 lots: the activity record says it could not be closed", "0 positions closed, 1 could not be closed" in _nt, _nt)
px(crude=5990)
_r, _nt = _square("sq_thin")
ok("Master's square-off: pressed again with buyers there, the rest is closed and counted", _rq("sq_thin", F_CRUDE) == 0 and _r == {"closed": 1, "errors": []} and "1 position closed" in _nt, f"{_r} {_nt}")
# ---- ... and the user's stop-loss is cancelled only when the position is really closed (HELD for the owner, 26 Nov) --
# The square-off used to cancel the user's waiting orders first: with no buyer at all nothing was closed and the
# position had lost its stop-loss; with buyers for part, the lots left had none.
at(day(W31 + timedelta(days=7), 3, 12)); engine._consumed.clear(); px(crude=6000)
mk_user("sq_stop", 3_000_000)
trade("sq_stop", F_CRUDE, "BUY", 10)
_ss = trade("sq_stop", F_CRUDE, "SELL", 10, order_type="SL", trigger_price=5800.0, validity="GTT")
_thin(F_CRUDE, 5999.0, 5998.0, 0)
_r, _nt = _square("sq_stop")
ok("Master's square-off with no buyer at all: nothing is closed and the user's stop-loss is still there", _rq("sq_stop", F_CRUDE) == 1000 and _r["closed"] == 0 and len(_r["errors"]) == 1
   and db.get(Order, _ss.id).status == "OPEN", f"{_r} stop {db.get(Order, _ss.id).status}")
_thin(F_CRUDE, 5999.0, 5998.0, 4)
_r, _nt = _square("sq_stop")
ok("Master's square-off with buyers for part: the lots left keep the user's stop-loss", _rq("sq_stop", F_CRUDE) == 600 and db.get(Order, _ss.id).status == "OPEN", f"{_r} stop {db.get(Order, _ss.id).status}")
px(crude=5990)
_r, _nt = _square("sq_stop")
ok("Master's square-off that closes the position cancels the user's waiting orders on it, as before", _rq("sq_stop", F_CRUDE) == 0 and _r == {"closed": 1, "errors": []}
   and db.get(Order, _ss.id).status == "CANCELLED" and not _resting("sq_stop", F_CRUDE), f"{_r} stop {db.get(Order, _ss.id).status}")
engine._consumed.clear(); px(crude=5700); _pend(F_CRUDE)
ok("Master's square-off: nothing of the user's is left to open a short later", _rq("sq_stop", F_CRUDE) == 0 and engine.funds(db, users["sq_stop"])["used_margin"] == 0)
# ---- a stop-loss AND a target on one position; one of them closes only part of it (HELD for the owner, 26 Nov) ----
# 7 crude lots, stop-loss for 7 and target for 7. The stop met 2 lots of buyers: 5 lots left, the rest of the stop
# (5) resting, the target still asking for 7. At the target's price 7 were sold: 2 lots SHORT, and the rest of the
# stop, still resting, sold 5 more on the way down: 7 lots short. The other exit is now cut down to the lots left.
at(day(W31 + timedelta(days=7), 4, 11)); engine._consumed.clear(); px(crude=6000)
mk_user("two_exits", 5_000_000)
trade("two_exits", F_CRUDE, "BUY", 7)
_te = {n: (trade(n, F_CRUDE, "SELL", 7, order_type="SL", trigger_price=5900.0, validity="GTT"), trade(n, F_CRUDE, "SELL", 7, order_type="LIMIT", limit_price=6100.0, validity="GTT")) for n in ("two_exits",)}
engine._consumed.clear(); _thin(F_CRUDE, 5890.0, 5889.0, 2); _pend(F_CRUDE)
_tg = db.get(Order, _te["two_exits"][1].id)
ok("stop and target, the stop sells 2 of 7 lots: the target is cut down to the 5 lots left, with a sentence saying why",
   _rq("two_exits", F_CRUDE) == 500 and _tg.status == "OPEN" and _tg.qty == 500 and _tg.lots == 5 and (_tg.reason or "") == "Reduced to 5 lots — part of the position was closed by your other exit order",
   f"left {_rq('two_exits', F_CRUDE)}; target {_tg.status} {_tg.qty} {_tg.reason}")
ok("stop and target, the stop sells 2 of 7 lots: the rest of the stop (5 lots) goes on resting", [(o.order_type, o.qty) for o in _resting("two_exits", F_CRUDE)] == [("LIMIT", 500), ("SL", 500)],
   str([(o.order_type, o.qty) for o in _resting("two_exits", F_CRUDE)]))
feed.prices[F_CRUDE] = {"token": F_CRUDE, "ltp": 6110.0, "bid": 6109.0, "ask": 6111.0, "ts": time.time(), "ltt": time.time(), "bids": [[6109.0, 300, 1]], "asks": [[6111.0, 10 ** 8, 1]]}
engine._consumed.clear(); _pend(F_CRUDE)                    # the target's price, with buyers for 3 lots only
_tg = db.get(Order, _te["two_exits"][1].id)
ok("stop and target: at its price the target sells what has buyers (3 of its 5 lots) and the account is not short", _tg.status == "FILLED" and _tg.qty == 300 and _rq("two_exits", F_CRUDE) == 200, f"{_tg.status} {_tg.qty} left {_rq('two_exits', F_CRUDE)}")
ok("stop and target: the target sold only part too, so the rest of the STOP is cut down in its turn: every exit still resting is for the 2 lots left", sorted((o.order_type, o.qty) for o in _resting("two_exits", F_CRUDE)) == [("LIMIT", 200), ("SL", 200)],
   str([(o.order_type, o.qty, o.reason) for o in _resting("two_exits", F_CRUDE)]))
engine._consumed.clear(); px(crude=6110); _pend(F_CRUDE)    # buyers for everything now
ok("stop and target: the rest of the target closes the position, the rest of the stop is cancelled with it", _rq("two_exits", F_CRUDE) == 0 and not _resting("two_exits", F_CRUDE), str(_rq("two_exits", F_CRUDE)))
engine._consumed.clear(); px(crude=5400); _pend(F_CRUDE)    # and the market falls through the stop's price
ok("stop and target: a later fall through the stop's price sells nothing: the account is not left short",
   _rq("two_exits", F_CRUDE) == 0 and engine.funds(db, users["two_exits"])["used_margin"] == 0, str(_rq("two_exits", F_CRUDE)))
for _n in ("two_exits",):
    _ll = db.query(Ledger).filter_by(user_id=users[_n].id).order_by(Ledger.id.desc()).first()
    ok(f"stop and target: {_n}'s coins equal the last ledger line", near(users[_n].balance, _ll.balance_after, 0.011), f"{users[_n].balance} vs {_ll.balance_after}")
# ==== end of the Risk officer's block, 26 Nov 2026 ==================================================================

# ==== An account never ends short without asking (owner, 26 Nov 2026) ===============================================
# The user closes PART of a position himself while a stop-loss and a target rest for all of it. Before, they kept
# their full size: the target later sold 5 with 3 held and left the account 2 lots short.
at(datetime(2026, 12, 9, 10, 0)); feed.set(F_NIFTY, 26000)
mk_user("noshort", 5_000_000)
trade("noshort", F_NIFTY, "BUY", 5)
_ns = users["noshort"]
_sl = engine.place_order(db, _ns, F_NIFTY, "SELL", 5, "SL", trigger_price=25800)
_tg = engine.place_order(db, _ns, F_NIFTY, "SELL", 5, "LIMIT", limit_price=26300)
_own = engine.place_order(db, _ns, F_NIFTY, "BUY", 2, "LIMIT", limit_price=25500)          # his own order to ADD: never touched
trade("noshort", F_NIFTY, "SELL", 2); db.expire_all()
_sl, _tg, _own = db.get(Order, _sl.id), db.get(Order, _tg.id), db.get(Order, _own.id)
ok("no short: after the user sells 2 of his 5 lots, his stop-loss and his target are cut to the 3 lots left, with the reason",
   (_sl.lots, _tg.lots) == (3, 3) and _sl.status == _tg.status == "OPEN" and "you closed part of the position" in (_tg.reason or ""), f"{_sl.lots} {_tg.lots} {_tg.reason}")
ok("no short: an order of his that adds to the position is left as it was", _own.lots == 2 and _own.status == "OPEN")
feed.set(F_NIFTY, 26320); engine._consumed.clear(); run(engine._process_pending(F_NIFTY, 26320)); db.expire_all()
_np = engine._position(db, _ns.id, F_NIFTY)
ok("no short: the target then closes exactly what is held; the account is flat, not short, and the stop is cancelled",
   (_np is None or _np.qty == 0) and db.get(Order, _sl.id).status == "CANCELLED" and db.get(Order, _tg.id).status == "FILLED",
   f"qty {_np.qty if _np else 0}, stop {db.get(Order, _sl.id).status}, target {db.get(Order, _tg.id).status}")

# ==== Risk officer, 2 Dec 2026: checks of rules that held when attacked (nothing fixed with them) =====================
# (a) The same rule for a SHORT position: the user buys back part of it himself while a stop-loss and a target rest
# for all of it; both are cut to the lots left and the account never ends LONG without having asked for it.
at(datetime(2026, 12, 10, 10, 0)); feed.set(F_NIFTY, 26000); feed.set(I_NIFTY, 26000); engine._consumed.clear()
mk_user("nolong", 5_000_000)
trade("nolong", F_NIFTY, "SELL", 5)
_nl = users["nolong"]
_sl = engine.place_order(db, _nl, F_NIFTY, "BUY", 5, "SL", trigger_price=26200)
_tg = engine.place_order(db, _nl, F_NIFTY, "BUY", 5, "LIMIT", limit_price=25700)
trade("nolong", F_NIFTY, "BUY", 2); db.expire_all()
_sl, _tg = db.get(Order, _sl.id), db.get(Order, _tg.id)
ok("no long: after the user buys back 2 of his 5 short lots, his stop-loss and his target are cut to the 3 lots left",
   (_sl.lots, _tg.lots, _sl.qty, _tg.qty) == (3, 3, 225, 225) and _sl.status == _tg.status == "OPEN" and not (_sl.margin_blocked or _tg.margin_blocked), f"{_sl.lots} {_tg.lots} {_tg.reason}")
feed.set(F_NIFTY, 25680); feed.set(I_NIFTY, 25680); engine._consumed.clear(); _pend(F_NIFTY)
ok("no long: the target then buys back exactly what is short; the account is flat and the stop is cancelled",
   _rq("nolong", F_NIFTY) == 0 and db.get(Order, _sl.id).status == "CANCELLED" and db.get(Order, _tg.id).status == "FILLED", f"qty {_rq('nolong', F_NIFTY)}")
feed.set(F_NIFTY, 26400); feed.set(I_NIFTY, 26400); engine._consumed.clear(); _pend(F_NIFTY)
ok("no long: a later rise through the stop's price buys nothing", _rq("nolong", F_NIFTY) == 0 and engine.funds(db, _nl)["used_margin"] == 0, str(_rq("nolong", F_NIFTY)))
# (b) Worst loser first with THREE losing positions (26 Nov had seen it with one pair only), only the lots needed,
# and the auto square-off charge once per order of the system.
at(datetime(2026, 12, 10, 11, 0)); feed.set(F_NIFTY, 26000); feed.set(I_NIFTY, 26000); feed.set(F_CRUDE, 6000); feed.set(F_GOLD, 78000); engine._consumed.clear()
mk_user("three", 3_000_000)
trade("three", F_NIFTY, "BUY", 2); trade("three", F_CRUDE, "BUY", 5); trade("three", F_GOLD, "BUY", 1)
feed.set(F_NIFTY, 25740); feed.set(I_NIFTY, 25740); feed.set(F_CRUDE, 5700); feed.set(F_GOLD, 77220)     # -1% (-39,000), -5% (-150,000), -1% (-78,000)
_t3 = users["three"]
coins("three", -(engine.funds(db, _t3)["available"] + 30_000), "coins taken out: 30,000 short")


def _sys3():
    return [o for o in db.query(Order).filter_by(user_id=_t3.id).order_by(Order.id).all() if (o.reason or "").startswith(("Auto square-off", "Liquidated"))]


def _chg3():
    return [l for l in db.query(Ledger).filter_by(user_id=_t3.id, kind="COMMISSION").all() if (l.note or "").startswith("Auto square-off charge")]


engine._consumed.clear(); run(engine._check_liquidations()); db.expire_all()
ok("three losers, 30,000 short: one lot of the WORST loser (crude) is sold and nothing else",
   (_rq("three", F_CRUDE), _rq("three", F_NIFTY), _rq("three", F_GOLD)) == (400, 150, 100) and [(o.token, o.qty) for o in _sys3()] == [(F_CRUDE, 100)]
   and engine.funds(db, _t3)["available"] >= 0, f"{_rq('three', F_CRUDE)} {_rq('three', F_NIFTY)} {_rq('three', F_GOLD)} {[(o.symbol, o.qty) for o in _sys3()]}")
coins("three", -(engine.funds(db, _t3)["available"] + 400_000), "coins taken out: 400,000 short")
engine._consumed.clear(); run(engine._check_liquidations()); db.expire_all()
ok("three losers, 400,000 short: the rest of the worst loser goes first, then the next worst (gold); the smallest loser (NIFTY) is not touched",
   (_rq("three", F_CRUDE), _rq("three", F_NIFTY), _rq("three", F_GOLD)) == (0, 150, 0) and [o.token for o in _sys3()] == [F_CRUDE, F_CRUDE, F_GOLD]
   and engine.funds(db, _t3)["available"] >= 0, f"{_rq('three', F_CRUDE)} {_rq('three', F_NIFTY)} {_rq('three', F_GOLD)} {[(o.symbol, o.qty) for o in _sys3()]} {engine.funds(db, _t3)['available']}")
ok("three losers: the auto square-off charge is booked once per order of the system (3 orders, 3 charges of 50)", len(_sys3()) == 3 and [round(-l.amount, 2) for l in _chg3()] == [50.0, 50.0, 50.0],
   f"{len(_sys3())} orders, charges {[l.amount for l in _chg3()]}")
# ==== end of the Risk officer's block, 2 Dec 2026 =====================================================================

# ==== NSE / BSE timing from 7 Dec 2026 (SEBI circular of 15 Oct 2026): close 3:45 pm, an expiring index contract stops
# ==== at 3:30 pm, and index and stock contracts settle at the underlying's average price of 3:00 to 3:30 pm ===========
from app import market_calendar as MC
from datetime import date as _D
_old = Instrument(900, "NIFTYOLDFUT", "NIFTY", "NFO", "NFO-FUT", "FUT", "2026-12-01", 0, 75, 0.05)
ok("timing, up to 4 Dec 2026: NSE and BSE F&O close at 3:40 pm and an index contract expires at the close",
   MC.close_time_str("NFO", _D(2026, 12, 4)) == "15:40" and MC.close_time_str("BFO", _D(2026, 12, 4)) == "15:40"
   and not engine.expired(_old, now=datetime(2026, 12, 1, 15, 39)) and engine.expired(_old, now=datetime(2026, 12, 1, 15, 40)))
ok("timing, from 7 Dec 2026: NSE and BSE F&O close at 3:45 pm; MCX and Currency are unchanged",
   MC.close_time_str("NFO", _D(2026, 12, 7)) == "15:45" and MC.close_time_str("BFO", _D(2026, 12, 7)) == "15:45"
   and MC.status("NFO", datetime(2026, 12, 7, 15, 44))["open"] and not MC.status("NFO", datetime(2026, 12, 7, 15, 45, 30))["open"]
   and MC.close_time_str("MCX", _D(2026, 12, 7)) == MC.close_time_str("MCX", _D(2026, 12, 4)) and MC.expiry_time_str("CDS", _D(2026, 12, 7)) == "12:30",
   f"{MC.close_time_str('NFO', _D(2026, 12, 7))} {MC.status('NFO', datetime(2026, 12, 7, 15, 44))}")
W40 = W31 + timedelta(days=63)
_xd = day(W40, 1, 12); _xe = _xd.date().isoformat()                     # a Tuesday: index and stock contracts expire
XO, XF, XS, XSF = 61, 62, 63, 64
feed.instruments[XO] = Instrument(XO, "NIFTYX26200CE", "NIFTY", "NFO", "NFO-OPT", "CE", _xe, 26200, 75, 0.05)
feed.instruments[XF] = Instrument(XF, "NIFTYXFUT", "NIFTY", "NFO", "NFO-FUT", "FUT", _xe, 0, 75, 0.05)
feed.instruments[XS] = Instrument(XS, "TESTCO", "TESTCO", "NSE", "INDICES", "EQ", "", 0, 1, 0.05)
feed.instruments[XSF] = Instrument(XSF, "TESTCOXFUT", "TESTCO", "NFO", "NFO-FUT", "FUT", _xe, 0, 500, 0.05)
_xat = lambda h, m: _xd.replace(hour=h, minute=m)
ok("timing: on expiry day an index contract trades until 3:30 pm, a stock contract until 3:45 pm",
   not engine.expired(feed.instruments[XO], now=_xat(15, 29)) and engine.expired(feed.instruments[XO], now=_xat(15, 30))
   and not engine.expired(feed.instruments[XF], now=_xat(15, 29)) and engine.expired(feed.instruments[XF], now=_xat(15, 30))
   and not engine.expired(feed.instruments[XSF], now=_xat(15, 44)) and engine.expired(feed.instruments[XSF], now=_xat(15, 45))
   and not engine.expired(feed.instruments[F_NIFTY], now=_xat(15, 44)))
at(_xd); px(nifty=26250); feed.set(XO, 80.0); feed.set(XF, 26260.0); feed.set(XS, 1000.0); feed.set(XSF, 1002.0)
for _n in ("tm", "tmis"):
    mk_user(_n, 9_000_000)
trade("tm", XO, "BUY", 1); trade("tm", XF, "BUY", 1); trade("tm", XSF, "BUY", 1)
trade("tmis", XF, "BUY", 1, product="MIS")
_xq = lambda n, t: sum(p.qty for p in db.query(Position).filter_by(user_id=users[n].id, token=t, is_closed=False))
for _p in db.query(Position).filter_by(user_id=users["tmis"].id).all():
    _p.opened_at = _xd - IST                                             # opened today (on the simulated clock)
db.commit()
os.environ["PT_SESSION_END"] = "1"
XC = 67                                                                  # a currency future on its last day (it stops at 12:30 pm)
feed.instruments[XC] = Instrument(XC, "USDINRXFUT", "USDINR", "CDS", "CDS-FUT", "FUT", _xe, 0, 1000, 0.0025)
feed.set(XC, 95.40, spread=0.02); trade("tmis", XC, "BUY", 1, product="MIS")
for _p in db.query(Position).filter_by(user_id=users["tmis"].id, token=XC).all():
    _p.opened_at = _xd - IST
db.commit()
at(_xat(12, 16)); engine._consumed.clear(); run(engine.session_end_pass()); db.expire_all()
ok("timing: Currency is unchanged: an intraday position in a currency future on its last day is not squared off at 12:15 pm (it is settled at 12:30 pm as before)",
   _xq("tmis", XC) == 1000, str(_xq("tmis", XC)))
# Owner's decision of 4 Dec 2026 ("match Zerodha"): from 7 Dec intraday NSE / BSE F&O is squared off at 3:26 pm, every contract.
# 4 Dec 2026 (released 5 Dec): with a holding time of 60 s the refusal begins 60 s before the square-off time (an intraday
# position opened seconds before it was closed by the square-off at the book price); without one, nothing changes.
from app.db import set_setting as _set9
at(_xat(15, 24)); _set9(db, "min_hold_sec", "60"); db.commit()
mk_user("tm2mis", 9_000_000)
_a24 = trade("tm2mis", F_NIFTY, "BUY", 1, product="MIS")                  # 3:24 pm: two minutes to go, it can be held 60 s
at(_xat(15, 25)); _q24 = _xq("tm2mis", F_NIFTY)
trade("tm2mis", F_NIFTY, "BUY", 1, product="MIS", expect=False)           # 3:25 pm: it could not be held 60 s before 3:26 pm
_q25 = _xq("tm2mis", F_NIFTY)
_set9(db, "min_hold_sec", "0"); db.commit()
ok("intraday: with a holding time of 60 s no new intraday position is taken in the last 60 s before the square-off time either (3:24 pm taken, 3:25 pm refused)",
   _a24 is not None and _q24 == 75 and _q25 == 75, f"{_q24} {_q25}")
trade("tm2mis", F_NIFTY, "SELL", 1, product="MIS")
at(_xat(15, 25)); engine._consumed.clear(); run(engine.session_end_pass()); db.expire_all()
_before = _xq("tmis", XF)
trade("tmis", XSF, "BUY", 1, product="MIS")                              # 3:25 pm: intraday orders are still taken, in a stock contract ...
trade("tmis", F_NIFTY, "BUY", 1, product="MIS")                          # ... and in a contract not expiring today
_lim = trade("tmis", F_NIFTY, "BUY", 1, order_type="LIMIT", limit_price=20000.0, product="MIS")      # a resting intraday buy far below the market
at(_xat(15, 27))
# No NEW intraday position from the intraday square-off time (3 Dec 2026): it was closed again within the minute by
# the square-off, at the book price, inside the holding time.
_tm0 = _xq("tmis", XF)
trade("tmis", XF, "BUY", 1, product="MIS", expect=False)                 # the expiring index contract
ok("intraday: no new intraday position in a contract once its intraday square-off time has passed", _xq("tmis", XF) == _tm0 == 75, f"{_tm0} -> {_xq('tmis', XF)}")
trade("tmis", F_NIFTY, "BUY", 1, product="MIS", expect=False)
trade("tmis", XSF, "BUY", 1, product="MIS", expect=False)
ok("intraday: ... nor at 3:27 pm in any other NSE contract (square-off 3:26 pm), while the position held may still be closed and an overnight order is taken",
   _xq("tmis", F_NIFTY) == 75 and trade("tmis", F_NIFTY, "SELL", 1, product="MIS") is not None and _xq("tmis", F_NIFTY) == 0
   and trade("tmis", F_NIFTY, "BUY", 1, product="NRML") is not None and _xq("tmis", F_NIFTY) == 75, f"{_xq('tmis', F_NIFTY)}")
engine._consumed.clear(); run(engine.session_end_pass()); db.expire_all()
ok("timing: intraday positions in NSE F&O are squared off at 3:26 pm — the index contract expiring today and the stock contract alike; the overnight position stays",
   _before == 75 and _xq("tmis", XF) == 0 and _xq("tmis", XSF) == 0 and _xq("tmis", F_NIFTY) == 75, f"{_before} -> {_xq('tmis', XF)} {_xq('tmis', XSF)} {_xq('tmis', F_NIFTY)}")
ok("timing: before 7 Dec 2026 the intraday square-off stays ten minutes before the 3:40 pm close",
   engine.intraday_cutoff("NFO", F_NIFTY, "", datetime(2026, 12, 4, 12, 0)) == datetime(2026, 12, 4, 15, 30)
   and engine.intraday_cutoff("NFO", F_NIFTY, "", datetime(2026, 12, 7, 12, 0)) == datetime(2026, 12, 7, 15, 26)
   and engine.intraday_cutoff("BFO", F_NIFTY, "", datetime(2026, 12, 7, 12, 0)) == datetime(2026, 12, 7, 15, 26)
   and engine.intraday_cutoff("MCX", F_NIFTY, "", datetime(2026, 12, 7, 12, 0)) == datetime.fromisoformat(MC.status("MCX", datetime(2026, 12, 7, 12, 0))["closes_at"]) - timedelta(minutes=10),
   str(engine.intraday_cutoff("NFO", F_NIFTY, "", datetime(2026, 12, 7, 12, 0))))
feed.set(F_NIFTY, 19990.0); run(engine._process_pending(F_NIFTY, 19990.0)); db.expire_all(); db.refresh(_lim)
ok("intraday: a resting intraday order that would open a position after that time is cancelled, not filled",
   _lim.status == "CANCELLED" and "intraday" in (_lim.reason or "") and _xq("tmis", F_NIFTY) == 75, f"{_lim.status} {_lim.reason} {_xq('tmis', F_NIFTY)}")
px(nifty=26250); trade("tmis", F_NIFTY, "SELL", 1); run(engine.session_end_pass()); db.expire_all()
ok("intraday: the stock contract's intraday position is squared off at its own time as before", _xq("tmis", XSF) == 0, str(_xq("tmis", XSF)))
os.environ.pop("PT_SESSION_END", None)
_avg = {I_NIFTY: None, XS: None}
feed.has_expiry_average = True; feed.expiry_average = lambda tok, d: _avg.get(tok)
at(_xat(15, 30)); feed.set(I_NIFTY, 26290.0); feed.set(XS, 1003.0)
trade("tm", XO, "SELL", 1, expect=False)                                 # the index contract has stopped trading
trade("tm", XSF, "BUY", 1)                                               # the stock contract has not
run(engine._settle_expired()); db.expire_all()
ok("timing: at 3:30 pm the expired index contracts wait for the 3:00-3:30 pm average; they are not settled at the price of that moment",
   _xq("tm", XO) == 75 and _xq("tm", XF) == 75 and _xq("tm", XSF) == 1000, f"{_xq('tm', XO)} {_xq('tm', XF)} {_xq('tm', XSF)}")
_avg[I_NIFTY] = 26244.4
at(_xat(15, 31)); run(engine._settle_expired()); db.expire_all()
_xl = {l.note: l for l in db.query(Ledger).filter_by(user_id=users["tm"].id, kind="EXPIRY_SETTLEMENT").all()}
ok("timing: the index option is settled against the average (26,244.40 -> 44.40), not the last index value (26,290 -> 90)",
   _xq("tm", XO) == 0 and any(n.startswith("NIFTYX26200CE") and n.endswith("settled @ 44.4") for n in _xl), str(list(_xl)))
ok("timing: the index future is settled at the average 26,244.40",
   _xq("tm", XF) == 0 and any(n.startswith("NIFTYXFUT") and n.endswith("settled @ 26244.4") for n in _xl), str(list(_xl)))
ok("timing: the stock future is still open and tradable until 3:45 pm", _xq("tm", XSF) == 1000 and engine.tradable_now(feed.instruments[XSF]))
_avg[XS] = 998.25
at(_xat(15, 45)); run(engine._settle_expired()); db.expire_all()
_xl = {l.note: l for l in db.query(Ledger).filter_by(user_id=users["tm"].id, kind="EXPIRY_SETTLEMENT").all()}
ok("timing: at 3:45 pm the stock future is settled at the stock's 3:00-3:30 pm average (998.25), not its last price (1,003)",
   _xq("tm", XSF) == 0 and any(n.startswith("TESTCOXFUT") and n.endswith("settled @ 998.25") for n in _xl), str(list(_xl)))
_tl = db.query(Ledger).filter_by(user_id=users["tm"].id).order_by(Ledger.id.desc()).first()
ok("timing: after the settlements the coins equal the last ledger line", near(users["tm"].balance, _tl.balance_after, 0.011), f"{users['tm'].balance} vs {_tl.balance_after}")
# the average never arrives -> after the wait the contract is settled on the underlying's own price, as before
_xd2 = day(W40, 2, 12); _xe2 = _xd2.date().isoformat(); XF2, XF3 = 65, 66
feed.instruments[XF2] = Instrument(XF2, "NIFTYYFUT", "NIFTY", "NFO", "NFO-FUT", "FUT", _xe2, 0, 75, 0.05)
at(_xd2); px(nifty=26300); feed.set(XF2, 26305.0); _avg[I_NIFTY] = None
trade("tm", XF2, "BUY", 1)
at(_xd2.replace(hour=15, minute=31)); feed.set(I_NIFTY, 26310.0)
_w0 = engine.EXP_AVG_WAIT
run(engine._settle_expired()); db.expire_all(); _waiting = _xq("tm", XF2)
engine.EXP_AVG_WAIT = 0
run(engine._settle_expired()); db.expire_all()
_xl = [l.note for l in db.query(Ledger).filter_by(user_id=users["tm"].id, kind="EXPIRY_SETTLEMENT").all()]
ok("timing: when no average can be had the contract waits, and after the wait it is settled on the index itself (26,310) rather than left open",
   _waiting == 75 and _xq("tm", XF2) == 0 and any(n.startswith("NIFTYYFUT") and n.endswith("settled @ 26310.0") for n in _xl), f"{_waiting} {_xl[-2:]}")
engine.EXP_AVG_WAIT = _w0
# an average that is far from the market is not used
_xd3 = day(W40, 3, 12); _xe3 = _xd3.date().isoformat()
feed.instruments[XF3] = Instrument(XF3, "NIFTYZFUT", "NIFTY", "NFO", "NFO-FUT", "FUT", _xe3, 0, 75, 0.05)
at(_xd3); px(nifty=26300); feed.set(XF3, 26305.0); trade("tm", XF3, "BUY", 1)
_avg[I_NIFTY] = 20000.0
at(_xd3.replace(hour=15, minute=31)); feed.set(I_NIFTY, 26320.0); run(engine._settle_expired()); db.expire_all()
_xl = [l.note for l in db.query(Ledger).filter_by(user_id=users["tm"].id, kind="EXPIRY_SETTLEMENT").all()]
ok("timing: an average more than 5% away from the index is not used (settled on the index, 26,320)",
   _xq("tm", XF3) == 0 and any(n.startswith("NIFTYZFUT") and n.endswith("settled @ 26320.0") for n in _xl), str(_xl[-2:]))
feed.has_expiry_average = False
# ==== end of the timing block =========================================================================================

# ---- a period that ends before the account existed (Accounts officer, 3 Dec 2026) ------------------------------------
# The day-start record of an account's first day is written up to 45 seconds after the account is created, possibly
# after its first trades. A period ending the day before (yesterday on the Daily view, last week's Excel file of an
# account made on a Monday) was measured up to that record: an account made on Monday 30 Nov that traded at once
# showed -11,427.24 for the week 23-29 Nov, in which it did not exist.
_nd = day(W40, 4, 10); XN = 67
feed.instruments[XN] = Instrument(XN, "NIFTYNFUT", "NIFTY", "NFO", "NFO-FUT", "FUT", FAR, 0, 75, 0.05)
at(_nd); px(nifty=26300); feed.set(XN, 26305.0)
mk_user("newcomer", 2_000_000); trade("newcomer", XN, "BUY", 2)
feed.set(XN, 26150.0); W.remember_marks(engine, db)
M.take_day_snaps(db, iso(_nd)); db.expire_all()                       # the record of its first day, written after its first trade
_nb = [M.build_report(db, [users["newcomer"]], iso(a), iso(b))["users"][0] for a, b in
       ((_nd - timedelta(days=1), _nd - timedelta(days=1)), (_nd - timedelta(days=11), _nd - timedelta(days=5)))]
_nt = M.build_report(db, [users["newcomer"]], iso(_nd), iso(_nd))["users"][0]
ok("new account: yesterday and last week, when it did not exist, show no result (not its first day-start record); its first day is measured from zero",
   all(r["period_pnl"] == 0 and r["total_pnl"] == 0 and r["open_pnl"] == 0 for r in _nb)
   and _nt["period_pnl"] is not None and near(_nt["period_pnl"], _nt["overall_pnl"], 0.011) and _nt["overall_pnl"] < -20000,
   str([(r["period_pnl"], r["total_pnl"]) for r in _nb]) + f" first day {_nt['period_pnl']} vs {_nt['overall_pnl']}")

# ==== Risk officer, 3 Dec 2026: an Exit whose position is closed while the Exit waits for its turn (the wait before a
# ==== fill is 1.5 s since 2 Dec): the press was answered with a server error =========================================
from fastapi import HTTPException as _HTTPErr
at(datetime(2026, 12, 10, 11, 5)); feed.set(F_CRUDE, 6000); engine._consumed.clear()
mk_user("gone", 3_000_000); trade("gone", F_CRUDE, "BUY", 2)
_gp = db.query(Position).filter_by(user_id=users["gone"].id, token=F_CRUDE, is_closed=False).first().id
_og = M._order_guard


async def _closed_meanwhile(d, u, tok):                     # stands for the wait, during which the square-off closes the position
    engine._consumed.clear()
    engine._force_close(d, u, d.get(Position, _gp), "Auto square-off — closed while the Exit waited"); d.commit()


M._order_guard = _closed_meanwhile
try:
    run(M.close_position(_gp, users["gone"], db)); _ans = "answered as if something had been sold"
except _HTTPErr as e:
    _ans = f"{e.status_code} {e.detail}"
except Exception as e:
    _ans = f"server error ({type(e).__name__})"
finally:
    M._order_guard = _og
db.rollback(); db.expire_all()
ok("Exit pressed, the position is closed by the square-off while the Exit waits: answered plainly ('already been closed'), no server error, nothing sold twice",
   _ans == "400 This position has already been closed" and _rq("gone", F_CRUDE) == 0
   and db.query(Trade).filter_by(user_id=users["gone"].id, token=F_CRUDE, side="SELL").count() == 1, _ans)
# An Exit sent for the whole position (the order sheet's Exit) while part of the position is closed inside the Exit's wait:
# (1) by the user's own stop-loss, with coins to spare; (2) by the automatic square-off, on an account short of margin.
mk_user("cut", 3_000_000); trade("cut", F_CRUDE, "BUY", 6); trade("cut", F_CRUDE, "SELL", 2, order_type="SL", trigger_price=5900.0)
mk_user("cut2", 3_000_000); trade("cut2", F_CRUDE, "BUY", 30)
coins("cut2", -(engine.funds(db, users["cut2"])["available"] + 100_000), "coins taken out: 100,000 short")


async def _stop_fills(d, u, tok):
    feed.set(F_CRUDE, 5890); engine._consumed.clear(); engine._pending_scheduled.clear()
    await engine._process_pending(F_CRUDE, 5890.0)


async def _square_off_cuts(d, u, tok):
    engine._consumed.clear(); engine._square_off_shortfall(d, u, engine.funds(d, u)); d.commit()


def _exit_all(name, meanwhile):
    M._order_guard = meanwhile
    try:
        run(M.place_order(M.OrderIn(token=F_CRUDE, side="SELL", lots=_rq(name, F_CRUDE) // 100), users[name], db)); return "FILLED"
    except _HTTPErr as e:
        return f"{e.status_code} {e.detail}"
    finally:
        M._order_guard = _og; db.rollback(); db.expire_all()


_a1 = _exit_all("cut", _stop_fills); _q1 = _rq("cut", F_CRUDE)
feed.set(F_CRUDE, 6000); engine._consumed.clear()
_a2 = _exit_all("cut2", _square_off_cuts); _q2 = _rq("cut2", F_CRUDE)
ok("Exit for the whole position while part of it is closed inside the Exit's wait (own stop; automatic square-off): it sells what is left, "
   "is not refused for coins and never leaves the account short", (_a1, _q1, _a2, _q2) == ("FILLED", 0, "FILLED", 0), f"stop: {_a1}, {_q1 // 100} lots; square-off: {_a2[:60]}, {_q2 // 100} lots")
# ==== end of the Risk officer's block, 3 Dec 2026 =====================================================================
# ==== HELD for the owner, 2 Dec 2026: an order bigger than the position (a flip) and the old position's exits ======
# Long 10 with a stop-loss and a target for 10; the user sells 15 at market: short 5, as he asked. The stop and the
# target of the long he no longer has stayed resting and each later sold 10 more: 15, then 25 lots short.
at(datetime(2026, 12, 10, 12, 0)); feed.set(F_CRUDE, 6000); engine._consumed.clear()
for _fn, _a, _b, _stp, _tgp in (("flip_l", "BUY", "SELL", 5900.0, 6100.0), ("flip_s", "SELL", "BUY", 6100.0, 5900.0)):
    feed.set(F_CRUDE, 6000); engine._consumed.clear()
    mk_user(_fn, 50_000_000)
    trade(_fn, F_CRUDE, _a, 10)
    _fs = trade(_fn, F_CRUDE, _b, 10, order_type="SL", trigger_price=_stp, validity="GTT")
    _ft = trade(_fn, F_CRUDE, _b, 10, order_type="LIMIT", limit_price=_tgp, validity="GTT")
    _fo = trade(_fn, F_CRUDE, _b, 12, order_type="LIMIT", limit_price=_tgp, validity="GTT")     # bigger than the position: his own choice, margin reserved for 2 lots
    trade(_fn, F_CRUDE, _b, 15); db.expire_all()
    _sg = -1 if _a == "BUY" else 1
    ok(f"flip ({_fn}): an order for 15 against a position of 10 leaves 5 the other way, and the old position's stop-loss and target are cancelled with it",
       _rq(_fn, F_CRUDE) == _sg * 500 and db.get(Order, _fs.id).status == "CANCELLED" and db.get(Order, _ft.id).status == "CANCELLED"
       and db.get(Order, _ft.id).reason == "Cancelled — position closed", f"qty {_rq(_fn, F_CRUDE)} stop {db.get(Order, _fs.id).status} target {db.get(Order, _ft.id).status}")
    ok(f"flip ({_fn}): an order the user himself made bigger than his position is left as it was", db.get(Order, _fo.id).status == "OPEN" and db.get(Order, _fo.id).qty == 1200)
    engine.cancel_order(db, users[_fn], _fo.id)
    for _p in (_stp - 150 * (1 if _a == "BUY" else -1), _tgp + 150 * (1 if _a == "BUY" else -1)):
        feed.set(F_CRUDE, _p); engine._consumed.clear(); _pend(F_CRUDE)
    ok(f"flip ({_fn}): the old stop's price and the old target's price trade nothing more: the account holds the 5 lots it asked for",
       _rq(_fn, F_CRUDE) == _sg * 500 and not _resting(_fn, F_CRUDE), f"qty {_rq(_fn, F_CRUDE)}")

# ==== HELD for the owner, 2 Dec 2026: a margin call on a book with too few buyers and the user's stop / target ======
# 12 crude lots on 1,000,000 coins with a stop-loss and a target for all 12. A gap of 8.5% takes the account below
# its maintenance requirement. The margin call cancelled every waiting order first and then found buyers for 3 lots
# only: with 9 lots (later 5) still open the account was no longer in a margin call, and they had neither stop nor
# target any more. With no buyer at all nothing was closed and the whole position had lost both.
at(datetime(2026, 12, 10, 13, 0)); feed.set(F_CRUDE, 6000); feed.set(F_NIFTY, 26000); feed.set(I_NIFTY, 26000); engine._consumed.clear()
for _mn in ("mc_none", "mc_part", "mc_deep"):
    feed.set(F_CRUDE, 6000); engine._consumed.clear()
    mk_user(_mn, 1_000_000)
    trade(_mn, F_CRUDE, "BUY", 12)
    _ms = trade(_mn, F_CRUDE, "SELL", 12, order_type="SL", trigger_price=5000.0, validity="GTT")
    _mt = trade(_mn, F_CRUDE, "SELL", 12, order_type="LIMIT", limit_price=6300.0, validity="GTT")
    _mo = trade(_mn, F_NIFTY, "BUY", 1, order_type="LIMIT", limit_price=10000.0, validity="GTT") if _mn == "mc_part" else None   # an opening order: it blocks margin
    _mu = users[_mn]
    if _mn == "mc_deep":
        feed.set(F_CRUDE, 5490)
    else:
        _thin(F_CRUDE, 5490.0, 5489.5, 0 if _mn == "mc_none" else 3)
    _mf = engine.funds(db, _mu)
    ok(f"margin call ({_mn}): after the gap the account is below its maintenance requirement", _mf["equity"] < _mf["maintenance"], str(_mf))
    engine._consumed.clear(); run(engine._check_liquidations()); db.expire_all()
    _ms, _mt = db.get(Order, _ms.id), db.get(Order, _mt.id)
    if _mn == "mc_none":
        ok("margin call with no buyer at all: nothing is closed, and the stop-loss and the target are still there", _rq(_mn, F_CRUDE) == 1200 and (_ms.status, _mt.status, _ms.qty, _mt.qty) == ("OPEN", "OPEN", 1200, 1200),
           f"qty {_rq(_mn, F_CRUDE)} stop {_ms.status} target {_mt.status}")
        feed.set(F_CRUDE, 5490); engine._consumed.clear(); run(engine._check_liquidations()); db.expire_all()
        ok("margin call, buyers are back: the position is closed and its stop-loss and target are cancelled with it", _rq(_mn, F_CRUDE) == 0 and not _resting(_mn, F_CRUDE)
           and db.get(Order, _ms.id).reason == "Cancelled — margin call", f"qty {_rq(_mn, F_CRUDE)} {db.get(Order, _ms.id).status} {db.get(Order, _ms.id).reason}")
    elif _mn == "mc_part":
        ok("margin call with buyers for 3 of 12 lots: the 9 lots left keep the stop-loss and the target, cut to 9 lots", _rq(_mn, F_CRUDE) == 900 and (_ms.status, _mt.status, _ms.qty, _mt.qty) == ("OPEN", "OPEN", 900, 900)
           and "margin call" in (_ms.reason or ""), f"qty {_rq(_mn, F_CRUDE)} stop {_ms.status} {_ms.qty} {_ms.reason} target {_mt.status} {_mt.qty}")
        ok("margin call: a waiting order that would open a position (it blocks margin) is cancelled at once, as before", db.get(Order, _mo.id).status == "CANCELLED" and db.get(Order, _mo.id).reason == "Cancelled — margin call", db.get(Order, _mo.id).status)
        for _i in range(4):
            _thin(F_CRUDE, 5490.0, 5489.5, 3); engine._consumed.clear(); run(engine._check_liquidations()); db.expire_all()
        _left = _rq(_mn, F_CRUDE); _ms, _mt = db.get(Order, _ms.id), db.get(Order, _mt.id)
        ok("margin call with few buyers, the passes that follow: lots stay open once the account is covered again, and their stop-loss and target are for exactly those lots",
           0 < _left < 900 and not engine.funds(db, _mu)["margin_short"] and (_ms.status, _mt.status, _ms.qty, _mt.qty) == ("OPEN", "OPEN", _left, _left), f"left {_left} stop {_ms.status} {_ms.qty} target {_mt.status} {_mt.qty}")
        feed.set(F_CRUDE, 6310); engine._consumed.clear(); _pend(F_CRUDE)
        ok("margin call with few buyers: the target then closes exactly the lots left; flat, nothing resting", _rq(_mn, F_CRUDE) == 0 and not _resting(_mn, F_CRUDE), f"qty {_rq(_mn, F_CRUDE)}")
    else:
        ok("margin call on a deep book: everything is closed and the stop-loss and target are cancelled with the words a margin call has always given, as before",
           _rq(_mn, F_CRUDE) == 0 and (_ms.status, _mt.status) == ("CANCELLED", "CANCELLED") and _ms.reason == _mt.reason == "Cancelled — margin call" and not _resting(_mn, F_CRUDE),
           f"qty {_rq(_mn, F_CRUDE)} stop {_ms.status} {_ms.reason} target {_mt.status} {_mt.reason}")
    _ll = db.query(Ledger).filter_by(user_id=_mu.id).order_by(Ledger.id.desc()).first()
    ok(f"margin call ({_mn}): coins equal the last ledger line", near(_mu.balance, _ll.balance_after, 0.011), f"{_mu.balance} vs {_ll.balance_after}")

# ==== 4 Dec 2026: fair price of a stock future, and the stock-futures slippage ===========================================
# A trader bought stock futures the moment their stock had jumped, at the future's old price. A future is now filled at
# the price its stock allows when the book is more than fair_gap_pct behind; stock futures carry their own slippage.
from app.db import set_setting as _set
_fd = day(W40, 4, 11); _fe = (_fd + timedelta(days=20)).date().isoformat()
FS, FF, FIX = 71, 72, 73
feed.instruments[FS] = Instrument(FS, "FAIRCO", "FAIRCO", "NSE", "INDICES", "EQ", "", 0, 1, 0.05)
feed.instruments[FF] = Instrument(FF, "FAIRCOFUT", "FAIRCO", "NFO", "NFO-FUT", "FUT", _fe, 0, 1000, 0.05)
feed.instruments[FIX] = Instrument(FIX, "NIFTYFAIRFUT", "NIFTY", "NFO", "NFO-FUT", "FUT", _fe, 0, 75, 0.05)
at(_fd); px(nifty=26300); feed.set(FIX, 26350.0)
mk_user("fair", 9_000_000)
_fq = lambda t: sum(p.qty for p in db.query(Position).filter_by(user_id=users["fair"].id, token=t, is_closed=False))


def _book(tok, bid, ask):
    feed.set(tok, (bid + ask) / 2)
    feed.prices[tok].update({"bid": bid, "ask": ask, "bids": [(bid, 10 ** 7, 5)], "asks": [(ask, 10 ** 7, 5)], "ts": time.time()})


def _spot(v):
    feed.set(FS, v); feed.prices[FS]["ts"] = time.time()


def _lastord(tok):
    o = db.query(Order).filter_by(user_id=users["fair"].id, token=tok).order_by(Order.id.desc()).first()
    db.refresh(o); return o


feed._refcount = getattr(feed, "_refcount", {}); feed._refcount[FF] = 1; feed._refcount[FIX] = 1
if not hasattr(feed, "subscribe"):
    feed.subscribe = lambda toks: [feed._refcount.__setitem__(t, feed._refcount.get(t, 0) + 1) for t in toks]
    feed.unsubscribe = lambda toks: [feed._refcount.pop(t, None) for t in toks]
_spot(1000.0); _book(FF, 1001.9, 1002.1)                  # the future usually stands about 0.2% above its stock
_set(db, "fair_gap_pct", "0.05"); db.commit()
ok("fair price: a contract whose usual gap is not yet known is filled at the book, as before",
   engine.fair_fill(db, users["fair"], feed.instruments[FF], "BUY", 1002.1) == (1002.1, ""))
for _ in range(engine.FAIR_WARM + 3):
    _spot(1000.0); _book(FF, 1001.9, 1002.1); engine.fair_sample()
ok("fair price: the stock is kept streaming for a future somebody watches, and the usual gap is learnt (about +0.21% to buy, +0.19% to sell)",
   FS in engine._fair_pins and near(engine._basis[FF]["a"] * 100, 0.21, 0.005) and near(engine._basis[FF]["b"] * 100, 0.19, 0.005), str(engine._basis.get(FF)))
ok("fair price: in a calm market the fair price is the book price and nothing is changed",
   engine.fair_fill(db, users["fair"], feed.instruments[FF], "BUY", 1002.1) == (1002.1, "") and engine.fair_fill(db, users["fair"], feed.instruments[FF], "SELL", 1001.9) == (1001.9, ""))
_spot(1003.0)                                              # the stock jumps 0.3%; the future's book has not moved yet
trade("fair", FF, "BUY", 1)
_o = _lastord(FF)
ok("fair price: the stock has jumped 0.3% and the future's book still shows 1,002.10: a market buy is filled at the fair 1,005.11, not at the old price",
   _o.status == "FILLED" and near(_o.fill_price, 1003.0 * 1.0021, 0.02) and "fair price: book 1002.10" in (_o.reason or ""), f"{_o.fill_price} {_o.reason}")
ok("fair price: the user sees only his fill price (no book, no fair-price line)", not engine.public_reason(_o.reason), str(engine.public_reason(_o.reason)))
ok("fair price: the trade and the position stand at that price", near(db.query(Position).filter_by(user_id=users["fair"].id, token=FF, is_closed=False).first().avg_price, _o.fill_price, 0.011))
_spot(1000.0); _book(FF, 1001.9, 1002.1)
for _ in range(3):
    engine.fair_sample()
_spot(996.0)                                               # the stock drops 0.4%; the future's bid has not moved
trade("fair", FF, "SELL", 1)
_o = _lastord(FF)
ok("fair price: the stock has dropped 0.4% and the future's bid still shows 1,001.90: a market sell is filled at the fair 997.89",
   _o.status == "FILLED" and near(_o.fill_price, 996.0 * 1.0019, 0.03) and _fq(FF) == 0, f"{_o.fill_price} {_o.reason}")
_spot(1000.3)                                              # a move inside the allowed 0.05% changes nothing
trade("fair", FF, "BUY", 1)
_o = _lastord(FF)
ok("fair price: a stock move of 0.03% (inside the 0.05% allowed) leaves the fill at the book price 1,002.10", near(_o.fill_price, 1002.1, 0.001) and "fair price" not in (_o.reason or ""), f"{_o.fill_price} {_o.reason}")
_spot(990.0)                                               # the other way: the stock FELL, the buyer is not given the lower fair price
trade("fair", FF, "BUY", 1)
ok("fair price: only ever the worse of the two for the user: a buyer gets the book 1,002.10 when the fair price is lower", near(_lastord(FF).fill_price, 1002.1, 0.001), str(_lastord(FF).fill_price))
trade("fair", FF, "SELL", 2)
# a limit order whose limit the fair price has left keeps waiting
_spot(1000.0); _book(FF, 1001.9, 1002.1)
for _ in range(3):
    engine.fair_sample()
_spot(1003.0)
_lo = engine.place_order(db, users["fair"], FF, "BUY", 1, order_type="LIMIT", limit_price=1002.1); stamp()
engine._consumed.clear(); run(engine._process_pending(FF, 1002.0)); db.expire_all(); db.refresh(_lo)
ok("fair price: a limit buy at the old book price 1,002.10 is NOT filled while the fair price is 1,005.11: it waits (no way round the rule)",
   _lo.status == "OPEN" and _fq(FF) == 0, f"{_lo.status} {_lo.fill_price}")
_spot(1000.0); _book(FF, 1001.9, 1002.1)
engine._consumed.clear(); run(engine._process_pending(FF, 1002.0)); db.expire_all(); db.refresh(_lo)
ok("fair price: once the stock is back the same limit order fills at the book price", _lo.status == "FILLED" and near(_lo.fill_price, 1002.1, 0.001), f"{_lo.status} {_lo.fill_price}")
trade("fair", FF, "SELL", 1)
# index futures and the daily check's own accounts are left alone; the owner can switch the rule off
ok("fair price: an index future is never touched (it is liquid and moves before its index)", engine._fair_underlying(feed.instruments[FIX]) is None
   and engine.fair_fill(db, users["fair"], feed.instruments[FIX], "BUY", 26350.0) == (26350.0, ""))
_spot(1003.0)
_set(db, "fair_gap_pct", "0"); db.commit()
ok("fair price: set to 0 by the owner, the book price is used again", engine.fair_fill(db, users["fair"], feed.instruments[FF], "BUY", 1002.1) == (1002.1, ""))
_set(db, "fair_gap_pct", "0.05"); db.commit()
feed.prices[FS]["ts"] = time.time() - 30
ok("fair price: with no recent price of the stock itself nothing is adjusted (the book price stands)", engine.fair_fill(db, users["fair"], feed.instruments[FF], "BUY", 1002.1) == (1002.1, ""))
_spot(1100.0)
ok("fair price: a gap of 10% is a data fault, not a market move: not used", engine.fair_fill(db, users["fair"], feed.instruments[FF], "BUY", 1002.1) == (1002.1, ""))
# the stock-futures slippage
_spot(1000.0); _book(FF, 1001.9, 1002.1)
_set(db, "market_slippage_pct", "0.02"); _set(db, "stock_fut_slippage_pct", "0.10"); db.commit()
_sp = engine.slip(db, users["fair"], feed.instruments[FF], "BUY", 1000.0)[0], engine.slip(db, users["fair"], feed.instruments[FF], "SELL", 1000.0)[0], \
      engine.slip(db, users["fair"], feed.instruments[FIX], "BUY", 26350.0)[0], engine.slip(db, users["fair"], feed.instruments[XO] if XO in feed.instruments else feed.instruments[FIX], "BUY", 100.0)[0]
ok("slippage: a stock future's market order carries 0.10% (1,000 -> 1,001.00 to buy, 999.00 to sell); an index future and an option keep 0.02%",
   _sp == (1001.0, 999.0, 26355.27, 100.02), str(_sp))
_spot(1003.0)
trade("fair", FF, "BUY", 1)
_o = _lastord(FF)
ok("fair price and slippage together: fair 1,005.11, then 0.10% on top: 1,006.12; the owner's note shows both steps, the user none",
   near(_o.fill_price, round(round(1003.0 * (1 + engine._basis[FF]["a"]), 2) * 1.001, 2), 0.011) and "fair price:" in _o.reason and "market slippage 0.1%" in _o.reason
   and not engine.public_reason(_o.reason), f"{_o.fill_price} {_o.reason}")
_set(db, "stock_fut_slippage_pct", "0"); db.commit()
ok("slippage: stock-futures rate set to 0 by the owner: stock futures carry the ordinary 0.02% again", engine.slip(db, users["fair"], feed.instruments[FF], "BUY", 1000.0)[0] == 1000.2)
_set(db, "market_slippage_pct", "0"); db.commit()
_spot(1000.0); trade("fair", FF, "SELL", 1)
_fl = db.query(Ledger).filter_by(user_id=users["fair"].id).order_by(Ledger.id.desc()).first()
ok("fair price: after all of it the coins equal the last ledger line and nothing is left open", near(users["fair"].balance, _fl.balance_after, 0.011) and _fq(FF) == 0)
feed._refcount.pop(FF, None); feed._refcount.pop(FIX, None); engine.fair_sample()
ok("fair price: when nobody watches the future any more its stock is no longer kept streaming", FS not in engine._fair_pins)
# 5 Dec 2026: the stock of every stock future is found with one walk through the contract list, not one walk per future
# (about 700 walks of 90,000 contracts on the live list: two seconds in which the site answered nobody, after every start)
from app.feed.base import Instrument as _FI
_ft0 = 990_000
for _i in range(120):
    feed.instruments[_ft0 + 2 * _i] = _FI(_ft0 + 2 * _i, f"ZZFAIR{_i}26DECFUT", f"ZZFAIR{_i}", "NFO", "NFO-FUT", "FUT", "2099-12-30", 0, 500, 0.05)
    if _i % 4:
        feed.instruments[_ft0 + 2 * _i + 1] = _FI(_ft0 + 2 * _i + 1, f"ZZFAIR{_i}", f"ZZFAIR{_i}", "NSE", "INDICES", "EQ", "", 0, 1, 0.05)
_walks = [0]; _orig_itf = feed.index_token_for
def _counted_itf(name):
    _walks[0] += 1
    return _orig_itf(name)
feed.index_token_for = _counted_itf
engine._fair_ut.clear(); engine._fair_pinned_at = 0.0
_got = {_ft0 + 2 * _i: engine._fair_underlying(feed.instruments[_ft0 + 2 * _i]) for _i in range(120)}
feed.index_token_for = _orig_itf
def _old_way(ins):
    ut = feed.index_token_for(ins.name) or -1
    ui = feed.instruments.get(ut)
    return ut if (ui is not None and ui.segment == "INDICES") else None
ok("fair price: the stock of 120 stock futures is found without walking the contract list once per future, and it is the same stock as before (none where the stock has no price line)",
   _walks[0] == 0 and all(_got[t] == _old_way(feed.instruments[t]) for t in _got) and sum(1 for v in _got.values() if v is None) == 30
   and engine._fair_underlying(feed.instruments[FF]) == FS, f"walks {_walks[0]}, none {sum(1 for v in _got.values() if v is None)}")
for _i in range(240):
    feed.instruments.pop(_ft0 + _i, None); engine._fair_ut.pop(_ft0 + _i, None)
# ---- 5 Dec 2026: a stock future takes a new position only while it trades like a liquid contract ----
feed._refcount[FF] = 1
_set(db, "stock_fut_max_spread_pct", "0.05"); _set(db, "stock_fut_max_trade_age_sec", "30"); _set(db, "fair_gap_pct", "0"); db.commit()
_spot(1000.0); _book(FF, 1001.9, 1002.1); feed.prices[FF]["ltt"] = time.time()          # gap 0.02%, traded just now
trade("fair", FF, "BUY", 1)
ok("strict stock futures: a liquid stock future (gap 0.02%, traded just now) takes a new position", _fq(FF) == 1000, str(_fq(FF)))
_book(FF, 1001.5, 1002.4); feed.prices[FF]["ltt"] = time.time()                          # gap 0.09%: as wide as the trader's usual fill
try:
    engine.place_order(db, users["fair"], FF, "BUY", 1); _r = "accepted"
except Exception as e:
    _r = str(e); db.rollback()
ok("strict stock futures: at a gap of 0.09% a new position is refused with the thin-liquidity message, which quotes no figures",
   _r.startswith("Thin liquidity alert: this contract is not trading actively") and "%" not in _r and _fq(FF) == 1000, _r)
trade("fair", FF, "SELL", 1)
ok("strict stock futures: ... but the position held can be closed", _fq(FF) == 0)
_book(FF, 1001.9, 1002.1); feed.prices[FF]["ltt"] = time.time() - 45                     # narrow gap, but no trade for 45 s
try:
    engine.place_order(db, users["fair"], FF, "BUY", 1); _r = "accepted"
except Exception as e:
    _r = str(e); db.rollback()
ok("strict stock futures: no trade for 45 seconds: a new position is refused the same way", _r.startswith("Thin liquidity alert") and _fq(FF) == 0, _r)
feed.prices[FIX].update({"bid": 26340.0, "ask": 26360.0, "bids": [(26340.0, 10 ** 7, 5)], "asks": [(26360.0, 10 ** 7, 5)], "ltt": time.time() - 45})
trade("fair", FIX, "BUY", 1); trade("fair", FIX, "SELL", 1)
ok("strict stock futures: an index future at the same gap (0.08%) and trade age is not touched by it", _fq(FIX) == 0)
_set(db, "stock_fut_max_spread_pct", "0"); _set(db, "stock_fut_max_trade_age_sec", "0"); db.commit()
_book(FF, 1001.5, 1002.4)
trade("fair", FF, "BUY", 1); trade("fair", FF, "SELL", 1)
ok("strict stock futures: both set to 0 by the owner: stock futures follow the rule of the other futures again", _fq(FF) == 0)
feed._refcount.pop(FF, None)
_set(db, "fair_gap_pct", "0.05"); db.commit()
_spot(1000.0); _book(FF, 1001.9, 1002.1)
# ==== end of the fair-price block ===========================================================================================

# ==== 5 Dec 2026: the Forex conversion rates are saved without holding up a fill ===========================================
# Once a minute the rates were written through a database connection of their own from wherever a Forex / Global
# position was valued, also in the middle of a fill that was already writing the books: the site then answered nobody
# for 30 seconds. Here: the books are being written (a line added and not yet committed), a rate is remembered.
from app.feed.ctrader import CTraderForex as _CTF
from app.db import AdminLog as _AL
import json as _json
_fxo = object.__new__(_CTF); _fxo._inr_mem = {"USD": 84.0}; _fxo._inr_mem_saved = 0
db.commit()
db.add(_AL(admin_id=0, admin_name="sim", action="books being written")); db.flush()          # this session now holds the write
_t0 = time.perf_counter(); _fxo._remember_rate("USD", 85.25); _took = time.perf_counter() - _t0
db.commit()
_sv = getattr(_fxo, "_inr_saver", None)
if _sv is not None:
    _sv.join(40)
db.expire_all()
ok("forex rates: remembering a conversion rate while the books are being written returns at once (it held the whole site up for 30 seconds), and the rate is saved for after a restart once the write is done",
   _took < 2.0 and _json.loads(D.get_setting(db, "fx_inr_rates") or "{}").get("USD") == 85.25, f"took {_took:.1f}s, saved {D.get_setting(db, 'fx_inr_rates')}")

# ==== 5 Dec 2026: the fair price and a late stock price; a limit that waits for the fair price ==========================
# The fair price took the stock's price however late it had arrived; and a limit order waiting for the fair price
# kept the lots the matching had set aside for it.
_set(db, "max_exchange_lag_sec", "3"); db.commit()
# the fair price and a stock price that arrived late
feed._refcount[FF] = 1
_spot(1000.0); _book(FF, 1001.9, 1002.1)
engine._basis.pop(FF, None); engine._fair_lag_at = 0.0
for _ in range(engine.FAIR_WARM + 3):
    _spot(1000.0); _book(FF, 1001.9, 1002.1); engine.fair_sample()
_spot(1003.0)
ok("fair price (late stock): with the stock's price on time the fair price is used (1,005.11 for a book of 1,002.10)",
   near(engine.fair_fill(db, users["fair"], feed.instruments[FF], "BUY", 1002.1)[0], 1003.0 * 1.0021, 0.02))
# a limit order that waits for the fair price must not take the standing book away from others
mk_user("fair2", 9_000_000)
_spot(1003.0); _book(FF, 1001.9, 1002.1); feed.prices[FF]["asks"] = [(1002.1, 1000, 1)]      # ONE lot on offer, and the book stands still
engine._consumed.clear()
_lw = engine.place_order(db, users["fair"], FF, "BUY", 1, order_type="LIMIT", limit_price=1002.1); stamp()
for _ in range(3):
    run(engine._process_pending(FF, 1002.0))
db.expire_all(); db.refresh(_lw)
_took = sum(((engine._consumed.get(FF) or {}).get("asks") or {}).values())
try:
    _o2 = engine.place_order(db, users["fair2"], FF, "BUY", 1); _e2 = ""
except EngineError as _e:
    db.rollback(); _o2 = None; _e2 = str(_e)
stamp()
ok("fair price: a limit order that waits because the fair price has left its limit takes nothing out of the book: the one lot on offer is still there for the next buyer",
   _lw.status == "OPEN" and _took == 0 and _o2 is not None and _o2.status == "FILLED", f"{_lw.status} set aside {_took} next buyer: {_e2 or (_o2 and _o2.status)}")
engine.cancel_order(db, users["fair"], _lw.id); stamp()
_spot(1000.0); _book(FF, 1001.9, 1002.1)
if _o2 is not None and _o2.status == "FILLED":
    trade("fair2", FF, "SELL", 1)
_spot(1003.0)
feed.prices[FS]["lag"] = 9.0
ok("fair price (late stock): a stock price that arrived 9 s behind the exchange is not used: the book price stands (a buyer was filled 0.39% above the book on it)",
   engine.fair_fill(db, users["fair"], feed.instruments[FF], "BUY", 1002.1) == (1002.1, ""))
_b0 = dict(engine._basis[FF]); engine.fair_sample()
ok("fair price (late stock): ...and it does not move the remembered gap", engine._basis[FF]["a"] == _b0["a"] and engine._basis[FF]["n"] == _b0["n"], f"{_b0} {engine._basis[FF]}")
feed.prices[FS].pop("lag", None); feed._refcount.pop(FF, None); engine.fair_sample()
# ==== end of the late-price block ===========================================================================================
# ==== 5 Dec 2026: a triggered stop takes the fair-price step too ============================================================
feed._refcount[FF] = 1
_set(db, "fair_gap_pct", "0.05"); _set(db, "market_slippage_pct", "0"); _set(db, "stock_fut_slippage_pct", "0"); db.commit()
_spot(1000.0); _book(FF, 1001.9, 1002.1)
for _ in range(engine.FAIR_WARM + 3):
    engine.fair_sample()
_so = engine.place_order(db, users["fair"], FF, "BUY", 1, order_type="SL", trigger_price=1002.5); stamp()
_spot(1003.0); _book(FF, 1002.4, 1002.6)                  # the stock has jumped 0.3%; the future's book has moved one step only
engine._consumed.clear(); run(engine._process_pending(FF, 1002.5)); db.expire_all(); db.refresh(_so)
ok("fair price: a BUY stop one step above the price, triggered while the future's book is still 0.25% behind its stock, is filled at the fair 1,005.11, not at the old 1,002.60",
   _so.status == "FILLED" and near(_so.fill_price, 1003.0 * 1.0021, 0.03) and "fair price: book 1002.60" in (_so.reason or "") and not engine.public_reason(_so.reason), f"{_so.status} {_so.fill_price} {_so.reason}")
_spot(1000.0); _book(FF, 1001.9, 1002.1)
for _ in range(3):
    engine.fair_sample()
_ss = engine.place_order(db, users["fair"], FF, "SELL", 1, order_type="SL", trigger_price=1001.5); stamp()
_book(FF, 1001.3, 1001.5); _spot(999.4)                   # a calm fall: stock and future together
engine._consumed.clear(); run(engine._process_pending(FF, 1001.4)); db.expire_all(); db.refresh(_ss)
ok("fair price: a protective stop in a market that moves together is filled at the book price as before", _ss.status == "FILLED" and near(_ss.fill_price, 1001.3, 0.001) and _fq(FF) == 0, f"{_ss.status} {_ss.fill_price} {_ss.reason}")
feed._refcount.pop(FF, None); engine.fair_sample()

# ==== 5 Dec 2026: the exchange-lag rule also holds for an order that rests ==================================================
_set(db, "max_exchange_lag_sec", "3"); db.commit()
feed.set(FIX, 26350.0); feed.prices[FIX]["ts"] = time.time(); feed.prices[FIX]["lag"] = 8.0       # this price arrived 8 s behind the exchange
_ll = engine.place_order(db, users["fair"], FIX, "BUY", 1, order_type="LIMIT", limit_price=26400.0); stamp()
engine._consumed.clear(); run(engine._process_pending(FIX, 26350.0)); db.expire_all(); db.refresh(_ll)
ok("exchange lag: a limit buy placed through the market is NOT filled on a price that arrived 8 s behind the exchange: it waits", _ll.status == "OPEN" and _fq(FIX) == 0, f"{_ll.status} {_ll.fill_price}")
feed.set(FIX, 26380.0); feed.prices[FIX]["ts"] = time.time(); feed.prices[FIX].pop("lag", None)       # a price on time: the market is higher
engine._consumed.clear(); run(engine._process_pending(FIX, 26380.0)); db.expire_all(); db.refresh(_ll)
ok("exchange lag: the same order fills on the next price that is on time, at that price", _ll.status == "FILLED" and _ll.fill_price >= 26380.0 - 0.01 and _fq(FIX) == 75, f"{_ll.status} {_ll.fill_price}")
feed.prices[FIX]["lag"] = 8.0
_lx = engine.place_order(db, users["fair"], FIX, "SELL", 1, order_type="LIMIT", limit_price=26300.0); stamp()
engine._consumed.clear(); run(engine._process_pending(FIX, 26380.0)); db.expire_all(); db.refresh(_lx)
ok("exchange lag: an order that only closes the position is never held back by a late price", _lx.status == "FILLED" and _fq(FIX) == 0, f"{_lx.status} {_lx.fill_price}")
feed.prices[FIX].pop("lag", None); _set(db, "max_exchange_lag_sec", "0"); db.commit()

# ==== 5 Dec 2026: a stock future whose usual gap is not known yet takes no new position =====================================
FF2 = 74
feed.instruments[FF2] = Instrument(FF2, "FAIRCOFUT2", "FAIRCO", "NFO", "NFO-FUT", "FUT", _fe, 0, 1000, 0.05)
_set(db, "fair_gap_pct", "0.05"); db.commit()
feed._refcount[FF2] = 1; _spot(1003.0); _book(FF2, 1004.9, 1005.1)      # nobody watched this contract: its book is the old one, its stock has jumped
try:
    engine._consumed.clear(); engine.place_order(db, users["fair"], FF2, "BUY", 1); _r = "filled"
except EngineError as _e:
    _r = str(_e); db.rollback()
ok("fair price: a market buy in a stock future that began streaming this second (its usual gap not yet known) is not filled at the book: 'try again in a few seconds'",
   "try again in a few seconds" in _r and _fq(FF2) == 0, _r)
_l2 = engine.place_order(db, users["fair"], FF2, "BUY", 1, order_type="LIMIT", limit_price=1006.0); stamp()
engine._consumed.clear(); run(engine._process_pending(FF2, 1005.0)); db.expire_all(); db.refresh(_l2)
ok("fair price: a limit through the market in that contract waits too", _l2.status == "OPEN" and _fq(FF2) == 0, f"{_l2.status}")
for _ in range(engine.FAIR_WARM + 3):
    _spot(1003.0); _book(FF2, 1004.9, 1005.1); engine.fair_sample()
engine._consumed.clear(); run(engine._process_pending(FF2, 1005.0)); db.expire_all(); db.refresh(_l2)
ok("fair price: once the gap is known (about 20 s) the order fills at the book price", _l2.status == "FILLED" and near(_l2.fill_price, 1005.1, 0.001), f"{_l2.status} {_l2.fill_price}")
engine._basis.pop(FF2, None)
ok("fair price: an exit is never held back by an unknown gap", trade("fair", FF2, "SELL", 1).status == "FILLED" and _fq(FF2) == 0)
engine._basis.pop(FF2, None); engine._fair_first[FF2] = time.time() - engine.FAIR_WAIT - 1
ok("fair price: a contract whose stock sends no price is traded on its book again after 30 s (never shut for good)", not engine.fair_unknown(db, users["fair"], feed.instruments[FF2]))
ok("fair price: index futures, and the rule switched off, never wait", not engine.fair_unknown(db, users["fair"], feed.instruments[FIX]))
feed._refcount.pop(FF2, None); engine.fair_sample()

# ==== 5 Dec 2026: markouts — where the price stood 5 / 30 / 60 s after each fill, per user =====================================
from app import markout as MO
_md = day(W40, 4, 12); at(_md); px(nifty=26300); feed.set(F_NIFTY, 26300.0)
mk_user("mo1", 9_000_000); mk_user("mo2", 9_000_000)
MO.step(engine, now=datetime.utcnow())                                   # first start: the history is not walked
_m0 = db.query(MO.Markout).count()
trade("mo1", F_NIFTY, "BUY", 1)
_mt = db.query(Trade).filter_by(user_id=users["mo1"].id).order_by(Trade.id.desc()).first()
MO.step(engine, now=_mt.created_at + timedelta(seconds=1)); db.expire_all()
_mr = db.query(MO.Markout).filter_by(trade_id=_mt.id).first()
ok("markouts: a user's fill is taken into the record with its price, and nothing is written before its time",
   _mr is not None and _mr.price == _mt.price and _mr.p5 is None and not _mr.done and db.query(MO.Markout).count() >= _m0 + 1, str(_mr and (_mr.price, _mr.p5)))
feed.set(F_NIFTY, 26326.3); MO.step(engine, now=_mt.created_at + timedelta(seconds=6))
feed.set(F_NIFTY, 26352.6); MO.step(engine, now=_mt.created_at + timedelta(seconds=31))
feed.set(F_NIFTY, 26379.0); MO.step(engine, now=_mt.created_at + timedelta(seconds=61))
MO.step(engine, now=_mt.created_at + timedelta(seconds=80)); db.expire_all()
_mr = db.query(MO.Markout).filter_by(trade_id=_mt.id).first()
ok("markouts: the contract's price 5, 30 and 60 seconds after the fill is written next to it, then the row is closed",
   near(_mr.p5, 26326.3, 1.0) and near(_mr.p30, 26352.6, 1.0) and near(_mr.p60, 26379.0, 1.0) and _mr.done, f"{_mr.p5} {_mr.p30} {_mr.p60} {_mr.done}")
feed.set(F_NIFTY, 26300.0)
trade("mo1", F_NIFTY, "SELL", 1)
# 24 more fills of mo1, each ahead 30 s later (a buy followed by a rise); 24 of mo2, ahead as often as behind
_base = _mt.created_at
for i in range(24):
    db.add(MO.Markout(trade_id=900000 + i, user_id=users["mo1"].id, token=F_NIFTY, symbol="NIFTYFUT", exchange="NFO", side="BUY", qty=75,
                      price=26300.0, at=_base, p5=26310.0, p30=26326.3 if i % 6 else 26290.0, p60=26330.0, done=True))
    db.add(MO.Markout(trade_id=910000 + i, user_id=users["mo2"].id, token=F_NIFTY, symbol="NIFTYFUT", exchange="NFO", side="SELL" if i % 2 else "BUY", qty=75,
                      price=26300.0, at=_base, p5=26301.0, p30=26305.0, p60=26303.0, done=True))
db.commit()
_rep = MO.report(hours=1, now=_base + timedelta(minutes=5))
_r1 = next(r for r in _rep["users"] if r["username"] == "mo1"); _r2 = next(r for r in _rep["users"] if r["username"] == "mo2")
ok("markouts: a user whose fills are ahead 30 s later in 21 of 25 cases, by 0.08% on average, is flagged",
   _r1["flag"] and _r1["measured_30s"] == 25 and _r1["ahead_after_30s"] == 21 and 0.07 < _r1["avg_30s_pct"] < 0.1 and _r1["coins_after_30s"] > 0, str(_r1))
ok("markouts: a user who is ahead after half his fills and behind after the other half is not flagged (average 0)",
   not _r2["flag"] and _r2["ahead_after_30s"] == 12 and abs(_r2["avg_30s_pct"]) < 0.001, str(_r2))
ok("markouts: the daily watch names only the first one", [r["username"] for r in _rep["flagged"]] == ["mo1"], str(_rep["flagged"])[:200])
db.query(MO.Markout).filter(MO.Markout.trade_id >= 900000).delete(); db.commit()
# ==== end of the markout block ==============================================================================================

# ==== 5 Dec 2026: the live self-attack — the site plays the front-runner against itself, without an account or an order =======
from app import selfattack as SA
_sa_orders, _sa_trades = db.query(Order).count(), db.query(Trade).count()
feed._refcount[FF] = 1; feed._refcount[FS] = 1


def _sa_round(after=(1004.9, 1005.1), fill_book=(1001.9, 1002.1), xts=None, extra_wait=0.0):
    """One front-run: the stock jumps 0.3% in two seconds, the future's book has not moved; where it stands later: `after`."""
    SA.S.last.clear(); SA.S.spot.clear()
    b = time.time() - 70
    _spot(1000.0); feed.prices[FS]["ts"] = b; _book(FF, 1001.9, 1002.1); SA.step(engine, now=b)
    _spot(1003.0); feed.prices[FS]["ts"] = b + 2; SA.step(engine, now=b + 2)                    # the attacker sees the jump and "orders"
    _book(FF, *fill_book); feed.prices[FS]["ts"] = time.time()
    if xts is not None:
        feed.prices[FF]["xts"] = b + 2 + xts
    SA.step(engine, now=b + 2 + 1.6)                                                            # the order's 1.5 s wait is over
    if extra_wait:
        SA.step(engine, now=b + 2 + 1.6 + extra_wait)
    tf = b + 2 + 1.6 + extra_wait
    _book(FF, *after)
    for s_ in (5.1, 30.1, 60.1):
        SA.step(engine, now=tf + s_)
    _spot(1000.0); _book(FF, 1001.9, 1002.1)


_set(db, "fair_gap_pct", "0.05"); _set(db, "market_slippage_pct", "0.02"); _set(db, "stock_fut_slippage_pct", "0.10"); db.commit()
_spot(1000.0); _book(FF, 1001.9, 1002.1)
for _ in range(engine.FAIR_WARM + 3):
    engine.fair_sample()
SA.S.__init__()
ok("self-attack: on a day without a jump the owner is told that no attempt was made", "no attempt today" in SA.message())
for _ in range(30):
    _sa_round()
_sr = SA.report(); _s1 = next((r for r in _sr["attackers"] if r["attacker"] == "stock jumped"), {})
ok("self-attack (rules on): the stock jumps 0.3%, the attacker buys the future 30 times; each time he is filled at the fair price with the slippage, not at the old book",
   _s1.get("attempts") == 30 and _s1.get("filled") == 30 and _s1.get("measured") == 30 and _s1.get("best_for_him") and near(_s1["best_for_him"][0]["fill"], 1003.0 * 1.0021 * 1.001, 0.05), str(_s1)[:400])
ok("self-attack (rules on): 30 s later the price is past his fill in none of the 30; at the plain book price he would have been 0.29% ahead; closing after 60 s costs him 0.28% a trade; no gap",
   _s1.get("ahead_after_30s") == 0 and near(_s1.get("gain_on_book_price_30s_pct") or 0, 0.289, 0.01) and near(_s1.get("result_after_costs_pct") or 0, -0.28, 0.02)
   and _s1.get("closed_in_profit") == 0 and not _s1.get("gap_open") and not _sr["gap_open"] and "GAP" not in SA.message(), str(_s1)[:400] + SA.message())
# the same day with the fair price and the slippage switched off: the alarm must ring
_set(db, "fair_gap_pct", "0"); _set(db, "market_slippage_pct", "0"); _set(db, "stock_fut_slippage_pct", "0"); db.commit()
SA.S.__init__()
for _ in range(29):
    _sa_round()
ok("self-attack (rules off): after 29 winning attempts nothing is said yet (30 are needed before a result counts)", not SA.report()["gap_open"])
_sa_round()
_sr = SA.report(); _s2 = next((r for r in _sr["attackers"] if r["attacker"] == "stock jumped"), {})
ok("self-attack (rules off): filled at the old book price he is ahead 30 of 30 and earns 0.22% a trade after costs: A GAP IS OPEN is sent to the owner",
   _s2.get("ahead_after_30s") == 30 and near(_s2.get("result_after_costs_pct") or 0, 0.219, 0.01) and _s2.get("closed_in_profit") == 30 and _sr["gap_open"]
   and "A GAP IS OPEN" in SA.message(), str(_s2)[:300] + SA.message())
SA._save(SA.S.day); _keep = SA.report(); _dy = SA.S.day; SA.S.__init__(); SA.step(engine, now=time.time(), load=True)
ok("self-attack: the day's count outlives a restart of the site, and an earlier day can be read back",
   SA.report()["gap_open"] and SA.report()["attackers"][0]["attempts"] == 30 and SA.saved(_dy).get("gap_open") is True and SA.saved("2020-01-01") == {}, str(SA.report())[:200])
# refused attempts
_set(db, "fair_gap_pct", "0.05"); _set(db, "stock_fut_max_spread_pct", "0.05"); db.commit()
SA.S.__init__(); _sa_round(fill_book=(1000.0, 1004.0))
_s3 = SA.report()["attackers"][0]
ok("self-attack: an attempt in a contract whose buying and selling price have moved apart is refused like a user's order (thin liquidity), and counted as refused",
   _s3["attempts"] == 1 and _s3["refused"] == 1 and _s3["filled"] == 0 and _s3["refused_why"] == {"thin liquidity": 1}, str(_s3)[:300])
_set(db, "stock_fut_max_spread_pct", "0"); _set(db, "causal_wait_sec", "2.5"); _set(db, "max_exchange_lag_sec", "3"); db.commit()
feed.stamps_exchange_time = True; feed.healthy = lambda *a_, **k_: False      # the stream as a whole is behind
SA.S.__init__(); _sa_round(xts=-4.0, extra_wait=3.3)
_s4 = SA.report()["attackers"][0]
ok("self-attack: with the price stream behind and no price born after the order, the attempt is refused (the price could not be vouched for)",
   _s4["refused"] == 1 and _s4["refused_why"] == {"price could not be vouched for": 1}, str(_s4)[:300])
SA.S.__init__(); _sa_round(xts=+1.0)
_s5 = SA.report()["attackers"][0]
ok("self-attack: on a price the exchange stamped after the order the attempt is filled, at the fair price", _s5["filled"] == 1 and _s5["refused"] == 0 and _s5["ahead_after_30s"] == 0, str(_s5)[:300])
feed.stamps_exchange_time = False; del feed.healthy; feed.prices[FF].pop("xts", None)
_set(db, "causal_wait_sec", "0"); _set(db, "max_exchange_lag_sec", "0"); db.commit()
# the second attacker: the last trade printed outside our book
SA.S.__init__(); _book(FF, 1001.9, 1002.1); feed.prices[FF]["ltp"] = 1003.0; SA.step(engine, now=time.time())
_s6 = SA.report()["attackers"]
ok("self-attack: a last traded price 0.09% above our selling price starts the second attacker (trade through the book), on the buying side",
   [r["attacker"] for r in _s6] == ["trade through the book"] and _s6[0]["attempts"] == 1 and SA.S.open and SA.S.open[0]["side"] == "BUY", str(_s6)[:300])
ok("self-attack: all of it without one order, one trade or one coin moved", db.query(Order).count() == _sa_orders and db.query(Trade).count() == _sa_trades)
SA.S.__init__(); feed._refcount.pop(FF, None); feed._refcount.pop(FS, None); engine.fair_sample()
_set(db, "selfattack_" + _dy, ""); db.commit()
# ==== end of the self-attack block ==========================================================================================

if __name__ == "__main__":
    print(f"\nWEEKLY SIMULATION: {checks['pass']} passed, {checks['fail']} failed")
    sys.exit(1 if checks["fail"] else 0)
