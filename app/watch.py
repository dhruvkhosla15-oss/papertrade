"""Trading watch (owner's decision, 2 Dec 2026).

Once a day, at 15:50 India time, every real account's trades of the last 24 hours are looked at, and the owner
is told on Telegram about any account that trades like the one that prompted this:
  * many quick wins: at least watch_min_closes trades closed, at least watch_win_pct % of them won, and a
    typical (median) holding time of at most watch_hold_sec seconds;
  * fills at prices the exchange itself did not trade in that minute (NSE / BSE / MCX / Currency, checked
    against the broker's own one-minute history): a quote that fell behind the market, used in his favour.
Nothing is changed on any account: this only reports. The owner can also see it any time in the Masters
API (GET /api/admin/watch). Test accounts of the daily safety check, admins and masters are left out.
"""
import asyncio
import logging
import os
import statistics
import time
from datetime import datetime, timedelta

from .db import SessionLocal, User, Trade, get_setting, set_setting
from . import watchdog as _wd

log = logging.getLogger("watch")

RUN_AT = os.getenv("PT_WATCH_AT", "15:50")          # India time, after the NSE / BSE close (3:45 pm from 7 Dec 2026)
KITE_EXCHANGES = ("NFO", "BFO", "MCX", "CDS")


def _num(db, key, dflt):
    try:
        return float(get_setting(db, key, str(dflt)) or dflt)
    except (TypeError, ValueError):
        return float(dflt)


def _rupees(v: float) -> str:
    s = f"{abs(v):,.0f}"
    # Indian grouping: 1,23,45,678
    whole = s.replace(",", "")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:]); head = head[:-2]
        if head:
            parts.insert(0, head)
        s = ",".join(parts) + "," + tail
    return ("-" if v < 0 else "") + "₹" + s


def review(feed, hours: float = 24.0, now: datetime = None, candles=None) -> dict:
    """Look at the last `hours` of trades of every real account. Returns {"from", "to", "accounts": [...],
    "flagged": [...]}; each account row carries its figures and the reasons it was flagged (if any).
    `candles(token) -> list` defaults to the feed's one-minute history."""
    from .probe import is_probe
    now = now or datetime.utcnow()
    start = now - timedelta(hours=hours)
    if candles is None:
        # only the minutes of the window, nothing kept (see KiteFeed.minute_bars); a feed without it: its chart history
        _mb = getattr(feed, "minute_bars", None)
        candles = (lambda tok: _mb(tok, start, now)) if _mb else (lambda tok: feed.candles(tok, "1m"))
    db = SessionLocal()
    try:
        min_closes = _num(db, "watch_min_closes", 10)
        win_pct = _num(db, "watch_win_pct", 80)
        hold_sec = _num(db, "watch_hold_sec", 60)
        off_count = _num(db, "watch_off_fills", 5)
        off_rupees = _num(db, "watch_off_rupees", 5000)
        users = {u.id: u for u in db.query(User).all()
                 if not u.is_admin and not getattr(u, "is_sub", False) and not is_probe(u.username)}
        masters = {u.id: u for u in db.query(User).filter_by(is_sub=True).all()}
        # four days back, so a position opened before the window still has its opening time
        rows = (db.query(Trade).filter(Trade.created_at >= start - timedelta(days=4), Trade.created_at <= now)
                .order_by(Trade.created_at, Trade.id).all())
    finally:
        db.close()
    by_user = {}
    for t in rows:
        if t.user_id in users:
            by_user.setdefault(t.user_id, []).append(t)
    cache = {}

    def bars(tok):
        if tok not in cache:
            try:
                cache[tok] = {c["time"]: c for c in (candles(tok) or [])}
            except Exception:
                log.exception("watch: history failed for %s", tok)
                cache[tok] = {}
        return cache[tok]

    out = []
    for uid, ts in by_user.items():
        u = users[uid]
        net, opened = {}, {}
        closes = []
        fills = off_fav = off_against = 0
        off_net = 0.0
        for t in ts:
            q = t.qty if t.side == "BUY" else -t.qty
            cur = net.get(t.token, 0)
            if cur == 0:
                opened[t.token] = t.created_at
            in_window = t.created_at >= start
            if in_window and (t.realised_pnl or 0) != 0:
                held = (t.created_at - opened.get(t.token, t.created_at)).total_seconds()
                closes.append((t.realised_pnl, held))
            nxt = cur + q
            if nxt == 0:
                opened.pop(t.token, None)
            elif (cur > 0) != (nxt > 0) and cur != 0:
                opened[t.token] = t.created_at          # flipped from long to short (or back): a new position
            net[t.token] = nxt
            if in_window and t.exchange in KITE_EXCHANGES:
                ep = int((t.created_at - datetime(1970, 1, 1)).total_seconds())
                c = bars(t.token).get(ep - ep % 60)
                if not c:
                    continue
                fills += 1
                lo, hi = float(c["low"]), float(c["high"]),
                tol = 0.05
                if lo - tol <= t.price <= hi + tol:
                    continue
                above = t.price > hi
                gap = (t.price - hi) if above else (lo - t.price)
                good = (t.side == "SELL" and above) or (t.side == "BUY" and not above)
                if good:
                    off_fav += 1; off_net += gap * t.qty
                else:
                    off_against += 1; off_net -= gap * t.qty
        if not closes and not fills:
            continue
        won = sum(1 for p, _ in closes if p > 0)
        pnl = sum(p for p, _ in closes)
        med = statistics.median(h for _, h in closes) if closes else None
        why = []
        if closes and len(closes) >= min_closes and won * 100.0 / len(closes) >= win_pct and med is not None and med <= hold_sec:
            why.append(f"{len(closes)} trades closed, {won} won ({won * 100 // len(closes)}%), typical hold "
                       f"{int(round(med))} seconds, profit before commission {_rupees(pnl)}")
        if off_fav >= off_count or off_net >= off_rupees:
            why.append(f"{off_fav + off_against} of {fills} fills at prices the exchange did not trade in that minute "
                       f"({off_fav} in his favour), net {_rupees(off_net)} to him")
        m = masters.get(u.master_id) if getattr(u, "master_id", None) else None
        out.append({"user_id": uid, "username": u.username, "name": u.display_name or u.username,
                    "master": (m.display_name or m.username) if m else None,
                    "closes": len(closes), "won": won, "pnl": round(pnl, 2), "median_hold_sec": med,
                    "fills_checked": fills, "off_market_fav": off_fav, "off_market_against": off_against,
                    "off_market_net": round(off_net, 2), "flags": why})
    out.sort(key=lambda r: (-len(r["flags"]), -r["pnl"]))
    return {"from": start.isoformat() + "Z", "to": now.isoformat() + "Z", "accounts": out,
            "flagged": [r for r in out if r["flags"]]}


