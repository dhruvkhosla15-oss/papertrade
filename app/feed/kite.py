"""
Zerodha Kite Connect feed.

Flow: admin clicks "Connect Zerodha" -> Kite login page -> redirect back with
request_token -> we exchange it for an access_token (valid until ~6 AM next day)
-> download instrument master -> open KiteTicker WebSocket.
"""
import asyncio
import logging
import time
import threading
from datetime import date, datetime, timedelta
from typing import List
from kiteconnect import KiteConnect, KiteTicker

from .base import PriceFeed, Instrument
from ..config import CURRENCY_PAIRS, ALLOWED_UNDERLYINGS, ALLOW_STOCK_FNO
from .base import INDEX_NAMES


def _in_reactor(fn, *args):
    """Run fn on the price library's background loop when that loop is running; before the loop has ever
    started, run it here (KiteTicker.connect then starts the loop in its own thread)."""
    try:
        from twisted.internet import reactor
        if reactor.running:
            reactor.callFromThread(_guard, fn, *args)
            return None
    except Exception:
        pass
    return _guard(fn, *args)


def _guard(fn, *args):
    try:
        return fn(*args)
    except Exception as e:
        log.warning("zerodha ticker call %s failed: %s", getattr(fn, "__name__", fn), e)


def ist_today() -> str:
    """Today's date in India. The server's own clock is on UTC, where the day changes at 5:30 am IST."""
    return (datetime.utcnow() + timedelta(hours=5, minutes=30)).date().isoformat()

log = logging.getLogger("kite")

# MCX contract multipliers (units per lot). Price is quoted per unit; P&L = price diff x multiplier x lots.
MCX_MULTIPLIER = {
    "GOLD": 100, "GOLDM": 10, "GOLDGUINEA": 1, "GOLDPETAL": 1, "GOLDTEN": 1,
    "SILVER": 30, "SILVERM": 5, "SILVERMIC": 1,
    "CRUDEOIL": 100, "CRUDEOILM": 10, "NATURALGAS": 1250, "NATGASMINI": 250,
    "COPPER": 2500, "COPPERM": 250, "ZINC": 5000, "ZINCMINI": 1000, "ALUMINIUM": 5000, "ALUMINI": 1000,
    "LEAD": 5000, "LEADMINI": 1000, "NICKEL": 1500, "TIN": 1000,
    "MENTHAOIL": 360, "COTTONCNDY": 48, "COTTON": 48, "KAPAS": 200, "CPO": 1000, "RUBBER": 10, "CARDAMOM": 100,
}
# NSE currency futures/options: Zerodha quotes lot_size=1 (one lot); contract = 1,000 units of the base
# currency (JPYINR is priced per 100 JPY for a 1,00,000 JPY contract -> also x1000).
CDS_MULTIPLIER = {"USDINR": 1000, "EURINR": 1000, "GBPINR": 1000, "JPYINR": 1000}
CDS_UNIT = {"USDINR": "USD 1,000", "EURINR": "EUR 1,000", "GBPINR": "GBP 1,000", "JPYINR": "JPY 1,00,000 (price per 100 JPY)"}
# Human-readable contract size (shown on the order ticket)
MCX_UNIT = {
    "GOLD": "1 kg (price per 10 g)", "GOLDM": "100 g (price per 10 g)", "GOLDGUINEA": "8 g", "GOLDPETAL": "1 g", "GOLDTEN": "10 g",
    "SILVER": "30 kg (price per kg)", "SILVERM": "5 kg (price per kg)", "SILVERMIC": "1 kg",
    "CRUDEOIL": "100 barrels", "CRUDEOILM": "10 barrels", "NATURALGAS": "1,250 mmBtu", "NATGASMINI": "250 mmBtu",
    "COPPER": "2,500 kg", "COPPERM": "250 kg", "ZINC": "5 MT (price per kg)", "ZINCMINI": "1 MT (price per kg)",
    "ALUMINIUM": "5 MT (price per kg)", "ALUMINI": "1 MT (price per kg)", "LEAD": "5 MT (price per kg)", "LEADMINI": "1 MT (price per kg)",
    "NICKEL": "1,500 kg", "MENTHAOIL": "360 kg", "COTTONCNDY": "48 candies", "KAPAS": "4 MT (price per 20 kg)",
    "CPO": "10 MT (price per 10 kg)", "RUBBER": "1 MT (price per 100 kg)", "CARDAMOM": "100 kg", "COTTON": "48 candies",
}
MCX_MULTIPLIER.update({k: int(v) for k, v in
                       (p.split(":") for p in __import__("os").getenv("PT_MCX_MULTIPLIERS", "").split(",") if ":" in p)})

