"""
Simulated feed: realistic-looking random-walk prices for NIFTY / BANKNIFTY / SENSEX
option chains + futures, and MCX futures/options. Used for development and demos.
"""
import asyncio
import math
import random
import time
from datetime import date, timedelta
from typing import List
from .base import PriceFeed, Instrument

random.seed(7)

INDICES = {  # name: (exchange for F&O, spot, strike step, lot size, annual vol)
    "NIFTY": ("NFO", 24300.0, 50, 75, 0.14),
    "BANKNIFTY": ("NFO", 52400.0, 100, 35, 0.18),
    "SENSEX": ("BFO", 79800.0, 100, 20, 0.14),
    # a few stock F&O underlyings for testing (real list comes from Zerodha when live)
    "RELIANCE": ("NFO", 1285.0, 10, 500, 0.25),
    "TCS": ("NFO", 4120.0, 20, 175, 0.22),
    "HDFCBANK": ("NFO", 1740.0, 10, 550, 0.24),
    "SBIN": ("NFO", 810.0, 5, 750, 0.30),
}
MCX = {  # name: (price, tick, lot, vol, strike step)
    "CRUDEOIL": (5800.0, 1.0, 100, 0.35, 50),
    "NATURALGAS": (260.0, 0.1, 1250, 0.60, 5),
    "GOLD": (76500.0, 1.0, 100, 0.14, 100),
    "GOLDM": (76500.0, 1.0, 10, 0.14, 100),
    "SILVER": (92000.0, 1.0, 30, 0.22, 250),
    "SILVERM": (92000.0, 1.0, 5, 0.22, 250),
    "COPPER": (820.0, 0.05, 2500, 0.20, 5),
    "ZINC": (280.0, 0.05, 5000, 0.20, 2.5),
    "ALUMINIUM": (240.0, 0.05, 5000, 0.18, 1),
}

CDS = {  # name: (price, tick, lot(units), vol, strike step)
    "USDINR": (84.60, 0.0025, 1000, 0.05, 0.25),
    "EURINR": (91.20, 0.0025, 1000, 0.07, 0.25),
    "GBPINR": (107.40, 0.0025, 1000, 0.08, 0.25),
    "JPYINR": (56.30, 0.0025, 1000, 0.09, 0.25),
}


def _n(x):  # standard normal cdf
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def bs(spot, strike, t_years, vol, kind, r=0.065):
    t = max(t_years, 1 / (365 * 24))
    d1 = (math.log(spot / strike) + (r + vol * vol / 2) * t) / (vol * math.sqrt(t))
    d2 = d1 - vol * math.sqrt(t)
    if kind == "CE":
        return spot * _n(d1) - strike * math.exp(-r * t) * _n(d2)
    return strike * math.exp(-r * t) * _n(-d2) - spot * _n(-d1)


def _weekly_expiries(weekday, n):
    today = date.today()
    d = today + timedelta((weekday - today.weekday()) % 7)
    return [d + timedelta(weeks=i) for i in range(n)]


def _month_end_expiry(months_ahead):
    today = date.today()
    y, m = today.year, today.month + months_ahead
    while m > 12:
        m -= 12; y += 1
    nxt_y, nxt_m = (y, m + 1) if m < 12 else (y + 1, 1)
    last = date(nxt_y, nxt_m, 1) - timedelta(days=1)
    while last.weekday() > 4:
        last -= timedelta(days=1)
    return last


def _sym(name, exp: date, strike=None, kind="FUT"):
    mon = exp.strftime("%b").upper()
    yy = exp.strftime("%y")
    if kind == "FUT":
        return f"{name}{yy}{mon}FUT"
    return f"{name}{yy}{mon}{int(strike) if strike == int(strike) else strike}{kind}"


