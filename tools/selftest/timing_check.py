"""The 3:00-3:30 pm average an NSE / BSE contract is settled at from 7 Dec 2026, as read from the broker's
one-minute history (app/feed/kite.py expiry_average). A stand-in broker answers; nothing here goes on line.
Prints 'TIMING n passed, m failed'."""
import os, sys, types, pathlib, tempfile
from datetime import date, datetime, timedelta, timezone
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
os.environ.setdefault("PT_DATA_DIR", tempfile.mkdtemp(prefix="lfx-timing-"))
from app.feed.kite import KiteFeed
from app.feed.base import Instrument

res = []


def ok(name, cond, info=""):
    res.append(bool(cond)); print("PASS" if cond else "FAIL", "|", name, "|", info if not cond else "")


IST = timezone(timedelta(hours=5, minutes=30))
DAY = date(2026, 12, 8)
f = object.__new__(KiteFeed)
f.instruments = {1: Instrument(1, "NIFTY", "NIFTY", "NSE", "INDICES", "EQ", "", 0, 1, 0.05),
                 2: Instrument(2, "TESTCO", "TESTCO", "NSE", "INDICES", "EQ", "", 0, 1, 0.05)}
f.token_valid_today = lambda: True
asked = []


def bars(n, vol, start=datetime(2026, 12, 8, 15, 0), base=100.0, step=1.0):
    return [{"date": (start + timedelta(minutes=i)).replace(tzinfo=IST), "open": base + i * step, "high": base + i * step + 2,
             "low": base + i * step - 2, "close": base + i * step, "volume": vol(i) if callable(vol) else vol} for i in range(n)]


def broker(rows):
    def historical_data(token, frm, to, interval, **kw):
        asked.append((token, frm, to, interval)); return rows
    f.kite = types.SimpleNamespace(historical_data=historical_data)


broker(bars(30, 0, base=26200.0, step=2.0))
v = f.expiry_average(1, DAY)
ok("an index (no volume): the mean of the 30 one-minute values of 3:00 to 3:29 pm", v is not None and abs(v - (26200.0 + 2.0 * 14.5)) < 1e-6, str(v))
ok("the broker is asked for exactly that half hour, in one-minute bars",
   asked[-1] == (1, datetime(2026, 12, 8, 15, 0), datetime(2026, 12, 8, 15, 29, 59), "minute"), str(asked[-1]))
broker(bars(30, lambda i: 1000 if i < 29 else 71000, base=1000.0, step=0.0)[:29] + [dict(bars(1, 71000, start=datetime(2026, 12, 8, 15, 29), base=1010.0)[0])])
v = f.expiry_average(2, DAY)
want = (1000.0 * 1000 * 29 + 1010.0 * 71000) / (29 * 1000 + 71000)
ok("a stock: weighted by the volume of each minute (one heavy minute at 1,010 pulls the average to 1,007.10)", v is not None and abs(v - want) < 1e-6 and abs(v - 1007.1) < 1e-6, f"{v} vs {want}")
broker(bars(20, 500))
ok("too few minutes in the half hour (20 of 30): no average yet", f.expiry_average(2, DAY) is None)
broker(bars(28, 500))
ok("a quiet stock that missed two minutes still gets its average (asked after 3:36 pm)", f.expiry_average(2, DAY, now=datetime(2026, 12, 8, 15, 46)) is not None)
_late = bars(27, 0, base=26200.0, step=0.0)                      # the index stood at 26,200 for 27 minutes ...
_full = _late + [dict(b, close=26200.0 - 20 * (i + 1)) for i, b in enumerate(bars(3, 0, start=datetime(2026, 12, 8, 15, 27), base=26200.0, step=0.0))]   # ... and fell 60 points in the last three
broker(_late)
ok("an index at 3:31 pm with the last three minutes not yet in the broker's history: no average yet (it was taken as 26,200.00; the half hour's is 26,196.00)",
   f.expiry_average(1, DAY, now=datetime(2026, 12, 8, 15, 31, 5)) is None, str(f.expiry_average(1, DAY, now=datetime(2026, 12, 8, 15, 31, 5))))
broker(_full)
v = f.expiry_average(1, DAY, now=datetime(2026, 12, 8, 15, 32, 5))
ok("...a minute later the half hour is complete: 26,196.00", v is not None and abs(v - 26196.0) < 1e-6, str(v))
broker(_late)
ok("...and if the minutes never come, from 3:36 pm the 27 there are are used rather than waiting for ever", f.expiry_average(1, DAY, now=datetime(2026, 12, 8, 15, 36, 5)) is not None)
broker(bars(30, 500, start=datetime(2026, 12, 8, 14, 20)) + bars(30, 500, start=datetime(2026, 12, 7, 15, 0)))
ok("minutes outside 3:00-3:30 pm, or of another day, are not counted", f.expiry_average(2, DAY) is None)
broker(bars(30, 500, base=200.0, step=0.0) + bars(10, 500, start=datetime(2026, 12, 8, 15, 30), base=900.0, step=0.0))
v = f.expiry_average(2, DAY)
ok("the closing-auction minutes after 3:30 pm do not move the average", v is not None and abs(v - 200.0) < 1e-6, str(v))
f.token_valid_today = lambda: False
ok("no broker login today: no average (the contract then waits)", f.expiry_average(2, DAY) is None)
f.token_valid_today = lambda: True
ok("a contract the feed does not know: no average", f.expiry_average(99, DAY) is None)
print(f"\nTIMING {sum(res)} passed, {len(res) - sum(res)} failed")
sys.exit(0 if all(res) else 1)