INDEX_SYMBOLS = {"NIFTY": ("NSE", "NIFTY 50"), "BANKNIFTY": ("NSE", "NIFTY BANK"),
                 "SENSEX": ("BSE", "SENSEX"), "FINNIFTY": ("NSE", "NIFTY FIN SERVICE"),
                 "MIDCPNIFTY": ("NSE", "NIFTY MID SELECT"), "BANKEX": ("BSE", "BANKEX")}


class KiteFeed(PriceFeed):
    name = "kite"

    cds_all: dict = {}

    def __init__(self, api_key: str, api_secret: str):
        super().__init__()
        self.api_key = api_key
        self.api_secret = api_secret
        self.kite = KiteConnect(api_key=api_key)
        self.access_token = None
        self.ticker: KiteTicker | None = None
        self.token_date: str | None = None
        self.status_msg = "Market data not connected"
        self.refused = False       # Zerodha turned today's login down (it wipes every login at about 7 am)
        self._refusals = 0

    # ---- auth --------------------------------------------------------------
    def login_url(self) -> str:
        return self.kite.login_url()

    def set_access_token(self, access_token: str, token_date: str):
        """Reuse a token saved earlier today."""
        self.access_token = access_token
        self.token_date = token_date
        self.refused = False; self._refusals = 0
        self.kite.set_access_token(access_token)

    def exchange_request_token(self, request_token: str) -> str:
        data = self.kite.generate_session(request_token, api_secret=self.api_secret)
        self.set_access_token(data["access_token"], ist_today())
        return data["access_token"]

    def token_valid_today(self) -> bool:
        return bool(self.access_token) and self.token_date == ist_today() and not self.refused

    # ---- instruments --------------------------------------------------------
    def download_instruments(self):
        items: List[Instrument] = []
        eq_rows = {}   # NSE cash rows by tradingsymbol -> used as spot for stock F&O
        for exch in ("NSE", "BSE"):
            for row in self.kite.instruments(exch):
                if row["segment"] == "INDICES":
                    for name, (ex, sym) in INDEX_SYMBOLS.items():
                        if ex == exch and row["tradingsymbol"] == sym:
                            items.append(Instrument(row["instrument_token"], name, name, exch, "INDICES",
                                                    "EQ", "", 0, 1, 0.05))
                elif exch == "NSE" and row["instrument_type"] == "EQ" and row["segment"] == "NSE":
                    eq_rows[row["tradingsymbol"]] = row
        stock_names = set()
        for exch in ("NFO", "BFO", "MCX", "CDS"):
            for row in self.kite.instruments(exch):
                if exch == "CDS":
                    self.cds_all.setdefault(row["name"], set()).add((row["instrument_type"], int(row["lot_size"] or 0), float(row["tick_size"] or 0)))
                    if row["name"] not in CURRENCY_PAIRS:
                        continue
                elif exch != "MCX" and row["name"] not in ALLOWED_UNDERLYINGS:
                    if not (ALLOW_STOCK_FNO and exch == "NFO" and row["name"] not in INDEX_NAMES and row["name"] in eq_rows):
                        continue
                    stock_names.add(row["name"])
                exp = row["expiry"]
                exp_s = exp.isoformat() if isinstance(exp, (date, datetime)) else (str(exp)[:10] if exp else "")
                items.append(Instrument(row["instrument_token"], row["tradingsymbol"], row["name"], exch,
                                        row["segment"], row["instrument_type"], exp_s,
                                        float(row["strike"] or 0), int(row["lot_size"] or 1),
                                        float(row["tick_size"] or 0.05)))
        # spot price for each stock underlying = its NSE cash quote (view-only, not tradable)
        for n in sorted(stock_names):
            r = eq_rows[n]
            items.append(Instrument(r["instrument_token"], n, n, "NSE", "INDICES", "EQ", "", 0, 1,
                                    float(r["tick_size"] or 0.05)))
        log.info("stock F&O underlyings: %d", len(stock_names))
        # Zerodha's instrument dump quotes MCX quantities in *lots* (lot_size=1) and omits the
        # contract multiplier. P&L and margin need the real multiplier, so apply it here.
        fixed, unknown = 0, set()
        kept = []
        raw_cds = {}
        self.cds_seen = sorted({i.name for i in items if i.exchange == "CDS"})
        for i in items:
            if i.exchange == "MCX" and i.lot_size <= 1:
                mult = MCX_MULTIPLIER.get(i.name)
                if mult:
                    i.lot_size = mult; fixed += 1
                    i.lot_label = MCX_UNIT.get(i.name, "")
                else:
                    unknown.add(i.name)
                    continue  # unknown contract size -> don't offer it rather than risk wrong P&L
            elif i.exchange == "CDS":
                raw_cds.setdefault(i.name, i.lot_size)
                if i.lot_size <= 1:
                    i.lot_size = CDS_MULTIPLIER.get(i.name, 1000)
                i.lot_label = CDS_UNIT.get(i.name, "")
            kept.append(i)
        self.cds_raw_lots = raw_cds
        if raw_cds:
            log.info("currency derivatives: %s (raw lot sizes from Zerodha: %s); all CDS names: %s", sorted(raw_cds), raw_cds, sorted(self.cds_all))
        items = kept
        self.load_instruments(items)
        log.info("loaded %d instruments (MCX multiplier applied to %d; unknown multiplier for %s)",
                 len(items), fixed, sorted(unknown) or "none")

    # ---- websocket ----------------------------------------------------------
    async def start(self, loop):
        await super().start(loop)
        if self.token_valid_today():
            self.connect()

    def connect(self):
        """Call after a valid access token is present."""
        try:
            self.download_instruments()
        except Exception as e:  # token invalid etc.
            self.status_msg = f"instrument download failed: {e}"
            self.connected = False
            return
        if self.ticker:
            _in_reactor(self.ticker.close)
        self.ticker = KiteTicker(self.api_key, self.access_token, reconnect=True, reconnect_max_tries=300)
        self.ticker.on_ticks = self._on_ticks
        self.ticker.on_connect = self._on_connect
        self.ticker.on_close = self._on_close
        self.ticker.on_error = self._on_error
        self.ticker.on_reconnect = lambda ws, n: log.info("ticker reconnect %s", n)
        self.ticker.on_noreconnect = lambda ws: self._set_status(False, "ticker gave up reconnecting")
        # The price library runs on one background loop (Twisted's reactor) for the life of the site. Once it
        # is running, a new connection must be handed to that loop, not opened from this thread: when the loop
        # had nothing left to do (after a refused login stopped its retries) a connection opened from here was
        # never picked up, and the 24 Nov morning login sat at "connecting" until the site was restarted.
        _in_reactor(self.ticker.connect, True)
        self.status_msg = "connecting to Kite ticker..."

    def disconnect(self):
        """Master-initiated: close the ticker and stop streaming until reconnect()/connect()."""
        self.paused = True
        if self.ticker:
            _in_reactor(self.ticker.close)
            self.ticker = None
        self._set_status(False, "Live feed paused by master")

    def reconnect(self):
        """Master-initiated: re-establish the ticker with today's token (no Zerodha login needed)."""
        self.paused = False
        if not self.token_valid_today():
            self._set_status(False, self.REFUSED_MSG if self.refused else "Today's Zerodha login is needed first")
            return False
        self.connect()
        return True

    def _set_status(self, connected, msg):
        self.connected = connected
        self.status_msg = msg

    def _on_connect(self, ws, response):
        try:
            self.restart_live(self.own_tokens())   # prices in memory are from before the outage: wait for new ones
        except Exception:
            log.exception("could not mark prices as waiting for a new tick")
        self._refusals = 0
        self._set_status(True, "Live market data")
        toks = list(self._refcount)
        if toks:
            ws.subscribe(toks)
            ws.set_mode(ws.MODE_FULL, toks)

    def _on_error(self, ws, code, reason):
        log.warning("ticker error %s %s", code, reason)
        self._maybe_refused(ws, reason)

    def _on_close(self, ws, code, reason):
        if getattr(self, "paused", False):
            return
        if self._maybe_refused(ws, reason):
            return
        self._set_status(False, "Market data disconnected — reconnecting")

    REFUSED_MSG = "Zerodha refused the login — log in to Zerodha again"

    def _maybe_refused(self, ws, reason) -> bool:
        """Zerodha answers 403 when the login it was given no longer counts (it wipes every login at about
        7 am; one made at 6 am is dead an hour later). Retrying the same login can never work: after three
        refusals in a row stop retrying, say so plainly, and ask for a fresh login. Until 19 Nov 2026 the
        site kept retrying for hours (300 errors) and offered only "Reconnect", which reused the dead login."""
        if self.refused:
            return True
        if "403" not in str(reason):
            return False
        if self.token_date and self.token_date != ist_today():
            # Yesterday's login running out at about 7 am is expected every day, not a fault: stop retrying
            # at once, wait quietly for today's login, send no alarm (owner, 24 Nov 2026: alarms at 7:06 am
            # although he logs in after 7:30 as asked).
            if self.ticker:
                _in_reactor(self.ticker.close)
            self._set_status(False, "Today's Zerodha login is needed first (yesterday's login has run out)")
            return True
        self._refusals += 1
        if self._refusals < 3:
            return False
        self.refused = True
        if self.ticker:
            _in_reactor(self.ticker.close)
        self._set_status(False, self.REFUSED_MSG)
        log.warning("zerodha refused the login three times: waiting for a fresh login")
        def tell():
            try:
                from ..probe import _telegram
                _telegram("⚠️ limefx: Zerodha refused the login, so NSE / BSE / MCX / Currency prices are off. "
                          "Log in again: https://www.limefx.in/auth/kite/login (or Master → Settings → Log in to Zerodha).")
            except Exception:
                pass
        threading.Thread(target=tell, daemon=True).start()
        return True

    _rq_lock = threading.Lock()        # one caller at a time talks to the broker
    _rq_mu = threading.Lock()          # guards the two dicts below
    _rq_last = 0.0
    _rq_pending: set = set()           # contracts somebody is waiting for
    _rq_done: dict = {}                # token -> (time fetched, parsed price)
    _rq_failed = 0.0                   # when the broker last gave no answer to such a request

    def refresh_quote(self, token: int):
        """A fresh snapshot of one contract (price and order book) straight from the broker, for an order whose
        streamed price is a few seconds old (owner's decision of 2 Dec 2026: no fill on an old price). The
        broker allows about one such request a second, so one request carries every contract that is being
        waited for at that moment: nobody waits much more than a second, however many orders arrive together.
        Returns the price in the same shape as a streamed one, or None. Runs off the event loop."""
        ins = self.instruments.get(token)
        if not ins or not self.kite:
            return None
        asked = time.time()
        with self._rq_mu:
            KiteFeed._rq_pending.add(token)
        with self._rq_lock:
            with self._rq_mu:
                got = KiteFeed._rq_done.get(token)
                if got and got[0] >= asked:          # the request before ours already carried this contract
                    KiteFeed._rq_pending.discard(token)
                    return [got[1]]
                if KiteFeed._rq_failed >= asked:
                    # The request that ran while this order waited got no answer from the broker. The order is
                    # told "try again" now, as the first one was. Before, every waiting order then asked the
                    # broker again, one after the other, each for up to the broker's 7-second time-out: with
                    # the broker not answering, one user pressing Buy once a second on a late contract kept
                    # another user's order waiting 62 seconds for its refusal (found 4 Dec 2026).
                    KiteFeed._rq_pending.discard(token)
                    return None
            wait = KiteFeed._rq_last + 1.05 - time.time()
            if wait > 0:
                time.sleep(min(wait, 1.05))
            with self._rq_mu:
                batch = [t for t in KiteFeed._rq_pending if t in self.instruments][:200]
                KiteFeed._rq_pending.clear()
            if token not in batch:
                batch.append(token)
            keys = {f"{self.instruments[t].exchange}:{self.instruments[t].symbol}": t for t in batch}
            KiteFeed._rq_last = time.time()
            try:
                res = self.kite.quote(list(keys)) or {}
            except Exception as e:
                log.warning("fresh quote failed %s: %s", ins.symbol, e)
                KiteFeed._rq_failed = time.time()
                return None
            now = time.time()
            mine = None
            for key, tok in keys.items():
                try:
                    d = self._quote_to_price(tok, res.get(key))
                except Exception:
                    log.exception("fresh quote unreadable for %s", key)
                    d = None
                if d is None:
                    continue
                if tok == token:
                    mine = d
                with self._rq_mu:
                    KiteFeed._rq_done[tok] = (now, d)
            with self._rq_mu:
                for k in [k for k, v in KiteFeed._rq_done.items() if now - v[0] > 30]:
                    KiteFeed._rq_done.pop(k, None)
            return [mine] if mine else None

    has_expiry_average = True

    def expiry_average(self, token: int, day, now=None):
        """Average price of an underlying (an index, or a stock's NSE cash quote) from 3:00 to 3:30 pm on
        `day`, from the broker's one-minute history. A stock: weighted by each minute's traded volume. An
        index has no volume of its own: the mean of its 30 one-minute closing values. (The exchange works
        the index out from each constituent's own weighted average, and a stock across all exchanges; this
        comes within a few points of it.) None until the half hour's bars are (nearly) all there."""
        if not self.kite or token not in self.instruments or not self.token_valid_today():
            return None
        from datetime import time as _t
        rows = self.kite.historical_data(token, datetime.combine(day, _t(15, 0)), datetime.combine(day, _t(15, 29, 59)), "minute") or []
        bars = []
        for r in rows:
            d = r.get("date")
            d = d.replace(tzinfo=None) if hasattr(d, "replace") else None
            if d is not None and d.date() == day and d.hour == 15 and d.minute < 30:
                bars.append(r)
        if len(bars) < 27:            # 30 minutes; a quiet stock can miss a minute or two
            return None
        if len(bars) < 30 and (now or datetime.utcnow() + timedelta(hours=5, minutes=30)) < datetime.combine(day, _t(15, 36)):
            # The last minutes of the half hour can reach the broker's history a little late. An average worked
            # out at 3:31 pm from 27 of the 30 minutes is not the half hour's average (an index that fell 60
            # points over the last three minutes: 4 points off, 300 coins a NIFTY lot). Until 3:36 pm only the
            # complete half hour counts; the contract waits meanwhile, as it does for the average itself.
            return None
        vol = sum(float(r.get("volume") or 0) for r in bars)
        if vol > 0:
            return sum((float(r["high"]) + float(r["low"]) + float(r["close"])) / 3.0 * float(r.get("volume") or 0) for r in bars) / vol
        return sum(float(r["close"]) for r in bars) / len(bars)

    def _quote_to_price(self, token: int, q):
        if not q or q.get("last_price") is None:
            return None
        lt = q.get("last_trade_time")
        if isinstance(lt, datetime) and lt.tzinfo is None:
            # the broker's REST answers carry India time without a zone; the stream's times are already right
            from datetime import timezone
            lt = lt.replace(tzinfo=timezone(timedelta(hours=5, minutes=30)))
        t = {"instrument_token": token, "last_price": q["last_price"], "ohlc": q.get("ohlc") or {},
             "depth": q.get("depth") or {}, "last_trade_time": lt,
             "total_buy_quantity": q.get("buy_quantity"), "total_sell_quantity": q.get("sell_quantity")}
        if q.get("volume") is not None:
            t["volume_traded"] = q["volume"]
        if q.get("oi") is not None:
            t["oi"] = q["oi"]
        xt = q.get("timestamp")                      # the exchange's own clock on this quote
        if isinstance(xt, datetime):
            if xt.tzinfo is None:
                from datetime import timezone
                xt = xt.replace(tzinfo=timezone(timedelta(hours=5, minutes=30)))
            t["exchange_timestamp"] = xt
        d = self._parse_ticks([t])[0]
        d["src"] = "fetched"
        return d

    stamps_exchange_time = True      # streamed and fetched prices carry the exchange's own timestamp ("xts")

    def healthy(self, max_lag: float = 3.0) -> bool:
        """True while the stream as a whole is on time (5 Dec 2026): something reached us in the last 5 seconds,
        nothing waited more than a second inside this server in the last 10, and the prices of the last 10
        seconds were typically no more than max_lag behind the exchange's own clock. Asked when a contract has
        sent nothing new since an order arrived: with a healthy stream that means its market has not changed;
        with an unhealthy one it means we do not know, and the order is refused."""
        now = time.time()
        rec = KiteFeed._lag_recent
        if not rec:
            return False
        waits, lags, newest = 0.0, [], None
        for r in reversed(rec):
            if now - r[0] > 10:
                break
            newest = r[0] if newest is None else newest
            waits = max(waits, r[1])
            if r[2] is not None and r[2] < 3600:
                lags.append(r[2])
        if newest is None or now - newest > 5 or waits > 1.0:
            return False
        if max_lag > 0 and lags:
            lags.sort()
            if lags[len(lags) // 2] > max_lag:
                return False
        return True

    # ---- hand-over of streamed prices (4 Dec 2026) ----------------------------------------------------------
    # A trader was still buying at prices 7 to 10 seconds behind the exchange in fast markets. A price used to be
    # stamped with the moment the server got round to it, so one that had waited in the queue (or had left the
    # exchange late) looked new, and the 3-second fresh-price rule let it through. Now:
    #   * a price carries the moment it REACHED us ("ts") and how late it was against the exchange's own clock
    #     ("lag", seconds), so its age is its real age;
    #   * only the newest price of each contract waits for the event loop: a queue can no longer build up;
    #   * both delays are recorded minute by minute for the owner (lag_report).
    _tk_mu = threading.Lock()
    _tk_latest: dict = {}
    _tk_scheduled = False
    _lag_minutes: dict = {}        # "HH:MM" (India time) -> [prices, sum loop wait, max loop wait, timed, sum lag, max lag, lag over 3 s]
    _lag_recent = None             # last few thousand (time, loop wait, lag)

    def _on_ticks(self, ws, ticks):
        # runs in the ticker thread
        rx = time.time()
        out = self._parse_ticks(ticks)
        if not self.loop:
            return
        with self._tk_mu:
            for d in out:
                d["ts"] = rx
                if d.get("xts"):
                    d["lag"] = round(max(0.0, rx - d["xts"]), 2)
                KiteFeed._tk_latest[d["token"]] = d
            if KiteFeed._tk_scheduled:
                return
            KiteFeed._tk_scheduled = True
        self.loop.call_soon_threadsafe(self._drain_ticks)

    def _drain_ticks(self):
        # runs on the event loop
        with self._tk_mu:
            batch = list(KiteFeed._tk_latest.values())
            KiteFeed._tk_latest = {}
            KiteFeed._tk_scheduled = False
        now = time.time()
        try:
            self._lag_note(now, batch)
        except Exception:
            pass
        for d in batch:
            self._publish(d)

    def _lag_note(self, now: float, batch):
        from collections import deque
        if KiteFeed._lag_recent is None:
            KiteFeed._lag_recent = deque(maxlen=6000)
        key = (datetime.utcfromtimestamp(now) + timedelta(hours=5, minutes=30)).strftime("%d %b %H:%M")
        m = KiteFeed._lag_minutes.get(key)
        if m is None:
            m = KiteFeed._lag_minutes[key] = [0, 0.0, 0.0, 0, 0.0, 0.0, 0]
            if len(KiteFeed._lag_minutes) > 1500:
                for k in list(KiteFeed._lag_minutes)[:300]:
                    KiteFeed._lag_minutes.pop(k, None)
        for d in batch:
            wait = max(0.0, now - d["ts"]); lag = d.get("lag")
            m[0] += 1; m[1] += wait; m[2] = max(m[2], wait)
            if lag is not None and lag < 3600:
                m[3] += 1; m[4] += lag; m[5] = max(m[5], lag); m[6] += lag > 3
            KiteFeed._lag_recent.append((now, wait, lag))

    def lag_report(self) -> dict:
        """For the owner: how late streamed prices are. 'wait' = seconds a price waited inside this server before
        it was used; 'lag' = seconds between the exchange's own timestamp and the price reaching this server."""
        now = time.time()
        rec = [r for r in (KiteFeed._lag_recent or []) if now - r[0] <= 60]

        def pct(v, p):
            v = sorted(v)
            return round(v[min(len(v) - 1, int(len(v) * p))], 2) if v else None
        waits = [r[1] for r in rec]; lags = [r[2] for r in rec if r[2] is not None and r[2] < 3600]
        rows = [{"minute": k, "prices": m[0], "wait_avg": round(m[1] / m[0], 2) if m[0] else None, "wait_max": round(m[2], 2),
                 "lag_avg": round(m[4] / m[3], 2) if m[3] else None, "lag_max": round(m[5], 2),
                 "lag_over_3s_pct": round(100.0 * m[6] / m[3], 1) if m[3] else None} for k, m in KiteFeed._lag_minutes.items()]
        return {"subscribed": len(self._refcount),
                "last_minute": {"prices": len(rec), "wait_p50": pct(waits, 0.5), "wait_p99": pct(waits, 0.99), "wait_max": pct(waits, 1.0),
                                "lag_p50": pct(lags, 0.5), "lag_p90": pct(lags, 0.9), "lag_p99": pct(lags, 0.99)},
                "worst_wait": sorted(rows, key=lambda r: -r["wait_max"])[:12],
                "worst_lag": sorted([r for r in rows if r["lag_avg"] is not None], key=lambda r: -r["lag_avg"])[:12],
                "latest": rows[-15:]}

    def _parse_ticks(self, ticks):
        out = []
        for t in ticks:
            d = {"token": t["instrument_token"], "ltp": float(t["last_price"])}
            ohlc = t.get("ohlc") or {}
            if ohlc.get("close"):
                d["close"] = float(ohlc["close"])
                d["change"] = round((d["ltp"] - d["close"]) / d["close"] * 100, 2)
            if "volume_traded" in t:
                d["volume"] = t["volume_traded"]
            if "oi" in t:
                d["oi"] = t["oi"]
            depth = t.get("depth") or {}
            # MCX quantities from Kite are in LOTS; convert to units so they match our lot_size (multiplier)
            ins = self.instruments.get(d["token"])
            m = ins.lot_size if (ins and ins.exchange in ("MCX", "CDS") and ins.lot_size > 1) else 1
            bids = [(float(x["price"]), int(x["quantity"]) * m, int(x.get("orders", 0))) for x in depth.get("buy", []) if x.get("quantity")]
            asks = [(float(x["price"]), int(x["quantity"]) * m, int(x.get("orders", 0))) for x in depth.get("sell", []) if x.get("quantity")]
            if ohlc:
                d["open"], d["high"], d["low"] = ohlc.get("open"), ohlc.get("high"), ohlc.get("low")
            d["tbq"] = (t.get("total_buy_quantity") or 0) * m; d["tsq"] = (t.get("total_sell_quantity") or 0) * m
            if m > 1 and "volume" in d and d["volume"] is not None:
                d["volume"] = d["volume"] * m
            d["qty_in_lots"] = m > 1
            d["bids"] = bids; d["asks"] = asks
            d["bid"] = bids[0][0] if bids else None
            d["ask"] = asks[0][0] if asks else None
            ltt = t.get("last_trade_time")
            if ltt:
                try:
                    d["ltt"] = ltt.timestamp() if hasattr(ltt, "timestamp") else None
                except Exception:
                    pass
            xt = t.get("exchange_timestamp")       # the exchange's own clock on this update (streamed prices only)
            if xt is not None and hasattr(xt, "timestamp"):
                try:
                    d["xts"] = xt.timestamp()
                except Exception:
                    pass
            out.append(d)
        return out

    def _subscribe(self, tokens):
        if self.ticker and self.connected:
            try:
                self.ticker.subscribe(tokens)
                self.ticker.set_mode(self.ticker.MODE_FULL, tokens)
            except Exception as e:
                log.warning("subscribe failed: %s", e)

    def _unsubscribe(self, tokens):
        if self.ticker and self.connected:
            try:
                self.ticker.unsubscribe(tokens)
            except Exception as e:
                log.warning("unsubscribe failed: %s", e)

    # ---- historical candles (cached) -------------------------------------------
    _INTERVALS = {"1m": "minute", "5m": "5minute", "15m": "15minute", "1h": "60minute", "1d": "day"}

    def candles(self, token: int, interval: str):
        if not self.token_valid_today():
            return []
        kint = self._INTERVALS.get(interval, "5minute")
        key = (token, kint)
        now = time.time()
        cached = getattr(self, "_candle_cache", None)
        if cached is None:
            self._candle_cache = cached = {}
        hit = cached.get(key)
        ttl = 30 if kint == "minute" else 90
        if hit and now - hit["ts"] < ttl:
            return hit["data"]
        ins = self.instruments.get(token)
        if not ins:
            return []
        # Kite treats naive datetimes as IST, so build the range in IST (server clock is UTC on Railway).
        to_d = datetime.utcnow() + timedelta(hours=5, minutes=30) + timedelta(minutes=5)
        # Kite caps the range per request by interval; options/futures are short-lived anyway.
        span = {"minute": 55, "5minute": 95, "15minute": 190, "60minute": 390, "day": 1900}[kint]
        from_d = to_d - timedelta(days=span)
        if ins.expiry:
            # a contract has no data before it was listed; don't ask for more than ~a year back
            from_d = max(from_d, to_d - timedelta(days=400))
        try:
            rows = self.kite.historical_data(token, from_d, to_d, kint, oi=True)
        except Exception as e:
            log.warning("historical failed %s: %s", ins.symbol, e)
            return hit["data"] if hit else []
        def _ts(d):
            # tz-aware (IST) from kiteconnect -> epoch; if naive, assume IST
            if d.tzinfo is None:
                d = d - timedelta(hours=5, minutes=30)
                return int(d.replace(tzinfo=None).timestamp())
            return int(d.timestamp())
        data = [{"time": _ts(r["date"]), "open": r["open"], "high": r["high"], "low": r["low"],
                 "close": r["close"], "volume": r.get("volume", 0), "oi": r.get("oi", 0)} for r in rows]
        if data:
            log.info("candles %s %s: %d rows, first %s last %s", ins.symbol, kint, len(data), rows[0]["date"], rows[-1]["date"])
        cached[key] = {"ts": now, "data": data}
        if len(cached) > self._CANDLE_KEEP:
            # The answers were kept for good: every contract anybody had opened a chart of since the restart
            # stayed in memory (thousands of bars each). Only the newest few are kept (found 3 Dec 2026).
            for k in sorted(list(cached), key=lambda k: (cached.get(k) or {}).get("ts", 0))[:len(cached) - self._CANDLE_KEEP]:   # (two charts may arrive at once)
                cached.pop(k, None)
        return data

    _CANDLE_KEEP = 40       # chart answers kept in memory at one time (each is re-asked after 30 to 90 seconds anyway)

    def minute_bars(self, token: int, start: datetime, end: datetime):
        """One-minute bars of one contract between two moments (UTC), for the daily trading watch: only the
        minutes it looks at, and nothing kept. (It used to go through candles(): 55 days of one-minute bars
        for every contract traded that day, each answer kept in the chart cache until the next restart: about
        8 MB a contract, 400 MB for 40 contracts; found 3 Dec 2026.) [] when the broker cannot answer."""
        ins = self.instruments.get(token)
        if not ins or not self.kite or not self.token_valid_today():
            return []
        ist = timedelta(hours=5, minutes=30)          # the broker reads a time without a zone as India time
        try:
            rows = self.kite.historical_data(token, start + ist - timedelta(minutes=1), end + ist + timedelta(minutes=1), "minute") or []
        except Exception as e:           # as candles() does: a line in the log, no error alarm for a history that does not answer
            log.warning("historical failed %s: %s", ins.symbol, e)
            return []
        out = []
        for r in rows:
            d = r.get("date")
            if d is None:
                continue
            ep = int((d.replace(tzinfo=None) - ist - datetime(1970, 1, 1)).total_seconds()) if d.tzinfo is None else int(d.timestamp())
            out.append({"time": ep, "low": r["low"], "high": r["high"]})
        return out

    def status(self):
        s = super().status()
        s["token_valid_today"] = self.token_valid_today()
        s["needs_login"] = not self.token_valid_today()
        s["refused"] = bool(self.refused)
        s["paused"] = bool(getattr(self, "paused", False))
        s["can_reconnect"] = self.token_valid_today() and not self.connected
        # diagnostic: what Zerodha lists on the currency segment and the raw lot sizes it reports
        s["cds"] = {"offered": sorted(getattr(self, "cds_all", {})),
                    "raw": {n: sorted(v) for n, v in getattr(self, "cds_all", {}).items()},
                    "loaded_raw_lot": getattr(self, "cds_raw_lots", {})}
        return s
