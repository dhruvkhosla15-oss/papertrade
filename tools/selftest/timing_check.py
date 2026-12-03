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
# The fresh price an order waits for (order guard, 2 Dec 2026), with the broker not answering (4 Dec 2026): six orders
# on six late contracts wait together; the broker's time-out is 0.6 s here (7 s in the real library). Every one of
# them must be told "try again" when the first request has failed, not ask the broker again one after the other
# (six time-outs in a row: the last order waited 62 s on the private copy), and the next order after that must get
# its price as soon as the broker answers again. The order door must also give this work its own workers.
import threading, time as _time
f.instruments.update({t: Instrument(t, f"FUT{t}", "T", "NFO", "NFO-FUT", "FUT", "2026-12-29", 0, 10, 0.05) for t in range(11, 17)})
_calls, _broken = [], [True]


def _quote(keys):
    _calls.append(list(keys))
    if _broken[0]:
        _time.sleep(0.6); raise TimeoutError("the broker did not answer")
    return {k: {"last_price": 100.0, "depth": {"buy": [{"price": 99.95, "quantity": 10, "orders": 1}], "sell": [{"price": 100.05, "quantity": 10, "orders": 1}]}} for k in keys}


f.kite = types.SimpleNamespace(quote=_quote)
_got, _t0 = {}, _time.time()
_ths = [threading.Thread(target=lambda t=t: _got.update({t: f.refresh_quote(t)})) for t in range(11, 17)]
[t.start() for t in _ths]; [t.join(30) for t in _ths]
_took = _time.time() - _t0
_broken[0] = False
_after = f.refresh_quote(11)
_main = (pathlib.Path(__file__).resolve().parents[2] / "app" / "main.py").read_text()
ok("fresh price with the broker not answering: six waiting orders are all told at once when the first request fails (not six time-outs in a row), "
   "the next order gets its price when the broker is back, and the order door and the charts keep this work off the shared workers",
   len(_got) == 6 and all(v is None for v in _got.values()) and _took < 2.5 and len(_calls) - 1 <= 2 and bool(_after) and _after[0]["ltp"] == 100.0
   and "run_in_executor(_fresh_pool, feed.refresh_quote, token)" in _main and "run_in_executor(None, feed.refresh_quote" not in _main
   and "run_in_executor(_chart_pool, feed.candles, token, interval)" in _main and "run_in_executor(None, feed.candles" not in _main,
   f"{len(_got)} answered in {_took:.1f} s with {len(_calls) - 1} broker requests; afterwards {_after}")
print(f"\nTIMING {sum(res)} passed, {len(res) - sum(res)} failed")
sys.exit(0 if all(res) else 1)
