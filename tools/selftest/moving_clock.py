"""Private test copy only: the whole site with every loop inside ONE test process, on a clock the test moves, so that an
expiry afternoon, a market close, a weekend or a holiday can be walked through by hand in minutes (nightly audit of
4 Dec 2026; the method of 3 Dec, kept at last). Never used on the live site.

A test script imports this module and drives the copy over HTTP like a user, while it can also reach the feed object to
move the simulated prices:
    import os; os.environ["START_AT"] = "2026-12-08T15:26:30"       # India time the copy believes it is, RUNNING from there
    import moving_clock as S
    S.boot()                                      # the site answers on 127.0.0.1:8001 (about 45 s: the forex list)
    u = S.new_user("name", 1_000_000); S.order(u, S.tok(exchange="NFO", name="NIFTY", itype="FUT").token, "BUY", 1)
    S.hold_still("NIFTY"); S.move("NIFTY", 0.97)  # simulated Indian prices: stop wandering, then a 3% fall
    S.gap(token, 0.90)                            # crypto / forex / Global: every price from the stand-in source x 0.90
    S.set_clock("2026-12-12T10:00:00")            # jump ahead (never back)
Run it inside isolated.sh with the two stand-in sources started first, each copy in its own data folder:
    PT_DATA_DIR=/tmp/lfx-x bash tools/selftest/isolated.sh bash -c '(FAKE_OPEN=1 python3 tools/selftest/fake_crypto_feed.py &)
        (FAKE_OPEN=1 python3 tools/selftest/fake_forex_feed.py &) ; sleep 1; python3 -u my_scene.py'
Known limits (test artefacts, not faults): the clock is PT_FAKE_NOW re-written five times a second, so rows keep the
machine's real date: "today's" realised figure reads 0 and an intraday position counts as "from an earlier day" (set
app.config.ENFORCE_MARKET_HOURS = False while opening it and correct opened_at in the throw-away database); the weekly
loop and the Global contracts' own timetable stay on the real clock; a contract's simulated list is built from the real
date (expiries: index Tuesdays, MCX the month's last weekday less 10 days, Currency less 2). To make a stand-in source
SILENT send it SIGSTOP by process number (a `pkill -f` from os.system stops its own shell and hangs)."""
import os, sys, time, threading, asyncio, json
from datetime import datetime, timedelta

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
DATA = os.environ.get("PT_DATA_DIR") or "/tmp/lfx-moving-clock"
os.makedirs(DATA, exist_ok=True)
env = dict(PT_FEED="mock", PT_DATA_DIR=DATA, PT_CANONICAL_HOST="www.limefx.in", PT_PROBE_AT="99:99", PT_WEEK_TEST="1", PT_ACCESS_ALL="1",
           PT_STRICT_LIQ_GRACE_MIN="0", PT_DELTA_REST="http://localhost:8765", PT_DELTA_WS="ws://localhost:8765", PT_CTRADER_WS="ws://localhost:8766",
           PT_CTRADER_CLIENT_ID="cid", PT_CTRADER_CLIENT_SECRET="csec", PT_CTRADER_ACCOUNT="10135462", PT_CTRADER_TOKEN="tok-ok",
           PT_ENFORCE_MARKET_HOURS="true", PT_MIN_HOLD_FROM="2026-01-01T00:00", PT_TELEGRAM_TOKEN="", PT_TELEGRAM_CHAT="")
for k, v in env.items():
    os.environ.setdefault(k, v)
_clock = {"base": None, "anchor": None, "run": True}


def set_clock(iso, running=True):
    """The copy's India time is `iso` from now on (and runs on from there unless running=False)."""
    _clock["base"] = datetime.fromisoformat(iso); _clock["anchor"] = time.time(); _clock["run"] = running
    os.environ["PT_FAKE_NOW"] = _clock["base"].isoformat()


def now_ist():
    return datetime.fromisoformat(os.environ["PT_FAKE_NOW"])


def _tick_clock():
    while True:
        if _clock["base"] is not None and _clock["run"]:
            os.environ["PT_FAKE_NOW"] = (_clock["base"] + timedelta(seconds=time.time() - _clock["anchor"])).isoformat()
        time.sleep(0.2)


if os.environ.get("START_AT"):
    set_clock(os.environ["START_AT"])
threading.Thread(target=_tick_clock, daemon=True).start()
sys.path.insert(0, ROOT)
import httpx, uvicorn                      # noqa: E402
from app import main as M                  # noqa: E402
from app import engine as E                # noqa: E402
from app.db import SessionLocal, User, Order, Position, Trade, Ledger, get_setting, set_setting   # noqa: E402

feed, engine = M.feed, M.engine
loop = asyncio.new_event_loop()
server = uvicorn.Server(uvicorn.Config(M.app, host="127.0.0.1", port=8001, log_level="warning"))


def _serve():
    asyncio.set_event_loop(loop)
    loop.run_until_complete(server.serve())


def boot(wait=42):
    threading.Thread(target=_serve, daemon=True).start()
    for _ in range(120):
        time.sleep(0.5)
        try:
            if httpx.get("http://127.0.0.1:8001/healthz", timeout=2).status_code == 200:
                break
        except Exception:
            pass
    time.sleep(wait)          # the simulated forex / Global feed needs about half a minute to list its contracts


