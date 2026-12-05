"""
Order / position engine.

Rules
- MARKET orders fill against the live order book: BUY walks the asks, SELL walks the bids (avg price
  across levels, like a real market order). Rejected when the book is empty, the spread is too wide,
  depth is insufficient for the quantity, or the contract hasn't traded recently.
- LIMIT orders rest; a BUY fills when the best ask <= limit, a SELL when the best bid >= limit, at the limit price.
- SL orders (stop-loss market): BUY triggers when LTP >= trigger, SELL when LTP <= trigger; then fills like a market order.
- Quantities are always whole lots using the exchange lot size.
- Margin: long options block full premium; futures and short options block
  margin_pct% of notional (underlying LTP x qty). Blocked margin is released when the position closes.
- Positions are netted per contract (long + short -> flat). Realised P&L credits/debits the coin balance.
- At expiry the position is squared off at the last traded price and the balance settled.
"""
import asyncio
import json
import logging
import time
from datetime import datetime, timedelta, date
from typing import Optional

from sqlalchemy.orm import Session

from .db import SessionLocal, User, Order, Position, Trade, Ledger, get_setting
from . import watchdog as _wd
from .feed.base import PriceFeed
from .config import DEFAULT_MARGIN_PCT, DEFAULT_COMMISSION_PCT, MARKET_HOURS, ENFORCE_MARKET_HOURS, IST_OFFSET_HOURS

log = logging.getLogger("engine")


def _px_words(exchange: str, px: float) -> str:
    """A price in the words of a message to the user. Crypto is quoted in dollars and a forex / Global price is
    not an amount of rupees at all: both used to be written with the rupee sign ("BTCUSD at ₹73,909.50")."""
    if exchange == "CRYPTO":
        return f"${px:,.2f}"
    if exchange == "FOREX":
        return f"{px:,.5f}".rstrip("0").rstrip(".")
    return f"₹{px:,.2f}"


class EngineError(Exception):
    pass


def ist_now() -> datetime:
    import os
    fake = os.getenv("PT_FAKE_NOW")  # dev/test only: freeze the IST clock
    if fake:
        return datetime.fromisoformat(fake)
    return datetime.utcnow() + timedelta(hours=IST_OFFSET_HOURS)


# Intraday (MIS) auto square-off: minutes before the exchange close (broker RMS convention —
# equity F&O and MCX 10 min before close, currency derivatives 15 min before the 5 pm close).
SQUARE_OFF_MIN = {"NFO": 10, "BFO": 10, "MCX": 10, "CDS": 15}