class MockFeed(PriceFeed):
    name = "mock"

    def __init__(self):
        super().__init__()
        self.spot = {}
        self.vol = {}
        self._build()

    def _build(self):
        items: List[Instrument] = []
        tok = 100000
        # index spot
        for name, (exch, spot, step, lot, vol) in INDICES.items():
            self.spot[name] = spot
            self.vol[name] = vol
            tok += 1
            items.append(Instrument(tok, name, name, "NSE" if exch == "NFO" else "BSE",
                                    "INDICES", "EQ", "", 0, 1, 0.05))
            expiries = _weekly_expiries(1 if name == "NIFTY" else (3 if name == "BANKNIFTY" else 1), 3)
            expiries += [_month_end_expiry(1)]
            for exp in sorted(set(expiries)):
                e = exp.isoformat()
                tok += 1
                items.append(Instrument(tok, _sym(name, exp), name, exch, f"{exch}-FUT", "FUT", e, 0, lot, 0.05))
                atm = round(spot / step) * step
                for k in range(-25, 26):
                    strike = atm + k * step
                    for kind in ("CE", "PE"):
                        tok += 1
                        items.append(Instrument(tok, _sym(name, exp, strike, kind), name, exch,
                                                f"{exch}-OPT", kind, e, strike, lot, 0.05))
        # MCX
        for name, (price, tick, lot, vol, step) in MCX.items():
            self.spot[name] = price
            self.vol[name] = vol
            for mi in (0, 1, 2):
                exp = _month_end_expiry(mi) - timedelta(days=10)
                e = exp.isoformat()
                tok += 1
                items.append(Instrument(tok, _sym(name, exp), name, "MCX", "MCX-FUT", "FUT", e, 0, lot, tick, f"{lot} units"))
                if mi == 0 and name in ("CRUDEOIL", "NATURALGAS", "GOLD", "SILVER", "COPPER"):
                    atm = round(price / step) * step
                    for k in range(-12, 13):
                        strike = atm + k * step
                        for kind in ("CE", "PE"):
                            tok += 1
                            items.append(Instrument(tok, _sym(name, exp, strike, kind), name, "MCX",
                                                    "MCX-OPT", kind, e, strike, lot, tick, f"{lot} units"))
        # NSE currency derivatives (CDS): price per unit, lot = 1,000 units
        for name, (price, tick, lot, vol, step) in CDS.items():
            self.spot[name] = price
            self.vol[name] = vol
            for mi in (0, 1, 2):
                exp = _month_end_expiry(mi) - timedelta(days=2)
                e = exp.isoformat()
                tok += 1
                items.append(Instrument(tok, _sym(name, exp), name, "CDS", "CDS-FUT", "FUT", e, 0, lot, tick, f"{name[:3]} 1,000"))
                if mi == 0:
                    atm = round(price / step) * step
                    for k in range(-10, 11):
                        strike = round(atm + k * step, 4)
                        for kind in ("CE", "PE"):
                            tok += 1
                            items.append(Instrument(tok, _sym(name, exp, strike, kind), name, "CDS",
                                                    "CDS-OPT", kind, e, strike, lot, tick, f"{name[:3]} 1,000"))
        self.load_instruments(items)

    def _price(self, ins: Instrument) -> float:
        s = self.spot[ins.name]
        if ins.segment == "INDICES":
            return s
        exp = date.fromisoformat(ins.expiry)
        t = max((exp - date.today()).days + 0.3, 0.05) / 365
        if ins.instrument_type == "FUT":
            p = s * math.exp(0.065 * t)
        else:
            p = bs(s, ins.strike, t, self.vol[ins.name], ins.instrument_type)
            p += random.uniform(-0.3, 0.3) * ins.tick_size
        p = max(ins.tick_size, round(p / ins.tick_size) * ins.tick_size)
        return round(p, 2)

    expiry_avg: dict = {}  # tests: underlying token -> its 3:00-3:30 pm average on an expiry day (None = not known yet)

    @property
    def has_expiry_average(self):
        return bool(self.expiry_avg)

    def expiry_average(self, token, day):
        return self.expiry_avg.get(token)

    stamps_exchange_time = False   # tests switch this on: every simulated price then carries "xts" like the broker's
    unhealthy = False              # tests: the stream as a whole is behind

    def healthy(self, max_lag: float = 3.0) -> bool:
        return not self.unhealthy

    late: dict = {}        # tests: token -> seconds its streamed price is behind the exchange when it arrives
    no_quote = set()       # tests: contracts the source cannot quote fresh
    stale = set()          # tests: contracts whose stream has stopped (no new price until a fresh quote is asked for)

    def refresh_quote(self, token):
        p = self.prices.get(token)
        if not p or token in self.no_quote:
            return None
        self.stale.discard(token)
        if token in self.late:
            self.late_fetches = getattr(self, "late_fetches", 0) + 1
            return [{k: v for k, v in dict(p, ts=time.time(), src="fetched", **({"xts": time.time()} if self.stamps_exchange_time else {})).items() if k != "lag"}]
        return [dict(p, ts=time.time())]

    def candles(self, token, interval):
        ins = self.instruments.get(token)
        if not ins:
            return []
        step = {"1m": 60, "5m": 300, "15m": 900, "1h": 3600, "1d": 86400}.get(interval, 300)
        n = 300
        now = int(time.time()) // step * step
        p = self.ltp(token) or self._price(ins)
        rng = random.Random(token)
        out = []
        # walk backwards then reverse
        closes = [p]
        for _ in range(n - 1):
            closes.append(max(ins.tick_size, closes[-1] * math.exp(rng.gauss(0, 0.004 * math.sqrt(step / 300)))))
        closes.reverse()
        for i, c in enumerate(closes):
            o = closes[i - 1] if i else c
            h = max(o, c) * (1 + abs(rng.gauss(0, 0.002))); l = min(o, c) * (1 - abs(rng.gauss(0, 0.002)))
            out.append({"time": now - (n - 1 - i) * step, "open": round(o, 2), "high": round(h, 2), "low": round(l, 2),
                        "close": round(c, 2), "volume": rng.randint(100, 5000), "oi": 0})
        return out

    async def start(self, loop):
        await super().start(loop)
        self.connected = True
        self.status_msg = "simulated prices"
        asyncio.create_task(self._run())

    def disconnect(self):
        self.paused = True; self.connected = False; self.status_msg = "Live feed paused by master"

    def reconnect(self):
        self.restart_live(self.own_tokens())      # prices in memory are from before the pause
        self.paused = False; self.connected = True; self.status_msg = "simulated prices"; return True

    def status(self):
        s = super().status(); s["needs_login"] = False; s["paused"] = bool(getattr(self, "paused", False)); s["can_reconnect"] = not self.connected
        return s

    async def _run(self):
        while True:
            dt = 0.5
            if getattr(self, "paused", False):
                await asyncio.sleep(dt); continue
            for name in self.spot:
                vol = self.vol[name]
                step = vol * math.sqrt(dt / (252 * 6.25 * 3600))
                self.spot[name] *= math.exp(random.gauss(0, step))
            now = time.time()
            for t in list(self._refcount):
                ins = self.instruments.get(t)
                if ins is None or ins.name not in self.spot or t >= 5_000_000_000:
                    continue                      # crypto/forex tokens are priced by their own feeds
                if t in self.stale:
                    continue
                ltp = self._price(ins)
                prev = self.prices.get(t, {})
                close = prev.get("close") or ltp * (1 + random.uniform(-0.01, 0.01))
                # synthetic order book: liquid near ATM, wide/empty far OTM (to exercise liquidity rules)
                tick = ins.tick_size
                dist = 0
                if ins.instrument_type in ("CE", "PE"):
                    dist = abs(ins.strike - self.spot[ins.name]) / self.spot[ins.name]
                if dist > 0.09 and ins.exchange not in ("MCX", "CDS"):
                    bids, asks = [], []            # dead strike: no book at all
                elif dist > 0.06:
                    bids = [(round(ltp * 0.9, 2), ins.lot_size, 1)]; asks = [(round(ltp * 1.1, 2), ins.lot_size, 1)]
                else:
                    lots = ins.lot_size
                    bids = [(round(max(tick, ltp - tick * (i + 1)), 2), lots * random.randint(3, 40), random.randint(1, 30)) for i in range(5)]
                    asks = [(round(ltp + tick * (i + 1), 2), lots * random.randint(3, 40), random.randint(1, 30)) for i in range(5)]
                self._publish({"token": t, "ltp": ltp, "ts": now, "close": round(close, 2),
                               "change": round((ltp - close) / close * 100, 2) if close else 0,
                               "volume": prev.get("volume", random.randint(100, 50000)) + random.randint(0, 50),
                               "oi": prev.get("oi", random.randint(1000, 900000)),
                               **({"lag": self.late[t]} if t in self.late else {}),
                               **({"xts": now - self.late.get(t, 0.0)} if self.stamps_exchange_time else {}),
                               "bids": bids, "asks": asks, "bid": bids[0][0] if bids else None,
                               "open": round(close * 1.002, 2), "high": round(max(ltp, close) * 1.01, 2), "low": round(min(ltp, close) * 0.99, 2),
                               "tbq": sum(b[1] for b in bids), "tsq": sum(a[1] for a in asks),
                               "ask": asks[0][0] if asks else None, "ltt": now})
            await asyncio.sleep(dt)