def message(res: dict) -> str:
    if not res["flagged"]:
        return ""
    lines = ["limeFX trading watch — last 24 hours", ""]
    for r in res["flagged"]:
        who = f"{r['name']} ({r['username']})" + (f" — {r['master']}'s user" if r["master"] else "")
        lines.append("⚠️ " + who)
        lines += ["• " + w for w in r["flags"]]
        lines.append("")
    lines.append("Nothing was changed on these accounts. Open the user in the admin panel to look closer.")
    return "\n".join(lines)


def hold_notice(engine) -> int:
    """Once, when the holding-time rule begins (engine.HOLD_FROM): every real user gets a pop-up about it, shown
    the next time the app is opened and kept until OK is pressed. Returns how many users were told."""
    from .probe import is_probe
    db = SessionLocal()
    try:
        need = engine.guard_settings(db)["min_hold_sec"]
        if need <= 0 or not engine.hold_started() or get_setting(db, "hold_notice_sent"):
            return 0
        set_setting(db, "hold_notice_sent", datetime.utcnow().isoformat())
        n = 0
        secs = int(need)
        for u in db.query(User).all():
            if u.is_admin or getattr(u, "is_sub", False) or is_probe(u.username) or not u.is_active or getattr(u, "deleted_at", None):
                continue
            engine._user_alert(db, u, f"New rule: positions are held for at least {secs} seconds",
                               f"From today, a position cannot be reduced or closed within {secs} seconds of entering it. "
                               f"Enter only positions you are willing to hold for more than {secs} seconds.\n\n"
                               f"A stop-loss or a target can still be placed at once; it starts working after the {secs} seconds.")
            n += 1
        db.commit()
        return n
    finally:
        db.close()


async def loop(feed, engine=None):
    """Runs review() once a day at RUN_AT (India time), on weekdays, and sends any flags to the owner."""
    from .probe import _telegram, _ist
    await asyncio.sleep(200)
    while True:
        try:
            _wd.beat("tradingwatch")
        except Exception:
            pass
        try:
            if engine is not None and hold_notice(engine):
                log.info("holding-time notice sent to the users")
        except Exception:
            log.exception("holding-time notice failed")
        try:
            now = _ist()
            if now.weekday() < 5 and now.strftime("%H:%M") >= RUN_AT:
                day = now.date().isoformat()
                db = SessionLocal()
                try:
                    done = get_setting(db, "watch_day")
                finally:
                    db.close()
                if done != day:
                    db = SessionLocal()
                    try:
                        set_setting(db, "watch_day", day)
                    finally:
                        db.close()
                    res = await asyncio.get_event_loop().run_in_executor(None, review, feed)
                    txt = message(res)
                    try:
                        from . import markout as _mo
                        _ml = await asyncio.get_event_loop().run_in_executor(None, _mo.flag_lines)
                        if _ml:
                            txt = (txt + "\n\n" if txt else "limeFX trading watch — last 24 hours\n\n") + \
                                "Price straight after their fills:\n" + "\n".join(_ml)
                    except Exception:
                        log.exception("markout lines")
                    try:
                        from . import selfattack as _sa
                        _sl = _sa.message()        # every trading day: how the site's own front-runner did on the real prices
                        txt = (txt + "\n\n" if txt else "limeFX trading watch — today\n\n") + _sl
                    except Exception:
                        log.exception("self-attack lines")
                    if txt:
                        await asyncio.get_event_loop().run_in_executor(None, _telegram, txt)
                    log.info("trading watch: %d accounts, %d flagged", len(res["accounts"]), len(res["flagged"]))
        except Exception:
            log.exception("trading watch failed")
        await asyncio.sleep(60)