def on_loop(coro, timeout=120):
    return asyncio.run_coroutine_threadsafe(coro, loop).result(timeout)


def call(fn, *a):
    """Run a plain function on the server's own loop thread (so it cannot race the loops)."""
    async def _c():
        return fn(*a)
    return on_loop(_c())


BASE = "http://127.0.0.1:8001"


def login(u, p, new=None):
    c = httpx.Client(base_url=BASE, timeout=120)
    r = c.post("/api/login", json={"username": u, "password": p})
    assert r.status_code == 200, (u, r.status_code, r.text)
    if new:
        assert c.post("/api/password", json={"old_password": p, "new_password": new}).status_code == 200
    return c


_own = []


def owner():
    if not _own:
        _own.append(login("admin", "admin123"))
    return _own[0]


def settings(**kw):
    c = owner(); cur = c.get("/api/admin/settings").json()
    r = c.post("/api/admin/settings", json={"margin_pct": cur["margin_pct"], **kw})
    assert r.status_code == 200, r.text


def new_user(name, coins=1_000_000):
    j = owner().post("/api/admin/users", json={"username": name, "password": "first123", "display_name": name, "initial_coins": coins})
    assert j.status_code == 200, j.text
    c = login(name, "first123", "mine12345"); c.uid = j.json()["id"]; c.name = name
    return c


def order(c, tok, side, lots, kind="MARKET", **kw):
    r = c.post("/api/orders", json={"token": tok, "side": side, "lots": lots, "order_type": kind, **kw})
    try:
        j = r.json()
    except Exception:
        return r.status_code, r.text[:200]
    return (r.status_code, j["order"]) if r.status_code == 200 else (r.status_code, j.get("detail"))


def positions(c):
    return c.get("/api/positions").json()


def funds(c):
    return c.get("/api/me").json()


def tok(sym_part=None, exchange=None, name=None, itype=None, expiry=None, strike=None, nth=0):
    out = [i for i in feed.instruments.values()
           if (exchange is None or i.exchange == exchange) and (name is None or i.name == name) and (itype is None or i.instrument_type == itype)
           and (expiry is None or i.expiry == expiry) and (strike is None or abs(i.strike - strike) < 1e-9) and (sym_part is None or sym_part in i.symbol)]
    out.sort(key=lambda i: (i.expiry or "9999", i.token))
    return out[nth] if len(out) > nth else None


def px(t):
    return feed.prices.get(t) or {}


_pinned = {}
_orig_price = feed._price


def _price(ins):
    if ins.name in _pinned:
        feed.spot[ins.name] = _pinned[ins.name]
    return _orig_price(ins)


feed._price = _price


def hold_still(*names):
    """The simulated price of these names stops wandering (so figures can be compared to the paisa)."""
    for n in names:
        _pinned[n] = feed.spot[n]


def move(name, factor):
    feed.spot[name] *= factor
    if name in _pinned:
        _pinned[name] = feed.spot[name]


_scale = {}
_pub = feed._publish


def _publish(tick):
    f = _scale.get(tick.get("token"))
    if f:
        ins = feed.instruments.get(tick["token"]); tk = (ins.tick_size if ins else 0) or 0.01
        r = lambda v: round(round(v * f / tk) * tk, 6) if isinstance(v, (int, float)) else v
        tick = dict(tick)
        for k in ("ltp", "bid", "ask"):
            if tick.get(k) is not None:
                tick[k] = r(tick[k])
        for k in ("bids", "asks"):
            if tick.get(k):
                tick[k] = [type(l)([r(l[0])] + list(l[1:])) for l in tick[k]]
    _pub(tick)


feed._publish = _publish


def gap(token, factor):
    """Every price this contract's source sends from now on is multiplied by `factor` (None = as sent): a gap in one step,
    seen alike by the engine, the sockets and the screens. Crypto / forex / Global, whose stand-in sources this script cannot move."""
    if factor is None:
        _scale.pop(token, None)
    else:
        _scale[token] = factor


def dbq(fn):
    d = SessionLocal()
    try:
        return fn(d)
    finally:
        d.close()


def ledger(uid, n=8):
    return dbq(lambda d: [(l.kind, round(l.amount, 2), l.note) for l in d.query(Ledger).filter_by(user_id=uid).order_by(Ledger.id.desc()).limit(n)][::-1])


def trades(uid, n=8):
    return dbq(lambda d: [(t.symbol, t.side, t.qty, t.price, t.realised_pnl, t.commission) for t in d.query(Trade).filter_by(user_id=uid).order_by(Trade.id.desc()).limit(n)][::-1])


def orders(uid, n=8):
    return dbq(lambda d: [(o.symbol, o.side, o.order_type, o.status, o.qty, o.avg_price if hasattr(o, "avg_price") else None, o.reason) for o in d.query(Order).filter_by(user_id=uid).order_by(Order.id.desc()).limit(n)][::-1])


res = {"p": 0, "f": 0}


def ok(name, cond, info=""):
    res["p" if cond else "f"] += 1
    print(("PASS" if cond else "FAIL"), "|", name, "|", info, flush=True)
    return cond


def say(*a):
    print(*a, flush=True)