class Engine:
    def __init__(self, feed: PriceFeed):
        self.feed = feed
        self.events: list = []            # (user_id, dict) to push to websockets
        self._event_cb = None
        self._lock = asyncio.Lock()
        feed.on_tick(self._on_tick)
        self._pending_tokens = set()
        self._pending_scheduled = set()   # tokens with a pending-order pass already queued
        self.causal_why = {}              # (user id, token) -> (time, how the order's price was vouched for), for the owner's note
        self._causal_kick = set()         # tokens whose waiting orders are looked at again in a second (price_after)
        # shadow book: paper fills consume depth until the live book changes
        # token -> {"sig": depth signature, "bids": {price: consumed_qty}, "asks": {price: consumed_qty}}
        self._consumed = {}
        self.week_hold = False            # True for the few seconds of the weekly cut-off: nothing may fill
        self._margin_level = {}           # user id -> 0 fine / 1 warned (margin low) / 2 below zero
        self._neg_since = {}              # user id -> time the Available Balance was first seen below zero
        self._unsettled_warned = set()    # positions already reported as impossible to settle (contract not listed)
        self._und_wait = {}               # underlying token -> first time a settlement found its price frozen
        self._und_pinned = set()          # underlyings this engine started streaming for a settlement
        self._basis = {}                  # future token -> its usual gap to the underlying (see fair_sample)
        self._fair_ut = {}; self._fair_pins = set(); self._fair_pre = set(); self._fair_pinned_at = 0.0
        self._fair_lag_max = 3.0; self._fair_lag_at = 0.0     # max_exchange_lag_sec as last read (fair_sample has no database session of its own)
        self._fair_first = {}             # stock future -> when the sampler first saw it streaming in this session
        self._exp_avg = {}                # (underlying token, expiry day) -> {"v": 3:00-3:30 pm average or None, "first", "last"}
        self._pins = set()                # contracts kept streaming because a position or a resting order needs their price

    def _pin(self, tokens):
        """Keep these contracts streaming: an open position or a resting order needs their live price.
        Once per contract, and only while it is needed (see release_pins). Before 18 Nov 2026 every fill and
        every resting order added one more stream that was never given back, so a contract stayed on the
        price socket until the next restart even after the order was cancelled: one account that rested and
        cancelled an order on every contract it could list left thousands of streams behind in a minute,
        at no cost, and a full socket means no prices for anybody else's new contracts."""
        new = [t for t in tokens if t and t not in self._pins and t in self.feed.instruments]
        if new:
            self._pins.update(new)
            self.feed.pin(new)

    def release_pins(self, db: Session) -> int:
        """Give back the streams of contracts that no open position and no resting order needs any more
        (their own price, or as the underlying an option is margined and settled against). Called once a
        minute under the engine lock. What users are looking at has its own streams and is not touched."""
        need, und_of = set(), {}
        for p in db.query(Position).filter_by(is_closed=False).all():
            need.add(p.token)
            ins = self.feed.instruments.get(p.token)
            if ins is not None:
                if ins.name not in und_of:
                    und_of[ins.name] = self.feed.index_token_for(ins.name)
                if und_of[ins.name]:
                    need.add(und_of[ins.name])
        for (tok,) in db.query(Order.token).filter_by(status="OPEN").distinct().all():
            need.add(tok)
        gone = [t for t in self._pins if t not in need]
        for t in gone:
            self._pins.discard(t); self._und_pinned.discard(t); self._und_wait.pop(t, None)
        if gone:
            self.feed.unsubscribe(gone)
        # ...and make sure everything that IS needed is streaming: a contract list that arrived late (crypto
        # exchange or broker not reachable when the site started) could not be asked for at the start
        self._pin(list(need))
        return len(gone)

    def set_event_callback(self, cb):
        self._event_cb = cb

    def _emit(self, user_id: int, event: dict):
        if self._event_cb:
            self._event_cb(user_id, event)

    # ---- helpers -------------------------------------------------------------
    def commission_pct(self, db: Session, exchange: str = None) -> float:
        if exchange == "FOREX":
            from .config import DEFAULT_COMMISSION_PCT_FOREX
            v = get_setting(db, "commission_pct_FOREX")
            return float(v) if v not in (None, "") else DEFAULT_COMMISSION_PCT_FOREX
        v = get_setting(db, "commission_pct")
        return float(v) if v not in (None, "") else DEFAULT_COMMISSION_PCT

    def commission_terms(self, db: Session, ins) -> tuple:
        """(% of traded value, flat coins per executed order) for this contract.
        Forex / Global and crypto keep their plain percentage. On NSE, BSE, MCX and Currency the master
        can add a flat fee per order and a separate percentage for options (charged on premium), so the
        cost of trading looks like a real broker's contract note. Unset = the plain percentage, as before."""
        ex = ins.exchange
        if ex == "FOREX":
            return self.commission_pct(db, "FOREX"), 0.0
        pct = self.commission_pct(db)
        flat = 0.0
        if ex == "CRYPTO":
            v = get_setting(db, "commission_pct_CRYPTO")
            if v not in (None, ""):
                try:
                    pct = max(0.0, float(v))
                except ValueError:
                    pass
        if ex == "MCX" and ins.instrument_type not in ("CE", "PE"):      # MCX futures: their own percentage
            from .config import DEFAULT_COMMISSION_PCT_MCX
            v = get_setting(db, "commission_pct_MCX")
            try:
                pct = max(0.0, float(v)) if v not in (None, "") else DEFAULT_COMMISSION_PCT_MCX
            except ValueError:
                pct = DEFAULT_COMMISSION_PCT_MCX
        if ex in ("NFO", "BFO", "MCX", "CDS"):
            try:
                flat = max(0.0, float(get_setting(db, "commission_flat") or 0))
            except ValueError:
                flat = 0.0
            if ins.instrument_type in ("CE", "PE"):
                v = get_setting(db, "commission_pct_options")
                if v not in (None, ""):
                    try:
                        pct = max(0.0, float(v))
                    except ValueError:
                        pass
        return pct, flat

    def commission(self, db: Session, ins, price: float, qty: int) -> float:
        pct, flat = self.commission_terms(db, ins)
        return round(price * qty * self.vf(ins) * pct / 100.0 + flat, 2)

    def commission_label(self, db: Session, ins) -> str:
        pct, flat = self.commission_terms(db, ins)
        return f"{pct:g}%" + (f" + ₹{flat:g} per order" if flat else "")

    def margin_pct(self, db: Session, exchange: str, name: str = "") -> float:
        from .feed.base import kind_of
        from .config import MCX_GROUPS
        key = "STK" if (name and kind_of(exchange, name) == "stock") else exchange
        if exchange == "MCX" and name and name in MCX_GROUPS:
            key = MCX_GROUPS[name]             # per-commodity rate (silver, gold, crude, gas, metals)
        v = get_setting(db, f"margin_pct_{key}")
        if v:
            return float(v)
        if key in DEFAULT_MARGIN_PCT:
            return DEFAULT_MARGIN_PCT[key]
        v = get_setting(db, f"margin_pct_{exchange}")
        return float(v) if v else DEFAULT_MARGIN_PCT.get(exchange, 12.0)

    def mcx_option_factor(self, db: Session) -> float:
        from .config import DEFAULT_MCX_OPTION_FACTOR
        v = get_setting(db, "mcx_option_factor")
        return float(v) if v else DEFAULT_MCX_OPTION_FACTOR

    def vf(self, ins) -> float:
        """Rupee value of a 1.0 price move per unit qty (1.0 for NSE/BSE/MCX; contract size x USDINR for crypto)."""
        f = getattr(self.feed, "value_factor", None)
        return f(ins) if f else 1.0

    def pvf(self, p) -> Optional[float]:
        """Rupee factor for valuing an open position. Normally the contract's own (vf). A crypto or forex /
        Global contract can be missing from the contract list for a while (the site restarted while that
        exchange could not be reached): its factor is then not 1 (BTC: about 0.1, a dollar pair: about 94),
        and valuing the position as if it were showed a loss ten times too big and squared off the
        account's other positions (found 19 Nov 2026). Then: the factor last seen for this position
        (kept with its closing price, weekly.remember_marks), or None = unknown, do not value it."""
        ins = self.feed.instruments.get(p.token)
        if ins is not None:
            return self.vf(ins)
        if p.exchange in ("CRYPTO", "FOREX"):
            v = getattr(p, "last_vf", None)
            return float(v) if v and v > 0 else None
        return 1.0

    @staticmethod
    def _closed_text(exchange: str) -> str:
        """The refusal a user reads when a market is shut: its everyday name and when it opens again."""
        name = {"NFO": "NSE", "BFO": "BSE", "MCX": "MCX", "CDS": "Currency", "FOREX": "Forex", "CRYPTO": "Crypto"}.get(exchange, exchange)
        try:
            from .market_calendar import status, ist_now
            o = datetime.fromisoformat(status(exchange)["opens_at"])
            day = "today" if o.date() == ist_now().date() else "on " + o.strftime("%A")
            return f"The {name} market is closed right now — it opens again {day} at {o.strftime('%I:%M %p').lstrip('0').lower()}"
        except Exception:
            return f"The {name} market is closed right now"

    def market_open(self, exchange: str) -> bool:
        if not ENFORCE_MARKET_HOURS:
            return True
        from .market_calendar import is_open
        return is_open(exchange)

    def expired(self, ins=None, exchange: str = None, expiry: str = None, now: datetime = None) -> bool:
        """True once a contract has reached its expiry moment: the exchange's own settlement time where
        the feed publishes it (crypto options: 5:30 pm IST), otherwise the session close on the expiry
        date. From that moment the contract is settled and nothing may trade on it — its last quotes
        are history, and holding it any longer would be option time nobody paid for."""
        expiry = expiry if expiry is not None else (ins.expiry if ins else "")
        exchange = exchange or (ins.exchange if ins else "")
        if not expiry:
            return False
        n = now or ist_now()
        at = getattr(ins, "expiry_at", 0) if ins else 0
        if at:
            return (n - timedelta(hours=IST_OFFSET_HOURS) - datetime(1970, 1, 1)).total_seconds() >= at
        from .market_calendar import expiry_time_str
        from .feed.base import kind_of
        today = n.date().isoformat()
        idx = bool(ins is not None and exchange in ("NFO", "BFO") and kind_of(exchange, ins.name) == "index")
        return expiry < today or (expiry == today and n.strftime("%H:%M") >= expiry_time_str(exchange, n.date(), index=idx))

    def tradable_now(self, ins) -> bool:
        """Exchange calendar plus the contract's own timetable (Global contracts have daily breaks and
        holidays inside the 24x5 week). Nothing may fill — resting orders, stops, square-offs, margin
        calls — while the contract itself is shut: its last quote is stale, not a price."""
        if not ins or not self.market_open(ins.exchange) or self.expired(ins):
            return False
        fx = getattr(self.feed, "forex", None)
        if fx and ins.token in getattr(fx, "items", {}):
            try:
                return bool(fx.market_open(ins.token)[0])
            except Exception:
                return True
        return True

    @staticmethod
    def max_lots(ins) -> int:
        """The most lots one order may carry."""
        return max(500, ins.pos_limit // max(ins.lot_size, 1)) if ins.pos_limit else 500

    def rupee_known(self, ins) -> bool:
        """False while a crypto / forex / Global contract has no rupee value per point (its conversion rate
        is missing). Nothing may fill then: a fill would book a profit or loss of zero and block a margin
        of zero, whatever the price did (tried 20 Nov 2026 with the rate taken away by hand: a stop-loss
        closed a losing position at a loss of 0.00 and two resting orders opened positions with no margin).
        New orders are refused in that state anyway; this is for resting orders and the automatic closes."""
        try:
            return self.vf(ins) > 0
        except Exception:
            return False

    MAX_OPEN_CONTRACTS = 200    # different contracts one account may hold positions or resting orders on at the same time
    MAX_RESTING_ORDERS = 500    # pending (limit / stop-loss) orders one account may have resting at the same time
    resting_cap_for: dict = {}  # account number -> a lower limit; only the daily check sets it, for its own test account

    OPEN_SETTLE_SECS = 2.0      # a price counts as this session's only when it arrived this long after the opening

    def session_opened(self, ins) -> Optional[float]:
        """When the session this contract is trading in began (epoch seconds), or None for a market that
        has no opening (crypto, the middle of the forex week) or when exchange hours are not enforced.
        NSE / BSE / MCX / Currency open every morning, forex on Monday morning, a Global contract after its
        daily break, the weekend or a holiday. A price that reached us before that moment is the LAST
        session's: the feed hands it out again to anyone who starts looking at the contract before the
        opening, so it can look only seconds old. See place_order."""
        if not ENFORCE_MARKET_HOURS or ins is None:
            return None
        from datetime import time as _time
        from .market_calendar import _sessions
        n = ist_now()
        opened = None
        try:
            for o, c in _sessions(ins.exchange, n.date())[0]:
                if o <= n.time() <= c and o != _time(0, 0):
                    opened = time.time() - (n - datetime.combine(n.date(), o)).total_seconds()
        except Exception:
            opened = None
        fx = getattr(self.feed, "forex", None)
        if fx is not None and ins.token in getattr(fx, "items", {}) and hasattr(fx, "opened_at"):
            try:
                own = fx.opened_at(ins.token)
            except Exception:
                own = None
            if own is not None and (opened is None or own > opened):
                opened = own
        return opened

    def session_price(self, ins) -> bool:
        """True when the price in memory for this contract belongs to the session it is trading in now (or the
        market has no opening). False in the first moments after an opening, until its first price arrives:
        what is in memory then is the book the last session closed with, or a stray quote from the time the
        market was shut. Orders placed by users have waited for that first price since 17 Nov 2026; the
        automatic closes (margin shortfall, margin call, intraday square-off) and resting orders did not:
        an account that was short of margin at Friday's close was squared off on Monday at 9:15:00 against
        Friday's book, whatever Monday opened at (found 20 Nov 2026)."""
        opened = self.session_opened(ins)
        if opened is None:
            return True
        return ((self.feed.prices.get(ins.token) or {}).get("ts") or 0) >= opened + self.OPEN_SETTLE_SECS

    def feed_delivering(self, ins) -> bool:
        """True when the price in memory for this contract is being delivered right now: its price feed is
        connected, has not gone silent, and a price has arrived since the contract's streaming last
        (re)started. False while that feed is down, silent, or has only just come back: what is in memory
        then is the price from before the outage. Orders placed by users have been refused in that state
        since 16 Nov 2026; the automatic closes (margin shortfall, margin call, intraday square-off) were
        not. With the NSE feed down and the real market 3% lower, an account that ran short of margin on
        its crypto position had a NIFTY lot "squared off" at the price from before the outage, 54,945
        coins better than any real close, and an intraday position was squared off at that old price at
        3:30 pm (found 21 Nov 2026). They now wait until prices are arriving again."""
        return self.feed_up(ins) and bool(self.feed.live(ins.token))

    def feed_up(self, ins) -> bool:
        """True when the price feed this contract belongs to is connected and has not gone silent."""
        tok = ins.token
        cry = getattr(self.feed, "crypto", None)
        fx = getattr(self.feed, "forex", None)
        if cry is not None and tok in getattr(cry, "items", {}):
            return bool(cry.connected) and not getattr(cry, "quiet", lambda: False)()
        if fx is not None and tok in getattr(fx, "items", {}):
            return bool(fx.connected) and not getattr(fx, "quiet", lambda: False)()
        return bool(self.feed.connected)

    # ---- liquidity / order book ------------------------------------------------
    THIN_EXCHANGES = ("NFO", "BFO", "MCX", "CDS")
    # Order guard (owner's decision, 2 Dec 2026): key -> (environment override, default, lowest, highest).
    # The owner changes them on the Settings page; 0 switches a rule off.
    GUARD = {"order_delay_sec": ("PT_ORDER_DELAY_SEC", 1.5, 0.0, 10.0),        # every order waits this long before its fill
             "fresh_price_sec": ("PT_FRESH_PRICE_SEC", 3.0, 0.0, 60.0),        # no fill on a price older than this
             "order_gap_sec": ("PT_ORDER_GAP_SEC", 1.0, 0.0, 10.0),            # one order per account per this long
             "fut_max_spread_pct": ("PT_FUT_MAX_SPREAD_PCT", 0.15, 0.0, 5.0),  # new futures position: widest buy/sell gap
             "fut_max_trade_age_sec": ("PT_FUT_MAX_TRADE_AGE_SEC", 120.0, 0.0, 3600.0),   # ... and last trade at most this old
             "market_slippage_pct": ("PT_MARKET_SLIPPAGE_PCT", 0.02, 0.0, 1.0),   # market fills: this much worse than the book
             "min_hold_sec": ("PT_MIN_HOLD_SEC", 60.0, 0.0, 3600.0),   # a position cannot be reduced or closed sooner than this
             # a streamed price that reached us more than this long after the exchange stamped it is not filled on:
             # a fresh one is fetched first (4 Dec 2026). 0 = off.
             "max_exchange_lag_sec": ("PT_MAX_EXCHANGE_LAG_SEC", 3.0, 0.0, 60.0),
             # owner's decisions of 4 Dec 2026 (see fair_fill and slip below). 0 = off.
             "stock_fut_slippage_pct": ("PT_STOCK_FUT_SLIPPAGE_PCT", 0.10, 0.0, 1.0),   # market slippage on STOCK futures
             "fair_gap_pct": ("PT_FAIR_GAP_PCT", 0.05, 0.0, 5.0),
             # stock futures only (5 Dec 2026): a new position needs a gap this narrow and a trade this recent. 0 = off.
             "stock_fut_max_spread_pct": ("PT_STOCK_FUT_MAX_SPREAD_PCT", 0.05, 0.0, 5.0),
             "stock_fut_max_trade_age_sec": ("PT_STOCK_FUT_MAX_TRADE_AGE_SEC", 30.0, 0.0, 3600.0),
             # 5 Dec 2026, see price_after(): how long an order waits, after its ordinary wait, for a price the
             # exchange stamped after the order arrived. 0 = the rule is off.
             "causal_wait_sec": ("PT_CAUSAL_WAIT_SEC", 2.5, 0.0, 30.0)}   # a future is filled at its fair price when the book is this far behind its underlying

    def hold_left(self, db: Session, user, token: int, cur: int):
        """Minimum holding time (owner's decision, 2 Dec 2026): a position may be reduced or closed by its user only
        min_hold_sec after it was last opened or added to. Returns (seconds still to wait, time of that trade) or
        (0, None). Any market. The automatic square-off, the expiry settlement and a Master's Square off never wait."""
        if not cur:
            return 0, None
        from .probe import is_probe
        if is_probe(getattr(user, "username", "") or ""):
            return 0, None
        need = self.guard_settings(db)["min_hold_sec"]
        if need <= 0 or not self.hold_started():
            return 0, None
        t = (db.query(Trade.created_at).filter_by(user_id=user.id, token=token, side="BUY" if cur > 0 else "SELL")
             .order_by(Trade.id.desc()).first())
        if not t or not t[0]:
            return 0, None
        left = need - (datetime.utcnow() - t[0]).total_seconds()
        return (left, t[0]) if left > 0 else (0, None)

    HOLD_FROM = "2026-12-03T08:00"      # India time. First set for Monday 7 Dec; the owner moved it to the next morning (decided 2 Dec 2026)

    def hold_started(self) -> bool:
        """The holding-time rule begins at HOLD_FROM (PT_MIN_HOLD_FROM overrides), when every user is told about it."""
        import os
        try:
            start = datetime.fromisoformat(os.environ.get("PT_MIN_HOLD_FROM") or self.HOLD_FROM)
        except ValueError:
            start = datetime.fromisoformat(self.HOLD_FROM)
        return datetime.utcnow() + timedelta(hours=5, minutes=30) >= start

    def hold_text(self, left: float, opened: datetime, need: float) -> str:
        ist = lambda d: (d + timedelta(hours=5, minutes=30)).strftime("%I:%M:%S %p").lstrip("0").lower()
        secs = max(1, int(left + 0.999))
        return (f"You opened this position at {ist(opened)}. It can be reduced or closed from {ist(opened + timedelta(seconds=need))} "
                f"— {secs} second{'s' if secs != 1 else ''} to go. Every position is held for at least {int(need)} seconds")

    @staticmethod
    def is_stock_future(ins) -> bool:
        from .feed.base import kind_of
        return bool(ins is not None and getattr(ins, "instrument_type", None) == "FUT" and ins.exchange in ("NFO", "BFO")
                    and kind_of(ins.exchange, getattr(ins, "name", "") or "") == "stock")

    # ---- fair price of a future (owner's decision, 4 Dec 2026) ------------------------------------------------
    # A stock future follows its stock, but few people trade it, so its book can stand still for seconds after the
    # stock has jumped. A trader watched the stock and bought the future at the old price (87%, then 59% wins with
    # every other rule in force). On the exchange that price is gone in milliseconds; here it could still be hit.
    # Now: for every NSE / BSE STOCK future the usual gap between the future and its stock is remembered (a slow
    # average of the last few minutes, for the buying and the selling side). At a fill the future's fair price is
    # worked out from the underlying's price of that moment; if the book is more than fair_gap_pct behind it, the
    # order is filled at the fair price, never at the better, older one. A limit order whose limit the fair
    # price has left keeps waiting. In a calm market the two prices are the same and nothing changes.
    # Not for index futures (liquid, and they lead the index), MCX / Currency (no underlying quote), options, the
    # automatic square-off or the expiry settlement.
    FAIR_TAU = 120.0          # seconds: how slowly the usual gap follows the market
    FAIR_WARM = 20            # samples (about 20 s) before a contract's usual gap is trusted
    FAIR_SPOT_AGE = 5.0       # the underlying's price may be this old
    FAIR_MAX_PCT = 3.0        # a gap wider than this is a data fault, not a market move: not used

    def _fair_underlying(self, ins):
        if not self.is_stock_future(ins):
            return None       # stock futures only: an index future is liquid and usually moves BEFORE its index
        ut = self._fair_ut.get(ins.token)
        if ut is None:
            ut = self._fair_ut[ins.token] = self._fair_spot_of(ins.name)
        return ut if ut > 0 else None

    def _fair_spot_of(self, name: str) -> int:
        """The stock's own price line for a stock future of this name (-1: it has none). Found with ONE walk through
        the contract list for all names together. Until 5 Dec 2026 the feed was asked once per stock future, and
        each answer walked the whole contract list (the stocks stand at its end): about 700 walks of about 90,000
        contracts in one go, at the first sample after every start or morning contract load — some two seconds in
        which the site answered nobody. The answer is the same as before: the first price line of that name."""
        src = self.feed.instruments
        memo = getattr(self, "_fair_spots", None)
        if memo is None or memo[0] is not src or memo[1] != len(src):
            m = {}
            for i in list(src.values()):
                if i.segment == "INDICES":
                    m.setdefault(i.name, i.token)
            memo = self._fair_spots = (src, len(src), m)
        return memo[2].get(name, -1)

    def fair_sample(self):
        """Once a second: remember each streamed future's usual gap to its underlying, and keep the underlyings
        (and, with the broker feed, every stock's nearest future) streaming so that the gap is known before
        anybody orders."""
        import math
        now = time.time()
        if now - self._fair_pinned_at > 600:
            self._fair_pinned_at = now
            try:
                self._fair_prepin()
            except Exception:
                log.exception("fair price: pinning")
        if now - self._fair_lag_at > 30:
            self._fair_lag_at = now
            _db = SessionLocal()
            try:
                self._fair_lag_max = self.guard_settings(_db)["max_exchange_lag_sec"]
            except Exception:
                pass
            finally:
                _db.close()
        want = set()
        for tok in list(self.feed._refcount):
            ins = self.feed.instruments.get(tok)
            ut = self._fair_underlying(ins)
            if ut is None:
                continue
            want.add(ut)
            if self.market_open(ins.exchange):
                self._fair_first.setdefault(tok, now)
            else:
                self._fair_first.pop(tok, None)        # counted again from the next opening
            if ut not in self._fair_pins:
                continue                       # pinned below; sampled from the next second on
            ft, st = self.feed.prices.get(tok), self.feed.prices.get(ut)
            if not ft or not st or not ft.get("bid") or not ft.get("ask") or not st.get("ltp"):
                continue
            if now - (st.get("ts") or 0) > self.FAIR_SPOT_AGE or not self.market_open(ins.exchange):
                continue
            if self._fair_late(ft) or self._fair_late(st):
                continue                       # a price that reached us late says nothing about the gap of this moment
            spot = st["ltp"]
            a, b = (ft["ask"] - spot) / spot, (ft["bid"] - spot) / spot
            if abs(a) > self.FAIR_MAX_PCT / 100 or abs(b) > self.FAIR_MAX_PCT / 100 or a < b:
                continue
            rec = self._basis.get(tok)
            if rec is None or now - rec["t"] > 900:
                self._basis[tok] = {"a": a, "b": b, "n": 1, "t": now}
                continue
            k = 1.0 - math.exp(-min(now - rec["t"], 10.0) / self.FAIR_TAU)
            rec["a"] += (a - rec["a"]) * k; rec["b"] += (b - rec["b"]) * k
            rec["n"] += 1; rec["t"] = now
        for tok in [t for t in self._fair_first if t not in self.feed._refcount]:
            self._fair_first.pop(tok, None)
        for ut in want - self._fair_pins:
            self.feed.subscribe([ut]); self._fair_pins.add(ut)
        for ut in list(self._fair_pins - want):
            self.feed.unsubscribe([ut]); self._fair_pins.discard(ut)

    def _fair_prepin(self):
        """With the broker feed: keep every underlying's nearest NSE / BSE future streaming, so its usual gap is
        known before the first order in it (a contract opened seconds ago would have none)."""
        import os
        on = os.environ.get("PT_FAIR_PREPIN", "1" if getattr(self.feed, "has_expiry_average", False) is True else "0") == "1"
        near = {}
        if on:
            today = ist_now().date().isoformat()
            for ins in self.feed.instruments.values():
                if ins.instrument_type == "FUT" and ins.exchange in ("NFO", "BFO") and ins.expiry and ins.expiry >= today \
                        and self._fair_underlying(ins) is not None:
                    cur = near.get((ins.exchange, ins.name))
                    if cur is None or ins.expiry < cur.expiry:
                        near[(ins.exchange, ins.name)] = ins
        want = {i.token for i in near.values()}
        for t in want - self._fair_pre:
            self.feed.subscribe([t])
        for t in self._fair_pre - want:
            self.feed.unsubscribe([t])
        self._fair_pre = want

    async def fair_loop(self):
        from . import watchdog as _wd
        while True:
            await asyncio.sleep(1.0)
            try:
                _wd.beat("fairprice")
                self.fair_sample()
            except Exception:
                log.exception("fair price sample")

    # ---- a fill only on a price born after the order (owner's decision, 5 Dec 2026) -------------------------
    # "Build it so that nobody can cheat us when we are behind the price feed; I would rather reject a scrip that
    # is behind." Every rule before this judged a price by its AGE. But whoever watches a faster screen acts on
    # what the exchange did BEFORE he pressed; a price that is merely 'recent' can still be from before that.
    # So an order (and a waiting order) is filled only on a price the exchange itself stamped at or after the
    # moment the order reached us: whatever he saw is then already in the price he gets. If the contract sends
    # nothing new for causal_wait_sec, that means its market has not changed — but only if the stream as a whole
    # is proven on time over that wait (feed.healthy); then the standing price is the current one and is used.
    # If the stream is behind, nobody can say what the price is, and the order is refused: "not available for
    # trading at the moment". Feeds without exchange stamps (simulated prices, crypto, forex) are not covered.
    def price_after(self, tick, t0: float, max_late: float, waited: float = 0.0, wait_s: float = 0.0):
        """(ok, reason). ok: this price may fill an order that arrived at epoch t0."""
        if not getattr(self.feed, "stamps_exchange_time", False) or wait_s <= 0:
            return True, ""
        tick = tick or {}
        late = max_late > 0 and (tick.get("lag") or 0) > max_late
        if tick.get("xts") and tick["xts"] >= t0 and not late:
            return True, "after"
        if waited >= wait_s and not late and self.feed.healthy(max_late or 3.0):
            return True, "unchanged"
        return False, ""

    @staticmethod
    def _epoch(dt) -> float:
        return (dt - datetime(1970, 1, 1)).total_seconds() if dt is not None else 0.0

    def _fair_late(self, tick, mx: float = None) -> bool:
        """True for a price that reached us more than max_exchange_lag_sec behind the exchange (found 5 Dec 2026).
        The stock's price was used for the fair price however late it had arrived: with the future's book on time
        and the stock's price 10 s behind, a buyer was filled 0.39% ABOVE the book (1,285.88 for an offer of
        1,280.85) on a price the stock had already left. Such a price is not used: the book price stands."""
        mx = self._fair_lag_max if mx is None else mx
        return mx > 0 and ((tick or {}).get("lag") or 0) > mx

    def fair_price(self, db: Session, ins, side: str):
        """The future's fair price for this side at this moment, or None when it cannot be said (no underlying
        quote, the usual gap not yet known, the underlying's price too old, the rule switched off)."""
        gap = self.guard_settings(db)["fair_gap_pct"]
        ut = self._fair_underlying(ins)
        if gap <= 0 or ut is None:
            return None
        rec, st = self._basis.get(ins.token), self.feed.prices.get(ut)
        now = time.time()
        if not rec or rec["n"] < self.FAIR_WARM or now - rec["t"] > 120 or not st or not st.get("ltp") \
                or now - (st.get("ts") or 0) > self.FAIR_SPOT_AGE \
                or self._fair_late(st, self.guard_settings(db)["max_exchange_lag_sec"]):
            return None
        return st["ltp"] * (1 + (rec["a"] if side == "BUY" else rec["b"]))

    FAIR_WAIT = 30.0          # seconds a new position waits at most for a contract's usual gap to be learnt

    def fair_unknown(self, db: Session, user, ins) -> bool:
        """True while the fair-price rule is on for this stock future but its usual gap is not known yet: the
        contract began streaming (or its session opened, or the site started) less than FAIR_WARM samples ago.
        In those seconds an order fell back to the book price, so the rule could be walked round by ordering a
        contract nobody had been watching, or right after the opening bell or a restart (+2,252 coins on one lot
        where the same order on a watched contract lost 1,544; found 5 Dec 2026). Bounded by FAIR_WAIT: a contract
        whose stock sends no price at all is traded on its book as before."""
        from .probe import is_probe
        if is_probe(getattr(user, "username", "") or "") or self.guard_settings(db)["fair_gap_pct"] <= 0 \
                or self._fair_underlying(ins) is None:
            return False
        rec = self._basis.get(ins.token)
        now = time.time()
        if rec and rec["n"] >= self.FAIR_WARM and now - rec["t"] <= 120:
            return False
        first = self._fair_first.get(ins.token)
        if first is None:      # streaming, the sampler (once a second) has not come round to it yet
            return ins.token in getattr(self.feed, "_refcount", {}) and self.market_open(ins.exchange)
        return now - first < self.FAIR_WAIT

    def fair_fill(self, db: Session, user, ins, side: str, px: float):
        """(price, text for the owner's note). The book price `px`, or the fair price when the book is more than
        fair_gap_pct better for the user than its underlying allows."""
        if px is None:
            return px, ""
        from .probe import is_probe
        if is_probe(getattr(user, "username", "") or ""):
            return px, ""
        fair = self.fair_price(db, ins, side)
        if fair is None:
            return px, ""
        gap = self.guard_settings(db)["fair_gap_pct"]
        diff = (fair - px) / px * 100 if side == "BUY" else (px - fair) / px * 100      # > 0: the book is behind, in the user's favour
        if diff <= gap or diff > self.FAIR_MAX_PCT:
            return px, ""
        new = round(fair, 2)
        spot = (self.feed.prices.get(self._fair_underlying(ins)) or {}).get("ltp")
        return new, f"; fair price: book {px:.2f} → {new:.2f} (underlying {spot:g}, book {diff:.2f}% behind)"

    def slip(self, db: Session, user, ins, side: str, px: float, limit: float = None):
        """Slippage on a user's market fill (owner's decision, 2 Dec 2026). Our book is a snapshot: a real market
        order of this size would move the price and lose a little to the queue, ours did not, and a quick scalper
        lived on that difference. A buy is filled market_slippage_pct % above the book price, a sell that much
        below, on NSE / BSE / MCX / Currency. A limit order the market has reached carries it too, but is never
        filled worse than its own limit. Not applied to the automatic square-off or the expiry settlement, nor to
        the daily check's accounts.
        Returns (price, text for the order's note)."""
        if ins.exchange not in self.THIN_EXCHANGES or px is None:
            return px, ""
        from .probe import is_probe
        if is_probe(getattr(user, "username", "") or ""):
            return px, ""
        g = self.guard_settings(db)
        pct = g["market_slippage_pct"]
        if self.is_stock_future(ins) and g["stock_fut_slippage_pct"] > 0:
            # Owner's decision, 4 Dec 2026: stock futures are thinly traded, and a trader lived on buying them the
            # moment their stock had moved. Their market orders carry a wider slippage than index contracts.
            pct = g["stock_fut_slippage_pct"]
        if pct <= 0:
            return px, ""
        nd = 4 if ins.exchange == "CDS" else 2
        new = round(px * (1 + pct / 100.0) if side == "BUY" else px * (1 - pct / 100.0), nd)
        if limit:
            new = min(new, limit) if side == "BUY" else max(new, limit)
        new = max(new, ins.tick_size or 0.01)
        if abs(new - px) < 10 ** -nd / 2:
            return px, ""
        return new, f"; market slippage {pct:g}%: {px:.{nd}f} → {new:.{nd}f}"     # to the paisa, as the fill price beside it ("{px:g}" wrote 24351.15 → 24356.02 as "24351.2 → 24356")

    def guard_settings(self, db: Session) -> dict:
        import os
        out = {}
        for k, (env, dflt, lo, hi) in self.GUARD.items():
            try:
                v = float(get_setting(db, k, os.environ.get(env, str(dflt))) or 0)
            except (TypeError, ValueError):
                v = dflt
            out[k] = max(lo, min(hi, v))
        return out

    def thin_futures_check(self, db: Session, ins):
        """Owner's decision of 2 Dec 2026: a NEW futures position (or adding to one) on NSE / BSE / MCX / Currency
        is refused while the contract is too thin to price fairly — the gap between the best buying and selling
        price is wider than fut_max_spread_pct, or nobody has traded it for fut_max_trade_age_sec seconds (GUARD above).
        A trader had been scalping thin stock futures (BOSCH, POWERINDIA) on quotes that the exchange had
        already moved past. Exits, stop-losses and the automatic square-off are never refused by this."""
        if ins.instrument_type != "FUT" or ins.exchange not in self.THIN_EXCHANGES or not self.market_open(ins.exchange):
            return
        tick = self.feed.prices.get(ins.token) or {}
        g = self.guard_settings(db)
        max_spread, max_age = g["fut_max_spread_pct"], g["fut_max_trade_age_sec"]
        bid, ask = tick.get("bid"), tick.get("ask")
        if self.is_stock_future(ins):
            # Owner's decision, 5 Dec 2026 ("don't offer contracts that are viable to frontrunning ... I don't want
            # to be gamed, period"): a STOCK future takes a new position only while it is trading like a liquid
            # contract — a much narrower gap between buying and selling price and a more recent trade than other
            # futures need. The trader's fills were at a median gap of 0.095%; 52 of his 63 were wider than 0.05%.
            # The refusal does not quote the figures.
            s_spread, s_age = g["stock_fut_max_spread_pct"], g["stock_fut_max_trade_age_sec"]
            ltt = tick.get("ltt")
            if (s_spread > 0 and bid and ask and ask > bid and (ask - bid) / ((ask + bid) / 2) * 100 > s_spread) \
                    or (s_age > 0 and ltt and time.time() - ltt > s_age):
                raise EngineError("Thin liquidity alert: this contract is not trading actively right now. Try again in a moment, "
                                  "or choose a more active contract. You can always exit what you hold")
        if max_spread > 0 and bid and ask and ask > bid:
            spread = (ask - bid) / ((ask + bid) / 2) * 100
            if spread > max_spread:
                raise EngineError(f"Thin liquidity alert: the gap between the buying price {bid:g} and the selling price {ask:g} is "
                                  f"{spread:.2f}%, wider than the {max_spread:g}% allowed for a new futures position. Try again in a moment, "
                                  "or choose a more active contract. You can always exit what you hold")
        ltt = tick.get("ltt")
        if max_age > 0 and ltt and time.time() - ltt > max_age:
            raise EngineError("Thin liquidity alert: this contract is not trading actively right now. Try again in a moment, "
                              "or choose a more active contract. You can always exit what you hold")

    def liquidity_settings(self, db: Session):
        on = (get_setting(db, "liquidity_check", "true") or "true").lower() == "true"
        self._mark_at_book = on
        spread = float(get_setting(db, "max_spread_pct", "0") or 0)   # 0 = no spread limit (real-market mode)
        stale = int(get_setting(db, "stale_minutes", "0") or 0)        # 0 = no staleness check
        return on, spread, stale

    def book_fill(self, db: Session, ins, side: str, qty: int, limit_price: float = None):
        """Price an order against the order book. Returns (avg_price, note, filled_qty) or raises EngineError.
        With limit_price, only book levels at or better than the limit are used (a LIMIT order that has
        become marketable), so a limit order is bounded by visible depth exactly like a market order."""
        tick = self.feed.prices.get(ins.token) or {}
        on, max_spread, stale_min = self.liquidity_settings(db)
        ltp = tick.get("ltp")
        if ltp is None:
            raise EngineError("No live price for this contract")
        self._last_take = None
        if not on:
            return ltp, "", qty
        bids, asks = tick.get("bids") or [], tick.get("asks") or []
        if side == "BUY" and not asks:
            raise EngineError("Nobody is selling this contract right now — try again in a moment, or choose a more actively traded contract")
        if side == "SELL" and not bids:
            raise EngineError("Nobody is buying this contract right now — try again in a moment, or choose a more actively traded contract")
        if bids and asks:
            mid = (bids[0][0] + asks[0][0]) / 2
            spread_pct = (asks[0][0] - bids[0][0]) / mid * 100 if mid else 0
            if max_spread > 0 and spread_pct > max_spread:
                raise EngineError(f"Too little trading in this contract right now: the gap between the buying price {bids[0][0]} and the selling price {asks[0][0]} is {spread_pct:.1f}%, more than the {max_spread:g}% allowed — try again later, or choose a more actively traded contract")
        ltt = tick.get("ltt")
        if stale_min > 0 and ltt and time.time() - ltt > stale_min * 60 and self.market_open(ins.exchange):
            raise EngineError(f"Nobody has traded this contract for {int((time.time() - ltt) // 60)} minutes — try again later, or choose a more actively traded contract")
        # --- shadow book: subtract quantity already consumed by paper fills since this book snapshot ---
        sig = (tuple((x[0], x[1]) for x in bids), tuple((x[0], x[1]) for x in asks))
        sh = self._consumed.get(ins.token)
        if not sh or sh["sig"] != sig:
            # New snapshot. Levels that are *unchanged* (same price, same quantity) are the same resting
            # orders as before, so what paper fills already took from them stays taken — otherwise a thin
            # book that merely ticks at the top could be hit again and again at the same four 1-lot bids.
            old = sh or {"sig": ((), ()), "bids": {}, "asks": {}}
            keep = {}
            for key, old_side, new_side in (("bids", old["sig"][0], sig[0]), ("asks", old["sig"][1], sig[1])):
                new_set = set(new_side)
                keep[key] = {p: q for p, q in old[key].items()
                             if any(lvl[0] == p and lvl in new_set for lvl in old_side)}
            sh = {"sig": sig, "bids": keep["bids"], "asks": keep["asks"]}
            self._consumed[ins.token] = sh
        side_key = "asks" if side == "BUY" else "bids"
        raw_levels = asks if side == "BUY" else bids
        levels = []
        for lvl in raw_levels:
            if limit_price is not None and ((side == "BUY" and lvl[0] > limit_price + 1e-9) or
                                            (side == "SELL" and lvl[0] < limit_price - 1e-9)):
                continue
            left = lvl[1] - sh[side_key].get(lvl[0], 0)
            if left > 0:
                levels.append((lvl[0], left))
        if not levels and limit_price is not None:
            raise EngineError("limit not marketable")
        if not levels:
            raise EngineError(f"Nothing left to {'buy' if side == 'BUY' else 'sell into'} at the moment — the "
                              f"{'offers' if side == 'BUY' else 'bids'} on the screen have already been taken; wait a moment for new ones")
        remaining, cost = qty, 0.0
        for lvl in levels:
            price, avail = lvl[0], lvl[1]
            take = min(remaining, avail)
            cost += take * price
            remaining -= take
            if remaining <= 0:
                break
        filled = qty - remaining
        # whole lots only (like the exchange)
        filled = (filled // ins.lot_size) * ins.lot_size
        if filled <= 0:
            raise EngineError("Less than one lot is on offer in this contract right now — try again in a moment")
        if filled < qty:
            # recompute cost for the lots we can actually fill
            remaining, cost = filled, 0.0
            for lvl in levels:
                take = min(remaining, lvl[1]); cost += take * lvl[0]; remaining -= take
                if remaining <= 0: break
        # record what this fill consumed so the next order (any user) can't take the same quantity again
        remaining = filled
        taken = []
        for price, avail in levels:
            take = min(remaining, avail)
            if take > 0:
                sh[side_key][price] = sh[side_key].get(price, 0) + take
                taken.append((price, take))
            remaining -= take
            if remaining <= 0:
                break
        self._last_take = (ins.token, side_key, taken)   # released again if the order is then rejected
        avg = round(cost / filled, 6)          # exact average of the levels hit (as on a real contract note)
        if limit_price is not None:
            avg = min(avg, limit_price) if side == "BUY" else max(avg, limit_price)
        if (side == "BUY" and avg < levels[0][0] - 1e-9) or (side == "SELL" and avg > levels[0][0] + 1e-9):
            log.error("FILL ANOMALY %s %s qty=%s filled=%s cost=%s avg=%s levels=%s raw=%s consumed=%s tick=%s",
                      ins.symbol, side, qty, filled, cost, avg, levels[:3], raw_levels[:3], sh[side_key], ins.tick_size)
        px_s = lambda v: (f"{v:.5f}".rstrip("0").rstrip(".") if v < 1000 else f"{v:.2f}")
        b = px_s(levels[0][0]) if side == "SELL" else (px_s(bids[0][0]) if bids else "—")
        a = px_s(levels[0][0]) if side == "BUY" else (px_s(asks[0][0]) if asks else "—")
        note = f"matched vs book: bid {b} / ask {a}"
        if abs(avg - levels[0][0]) > ins.tick_size / 2:
            note += ", filled across levels"
        if filled < qty:
            note += f"; partial: {filled // ins.lot_size}/{qty // ins.lot_size} lots filled, rest cancelled (no more depth)"
        return round(avg, 6), note, filled

    def required_margin(self, db: Session, ins, side: str, qty: int, price: float, leverage: float = None) -> float:
        vf = self.vf(ins)
        if ins.instrument_type in ("CE", "PE") and side == "BUY":
            return round(price * qty * vf, 2)
        if ins.instrument_type in ("CE", "PE"):
            und_tok = self.feed.index_token_for(ins.name)
            und = self.feed.ltp(und_tok) if und_tok else None
            if und is None:
                und = ins.strike
        else:
            und = price            # a future is margined on its own price (a far month trades at its own level)
        # Delta margins options like perpetuals: initial_margin % of the underlying notional (0.5% for
        # BTC/ETH = 200x) plus the option's mark price for sellers; liquidation is decided on the mark.
        pct = ins.init_margin_pct or self.margin_pct(db, ins.exchange, ins.name)
        if ins.exchange == "MCX" and ins.instrument_type in ("CE", "PE"):
            pct *= self.mcx_option_factor(db)
        if leverage and leverage > 0 and ins.leverage_options:
            pct = max(pct, 100.0 / leverage)      # trader chose less leverage than the contract allows
        m = und * qty * pct / 100.0
        if ins.instrument_type in ("CE", "PE"):
            m += price * qty  # short option: margin + premium received as collateral
        return round(m * vf, 2)

    def mark_price(self, token: int, qty: int) -> Optional[float]:
        """Liquidation value: longs marked at best bid, shorts at best ask. Falls back to LTP if
        liquidity checks are off or the book side is empty."""
        t = self.feed.prices.get(token)
        if not t:
            return None
        if getattr(self, "_mark_at_book", True):
            if qty > 0 and t.get("bid") is not None:
                return t["bid"]
            if qty < 0 and t.get("ask") is not None:
                return t["ask"]
        return t.get("ltp")

    def value_price(self, p: Position) -> Optional[float]:
        """What an open position is valued at on the screens and in Available Balance: the live exit-side
        price, or, when the feed has nothing at all for the contract (site restarted while that exchange is
        shut: night, weekend, feed not logged in), the last price that was seen for it. Without this a
        restart over the weekend would show every open position at zero P&L."""
        if p.last_mark is not None and self.at_close_price(p):
            return p.last_mark
        if p.last_mark is not None and self.awaiting_first_price(p):
            return p.last_mark
        mk = self.mark_price(p.token, p.qty)
        if mk is None and p.last_mark is not None and not self.feed.prices.get(p.token):
            return p.last_mark
        return mk

    def awaiting_first_price(self, p: Position) -> bool:
        """True in the first moments after a market opens, until the day's first price for this contract
        arrives. What is in memory then is the book the last session closed with, or a stray quote from the
        time the market was shut, so the position stays on its closing price until the new session's first
        price (owner's decision, 21 Nov 2026: P&L at the close is the P&L until the market really prices
        again; a stray weekend quote squared off two crude lots in the test)."""
        ins = self.feed.instruments.get(p.token)
        if ins is None:
            return False
        try:
            return self.session_opened(ins) is not None and not self.session_price(ins)
        except Exception:
            return False

    def at_close_price(self, p: Position) -> bool:
        """True while the contract's market is shut. From the close until it reopens a position is valued at
        ONE price everywhere (screens, Available Balance, reports, the weekly settlement): the price it was
        valued at when the market closed. So the P&L at the close is the P&L all night and all weekend,
        restart or not, whatever stray quotes arrive while the exchange is shut."""
        ins = self.feed.instruments.get(p.token)
        if ins is None:                    # contract list not loaded (feed not logged in): go by the exchange's hours
            return not self.market_open(p.exchange)
        return not self.tradable_now(ins)

    @staticmethod
    def _bought_option(p: Position, ins) -> bool:
        """True for a BOUGHT option. Normally told from the contract. While a market's contract list is not
        loaded (every night after a restart until the day's price-feed login, and all weekend) the contract
        is not known, and a bought option was then treated like a future: its running loss, already paid
        for with the premium, was counted against Available Balance a second time and half its premium was
        added to the maintenance requirement. An account holding bought NIFTY calls at a loss and a crypto
        position went from +115,019 to -113,101 Available at a restart and had 843 BTC lots squared off
        with the charge (found 21 Nov 2026). Then: told from the position's own symbol, as the weekly
        cut-off already does."""
        if not p.qty or p.qty < 0:
            return False
        if ins is not None:
            return ins.instrument_type in ("CE", "PE")
        sym = (p.symbol or "").upper()
        if p.exchange == "CRYPTO":
            return sym.startswith(("C-", "P-"))
        return p.exchange in ("NFO", "BFO", "MCX", "CDS") and sym.endswith(("CE", "PE"))

    def _position(self, db: Session, user_id: int, token: int) -> Optional[Position]:
        return (db.query(Position).filter_by(user_id=user_id, token=token, is_closed=False)
                .order_by(Position.id.desc()).first())

    def _ledger(self, db: Session, user: User, amount: float, kind: str, note: str = ""):
        user.balance = round(user.balance + amount, 2)
        db.add(Ledger(user_id=user.id, amount=round(amount, 2), balance_after=user.balance, kind=kind, note=note))

    def funds(self, db: Session, user: User) -> dict:
        used = sum((p.margin_blocked or 0.0) for p in db.query(Position).filter_by(user_id=user.id, is_closed=False))
        used += sum((o.margin_blocked or 0.0) for o in db.query(Order).filter_by(user_id=user.id, status="OPEN"))
        unreal = 0.0
        unreal_m = 0.0        # the part that counts against Available Balance
        for p in db.query(Position).filter_by(user_id=user.id, is_closed=False):
            mk = self.value_price(p)
            pf = self.pvf(p) if mk is not None else None
            if mk is not None and pf is not None:
                ins = self.feed.instruments.get(p.token)
                u = (mk - p.avg_price) * p.qty * pf
                unreal += u
                # A BOUGHT option's whole premium is already blocked as its margin, so normally it can never
                # lose more than that: its running loss does not eat into Available Balance a second time.
                # Not so once it has been carried over a weekly cut-off at a profit: the profit was paid out,
                # the option now stands in the books at the week-close price, and it can lose all of that
                # while only the original premium is blocked. Whatever it loses beyond the blocked premium
                # counts like any other running loss (for an option never carried this is always zero).
                if self._bought_option(p, ins):
                    unreal_m += min(0.0, u + (p.margin_blocked or 0.0))
                else:
                    unreal_m += u
        # realised today (IST calendar day) net of commission, from the ledger
        from datetime import datetime, timedelta
        day_start = datetime.combine(ist_now().date(), datetime.min.time()) - timedelta(hours=5, minutes=30)
        realised_today = sum(l.amount for l in db.query(Ledger).filter(
            Ledger.user_id == user.id, Ledger.created_at >= day_start,
            Ledger.kind.in_(["REALISED_PNL", "COMMISSION", "EXPIRY_SETTLEMENT"])))
        maint = self.maintenance(db, user)
        from .config import MARGIN_WARN_SHARE
        avail = round(user.balance + min(0.0, unreal_m) - used, 2)
        return {"balance": round(user.balance, 2), "used_margin": round(used, 2),
                "available": avail, "unrealised": round(unreal, 2),
                "realised_today": round(realised_today, 2), "equity": round(user.balance + unreal, 2),
                "maintenance": round(maint, 2),
                "margin_warn": bool(used > 0 and 0 <= avail < used * MARGIN_WARN_SHARE),
                "margin_short": bool(used > 0 and avail < 0)}

    def maintenance(self, db: Session, user: User) -> float:
        """Maintenance requirement across open positions: exchange % of notional where published
        (Delta), otherwise MAINT_SHARE of the margin blocked. Long options need none (premium paid)."""
        from .config import MAINT_SHARE
        total = 0.0
        for p in db.query(Position).filter_by(user_id=user.id, is_closed=False):
            ins = self.feed.instruments.get(p.token)
            if self._bought_option(p, ins):
                continue
            if ins and ins.maint_margin_pct:
                und_tok = self.feed.index_token_for(ins.name)
                und = (self.feed.ltp(und_tok) if und_tok else None) or self.mark_price(p.token, p.qty) or p.avg_price
                m = abs(p.qty) * und * ins.maint_margin_pct / 100.0
                if ins.instrument_type in ("CE", "PE"):
                    # short option: Delta adds the current mark price of the option (buy-back cost)
                    mk = self.mark_price(p.token, p.qty) or self.feed.ltp(p.token) or p.avg_price
                    m += abs(p.qty) * mk
                total += m * self.vf(ins)
            else:
                total += p.margin_blocked * MAINT_SHARE
        return total

    # ---- orders ----------------------------------------------------------------
    def place_order(self, db: Session, user: User, token: int, side: str, lots: int,
                    order_type: str = "MARKET", limit_price: float = None, trigger_price: float = None,
                    leverage: float = None, validity: str = "DAY", product: str = None, forced: bool = False) -> Order:
        ins = self.feed.instruments.get(token)
        if not ins or ins.segment == "INDICES":
            raise EngineError("This contract cannot be traded — it may have expired or been taken off the list. Choose another one in the Market tab")
        if not user.is_active:
            raise EngineError("Account is frozen")
        if getattr(user, "is_sub", False):      # his balance is the stock of coins he hands to his users, never trading money
            raise EngineError("A master account cannot trade")
        import math
        for _v in (limit_price, trigger_price, leverage):
            if _v is not None and not math.isfinite(_v):
                raise EngineError("Price and leverage must be ordinary numbers")
        side = side.upper(); order_type = order_type.upper()
        if self.week_hold:
            raise EngineError("Weekly settlement is running — please try again in a few seconds")
        if side not in ("BUY", "SELL"):
            raise EngineError("side must be BUY or SELL")
        if order_type not in ("MARKET", "LIMIT", "SL"):
            raise EngineError("order_type must be MARKET, LIMIT or SL")
        validity = (validity or "DAY").upper()
        if validity not in ("DAY", "GTT"):
            raise EngineError("validity must be DAY or GTT")
        if product is None:
            # exits inherit the position's product; fresh orders default to overnight
            pcur = self._position(db, user.id, token)
            product = pcur.product if (pcur and pcur.qty) else "NRML"
        product = product.upper()
        if product not in ("MIS", "NRML"):
            raise EngineError("product must be MIS (intraday) or NRML (overnight)")
        if ins.exchange in ("CRYPTO", "FOREX") and product == "MIS":
            raise EngineError("Intraday product is not available on 24-hour markets — use Overnight")
        pcur = self._position(db, user.id, token)
        if pcur and pcur.qty and (pcur.product or "NRML") != product and ((pcur.qty > 0) == (side == "BUY")):
            held = "Intraday" if (pcur.product or "NRML") == "MIS" else "Overnight"
            raise EngineError(f"You already hold {ins.symbol} as {held} — add to it as {held}, or exit it first")
        max_lots = self.max_lots(ins)
        if lots < 1 or lots > max_lots:
            raise EngineError(f"Enter a number of lots between 1 and {max_lots}")
        # Trading access: a segment that is not activated on the account takes no NEW exposure. Reducing or
        # closing what is already held is always allowed (the auto square-off and expiry never come here).
        from . import access as _access
        _cur = pcur.qty if pcur else 0
        _signed = lots * ins.lot_size * (1 if side == "BUY" else -1)
        _opening = not (_cur and (_cur > 0) != (_signed > 0) and abs(_signed) <= abs(_cur))
        if order_type == "MARKET" and not forced and _cur and (_cur > 0) != (_signed > 0):
            # (a stop-loss or a target may be placed at once; it waits out the holding time before it can fill)
            _left, _at = self.hold_left(db, user, token, _cur)
            if _left > 0:
                raise EngineError(self.hold_text(_left, _at, self.guard_settings(db)["min_hold_sec"]))
        if _opening and product == "MIS" and not forced and self.intraday_shut(ins, self._hold_need(db, user)):
            raise EngineError("Intraday orders are closed for today — intraday positions are squared off at this time. "
                              "Place the order as Overnight, or as Intraday in the next session")
        if _opening:
            _access.options_flat_check(self, db, user)
            _no = _access.refusal(db, user, ins)
            if _no:
                raise EngineError(_no)
        if not _cur and not db.query(Order.id).filter_by(user_id=user.id, token=token, status="OPEN").first():
            # A contract this account has neither a position nor a resting order on. Each such contract has
            # to be kept on the price socket for as long as the position or the order lives, and the socket
            # holds 3,000 for everybody: one account resting a tiny order on every contract it could list
            # filled it for a few coins of margin (18 Nov 2026). Nobody trades this many at once by hand.
            held = ({t for (t,) in db.query(Position.token).filter_by(user_id=user.id, is_closed=False)}
                    | {t for (t,) in db.query(Order.token).filter_by(user_id=user.id, status="OPEN")})
            if len(held) >= self.MAX_OPEN_CONTRACTS:
                raise EngineError(f"You already have positions or pending orders on {len(held)} different contracts — "
                                  "close or cancel some before opening another")
        if order_type != "MARKET":
            # Every resting order is looked at on each price of its contract and counted again for every
            # new order of its account, all inside the one queue that every user's orders go through. One
            # account that rested some 4,500 orders on one contract (168,000 coins of margin, given back on
            # cancel) and kept sending more made every click of every user take 0.4 to 2.7 seconds
            # (19 Nov 2026). Nobody places this many by hand: 200 contracts with a stop and a target each
            # are 400.
            cap = self.resting_cap_for.get(user.id, self.MAX_RESTING_ORDERS)
            resting = db.query(Order.id).filter_by(user_id=user.id, status="OPEN").count()
            if resting >= cap:
                raise EngineError(f"You already have {resting} pending orders — cancel some before placing another")
        if not self.market_open(ins.exchange):
            raise EngineError(self._closed_text(ins.exchange))
        if self.expired(ins):
            raise EngineError("This contract has expired — choose a later one in the Market tab. Open positions in it are settled automatically")
        if _opening and order_type != "SL":      # a stop-loss entry fills later, on a price of its own
            self.thin_futures_check(db, ins)
        if _opening and order_type == "MARKET" and not forced and self.fair_unknown(db, user, ins):
            # wording: the owner's, 5 Dec 2026 (it must not read as a fault of the platform)
            raise EngineError("Loading the latest price for this contract. Please try again in a few seconds")
        cry = getattr(self.feed, "crypto", None)
        # A feed that is connected but has gone silent is as good as down: its prices stand still while
        # the real market moves (see quiet() in the feeds).
        if cry and token in cry.items and (not cry.connected or getattr(cry, "quiet", lambda: False)()):
            raise EngineError("Crypto live prices are offline right now — trading is paused until the feed is back")
        if cry and token in cry.items and not cry.fx_ready():
            raise EngineError("Waiting for the ₹ conversion rate — crypto trading resumes in a moment")
        fx = getattr(self.feed, "forex", None)
        if not ((cry and token in cry.items) or (fx and token in fx.items)) and not self.feed.connected:
            # NSE / BSE / MCX / Currency. The order screen already refuses while this feed is down; the Exit
            # button did not, and closed the position at the frozen price from before the outage: a user who
            # could see elsewhere that the market had moved against him got out at the old price
            # (loophole of 16 Nov 2026).
            raise EngineError("Live prices are offline right now — trading is paused until the feed is back")
        if fx and token in fx.items:
            if not fx.connected or getattr(fx, "quiet", lambda: False)():
                raise EngineError("Forex prices are offline right now — trading is paused until the feed is back")
            if not fx.fx_ready(ins):
                raise EngineError("Waiting for the rupee conversion rate for this pair — try again in a moment")
            is_open, opens = fx.market_open(token)
            if not is_open:
                raise EngineError(f"This market is closed right now — it reopens {opens}")
        ltp = self.feed.ltp(token)
        if ltp is None or (self.feed.tick_age(token) or 0) > 300:
            # Not yet subscribed / stale. Subscribe and ask client to retry.
            self.feed.pin([token])
            if not self.feed.connected:
                raise EngineError("Live prices are offline right now — trading is paused until the feed is back")
            raise EngineError("No live price yet for this contract — try again in a second")
        if not self.feed.live(token):
            # Nobody is streaming this contract, so the price in memory is frozen at the moment the last
            # viewer left. Filling against it would let a user wait for the market to move and then trade
            # at the old price. (The order endpoint starts the stream and waits for a new price first.)
            raise EngineError("No live price yet for this contract — try again in a second")
        _opened = self.session_opened(ins)
        if _opened is not None and ((self.feed.prices.get(token) or {}).get("ts") or 0) < _opened + self.OPEN_SETTLE_SECS:
            # The market has only just opened and no price of the new session has arrived for this contract
            # yet: what is in memory is the book the last session closed with (it can look fresh, because
            # the feed sends it again to whoever starts looking at the contract before the opening). On a
            # morning that opens higher, a buy in the first instant was filled at yesterday's closing offer
            # and sold seconds later at the new price (loophole of 17 Nov 2026). Wait for the first price.
            raise EngineError("No live price yet for this contract — the market has just opened, try again in a second")
        if order_type == "LIMIT" and (limit_price is None or limit_price <= 0):
            raise EngineError("Enter a limit price for a Limit order")
        if order_type == "SL" and (trigger_price is None or trigger_price <= 0):
            raise EngineError("Enter a trigger price for a Stop-loss order")
        if order_type == "SL" and ltp:
            # Like the exchange: a sell SL must trigger below the market, a buy SL above it. A trigger on
            # the wrong side would fire instantly as a market order — not what a stop is for.
            if side == "SELL" and trigger_price >= ltp:
                raise EngineError(f"Stop-loss SELL trigger ({trigger_price:g}) must be below the last price ({ltp:g})")
            if side == "BUY" and trigger_price <= ltp:
                raise EngineError(f"Stop-loss BUY trigger ({trigger_price:g}) must be above the last price ({ltp:g})")

        qty = lots * ins.lot_size
        from .config import FREEZE_QTY
        fz = FREEZE_QTY.get(ins.name) if ins.exchange in ("NFO", "BFO") else None
        if fz and qty > fz:
            raise EngineError(f"Too many lots for one order: {ins.name} takes at most {fz // ins.lot_size} lots per order — split it into smaller orders")
        if ins.pos_limit:
            pos = self._position(db, user.id, token)
            cur = pos.qty if pos else 0
            new = cur + (qty if side == "BUY" else -qty)
            if abs(new) > ins.pos_limit and abs(new) > abs(cur):
                raise EngineError(f"Exceeds the exchange position limit of {ins.pos_limit:,} contracts for {ins.symbol}")
        if ins.price_band_pct:
            # band measured from the touch (best bid/ask), never from a stale last trade
            ref = limit_price if order_type == "LIMIT" else trigger_price if order_type == "SL" else None
            tk = self.feed.prices.get(token) or {}
            anchor = (tk.get("ask") if side == "BUY" else tk.get("bid")) or ltp
            lo = min(tk.get("bid") or anchor, anchor) * (1 - ins.price_band_pct / 100)
            hi = max(tk.get("ask") or anchor, anchor) * (1 + ins.price_band_pct / 100)
            if ref and anchor and not (lo <= ref <= hi):
                raise EngineError(f"This price is too far from the market: the exchange only takes prices within {ins.price_band_pct:g}% of the current price ({anchor}) — choose a price nearer to it")
        if leverage is not None:
            if not ins.leverage_options:
                leverage = None
            else:
                mx = max(ins.leverage_options)
                if not (1 <= leverage <= mx):
                    raise EngineError(f"Leverage must be between 1x and {mx:g}x for this contract")
                leverage = round(float(leverage), 2)
        order = Order(user_id=user.id, token=token, symbol=ins.symbol, exchange=ins.exchange, side=side,
                      order_type=order_type, lots=lots, qty=qty, limit_price=limit_price,
                      trigger_price=trigger_price, status="OPEN", leverage=leverage,
                      validity=validity, product=product)
        db.add(order)
        db.flush()

        if order_type == "MARKET":
            try:
                px, note, filled = self.book_fill(db, ins, side, qty)
            except EngineError as err:
                order.status = "REJECTED"; order.reason = str(err)
                db.commit()
                self._emit(user.id, {"type": "order", "order": self.order_dict(order)})
                raise
            if filled < qty:
                order.qty = filled; order.lots = filled // ins.lot_size
            px, _fv = self.fair_fill(db, user, ins, side, px)
            px, _sl = self.slip(db, user, ins, side, px)
            note = (note or "") + _fv + _sl
            if _sl:
                # owner's panel only (a user never sees anything after the slippage mark): how old the price was
                _tk = self.feed.prices.get(ins.token) or {}
                if _tk.get("ts"):
                    note += f"; price {max(0.0, time.time() - _tk['ts']):.1f}s old"
                    _cw = self.causal_why.pop((user.id, ins.token), None)
                    if _cw and time.time() - _cw[0] < 5:
                        note += {"after": ", born after the order", "unchanged": ", unchanged since the order with the stream on time",
                                 "fetched": ", fetched after the order"}.get(_cw[1], "")
                    if len(self.causal_why) > 2000:
                        self.causal_why.clear()
                    if _tk.get("src") == "fetched":
                        note += ", fetched fresh"
                    elif _tk.get("lag") is not None:
                        note += f", {_tk['lag']:.1f}s behind the exchange on arrival"
            self._fill(db, user, order, px)
            if note and order.status == "FILLED":
                order.reason = note
            if order.status == "FILLED":
                order.fill_price = px  # the counterparty price (with the market slippage), never LTP
        else:
            # reserve margin for the opening part so user can't over-commit
            ref_price = limit_price if order_type == "LIMIT" else ltp
            need = self._opening_margin(db, user, ins, side, qty, ref_price, leverage)
            f = self.funds(db, user)
            # (an order that only closes what is held needs nothing: it is taken also while Available Balance is
            # below zero. Until 21 Nov 2026 a stop-loss or target for one's own position was refused then with
            # "Insufficient coins: need ₹0.00", just when the position most needed its stop.)
            if need > 1e-6 and need > f["available"] + 1e-6:
                order.status = "REJECTED"; order.reason = f"Insufficient coins: need ₹{need:,.2f}, available ₹{f['available']:,.2f}"
            else:
                order.margin_blocked = need
                self._pin([token])
                self._pending_tokens.add(token)
        db.commit()
        self._emit(user.id, {"type": "order", "order": self.order_dict(order)})
        if order.status == "REJECTED":
            raise EngineError(order.reason)
        return order

    def _opening_margin(self, db, user, ins, side, qty, price, leverage=None) -> float:
        """Margin needed for the part of this order that opens new exposure (netting against existing)."""
        pos = self._position(db, user.id, ins.token)
        cur = pos.qty if pos else 0
        signed = qty if side == "BUY" else -qty
        new = cur + signed
        if cur == 0 or (cur > 0) == (signed > 0):
            opening = qty
        else:
            opening = max(0, abs(new)) if (new > 0) != (cur > 0) else 0
        if opening == 0:
            return 0.0
        return self.required_margin(db, ins, side, opening, price, leverage)

    def cancel_order(self, db: Session, user: User, order_id: int):
        o = db.query(Order).filter_by(id=order_id, user_id=user.id).first()
        if not o or o.status != "OPEN":
            raise EngineError("This order is no longer open — it was already filled or cancelled")
        o.status = "CANCELLED"; o.margin_blocked = 0.0
        db.commit()
        self._emit(user.id, {"type": "order", "order": self.order_dict(o)})

    def cancel_pending_for(self, db: Session, user: User, token: int) -> int:
        """Cancel resting LIMIT/SL orders on a contract (used when a position is exited from the
        Positions screen, so a leftover stop-loss can't silently open a fresh position)."""
        n = 0
        for o in db.query(Order).filter_by(user_id=user.id, token=token, status="OPEN").all():
            o.status = "CANCELLED"; o.margin_blocked = 0.0; o.reason = "Cancelled — position exited"
            n += 1
            self._emit(user.id, {"type": "order", "order": self.order_dict(o)})
        if n:
            db.commit()
        return n

    def _release_take(self):
        """Give back depth consumed by a book_fill whose order was rejected afterwards (e.g. no margin),
        so a user with no coins can't block a thin contract for everyone else."""
        lt = getattr(self, "_last_take", None)
        self._last_take = None
        if not lt:
            return
        token, side_key, taken = lt
        sh = self._consumed.get(token)
        if not sh:
            return
        for price, take in taken:
            left = sh[side_key].get(price, 0) - take
            if left > 0:
                sh[side_key][price] = left
            else:
                sh[side_key].pop(price, None)

    def _fill(self, db: Session, user: User, order: Order, price: float):
        ins = self.feed.instruments[order.token]
        qty = order.qty
        signed = qty if order.side == "BUY" else -qty
        pos = self._position(db, user.id, order.token)
        reserved = order.margin_blocked or 0.0  # pending reservation, replaced by position margin below
        order.margin_blocked = 0.0

        cur = pos.qty if pos else 0
        new = cur + signed
        realised = 0.0

        # margin check on the opening part
        if cur == 0 or (cur > 0) == (signed > 0):
            opening_qty = qty
        else:
            opening_qty = abs(new) if (new != 0 and (new > 0) != (cur > 0)) else 0
        need = self.required_margin(db, ins, order.side, opening_qty, price, order.leverage) if opening_qty else 0.0
        vf = self.vf(ins)
        comm = self.commission(db, ins, price, qty)
        db.flush()
        f = self.funds(db, user)  # reservation already zeroed above, so not double counted
        avail = f["available"]
        # a trade that only reduces exposure is always allowed (commission is still charged; the
        # balance may go negative, like a broker's debit balance after a square-off)
        if opening_qty and need + comm > avail + 1e-6:
            order.status = "REJECTED"
            order.reason = f"Insufficient coins: need ₹{need + comm:,.2f} (incl. ₹{comm:,.2f} commission), available ₹{avail:,.2f}"
            self._release_take()
            return

        if pos is None:
            pos = Position(user_id=user.id, token=order.token, symbol=ins.symbol, exchange=ins.exchange,
                           lot_size=ins.lot_size, qty=0, avg_price=0.0, expiry=ins.expiry,
                           product=order.product or "NRML")
            db.add(pos); db.flush()
        if cur == 0:
            pos.product = order.product or "NRML"
            pos.entry_avg = None; pos.carried_week = None

        if cur == 0 or (cur > 0) == (signed > 0):
            # adding to position
            total = abs(cur) + qty
            if pos.carried_week and pos.entry_avg is not None:
                # a carried position: the user's own average blends the same way as the carried price,
                # so what earlier weeks settled on it, (avg - entry) x qty, stays exactly the same
                pos.entry_avg = (pos.entry_avg * abs(cur) + price * qty) / total
            pos.avg_price = (pos.avg_price * abs(cur) + price * qty) / total
            pos.qty = new
            pos.margin_blocked = round(pos.margin_blocked + need, 2)
        else:
            # reducing / closing / flipping
            closing = min(abs(cur), qty)
            realised = (price - pos.avg_price) * closing * (1 if cur > 0 else -1) * vf
            pos.realised_pnl = round(pos.realised_pnl + realised, 2)
            if pos.carried_week and pos.entry_avg is not None:
                earlier = (pos.avg_price - pos.entry_avg) * closing * (1 if cur > 0 else -1) * vf
                order.carry_note = (f"Exit of a carried position: carried at {pos.avg_price:,.2f} (week ending {pos.carried_week}), "
                                    f"original avg {pos.entry_avg:,.2f}, this week {realised:+,.2f}, settled earlier {earlier:+,.2f}")
            # release margin proportionally
            released = pos.margin_blocked * closing / abs(cur)
            pos.margin_blocked = round(pos.margin_blocked - released, 2)
            if new == 0:
                pos.qty = 0; pos.margin_blocked = 0.0; pos.is_closed = True
                # position is flat: a leftover stop/limit on this contract would silently open a new one
                exit_side = "SELL" if cur > 0 else "BUY"   # only exits (stops/targets) of the closed position
                for o2 in db.query(Order).filter_by(user_id=user.id, token=order.token, status="OPEN").all():
                    if o2.id != order.id and o2.side == exit_side:
                        o2.status = "CANCELLED"; o2.margin_blocked = 0.0; o2.reason = "Cancelled — position closed"
                        self._emit(user.id, {"type": "order", "order": self.order_dict(o2)})
            elif (new > 0) != (cur > 0):
                # flipped: remaining qty opens new position at fill price
                pos.is_closed = True; pos.qty = 0; pos.margin_blocked = 0.0
                npos = Position(user_id=user.id, token=order.token, symbol=ins.symbol, exchange=ins.exchange,
                                lot_size=ins.lot_size, qty=new, avg_price=price, expiry=ins.expiry,
                                margin_blocked=need, product=order.product or "NRML")
                db.add(npos)
                # The old position is closed (the order was bigger than it and opened one the other way). A
                # stop-loss or target that rested to CLOSE the old position goes with it, as when a position is
                # closed exactly: left resting, each later traded its full size in the direction of the NEW
                # position (long 10 with a stop and a target for 10, 15 sold: short 5, then 15, then 25 lots
                # short; found 2 Dec 2026; owner, 26 Nov 2026: "account should not hold a short position it
                # never asked for"). Only orders that were no bigger than the old position and reserved no
                # margin are touched: one the user made bigger than his position is his own choice.
                exit_side = "SELL" if cur > 0 else "BUY"
                for o2 in db.query(Order).filter_by(user_id=user.id, token=order.token, status="OPEN", side=exit_side).all():
                    if o2.id != order.id and (o2.qty or 0) <= abs(cur) and not (o2.margin_blocked or 0):
                        o2.status = "CANCELLED"; o2.reason = "Cancelled — position closed"
                        self._emit(user.id, {"type": "order", "order": self.order_dict(o2)})
            else:
                pos.qty = new
                # The user has closed PART of his position himself. A stop-loss or target he had resting for the
                # whole of it would later sell more than he holds and leave him short without having asked for it
                # (owner, 26 Nov 2026: "account should not hold a short position it never asked for"). It is cut
                # down to the lots left, as after a partial auto square-off.
                self._trim_exits(db, user, pos, abs(cur), skip=order.id, why=getattr(order, "_trim_why", None) or (
                    "you closed part of the position" if order.order_type == "MARKET" else "part of the position was closed by your other exit order"))
            if realised:
                self._ledger(db, user, realised, "REALISED_PNL", f"{order.side} {closing} {ins.symbol} @ {price}")

        if comm > 0:
            self._ledger(db, user, -comm, "COMMISSION",
                         f"{self.commission_label(db, ins)} on {order.side} {qty} {ins.symbol} @ {price} (₹{price * qty * vf:,.0f})")
        order.status = "FILLED"; order.fill_price = price
        tr = Trade(user_id=user.id, order_id=order.id, token=order.token, symbol=ins.symbol,
                   exchange=ins.exchange, side=order.side, qty=qty, price=price, realised_pnl=round(realised, 2),
                   commission=comm)
        db.add(tr)
        if not user.is_admin and not (user.username or "").startswith("zz-probe-"):
            self._shadow_fill(db, tr, ins)
        self._pin([order.token])
        if ins.instrument_type in ("CE", "PE"):
            # an option is margined and, at expiry, settled against its underlying: keep that price live
            ut = self.feed.index_token_for(ins.name)
            if ut:
                self._pin([ut])

    def _still_allowed(self, db: Session, o: Order, ins) -> bool:
        """A resting order was checked against the account's rules when it was placed. By the time it can
        fill, things may have changed: an exit (stop-loss, target) can have become bigger than the position
        it was meant to close, because the position was reduced in the meantime, and the account may have
        been frozen. Anything that only reduces or closes is always allowed. An order that would open NEW
        exposure is checked again here, the same way place_order checks it: on a frozen account, or in a
        segment that is not activated on the account, an oversized exit closes the position and no more,
        and any other opening order is cancelled. (Before 15 Nov 2026 it filled in full: holding 3 lots in
        a switched-off segment, two resting exits of 2 and 3 lots left the account 2 lots SHORT.)"""
        pos = self._position(db, o.user_id, o.token)
        cur = pos.qty if pos else 0
        signed = o.qty if o.side == "BUY" else -o.qty
        if cur and (cur > 0) != (signed > 0) and self.hold_left(db, db.get(User, o.user_id), o.token, cur)[0] > 0:
            return False       # minimum holding time: a stop-loss or target keeps waiting until the position may be closed
        if cur and (cur > 0) != (signed > 0) and abs(signed) <= abs(cur):
            return True
        if (o.product or "NRML") == "MIS" and self.intraday_shut(ins, self._hold_need(db, db.get(User, o.user_id))):
            o.status = "CANCELLED"; o.margin_blocked = 0.0
            o.reason = "Cancelled — intraday orders are closed for today"
            db.commit()
            self._emit(o.user_id, {"type": "order", "order": self.order_dict(o)})
            return False
        if ins is not None:
            # The thin-futures rule (2 Dec 2026) was asked only when an order was placed, and never for a stop-loss
            # entry: a BUY stop one step above the price, or a limit placed a moment earlier, opened a position in a
            # contract that a market order was refused in (found 3 Dec 2026). An order that would open a futures
            # position keeps waiting while its contract is too thin; exits never come this far.
            try:
                self.thin_futures_check(db, ins)
            except EngineError:
                return False
        lim = getattr(ins, "pos_limit", 0) or 0
        if lim and abs(cur + signed) > lim and abs(cur + signed) > abs(cur):
            # The exchange's position limit was checked when the order was placed, against the position of
            # that moment. Several resting orders, each within the limit on its own, filled one after the
            # other and left a position of 800 where the limit is 250 (20 Nov 2026), which the Exit button
            # then could not close in one go. Only what still fits is filled; the rest is dropped.
            lot = max(ins.lot_size, 1)
            fits = ((lim - cur) if signed > 0 else (lim + cur)) // lot * lot
            if fits <= 0:
                o.status = "CANCELLED"; o.margin_blocked = 0.0
                o.reason = f"Cancelled — it would exceed the exchange position limit of {lim:,} contracts"
                db.commit()
                self._emit(o.user_id, {"type": "order", "order": self.order_dict(o)})
                return False
            o.margin_blocked = round((o.margin_blocked or 0.0) * fits / o.qty, 2)
            o.qty = fits; o.lots = fits // lot
            signed = fits if o.side == "BUY" else -fits
        user = db.get(User, o.user_id)
        if user is None:
            return True
        from . import access as _access
        why = "the account is frozen" if not user.is_active else _access.refusal(db, user, ins)
        if not why:
            return True
        if cur and (cur > 0) != (signed > 0):
            o.qty = abs(cur); o.lots = abs(cur) // max(ins.lot_size, 1); o.margin_blocked = 0.0
            return True
        o.status = "CANCELLED"; o.margin_blocked = 0.0
        o.reason = "Cancelled — " + ("account frozen" if not user.is_active else "this segment is not activated on your account")
        db.commit()
        self._emit(o.user_id, {"type": "order", "order": self.order_dict(o)})
        return False

    def _opens(self, db: Session, o: Order) -> bool:
        """True when this resting order would open or add exposure (anything but an order that only reduces
        or closes what the account holds on the contract)."""
        pos = self._position(db, o.user_id, o.token)
        cur = pos.qty if pos else 0
        signed = o.qty if o.side == "BUY" else -o.qty
        return not (cur and (cur > 0) != (signed > 0) and abs(signed) <= abs(cur))

    def _late_price(self, db: Session, ins, tick: dict) -> bool:
        """True when the price in memory reached us later behind the exchange than max_exchange_lag_sec allows
        (NSE / BSE / MCX / Currency; the rule of 4 Dec 2026, 0 = off)."""
        if ins is None or ins.exchange not in self.THIN_EXCHANGES:
            return False
        mx = self.guard_settings(db)["max_exchange_lag_sec"]
        return mx > 0 and ((tick or {}).get("lag") or 0) > mx

    def _kick_pending(self, token: int):
        self._causal_kick.discard(token)
        ltp = self.feed.ltp(token)
        if ltp is not None:
            self._on_tick({"token": token, "ltp": ltp})

    # ---- tick handling: pending orders ------------------------------------------
    def _on_tick(self, tick: dict):
        tok = tick["token"]
        if tok not in self._pending_tokens or tok in self._pending_scheduled:
            return
        self._pending_scheduled.add(tok)
        asyncio.get_event_loop().create_task(self._process_pending(tok, tick["ltp"]))

    async def _process_pending(self, token: int, ltp: float):
        async with self._lock:
            self._pending_scheduled.discard(token)
            if self.week_hold:
                return
            ltp = self.feed.ltp(token) or ltp   # use the freshest price by the time we run
            db = SessionLocal()
            try:
                orders = db.query(Order).filter_by(token=token, status="OPEN").all()
                if not orders:
                    self._pending_tokens.discard(token)
                    return
                ins = self.feed.instruments.get(token)
                tick = self.feed.prices.get(token) or {}
                on, _, _ = self.liquidity_settings(db)
                bid, ask = tick.get("bid"), tick.get("ask")
                late = self._late_price(db, ins, tick)
                for o in orders:
                    if o.status != "OPEN":
                        # An earlier fill in this same pass closed the position and cancelled this exit
                        # order (stop-loss and target, or the same exit placed twice). It must stay
                        # cancelled: filling it anyway opened a position the other way round.
                        continue
                    if not self.tradable_now(ins) or not self.rupee_known(ins) or not self.session_price(ins):
                        continue
                    if (o.order_type == "LIMIT" and not o.limit_price) or (o.order_type == "SL" and not o.trigger_price):
                        o.status = "CANCELLED"; o.margin_blocked = 0.0; o.reason = "Cancelled — order had no valid price"
                        db.commit()
                        continue
                    if ins is not None and ins.exchange in self.THIN_EXCHANGES and getattr(self.feed, "stamps_exchange_time", False):
                        # 5 Dec 2026 (price_after above): a waiting order — entry or exit — is filled only by a price
                        # the exchange stamped after the order was placed, or by the standing price once the stream
                        # has been proven on time for causal_wait_sec after it. A target or a limit placed against a
                        # price the market had already left is not filled on that price.
                        from .probe import is_probe as _isp0
                        if not _isp0(getattr(db.get(User, o.user_id), "username", "") or ""):
                            _g0 = self.guard_settings(db)
                            _t0 = self._epoch(o.created_at)
                            if not self.price_after(tick, _t0, _g0["max_exchange_lag_sec"], time.time() - _t0 - _g0["order_delay_sec"], _g0["causal_wait_sec"])[0]:
                                # look again once the wait is over, also if the contract sends nothing in between
                                if token not in self._causal_kick:
                                    self._causal_kick.add(token)
                                    try:
                                        asyncio.get_event_loop().call_later(1.0, self._kick_pending, token)
                                    except RuntimeError:
                                        self._causal_kick.discard(token)
                                continue
                    if late and self._opens(db, o):
                        # The exchange-lag rule of 4 Dec 2026 was asked only when an order was sent. A limit order placed
                        # through the market rests for an instant and is filled by the next streamed price, and so is a
                        # stop entry: both were filled on a price that had arrived 8 s behind the exchange, where a market
                        # order had a fresh one fetched (+5,834 coins on one NIFTY lot against -1,474; found 5 Dec 2026).
                        # An order that would OPEN a position waits for a price that is on time (or fetched fresh);
                        # exits, stop-losses for a position held and the automatic closes are never held back by this.
                        from .probe import is_probe as _isp
                        _ou = db.get(User, o.user_id)
                        if not _isp(getattr(_ou, "username", "") or ""):
                            continue
                    if self.fair_unknown(db, db.get(User, o.user_id), ins) and self._opens(db, o):
                        continue       # a resting order that would open a stock-futures position waits for the usual gap too
                    fill_at = None; note = ""; part = False
                    if o.order_type == "LIMIT":
                        if on:
                            # real matching: a buy fills only when someone is offering at/below our price,
                            # and only for the quantity actually offered there (rest stays open)
                            if o.side == "BUY" and ask is not None and ask <= o.limit_price or \
                               o.side == "SELL" and bid is not None and bid >= o.limit_price:
                                if not self._still_allowed(db, o, ins):
                                    continue
                                try:
                                    fill_at, note, _f = self.book_fill(db, ins, o.side, o.qty, limit_price=o.limit_price)
                                    note = note.split("; partial:")[0]
                                    # Owner's decision, 2 Dec 2026 (his example: limit sell at 100, buyers at 100.10 -> 100.08;
                                    # buyers at 100 -> 100; buyers at 99.98 -> no fill): a limit order the market has reached
                                    # carries the market slippage on the book price, but is never filled worse than its limit.
                                    # 4 Dec 2026: the fair price first. A limit the fair price has left is not filled on the
                                    # old book price: the order keeps waiting, as it would on the exchange.
                                    _lu = db.get(User, o.user_id)
                                    _fa, _fv = self.fair_fill(db, _lu, ins, o.side, fill_at)
                                    if _fv and (_fa > o.limit_price if o.side == "BUY" else _fa < o.limit_price):
                                        # Nothing is filled, so what book_fill has just set aside for this order goes back
                                        # to the book. It did not (found 5 Dec 2026): on every price of the contract the
                                        # waiting order took its lots out of a standing book again, and the next buyer was
                                        # told "the offers on the screen have already been taken" or was filled further up.
                                        self._release_take()
                                        continue
                                    fill_at, _sl = self.slip(db, _lu, ins, o.side, _fa, limit=o.limit_price)
                                    note += _fv + _sl
                                except EngineError:
                                    continue       # depth at our price already taken — keep waiting
                                if _f < o.qty:
                                    rest = o.qty - _f
                                    # remainder keeps resting as its own order with its share of the reservation
                                    db.add(Order(user_id=o.user_id, token=o.token, symbol=o.symbol, exchange=o.exchange,
                                                 side=o.side, order_type="LIMIT", lots=rest // ins.lot_size, qty=rest,
                                                 limit_price=o.limit_price, status="OPEN", leverage=o.leverage,
                                                 validity=o.validity or "DAY", product=o.product or "NRML",
                                                 margin_blocked=round((o.margin_blocked or 0) * rest / o.qty, 2),
                                                 reason=f"remainder of order #{o.id}"))
                                    o.margin_blocked = round((o.margin_blocked or 0) * _f / o.qty, 2)
                                    o.qty = _f; o.lots = _f // ins.lot_size
                                    note += f"; partial: {_f // ins.lot_size} lots filled, {rest // ins.lot_size} still open"
                                    part = True
                        elif (o.side == "BUY" and ltp <= o.limit_price) or (o.side == "SELL" and ltp >= o.limit_price):
                            if not self._still_allowed(db, o, ins):
                                continue
                            fill_at = o.limit_price
                    elif o.order_type == "SL":
                        if (o.side == "BUY" and ltp >= o.trigger_price) or (o.side == "SELL" and ltp <= o.trigger_price):
                            if not self._still_allowed(db, o, ins):
                                continue
                            try:
                                fill_at, _n, _f = self.book_fill(db, ins, o.side, o.qty)
                                # A triggered stop is a market order: it takes the fair-price step of 4 Dec 2026 like one.
                                # It did not: a BUY stop one step above the last price, placed the moment the stock had
                                # jumped, was filled at the future's old book as soon as that book moved a single step
                                # (+2,196 coins on one lot where a market order at the same moment lost 1,529; found 5 Dec 2026).
                                _su = db.get(User, o.user_id)
                                fill_at, _fv = self.fair_fill(db, _su, ins, o.side, fill_at)
                                fill_at, _sl = self.slip(db, _su, ins, o.side, fill_at)
                                _sl = _fv + _sl
                                if _f < o.qty:
                                    # Fewer lots are on offer than the stop asks for. The rest used to be dropped
                                    # without a word: a stop for 7 crude lots that met 2 visible lots sold 2 and
                                    # the other 5 lots had no stop any more (found 25 Nov 2026). The rest keeps
                                    # resting as a stop of its own, with its share of the reservation, and is
                                    # looked at again on the next price (as the rest of a limit order is).
                                    rest = o.qty - _f
                                    db.add(Order(user_id=o.user_id, token=o.token, symbol=o.symbol, exchange=o.exchange,
                                                 side=o.side, order_type="SL", lots=rest // ins.lot_size, qty=rest,
                                                 trigger_price=o.trigger_price, status="OPEN", leverage=o.leverage,
                                                 validity=o.validity or "DAY", product=o.product or "NRML",
                                                 margin_blocked=round((o.margin_blocked or 0) * rest / o.qty, 2),
                                                 reason=f"remainder of order #{o.id}"))
                                    o.margin_blocked = round((o.margin_blocked or 0) * _f / o.qty, 2)
                                    o.qty = _f; o.lots = _f // ins.lot_size
                                    note = f"partial: {_f // ins.lot_size} lots filled, {rest // ins.lot_size} still open"
                                    part = True
                                note = (note + _sl) if note else _sl.lstrip("; ")
                            except EngineError as err:
                                o.status = "REJECTED"; o.reason = f"Stop-loss triggered but {err}"; o.margin_blocked = 0.0
                                db.commit()
                                self._emit(o.user_id, {"type": "order", "order": self.order_dict(o)})
                                continue
                    if fill_at is None:
                        continue
                    user = db.get(User, o.user_id)
                    _p0 = self._position(db, o.user_id, o.token) if part else None
                    _held0 = abs(_p0.qty) if _p0 is not None else 0
                    self._fill(db, user, o, fill_at)
                    if part and o.status == "FILLED" and _p0 is not None:
                        # A stop-loss (or target) has closed only PART of the position because too few buyers were
                        # there. The user's OTHER exit order for that position still asked for all the lots: with a
                        # stop and a target for 7 lots, the stop sold 2, the target then sold 7 and left the account
                        # 2 lots SHORT, and the rest of the stop (5 lots) was still resting and sold 5 more on the
                        # way down: 7 lots short (found 26 Nov 2026). The other exit is cut down to the lots left,
                        # as after a partial auto square-off.
                        # (skip: this order itself. The database still holds it as waiting until the commit below, so
                        # the search for the user's other exits found it too, and when it had just sold more than half
                        # of the position its own record was cut to the lots LEFT: an exit that sold 125 of 173 lots
                        # stood in the Order Book as "48 lots filled"; the trade and the coins were right. 4 Dec 2026)
                        self._trim_exits(db, user, _p0, _held0, why="part of the position was closed by your other exit order", skip=o.id)
                    if note and o.status == "FILLED":
                        o.reason = note
                    db.commit()
                    self._emit(user.id, {"type": "order", "order": self.order_dict(o)})
                    self._emit(user.id, {"type": "refresh"})
            except Exception:
                log.exception("pending order processing failed")
                db.rollback()
            finally:
                db.close()

    def load_pending(self):
        db = SessionLocal()
        try:
            # Legacy positions opened before MCX lot multipliers were applied can't be netted against the
            # corrected lot size; settle them at the current exit price with a note (one-time cleanup).
            for p in db.query(Position).filter_by(is_closed=False).all():
                ins = self.feed.instruments.get(p.token)
                if ins and ins.lot_size != p.lot_size:
                    mk = self.mark_price(p.token, p.qty) or self.feed.ltp(p.token) or p.avg_price
                    user = db.get(User, p.user_id)
                    realised = (mk - p.avg_price) * p.qty * (self.vf(ins) or 1.0)
                    p.realised_pnl = round(p.realised_pnl + realised, 2)
                    db.add(Trade(user_id=user.id, token=p.token, symbol=p.symbol, exchange=p.exchange,
                                 side="SELL" if p.qty > 0 else "BUY", qty=abs(p.qty), price=mk, realised_pnl=round(realised, 2)))
                    self._ledger(db, user, realised, "LOT_SIZE_CORRECTION", f"{p.symbol} settled @ {mk} (lot size corrected {p.lot_size}->{ins.lot_size})")
                    p.qty = 0; p.margin_blocked = 0.0; p.is_closed = True
                    log.warning("settled legacy position %s for user %s due to lot size change", p.symbol, user.username)
            from sqlalchemy import text as _sql
            for col in ("limit_price", "trigger_price", "leverage", "margin_blocked"):
                # an infinite number saved by an old bad request makes the whole order list unreadable
                db.execute(_sql(f"UPDATE orders SET {col}=NULL WHERE {col} > 1e300 OR {col} < -1e300"))
            db.commit()
            for o in db.query(Order).filter_by(status="OPEN").all():
                if o.margin_blocked is None or (o.order_type == "LIMIT" and not o.limit_price) or (o.order_type == "SL" and not o.trigger_price):
                    o.status = "CANCELLED"; o.margin_blocked = 0.0; o.reason = "Cancelled — order had no valid price"
                    log.warning("cancelled price-less resting order #%s", o.id)
            db.commit()
            toks = {o.token for o in db.query(Order).filter_by(status="OPEN")}
            toks |= {p.token for p in db.query(Position).filter_by(is_closed=False)}
            # underlying reference prices for margin / maintenance of open positions
            for p in db.query(Position).filter_by(is_closed=False):
                ins = self.feed.instruments.get(p.token)
                ut = self.feed.index_token_for(ins.name) if ins else None
                if ut:
                    toks.add(ut)
            self._pending_tokens |= {o.token for o in db.query(Order).filter_by(status="OPEN")}
            from .feed.base import INDEX_NAMES
            idx = [i.token for i in self.feed.instruments.values() if i.segment == "INDICES" and i.name in INDEX_NAMES]
            self._pin(list(toks))             # given back when the position / order is gone
            self.feed.pin(idx)                # the indices stay for good
        finally:
            db.close()

    # ---- liquidation (margin call) --------------------------------------------------
    async def liquidation_loop(self):
        while True:
            _wd.beat("squareoff")
            try:
                await self._check_liquidations()
            except Exception:
                log.exception("liquidation check failed")
            await asyncio.sleep(3)

    async def _check_liquidations(self):
        async with self._lock:
            if self.week_hold:
                return
            db = SessionLocal()
            try:
                uids = {p.user_id for p in db.query(Position).filter_by(is_closed=False).all()}
                strict_from = self.strict_from(db)
                strict = datetime.utcnow() >= strict_from
                for gone in [u for u in self._margin_level if u not in uids]:
                    self._margin_level.pop(gone, None); self._neg_since.pop(gone, None)
                for uid in uids:
                    user = db.get(User, uid)
                    if not user:
                        continue
                    try:
                        if self._half_priced(db, uid):
                            continue        # judged on the next pass, when the account's other contracts have opened too
                        f = self.funds(db, user)
                        self._margin_notice(user, f, strict, strict_from)
                        self.week_grace_tick(db, user, f)
                        if f["maintenance"] > 0 and f["equity"] < f["maintenance"]:
                            self._liquidate(db, user, f)
                        elif strict and f["margin_short"] and not self.week_grace(db, uid):
                            self._square_off_shortfall(db, user, f)
                    except Exception:
                        # one broken account must never stop margin calls for everyone else
                        log.exception("liquidation check failed for user %s", uid)
                        db.rollback()
            finally:
                db.close()

    OPEN_WAIT_SECS = 30.0       # how long an account is not judged while some of its contracts have no price of the new session yet

    def _half_priced(self, db: Session, uid: int) -> bool:
        """True in the first seconds of a session while SOME of the account's contracts already have their
        first price and others, in a market that opened less than OPEN_WAIT_SECS ago, do not. The account
        is then valued half at today's prices and half at the last closing prices. An account long NIFTY
        and short BANKNIFTY, on a morning that opened 5% lower, had a NIFTY lot squared off (10%: both, and
        was left with the short alone) because the index future's first price arrived a few seconds before
        the other one's, although it was never short of margin (25 Nov 2026). Such an account is judged
        once all its contracts have opened, or after OPEN_WAIT_SECS whatever has arrived."""
        waiting = priced = False
        for p in db.query(Position).filter_by(user_id=uid, is_closed=False).all():
            ins = self.feed.instruments.get(p.token)
            if not p.qty or ins is None or not self.tradable_now(ins):
                continue
            opened = self.session_opened(ins)
            if opened is not None and not self.session_price(ins):
                if time.time() - opened < self.OPEN_WAIT_SECS:
                    waiting = True
            else:
                priced = True
        return waiting and priced

    def _force_close(self, db: Session, user: User, p: Position, note: str) -> bool:
        """Close a position at the book with a system MARKET order (liquidation / intraday square-off)."""
        ins = self.feed.instruments.get(p.token)
        if not ins or not self.tradable_now(ins) or not self.rupee_known(ins) or not self.session_price(ins) \
                or not self.feed_delivering(ins):
            return False
        side = "SELL" if p.qty > 0 else "BUY"
        try:
            px, bnote, filled = self.book_fill(db, ins, side, abs(p.qty))
        except EngineError as e:
            log.warning("force close %s %s: %s", user.username, p.symbol, e)
            return False
        order = Order(user_id=user.id, token=p.token, symbol=p.symbol, exchange=p.exchange, side=side,
                      order_type="MARKET", lots=filled // ins.lot_size, qty=filled, status="OPEN",
                      product=p.product or "NRML", validity="DAY")
        db.add(order); db.flush()
        self._fill(db, user, order, px)
        ok = order.status == "FILLED"
        if ok:
            order.reason = f"{note} · {bnote}"; order.fill_price = px
        db.flush()
        self._emit(user.id, {"type": "order", "order": self.order_dict(order)})
        return ok

    def intraday_cutoff(self, ex: str, token: int, expiry: str, n: datetime):
        """The moment today from which intraday positions in this contract are squared off: ten minutes before
        its segment closes (fifteen for Currency); NSE / BSE F&O at 3:26 pm from 7 Dec 2026.
        None while the segment is shut or has no intraday square-off."""
        from .market_calendar import status as mstatus, expiry_time_str as _ets
        from .feed.base import kind_of as _kind
        if ex not in SQUARE_OFF_MIN:
            return None
        st = mstatus(ex, n)
        if not st["open"]:
            return None
        closes = datetime.fromisoformat(st["closes_at"])
        sq = closes - timedelta(minutes=SQUARE_OFF_MIN.get(ex, 10))
        if ex in ("NFO", "BFO"):
            # Owner's decision, 4 Dec 2026 ("match Zerodha"): from 7 Dec 2026 intraday NSE / BSE F&O positions are
            # squared off at 3:26 pm, as that broker does, for every contract — also one expiring that day (an
            # index contract then stops at 3:30 pm). On a day with other hours (a special session) the ten
            # minutes before the close stay.
            from .market_calendar import eq_new_rules as _new, EQ_CLOSE_NEW as _c
            if _new(n.date()) and closes.time().replace(tzinfo=None) == _c:
                return datetime.combine(n.date(), datetime.strptime("15:26", "%H:%M").time())
        if expiry == n.date().isoformat() and ex in ("NFO", "BFO"):
            # a contract expiring today may stop before the segment closes (an index contract at 3:30 pm from
            # 7 Dec 2026): ten minutes before its own last moment. NSE / BSE only: a currency contract on its last
            # day (it stops at 12:30 pm) is left to its settlement as before; without this an intraday currency
            # position was squared off at 12:15 pm at the book from the day this code went live (found 3 Dec 2026)
            _i = self.feed.instruments.get(token)
            _hm = _ets(ex, n.date(), index=bool(_i is not None and ex in ("NFO", "BFO") and _kind(ex, _i.name) == "index"))
            _last = datetime.combine(n.date(), datetime.strptime(_hm, "%H:%M").time())
            sq = min(sq, _last - timedelta(minutes=SQUARE_OFF_MIN.get(ex, 10)))
        return sq

    def _hold_need(self, db: Session, user) -> float:
        """The minimum holding time in seconds that applies to this user's positions right now (0 = none)."""
        from .probe import is_probe
        if user is None or is_probe(getattr(user, "username", "") or "") or not self.hold_started():
            return 0.0
        return float(self.guard_settings(db)["min_hold_sec"] or 0.0)

    def intraday_shut(self, ins, early: float = 0.0) -> bool:
        """True from the intraday square-off time of this contract until its segment closes, where the square-off
        runs at all. A NEW intraday position opened then was closed again by the square-off within the minute,
        at the book price: no holding time, no slippage on the way out, and the user could time it to three
        seconds (found 3 Dec 2026). Like a broker, no new intraday position is taken after that time.
        early = the minimum holding time: the refusal begins that many seconds BEFORE the square-off time. An
        intraday order filled three seconds before that time was still closed by the square-off 13 seconds after
        it was opened, at the book price (found 4 Dec 2026): a position that cannot be held for the holding time
        before the square-off takes it is not opened."""
        from .config import ENFORCE_MARKET_HOURS as _enf
        import os
        if ins is None or not (_enf or os.getenv("PT_SESSION_END") == "1"):
            return False
        n = ist_now()
        sq = self.intraday_cutoff(ins.exchange, ins.token, ins.expiry, n)
        return sq is not None and n >= sq - timedelta(seconds=max(0.0, early or 0.0))

    async def session_end_pass(self):
        """Exchange close-of-day rules, like a broker's RMS:
        - DAY-validity orders still open once an exchange has closed are cancelled;
        - MIS (intraday) positions are squared off at market 10 minutes before the close (or at the
          first chance the next session if the book had no depth)."""
        from .market_calendar import status as mstatus
        from .config import ENFORCE_MARKET_HOURS as _enf
        import os
        if not (_enf or os.getenv("PT_SESSION_END") == "1"):
            return
        n = ist_now()
        async with self._lock:
            if self.week_hold:
                return
            db = SessionLocal()
            try:
                for ex in ("NFO", "BFO", "MCX", "CDS"):
                    st = mstatus(ex, n)
                    if st["open"]:
                        closes = datetime.fromisoformat(st["closes_at"])
                        sq = closes - timedelta(minutes=SQUARE_OFF_MIN.get(ex, 10))
                        for p in db.query(Position).filter_by(is_closed=False, exchange=ex, product="MIS").all():
                            if p.qty == 0:
                                continue
                            sq_p = self.intraday_cutoff(ex, p.token, p.expiry, n) or sq
                            due = n >= sq_p or (p.opened_at and (p.opened_at + timedelta(hours=IST_OFFSET_HOURS)).date() < n.date())
                            if not due:
                                continue
                            user = db.get(User, p.user_id)
                            # cancel resting orders on the contract first (like the broker), then square off
                            for o2 in db.query(Order).filter_by(user_id=user.id, token=p.token, status="OPEN").all():
                                o2.status = "CANCELLED"; o2.margin_blocked = 0.0; o2.reason = "Cancelled — intraday square-off"
                                self._emit(user.id, {"type": "order", "order": self.order_dict(o2)})
                            db.flush()
                            if self._force_close(db, user, p, "Auto square-off (intraday)"):
                                db.commit()
                                self._emit(user.id, {"type": "refresh", "message": f"{p.symbol}: intraday position squared off at market"})
                            else:
                                db.rollback()   # no depth yet — keep the orders, retry next minute
                    else:
                        for o in db.query(Order).filter_by(status="OPEN", exchange=ex).all():
                            if (o.validity or "DAY") == "DAY":
                                o.status = "CANCELLED"; o.margin_blocked = 0.0; o.reason = "Cancelled — session ended (Day order)"
                                self._emit(o.user_id, {"type": "order", "order": self.order_dict(o)})
                        db.commit()
            finally:
                db.close()

    def strict_from(self, db: Session) -> datetime:
        """UTC time from which a below-zero Available Balance is squared off. Set once, a short grace after
        the rule first runs, so accounts that were already below zero get the warning first."""
        v = get_setting(db, "strict_liq_from", "")
        if not v:
            from .db import set_setting
            from .config import STRICT_LIQ_GRACE_MIN
            v = (datetime.utcnow() + timedelta(minutes=STRICT_LIQ_GRACE_MIN)).isoformat()
            set_setting(db, "strict_liq_from", v); db.commit()
        return datetime.fromisoformat(v)

    # ---- shortfall left by the weekly settlement: warn Sunday, warn Monday, give time, then square off ----
    WEEK_GRACE_MINUTES = 30

    def _week_grace_get(self, db: Session, uid: int) -> Optional[dict]:
        raw = get_setting(db, f"week_grace_{uid}", "") or ""
        if not raw:
            return None
        try:
            g = json.loads(raw)
            return g if isinstance(g, dict) and g.get("monday") and g.get("hard") else None
        except Exception:
            return None

    def week_grace(self, db: Session, uid: int) -> bool:
        """True while a user who was left short of margin by the weekly settlement (the week's profit went
        out of the coins) may still fix it himself: no auto square-off for the shortfall
        until Monday 12 noon (warning Sunday night, reminder Monday 9:15 am).
        The margin call on a deep loss is not affected."""
        g = self._week_grace_get(db, uid)
        if not g:
            return False
        now = ist_now()
        if now < datetime.fromisoformat(g["monday"]):
            return True
        return now < datetime.fromisoformat(g["hard"])

    def week_grace_tick(self, db: Session, user: User, f: dict):
        """Called on every margin pass: send the Monday reminder once, and forget the whole thing as soon as
        the account is no longer short."""
        from .db import set_setting
        g = self._week_grace_get(db, user.id)
        if not g:
            return
        now = ist_now()
        if not f.get("margin_short") or now >= datetime.fromisoformat(g["hard"]):
            set_setting(db, f"week_grace_{user.id}", ""); return
        if now >= datetime.fromisoformat(g["monday"]) and not g.get("warned2"):
            g["warned2"] = True
            set_setting(db, f"week_grace_{user.id}", json.dumps(g))
            hard = datetime.fromisoformat(g["hard"]).strftime("%I:%M %p").lstrip("0")
            self._user_alert(db, user, "Reminder: margin shortfall — reduce your positions now",
                             f"Available Balance is {f['available']:,.0f}, below zero, because your coins went back to the allocated amount at the weekly settlement.\n\n"
                             f"You have until {hard} today to reduce your positions yourself. If Available Balance is still below zero at {hard}, "
                             "positions are squared off automatically until it is back above zero.")

    def week_grace_seen(self, db: Session, user: User):
        """The user has opened the app after the Monday reminder: his 30 minutes start now."""
        from .db import set_setting
        g = self._week_grace_get(db, user.id)
        if g and g.get("warned2") and not g.get("seen"):
            g["seen"] = ist_now().isoformat()
            set_setting(db, f"week_grace_{user.id}", json.dumps(g))

    def _user_alert(self, db: Session, user: User, title: str, text: str, kind: str = None):
        """Keep a message for the user that is shown as a pop-up the next time they open the app (and
        straight away if they are online) and stays until they press OK."""
        if (user.username or "").startswith("zz-probe-"):
            return
        from .db import set_setting
        key = f"user_alerts_{user.id}"
        try:
            cur = json.loads(get_setting(db, key, "[]") or "[]")
        except Exception:
            cur = []
        when = (datetime.utcnow() + timedelta(hours=IST_OFFSET_HOURS)).strftime("%d %b, %I:%M %p")
        cur.append({"id": str(int(time.time() * 1000)), "title": title, "text": f"{when}\n{text}", **({"kind": kind} if kind else {})})   # kind "info": an announcement, not a warning (green heading)
        set_setting(db, key, json.dumps(cur[-10:]))

    def _shadow_fill(self, db: Session, tr: Trade, ins):
        """Dry-run record for the Master's Shadow Book: what the opposite MARKET order of the same size would
        have been filled at from the live order book right now. Never sends anything; never blocks a fill."""
        try:
            if ins.exchange not in ("NFO", "BFO", "MCX"):
                return
            t = self.feed.prices.get(tr.token) or {}
            ours = "SELL" if tr.side == "BUY" else "BUY"
            levels = [l for l in (t.get("bids") if ours == "SELL" else t.get("asks")) or [] if l and l[0] and l[1]]
            best = t.get("bid") if ours == "SELL" else t.get("ask")
            if levels:
                left, cost = tr.qty, 0.0
                for l in levels:
                    take = min(left, l[1]); cost += take * l[0]; left -= take
                    if left <= 0:
                        break
                if left > 0:                      # visible depth ran out: the rest at the worst visible price
                    cost += left * levels[-1][0]
                px, basis = cost / tr.qty, "book"
            elif best:
                px, basis = float(best), "quote"
            else:
                return
            db.flush()
            from .db import ShadowFill
            # The database hands the number of a deleted account's newest trade out again, and that trade's
            # line here used to stay behind: the next trade then got the same number, this line could not be
            # stored and the whole ORDER failed ("500"), for every user, again and again (19 Nov 2026).
            db.query(ShadowFill).filter_by(trade_id=tr.id).delete()
            db.add(ShadowFill(trade_id=tr.id, side=ours, price=round(px, 4), bid=t.get("bid"), ask=t.get("ask"), basis=basis))
        except Exception:
            log.exception("shadow fill record failed (ignored)")

    def liq_charge_terms(self, db: Session) -> tuple:
        """(flat coins per order, % of position value on crypto) charged when the SYSTEM squares a position
        off (margin shortfall / margin call), on top of the normal commission. Master can change both."""
        def num(key, default, hi):
            v = get_setting(db, key)
            try:
                return max(0.0, min(hi, float(v))) if v not in (None, "") else default
            except ValueError:
                return default
        return num("liq_charge_flat", 50.0, 10000.0), num("liq_charge_pct_CRYPTO", 0.05, 5.0)

    def _liq_charge(self, db: Session, user: User, order: Order, ins, px: float) -> float:
        """Book the auto square-off charge for one liquidation order: its own ledger line, and added to the
        trade's commission so every report and statement counts it."""
        flat, pct = self.liq_charge_terms(db)
        if ins.exchange == "CRYPTO":
            amt = round(px * order.qty * self.vf(ins) * pct / 100.0, 2); how = f"{pct:g}% of position value"
        else:
            amt = round(flat, 2); how = f"₹{flat:g} per order"
        if amt <= 0:
            return 0.0
        self._ledger(db, user, -amt, "COMMISSION", f"Auto square-off charge ({how}) on {order.side} {order.qty} {ins.symbol} @ {px}")
        db.flush()                       # the trade row was only just added
        t = db.query(Trade).filter_by(order_id=order.id).order_by(Trade.id.desc()).first()
        if t:
            t.commission = round((t.commission or 0.0) + amt, 2)
        return amt

    def _owner_ping(self, user: User, text: str):
        if (user.username or "").startswith("zz-probe-"):
            return
        try:
            from .probe import _telegram
            asyncio.get_event_loop().run_in_executor(None, _telegram, text)
        except Exception:
            log.exception("owner ping failed")

    def _margin_notice(self, user: User, f: dict, strict: bool, strict_from: datetime):
        """Tell the user once when margin runs low, and once when Available Balance goes below zero."""
        level = 2 if f["margin_short"] else 1 if f["margin_warn"] else 0
        if level == 2:
            self._neg_since.setdefault(user.id, time.time())
        else:
            self._neg_since.pop(user.id, None)
        prev = self._margin_level.get(user.id, 0)
        if level > prev:
            if level == 1:
                msg = ("Margin low: your Available Balance is almost used up. Reduce positions or ask for more coins "
                       "— if it goes below zero, positions are squared off automatically.")
            elif strict:
                msg = "Margin shortfall: your Available Balance is below zero. Positions are being squared off at market."
            else:
                at = (strict_from + timedelta(hours=IST_OFFSET_HOURS)).strftime("%I:%M %p").lstrip("0")
                msg = (f"Margin shortfall: your Available Balance is below zero (₹{f['available']:,.0f}). Reduce positions or ask "
                       f"for more coins now — from {at} positions are squared off automatically.")
                self._owner_ping(user, f"limefx margin shortfall\n{user.display_name} ({user.username}): Available Balance "
                                       f"₹{f['available']:,.0f}, margin used ₹{f['used_margin']:,.0f}. Warned; auto square-off starts {at}.")
            self._emit(user.id, {"type": "refresh", "message": msg})
        if level < prev and not (prev == 1 and f["used_margin"] > 0 and f["available"] < f["used_margin"] * 0.25):
            self._margin_level[user.id] = level          # small hysteresis so the low-margin warning does not flap
        elif level > prev:
            self._margin_level[user.id] = level

    def _square_off_shortfall(self, db: Session, user: User, f: dict):
        """Available Balance is below zero: the user is carrying more than their coins cover. Cancel resting
        orders (they block margin), then close lots at the book, worst-losing position first, only as many
        as it takes to bring Available Balance back above zero. Anything that cannot be closed right now
        (market shut, no counterparty) is retried on the next pass."""
        import math
        note = f"Auto square-off — Available Balance ₹{f['available']:,.0f} fell below zero"
        resting = [o for o in db.query(Order).filter_by(user_id=user.id, status="OPEN").all() if (o.margin_blocked or 0) > 0]
        if resting:
            for o in resting:
                o.status = "CANCELLED"; o.margin_blocked = 0.0; o.reason = "Cancelled — margin shortfall"
                self._emit(user.id, {"type": "order", "order": self.order_dict(o)})
            db.commit()
            f = self.funds(db, user)
            if not f["margin_short"]:
                self._emit(user.id, {"type": "refresh", "message": "Margin shortfall: your pending orders were cancelled to free margin"})
                return
        rows = []
        for p in db.query(Position).filter_by(user_id=user.id, is_closed=False).all():
            ins = self.feed.instruments.get(p.token)
            if not ins or not p.qty or not self.tradable_now(ins) or not self.rupee_known(ins) or not self.session_price(ins) \
                    or not self.feed_delivering(ins):
                continue
            mk = self.mark_price(p.token, p.qty)
            rows.append(((mk - p.avg_price) * p.qty * self.vf(ins) if mk is not None else 0.0, p, ins))
        # worst loser first; bought options last (their loss is prepaid, they are not what causes a shortfall)
        rows.sort(key=lambda r: (r[2].instrument_type in ("CE", "PE") and r[1].qty > 0, r[0]))
        closed, detail, charged = [], [], 0.0
        for _, p, ins in rows:
            short = -self.funds(db, user)["available"]
            if short <= 0:
                break
            lots = abs(p.qty) // ins.lot_size
            if lots <= 0:
                continue
            per_lot = (p.margin_blocked or 0.0) / lots
            k = lots if per_lot <= 0 else min(lots, max(1, math.ceil(short * 1.05 / per_lot)))
            side = "SELL" if p.qty > 0 else "BUY"
            symbol = p.symbol
            try:
                px, bnote, filled = self.book_fill(db, ins, side, k * ins.lot_size)
            except EngineError as e:
                log.warning("shortfall square-off %s %s: %s", user.username, symbol, e)
                continue
            order = Order(user_id=user.id, token=p.token, symbol=symbol, exchange=p.exchange, side=side,
                          order_type="MARKET", lots=filled // ins.lot_size, qty=filled, status="OPEN")
            db.add(order); db.flush()
            held = abs(p.qty)
            order._trim_why = "part of the position was squared off (margin shortfall)"
            self._fill(db, user, order, px)
            if order.status == "FILLED":
                order.reason = f"{note} · {bnote}"; order.fill_price = px
                charged += self._liq_charge(db, user, order, ins, px)
                self._trim_exits(db, user, p, held)
                closed.append(f"{filled // ins.lot_size} lot{'s' if filled // ins.lot_size != 1 else ''} of {symbol}")
                detail.append(f"{closed[-1]} at {_px_words(ins.exchange, px)}")
            self._emit(user.id, {"type": "order", "order": self.order_dict(order)})
        if closed:
            self._ledger(db, user, 0.0, "LIQUIDATION", note)
            db.commit()
            after = self.funds(db, user)["available"]
            self._user_alert(db, user, "Position liquidated",
                             "Squared off at market: " + "; ".join(detail) + f".\nReason: your Available Balance went below zero "
                             f"(₹{f['available']:,.0f}). You can only carry positions that your coins cover.\n"
                             + (f"Auto square-off charge: ₹{charged:,.2f}.\n" if charged else "") +
                             f"Available Balance now ₹{after:,.0f}.")
            log.warning("SHORTFALL SQUARE-OFF user=%s %s (available %s -> %s)", user.username, closed, f["available"], after)
            self._emit(user.id, {"type": "refresh", "message": "Margin shortfall: " + ", ".join(closed) + " squared off at market "
                                 "because your Available Balance went below zero", "alert": True})
            self._owner_ping(user, f"limefx auto square-off\n{user.display_name} ({user.username}): Available Balance was "
                                   f"₹{f['available']:,.0f}. Closed {', '.join(closed)} at market. Available Balance now ₹{after:,.0f}.")
        else:
            db.commit()

    def _trim_exits(self, db: Session, user: User, p: Position, held: int,
                    why: str = "part of the position was squared off (margin shortfall)", skip: int = None):
        """The auto square-off has just closed PART of a position (held = its size before). A stop-loss or
        target the user had resting for that position is now bigger than what is left of it. Left as it
        was, the stop was refused at the very moment its price was reached ("Insufficient coins": selling
        3 lots while holding 2 opens a short that needs margin the account does not have) and the lots still
        open had no stop any more; a target was filled in full and left the account SHORT by the lots the
        square-off had taken (found 25 Nov 2026, in all seven markets). Such an order is cut down to the
        position that is left, so it goes on doing what the user placed it for: closing the position. Only
        orders that were no bigger than the position before this square-off are touched (an order the user
        himself made bigger than his position is his own choice); no margin is reserved on them, so no
        coins move."""
        left = abs(p.qty or 0)
        if not left or p.is_closed or left >= held:
            return
        exit_side = "SELL" if p.qty > 0 else "BUY"
        lot = max(p.lot_size or 1, 1)
        for o in db.query(Order).filter_by(user_id=user.id, token=p.token, status="OPEN", side=exit_side).all():
            if o.id != skip and left < (o.qty or 0) <= held and not (o.margin_blocked or 0):
                o.qty = left; o.lots = left // lot
                o.reason = f"Reduced to {o.lots} lot{'s' if o.lots != 1 else ''} — {why}"
                self._emit(user.id, {"type": "order", "order": self.order_dict(o)})

    def _liquidate(self, db: Session, user: User, f: dict):
        """Force-close every open position at the book (what the exchange/broker RMS does), cancel
        resting orders. Positions with no counterparty depth are retried on the next pass."""
        note = f"Liquidated — equity ₹{f['equity']:,.0f} fell below maintenance ₹{f['maintenance']:,.0f}"
        # Resting orders that block margin (anything that would open a position) are cancelled at once. A
        # stop-loss or target that only CLOSES a position blocks nothing; it used to be cancelled here as well,
        # before anything was closed: on a book with too few buyers the margin call sold part (or nothing), the
        # account was then no longer below its maintenance requirement, and the lots still open had lost their
        # stop-loss and target (12 crude lots: 5 left open without either; found 2 Dec 2026; the same fault as
        # the Master's Square off, corrected 26 Nov 2026). Such an order is now cancelled only once its position
        # is really closed; while part is open it follows the position down (_fill -> _trim_exits).
        exits = []
        for o in db.query(Order).filter_by(user_id=user.id, status="OPEN").all():
            if (o.margin_blocked or 0) > 0:
                o.status = "CANCELLED"; o.margin_blocked = 0.0; o.reason = "Cancelled — margin call"
            else:
                exits.append(o)
        closed, detail, charged = 0, [], 0.0
        for p in db.query(Position).filter_by(user_id=user.id, is_closed=False).all():
            ins = self.feed.instruments.get(p.token)
            if not ins or not self.tradable_now(ins) or not self.rupee_known(ins) or not self.session_price(ins) \
                    or not self.feed_delivering(ins):
                continue
            side = "SELL" if p.qty > 0 else "BUY"
            try:
                px, bnote, filled = self.book_fill(db, ins, side, abs(p.qty))
            except EngineError as e:
                log.warning("liquidation %s %s: %s", user.username, p.symbol, e)
                continue
            order = Order(user_id=user.id, token=p.token, symbol=p.symbol, exchange=p.exchange, side=side,
                          order_type="MARKET", lots=filled // ins.lot_size, qty=filled, status="OPEN")
            db.add(order); db.flush()
            order._trim_why = "part of the position was squared off (margin call)"
            self._fill(db, user, order, px)
            if order.status == "FILLED":
                order.reason = f"{note} · {bnote}"; order.fill_price = px; closed += 1
                charged += self._liq_charge(db, user, order, ins, px)
                n = filled // ins.lot_size
                detail.append(f"{n} lot{'s' if n != 1 else ''} of {p.symbol} at {_px_words(p.exchange, px)}")
            self._emit(user.id, {"type": "order", "order": self.order_dict(order)})
        db.flush()
        for o in exits:
            # the position this order was to close is gone (or the order never had one): cancelled, with the
            # words a margin call has always given; an order whose position is still (partly) open stays
            _p = self._position(db, user.id, o.token)
            if o.status == "CANCELLED" or (o.status == "OPEN" and (_p is None or not _p.qty)):
                o.status = "CANCELLED"; o.margin_blocked = 0.0; o.reason = "Cancelled — margin call"
        if closed:
            self._ledger(db, user, 0.0, "LIQUIDATION", note)
            db.commit()
            self._user_alert(db, user, "Position liquidated",
                             "Squared off at market: " + "; ".join(detail) + ".\nReason: margin call — your losses used up the "
                             "margin on your positions."
                             + (f"\nAuto square-off charge: ₹{charged:,.2f}." if charged else ""))
            log.warning("LIQUIDATION user=%s positions=%d %s", user.username, closed, note)
            self._emit(user.id, {"type": "refresh", "message": "Margin call: your positions were liquidated at market"})
        else:
            db.commit()

    # ---- expiry settlement ------------------------------------------------------
    async def expiry_loop(self):
        while True:
            _wd.beat("expiry")
            try:
                await self._settle_expired()
            except Exception:
                log.exception("expiry settlement failed")
            try:
                await self.session_end_pass()
            except Exception:
                log.exception("session-end pass failed")
            await asyncio.sleep(60)

    def _settle_underlying(self, ins, p, need_spot: bool):
        """(price, wait) of the underlying an expiring contract is settled against.
        price None = no usable underlying (the caller falls back to the order book for a future).
        wait True  = the underlying is not streaming yet; it has been asked for, try again on a later pass.
        need_spot  = a future must be settled against a real underlying market (index, stock cash price,
                     currency spot); the 'nearest future' stand-in used for options would be the contract itself."""
        if ins.exchange == "CDS":
            # currency: the spot rate (the exchange uses the day's reference rate), quoted like the contract
            fx = getattr(self.feed, "forex", None)
            base = (ins.name or "")[:3].upper()
            try:
                r = fx._quote_to_inr_live(base) if (fx and fx.connected and base and (ins.name or "").upper().endswith("INR")) else None
            except Exception:
                r = None
            if r and r > 0:
                r = r * 100 if base == "JPY" else r                  # JPYINR is quoted per 100 yen
                ref = self.value_price(p) or self.feed.ltp(p.token) if not ins.strike else self.feed.ltp(self.feed.index_token_for(ins.name) or -1)
                if not ref or abs(r - ref) / ref <= 0.03:             # a rate that is not near the contract is not this pair's rate
                    return round(r, 4), False
            if need_spot:
                return None, False
        ut = self.feed.index_token_for(ins.name) or -1
        ui = self.feed.instruments.get(ut)
        if need_spot and (ui is None or ui.segment != "INDICES"):
            return None, False
        if ins.exchange in ("NFO", "BFO") and ui is not None and ui.segment == "INDICES":
            avg, wait = self._expiry_average(ut, p.expiry)
            if wait:
                return None, True
            if avg is not None:
                return avg, False
        if ui is not None and not self.feed.live(ut):
            # The underlying is not being streamed, so its price in memory is frozen (minutes or days
            # old) — settling against it pays the wrong amount, and a user could arrange which old price
            # that is. Start the stream and settle on a later pass; after three minutes without a new
            # price, settle on the last known one rather than leave the position open for ever.
            first = self._und_wait.setdefault(ut, time.time())
            if time.time() - first < 180:
                if ut not in self._und_pinned:
                    self._und_pinned.add(ut); self._pin([ut])
                return None, True
        else:
            self._und_wait.pop(ut, None)
        und = self.feed.ltp(ut)
        if ui is not None and ui.instrument_type == "FUT":
            # the underlying is itself a future (commodities): the middle of its order book, not its last
            # trade, which on a thin contract can be old and far from where it can be dealt
            t = self.feed.prices.get(ut) or {}
            if t.get("bid") and t.get("ask") and t["ask"] >= t["bid"] > 0:
                und = (t["bid"] + t["ask"]) / 2
        if und is not None and need_spot:
            ref = self.value_price(p) or self.feed.ltp(p.token)
            if ref and abs(und - ref) / ref > 0.05:                   # a spot print that far from the future is a bad tick
                return None, False
        return und, False

    EXP_AVG_WAIT = 600      # seconds an expired contract waits for its underlying's 3:00-3:30 pm average

    def _expiry_average(self, ut: int, expiry: str):
        """(average, wait) for an NSE / BSE contract that expired on `expiry` (from 7 Dec 2026 such a contract is
        settled at its underlying's average price of 3:00 to 3:30 pm, see market_calendar). (None, False) = the
        rule does not apply, the feed cannot give the average, or it did not arrive in ten minutes: the caller
        then settles on the underlying's own price as before, and the log says so."""
        from datetime import date as _date
        from .market_calendar import eq_new_rules
        try:
            if not eq_new_rules(_date.fromisoformat(expiry)) or not getattr(self.feed, "has_expiry_average", False):
                return None, False
        except ValueError:
            return None, False
        rec = self._exp_avg.setdefault((ut, expiry), {"v": None, "first": time.time(), "last": 0.0})
        if rec["v"] is not None:
            live = self.feed.ltp(ut)
            if live and abs(rec["v"] - live) / live > 0.05:
                if not rec.get("warned"):
                    rec["warned"] = True
                    log.error("3:00-3:30 pm average %s of underlying %s is more than 5%% from its price %s: not used", rec["v"], ut, live)
                return None, False
            return rec["v"], False
        if time.time() - rec["first"] < self.EXP_AVG_WAIT:
            return None, True
        if not rec.get("warned"):
            rec["warned"] = True
            log.error("no 3:00-3:30 pm average for underlying %s on %s after %d s: settling on its price now", ut, expiry, self.EXP_AVG_WAIT)
        return None, False

    async def _fetch_expiry_averages(self, n):
        """Ask the feed (off the event loop, outside the engine lock) for the 3:00-3:30 pm average of every
        underlying that an expired, still unsettled NSE / BSE position needs. The half hour's last bar is
        complete from 3:31 pm."""
        if not getattr(self.feed, "has_expiry_average", False):
            return
        from datetime import date as _date
        from .market_calendar import eq_new_rules
        today, hm = n.date().isoformat(), n.strftime("%H:%M")
        need = set()
        db = SessionLocal()
        try:
            for p in db.query(Position).filter(Position.is_closed == False, Position.exchange.in_(["NFO", "BFO"])).all():   # noqa: E712
                ins = self.feed.instruments.get(p.token)
                if not p.qty or not p.expiry or ins is None or not self.expired(ins, p.exchange, p.expiry, n):
                    continue
                try:
                    if not eq_new_rules(_date.fromisoformat(p.expiry)):
                        continue
                except ValueError:
                    continue
                if p.expiry == today and hm < "15:31":
                    continue
                ut = self.feed.index_token_for(ins.name) or -1
                ui = self.feed.instruments.get(ut)
                if ui is None or ui.segment != "INDICES":
                    continue
                rec = self._exp_avg.get((ut, p.expiry))
                if rec and (rec["v"] is not None or time.time() - rec.get("last", 0) < 20):
                    continue
                need.add((ut, p.expiry))
        finally:
            db.close()
        for ut, day in need:
            rec = self._exp_avg.setdefault((ut, day), {"v": None, "first": time.time(), "last": 0.0})
            rec["last"] = time.time()
            try:
                v = await asyncio.get_event_loop().run_in_executor(None, self.feed.expiry_average, ut, _date.fromisoformat(day))
            except Exception:
                log.exception("3:00-3:30 pm average of underlying %s failed", ut)
                v = None
            if v and v > 0:
                rec["v"] = round(float(v), 2)
                log.info("3:00-3:30 pm average of underlying %s on %s: %s", ut, day, rec["v"])

    async def _settle_expired(self):
        n = ist_now()
        today = n.date().isoformat()
        hm = n.strftime("%H:%M")
        try:
            await self._fetch_expiry_averages(n)
        except Exception:
            log.exception("expiry averages")
        async with self._lock:
            if self.week_hold:
                return
            db = SessionLocal()
            try:
                # An option is settled against its underlying, so that price must be live when the moment
                # comes: keep the underlying of every open option position streaming (the nearest future
                # of a commodity or currency changes from month to month).
                und_of = {}
                for p in db.query(Position).filter_by(is_closed=False).all():
                    ins = self.feed.instruments.get(p.token)
                    if not p.qty or not ins or ins.instrument_type not in ("CE", "PE"):
                        continue
                    if ins.name not in und_of:
                        und_of[ins.name] = self.feed.index_token_for(ins.name)
                    ut = und_of[ins.name]
                    if ut and ut in self.feed.instruments and ut not in self.feed._refcount:
                        self._pins.discard(ut); self._pin([ut])
                listed = {i.exchange for i in self.feed.instruments.values()}
                for p in db.query(Position).filter_by(is_closed=False).all():
                    if not p.expiry:
                        continue
                    ins = self.feed.instruments.get(p.token)
                    if self.expired(ins, p.exchange, p.expiry, n):
                        if ins is None and p.exchange not in ("CRYPTO", "FOREX") and p.exchange not in listed:
                            # The contract list of this exchange is not loaded at all (the site restarted in
                            # the night and the day's broker login has not been done). Without it the engine
                            # knows neither the strike nor the underlying, and has seen no price today:
                            # settling now would pay yesterday's closing price, whatever happened today (an
                            # option that expired worthless was paid out at yesterday's premium, found
                            # 19 Nov 2026). Wait for the list; with it the contract settles the usual way.
                            if p.id not in self._unsettled_warned:
                                self._unsettled_warned.add(p.id)
                                log.error("cannot settle %s for user %s yet: today's %s contract list is not loaded (price feed login needed)",
                                          p.symbol, p.user_id, p.exchange)
                            continue
                        if ins is None and p.exchange in ("CRYPTO", "FOREX"):
                            # Without the contract we know neither its strike nor what one point is worth
                            # in rupees; settling anyway would use the last quote times 1 (ten times too
                            # much on a BTC option). Wait until the feed lists it again.
                            if p.id not in self._unsettled_warned:
                                self._unsettled_warned.add(p.id)
                                log.error("cannot settle %s for user %s: contract no longer listed by the feed", p.symbol, p.user_id)
                            continue
                        if ins is not None and not self.feed_up(ins):
                            # The contract's price feed is down (or silent) at the moment it expires: every
                            # price in memory, the underlying's too, is as old as the outage. With the feed
                            # down since 3:20 pm a NIFTY future and a put were settled at 3:40 pm against the
                            # index of 3:20 pm while the real close was 2% lower (72,900 coins too much on the
                            # one, 145,800 too little on the other, found 21 Nov 2026). Wait for the feed: the
                            # underlying then has to deliver a new price first (see _settle_underlying).
                            if p.id not in self._unsettled_warned:
                                self._unsettled_warned.add(p.id)
                                log.error("cannot settle %s for user %s yet: its price feed is down", p.symbol, p.user_id)
                            continue
                        ltp = None
                        is_opt = bool(ins and ins.instrument_type in ("CE", "PE"))
                        is_fut = bool(ins and ins.instrument_type == "FUT")
                        if is_opt or (is_fut and ins.exchange in ("NFO", "BFO", "CDS")):
                            # Exchange rule: the contract is settled against its underlying market, never at
                            # its own last trade. Options: intrinsic value. Index, stock and currency futures:
                            # the underlying's price itself.
                            und, wait = self._settle_underlying(ins, p, need_spot=is_fut)
                            if wait:
                                continue
                            if und is not None:
                                if is_opt:
                                    ltp = max(0.0, (und - ins.strike) if ins.instrument_type == "CE" else (ins.strike - und))
                                else:
                                    ltp = und
                        if ltp is None and not (ins and ins.instrument_type in ("CE", "PE")):
                            # A future (or anything that is not an option) settles at the price the position
                            # could last be closed at: the exit side of the order book at the close (bid for
                            # a long, ask for a short), the same closing price the screens show. NOT the last
                            # traded price: on a thin contract that can be hours old and far from the book,
                            # and a user could buy at the ask below it and be settled at it for a free profit.
                            ltp = self.value_price(p)
                            if ltp is None:
                                ltp = self.feed.ltp(p.token)
                            # ...and where nobody is quoting on that side, never beyond the other side of
                            # the book (see weekly.inside_book: sellers only and an old last trade above
                            # their offer paid a buyer at the offer the difference, 21 Nov 2026)
                            from .weekly import inside_book as _inside
                            ltp = _inside(self, p, ltp)
                        if ltp is None and is_opt:
                            # No price for the underlying, also after the three-minute wait above. The option's
                            # own last trade is not a settlement price: it can be hours old, and an option that
                            # expired worthless was paid out at the premium of that morning (5 lots of a crude
                            # call worth nothing settled at 420: 210,000 coins, found 21 Nov 2026). Wait for
                            # the underlying, as for a contract whose list is not loaded.
                            if p.id not in self._unsettled_warned:
                                self._unsettled_warned.add(p.id)
                                log.error("cannot settle %s for user %s yet: no price for its underlying", p.symbol, p.user_id)
                            continue
                        if ltp is None:
                            ltp = self.feed.ltp(p.token)
                        if ltp is None:
                            ltp = p.avg_price
                        user = db.get(User, p.user_id)
                        realised = (ltp - p.avg_price) * p.qty * self.vf(ins)
                        p.realised_pnl = round(p.realised_pnl + realised, 2)
                        # Commission on the closing trade of an expiry (owner's decision, 26 Nov 2026): an expiring
                        # contract is simply squared off, so it carries the ordinary exit commission of its market
                        # like any other closing order, also an option that expires worthless (there the percentage
                        # of nothing is nothing and the flat fee per order remains). Never the auto square-off charge.
                        _side = "SELL" if p.qty > 0 else "BUY"
                        comm = self.commission(db, ins, max(0.0, ltp or 0.0), abs(p.qty)) if ins is not None else 0.0
                        db.add(Trade(user_id=user.id, token=p.token, symbol=p.symbol, exchange=p.exchange,
                                     side=_side, qty=abs(p.qty), price=ltp,
                                     realised_pnl=round(realised, 2), commission=comm))
                        # (the text only: an option's value, index minus strike, is not a round number inside the
                        # computer, and the ledger read "settled @ 2430.0000000000036"; found 25 Nov 2026)
                        said = round(ltp, 4)
                        self._ledger(db, user, realised, "EXPIRY_SETTLEMENT", f"{p.symbol} settled @ {said}")
                        if comm > 0:
                            self._ledger(db, user, -comm, "COMMISSION",
                                         f"{self.commission_label(db, ins)} on expiry settlement: {_side} {abs(p.qty)} {p.symbol} @ {said} (₹{ltp * abs(p.qty) * self.vf(ins):,.0f})")
                        p.qty = 0; p.margin_blocked = 0.0; p.is_closed = True
                        db.commit()
                        self._emit(user.id, {"type": "refresh", "message": f"{p.symbol} expired and settled at {said}"})
                # cancel open orders on expired contracts
                for o in db.query(Order).filter_by(status="OPEN").all():
                    ins = self.feed.instruments.get(o.token)
                    if ins and self.expired(ins, now=n):
                        o.status = "CANCELLED"; o.reason = "contract expired"; o.margin_blocked = 0.0
                db.commit()
                self.release_pins(db)
            finally:
                db.close()

    # ---- serialisers ----------------------------------------------------------------
    @staticmethod
    def public_reason(reason):
        """The order's note as a user sees it (owner's decision, 2 Dec 2026): a fill that carries the market
        slippage shows its fill price only — not the book prices it was matched against, nor the slippage line.
        The full note stays on the order for the owner's panel. Nothing is replaced by other figures."""
        r = reason or ""
        cut = [r.index(m) for m in ("fair price:", "market slippage") if m in r]
        if not cut:
            return reason
        r = r[:min(cut)].rstrip("; ").strip()
        if r.startswith("matched vs book"):
            r = r.split("; ", 1)[1] if "; " in r else ""
        return r or None

    @staticmethod
    def order_dict(o: Order, full: bool = False) -> dict:
        d = Engine._order_dict(o)
        if not full:
            d["reason"] = Engine.public_reason(d["reason"])
        return d

    @staticmethod
    def _order_dict(o: Order) -> dict:
        return {"id": o.id, "token": o.token, "symbol": o.symbol, "exchange": o.exchange, "side": o.side, "leverage": o.leverage,
                "order_type": o.order_type, "lots": o.lots, "qty": o.qty, "limit_price": o.limit_price,
                "validity": o.validity or "DAY", "product": o.product or "NRML",
                "trigger_price": o.trigger_price, "status": o.status, "fill_price": o.fill_price,
                "reason": o.reason, "carry_note": o.carry_note or "", "created_at": o.created_at.isoformat() + "Z",
                "updated_at": (o.updated_at or o.created_at).isoformat() + "Z"}

    def position_dict(self, p: Position) -> dict:
        ltp = self.feed.ltp(p.token)
        mk = self.value_price(p)
        if ltp is None and mk is not None:
            ltp = mk                                  # last price seen, shown while the exchange is shut
        vf = self.pvf(p) or 0.0                        # 0 = contract not listed and no factor remembered: not valued
        # "at_close" tells the screens that the figure stands on the closing price and must not be re-priced from
        # the quotes in the browser: while the market is shut, and (25 Nov 2026) also in the first moments of a
        # session, until its first price. There the server already kept the closing price (owner's decision of
        # 21 Nov) but the flag was off, so the position card and the Unrealised figure above it were re-priced
        # from the old book or a stray weekend quote while Available Balance stood on the closing price.
        unreal = round((mk - p.avg_price) * p.qty * vf, 2) if (mk is not None and p.qty and vf) else 0.0
        lev = None
        if p.exchange in ("CRYPTO", "FOREX") and p.margin_blocked and mk and vf:
            lev = round(abs(p.qty) * mk * vf / p.margin_blocked)      # effective leverage of the position
        return {"id": p.id, "token": p.token, "symbol": p.symbol, "exchange": p.exchange, "lot_size": p.lot_size, "value_factor": vf, "leverage": lev,
                "qty": p.qty, "lots": p.qty // p.lot_size if p.lot_size else 0, "avg_price": round(p.avg_price, 5),
                "ltp": ltp, "mark": mk, "at_close": bool(p.last_mark is not None and (self.at_close_price(p) or self.awaiting_first_price(p))), "unrealised": unreal, "realised": round(p.realised_pnl, 2),
                "margin": round(p.margin_blocked, 2), "expiry": p.expiry, "is_closed": p.is_closed,
                "product": p.product or "NRML", **self.carry_fields(p, unreal, vf)}

    @staticmethod
    def carry_fields(p: Position, unreal: float, vf: float) -> dict:
        """For a position carried over a weekly cut-off: the user's own average, what earlier weeks already
        settled on the lots still open, and the total since entry (settled earlier + this week)."""
        if not (p.carried_week and p.entry_avg is not None and p.qty):
            return {"carried_week": None, "entry_avg": None, "settled_earlier": 0.0, "total_since_entry": unreal}
        earlier = round((p.avg_price - p.entry_avg) * p.qty * vf, 2)
        return {"carried_week": p.carried_week, "entry_avg": round(p.entry_avg, 5), "settled_earlier": earlier,
                "total_since_entry": round(earlier + unreal, 2)}
