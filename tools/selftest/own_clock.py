"""Private test copy only: the site on its own clock, so that a real midnight, a real month end or the real Sunday
cut-off can be crossed in a few minutes (PT_FAKE_NOW freezes the clock and does not move the weekly loop).
   PT_CLOCK_START=2026-11-30T23:47:00 python3 tools/selftest/own_clock.py app.main:app --port 8001
(India time the copy believes it is when it starts; the same environment as run.sh otherwise; inside isolated.sh.)
time.time and datetime are moved before the app is imported; the libraries are imported first so they keep the real
clock. The offset in seconds is written to <data folder>/clock_offset for the script that drives the copy.
Restart with a later PT_CLOCK_START to jump ahead; never go back on the same data folder. Known limits: crypto
option expiry times come from the stand-in exchange on the real clock; days jumped over have no day-start record.
Never used on the live site (nightly audit of 3 Dec 2026; the method of 21 and 26 Nov, kept at last)."""
import os, sys, time, datetime as _d
import sqlalchemy, sqlalchemy.orm, pydantic, openpyxl, fastapi, uvicorn, httpx, starlette, anyio     # noqa: before the clock moves
try:
    import pydantic.v1      # noqa: it subclasses date with a metaclass of its own; before the clock moves
except Exception:
    pass
_rt = time.time
start = _d.datetime.fromisoformat(os.environ["PT_CLOCK_START"]) - _d.timedelta(hours=5, minutes=30)     # as UTC
OFF = (start - _d.datetime(1970, 1, 1)).total_seconds() - _rt()
time.time = lambda: _rt() + OFF
open(os.path.join(os.environ.get("PT_DATA_DIR", "/tmp"), "clock_offset"), "w").write(str(OFF))
_RealDT, _RealD = _d.datetime, _d.date


class _MDT(type):
    def __instancecheck__(cls, obj):      # a value read back from the database is of the real class: it must still count
        return isinstance(obj, _RealDT)


class _MD(type):
    def __instancecheck__(cls, obj):
        return isinstance(obj, _RealD)


class DT(_RealDT, metaclass=_MDT):
    @classmethod
    def utcnow(cls):
        return cls.utcfromtimestamp(_rt() + OFF)

    @classmethod
    def now(cls, tz=None):
        return cls.fromtimestamp(_rt() + OFF, tz)

    @classmethod
    def today(cls):
        return cls.fromtimestamp(_rt() + OFF)


class D(_RealD, metaclass=_MD):
    @classmethod
    def today(cls):
        t = _RealDT.utcfromtimestamp(_rt() + OFF)
        return cls(t.year, t.month, t.day)


_d.datetime = DT; _d.date = D
sys.argv = ["uvicorn"] + sys.argv[1:]
uvicorn.main()
