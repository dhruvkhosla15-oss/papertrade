"""Markouts (owner's decision, 5 Dec 2026): "nobody must be able to front-run us".

Every rule against trading on a late price is a guess at HOW it is done. This is the measurement that does not
depend on the method: for every fill of a real user, the contract's price 5, 30 and 60 seconds LATER is written
next to the price he was filled at. An ordinary trader's fills are in profit a little less than half the time a
few seconds on (he pays the spread, the slippage and the commission). Somebody who knows where the price is
about to go is in profit straight away, fill after fill: his average markout is above zero and most of his fills
are ahead after 30 seconds. That shows within a day, whatever screen, contract or order type he uses.

Nothing is changed on any account. The owner reads it at GET /api/admin/markouts and in the daily trading watch.
"""
import asyncio
import logging
import time
from datetime import datetime, timedelta

from sqlalchemy import Column, Integer, Float, String, DateTime, Boolean

from .db import Base, SessionLocal, Trade, User
from . import watchdog as _wd

log = logging.getLogger("markout")

STEPS = (5, 30, 60)            # seconds after the fill
GIVE_UP = 300                  # a fill whose later prices could not be read within 5 minutes is closed as it is


class Markout(Base):
    __tablename__ = "markouts"
    id = Column(Integer, primary_key=True)
    trade_id = Column(Integer, unique=True, index=True, nullable=False)    # no foreign key: the record outlives a deleted account
    user_id = Column(Integer, index=True, nullable=False)
    token = Column(Integer, nullable=False)
    symbol = Column(String(64), nullable=False)
    exchange = Column(String(8), nullable=False)
    side = Column(String(4), nullable=False)
    qty = Column(Integer, nullable=False)
    price = Column(Float, nullable=False)
    at = Column(DateTime, index=True, nullable=False)                      # the fill's time (UTC)
    p5 = Column(Float)                                                     # the contract's price 5 / 30 / 60 s later
    p30 = Column(Float)
    p60 = Column(Float)
    done = Column(Boolean, default=False, index=True)


def _mid(tick):
    if not tick:
        return None
    b, a = tick.get("bid"), tick.get("ask")
    if b and a and a >= b:
        return (a + b) / 2.0
    return tick.get("ltp")


def step(engine, now: datetime = None) -> int:
    """One pass: take in the new fills of real users and write the later prices that have fallen due."""
    from .probe import is_probe
    now = now or datetime.utcnow()
    db = SessionLocal()
    try:
        last = db.query(Markout.trade_id).order_by(Markout.trade_id.desc()).first()
        last = last[0] if last else None
        q = db.query(Trade).order_by(Trade.id)
        if last is None:
            q = q.filter(Trade.created_at >= now - timedelta(seconds=STEPS[0]))     # first start: do not walk the whole history
        else:
            q = q.filter(Trade.id > last)
        rows = q.limit(500).all()
        if rows:
            users = {u.id: u for u in db.query(User).filter(User.id.in_({t.user_id for t in rows})).all()}
            for t in rows:
                u = users.get(t.user_id)
                skip = u is None or u.is_admin or getattr(u, "is_sub", False) or is_probe(u.username)
                db.add(Markout(trade_id=t.id, user_id=t.user_id, token=t.token, symbol=t.symbol, exchange=t.exchange, side=t.side,
                               qty=t.qty, price=t.price, at=t.created_at or now, done=bool(skip)))
            db.commit()
        n = 0
        for m in db.query(Markout).filter(Markout.done == False).all():      # noqa: E712
            age = (now - m.at).total_seconds()
            px = None
            for secs, col in zip(STEPS, ("p5", "p30", "p60")):
                if getattr(m, col) is None and age >= secs:
                    if age <= secs + 15:                 # only a price read close to its moment counts
                        px = _mid(engine.feed.prices.get(m.token)) if px is None else px
                        if px:
                            setattr(m, col, float(px)); n += 1
            if age >= STEPS[-1] + 15 or age > GIVE_UP:
                m.done = True
        db.commit()
        return n
    finally:
        db.close()


def report(hours: float = 24.0, now: datetime = None) -> dict:
    """Per real user over the last `hours`: fills, the average move of the price in his favour 5 / 30 / 60 s after
    his fills (% of the fill price), how many were ahead after 30 s, and what that was worth in coins."""
    now = now or datetime.utcnow()
    db = SessionLocal()
    try:
        rows = db.query(Markout).filter(Markout.at >= now - timedelta(hours=hours)).all()
        users = {u.id: u for u in db.query(User).all()}
    finally:
        db.close()
    per = {}
    for m in rows:
        u = users.get(m.user_id)
        if u is None or u.is_admin or getattr(u, "is_sub", False):
            continue
        d = per.setdefault(m.user_id, {"user_id": m.user_id, "username": u.username, "name": u.display_name or u.username,
                                       "fills": 0, "s": {5: [], 30: [], 60: []}, "coins30": 0.0})
        if m.p5 is None and m.p30 is None and m.p60 is None:
            continue
        d["fills"] += 1
        sign = 1.0 if m.side == "BUY" else -1.0
        for secs, v in zip(STEPS, (m.p5, m.p30, m.p60)):
            if v is not None and m.price:
                d["s"][secs].append((v - m.price) * sign / m.price * 100.0)
        if m.p30 is not None and m.exchange in ("NFO", "BFO", "MCX", "CDS"):
            d["coins30"] += (m.p30 - m.price) * sign * m.qty
    out = []
    for d in per.values():
        if not d["fills"]:
            continue
        avg = lambda v: round(sum(v) / len(v), 4) if v else None
        s30 = d["s"][30]
        r = {"user_id": d["user_id"], "username": d["username"], "name": d["name"], "fills": d["fills"],
             "avg_5s_pct": avg(d["s"][5]), "avg_30s_pct": avg(s30), "avg_60s_pct": avg(d["s"][60]),
             "ahead_after_30s": sum(1 for x in s30 if x > 0), "measured_30s": len(s30),
             "coins_after_30s": round(d["coins30"], 2)}
        r["flag"] = bool(len(s30) >= 20 and (r["avg_30s_pct"] or 0) >= 0.05 and r["ahead_after_30s"] * 100.0 / len(s30) >= 65)
        out.append(r)
    out.sort(key=lambda r: (-(r["flag"]), -(r["avg_30s_pct"] or -99)))
    return {"hours": hours, "users": out, "flagged": [r for r in out if r["flag"]],
            "note": "avg_*_pct: the price's move in the user's favour after his fills, % of the fill price, slippage included. "
                    "flag: at least 20 fills, 0.05% or more ahead on average and 65% of fills ahead 30 s later."}


def flag_lines(hours: float = 24.0) -> list:
    """Lines for the owner's daily trading watch."""
    out = []
    for r in report(hours)["flagged"]:
        out.append(f"⚠️ {r['name']} ({r['username']}): {r['ahead_after_30s']} of {r['measured_30s']} fills were ahead 30 seconds later, "
                   f"on average by {r['avg_30s_pct']:.2f}% of the price. He knows where the price is going.")
    return out


async def loop(engine):
    await asyncio.sleep(20)
    while True:
        try:
            _wd.beat("markouts")
            await asyncio.get_event_loop().run_in_executor(None, step, engine)
        except Exception:
            log.exception("markout pass")
        await asyncio.sleep(1.0)
