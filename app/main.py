import asyncio
import json
import logging
import time
from datetime import date
from pathlib import Path
from typing import Optional, List, Dict
import io
import os
from datetime import datetime, timedelta

from fastapi import FastAPI, Depends, HTTPException, WebSocket, WebSocketDisconnect, Request, Response, Query
from fastapi.responses import FileResponse, RedirectResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel as _PydBase, ConfigDict


class BaseModel(_PydBase):
    """Every request body: NaN / Infinity are never valid numbers (they slip past <, > checks)."""
    model_config = ConfigDict(allow_inf_nan=False)

from sqlalchemy.orm import Session
from sqlalchemy import text

from . import config
from .db import init_db, SessionLocal, User, Order, Position, Trade, Ledger, Watch, get_setting, set_setting
from .auth import (make_pre_token, optional_user, get_db, current_user, current_admin, current_master, hash_password, verify_password, make_token,
                   decode_token, COOKIE)
from .auth import session_current as _session_current
from .engine import Engine, EngineError
from .feed.mock import MockFeed

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("app")
logging.getLogger("httpx").setLevel(logging.WARNING)   # its INFO lines print full request URLs

# No self-describing pages: /docs, /redoc and /openapi.json answered any visitor with the complete list of
# the site's addresses, the Master's included, their parameters and the notes written above each (which name
# the price-feed providers). Nothing on the site uses them (found 20 Nov 2026).
app = FastAPI(title="LimeFX", docs_url=None, redoc_url=None, openapi_url=None)
from . import probe as _probe
from . import watch as _watch
from . import markout as _markout
from . import selfattack as _selfattack
from . import weekly as _weekly
from . import access as _access
from . import watchdog as _wd
_PROBE = _probe.PREFIX


from fastapi.exceptions import RequestValidationError as _RVE
from fastapi.responses import JSONResponse as _JR


@app.exception_handler(_RVE)
async def _bad_input(request, exc):
    """Plain-text reason for a malformed request (the default handler echoes the input back and
    crashes on NaN)."""
    try:
        errs = exc.errors()[:5]
        msg = "; ".join(f"{'.'.join(str(x) for x in (e.get('loc') or [])[1:])}: {e.get('msg')}" for e in errs)
        # what the order ticket can really send (1.5 lots typed in the Lots box) gets plain words, not the
        # library's "lots: Input should be a valid integer, got a number with a fractional part"
        fields = {str(((e.get("loc") or [None])[-1])) for e in errs}
        if request.url.path == "/api/orders" and fields:
            if fields == {"lots"}:
                msg = "Enter a whole number of lots, for example 1, 2 or 10"
            elif fields <= {"limit_price", "trigger_price", "leverage"}:
                msg = "Enter the price and the leverage as plain numbers"
    except Exception:
        msg = ""
    return _JR({"detail": msg or "Invalid input"}, status_code=422)
from fastapi.middleware.gzip import GZipMiddleware
app.add_middleware(GZipMiddleware, minimum_size=800)   # the app page is ~130 KB of text: ~75% smaller on the wire


class _Turnstile:
    """At most MAX page/API requests are worked on at the same moment; the rest wait their turn (a few
    hundredths of a second) without holding a database connection. Without it, a few hundred people
    refreshing together could take every database connection at once and the site would stop answering
    (found by tools/selftest/load_test.py at ~300 simultaneous users). Price sockets are not counted.

    Of those turns one login (or, for a visitor, one address) gets at most PER at a time; its further
    requests wait behind its own, not in everybody's queue. Before 17 Nov 2026 one account that sent 300
    Excel downloads at once took every turn: another user's next click was answered half a minute later,
    and for as long as the sender kept it up the site was shut for everybody. More than QUEUE requests of
    one login already waiting are answered "too many requests" straight away."""
    MAX = 80
    PER = 8
    QUEUE = 200
    MAX_BODY = 1_000_000    # bytes in one request
    last = None             # the instance in use (the daily check looks at it)
    # The user's own Excel file and report are worked out from every trade of the account: seconds of
    # work for an account with thousands of trades. Eight of them at a time for one login (PER), sent
    # without pause, made every other user's clicks take over a second and single orders up to four
    # (21 Nov 2026, an account with 2,400 trades). One at a time for one login; nobody downloads two at once.
    HEAVY = ("/api/export.xlsx", "/api/report")

    def __init__(self, app_):
        self.app = app_
        self.watch_heavy = {}   # who -> most of its HEAVY requests worked on at the same moment (only for names put here)
        self.heavy_now = {}
        self.sem = None
        self.mine = {}      # who -> [their own turnstile, requests of theirs being worked on or waiting, being worked on]
        self.watch = {}     # who -> most requests of theirs worked on at the same moment (only for names put here)
        _Turnstile.last = self

    @staticmethod
    def _who(scope) -> str:
        try:
            hd = {k: v for k, v in (scope.get("headers") or []) if k in (b"cookie", b"authorization", b"x-forwarded-for")}
            tok = ""
            for part in hd.get(b"cookie", b"").decode("latin-1").split(";"):
                k, _, v = part.strip().partition("=")
                if k == COOKIE:
                    tok = v.strip('"')
            tok = tok or hd.get(b"authorization", b"").decode("latin-1").replace("Bearer ", "").strip()
            if tok:
                from .auth import decode_token as _dt
                data = _dt(tok)                      # only a login this site signed counts as "one login"
                if data and "uid" in data:
                    return f"u{data['uid']}"
            ip = hd.get(b"x-forwarded-for", b"").decode("latin-1").split(",")[0].strip() or str((scope.get("client") or ("",))[0])
            return "ip" + ip[:64]
        except Exception:
            return "?"

    BODY_SECS = 10.0        # a request's body has this long to arrive (the biggest honest one is a few kilobytes)

    @staticmethod
    async def _refuse(send, status: int, text_: bytes):
        body = b'{"detail":"' + text_ + b'"}'
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), (b"connection", b"close")]})
        await send({"type": "http.response.body", "body": body})

    async def _read_body(self, receive, send):
        """The whole body of one request, or None when the request has been answered here (too large, too
        slow) or the sender has gone."""
        parts, got = [], 0
        end = asyncio.get_running_loop().time() + self.BODY_SECS
        while True:
            try:
                m = await asyncio.wait_for(receive(), max(0.01, end - asyncio.get_running_loop().time()))
            except asyncio.TimeoutError:
                await self._refuse(send, 408, b"The request took too long to arrive")
                return None
            if m.get("type") != "http.request":
                return None
            chunk = m.get("body") or b""
            got += len(chunk)
            if got > self.MAX_BODY:       # a body sent without its length is cut off at the same limit
                await self._refuse(send, 413, b"Request too large")
                return None
            parts.append(chunk)
            if not m.get("more_body"):
                return b"".join(parts)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("path") == "/healthz":
            return await self.app(scope, receive, send)
        if self.sem is None:
            self.sem = asyncio.Semaphore(self.MAX)
        # Nothing this site is sent is large (the biggest is a watchlist order). Without a limit a visitor
        # with no login could post hundreds of megabytes to any address and the server kept all of it in
        # memory while reading it (19 Nov 2026: one 200 MB request took 560 MB).
        try:
            declared = int(dict(scope.get("headers") or []).get(b"content-length", b"0") or 0)
        except ValueError:
            declared = 0
        if declared > self.MAX_BODY:
            return await self._refuse(send, 413, b"Request too large")
        has_body = declared > 0 or any(k == b"transfer-encoding" for k, _ in (scope.get("headers") or []))
        who = self._who(scope)
        ent = self.mine.get(who)
        if ent is None:
            ent = self.mine[who] = [asyncio.Semaphore(self.PER), 0, 0]
        if ent[1] >= self.PER + self.QUEUE:
            body = b'{"detail":"Too many requests at once - please wait a moment and try again"}'
            await send({"type": "http.response.start", "status": 429,
                        "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})
            return
        ent[1] += 1
        try:
            async with ent[0]:
                ent[2] += 1
                if who in self.watch:
                    self.watch[who] = max(self.watch[who], ent[2])
                try:
                    # A request that brings a body is read first, on this sender's own turn only, and has
                    # BODY_SECS to arrive. Before 20 Nov 2026 the body was awaited while holding one of the
                    # MAX turns everybody shares: 80 requests from different addresses that announced a body
                    # and then sent nothing took every turn, and the site answered nobody (visitors and
                    # logged-in users alike) for as long as those connections were held open.
                    if has_body:
                        body = await self._read_body(receive, send)
                        if body is None:
                            return
                        first = [True]
                        inner_receive = receive

                        async def receive():
                            if first[0]:
                                first[0] = False
                                return {"type": "http.request", "body": body, "more_body": False}
                            return await inner_receive()
                    if scope.get("path") in self.HEAVY:
                        # one of these at a time for one login; its next one waits behind it (see HEAVY)
                        if len(ent) < 4:
                            ent.append(asyncio.Lock())
                        async with ent[3]:
                            if who in self.watch_heavy:
                                self.heavy_now[who] = self.heavy_now.get(who, 0) + 1
                                self.watch_heavy[who] = max(self.watch_heavy[who], self.heavy_now[who])
                            try:
                                async with self.sem:
                                    await self.app(scope, receive, send)
                            finally:
                                if who in self.heavy_now:
                                    self.heavy_now[who] -= 1
                    else:
                        async with self.sem:
                            await self.app(scope, receive, send)
                finally:
                    ent[2] -= 1
        finally:
            ent[1] -= 1
            if ent[1] <= 0 and self.mine.get(who) is ent:
                del self.mine[who]

_CSP = ("default-src 'self' blob:; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' ws: wss:; "
        "frame-ancestors 'none'; base-uri 'self'; object-src 'none'")


def _is_https(request: Request) -> bool:
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "") == "https"


def _client_ip(request: Request) -> str:
    return (request.headers.get("x-forwarded-for", "").split(",")[0].strip()
            or (request.client.host if request.client else ""))


@app.middleware("http")
async def _security_headers(request: Request, call_next):
    resp = await call_next(request)
    h = resp.headers
    h.setdefault("X-Content-Type-Options", "nosniff")
    h.setdefault("X-Frame-Options", "DENY")
    h.setdefault("Referrer-Policy", "same-origin")
    h.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
    h.setdefault("Content-Security-Policy", _CSP)
    if request.url.path.startswith("/static/") and resp.status_code == 200:
        h.setdefault("Cache-Control", "public, max-age=86400")   # fonts, icons, chart library
    if _is_https(request):
        h.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return resp


import contextvars as _cv
_audit_notes: "_cv.ContextVar" = _cv.ContextVar("audit_notes", default=None)


def _note(text: str):
    """What a Master action changed, in plain words, for the activity record (owner's request, 19 Nov 2026:
    each line says what changed, from what to what). Never put a password, code, key or token in it."""
    box = _audit_notes.get()
    if box is not None:
        box.append(str(text)[:400])


def _name_free(uname: str):
    """A login name may not begin with the daily safety check's prefix (3 Dec 2026). An account so named is taken
    for one of the check's own two: it is on no list (not the owner's, not its master's), in no weekly record or
    Shadow Book, and is left out of the order guard (wait, one order a second, slippage, holding time) and the
    trading-access switches. A master could create one through the ordinary New user box and give it coins."""
    if uname.startswith(_PROBE):
        raise HTTPException(400, "This username is not available — choose another one")
    # ...nor end with the mark a DELETED account's name is given ("name~deleted<its number>", see _delete_user).
    # A master who created a user called "<somebody's login>~deleted<that account's number>" made that account
    # impossible to delete, the owner's own users and another master's included: the delete ended in a server
    # error, because the name it wanted to give the account was taken (found 4 Dec 2026).
    import re
    if re.search(r"~deleted\d+$", uname):
        raise HTTPException(400, "This username is not available — choose another one")


def _book_users(db, master: Optional[int] = None):
    """The real users of one book: the owner's own (no master), or those of one master under him. The owner's
    lists show his own users; a master's users are shown under that master's name (owner's decision, 25 Nov 2026)."""
    q = db.query(User).filter_by(is_admin=False).filter(~User.username.startswith(_PROBE))
    return q.filter(User.master_id == int(master)) if master else q.filter(User.master_id.is_(None))


def _listed(db, users: list) -> list:
    """The accounts a list, a report or an Excel file shows. An account deleted before it ever traded has nothing
    to show and is left out everywhere, exactly as the Users list leaves it out (its coin lines stay in the
    database). Until 26 Nov 2026 Performance and the Excel files still listed it, and counted it as a user."""
    return [u for u in users if not u.deleted_at or db.query(Trade.id).filter_by(user_id=u.id).first()]


def _plain_name(username) -> str:
    """A deleted account's username without the mark that frees the name for a new account."""
    import re
    return re.sub(r"~deleted\d+$", "", str(username or ""))


def _owners_user(db, uid: int) -> User:
    """For every change the owner makes to a user: a user of a master under him can be looked at, never changed."""
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404)
    if u.is_sub:
        raise HTTPException(400, "This is a master's own account: change it on the Masters page")
    if u.deleted_at and not u.master_id:
        raise HTTPException(400, "This account was deleted. Its records are kept, but it can no longer be changed")
    if u.master_id:
        m = db.get(User, u.master_id)
        raise HTTPException(403, f"{u.username} is a user of master {(m.display_name or m.username) if m else ''}: you can look, only he changes his users")
    return u


def _diff(before: dict, after: dict, names: dict = None) -> str:
    out = []
    for k in sorted(set(before) | set(after)):
        a, b = before.get(k), after.get(k)
        if a != b:
            show = lambda v: ("on" if v else "off") if isinstance(v, bool) else ("none" if v is None else f"{v:g}" if isinstance(v, float) else str(v))
            out.append(f"{(names or {}).get(k, k)}: {show(a)} → {show(b)}")
    return "; ".join(out)


@app.middleware("http")
async def _admin_audit(request: Request, call_next):
    """Record every change a master makes (the address, and what the action says it changed — never bodies)."""
    box = []
    _audit_notes.set(box)      # one list per request; the endpoint (even in a worker thread) appends to this same list
    resp = await call_next(request)
    try:
        path = request.url.path
        if request.method != "GET" and path.startswith(("/api/admin/", "/api/master/")) and resp.status_code < 400:
            from .auth import decode_token as _dt
            from .db import AdminLog
            data = _dt(request.cookies.get(COOKIE) or request.headers.get("authorization", "").replace("Bearer ", "") or "")
            if data:
                db = SessionLocal()
                try:
                    u = db.get(User, data["uid"])
                    # Only a Master's action is a line of the Master's activity record. The two-step set-up also
                    # answers an ordinary user under /api/admin/2fa/...: until 21 Nov 2026 each such call by a
                    # user wrote a line under the user's name, and 200 of them (3 seconds) pushed every action
                    # of the Master off the activity screen.
                    if u is not None and u.is_admin:
                        db.add(AdminLog(admin_id=data["uid"], admin_name=u.username, ip=_client_ip(request),
                                        action=f"{request.method} {path}"[:160], detail=" | ".join(box)[:1500]))
                        db.commit()
                finally:
                    db.close()
    except Exception:
        log.exception("audit log failed")
    return resp


# ---- login throttling --------------------------------------------------------------------------------
_fails: dict = {}          # key -> [count, first_ts, locked_until]
LOCK_AFTER, LOCK_SECS, WINDOW = 5, 300, 900


def _throttle_check(*keys):
    now = time.time()
    for k in keys:
        f = _fails.get(k)
        if f and f[2] > now:
            raise HTTPException(429, f"Too many wrong attempts — try again in {int((f[2] - now) // 60) + 1} min")


def _throttle_fail(*keys):
    now = time.time()
    for k in keys:
        f = _fails.get(k)
        if not f or now - f[1] > WINDOW:
            f = [0, now, 0.0]
        f[0] += 1
        limit = LOCK_AFTER if not k.startswith("ip:") else LOCK_AFTER * 4    # an office shares one address
        if f[0] >= limit:
            f[2] = now + LOCK_SECS; f[0] = 0; f[1] = now
        _fails[k] = f
    if len(_fails) > 5000:
        for k in [k for k, v in _fails.items() if now - v[1] > WINDOW and v[2] < now]:
            _fails.pop(k, None)


def _throttle_ok(*keys):
    for k in keys:
        _fails.pop(k, None)


KNOWN = "pt_known"         # marks a browser / phone that has logged in to this account before


def _known_device(request: Request, uname: str) -> bool:
    d = decode_token(request.cookies.get(KNOWN) or "")
    return bool(d and d.get("kd") == uname)


def _user_key(request: Request, uname: str) -> str:
    """Wrong-password counter for an account. Devices that have logged in to it before are counted
    apart, so a stranger guessing at someone's username (five tries lock it for five minutes) cannot
    keep the real owner — a trainee or the master — out of their own account."""
    return "user:" + uname + (":known" if _known_device(request, uname) else "")


def _set_login_cookie(request: Request, response: Response, tok: str, uname: str = ""):
    response.set_cookie(COOKIE, tok, httponly=True, samesite="lax", secure=_is_https(request), max_age=30 * 86400)
    if uname:
        import jwt as _jwt
        response.set_cookie(KNOWN, _jwt.encode({"kd": uname, "exp": int(time.time()) + 400 * 86400}, config.SECRET_KEY, algorithm="HS256"),
                            httponly=True, samesite="lax", secure=_is_https(request), max_age=400 * 86400)

CANONICAL_HOST = os.environ.get("PT_CANONICAL_HOST", "")  # e.g. www.limefx.in — bare/other hosts redirect here


@app.middleware("http")
async def _canonical_host(request: Request, call_next):
    host = request.headers.get("host", "").split(":")[0]
    if CANONICAL_HOST and host and host != CANONICAL_HOST and not host.startswith(("localhost", "127.")) and not host.endswith(".railway.app"):
        return RedirectResponse(f"https://{CANONICAL_HOST}{request.url.path}" + (f"?{request.url.query}" if request.url.query else ""), status_code=308)
    return await call_next(request)

STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")

if config.FEED == "kite":
    from .feed.kite import KiteFeed
    feed = KiteFeed(config.KITE_API_KEY, config.KITE_API_SECRET)
else:
    feed = MockFeed()
crypto = None
if config.ENABLE_CRYPTO:
    from .feed.delta import DeltaCrypto
    crypto = DeltaCrypto(feed)
forex = None
if config.ENABLE_FOREX:
    from .feed.ctrader import CTraderForex
    forex = CTraderForex(feed)
engine = Engine(feed)

# ---- websocket client registry -----------------------------------------------
class Client:
    def __init__(self, ws: WebSocket, user_id: int):
        self.ws = ws
        self.user_id = user_id
        self.tokens: set[int] = set()
        self.dirty: set[int] = set()
        self.queue: asyncio.Queue = asyncio.Queue()

clients: list[Client] = []


def _on_tick(tick):
    tok = tick["token"]
    for c in clients:
        if tok in c.tokens:
            c.dirty.add(tok)

feed.on_tick(_on_tick)


def _emit(user_id: int, event: dict):
    for c in clients:
        if c.user_id == user_id:
            c.queue.put_nowait(event)

engine.set_event_callback(_emit)


_PRIVATE_TICK_KEYS = ("lag", "xts", "src")


def _pub_tick(d: dict) -> dict:
    """A price as it leaves the server (owner's decision, 5 Dec 2026): without the figures that say how late it
    reached us or whether it was fetched fresh. They were on no screen, but a trader who read them in the
    browser's data would know exactly when our prices are behind."""
    if d and any(k in d for k in _PRIVATE_TICK_KEYS):
        return {k: v for k, v in d.items() if k not in _PRIVATE_TICK_KEYS}
    return d


async def broadcaster():
    """Every 300ms push changed prices to each client (batching ticks)."""
    while True:
        _wd.beat("prices")
        for c in list(clients):
            if c.dirty:
                toks = list(c.dirty); c.dirty.clear()
                payload = {"type": "ticks", "ticks": [_pub_tick(feed.prices[t]) for t in toks if t in feed.prices]}
                try:
                    await c.ws.send_text(json.dumps(payload))
                except Exception:
                    pass
        await asyncio.sleep(0.3)


@app.on_event("startup")
async def startup():
    init_db()
    db = SessionLocal()
    try:
        if not db.query(User).filter_by(is_admin=True).first():
            db.add(User(username=config.ADMIN_USER, display_name="Master", is_admin=True,
                        password_hash=hash_password(config.ADMIN_PASSWORD)))
            db.commit()
            log.info("created admin user '%s'", config.ADMIN_USER)
        if config.FEED == "kite":
            tok = get_setting(db, "kite_access_token"); d = get_setting(db, "kite_token_date")
            from .feed.kite import ist_today as _kite_today
            if tok and d == _kite_today():
                feed.set_access_token(tok, d)
    finally:
        db.close()
    await feed.start(asyncio.get_event_loop())
    if crypto:
        await crypto.start(asyncio.get_event_loop())
    if forex:
        await forex.start(asyncio.get_event_loop())
    engine.load_pending()
    asyncio.create_task(broadcaster())
    asyncio.create_task(engine.expiry_loop())
    asyncio.create_task(engine.liquidation_loop())
    asyncio.create_task(backup_loop())
    asyncio.create_task(_probe.loop(app, engine, feed))
    asyncio.create_task(_selfattack.loop(engine))       # live self-attack, dry run (owner's decision, 5 Dec 2026)
    asyncio.create_task(_markout.loop(engine))          # price after each fill, per user (owner's decision, 5 Dec 2026)
    asyncio.create_task(engine.fair_loop())             # fair price of futures (owner's decision, 4 Dec 2026)
    asyncio.create_task(_watch.loop(feed, engine))       # daily trading watch (owner's decision, 2 Dec 2026)
    asyncio.create_task(daystart_loop())
    asyncio.create_task(feed_watch_loop())
    asyncio.create_task(weekly_loop())
    _wd.install(config.DATA_DIR)
    asyncio.create_task(watchdog_loop())
    asyncio.create_task(margin_watch_loop())


# ---- pages -----------------------------------------------------------------------
_NOCACHE = {"Cache-Control": "no-store, must-revalidate", "Pragma": "no-cache"}


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers=_NOCACHE)


@app.get("/favicon.ico", include_in_schema=False)
def favicon():
    """Browsers ask for /favicon.ico on every page that names no icon (and for the Master's tab): the limeFX app icon."""
    return FileResponse(STATIC / "pwa" / "icon-192.png", media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})


@app.get("/manifest.webmanifest")
async def manifest():
    return FileResponse(STATIC / "pwa" / "manifest.webmanifest", media_type="application/manifest+json", headers=_NOCACHE)


@app.get("/sw.js")
async def service_worker():
    return FileResponse(STATIC / "pwa" / "sw.js", media_type="application/javascript", headers={**_NOCACHE, "Service-Worker-Allowed": "/"})


@app.get("/admin")
def admin_page(request: Request, db: Session = Depends(get_db)):
    """The Master page is sent only to a logged-in Master (owner's decision, 20 Nov 2026). Anyone else, a
    visitor or an ordinary user, gets a small page that holds nothing but the login: no Master code and no
    names of anything behind the site."""
    try:
        u = current_user(request, db)
    except HTTPException as e:
        u = None
        if e.status_code == 403:
            # A master under the owner at his first login (or after a password reset) must choose his own
            # password before anything else answers him. He still has to be sent his page, which asks for it.
            from .auth import decode_token as _dt
            data = _dt(request.cookies.get(COOKIE) or "") or {}
            cand = db.get(User, data["uid"]) if "uid" in data and not data.get("pre2fa") else None
            if cand is not None and cand.is_sub and cand.is_active and _session_current(data, cand):
                return FileResponse(STATIC.parent / "pages" / "master.html", headers=_NOCACHE)
    if u is None or not u.is_admin:
        return FileResponse(STATIC / "admin_login.html", headers=_NOCACHE)
    if u.is_sub:      # a master under the owner gets his own small page; the owner's page is never sent to him
        return FileResponse(STATIC.parent / "pages" / "master.html", headers=_NOCACHE)
    return FileResponse(STATIC.parent / "pages" / "admin.html", headers=_NOCACHE)   # kept outside /static, which is open to everybody


# ---- auth -------------------------------------------------------------------------
class LoginIn(BaseModel):
    username: str
    password: str


@app.post("/api/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    uname = body.username.strip().lower()
    if len(uname) > 64 and not db.query(User.id).filter_by(username=uname).first():
        # a name this long that belongs to no account. Not counted as a wrong try: the counters are kept by
        # name, and a visitor sending megabyte-long names filled the server's memory with them (19 Nov 2026).
        # (An account that really has such a name logs in the usual way.)
        raise HTTPException(401, "Wrong username or password")
    # a device that has logged in to this account before answers only for its own wrong tries
    keys = (_user_key(request, uname),) if _known_device(request, uname) else (_user_key(request, uname), "ip:" + _client_ip(request)[:64])
    _throttle_check(*keys)
    u = db.query(User).filter_by(username=uname).first()
    if not u or not verify_password(body.password, u.password_hash):
        _throttle_fail(*keys)
        raise HTTPException(401, "Wrong username or password")
    _throttle_ok(keys[0])
    if not u.is_active and (not u.is_admin or u.is_sub):
        raise HTTPException(403, "Account frozen — contact your trainer")
    if u.totp_enabled:
        return {"ok": False, "needs_2fa": True, "pre_token": make_pre_token(u), "is_admin": u.is_admin}
    tok = make_token(u)
    _set_login_cookie(request, response, tok, u.username)
    return {"ok": True, "token": tok, "user": _user_dict(u), "is_admin": u.is_admin}


class TwoFaIn(BaseModel):
    pre_token: str
    code: str


def _totp_ok(secret: str, code: str) -> bool:
    import pyotp
    return bool(secret) and pyotp.TOTP(secret).verify((code or "").strip().replace(" ", ""), valid_window=1)


@app.post("/api/login/2fa")
def login_2fa(body: TwoFaIn, request: Request, response: Response, db: Session = Depends(get_db)):
    from .auth import decode_token
    data = decode_token(body.pre_token)
    if not data or not data.get("pre2fa"):
        raise HTTPException(401, "Login expired — enter your password again")
    u = db.get(User, data["uid"])
    key = f"2fa:{data['uid']}"
    _throttle_check(key)
    if not u or not _totp_ok(u.totp_secret, body.code):
        _throttle_fail(key)
        raise HTTPException(401, "Wrong authenticator code")
    _throttle_ok(key)
    if not u.is_active and (not u.is_admin or u.is_sub):
        raise HTTPException(403, "Account frozen — contact your trainer")
    tok = make_token(u)
    _set_login_cookie(request, response, tok, u.username)
    return {"ok": True, "token": tok, "user": _user_dict(u), "is_admin": u.is_admin}


# ---- master 2FA (TOTP: Google Authenticator / Authy / 1Password) ----------------------------------
@app.post("/api/2fa/setup")
@app.post("/api/admin/2fa/setup")
def twofa_setup(admin: User = Depends(current_user), db: Session = Depends(get_db)):
    """Create a new secret (not active until confirmed) and return the QR code to scan."""
    import pyotp, segno, io as _io
    if admin.totp_enabled:
        raise HTTPException(400, "2FA is already on. Turn it off first to set up a new device.")
    secret = pyotp.random_base32()
    admin.totp_secret = secret; db.commit()
    _note(f"Two-step login: set-up started for {admin.username} (not on until the code is confirmed)")     # never the secret
    uri = pyotp.TOTP(secret).provisioning_uri(name=admin.username, issuer_name="limeFX Master" if admin.is_admin else "limeFX")
    buf = _io.BytesIO(); segno.make(uri, error="m").save(buf, kind="png", scale=10, border=4, dark="#000000", light="#ffffff")
    import base64
    return {"secret": secret, "uri": uri, "qr_png": "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()}


class CodeIn(BaseModel):
    code: str


@app.post("/api/2fa/confirm")
@app.post("/api/admin/2fa/confirm")
def twofa_confirm(body: CodeIn, admin: User = Depends(current_user), db: Session = Depends(get_db)):
    if not admin.totp_secret or not _totp_ok(admin.totp_secret, body.code):
        raise HTTPException(400, "That code didn't match — check the time on your phone and try again")
    admin.totp_enabled = True; db.commit()
    _note(f"Two-step login turned on for {admin.username}")
    return {"ok": True}


@app.post("/api/2fa/disable")
@app.post("/api/admin/2fa/disable")
def twofa_disable(body: CodeIn, admin: User = Depends(current_user), db: Session = Depends(get_db)):
    if not _totp_ok(admin.totp_secret, body.code):
        raise HTTPException(400, "Wrong authenticator code")
    admin.totp_enabled = False; admin.totp_secret = ""; db.commit()
    _note(f"Two-step login turned off for {admin.username}")
    return {"ok": True}


# ---- master accounts -----------------------------------------------------------------------------------
class AdminIn(BaseModel):
    username: str
    display_name: str = ""
    password: str


@app.get("/api/admin/admins")
def admins_list(admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    return [{"id": u.id, "username": u.username, "display_name": u.display_name, "twofa": bool(u.totp_enabled),
             "is_active": u.is_active, "me": u.id == admin.id, "created_at": u.created_at.isoformat() + "Z"}
            for u in db.query(User).filter_by(is_admin=True).filter(User.is_sub.isnot(True)).order_by(User.id).all()]


@app.post("/api/admin/admins")
def admins_add(body: AdminIn, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    uname = body.username.strip().lower()
    if not uname or len(body.password) < 6:
        raise HTTPException(400, "Username and a password of at least 6 characters are required")
    if db.query(User).filter_by(username=uname).first():
        raise HTTPException(400, "Username already exists")
    _name_free(uname)
    u = User(username=uname, display_name=body.display_name.strip() or uname, password_hash=hash_password(body.password),
             is_admin=True, is_active=True, balance=0.0)
    db.add(u); db.commit()
    _note(f"Added Master login {uname}")
    return {"ok": True, "id": u.id}


@app.delete("/api/admin/admins/{uid}")
def admins_remove(uid: int, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if not u or not u.is_admin or u.is_sub:
        raise HTTPException(404, "No such master account")
    if u.id == admin.id:
        raise HTTPException(400, "You can't remove your own master access — ask another master to do it")
    if db.query(User).filter_by(is_admin=True).filter(User.is_sub.isnot(True)).count() <= 1:
        raise HTTPException(400, "There must be at least one master")
    _note(f"Removed Master login {u.username}")
    db.delete(u); db.commit()
    return {"ok": True}


@app.post("/api/admin/admins/{uid}/reset-2fa")
def admins_reset_2fa(uid: int, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    """Another master can clear a colleague's 2FA if they lose their phone."""
    u = db.get(User, uid)
    if not u or not u.is_admin or u.is_sub:
        raise HTTPException(404, "No such master account")
    u.totp_enabled = False; u.totp_secret = ""; db.commit()
    _note(f"Two-step login cleared for Master login {u.username}")
    return {"ok": True}


class AdminPwIn(BaseModel):
    password: str


@app.post("/api/admin/admins/{uid}/password")
def admins_password(uid: int, body: AdminPwIn, request: Request, response: Response, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if not u or not u.is_admin or u.is_sub:
        raise HTTPException(404, "No such master account")
    if len(body.password) < 6:
        raise HTTPException(400, "Password must be at least 6 characters")
    _note(f"Password changed for Master login {u.username}")
    u.password_hash = hash_password(body.password)
    u.pw_changed_at = float(int(time.time()))         # logins made with the old password stop working
    db.commit()
    if u.id == admin.id:                              # a master changing their own password stays logged in on this device
        _set_login_cookie(request, response, make_token(u), u.username)
    return {"ok": True}


@app.post("/api/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    # end the login itself, not only this browser's copy of it (a copy kept elsewhere worked for 30 days more)
    tok = request.cookies.get(COOKIE) or request.headers.get("authorization", "").replace("Bearer ", "")
    data = decode_token(tok) if tok else None
    if data and "uid" in data and not data.get("pre2fa"):
        try:
            from .auth import end_login
            u = db.get(User, data["uid"])
            if u is not None and _session_current(data, u):   # a login that is dead already has nothing to end
                end_login(db, data)                           # (and must not fill another account's list)
        except Exception:
            log.exception("could not end the login")
    response.delete_cookie(COOKIE)
    return {"ok": True}


@app.get("/api/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        engine.week_grace_seen(db, user)       # opened the app after the Monday shortfall reminder: 30 minutes start
    except Exception:
        log.exception("week grace")
    on, spread, stale = engine.liquidity_settings(db)
    funds = engine.funds(db, user)
    week_warning = None          # short of margin after the weekly settlement: shown every time the app is opened, until fixed
    try:
        g = engine._week_grace_get(db, user.id)
        if g and funds.get("margin_short") and engine.week_grace(db, user.id):
            hard = datetime.fromisoformat(g["hard"])
            when = hard.strftime("%A, %I:%M %p").replace(", 0", ", ")
            week_warning = {"title": "Margin shortfall — reduce your positions",
                            "text": (f"Your coins went back to the allocated amount at the weekly settlement and your open positions need more margin than that. "
                                     f"Available Balance is {funds['available']:,.0f}.\n\nPlease reduce your positions before {when}. "
                                     f"If Available Balance is still below zero then, positions are squared off automatically until it is back above zero.")}
    except Exception:
        log.exception("week warning")
    return {"access": {"rows": [{"name": n, "fut": f, "opt": o} for n, f, o in _access.ROWS], "on": _access.effective(db, user)},
            "week_warning": week_warning, "user": _user_dict(user), "funds": funds, "feed": _feed_status() if (user.is_admin and not user.is_sub) else _feed_public(),
            "market_open": {ex: engine.market_open(ex) for ex in config.MARKET_HOURS}, "market_hours": config.MARKET_HOURS,
            "market_status": _market_status(), "usdinr": getattr(feed, "usdinr", lambda: None)(),
            "liquidity": {"on": on, "max_spread_pct": spread}, "alerts": _user_alerts(db, user)}


def _user_alerts(db, user) -> list:
    try:
        return json.loads(get_setting(db, f"user_alerts_{user.id}", "[]") or "[]")
    except Exception:
        return []


def _access_tick(db):
    """Once: accounts that already hold options when the switches arrive keep options on. Then, every minute:
    such an account goes back to the default for options as soon as it holds none (the Master is told)."""
    accs = db.query(User).filter_by(is_admin=False).filter(~User.username.startswith(_PROBE)).all()
    if (get_setting(db, "access_init", "") or "") != "1":
        kept = [u.username for u in accs if _access.keep_options_while_held(engine, db, u)]
        set_setting(db, "access_init", "1"); db.commit()
        log.info("trading access switched on; options kept on while held for: %s", ", ".join(kept) or "nobody")
        return
    for u in accs:
        if _access.options_flat_check(engine, db, u):
            n = _access.cancel_resting(engine, db, u)
            log.info("trading access: %s holds no options any more, options back to default (%d resting orders cancelled)", u.username, n)
            try:
                if _tg_ready():
                    asyncio.get_event_loop().run_in_executor(None, _probe._telegram,
                        f"limefx · trading access\n{u.display_name} ({u.username}) holds no option positions any more. Options are back to the default for this user; activate them from Master if needed.")
            except Exception:
                pass


def _access_view(db, u=None) -> dict:
    out = {"rows": [{"name": n, "fut": f, "opt": o} for n, f, o in _access.ROWS], "default": _access.default(db)}
    if u is not None:
        out["overrides"] = _access.overrides(db, u.id)
        out["effective"] = _access.effective(db, u)
        out["until_flat"] = (get_setting(db, f"access_optflat_{u.id}", "") or "") == "1"
    return out


class AccessIn(BaseModel):
    values: Optional[Dict[str, bool]] = None


@app.get("/api/admin/access")
def admin_access(uid: Optional[int] = None, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    u = db.get(User, uid) if uid else None
    if uid and (not u or u.is_admin):
        raise HTTPException(404, "User not found")
    return _access_view(db, u)


@app.post("/api/admin/access/default")
def admin_access_default(body: AccessIn, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    """Change the default table. Everyone follows it except for the switches the Master set on a user himself."""
    _b = dict(_access.default(db))
    _access.set_default(db, body.values or {})
    _note("Default trading access: " + (_diff(_b, dict(_access.default(db)), _access.LABEL) or "nothing changed"))
    n = sum(_access.cancel_resting(engine, db, u) for u in db.query(User).filter_by(is_admin=False).all())
    return {**_access_view(db), "cancelled": n}


@app.post("/api/admin/access/reset-all")
def admin_access_reset_all(admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    """Every user back to the default table."""
    n = 0
    _note("Trading access: every user put back on the default table")
    for u in db.query(User).filter_by(is_admin=False).all():
        _access.set_user(db, u.id, None)
        n += _access.cancel_resting(engine, db, u)
    return {**_access_view(db), "cancelled": n}


@app.post("/api/admin/users/{uid}/access")
def admin_user_access(uid: int, body: AccessIn, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    """Set one user's switches (values = the full table as shown), or send no values to go back to the default."""
    u = db.get(User, uid)
    if not u or u.is_admin:
        raise HTTPException(404, "User not found")
    _owners_user(db, uid)
    _b = dict(_access.effective(db, u))
    _access.set_user(db, uid, body.values)
    _note(f"Trading access of {u.username}: " + (("back to the default; " if body.values is None else "") + _diff(_b, dict(_access.effective(db, u)), _access.LABEL) or "nothing changed"))
    n = _access.cancel_resting(engine, db, u)
    engine._emit(u.id, {"type": "refresh"})
    return {**_access_view(db, u), "cancelled": n}


class AlertIn(BaseModel):
    title: str = "Notice"
    text: str


@app.post("/api/admin/users/{uid}/alert")
def admin_user_alert(uid: int, body: AlertIn, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    """Master leaves a pop-up message for one user; it shows when they next open the app, until they press OK."""
    u = db.get(User, uid)
    if not u or not body.text.strip():
        raise HTTPException(400, "Unknown user or empty message")
    _owners_user(db, uid)
    engine._user_alert(db, u, (body.title.strip() or "Notice")[:60], body.text.strip()[:1200])
    _note(f"Message left for {u.username}, titled: {(body.title.strip() or 'Notice')[:60]}")     # the title only: the text is between the Master and the user
    return {"ok": True, "pending": len(_user_alerts(db, u))}


@app.get("/api/admin/alerts")
def admin_alerts_waiting(admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    """Read-only: the pop-ups every user has not pressed OK on yet, oldest first, with how long each has
    been waiting. Nothing is changed or cleared by looking."""
    out, now = [], time.time()
    for u in _book_users(db).order_by(User.id).all():
        for a in _user_alerts(db, u):
            try:
                secs = max(0.0, now - int(a.get("id")) / 1000)
            except Exception:
                secs = None
            out.append({"user_id": u.id, "username": u.username, "display_name": u.display_name,
                        "title": str(a.get("title") or "")[:60], "at": str(a.get("text") or "").split("\n")[0][:30],
                        "hours": round(secs / 3600, 1) if secs is not None else None})
    out.sort(key=lambda x: -(x["hours"] or 0))
    return out


class AckIn(BaseModel):
    ids: Optional[List[str]] = None


@app.post("/api/alerts/ack")
def ack_alerts(body: Optional[AckIn] = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The user pressed OK on the pop-up: the alerts that pop-up showed (e.g. 'Position liquidated') are
    cleared. The page says which ones it showed; a message that arrived while the pop-up was still on the
    screen stays and is shown next (it used to be cleared unseen). A page that sends no list clears all."""
    try:
        engine.week_grace_seen(db, user)
    except Exception:
        log.exception("week grace")
    cur = _user_alerts(db, user)
    if cur:
        shown = None if body is None or body.ids is None else {str(x) for x in body.ids}
        keep = [] if shown is None else [a for a in cur if str(a.get("id")) not in shown]
        if len(keep) != len(cur):
            set_setting(db, f"user_alerts_{user.id}", json.dumps(keep)); db.commit()
    return {"ok": True}


class PasswordIn(BaseModel):
    old_password: str
    new_password: str


@app.post("/api/password")
def change_password(body: PasswordIn, request: Request, response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)):
    # Wrong tries at the current password are counted like wrong tries at the login (five, then five minutes'
    # wait). Until 21 Nov 2026 they were not counted at all: whoever held a login of an account (a shared
    # phone, a copied login) could guess its password here without limit, and each guess is checked the slow
    # way on purpose, so one login guessing without pause made every other user's screens and orders about
    # five times slower.
    key = f"pwchange:{user.id}"
    _throttle_check(key)
    if not verify_password(body.old_password, user.password_hash):
        _throttle_fail(key)
        raise HTTPException(400, "Current password is wrong")
    _throttle_ok(key)
    if len(body.new_password) < 6:
        raise HTTPException(400, "Password must be at least 6 characters")
    if body.new_password == body.old_password:
        raise HTTPException(400, "Choose a new password that is different from the current one")
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    user.pw_changed_at = float(int(time.time()))      # every login made before this moment stops working...
    db.commit()
    tok = make_token(user)                            # ...except this device, which gets a fresh one
    _set_login_cookie(request, response, tok, user.username)
    return {"ok": True, "token": tok}


def _user_dict(u: User):
    return {"id": u.id, "username": u.username, "display_name": u.display_name, "is_admin": u.is_admin, "is_sub": bool(u.is_sub), "master_id": u.master_id, "deleted": bool(u.deleted_at),
            "is_active": u.is_active, "balance": round(u.balance, 2), "twofa": bool(u.totp_enabled),
            "must_change_password": bool(u.must_change_password)}


# ---- market data ------------------------------------------------------------------------
# Commodities the exchange lists but nobody trades (no buyers or sellers on any contract, stale price).
# Left out of the lists users browse. Override with PT_HIDE_UNDERLYINGS=NAME,NAME (empty = hide nothing).
HIDE_UNDERLYINGS = {s.strip().upper() for s in os.environ.get("PT_HIDE_UNDERLYINGS", "KAPAS,COTTON").split(",") if s.strip()}


@app.get("/api/underlyings")
def underlyings(user: Optional[User] = Depends(optional_user)):   # visitors may browse the scrip lists
    out = []
    from .feed.base import kind_of
    has_opt = {(i.exchange, i.name) for i in feed.instruments.values() if i.instrument_type in ("CE", "PE")}
    for exch, names in feed.underlyings().items():
        for n in names:
            if n in HIDE_UNDERLYINGS:
                continue
            it = feed.index_token_for(n)
            out.append({"exchange": exch, "name": n, "spot_token": it, "kind": kind_of(exch, n), "has_options": (exch, n) in has_opt})
    order = {"NFO": 0, "BFO": 1, "MCX": 2, "CDS": 3, "CRYPTO": 4, "FOREX": 5}
    korder = {"index": 0, "mcx": 1, "currency": 2, "crypto": 3, "forex": 4, "global": 5, "stock": 6}
    out.sort(key=lambda x: (korder[x["kind"]], order.get(x["exchange"], 9), x["name"]))
    return out


@app.get("/api/expiries")
def expiries(exchange: str, name: str, user: User = Depends(current_user)):
    from .engine import ist_now
    n = ist_now(); today = n.date().isoformat()
    from .market_calendar import expiry_time_str
    from .feed.base import kind_of
    close = expiry_time_str(exchange, n.date(), index=(exchange in ("NFO", "BFO") and kind_of(exchange, name) == "index"))
    out = [e for e in feed.expiries(exchange, name) if e > today or (e == today and n.strftime("%H:%M") < close)]
    return out


@app.get("/api/chain")
def chain(exchange: str, name: str, expiry: str, user: User = Depends(current_user)):
    items = feed.chain(exchange, name, expiry)
    return {"spot_token": feed.index_token_for(name), "instruments": [i.to_dict() for i in items]}


@app.get("/api/futures")
def futures(exchange: str, name: str, user: Optional[User] = Depends(optional_user)):   # visitors may see futures prices
    today = date.today().isoformat()
    items = sorted((i for i in feed.instruments.values()
                    if i.exchange == exchange and i.name == name and i.instrument_type == "FUT" and (i.expiry >= today or not i.expiry)
                    and not feed.dead_weekly(i) and not engine.expired(i)),   # an expired contract is not offered (18 Nov 2026)
                   key=lambda x: x.expiry)
    return [i.to_dict() for i in items]


@app.get("/api/candles")
async def candles(token: int, interval: str = "5m", user: User = Depends(current_user)):
    ins = feed.instruments.get(token)
    if not ins or ins.segment == "INDICES":
        raise HTTPException(404, "charts are available for options and futures only")
    data = await asyncio.get_event_loop().run_in_executor(_chart_pool, feed.candles, token, interval)
    return {"interval": interval, "candles": data}


# Showcase: what the public home page, the scrolling ticker and a new user's watchlist show.
# Indices, the most-traded F&O stocks, and the main MCX commodities. Override with PT_SHOWCASE=NIFTY,RELIANCE,GOLD,...
_SHOWCASE_DEFAULT = ["NIFTY", "BANKNIFTY", "SENSEX",
                     "RELIANCE", "HDFCBANK", "ICICIBANK", "SBIN", "INFY", "TCS", "TATAMOTORS", "BHARTIARTL", "ITC", "LT",
                     "GOLD", "SILVER", "CRUDEOIL", "NATURALGAS", "COPPER", "USDINR", "BTC", "ETH", "SOL", "EURUSD", "XAUUSD",
                     "US500", "USTEC", "US30", "XTIUSD"]
SHOWCASE = [s.strip().upper() for s in os.environ.get("PT_SHOWCASE", ",".join(_SHOWCASE_DEFAULT)).split(",") if s.strip()]
DEFAULT_WATCH = [(None, n) for n in SHOWCASE]


def _default_watch_instruments():
    out = []
    for ex, name in DEFAULT_WATCH:
        tok = feed.index_token_for(name)
        ins = feed.instruments.get(tok) if tok else None
        if ins:
            out.append(ins)
    return out


def _market_status():
    from .market_calendar import status, ist_now
    if not config.ENFORCE_MARKET_HOURS:
        out = {ex: {"open": True, "holiday": None, "opens_at": None, "closes_at": None, "label": "open"} for ex in ("NFO", "BFO", "MCX", "CDS", "CRYPTO", "FOREX")}
    else:
        out = {ex: status(ex) for ex in ("NFO", "BFO", "MCX", "CDS", "CRYPTO", "FOREX")}
    try:   # "US" chip: follows the S&P 500 contract's own timetable (the Global section)
        h = forex.hours("US500") if forex else None
        if h:
            out["US"] = {"open": h["open"], "holiday": None, "opens_at": h["opens_at"], "closes_at": h["closes_at"],
                         "label": "open" if h["open"] else "closed", "today": ist_now().date().isoformat()}
    except Exception:
        log.exception("US market status failed")
    return out


def _public_tokens():
    """Tokens a not-logged-in visitor may stream: every spot and every futures contract (no option
    chains — those, and trading, need a login). Cached per instrument load."""
    key = len(feed.instruments)
    if _public_tokens._cache[0] != key:
        toks = {i.token for i in _default_watch_instruments()}
        today = date.today().isoformat()
        for i in feed.instruments.values():
            if i.segment == "INDICES" or (i.instrument_type == "FUT" and i.expiry >= today):
                toks.add(i.token)
        _public_tokens._cache = (key, toks)
    return _public_tokens._cache[1]
_public_tokens._cache = (-1, set())

GUEST_SUB_CEILING = 2400   # leave headroom under Zerodha's 3000-instrument socket limit for users
USER_SUB_LIMIT = 1200      # contracts one account may stream at once across all its tabs (a watchlist plus the biggest option chain is a few hundred)
USER_SUB_CEILING = 2900    # users' screens never push the socket past its limit; orders and open positions keep the last 100


def _ticker():
    from .feed.base import kind_of
    out = []
    for i in _default_watch_instruments():
        ex = i.exchange if i.exchange in ("MCX", "CDS", "CRYPTO", "FOREX") else ("BFO" if i.exchange == "BSE" else "NFO")
        out.append({"exchange": ex, "name": i.name, "spot_token": i.token, "kind": kind_of(ex, i.name)})
    return out


@app.get("/api/public/home")
def public_home():
    """What a visitor sees before logging in."""
    tick = _ticker()
    return {"watchlist": [i.to_dict() for i in _default_watch_instruments()], "ticker": tick, "feed": _feed_public(),
            "market_open": {ex: engine.market_open(ex) for ex in config.MARKET_HOURS}, "market_hours": config.MARKET_HOURS,
            "market_status": _market_status(), "usdinr": getattr(feed, "usdinr", lambda: None)()}


@app.get("/api/watchlist")
def watchlist(user: User = Depends(current_user), db: Session = Depends(get_db)):
    has_global = any(getattr(i, "segment", "") == "GLOBAL-SPOT" for i in feed.instruments.values())
    if not db.query(Watch).filter_by(user_id=user.id).first() and feed.instruments:
        # empty watchlist (new user, or everything removed) -> start from the showcase list
        for n, ins in enumerate(_default_watch_instruments()):
            db.add(Watch(user_id=user.id, token=ins.token, symbol=ins.symbol, exchange=ins.exchange, position=n))
        set_setting(db, f"watch_seeded_{user.id}", "1"); set_setting(db, f"watch_showcase_{user.id}", "1"); set_setting(db, f"watch_showcase2_{user.id}", "1"); set_setting(db, f"watch_showcase3_{user.id}", "1")
        if has_global:
            set_setting(db, f"watch_showcase4_{user.id}", "1")
        db.commit()
    elif (not get_setting(db, f"watch_showcase_{user.id}") or not get_setting(db, f"watch_showcase2_{user.id}")
          or (not get_setting(db, f"watch_showcase3_{user.id}") and any(getattr(i, "exchange", "") == "FOREX" for i in feed.instruments.values()))
          or (has_global and not get_setting(db, f"watch_showcase4_{user.id}"))) and feed.instruments:
        # one-time: add the showcase scrips (top stocks, then currency + crypto) to watchlists created before they existed
        have = {w.token for w in db.query(Watch).filter_by(user_id=user.id).all()}
        last = db.query(Watch).filter_by(user_id=user.id).order_by(Watch.position.desc()).first()
        pos = (last.position + 1) if last else 0
        for ins in _default_watch_instruments():
            if ins.token not in have:
                db.add(Watch(user_id=user.id, token=ins.token, symbol=ins.symbol, exchange=ins.exchange, position=pos)); pos += 1
        set_setting(db, f"watch_showcase_{user.id}", "1"); set_setting(db, f"watch_showcase2_{user.id}", "1"); set_setting(db, f"watch_showcase3_{user.id}", "1")
        if has_global:
            set_setting(db, f"watch_showcase4_{user.id}", "1")
        db.commit()
    rows = db.query(Watch).filter_by(user_id=user.id).order_by(Watch.position, Watch.id).all()
    out = []
    for w in rows:
        ins = feed.instruments.get(w.token)
        if ins:
            out.append({**ins.to_dict(), "watch_id": w.id})
    return out


class WatchIn(BaseModel):
    token: int


@app.post("/api/watchlist")
def watchlist_add(body: WatchIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ins = feed.instruments.get(body.token)
    if not ins:
        raise HTTPException(404, "unknown contract")
    if db.query(Watch).filter_by(user_id=user.id, token=body.token).first():
        return {"ok": True}
    if db.query(Watch).filter_by(user_id=user.id).count() >= 50:
        raise HTTPException(400, "Watchlist is full (50)")
    last = db.query(Watch).filter_by(user_id=user.id).order_by(Watch.position.desc()).first()
    db.add(Watch(user_id=user.id, token=body.token, symbol=ins.symbol, exchange=ins.exchange, position=(last.position + 1) if last else 0)); db.commit()
    return {"ok": True}


class WatchOrder(BaseModel):
    tokens: List[int]


@app.put("/api/watchlist/order")
def watchlist_reorder(body: WatchOrder, user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = {w.token: w for w in db.query(Watch).filter_by(user_id=user.id).all()}
    n = 0
    for tok in body.tokens:
        if tok in rows:
            rows[tok].position = n; n += 1
    for w in sorted((w for t, w in rows.items() if t not in body.tokens), key=lambda w: w.id):
        w.position = n; n += 1
    db.commit()
    return {"ok": True}


@app.delete("/api/watchlist/{token}")
def watchlist_remove(token: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.query(Watch).filter_by(user_id=user.id, token=token).delete(); db.commit()
    return {"ok": True}


@app.get("/api/search")
def search(q: str, user: User = Depends(current_user)):
    if len(q) < 2:
        return []
    # A contract that has expired (this afternoon, or yesterday while the server's own calendar day has not
    # turned yet) is not offered: it used to head the list until the next morning and every order on it
    # was refused "This contract has expired".
    return [i.to_dict() for i in feed.search(q, skip=engine.expired)]


@app.get("/api/instrument/{token}")
async def instrument(token: int, user: User = Depends(current_user)):
    i = feed.instruments.get(token)
    if not i:
        raise HTTPException(404, "unknown instrument")
    await _ensure_price(token, uid=user.id)
    return {**i.to_dict(), "price": _pub_tick(feed.prices.get(token))}


# ---- trading --------------------------------------------------------------------------------
class OrderIn(BaseModel):
    token: int
    side: str
    lots: int
    order_type: str = "MARKET"
    leverage: Optional[float] = None
    limit_price: Optional[float] = None
    trigger_price: Optional[float] = None
    validity: Optional[str] = "DAY"
    product: Optional[str] = None


ORDER_STREAM_LIMIT = 25     # contracts one account may have streaming only because it sent an order or looked one up
ORDER_STREAM_CEILING = 2980 # such streams never take the last places on the price socket (open positions need them)
_temp_streams: dict = {}    # user id -> {token: time the temporary stream ends}


def _temp_stream_end(uid: int, token: int):
    feed.unsubscribe([token])
    mine = _temp_streams.get(uid)
    if mine is not None:
        mine.pop(token, None)
        if not mine:
            _temp_streams.pop(uid, None)


def _temp_stream(uid: int, token: int) -> bool:
    """Stream a contract for half a minute on behalf of one account (an order or a look-up on a contract
    nobody is watching). A fill or a resting order keeps it streaming on its own. One account can hold only
    a few of these at a time: without that limit, orders sent on thousands of different contracts (even
    orders that are refused) filled the price socket and left no room for anyone else's contracts.
    False = this account has too many already, or the socket is full."""
    mine = _temp_streams.setdefault(uid, {})
    if token in mine:
        return True
    if len(mine) >= ORDER_STREAM_LIMIT or (token not in feed._refcount and len(feed._refcount) >= ORDER_STREAM_CEILING):
        if not mine:
            _temp_streams.pop(uid, None)
        return False
    mine[token] = time.time() + 30
    feed.subscribe([token])
    asyncio.get_event_loop().call_later(30, _temp_stream_end, uid, token)
    return True


# ---- order guard (owner's decision, 2 Dec 2026) -------------------------------------------------------------
# A trader scalped thin stock futures for 87% wins in holds of about 44 seconds; a quarter of his fills were at
# prices the exchange had already moved past (our quote was behind the market). Every order a user sends now:
#   1. waits order_delay_sec (1.5 s) before it is filled, so nobody can act on a move seen elsewhere first;
#   2. is filled only on a price at most fresh_price_sec (3 s) old; an older one is fetched fresh from the
#      broker first (NSE / BSE / MCX / Currency), and if that fails the order is refused with "try again";
#   3. may follow the same account's last order by no less than order_gap_sec (1 s).
# The figures are on the owner's Settings page (engine.GUARD has the defaults).
# The daily safety check's own test accounts are left out of 1 and 3 (it times its orders to the second).
_last_order_at: dict = {}
# The fresh-price fetch has workers of its own (4 Dec 2026). It used the few shared ones (six on a small server)
# that also draw the charts, work out a new user's password, fetch the 3:00-3:30 pm average for the expiry
# settlement, write the backups and send the owner's alarms. With the broker not answering, each waiting order
# held one for many seconds: one user pressing Buy once a second on a late contract took them all, and a chart,
# a master's New user and the owner's own pages waited 18 seconds each.
from concurrent.futures import ThreadPoolExecutor as _ThreadPool
_fresh_pool = _ThreadPool(max_workers=16, thread_name_prefix="fresh-price")
# ...and so have the charts, which ask the same broker for their history: one user opening charts (eight at a time)
# while the broker did not answer took the shared workers the same way (a master's New user 5 s, found 4 Dec 2026).
_chart_pool = _ThreadPool(max_workers=8, thread_name_prefix="chart")


NOT_AVAILABLE = "This contract is not available for trading at the moment. Please try again shortly"


async def _order_guard(db, user: User, token: int):
    g = engine.guard_settings(db)
    gap_s, delay_s, fresh_s = g["order_gap_sec"], g["order_delay_sec"], g["fresh_price_sec"]
    db.rollback()
    test_acct = _probe.is_probe(user.username)
    now = time.time()
    t0 = now                      # the moment the order reached us (engine.price_after)
    if not test_acct and gap_s > 0:
        last = _last_order_at.get(user.id, 0.0)
        if now - last < gap_s:
            raise HTTPException(429, "One order at a time — please wait a moment and press again")
        _last_order_at[user.id] = now
        if len(_last_order_at) > 5000:
            for k in [k for k, v in _last_order_at.items() if now - v > 60]:
                _last_order_at.pop(k, None)
    if not test_acct and delay_s > 0:
        await asyncio.sleep(delay_s)
    ins = feed.instruments.get(token)
    if fresh_s <= 0 or ins is None or ins.exchange not in engine.THIN_EXCHANGES or not engine.market_open(ins.exchange):
        return
    max_late = g["max_exchange_lag_sec"]
    wait_s = g["causal_wait_sec"]
    if wait_s > 0 and not test_acct and getattr(feed, "stamps_exchange_time", False) and feed.prices.get(token):
        # 5 Dec 2026: fill only on a price the exchange stamped after this order arrived (engine.price_after).
        began = time.time()
        while True:
            ok_, _why = engine.price_after(feed.prices.get(token), t0, max_late, time.time() - began, wait_s)
            if ok_:
                engine.causal_why[(user.id, token)] = (time.time(), _why)       # for the owner's note on the fill
                return
            if time.time() - began >= wait_s:
                break
            await asyncio.sleep(0.05)
        # Nothing born after the order, and the stream is behind or this contract's price came late: one fresh
        # quote from the broker, taken only if the exchange stamped it around or after the order. Otherwise nobody
        # can say what this contract's price is right now: refused (the owner's words: rather reject).
        try:
            got = await asyncio.get_event_loop().run_in_executor(_fresh_pool, feed.refresh_quote, token)
        except Exception:
            log.exception("fresh price fetch failed")
            got = None
        if got and any((d.get("xts") or 0) >= t0 - 1.0 for d in got):
            for d in got:
                feed._publish(d)
            engine.causal_why[(user.id, token)] = (time.time(), "fetched")
            return
        raise HTTPException(400, NOT_AVAILABLE)
    age = feed.tick_age(token)
    late = (feed.prices.get(token) or {}).get("lag") or 0     # seconds this price was behind the exchange when it reached us
    if age is None or (age <= fresh_s and (max_late <= 0 or late <= max_late)):
        return          # no price at all yet: the order waits for its first one below
    try:
        got = await asyncio.get_event_loop().run_in_executor(_fresh_pool, feed.refresh_quote, token)
    except Exception:
        log.exception("fresh price fetch failed")
        got = None
    if got:
        for d in got:
            feed._publish(d)
        return
    raise HTTPException(400, "The price of this contract is a few seconds old and is being updated — please try again in a moment")


async def _ensure_price(token: int, timeout=3.0, uid: int = 0):
    if feed.ltp(token) is None and token in feed.instruments:
        if not _temp_stream(uid, token):
            return
        t0 = time.time()
        while feed.ltp(token) is None and time.time() - t0 < timeout:
            await asyncio.sleep(0.1)


def _feed_up(exchange: str) -> bool:
    """True when the price feed that serves this exchange is connected."""
    if exchange == "CRYPTO":
        return bool(crypto and crypto.connected)
    if exchange == "FOREX":
        return bool(forex and forex.connected)
    return bool(feed.connected)


@app.post("/api/orders")
async def place_order(body: OrderIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    ins = feed.instruments.get(body.token)
    if ins and not _feed_up(ins.exchange):
        raise HTTPException(400, "Price feed for this market is down. Orders will be rejected until the feed is back up.")
    uid_ = user.id
    _p0 = engine._position(db, uid_, body.token)
    _held0 = _p0.qty if _p0 else 0          # what the account holds on this contract as the order arrives, before its wait
    await _order_guard(db, user, body.token)
    db.rollback()      # hand the database connection back while this order waits for a price and for its turn
    await _ensure_price(body.token, uid=uid_)
    # A contract nobody is streaming has a frozen price. Stream it for this order and wait for a new
    # price (some feeds publish only every few seconds); a fill or a resting order then keeps it streaming
    # on its own. The stream is kept half a minute so that a retry finds the price already live.
    if ins is not None and not feed.live(body.token):
        if not _temp_stream(uid_, body.token):
            raise HTTPException(429, "Too many orders on contracts you are not viewing — open the contract, or wait half a minute")
        t0 = time.time()
        while not feed.live(body.token) and time.time() - t0 < 6.0:
            await asyncio.sleep(0.1)
    async with engine._lock:
        db.expire_all()   # objects loaded before we got the lock may be stale (concurrent orders)
        streams = feed._refcount.get(body.token, 0)
        _lots = body.lots
        _sgn = 1 if str(body.side).upper() == "BUY" else -1
        if ins is not None and _held0 and (_held0 > 0) != (_sgn > 0) and 0 < _lots * ins.lot_size <= abs(_held0):
            # An order that, when it was sent, only closed the position or part of it (the Exit of the Positions
            # screen is such an order, for all the lots held at the press). Every order waits 1.5 s since 2 Dec 2026
            # and in that wait the position can get smaller: the automatic square-off takes lots, the user's own
            # stop-loss or target fills, a Square off is pressed. Sent on as it was, the Exit then asked for more
            # lots than were left: on an account short of margin it was refused whole ("Insufficient coins", with
            # 306 of 315 lots still open and falling), and with coins to spare it sold the difference short (long 6
            # with a stop for 2, Exit of 6: 2 lots SHORT that nobody asked for; found 3 Dec 2026; owner, 26 Nov:
            # "account should not hold a short position it never asked for"). It closes what is left and no more.
            _p1 = engine._position(db, uid_, body.token)
            _now = _p1.qty if _p1 else 0
            if not _now or (_now > 0) != (_held0 > 0):
                raise HTTPException(400, "This position has already been closed")
            if _lots * ins.lot_size > abs(_now):
                _lots = abs(_now) // ins.lot_size
        try:
            o = engine.place_order(db, user, body.token, body.side, _lots, body.order_type,
                                   body.limit_price, body.trigger_price, body.leverage,
                                   validity=body.validity or "DAY", product=body.product)
        except EngineError as e:
            # a refused order leaves nothing streaming for good (the engine starts a stream when it finds
            # no price; the half-minute stream above already covers the retry)
            extra = feed._refcount.get(body.token, 0) - streams
            if extra > 0 and not db.query(Order).filter_by(token=body.token, status="OPEN").first() \
                    and not db.query(Position).filter_by(token=body.token, is_closed=False).first():
                feed.unsubscribe([body.token] * extra)
            raise HTTPException(400, str(e))
    return {"order": engine.order_dict(o), "funds": engine.funds(db, user)}


@app.get("/api/margin")
def margin(token: int, side: str, lots: int, price: Optional[float] = None, leverage: Optional[float] = None,
           user: User = Depends(current_user), db: Session = Depends(get_db)):
    ins = feed.instruments.get(token)
    if not ins:
        raise HTTPException(404, "unknown instrument")
    import math
    if price is not None and not (math.isfinite(price) and price > 0):
        price = None
    if leverage is not None and not math.isfinite(leverage):
        leverage = None
    lots = max(0, min(int(lots), 100000))
    p = price or feed.ltp(token) or 0
    qty = lots * ins.lot_size
    if leverage is not None and (not ins.leverage_options or not (1 <= leverage <= max(ins.leverage_options))):
        leverage = None
    return {"margin": engine._opening_margin(db, user, ins, side.upper(), qty, p, leverage), "qty": qty,
            "full_margin": engine.required_margin(db, ins, side.upper(), qty, p, leverage),
            "commission": engine.commission(db, ins, p, qty) if qty else 0.0, "commission_pct": engine.commission_terms(db, ins)[0],
            "commission_flat": engine.commission_terms(db, ins)[1],
            "value_factor": engine.vf(ins), "usdinr": getattr(feed, "usdinr", lambda: None)()}


@app.delete("/api/orders/{order_id}")
async def cancel_order(order_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.rollback()      # no database connection is held while waiting for its turn
    async with engine._lock:
        db.expire_all()   # objects loaded before we got the lock may be stale (concurrent orders)
        try:
            engine.cancel_order(db, user, order_id)
        except EngineError as e:
            raise HTTPException(400, str(e))
    return {"ok": True}


def _dated(q, col, from_, to, default_limit):
    """Optional IST date range (?from=YYYY-MM-DD&to=YYYY-MM-DD) for the user's own lists."""
    if from_ or to:
        try:
            start, end, _f, _t = _range(from_, to)
        except ValueError:
            raise HTTPException(400, "Dates must look like 2026-11-30")
        return q.filter(col >= start, col < end).limit(2000)
    return q.limit(default_limit)


@app.get("/api/orders")
def list_orders(from_: Optional[str] = Query(None, alias="from"), to: Optional[str] = None,
                user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = _dated(db.query(Order).filter_by(user_id=user.id).order_by(Order.id.desc()), Order.created_at, from_, to, 200).all()
    return [engine.order_dict(o) for o in rows]


@app.get("/api/positions")
def list_positions(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.query(Position).filter_by(user_id=user.id, is_closed=False).all()
    return [engine.position_dict(p) for p in rows]


@app.post("/api/positions/{pos_id}/close")
async def close_position(pos_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = db.query(Position).filter_by(id=pos_id, user_id=user.id, is_closed=False).first()
    if not p or not p.qty:
        raise HTTPException(404, "position not found")
    if feed.instruments.get(p.token) is None:
        # the contract list of this market is not loaded (restart while its price source could not be reached):
        # say so, instead of "Unknown or non-tradable instrument" on a position the user can see
        raise HTTPException(400, "Prices for this contract are offline right now — you can exit as soon as they are back")
    tok_ = p.token
    await _order_guard(db, user, tok_)
    db.rollback()      # no database connection is held while waiting for its turn
    async with engine._lock:
        db.expire_all()   # objects loaded before we got the lock may be stale (concurrent orders)
        # exit first; resting stops/targets are cancelled only once the exit has gone through — if the
        # market is closed the position stays, and so must its stop-loss
        # A position bigger than the exchange freeze quantity is exited in freeze-sized slices, like a
        # broker does, instead of telling the user to split it by hand.
        from .config import FREEZE_QTY
        ins_ = feed.instruments.get(p.token)
        fz = FREEZE_QTY.get(ins_.name) if ins_ and ins_.exchange in ("NFO", "BFO") else None
        chunk = max(1, fz // p.lot_size) if fz else 10 ** 9
        if ins_:
            # ...and never in slices bigger than one order may be: a position of more than 500 lots built
            # with several orders (Currency, stock futures, MCX) could not be closed with Exit at all, the
            # answer was "Enter a number of lots between 1 and 500" (found 20 Nov 2026)
            chunk = min(chunk, engine.max_lots(ins_))
        side_ = "SELL" if p.qty > 0 else "BUY"
        left = abs(p.qty) // p.lot_size
        o = None
        while left > 0:
            n = min(left, chunk)
            try:
                o2 = engine.place_order(db, user, p.token, side_, n)
            except EngineError as e:
                if o is None:
                    raise HTTPException(400, str(e))
                break
            o = o2
            if o.status != "FILLED" or (o.qty // p.lot_size) < n:
                break          # book ran out of depth: stop here, the rest stays open
            left -= n
        cancelled = engine.cancel_pending_for(db, user, p.token) if left == 0 else 0
    if o is None:
        # The position was closed while this Exit waited for its turn (the wait before a fill is 1.5 s since 2 Dec
        # 2026): by the automatic square-off, a margin call, the user's own stop-loss, an expiry or a Square off.
        # Nothing is left to sell. The press used to be answered with a server error (found 3 Dec 2026).
        raise HTTPException(400, "This position has already been closed")
    return {"order": engine.order_dict(o), "cancelled_orders": cancelled}


@app.get("/api/trades")
def list_trades(from_: Optional[str] = Query(None, alias="from"), to: Optional[str] = None,
                user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = _dated(db.query(Trade).filter_by(user_id=user.id).order_by(Trade.id.desc()), Trade.created_at, from_, to, 300).all()
    return [{"id": t.id, "symbol": t.symbol, "exchange": t.exchange, "side": t.side, "qty": t.qty,
             "price": t.price, "realised_pnl": t.realised_pnl, "commission": t.commission or 0.0,
             "created_at": t.created_at.isoformat() + "Z"} for t in rows]


@app.get("/api/ledger")
def list_ledger(from_: Optional[str] = Query(None, alias="from"), to: Optional[str] = None,
                user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = _dated(db.query(Ledger).filter_by(user_id=user.id).order_by(Ledger.id.desc()), Ledger.created_at, from_, to, 300).all()
    return [{"id": l.id, "amount": l.amount, "balance_after": l.balance_after, "kind": l.kind, "note": l.note,
             "created_at": l.created_at.isoformat() + "Z"} for l in rows]


# ---- websocket ------------------------------------------------------------------------------
WS_MSG_MAX = 65536      # characters in one message on the price socket (a subscription to a few hundred contracts is a few thousand)


def _ws_msg_ok(raw: str) -> bool:
    """A message on the price socket is a short list of contracts. Anyone, with no login, could send
    messages of many megabytes one after the other: reading each one held the whole server for a third of
    a second, and with four such connections every user's screen took 0.2 to 1.2 seconds per click
    (19 Nov 2026). An oversized message now ends that connection unread."""
    return len(raw) <= WS_MSG_MAX


class _WsPace:
    """How fast one price-socket connection is listened to. A screen sends a message when the user moves
    to another list (which contracts to show) and a ping every 15 seconds. Before 20 Nov 2026 a connection
    was read as fast as it could send, and the server did nothing else while messages were waiting: four
    visitors' connections sending pings without pause stopped the whole site (pages, orders, prices) for
    as long as they kept it up, half a minute for eight seconds of sending; subscribe / unsubscribe of
    2,000 contracts in a loop made every click several times slower. Now a connection has an allowance
    (BURST messages, refilled at RATE a second; a long list of contracts counts for more) and a
    connection that has used it up is read only as fast as the allowance refills, at most one message
    every MAX_WAIT seconds. Its own messages wait; nobody else does."""
    BURST = 120.0
    RATE = 10.0
    PER_CONTRACTS = 200      # this many contracts in one message count as one more message
    MAX_WAIT = 2.0

    def __init__(self):
        self.left = self.BURST
        self.at = time.monotonic()

    def wait(self, msg) -> float:
        """Seconds to wait before this message is acted on (0 = no wait)."""
        now = time.monotonic()
        self.left = min(self.BURST, self.left + (now - self.at) * self.RATE)
        self.at = now
        try:
            n = len(msg.get("tokens") or ())
        except Exception:
            n = 0
        self.left -= 1.0 + n / self.PER_CONTRACTS
        if self.left >= 0:
            return 0.0
        return min(self.MAX_WAIT, -self.left / self.RATE)


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    tok = ws.cookies.get(COOKIE) or ws.query_params.get("token")
    data = decode_token(tok) if tok else None
    if data:
        # password typed but 2FA code not yet given, or the account is gone / frozen: a visitor, nothing more
        _db = SessionLocal()
        try:
            _u = None if data.get("pre2fa") else _db.get(User, data.get("uid"))
        finally:
            _db.close()
        if not _u or not (_u.is_active or (_u.is_admin and not _u.is_sub)) or not _session_current(data, _u):
            data = None
    guest = not data
    await ws.accept()
    c = Client(ws, data["uid"] if data else 0)
    allowed = _public_tokens() if guest else None
    clients.append(c)

    async def pump_events():
        while True:
            ev = await c.queue.get()
            await ws.send_text(json.dumps(ev))

    pump = asyncio.create_task(pump_events())
    pace = _WsPace()
    try:
        while True:
            raw = await ws.receive_text()
            if not _ws_msg_ok(raw):
                await ws.close(1009); break
            msg = json.loads(raw)
            await asyncio.sleep(pace.wait(msg))    # lets everybody else be served between two messages
            if msg.get("type") == "subscribe":
                toks = [int(t) for t in msg.get("tokens", [])]
                if allowed is not None:
                    allowed = _public_tokens()
                    toks = [t for t in toks if t in allowed]
                new = set(toks) - c.tokens
                if guest and len(feed._refcount) + len(new) > GUEST_SUB_CEILING:
                    # visitors never squeeze users out of the Zerodha socket
                    new = {t for t in new if t in feed._refcount}
                if not guest:
                    # one account cannot fill the socket either (it would leave no room for everyone else's contracts)
                    mine = set().union(*[x.tokens for x in clients if x.user_id == c.user_id])
                    room = USER_SUB_LIMIT - len(mine)
                    keep = set()
                    for t in toks:
                        if t in new and t not in keep and (t in mine or room > 0):
                            keep.add(t); room -= t not in mine
                    new = keep
                    if len(feed._refcount) + sum(1 for t in new if t not in feed._refcount) > USER_SUB_CEILING:
                        new = {t for t in new if t in feed._refcount}
                feed.subscribe(list(new))
                c.tokens |= new
                # immediate snapshot of what we already have
                snap = [_pub_tick(feed.prices[t]) for t in toks if t in feed.prices]
                if snap:
                    await ws.send_text(json.dumps({"type": "ticks", "ticks": snap}))
            elif msg.get("type") == "unsubscribe":
                toks = [int(t) for t in msg.get("tokens", [])]
                gone = set(toks) & c.tokens
                feed.unsubscribe(list(gone))
                c.tokens -= gone
            elif msg.get("type") == "ping":
                await ws.send_text(json.dumps({"type": "pong", "feed": _feed_public()}))
    except WebSocketDisconnect:
        pass
    except Exception as e:
        log.debug("ws error: %s", e)
    finally:
        pump.cancel()
        if c in clients:
            clients.remove(c)
        feed.unsubscribe(list(c.tokens))


# ---- admin ------------------------------------------------------------------------------------
class UserIn(BaseModel):
    username: str
    password: str
    display_name: str = ""
    initial_coins: float = 0


@app.get("/api/admin/users")
def admin_users(master: Optional[int] = None, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    return _users_rows(db, master)


def _users_rows(db, master: Optional[int] = None) -> list:
    out = []
    for u in _book_users(db, master).order_by(User.id).all():
        if u.deleted_at and not db.query(Trade.id).filter_by(user_id=u.id).first():
            continue          # deleted before it ever traded: nothing to show (its coin lines stay in the database)
        f = engine.funds(db, u)
        out.append({**_user_dict(u), **f,
                    "open_positions": db.query(Position).filter_by(user_id=u.id, is_closed=False).count(),
                    "trades": db.query(Trade).filter_by(user_id=u.id).count(),
                    "total_credited": sum(l.amount for l in db.query(Ledger).filter_by(user_id=u.id)
                                          .filter(Ledger.kind.in_(["ADMIN_CREDIT", "ADMIN_DEBIT"]))),
                    "settled_total": _weekly.settled_total(db, u),      # sum of finished weeks' results
                    # closed trades since the very beginning (what "Realised" means on every screen and in the Excel files)
                    "realised_closed": round(sum((t.realised_pnl or 0.0) for t in db.query(Trade.realised_pnl).filter(Trade.user_id == u.id)), 2) + 0.0,
                    "commission_total": round(-sum(l.amount for l in db.query(Ledger).filter_by(user_id=u.id, kind="COMMISSION")), 2)})
    return out


def _book_totals(db) -> tuple:
    """(coins allocated, users' net balance) across the owner's own users, right now."""
    alloc = equity = 0.0
    for u in _book_users(db).all():
        alloc += sum(l.amount for l in db.query(Ledger).filter_by(user_id=u.id).filter(Ledger.kind.in_(["ADMIN_CREDIT", "ADMIN_DEBIT"])))
        equity += engine.funds(db, u)["equity"]
    return round(alloc, 2), round(equity, 2)


async def weekly_loop():
    """Weekly settlement at Sunday 23:59:59 IST (see weekly.py). Fills are held for the last three seconds of
    the week and until the cut-off has run, so no trade can fall between two weeks. If the site was down at
    the cut-off it runs as soon as prices are back, and that week is marked as closed late."""
    started = time.time()
    ist = timedelta(hours=5, minutes=30)
    db = SessionLocal()
    try:
        if not get_setting(db, "week_closed"):      # first start with this feature: begin with the week now running
            set_setting(db, "week_closed", _weekly.last_finished_week_end(datetime.utcnow() + ist).isoformat())
    finally:
        db.close()
    marks_at = 0.0; failures = 0; pause_until = 0.0
    while True:
        _wd.beat("weekly")
        fast = False; closing_fast = False
        try:
            now = datetime.utcnow() + ist
            last_seconds = now.weekday() == 6 and now.hour == 23 and now.minute == 59 and now.second >= 57
            target = _weekly.last_finished_week_end(now)
            db = SessionLocal()
            try:
                closed = get_setting(db, "week_closed") or target.isoformat()
                due = closed < target.isoformat() and time.time() >= pause_until
                fast = last_seconds or due
                if fast:
                    engine.week_hold = True
                if due:
                    late = (now - datetime.combine(target, datetime.max.time())).total_seconds() > 120
                    if late and time.time() - started < float(os.getenv("PT_WEEK_LATE_WAIT", "150")):
                        pass                           # just restarted: give the price feeds time to connect
                    else:
                        results = []
                        async with engine._lock:
                            db.expire_all()
                            d = date.fromisoformat(closed) + timedelta(days=7)
                            while d <= target:
                                results.append(_weekly.close_week(engine, db, d, exact=not late, stamp=datetime.utcnow() if late else None))
                                try:
                                    _remember_shares(db, d.isoformat())
                                except Exception:
                                    log.exception("keeping the masters' shares of the week failed")
                                d += timedelta(days=7)
                            try:                      # the new day starts from the settled books
                                alloc, equity = _book_totals(db)
                                set_setting(db, "daystart", json.dumps({"day": now.date().isoformat(), "alloc": alloc, "equity": equity,
                                                                        "exact": not late, "at": now.strftime("%H:%M")}))
                            except Exception:
                                log.exception("day-start snapshot after the weekly settlement failed")
                        engine.week_hold = False; failures = 0
                        for u in db.query(User).all():
                            engine._emit(u.id, {"type": "refresh"})
                        try:
                            r = results[-1]
                            txt = (f"limefx weekly settlement · week {_weekly.week_label(date.fromisoformat(r['week_end']))}\n"
                                   f"Users' result: {r['result_total']:+,.0f} (our side {-r['result_total']:+,.0f}).\n"
                                   f"{r['carried']} open position(s) carried forward at the week-close price."
                                   + (f"\n{r['unpriced']} position(s) had no price and were left as they were." if r["unpriced"] else "")
                                   + (f"\n{r['short']} user(s) are short of margin after the settlement: warned, reminded again Monday 9:15 am, auto square-off at Monday 12 noon if still short." if r.get("short") else "")
                                   + ("\nThe cut-off ran late (the site was down at Sunday midnight)." if late else ""))
                            asyncio.get_event_loop().run_in_executor(None, _probe._telegram, txt)
                        except Exception:
                            log.exception("weekly settlement report failed")
                elif not last_seconds:
                    engine.week_hold = False
                if not engine.week_hold:
                    # contracts in their last minutes: closing price refreshed every second (an expiring
                    # future is settled at it; a price up to a minute old could be traded against)
                    try:
                        closing = _weekly.closing_positions(engine, db)
                        if closing:
                            closing_fast = True
                            _weekly.remember_marks(engine, db, only=closing)
                    except Exception:
                        log.exception("closing-price pass failed")
                        db.rollback()
                if not engine.week_hold and time.time() - marks_at > 60:
                    _weekly.remember_marks(engine, db); marks_at = time.time()
                    try:
                        _access_tick(db)
                    except Exception:
                        log.exception("trading access tick failed")
            finally:
                db.close()
        except Exception:
            log.exception("weekly settlement failed")
            failures += 1
            if failures >= 3:                       # never leave trading blocked: back off and tell the owner
                engine.week_hold = False; pause_until = time.time() + 900; failures = 0
                try:
                    asyncio.get_event_loop().run_in_executor(None, _probe._telegram, "limefx: the weekly settlement failed 3 times; trading continues, it will be retried in 15 minutes.")
                except Exception:
                    pass
        nap = 0.4 if fast else 1 if closing_fast else 5
        # Be awake when the last three seconds of the week begin. Asleep for five seconds the loop could sleep
        # right through them: then nothing was held, and an order filled between Sunday 23:59:59 and the moment
        # the cut-off ran was settled with the old week but dated in the new one, so the new week's Weekly
        # Settlement counted its result and commission a second time and showed the difference as "other"
        # (found 21 Nov 2026).
        try:
            _n = datetime.utcnow() + ist
            if _n.weekday() == 6 and _n.hour == 23 and _n.minute == 59 and not fast:
                nap = min(nap, max(0.02, 57.02 - _n.second - _n.microsecond / 1e6))    # at once, if they have just begun
        except Exception:
            pass
        await asyncio.sleep(nap)


def _opens_soon(exchange: str, minutes: int = 60) -> bool:
    from .market_calendar import status as _mstatus, ist_now as _inow
    try:
        return bool(_mstatus(exchange, _inow() + timedelta(minutes=minutes))["open"])
    except Exception:
        return True          # when in doubt, keep the alarm


_FEED_MARKETS = {"main": ("NFO", "BFO", "MCX", "CDS"), "forex": ("FOREX",)}     # crypto never shuts


async def feed_watch_loop():
    """Telegram ping when a price feed stays down, a reminder every hour while it is still down, and a
    ping when it is back. A feed the master switched off on purpose is not reported. Short blips
    (under PT_FEED_ALERT_SECS, default 90 s) and the first minutes after a restart are ignored."""
    hold = int(os.getenv("PT_FEED_ALERT_SECS", "90"))
    await asyncio.sleep(int(os.getenv("PT_FEED_ALERT_GRACE", "180")))
    down_since: dict = {}; alerted: dict = {}; up_since: dict = {}
    steady = int(os.getenv("PT_FEED_STEADY_SECS", "600"))     # after an alert, "back" only once it has stayed up this long
    names = {"main": "NSE / BSE / MCX / Currency", "crypto": "Crypto", "forex": "Forex / Global"}
    ist = lambda ts: (datetime.utcfromtimestamp(ts) + timedelta(hours=5, minutes=30)).strftime("%I:%M %p").lstrip("0")
    while True:
        _wd.beat("feedwatch")
        try:
            st = _feed_status()
            feeds = {"main": st}
            if "crypto" in st: feeds["crypto"] = st["crypto"]
            if "forex" in st and st["forex"].get("configured", True): feeds["forex"] = st["forex"]
            now = time.time()
            for k, f in feeds.items():
                up = bool(f.get("connected")); off_on_purpose = bool(f.get("paused"))
                # A feed whose markets are all shut (weekend, holiday, night) has nothing to deliver and nobody
                # can trade there: no alarm, and no call for the daily login, until one of them opens.
                # The hour before an opening counts as open, so the reminder to log in still comes in time.
                shut = k in _FEED_MARKETS and not any(engine.market_open(ex) or _opens_soon(ex) for ex in _FEED_MARKETS[k])
                if up or off_on_purpose or shut:
                    # After an alert the feed has to stay up for a while before "back" is sent: a connection that
                    # comes and goes every few minutes is one outage, not dozens of messages (23 Nov 2026: about 40
                    # DOWN / back messages in one night for the crypto prices).
                    if k in alerted and up and not off_on_purpose and not shut:
                        up_since.setdefault(k, now)
                        if now - up_since[k] < steady:
                            continue
                        mins = max(1, int((up_since[k] - down_since.get(k, now)) // 60))
                        await asyncio.get_event_loop().run_in_executor(None, _probe._telegram, f"✅ limefx: {names[k]} prices are back and steady (down about {mins} min).")
                    down_since.pop(k, None); alerted.pop(k, None); up_since.pop(k, None)
                    continue
                up_since.pop(k, None)
                down_since.setdefault(k, now)
                if now - down_since[k] >= hold and (k not in alerted or now - alerted[k] >= 3600):
                    why = "It needs the daily login from the Master panel." if f.get("needs_login") else ""
                    if k == "crypto" and (f.get("drops") or []):
                        why = f"Last drop: {f['drops'][0]['why'][:140]}."
                    first = k not in alerted
                    alerted[k] = now
                    msg = (f"⚠️ limefx: {names[k]} prices are DOWN since {ist(down_since[k])} IST." if first
                           else f"⚠️ limefx: {names[k]} prices are STILL down (since {ist(down_since[k])} IST).")
                    await asyncio.get_event_loop().run_in_executor(None, _probe._telegram, msg + (f" {why}" if why else "") + " Orders in that market are refused until it is back.")
        except Exception:
            log.exception("feed watch failed")
        await asyncio.sleep(20)


def _overall_now(db, u) -> float:
    """P&L of an account since the very beginning: finished weeks + the running week, open positions included."""
    credited = sum(l.amount for l in db.query(Ledger).filter(Ledger.user_id == u.id, Ledger.kind.in_(["ADMIN_CREDIT", "ADMIN_DEBIT"])))
    return round(engine.funds(db, u)["equity"] - credited + _weekly.settled_total(db, u), 2)


def take_day_snaps(db, day: str, exact: bool = True) -> int:
    """Remember where every account stands at the start of IST day `day` (once per day and account)."""
    from .db import DaySnap
    have = {r.user_id for r in db.query(DaySnap).filter_by(day=day).all()}
    n = 0
    for u in db.query(User).filter_by(is_admin=False).filter(~User.username.startswith(_PROBE)).all():
        if u.id not in have:
            db.add(DaySnap(day=day, user_id=u.id, overall=_overall_now(db, u), exact=exact)); n += 1
    if n:
        db.commit()
    return n


def _cut_overall(db, u, sunday: date):
    """P&L of an account since the very beginning AT the weekly cut-off of the week ending `sunday`. At that
    moment its coins are back to Allocated and every open position stands at the week-close price, so it is
    exactly the sum of its finished weeks up to then. None when this account has no settlement for that week,
    or when that cut-off did not run on time (then the day-start record is used, as before)."""
    rows = db.query(_weekly.WeekSettlement).filter(_weekly.WeekSettlement.user_id == u.id, _weekly.WeekSettlement.week_end <= sunday.isoformat()).all()
    mine = next((r for r in rows if r.week_end == sunday.isoformat()), None)
    if mine is None or not mine.exact or mine.created_at != _weekly.cutoff_utc(sunday):
        return None
    return round(sum(r.result for r in rows), 2)


def _period_pnl(db, u, f: date, t: date, overall_now: float):
    """True result of the IST days f..t for one account (closed trades + the move in open positions −
    commission), from the day-start snapshots. None when a snapshot it needs was never taken.

    A period that starts on a Monday or ends on a Sunday is measured from / to the weekly cut-off itself
    (Sunday 23:59:59), not from the Monday day-start record: that record is written some seconds after
    midnight, and whatever Crypto did in those seconds was counted in the finished week. The Performance tab
    and the Excel file of a finished week then differed from the Weekly Settlement tab, and the days of a
    week did not add up to the week (found 21 Nov 2026)."""
    from .db import DaySnap
    from .engine import ist_now as _now
    today = _now().date()
    if f > today:
        return 0.0
    first = db.query(Ledger).filter_by(user_id=u.id).order_by(Ledger.created_at).first()
    if first is not None and (first.created_at + IST).date() > t:
        # The whole period lies before the account existed: nothing happened in it. Its end used to be read from
        # the day-start record of the account's first day, which is written up to 45 seconds after the account
        # is created, possibly after its first trades: an account made on Monday 30 Nov that traded at once
        # showed -11,427.24 for the week 23-29 Nov, and for "yesterday" (found 3 Dec 2026). Display only.
        return 0.0
    if first is None or (first.created_at + IST).date() >= f:
        # The account did not exist before this period: it started from zero. (Its day-start record for
        # that first day is written some seconds after it was created, possibly after its first trades,
        # so that record must not be used as the starting point.)
        a = 0.0
    else:
        a = _cut_overall(db, u, f - timedelta(days=1)) if f.weekday() == 0 else None
        if a is None:
            s = db.query(DaySnap).filter_by(day=f.isoformat(), user_id=u.id).first()
            if s is None:
                return None
            a = s.overall
    if t >= today:
        b = overall_now
    else:
        b = _cut_overall(db, u, t) if t.weekday() == 6 else None
        if b is None:
            e = db.query(DaySnap).filter_by(day=(t + timedelta(days=1)).isoformat(), user_id=u.id).first()
            if e is None:
                return None
            b = e.overall
    return round(b - a, 2)


async def daystart_loop():
    """At the start of every IST day remember where the book stood, so 'P&L Today' can be the same
    formula as Net P&L (closed trades + open positions + commission) for today only. A snapshot taken
    late (server was down at midnight) is marked not exact and the panel falls back to closed trades."""
    while True:
        _wd.beat("daystart")
        try:
            now = datetime.utcnow() + timedelta(hours=5, minutes=30)
            day = now.date().isoformat()
            db = SessionLocal()
            try:
                try:
                    snap = json.loads(get_setting(db, "daystart") or "{}")
                except Exception:
                    snap = {}
                if snap.get("day") != day:
                    alloc, equity = _book_totals(db)
                    set_setting(db, "daystart", json.dumps({"day": day, "alloc": alloc, "equity": equity,
                                                            "exact": now.hour == 0 and now.minute < 10, "at": now.strftime("%H:%M")}))
                if not getattr(engine, "week_hold", False):          # never in the middle of the weekly cut-off
                    take_day_snaps(db, day, exact=now.hour == 0 and now.minute < 10)
            finally:
                db.close()
        except Exception:
            log.exception("day-start snapshot failed")
        await asyncio.sleep(45)


@app.get("/api/admin/weekly")
def admin_weekly(week_end: Optional[str] = None, master: Optional[int] = None, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    """Weekly settlement table for the owner's users (or one master's). No week_end = the week in progress (provisional)."""
    try:
        return _weekly.report(engine, db, week_end, user_ids=[u.id for u in _book_users(db, master)])
    except (ValueError, OverflowError):
        raise HTTPException(400, "week_end must look like 2026-11-15")


if os.getenv("PT_WEEK_TEST") == "1":          # private test copy only: never set on the live site
    @app.post("/api/admin/weekly/test-close")
    async def weekly_test_close(admin: User = Depends(current_admin), db: Session = Depends(get_db)):
        """Run the cut-off for the week now running, right away (to look at the screens after a cut-off)."""
        async with engine._lock:
            we = _weekly.week_end_of((datetime.utcnow() + IST).date())
            out = _weekly.close_week(engine, db, we)
            _remember_shares(db, we.isoformat())
            now = datetime.utcnow()                    # the real cut-off is stamped Sunday 23:59:59; here that is still ahead
            for l in db.query(Ledger).filter(Ledger.kind.in_(_weekly.WEEK_KINDS), Ledger.created_at > now).all():
                l.created_at = now
            for r in db.query(_weekly.WeekSettlement).filter(_weekly.WeekSettlement.created_at > now).all():
                r.created_at = now
            db.commit()
            _note(f"Weekly cut-off run by hand for the week ending {we} (test copy only)")
            return out


@app.get("/api/weekly")
def my_weekly(week_end: Optional[str] = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The user's own weekly settlement: the running week, or a finished one."""
    try:
        rep = _weekly.report(engine, db, week_end, user_ids=[user.id], include_admin=True)
    except (ValueError, OverflowError):
        raise HTTPException(400, "week_end must look like 2026-11-15")
    rep["weeks"] = [w for (w,) in db.query(_weekly.WeekSettlement.week_end).filter_by(user_id=user.id)
                    .order_by(_weekly.WeekSettlement.week_end.desc()).all()]
    rep["row"] = rep["rows"][0] if rep["rows"] else None
    rep["positions"] = [engine.position_dict(p) for p in db.query(Position).filter_by(user_id=user.id, is_closed=False) if p.qty] if not week_end else []
    return rep


@app.get("/api/admin/daystart")
def admin_daystart(admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    try:
        return json.loads(get_setting(db, "daystart") or "{}")
    except Exception:
        return {}


@app.get("/api/admin/positions")
def admin_positions(master: Optional[int] = None, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    """Every open position of the owner's users (or one master's), marked at the live exit price."""
    return _positions_rows(db, master)


def _positions_rows(db, master: Optional[int] = None) -> list:
    users = {u.id: u for u in _book_users(db, master).all()}
    out = []
    for p in db.query(Position).filter_by(is_closed=False).all():
        u = users.get(p.user_id)
        if not u or not p.qty:
            continue
        d = engine.position_dict(p)
        ins = feed.instruments.get(p.token)
        d.update(user_id=u.id, username=u.username, display_name=u.display_name or u.username,
                 segment=getattr(ins, "segment", ""), name=getattr(ins, "name", ""),
                 opened_at=(p.opened_at.isoformat() + "Z") if p.opened_at else None)
        out.append(d)
    return out


# ---- shadow book (dry run: no order is sent anywhere) -----------------------------------------------
# What would have happened if, for every user fill on NSE / BSE / MCX, the opposite order of the same size
# had been placed with a real broker at the same price. Pure arithmetic on trades already in the books.
SHADOW_EXCHANGES = ("NFO", "BFO", "MCX")
# Real-broker cost schedule (Zerodha's published charges, read 13 Nov 2026). % figures are of traded value
# (premium value for options). Editable only here for now.
SHADOW_RATES = {
    "eq_fut": {"brok_pct": 0.03, "brok_cap": 20.0, "tax_sell_pct": 0.05, "txn_pct": {"NFO": 0.00183, "BFO": 0.0}, "stamp_buy_pct": 0.002},
    "eq_opt": {"brok_flat": 20.0, "tax_sell_pct": 0.15, "txn_pct": {"NFO": 0.03553, "BFO": 0.0325}, "stamp_buy_pct": 0.003},
    "mcx_fut": {"brok_pct": 0.03, "brok_cap": 20.0, "tax_sell_pct": 0.01, "txn_pct": {"MCX": 0.0021}, "stamp_buy_pct": 0.002},
    "mcx_opt": {"brok_flat": 20.0, "tax_sell_pct": 0.05, "txn_pct": {"MCX": 0.0418}, "stamp_buy_pct": 0.003},
    "sebi_per_crore": 10.0, "gst_pct": 18.0,
}


def _shadow_cost(exchange: str, is_option: bool, our_side: str, value: float) -> dict:
    r = SHADOW_RATES[("mcx_" if exchange == "MCX" else "eq_") + ("opt" if is_option else "fut")]
    brok = r["brok_flat"] if "brok_flat" in r else min(r["brok_cap"], value * r["brok_pct"] / 100.0)
    tax = value * r["tax_sell_pct"] / 100.0 if our_side == "SELL" else 0.0
    txn = value * r["txn_pct"].get(exchange, 0.0) / 100.0
    sebi = value * SHADOW_RATES["sebi_per_crore"] / 1e7
    stamp = value * r["stamp_buy_pct"] / 100.0 if our_side == "BUY" else 0.0
    gst = (brok + txn + sebi) * SHADOW_RATES["gst_pct"] / 100.0
    return {"brokerage": brok, "tax": tax, "txn": txn, "sebi": sebi, "stamp": stamp, "gst": gst,
            "total": brok + tax + txn + sebi + stamp + gst}


def _shadow_real_margin(book: dict) -> dict:
    """The exchange margin a real account would need to hold the open mirror positions, from the broker's own
    margin calculator (SPAN + exposure, with the benefit of positions that hedge each other). It only asks
    the calculator a question: no order is placed and the broker account's own positions are not touched."""
    kite = getattr(feed, "kite", None)
    if kite is None or not getattr(feed, "access_token", None):
        return {"error": "The broker connection is not logged in today, so the real margin cannot be fetched"}
    basket = []
    for (uid, token), pos in book.items():
        if not pos["qty"]:
            continue
        ins = feed.instruments.get(token)
        if not ins:
            continue
        lots_or_units = abs(pos["qty"]) // max(ins.lot_size, 1) if pos["exchange"] == "MCX" else abs(pos["qty"])   # the broker counts MCX in lots
        basket.append({"exchange": pos["exchange"], "tradingsymbol": pos["symbol"], "transaction_type": "BUY" if pos["qty"] > 0 else "SELL",
                       "variety": "regular", "product": "NRML", "order_type": "MARKET", "quantity": int(lots_or_units), "price": 0, "trigger_price": 0})
    if not basket:
        return {"total": 0.0, "span": 0.0, "exposure": 0.0, "premium": 0.0, "before_hedge": 0.0, "orders": []}
    try:
        r = kite.basket_order_margins(basket, consider_positions=False)
        fin, ini = r.get("final") or {}, r.get("initial") or {}
        return {"total": round(fin.get("total") or 0.0, 2), "span": round(fin.get("span") or 0.0, 2), "exposure": round(fin.get("exposure") or 0.0, 2),
                "premium": round(fin.get("option_premium") or 0.0, 2), "before_hedge": round(ini.get("total") or 0.0, 2),
                "orders": [{"symbol": o.get("tradingsymbol"), "total": round(o.get("total") or 0.0, 2)} for o in (r.get("orders") or [])]}
    except Exception as e:
        log.warning("shadow real margin failed: %s", e)
        return {"error": f"The broker's margin calculator did not answer ({type(e).__name__}: {str(e)[:120]})"}


@app.get("/api/admin/shadow")
def admin_shadow(from_: Optional[str] = Query(None, alias="from"), to: Optional[str] = None,
                 admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    import re
    from .db import ShadowFill
    users = {u.id: u for u in db.query(User).filter_by(is_admin=False).filter(~User.username.startswith(_PROBE)).all()}
    try:
        d0 = datetime.strptime(from_, "%Y-%m-%d") - IST if from_ else None
        d1 = datetime.strptime(to, "%Y-%m-%d") + timedelta(days=1) - IST if to else None
    except ValueError:
        raise HTTPException(400, "Dates must look like 2026-11-13")
    live = d1 is None or d1 > datetime.utcnow()                 # running P&L only makes sense for a period that reaches now
    trades = db.query(Trade).filter(Trade.exchange.in_(SHADOW_EXCHANGES), Trade.user_id.in_(list(users) or [0])) \
               .order_by(Trade.created_at, Trade.id).all()
    ids = [t.id for t in trades]
    sf = {x.trade_id: x for x in db.query(ShadowFill).filter(ShadowFill.trade_id.in_(ids or [0])).all()}
    reasons = {o.id: (o.reason or "") for o in db.query(Order).filter(Order.id.in_([t.order_id for t in trades if t.order_id] or [0])).all()}
    keys = ("brokerage", "tax", "txn", "sebi", "stamp", "gst", "total")
    costs = dict.fromkeys(keys, 0.0)
    per, book, orders, basis_n = {}, {}, [], {}
    def row(uid):
        u = users[uid]
        return per.setdefault(uid, {"user": u.display_name or u.username, "username": u.username, "orders": 0, "turnover": 0.0,
                                    "realised": 0.0, "unrealised": 0.0, "costs": 0.0, "slippage": 0.0})
    for t in trades:
        ins = feed.instruments.get(t.token)
        vf = engine.vf(ins) if ins else 1.0
        is_opt = (ins.instrument_type in ("CE", "PE")) if ins else t.symbol.endswith(("CE", "PE"))
        ours = "SELL" if t.side == "BUY" else "BUY"
        # --- the price OUR order would have got
        x = sf.get(t.id)
        if t.order_id is None:
            px, basis = t.price, "settlement"                      # expiry / system settlement: both sides get the same price
        elif x:
            px, basis = x.price, ("live book" if x.basis == "book" else "live quote")
        else:
            m = re.search(r"bid ([0-9.]+) / ask ([0-9.]+)", reasons.get(t.order_id, ""))
            if m and float(m.group(1)) > 0 and float(m.group(2)) > 0:
                bid, ask = float(m.group(1)), float(m.group(2))    # the book printed on the user's order when it filled
                px = bid - max(0.0, t.price - ask) if ours == "SELL" else ask + max(0.0, bid - t.price)
                basis = "order record"
            else:
                px, basis = t.price, "same price"                  # nothing known about the book: no slippage assumed
        px = max(px, 0.0)
        slip = ((t.price - px) if ours == "SELL" else (px - t.price)) * t.qty * vf
        value = px * t.qty * vf
        # --- position accounting on our side (average cost)
        pos = book.setdefault((t.user_id, t.token), {"qty": 0, "avg": 0.0, "symbol": t.symbol, "exchange": t.exchange, "vf": vf})
        signed = t.qty if ours == "BUY" else -t.qty
        realised, was_long = 0.0, pos["qty"] > 0
        if pos["qty"] == 0 or (pos["qty"] > 0) == (signed > 0):
            pos["avg"] = (pos["avg"] * abs(pos["qty"]) + px * t.qty) / (abs(pos["qty"]) + t.qty); pos["qty"] += signed
        else:
            closing = min(abs(pos["qty"]), t.qty)
            realised = (px - pos["avg"]) * closing * (1 if pos["qty"] > 0 else -1) * vf
            pos["qty"] += signed
            if (pos["qty"] > 0) == (signed > 0) and pos["qty"] != 0:
                pos["avg"] = px                                    # flipped through zero
        # --- real-broker costs on our order
        if t.order_id is None:
            c = dict.fromkeys(keys, 0.0)
            if is_opt and t.exchange != "MCX" and was_long and px > 0:
                c["tax"] = c["total"] = value * 0.15 / 100.0       # STT on a bought option that expires in the money
        else:
            c = _shadow_cost(t.exchange, is_opt, ours, value)
        if (d0 is None or t.created_at >= d0) and (d1 is None or t.created_at < d1):
            for k in keys: costs[k] += c[k]
            r = row(t.user_id)
            r["orders"] += 1; r["turnover"] += value; r["realised"] += realised; r["costs"] += c["total"]; r["slippage"] += slip
            basis_n[basis] = basis_n.get(basis, 0) + 1
            orders.append({"at": t.created_at.isoformat() + "Z", "user": r["user"], "symbol": t.symbol, "exchange": t.exchange,
                           "user_side": t.side if t.order_id else "EXPIRY", "our_side": ours if t.order_id else "EXPIRY", "qty": t.qty,
                           "user_price": t.price, "price": round(px, 4), "slippage": round(slip, 2) + 0.0, "basis": basis,
                           "value": round(value, 2), "realised": round(realised, 2) + 0.0, "cost": round(c["total"], 2)})
    positions = []; margin = 0.0
    if live:
        held = {(p.user_id, p.token): p for p in db.query(Position).filter_by(is_closed=False).all() if p.qty}
        for (uid, token), pos in book.items():
            if not pos["qty"]:
                continue
            # One closing price: while the contract's market is shut (or the feed has nothing after a restart)
            # the mirrored position is valued at the same closing price as the user's own position.
            up = held.get((uid, token))
            if up is not None and up.last_mark is not None and (engine.at_close_price(up) or engine.awaiting_first_price(up)):
                mk = up.last_mark              # also in the first moments of a session, until its first price (25 Nov 2026)
            else:
                mk = engine.mark_price(token, pos["qty"])
                if mk is None: mk = feed.ltp(token)
                if mk is None and up is not None: mk = up.last_mark
            u = (mk - pos["avg"]) * pos["qty"] * pos["vf"] if mk is not None else 0.0
            r = row(uid); r["unrealised"] += u
            ins = feed.instruments.get(token)
            # contract list not loaded (after a restart, until the day's price-feed login): the lot size the position itself keeps;
            # the mirrored positions used to show "0 lots" all night and all weekend (found 21 Nov 2026)
            lot = ins.lot_size if ins else (up.lot_size if up is not None else 0)
            positions.append({"user": r["user"], "symbol": pos["symbol"], "exchange": pos["exchange"], "our_side": "BUY" if pos["qty"] > 0 else "SELL",
                              "lots": abs(pos["qty"]) // lot if lot else 0, "qty": abs(pos["qty"]), "avg_price": round(pos["avg"], 4),
                              "ltp": mk, "unrealised": round(u, 2)})
        margin = sum((p.margin_blocked or 0.0) for p in db.query(Position).filter_by(is_closed=False).filter(Position.exchange.in_(SHADOW_EXCHANGES)).all()
                     if p.user_id in users and p.qty)
    margin_real = _shadow_real_margin(book) if live else None
    from . import margin_watch as _mw
    _stamp = lambda t: ((datetime.strptime(t, "%Y-%m-%dT%H:%M:%S") + IST).strftime("%d %b, %I:%M %p") if t else "")
    _pk = _mw.peaks(db, from_, to)
    def _peak(uid, now_=0.0):
        o = _pk.get(uid)
        k = ({"rule": 0.0, "rule_at": "", "rule_rebuilt": False, "real": None, "real_at": "", "missed": 0} if not o else
             {"rule": round(o["rule"] or 0.0, 2), "rule_at": _stamp(o["rule_at"]), "rule_rebuilt": o["rule_rebuilt"],
              "real": o["real"], "real_at": _stamp(o["real_at"]), "missed": o["missed"]})
        if live and now_ and now_ > k["rule"] + 0.005:
            # The recorder looks every 20 seconds. Until its next look the margin blocked right now can be above
            # the highest it has written down: right after a user added three NIFTY lots the Shadow Book showed
            # Margin Now 1,461,628 beside Peak Margin 801,099 (found 25 Nov 2026). The peak shown is never below
            # the margin of this moment. Display only: nothing is stored here.
            k.update(rule=round(now_, 2), rule_at=_stamp(datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%S")), rule_rebuilt=False, rule_live=True)
        return k
    _now_by = {}
    for p in db.query(Position).filter_by(is_closed=False).filter(Position.exchange.in_(SHADOW_EXCHANGES)).all():
        if p.qty and p.user_id in users:
            _now_by[p.user_id] = _now_by.get(p.user_id, 0.0) + (p.margin_blocked or 0.0)
    for uid in set(_pk) | set(_now_by):
        if uid and uid in users:
            r = row(uid); r["margin_now"] = round(_now_by.get(uid, 0.0), 2); r["margin_peak"] = _peak(uid, _now_by.get(uid, 0.0))
    realised = sum(r["realised"] for r in per.values()); unreal = sum(r["unrealised"] for r in per.values())
    for r in per.values():
        r["net"] = round(r["realised"] + r["unrealised"] - r["costs"], 2)
        for k in ("turnover", "realised", "unrealised", "costs", "slippage"): r[k] = round(r[k], 2)
    return {"live": live, "exchanges": ["NSE", "BSE", "MCX"],
            "summary": {"orders": sum(r["orders"] for r in per.values()), "turnover": round(sum(r["turnover"] for r in per.values()), 2),
                        "realised": round(realised, 2), "unrealised": round(unreal, 2), "gross": round(realised + unreal, 2),
                        "slippage": round(sum(r["slippage"] for r in per.values()), 2), "basis": basis_n,
                        "costs": {k: round(v, 2) for k, v in costs.items()}, "net": round(realised + unreal - costs["total"], 2),
                        "open_positions": len(positions), "margin_estimate": round(margin, 2), "margin_real": margin_real,
                        "margin_peak": _peak(0, margin)},
            "users": sorted(per.values(), key=lambda r: r["net"]), "positions": sorted(positions, key=lambda x: x["unrealised"]),
            "orders": orders[::-1][:300], "rates": SHADOW_RATES}


# ---- scheduled maintenance notice --------------------------------------------------------------------
class MaintIn(BaseModel):
    at: str                 # "HH:MM" today (IST)
    minutes: int = 10
    message: str = ""


def _maintenance(db) -> Optional[dict]:
    at = get_setting(db, "maint_at", "")
    if not at:
        return None
    try:
        start = datetime.fromisoformat(at)
    except ValueError:
        return None
    mins = int(get_setting(db, "maint_mins", "10") or 10)
    now = datetime.utcnow() + timedelta(hours=5.5)
    if now > start + timedelta(minutes=mins + 30):
        return None                      # long over
    return {"at": at, "at_ms": int((start - timedelta(hours=5.5) - datetime(1970, 1, 1)).total_seconds() * 1000),
            "minutes": mins, "message": get_setting(db, "maint_msg", "") or ""}


def _notice(db) -> Optional[dict]:
    """A message from the master that every user sees once, as a pop-up."""
    text = (get_setting(db, "notice_text", "") or "").strip()
    if not text:
        return None
    return {"id": get_setting(db, "notice_id", "") or "", "title": get_setting(db, "notice_title", "") or "Notice", "text": text}


class NoticeIn(BaseModel):
    title: str = ""
    text: str


@app.get("/api/public/maintenance")
def public_maintenance(db: Session = Depends(get_db)):
    return {"maintenance": _maintenance(db), "notice": _notice(db)}


@app.get("/api/admin/notice")
def admin_get_notice(admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    return {"notice": _notice(db)}


@app.post("/api/admin/notice")
def admin_set_notice(body: NoticeIn, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    text = body.text.strip()[:800]
    if not text:
        raise HTTPException(400, "Write the notice first")
    set_setting(db, "notice_text", text); set_setting(db, "notice_title", (body.title.strip() or "Notice")[:60])
    set_setting(db, "notice_id", (datetime.utcnow() + timedelta(hours=5.5)).strftime("%Y%m%d%H%M%S")); db.commit()
    _note(f"Notice for every user: {(body.title.strip() or 'Notice')[:60]}: {text[:200]}")
    return {"notice": _notice(db)}


@app.delete("/api/admin/notice")
def admin_clear_notice(admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    set_setting(db, "notice_text", ""); db.commit()
    _note("Notice for every user removed")
    return {"notice": None}


@app.post("/api/admin/maintenance")
def admin_set_maintenance(body: MaintIn, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    try:
        hh, mm = [int(x) for x in body.at.strip().split(":")[:2]]
    except ValueError:
        raise HTTPException(400, "Time must look like 15:45")
    now = datetime.utcnow() + timedelta(hours=5.5)
    start = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
    if start < now - timedelta(minutes=5):
        start += timedelta(days=1)       # a time already past means tomorrow
    set_setting(db, "maint_at", start.isoformat()); set_setting(db, "maint_mins", str(max(1, min(body.minutes, 240))))
    set_setting(db, "maint_msg", body.message.strip()[:200]); db.commit()
    _note(f"Maintenance notice set: {start:%d %b %Y %H:%M} IST for {max(1, min(body.minutes, 240))} minutes" + (f"; message: {body.message.strip()[:200]}" if body.message.strip() else ""))
    return {"maintenance": _maintenance(db)}


@app.delete("/api/admin/maintenance")
def admin_clear_maintenance(admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    set_setting(db, "maint_at", ""); db.commit()
    _note("Maintenance notice removed")
    return {"ok": True}


# ---- technical health: background jobs, disk, errors, backup ------------------------------------------
DOMAIN_EXPIRY = "2027-11-09"          # limefx.in at GoDaddy (registry record read 16 Nov 2026). Update after each renewal.


def _domain_expiry() -> date:
    """The day the domain name runs out: the hosting setting PT_DOMAIN_EXPIRY when it holds a date, otherwise
    the date above. A setting that is not a date (a typing slip, "next year") used to break the whole Site
    health card and the daily check's health section, and wrote an error a minute (found 25 Nov 2026)."""
    try:
        return date.fromisoformat(os.getenv("PT_DOMAIN_EXPIRY", "").strip() or DOMAIN_EXPIRY)
    except ValueError:
        return date.fromisoformat(DOMAIN_EXPIRY)


def set_setting_safe(key: str, value: str):
    db = SessionLocal()
    try:
        set_setting(db, key, value); db.commit()
    except Exception:
        log.exception("could not store %s", key)
    finally:
        db.close()


def get_setting_safe(key: str) -> str:
    db = SessionLocal()
    try:
        return get_setting(db, key) or ""
    except Exception:
        return ""
    finally:
        db.close()


def _health() -> dict:
    """Everything the watchdog knows, in plain words for the Master's Settings page and the daily check."""
    db = SessionLocal()
    try:
        try:
            bk = json.loads(get_setting(db, "backup_check") or "{}")
        except Exception:
            bk = {}
        db.execute(text("select 1"))
        db_ok = True
    except Exception:
        bk, db_ok = {}, False
    finally:
        db.close()
    d = config.DATA_DIR / "backups"
    files = sorted(d.glob("limefx-*.db")) if d.exists() else []
    f = _db_file()
    off = {}
    try:
        off = _tg_state() if _tg_ready() else {}
    except Exception:
        off = {}
    stopped = _wd.stopped_jobs()
    now = time.time()
    return {
        "ok": db_ok and not stopped,
        "database": db_ok, "uptime": _wd.uptime(), "started": (datetime.utcfromtimestamp(_wd.STARTED) + IST).strftime("%d %b, %I:%M %p"),
        "jobs": [{"name": label, "running": n not in {x[0] for x in stopped},
                  "last": (int(now - _wd._beats[n]) if n in _wd._beats else None)} for n, (label, _) in _wd.JOBS.items()],
        "stopped": [label for _, label, _ in stopped],
        "disk": _wd.disk(config.DATA_DIR), "db_mb": round(f.stat().st_size / 1e6, 1) if f and f.exists() else None,
        "errors_hour": len(_wd.errors_since(3600)), "errors_day": len(_wd.errors_since(86400)),
        "last_error": (lambda e: {"at": (datetime.utcfromtimestamp(e[0]) + IST).strftime("%d %b, %I:%M %p"), "where": e[1], "what": e[2]} if e else None)(_wd._errors[-1] if _wd._errors else None),
        # the same errors with identical ones folded into one line (how many, first and last time)
        "error_groups": [{"where": g["where"], "what": g["what"], "count": g["count"],
                          "first": (datetime.utcfromtimestamp(g["first"]) + IST).strftime("%d %b, %I:%M %p"),
                          "last": (datetime.utcfromtimestamp(g["last"]) + IST).strftime("%d %b, %I:%M %p")}
                         for g in _wd.error_groups(86400)],
        # every error of the last 24 hours, newest first (saved beside the database: a restart keeps them)
        "errors": [{"at": (datetime.utcfromtimestamp(e[0]) + IST).strftime("%d %b, %I:%M %p"), "where": e[1], "what": e[2]}
                   for e in reversed(_wd.errors_since(86400))],
        # true only if the in-memory store itself is full (more than 20,000 errors since the restart): older ones were dropped
        "errors_full": len(_wd._errors) >= _wd.ERRORS_MAX,
        "backup": {"latest": files[-1].name if files else None, "kept": len(files), "check": bk,
                   "offsite_on": _tg_ready(), "offsite_last": off.get("sent"), "offsite_opens": off.get("opens"), "offsite_error": off.get("error") or ""},
        "telegram": bool(os.getenv("PT_TG_BOT_TOKEN", "").strip() and os.getenv("PT_TG_CHAT_ID", "").strip()),
        "domain": {"expires": _domain_expiry().isoformat(),
                   "days_left": (_domain_expiry() - (datetime.utcnow() + IST).date()).days},
    }


@app.get("/healthz")
def healthz():
    """For an outside "is the site up" monitor and for the hosting's own check before it switches to a new
    version: 200 only when the database answers. No login, no private data."""
    db = SessionLocal()
    try:
        db.execute(text("select 1"))
    except Exception:
        raise HTTPException(503, "database not answering")
    finally:
        db.close()
    stopped = _wd.stopped_jobs()
    if any(n in ("prices", "squareoff") for n, _, _ in stopped):
        raise HTTPException(503, "a core background job has stopped")
    return {"ok": True}


@app.get("/api/admin/health")
def admin_health(admin: User = Depends(current_admin)):
    return _health()


def _margin_watch_pass(first: bool):
    from . import margin_watch as _mw
    db = SessionLocal()
    try:
        uids = {u.id for u in db.query(User).filter_by(is_admin=False).filter(~User.username.startswith(_PROBE)).all()}
        if get_setting(db, "margin_rebuilt_v1", "") != "1":
            # the replay needs the contract list (lot sizes, margin rule); after a night or weekend restart the
            # exchange list is only there once the day's price-feed login is done, so try again until it is
            r = _mw.rebuild(db, engine, uids, SHADOW_EXCHANGES)
            if not r["skipped"] or any(i.exchange in SHADOW_EXCHANGES for i in list(feed.instruments.values())[:200000]):
                set_setting(db, "margin_rebuilt_v1", "1")
                log.info("peak margin rebuilt from trades: %s", r)
        _mw.sample(db, feed, uids, SHADOW_EXCHANGES)
    finally:
        db.close()


async def margin_watch_loop():
    """Peak margin for the Shadow Book: looks every 20 seconds (see margin_watch). Display only; a failure
    here never touches an order. The work is done off the event loop: the broker's calculator can be slow."""
    await asyncio.sleep(45)
    first = True
    while True:
        _wd.beat("marginwatch")
        try:
            await asyncio.get_event_loop().run_in_executor(None, _margin_watch_pass, first)
            first = False
        except Exception as e:
            log.warning("margin watch pass failed: %s", str(e)[:200])
        await asyncio.sleep(20)


async def watchdog_loop():
    """Tells the owner on Telegram when something technical is wrong: a background job has stopped, the
    disk is nearly full, or the server is logging errors. One message per problem, a reminder while it
    lasts, and a message when it is over."""
    tell = lambda msg: asyncio.get_event_loop().run_in_executor(None, _probe._telegram, msg)
    known_stopped: set = set()
    await asyncio.sleep(300)
    while True:
        try:
            stopped = {label for _, label, _ in _wd.stopped_jobs()}
            for label in stopped:
                if _wd.due("job:" + label, 1800):
                    log.error("background job stopped: %s", label)
                    await tell(f"⚠️ limefx: a background job has STOPPED: {label}. The site is still open, but this part is not running. Tell Claude; a restart of the site usually brings it back.")
            for label in known_stopped - stopped:
                _wd.clear("job:" + label)
                await tell(f"✅ limefx: {label} is running again.")
            known_stopped = stopped
            dk = _wd.disk(config.DATA_DIR)
            if dk and (dk["free_pct"] < 10 or dk["free_mb"] < 200):
                if _wd.due("disk", 6 * 3600):
                    await tell(f"⚠️ limefx: the server's disk is nearly full ({dk['free_mb']} MB free, {dk['free_pct']}%). Backups and the books need space; tell Claude.")
            else:
                _wd.clear("disk")
            # the domain name: if it lapses the site disappears. Reminders 30, 14, 7, 3, 2, 1 and 0 days before.
            try:
                exp = _domain_expiry()
                nowi = datetime.utcnow() + IST; left = (exp - nowi.date()).days
                if left in (30, 14, 7, 3, 2, 1, 0) and nowi.hour >= 10 and get_setting_safe("domain_reminded") != f"{exp}:{left}" \
                        and _wd.due(f"domain:{exp}:{left}", 600):
                    # The reminder counts as given only once the message service has taken it. It used to be marked
                    # as given first: when the service could not be reached in that one minute (or refused), that
                    # day's reminder was never sent, and the next came only at the next step, up to 16 days later
                    # (found 4 Dec 2026). Tried again every ten minutes for the rest of the day until it is taken.
                    err = await tell(f"⏰ limefx: the domain name limefx.in runs out on {exp.strftime('%d %b %Y')} ({left} day{'s' if left != 1 else ''} left). "
                                     "It is registered at GoDaddy. Log in there and renew it, or make sure auto-renew is on. If it lapses, the site cannot be reached.")
                    if not err:
                        set_setting_safe("domain_reminded", f"{exp}:{left}")
            except Exception:
                log.exception("domain reminder failed")
            # Zerodha refusing a login has its own plain message (or none, when it is yesterday's login running
            # out at about 7 am), so those lines do not count towards the "server logged N errors" alarm
            errs = [e for e in _wd.errors_since(600) if not (e[1].startswith("kiteconnect") and ("403" in e[2] or "error parsing request" in e[2]))]
            if len(errs) >= 5 and _wd.due("errors", 3600):
                last = errs[-1]
                await tell(f"⚠️ limefx: the server logged {len(errs)} errors in the last 10 minutes (latest: {last[2][:160]}). The site may still be working; send this to Claude.")
        except Exception:
            log.exception("watchdog failed")
        await asyncio.sleep(60)


# ---- backups & audit trail ---------------------------------------------------------------------------
def _db_file() -> Optional[Path]:
    return Path(config.DB_URL.replace("sqlite:///", "", 1)) if config.DB_URL.startswith("sqlite:///") else None


def _backup_to(dest: Path):
    """Consistent copy of the live database (SQLite online backup — safe while trading continues)."""
    import sqlite3
    src = sqlite3.connect(str(_db_file()), timeout=30)
    try:
        dst = sqlite3.connect(str(dest))
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()


def _backup_side_files(d: Path) -> list:
    """SQLite's side files beside a daily backup (limefx-<day>.db-shm, and an empty limefx-<day>.db-wal). The backup
    itself is the .db file alone; a -wal that is not empty is left where it is (it should never exist)."""
    out = []
    try:
        for x in d.glob("limefx-*.db-*"):
            if x.name.endswith(".db-shm") or (x.name.endswith(".db-wal") and x.stat().st_size == 0):
                out.append(x)
    except OSError:
        pass
    return out


async def backup_loop():
    """One snapshot per day kept beside the database for 14 days — protects against a bad deploy or a
    corrupted file. (Off-server copies: use the Download backup button on the master panel.)"""
    while True:
        _wd.beat("backup")
        try:
            f = _db_file()
            if f and f.exists():
                d = config.DATA_DIR / "backups"; d.mkdir(exist_ok=True)
                today = d / f"limefx-{datetime.utcnow() + timedelta(hours=5.5):%Y-%m-%d}.db"
                if not today.exists():
                    await asyncio.get_event_loop().run_in_executor(None, _backup_to, today)
                    log.info("daily backup written: %s", today.name)
                    # a backup nobody has opened is only a hope: open it and make sure it is complete
                    chk = await asyncio.get_event_loop().run_in_executor(None, _wd.check_backup, today, f)
                    set_setting_safe("backup_check", json.dumps({**chk, "at": (datetime.utcnow() + IST).strftime("%d %b %Y, %H:%M")}))
                    if not chk["ok"]:
                        log.error("daily backup did not pass its check: %s", chk["why"])
                        await asyncio.get_event_loop().run_in_executor(None, _probe._telegram,
                            f"⚠️ limefx: today's backup ({today.name}) did not pass its check: {chk['why']}. The books themselves are not affected; tell Claude.")
                        today.rename(today.with_suffix(".bad"))          # so the next round makes a fresh one
                elif (json.loads(get_setting_safe("backup_check") or "{}").get("file") != today.name):
                    # today's backup was written before this check existed, or by an earlier start: open it once
                    chk = await asyncio.get_event_loop().run_in_executor(None, _wd.check_backup, today, f)
                    set_setting_safe("backup_check", json.dumps({**chk, "at": (datetime.utcnow() + IST).strftime("%d %b %Y, %H:%M")}))
                    if not chk["ok"]:
                        log.error("daily backup did not pass its check: %s", chk["why"])
                        await asyncio.get_event_loop().run_in_executor(None, _probe._telegram,
                            f"⚠️ limefx: today's backup ({today.name}) did not pass its check: {chk['why']}. The books themselves are not affected; tell Claude.")
                        # as above: set the damaged file aside so that the next round writes a fresh one. Before 21 Nov 2026
                        # a file left half-written by a restart stayed as the day's backup, and was sent off-server as it was.
                        today.rename(today.with_suffix(".bad"))
                for old in sorted(d.glob("limefx-*.db"))[:-14]:
                    old.unlink(missing_ok=True)
                for side in _backup_side_files(d):
                    # left beside each day's backup by its check until 4 Dec 2026 and never pruned: they hold nothing
                    try:
                        side.unlink(missing_ok=True)
                    except OSError:
                        pass          # a file that cannot be removed never holds up the off-server copy below
                if _tg_ready() and today.exists() and _tg_state().get("sent") != today.name:
                    await asyncio.get_event_loop().run_in_executor(None, _tg_send, today)
        except Exception:
            log.exception("daily backup failed")
        await asyncio.sleep(3600)


# ---- off-server copy: the daily snapshot, encrypted, sent to a private Telegram chat --------------------
# Railway variables: PT_TG_BOT_TOKEN, PT_TG_CHAT_ID, PT_BACKUP_PASSWORD (all three required; never logged).
def _tg_cfg():
    return (os.getenv("PT_TG_BOT_TOKEN", "").strip(), os.getenv("PT_TG_CHAT_ID", "").strip(), os.getenv("PT_BACKUP_PASSWORD", ""))


def _tg_ready() -> bool:
    return all(_tg_cfg())


def _tg_state_file() -> Path:
    return config.DATA_DIR / "backups" / "offsite.json"


def _tg_state() -> dict:
    try:
        return json.loads(_tg_state_file().read_text())
    except Exception:
        return {}


def _encrypt_backup(raw: bytes, password: str) -> bytes:
    """gzip, then AES-256-GCM with a key derived from the password (scrypt). Layout: LFXB1 | salt16 | nonce12 | data."""
    import gzip
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    salt, nonce = os.urandom(16), os.urandom(12)
    key = Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(password.encode())
    return b"LFXB1" + salt + nonce + AESGCM(key).encrypt(nonce, gzip.compress(raw), b"LFXB1")


def _decrypt_backup(blob: bytes, password: str) -> bytes:
    """The reverse of _encrypt_backup (the same steps as tools/decrypt_backup.py)."""
    import gzip
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    if blob[:5] != b"LFXB1":
        raise ValueError("not a limefx backup")
    salt, nonce, data = blob[5:21], blob[21:33], blob[33:]
    key = Scrypt(salt=salt, length=32, n=2 ** 15, r=8, p=1).derive(password.encode())
    return gzip.decompress(AESGCM(key).decrypt(nonce, data, b"LFXB1"))


def _tg_send(snapshot: Path, daily: bool = True) -> dict:
    """Send one encrypted snapshot. Records the outcome; never raises and never logs the token."""
    import httpx
    token, chat, password = _tg_cfg()
    st = _tg_state()
    now = f"{datetime.utcnow() + timedelta(hours=5.5):%Y-%m-%d %H:%M}"
    try:
        raw = snapshot.read_bytes()
        blob = _encrypt_backup(raw, password)
        # prove the copy that is about to leave the server can be opened again with the password
        st["opens"] = bool(_decrypt_backup(blob, password) == raw)
        if not st["opens"]:
            raise ValueError("encrypted copy does not open")
        name = snapshot.name.replace(".db", ".db.enc")
        r = httpx.post(f"{os.getenv('PT_TG_API', 'https://api.telegram.org')}/bot{token}/sendDocument", timeout=60,
                       data={"chat_id": chat, "caption": f"limefx backup {snapshot.stem.replace('limefx-', '')} (encrypted)"},
                       files={"document": (name, blob, "application/octet-stream")})
        if r.status_code == 200 and r.json().get("ok"):
            st.update(sent_at=now, error="", ok_at=now)
            if daily:
                st["sent"] = snapshot.name
            log.info("off-server backup sent: %s (%d KB)", name, len(blob) // 1024)
        else:
            try:
                desc = str(r.json().get("description", ""))[:160]
            except Exception:
                desc = ""
            st.update(error=f"{now}: Telegram refused it ({r.status_code}) {desc}")
            log.warning("off-server backup refused: %s %s", r.status_code, desc)
    except Exception as e:   # the exception text can contain the request URL (and so the token): keep only its type
        st.update(error=f"{now}: could not send ({type(e).__name__})")
        log.warning("off-server backup failed: %s", type(e).__name__)
    try:
        _tg_state_file().parent.mkdir(exist_ok=True)
        _tg_state_file().write_text(json.dumps(st))
    except Exception:
        pass
    return st


@app.get("/api/admin/probe")
def admin_probe(admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    """Last daily safety check (the site attacking itself) and the recent history."""
    try:
        last = json.loads(get_setting(db, "probe_last") or "null")
    except Exception:
        last = None
    try:
        hist = json.loads(get_setting(db, "probe_hist") or "[]")
    except Exception:
        hist = []
    return {"last": last, "history": hist, "runs_at": _probe.RUN_AT, "telegram": _tg_ready()}


@app.get("/api/admin/self-attack")
async def admin_self_attack(day: str = "", admin: User = Depends(current_admin)):
    """Owner only, read-only. The live self-attack (app/selfattack.py): through market hours the site plays the
    front-runner against itself on the real prices, without an account or an order, and counts how he would have
    done. ?day=YYYY-MM-DD: an earlier day."""
    if day:
        import re as _re
        if not _re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            raise HTTPException(400, "day: YYYY-MM-DD")
        return await asyncio.get_event_loop().run_in_executor(None, _selfattack.saved, day)
    return _selfattack.report()


@app.get("/api/admin/markouts")
async def admin_markouts(hours: float = 24.0, admin: User = Depends(current_admin)):
    """Owner's view (5 Dec 2026): per user, where the price stood 5 / 30 / 60 seconds after his fills. Somebody who
    trades on prices that are behind is ahead straight after nearly every fill. Read-only."""
    hours = max(1.0, min(hours, 24.0 * 14))
    return await asyncio.get_event_loop().run_in_executor(None, lambda: _markout.report(hours))


@app.get("/api/admin/feed-lag")
def admin_feed_lag(admin: User = Depends(current_admin)):
    """Owner's view of how late the streamed NSE / BSE / MCX / Currency prices are (4 Dec 2026). Read-only."""
    rep = getattr(feed, "lag_report", None)
    return rep() if rep else {"supported": False}


@app.get("/api/admin/expiry-average")
async def admin_expiry_average(name: str, day: str = "", admin: User = Depends(current_admin)):
    """Owner's check of the settlement price rule of 7 Dec 2026: the 3:00-3:30 pm average of an underlying
    (NIFTY, SENSEX, a stock) on a day, as the feed gives it, next to its price now. Read-only."""
    from datetime import date as _date
    from .engine import ist_now
    try:
        d = _date.fromisoformat(day) if day else ist_now().date()
    except ValueError:
        raise HTTPException(400, "Day must look like 2026-12-08")
    ut = feed.index_token_for(name.strip().upper())
    ui = feed.instruments.get(ut) if ut else None
    if ui is None or ui.segment != "INDICES":
        raise HTTPException(404, "No index or stock of that name")
    try:
        v = await asyncio.get_event_loop().run_in_executor(None, feed.expiry_average, ut, d)
    except Exception as e:
        log.exception("expiry average")
        return {"name": ui.name, "day": d.isoformat(), "average": None, "error": type(e).__name__, "price_now": feed.ltp(ut)}
    return {"name": ui.name, "day": d.isoformat(), "average": round(v, 2) if v else None, "price_now": feed.ltp(ut),
            "supported": bool(getattr(feed, "has_expiry_average", False))}


@app.get("/api/admin/watch")
async def admin_watch(hours: float = 24.0, admin: User = Depends(current_admin)):
    """The trading watch (app/watch.py) on demand: every real account's last `hours` of trades, flags first."""
    hours = max(1.0, min(hours, 24.0 * 14))
    return await asyncio.get_event_loop().run_in_executor(None, lambda: _watch.review(feed, hours=hours))


@app.post("/api/admin/test/stale")
def admin_test_stale(token: int, no_quote: bool = False, late: float = -1, stop: bool = True, stamps: int = -1, unhealthy: int = -1,
                     resume: int = 0, admin: User = Depends(current_admin)):
    """Simulated prices only (the private test copy): stop one contract's stream, as a thin contract's quote
    falls behind on the live feed, to test the order guard. Refused on the live site."""
    if not isinstance(feed, MockFeed):
        raise HTTPException(404, "Not Found")
    if resume:
        feed.stale.discard(token); feed.no_quote.discard(token)      # the contract's stream runs again
        return {"ok": True}
    if stamps >= 0:
        feed.stamps_exchange_time = bool(stamps)        # prices carry the exchange's timestamp, as the broker's do
    if unhealthy >= 0:
        feed.unhealthy = bool(unhealthy)                # the stream as a whole is behind
    if stamps >= 0 or unhealthy >= 0:
        return {"ok": True}
    if late >= 0:
        # the stream goes on, but every price arrives `late` seconds behind the exchange (0 = on time again)
        if late > 0:
            feed.late[token] = late
        else:
            feed.late.pop(token, None)
        return {"ok": True, "fetched": getattr(feed, "late_fetches", 0)}
    if stop:
        feed.stale.add(token)
    (feed.no_quote.add if no_quote else feed.no_quote.discard)(token)
    _note("Test only (simulated prices): stopped the price of one contract" + (", no fresh price to be had" if no_quote else ""))
    return {"ok": True}


@app.post("/api/admin/probe/run")
async def admin_probe_run(admin: User = Depends(current_admin)):
    res = await _probe.run_and_report(app, engine, feed)
    if res.get("busy"):
        raise HTTPException(409, "A safety check is already running")
    _note(f"Safety check run by hand: {res.get('passed')} passed, {res.get('failed')} failed")
    return res


@app.get("/api/admin/backup/offsite")
def admin_offsite(admin: User = Depends(current_admin)):
    token, chat, password = _tg_cfg()
    st = _tg_state()
    return {"configured": _tg_ready(), "missing": [n for n, v in (("PT_TG_BOT_TOKEN", token), ("PT_TG_CHAT_ID", chat), ("PT_BACKUP_PASSWORD", password)) if not v],
            "last_sent": st.get("sent_at", ""), "last_file": st.get("sent", ""), "error": st.get("error", "")}


@app.post("/api/admin/backup/offsite")
def admin_offsite_send(admin: User = Depends(current_admin)):
    """Send a fresh encrypted copy right now (also the way to test the setup)."""
    if not _tg_ready():
        raise HTTPException(400, "Off-server backup is not set up yet")
    f = _db_file()
    if not f or not f.exists():
        raise HTTPException(400, "Backups are only available for the built-in database")
    import tempfile
    tmp = Path(tempfile.gettempdir()) / f"limefx-{datetime.utcnow() + timedelta(hours=5.5):%Y-%m-%d-%H%M}.db"
    _backup_to(tmp)
    try:
        st = _tg_send(tmp, daily=False)
        ok = not st.get("error") and bool(st.get("ok_at"))
    finally:
        tmp.unlink(missing_ok=True)
    if not ok:
        raise HTTPException(502, st.get("error") or "Could not send")
    _note("Encrypted off-server backup sent by hand")
    return {"ok": True, "sent_at": st.get("sent_at")}


@app.get("/api/admin/backup")
def admin_backup(admin: User = Depends(current_admin)):
    f = _db_file()
    if not f or not f.exists():
        raise HTTPException(400, "Backups are only available for the built-in database")
    import tempfile
    name = f"limefx-backup-{datetime.utcnow() + timedelta(hours=5.5):%Y-%m-%d-%H%M}.db"
    tmp = Path(tempfile.gettempdir()) / name
    # the copy made for the download is removed once it has been sent (before 21 Nov 2026 every download left a
    # full, unencrypted copy of the books in the server's temporary folder); one left by a broken download goes
    # with the next
    for old in Path(tempfile.gettempdir()).glob("limefx-backup-*.db"):
        try:
            if old != tmp and time.time() - old.stat().st_mtime > 600:
                old.unlink()
        except OSError:
            pass
    _backup_to(tmp)
    from starlette.background import BackgroundTask
    return FileResponse(tmp, filename=name, media_type="application/octet-stream", headers=_NOCACHE,
                        background=BackgroundTask(tmp.unlink, missing_ok=True))


@app.get("/api/admin/backups")
def admin_backups(admin: User = Depends(current_admin)):
    d = config.DATA_DIR / "backups"
    return [{"name": x.name, "kb": round(x.stat().st_size / 1024)} for x in sorted(d.glob("limefx-*.db"), reverse=True)] if d.exists() else []


@app.get("/api/admin/audit")
def admin_audit(admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    from .db import AdminLog
    names = {u.id: (u.username, u.created_at) for u in db.query(User).all()}

    def nice(a: str, at) -> str:
        # The number of a deleted account is handed out again: a line is only about the account that holds
        # the number today if that account already existed when the line was written. Otherwise the line
        # is about an account deleted since (it used to be shown under the newcomer's name).
        import re as _re
        m = _re.search(r"/users/(\d+)", a)
        if not m:
            return a
        nm, born = names.get(int(m.group(1)), (None, None))
        return a + (f"  ({nm})" if nm and (not born or not at or at >= born) else "  (account since deleted)")
    return [{"at": r.created_at.isoformat() + "Z", "admin": r.admin_name, "action": nice(r.action, r.created_at), "ip": r.ip,
             "detail": getattr(r, "detail", "") or ""}
            for r in db.query(AdminLog).order_by(AdminLog.id.desc()).limit(200)]


@app.post("/api/admin/self/test-coins")
def admin_self_test_coins(admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    """The master's own test balance for trying trades in the trader view. Kept out of every user
    total (all user lists and summaries filter on is_admin=False)."""
    _b = admin.balance or 0.0
    engine._ledger(db, admin, 1000000.0, "ADMIN_CREDIT", "master test coins")
    db.commit()
    _note(f"Added 1,000,000.00 test coins to the Master's own trying-out balance ({admin.username}): balance {_b:,.2f} → {admin.balance or 0.0:,.2f}")
    return {"ok": True, "funds": engine.funds(db, admin)}


def _forget_number(db, uid: int):
    """Drop what is filed under an account number without belonging to any account: pop-up messages,
    trading-access switches, the weekly-shortfall grace, day-start records. Used when an account is deleted
    and again when a new one is created, because the database hands the number of a deleted account out
    again and the newcomer must not start with someone else's leftovers (also those of accounts deleted
    before 18 Nov 2026). Never called for an account that exists."""
    from .db import DaySnap, Setting
    db.query(DaySnap).filter_by(user_id=uid).delete()
    if uid:
        # the Shadow Book's peak-margin lines of that number (25 Nov 2026: they stayed, and the next account given
        # the number was shown in the Shadow Book with the deleted account's peak margin). Line 0, everybody
        # together, is the day's history and stays.
        from .margin_watch import MarginPeak
        db.query(MarginPeak).filter_by(user_id=uid).delete()
    for k in ("access_", "access_optflat_", "user_alerts_", "week_grace_", "watch_showcase_", "logout_"):
        db.query(Setting).filter_by(key=f"{k}{uid}").delete()
    from . import auth as _auth
    _auth._ended.pop(uid, None)
    engine._margin_level.pop(uid, None); engine._neg_since.pop(uid, None); _temp_streams.pop(uid, None)


@app.post("/api/admin/users")
def admin_create_user(body: UserIn, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    uname = body.username.strip().lower()
    if not uname or db.query(User).filter_by(username=uname).first():
        raise HTTPException(400, "Username empty or already exists")
    _name_free(uname)
    u = User(username=uname, display_name=body.display_name or uname, password_hash=hash_password(body.password),
             must_change_password=True)
    db.add(u); db.flush()
    _forget_number(db, u.id)       # a brand-new account: nothing filed under its number can be its own
    if body.initial_coins:
        engine._ledger(db, u, round(float(body.initial_coins), 2), "ADMIN_CREDIT", "initial allocation")
    db.commit()
    _note(f"Created user {uname} ({u.display_name}) with {body.initial_coins or 0:,.0f} coins")
    return _user_dict(u)


class CoinsIn(BaseModel):
    amount: float
    note: str = ""


# Every movement of coins waits for its turn, as an order does (26 Nov 2026). These calls used to read the coins,
# work out the new figure and write it back with nothing held: two of them at the same instant (two tabs, a double
# click), or one of them and a fill, each wrote its own figure and one change was lost while both ledger lines
# stayed. A master gave 100,000 coins to each of two users at once from a stock of 100,000 and both were accepted;
# taking them back left him 200,000. Nothing slow is done while the turn is held (a password is worked out before).
@app.post("/api/admin/users/{uid}/coins")
async def admin_coins_turn(uid: int, body: CoinsIn, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    db.rollback()      # no database connection is held while waiting for the turn
    async with engine._lock:
        db.expire_all()
        return admin_coins(uid, body, admin, db)


def admin_coins(uid: int, body: CoinsIn, admin: User = None, db: Session = None):
    u = _owners_user(db, uid)
    body.amount = round(float(body.amount), 2)      # whole paise only (owner's decision, 21 Nov 2026): 250000.335 was booked as .33 in the ledger and .34 on the balance
    _b = u.balance or 0.0
    engine._ledger(db, u, body.amount, "ADMIN_CREDIT" if body.amount >= 0 else "ADMIN_DEBIT", body.note)
    db.commit()
    _note(f"{'Added' if body.amount >= 0 else 'Removed'} {abs(body.amount):,.2f} coins {'to' if body.amount >= 0 else 'from'} {u.username}: "
          f"balance {_b:,.2f} → {u.balance or 0.0:,.2f}" + (f"; note: {body.note}" if body.note else ""))
    _emit(u.id, {"type": "refresh", "message": f"Master {'added' if body.amount >= 0 else 'removed'} ₹{abs(body.amount):,.0f} coins"})
    return _user_dict(u)


class UserPatch(BaseModel):
    is_active: Optional[bool] = None
    password: Optional[str] = None
    display_name: Optional[str] = None
    reset_2fa: Optional[bool] = None


@app.patch("/api/admin/users/{uid}")
def admin_patch_user(uid: int, body: UserPatch, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    return _patch_user(db, _owners_user(db, uid), body)


def _patch_user(db, u: User, body: UserPatch):
    if body.is_active is not None:
        if bool(u.is_active) != bool(body.is_active):
            _note(f"{u.username}: {'frozen → active' if body.is_active else 'active → frozen'}")
        u.is_active = body.is_active
    if body.password:
        _note(f"{u.username}: password reset (he must choose a new one at next login)")
        u.password_hash = hash_password(body.password)
        u.must_change_password = True
        u.pw_changed_at = float(int(time.time()))     # logins made with the old password stop working
    if body.display_name is not None:
        if (u.display_name or "") != body.display_name:
            _note(f"{u.username}: name {u.display_name} → {body.display_name}")
        u.display_name = body.display_name
    if body.reset_2fa:
        _note(f"{u.username}: two-step login cleared")
        u.totp_enabled = False; u.totp_secret = ""
    if not (_audit_notes.get() or []):
        _note(f"{u.username}: saved, nothing changed")
    db.commit()
    return _user_dict(u)


@app.delete("/api/admin/users/{uid}")
async def admin_delete_user_turn(uid: int, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    db.rollback()
    async with engine._lock:      # in its turn: no order of the account can fill between the "is it flat" look and the delete
        db.expire_all()
        return admin_delete_user(uid, admin, db)


def admin_delete_user(uid: int, admin: User = None, db: Session = None):
    u = db.get(User, uid)
    if not u or u.is_admin:
        raise HTTPException(404)
    _owners_user(db, uid)
    return _delete_user(db, u)


def _delete_user(db, u: User, master: Optional[User] = None):
    """Delete an account. Records always remain (owner's decision, 25 Nov 2026): the account is shut for good, it
    cannot log in and its name is free again, the coins it was given are taken back (to the master's stock when it
    is a master's user), and everything it did stays: trades, ledger, weeks. The week now running still counts what
    it made or lost. Before this date a delete threw all of that away."""
    if db.query(Position).filter_by(user_id=u.id, is_closed=False).filter(Position.qty != 0).count():
        raise HTTPException(400, f"{u.username} has open positions. Square him off first")
    if db.query(Order).filter_by(user_id=u.id, status="OPEN").count():
        raise HTTPException(400, f"{u.username} has orders waiting. Cancel them first (Square off also cancels them)")
    back = _weekly.allocated(db, u)
    _name, _s = u.username, (master.balance or 0.0) if master else 0.0
    _bal = u.balance or 0.0
    if abs(back) >= 0.005:
        if master is not None:
            engine._ledger(db, master, back, FROM_USER, f"from {_name}: account deleted")
        engine._ledger(db, u, -back, "ADMIN_DEBIT", "account deleted: coins taken back")
    u.is_active = False
    u.deleted_at = datetime.utcnow()
    u.pw_changed_at = float(int(time.time()))          # every login of the account ends now
    u.totp_enabled = False; u.totp_secret = ""
    # the name is free again for a new account. The mark with the account's number is kept whole and a long name is
    # shortened to make room (26 Nov 2026): cut at the end, a name of 57 letters or more lost its number, so the
    # name was not freed (64 letters) or the next account of that name could never be deleted (an error instead)
    _mark = f"~deleted{u.id}"
    u.username = _name[:64 - len(_mark)] + _mark
    db.query(Watch).filter_by(user_id=u.id).delete()
    from .db import Setting as _S
    for k in ("access_", "access_optflat_", "user_alerts_", "week_grace_", "watch_showcase_"):
        db.query(_S).filter_by(key=f"{k}{u.id}").delete()
    db.commit()
    _note(f"Deleted user {_name} ({u.display_name}); balance at that moment {_bal:,.2f}; his records are kept, {back:,.2f} coins taken back"
          + (f" to master {master.username}'s stock ({_s:,.2f} → {master.balance or 0.0:,.2f})" if master else ""))
    _emit(u.id, {"type": "refresh"})
    return {"ok": True, "stock": round(master.balance or 0.0, 2)} if master else {"ok": True}


@app.get("/api/admin/users/{uid}/detail")
def admin_user_detail(uid: int, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404)
    return _user_detail(db, u, full=True)


def _user_detail(db, u: User, full: bool = False) -> dict:
    # full: the owner's panel shows an order's whole note; a master's panel shows what the user sees
    uid = u.id
    return {"user": _user_dict(u), "funds": engine.funds(db, u),
            "positions": [engine.position_dict(p) for p in db.query(Position).filter_by(user_id=uid, is_closed=False)],
            "orders": [engine.order_dict(o, full=full) for o in db.query(Order).filter_by(user_id=uid).order_by(Order.id.desc()).limit(100)],
            "trades": [{"id": t.id, "symbol": t.symbol, "side": t.side, "qty": t.qty, "price": t.price,
                        "realised_pnl": t.realised_pnl, "commission": t.commission or 0.0, "created_at": t.created_at.isoformat() + "Z"}
                       for t in db.query(Trade).filter_by(user_id=uid).order_by(Trade.id.desc()).limit(200)],
            "ledger": [{"amount": l.amount, "balance_after": l.balance_after, "kind": l.kind, "note": l.note,
                        "created_at": l.created_at.isoformat() + "Z"}
                       for l in db.query(Ledger).filter_by(user_id=uid).order_by(Ledger.id.desc()).limit(200)]}


@app.post("/api/admin/users/{uid}/squareoff")
async def admin_squareoff(uid: int, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    return await _squareoff(db, _owners_user(db, uid))


async def _squareoff(db, u: User):
    uid = u.id
    done, errors = 0, []
    db.rollback()      # no database connection is held while waiting for its turn
    async with engine._lock:
        db.expire_all()   # objects loaded before we got the lock may be stale (concurrent orders)
        for p in db.query(Position).filter_by(user_id=uid, is_closed=False).all():
            try:
                ins_ = feed.instruments.get(p.token)
                side_, left = ("SELL" if p.qty > 0 else "BUY"), abs(p.qty) // p.lot_size
                from .config import FREEZE_QTY
                fz = FREEZE_QTY.get(ins_.name) if ins_ and ins_.exchange in ("NFO", "BFO") else None
                while left > 0:           # in slices one order may carry, like Exit (a position above the freeze quantity or of more than 500 lots was refused whole)
                    n = min(left, engine.max_lots(ins_), max(1, fz // p.lot_size) if fz else left) if ins_ else left
                    o = engine.place_order(db, u, p.token, side_, n, forced=True)   # a Master's Square off does not wait out the holding time
                    if o.status != "FILLED" or (o.qty // p.lot_size) < n:
                        break
                    left -= n
                if left > 0:
                    # Part of the position (or all of it) is still open: too few buyers (sellers), or the order was
                    # refused. It used to be counted as closed all the same ("1 position closed", nothing failed)
                    # with 6 of 10 lots still open (26 Nov 2026). The Master is told what is still open.
                    db.refresh(p)
                    _still = abs(p.qty) // p.lot_size
                    _why = (o.reason or "the order was not filled") if o.status != "FILLED" else f"too few {'buyers' if side_ == 'SELL' else 'sellers'} right now"
                    errors.append(f"{p.symbol}: {_still} lot{'s are' if _still != 1 else ' is'} still open ({_why}). Press Square off again in a moment")
                else:
                    # The user's waiting orders on the contract are cancelled only once the position is really closed,
                    # as Exit does. They used to be cancelled first: when nothing (or only part) could be closed, the
                    # position stayed open and had lost its stop-loss (26 Nov 2026).
                    engine.cancel_pending_for(db, u, p.token)
                    done += 1
            except EngineError as e:
                errors.append(f"{p.symbol}: {e}")
    _note(f"Square off pressed for {u.username}: {done} position{'s' if done != 1 else ''} closed" + (f", {len(errors)} could not be closed" if errors else ""))
    return {"closed": done, "errors": errors}


# ---- masters under the owner (owner's decision, 25 Nov 2026) -------------------------------------------------
# The owner creates a master, gives him a stock of coins and a share in percent. The master creates his own
# users and hands them coins from that stock only; coins he takes back from a user return to it. He sees and
# changes nobody but his own users. The owner sees a master's users (he cannot change them) and the weekly
# result of that master's book with the share worked out. Brokerage, leverage, trading access, the price
# connections, the Shadow Book, backups and every setting stay with the owner alone.
#   stock (the master's balance) + coins allocated to his users = coins the owner gave him, always.
STOCK_IN, STOCK_OUT, TO_USER, FROM_USER = "STOCK_IN", "STOCK_OUT", "TO_USER", "FROM_USER"


class MasterIn(BaseModel):
    username: str
    password: str
    display_name: str = ""
    share_pct: float = 0
    stock: float = 0


class MasterPatch(BaseModel):
    is_active: Optional[bool] = None
    password: Optional[str] = None
    display_name: Optional[str] = None
    share_pct: Optional[float] = None
    reset_2fa: Optional[bool] = None


def _pct(v) -> float:
    import math
    v = float(v)
    if not math.isfinite(v) or v < 0 or v > 100:
        raise HTTPException(400, "The share must be between 0 and 100 percent")
    return round(v, 2)


def _coins_amount(v) -> float:
    import math
    v = float(v)
    if not math.isfinite(v) or abs(v) > 1e12:
        raise HTTPException(400, "That is not an amount of coins")
    return round(v, 2)


def _the_master(db, mid: int) -> User:
    m = db.get(User, mid)
    if not m or not m.is_sub:
        raise HTTPException(404, "No such master")
    return m


def _his_user(db, uid: int, me: User, gone_ok: bool = False) -> User:
    """A master's own user, or the same 'no such user' whether the number belongs to nobody or to somebody else.
    An account he deleted can still be looked at (gone_ok), never changed."""
    u = db.get(User, uid)
    if not u or u.is_admin or u.master_id != me.id or (u.deleted_at and not gone_ok):
        raise HTTPException(404, "No such user")
    return u


def _week_kept(db, m: User, week_end: str) -> Optional[dict]:
    """What was written down for a master's book when that week was closed. A finished week is read from here and
    never worked out again, so deleting a user or changing the percentage later cannot rewrite it."""
    try:
        v = json.loads(get_setting(db, f"mweek_{m.id}_{week_end}") or "null")
        return v if isinstance(v, dict) else None
    except ValueError:
        return None


def _remember_shares(db, week_end: str):
    """At a weekly cut-off: write down each master's book of that week and the percentage in force."""
    for m in db.query(User).filter_by(is_sub=True).all():
        if _week_kept(db, m, week_end) is None:
            rep = _weekly.report(engine, db, week_end, user_ids=[u.id for u in _book_users(db, m.id)])
            set_setting(db, f"mweek_{m.id}_{week_end}", json.dumps({"pct": float(m.share_pct or 0.0), "users": len(rep["rows"]),
                                                                  "result": rep["total"]["result"], "commission": rep["total"]["commission"]}))
    db.commit()


def _share_calc(week_end: str, label: str, final: bool, users: int, result: float, commission: float, pct: float) -> dict:
    """One week of a master's book (owner's decision, 25 Nov 2026). The book is the master's: his users' P&L turned
    round, plus the brokerage they paid. The owner takes his percentage of both alike; the rest is the master's.
    Every line adds up to the paisa: book P&L + brokerage = book total = owner's share + master's share."""
    result, commission = round(result, 2), round(commission, 2)
    users_pnl = round(result + commission, 2) + 0.0          # what his users made before brokerage
    book_pnl = round(-users_pnl, 2) + 0.0
    total = round(book_pnl + commission, 2) + 0.0             # = minus the users' result
    owner = round(total * pct / 100.0, 2) + 0.0
    owner_brok = round(commission * pct / 100.0, 2) + 0.0
    return {"week_end": week_end, "label": label, "final": final, "users": users,
            "users_result": result, "users_pnl": users_pnl, "book_pnl": book_pnl, "commission": commission, "our_side": total,
            "share_pct": pct, "owner_share": owner, "owner_from_pnl": round(owner - owner_brok, 2) + 0.0, "owner_from_brokerage": owner_brok,
            "master_share": round(total - owner, 2) + 0.0}


def _share_line(db, m: User, rep: dict) -> dict:
    kept = _week_kept(db, m, rep["week_end"]) if rep["final"] else None
    if kept:
        return _share_calc(rep["week_end"], rep["label"], True, int(kept.get("users") or 0), float(kept.get("result") or 0.0),
                           float(kept.get("commission") or 0.0), float(kept.get("pct") or 0.0))
    return _share_calc(rep["week_end"], rep["label"], rep["final"], len(rep["rows"]), rep["total"]["result"], rep["total"]["commission"],
                       float(m.share_pct or 0.0))


def _master_weeks(db, m: User, limit: int = 26) -> list:
    ids = [u.id for u in _book_users(db, m.id)]
    out = [_share_line(db, m, _weekly.report(engine, db, None, user_ids=ids))]
    for we in _weekly.weeks_available(db)[:limit]:
        rep = _weekly.report(engine, db, we, user_ids=ids)
        line = _share_line(db, m, rep)
        if line["users"] or rep["rows"]:
            out.append(line)
    return out


def _master_dict(db, m: User, weeks: bool = False) -> dict:
    us = _book_users(db, m.id).all()
    alloc = round(sum(_weekly.allocated(db, u) for u in us), 2)
    given = round(sum(l.amount for l in db.query(Ledger).filter(Ledger.user_id == m.id, Ledger.kind.in_([STOCK_IN, STOCK_OUT]))), 2)
    d = {"id": m.id, "username": m.username, "display_name": m.display_name or m.username, "is_active": bool(m.is_active),
         "twofa": bool(m.totp_enabled), "share_pct": float(m.share_pct or 0.0), "stock": round(m.balance or 0.0, 2),
         "with_users": alloc, "given": given, "users": len([u for u in us if not u.deleted_at]), "deleted_users": len([u for u in us if u.deleted_at]), "created_at": m.created_at.isoformat() + "Z"}
    if weeks:
        d["weeks"] = _master_weeks(db, m)
    return d


def _stock_ledger(db, m: User) -> list:
    return [{"amount": l.amount, "balance_after": l.balance_after, "kind": l.kind, "note": l.note, "created_at": l.created_at.isoformat() + "Z"}
            for l in db.query(Ledger).filter_by(user_id=m.id).order_by(Ledger.id.desc()).limit(300)]


# -- the owner's side --
@app.get("/api/admin/masters")
def masters_list(admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    out = []
    for m in db.query(User).filter_by(is_sub=True).order_by(User.id).all():
        d = _master_dict(db, m)
        ids = [u.id for u in _book_users(db, m.id)]
        d["this_week"] = _share_line(db, m, _weekly.report(engine, db, None, user_ids=ids))
        out.append(d)
    return out


@app.post("/api/admin/masters")
def masters_add(body: MasterIn, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    uname = body.username.strip().lower()
    if not uname or len(uname) > 64 or len(body.password) < 6:
        raise HTTPException(400, "A username and a password of at least 6 characters are needed")
    if db.query(User).filter_by(username=uname).first():
        raise HTTPException(400, "Username already exists")
    _name_free(uname)
    pct, stock = _pct(body.share_pct), _coins_amount(body.stock)
    if stock < 0:
        raise HTTPException(400, "The starting coins cannot be below zero")
    m = User(username=uname, display_name=body.display_name.strip() or uname, password_hash=hash_password(body.password),
             is_admin=True, is_sub=True, is_active=True, balance=0.0, share_pct=pct, must_change_password=True)
    db.add(m); db.flush()
    _forget_number(db, m.id)
    if stock:
        engine._ledger(db, m, stock, STOCK_IN, "first coins from the owner")
    db.commit()
    _note(f"Created master {uname} ({m.display_name}): the owner takes {pct:g}% of his book, {stock:,.2f} coins to hand to his users")
    return _master_dict(db, m)


@app.get("/api/admin/masters/{mid}")
def masters_one(mid: int, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    m = _the_master(db, mid)
    return {**_master_dict(db, m, weeks=True), "ledger": _stock_ledger(db, m)}


@app.post("/api/admin/masters/{mid}/stock")
async def masters_stock(mid: int, body: CoinsIn, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    """Give a master more coins to hand out (+), or take back coins he has not handed out (-)."""
    db.rollback()
    async with engine._lock:      # coins move one at a time (see admin_coins)
        db.expire_all()
        return _masters_stock(db, mid, body)


def _masters_stock(db, mid: int, body: CoinsIn):
    m = _the_master(db, mid)
    amt = _coins_amount(body.amount)
    if not amt:
        raise HTTPException(400, "Enter an amount")
    _b = m.balance or 0.0
    if amt < 0 and -amt > _b + 1e-9:
        raise HTTPException(400, f"He holds only {_b:,.2f} coins that are not with his users. Coins that are with his users he has to take back from them first")
    engine._ledger(db, m, amt, STOCK_IN if amt > 0 else STOCK_OUT, (body.note or "")[:200])
    db.commit()
    _note(f"{'Gave' if amt > 0 else 'Took back'} {abs(amt):,.2f} coins {'to' if amt > 0 else 'from'} master {m.username}: his stock {_b:,.2f} → {m.balance or 0.0:,.2f}"
          + (f"; note: {body.note}" if body.note else ""))
    return _master_dict(db, m)


@app.patch("/api/admin/masters/{mid}")
def masters_patch(mid: int, body: MasterPatch, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    m = _the_master(db, mid)
    if body.share_pct is not None:
        pct = _pct(body.share_pct)
        if pct != float(m.share_pct or 0.0):
            _note(f"Master {m.username}: the owner's percentage {float(m.share_pct or 0.0):g}% → {pct:g}% (from the week now running; finished weeks keep theirs)")
        m.share_pct = pct
    if body.is_active is not None and bool(body.is_active) != bool(m.is_active):
        _note(f"Master {m.username}: {'paused → active' if body.is_active else 'active → paused (he cannot log in; his users trade on)'}")
        m.is_active = bool(body.is_active)
    if body.display_name is not None and body.display_name.strip() and body.display_name.strip() != (m.display_name or ""):
        _note(f"Master {m.username}: name {m.display_name} → {body.display_name.strip()}")
        m.display_name = body.display_name.strip()[:128]
    if body.password:
        if len(body.password) < 6:
            raise HTTPException(400, "Password must be at least 6 characters")
        _note(f"Master {m.username}: password reset (he must choose a new one at next login)")
        m.password_hash = hash_password(body.password); m.must_change_password = True
        m.pw_changed_at = float(int(time.time()))
    if body.reset_2fa:
        _note(f"Master {m.username}: two-step login cleared (he sets it up again at next login)")
        m.totp_enabled = False; m.totp_secret = ""
    if not (_audit_notes.get() or []):
        _note(f"Master {m.username}: saved, nothing changed")
    db.commit()
    return _master_dict(db, m)


@app.delete("/api/admin/masters/{mid}")
def masters_remove(mid: int, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    m = _the_master(db, mid)
    n = db.query(User).filter_by(master_id=m.id).count()
    if n:
        raise HTTPException(400, f"He has {n} user account{'s' if n != 1 else ''} (deleted ones with their records included). Pause him instead: a master can be removed only when nothing is filed under him")
    _note(f"Removed master {m.username} ({m.display_name}); he held {m.balance or 0.0:,.2f} coins at that moment")
    db.query(Ledger).filter_by(user_id=m.id).delete()
    db.query(Watch).filter_by(user_id=m.id).delete()
    from .db import Setting as _S
    db.query(_S).filter(_S.key.like(f"mweek\\_{m.id}\\_%", escape="\\")).delete(synchronize_session=False)
    _forget_number(db, m.id)
    db.delete(m); db.commit()
    return {"ok": True}


# -- the master's side: every call looks at nothing but his own users --
@app.get("/api/master/me")
def master_me(me: User = Depends(current_master), db: Session = Depends(get_db)):
    return _master_dict(db, me)


@app.get("/api/master/users")
def master_users(me: User = Depends(current_master), db: Session = Depends(get_db)):
    return _users_rows(db, me.id)


@app.post("/api/master/users")
async def master_create_user(body: UserIn, me: User = Depends(current_master), db: Session = Depends(get_db)):
    uname = body.username.strip().lower()
    if not uname or len(uname) > 64 or db.query(User).filter_by(username=uname).first():
        raise HTTPException(400, "Username empty or already exists")
    _name_free(uname)
    if len(body.password) < 6:
        raise HTTPException(400, "Password must be at least 6 characters")
    db.rollback()
    pw_hash = await asyncio.get_event_loop().run_in_executor(None, hash_password, body.password)   # slow on purpose: never while the turn is held
    async with engine._lock:      # coins move one at a time (see admin_coins)
        db.expire_all()
        return _master_create_user(db, me, body, uname, pw_hash)


def _master_create_user(db, me: User, body: UserIn, uname: str, pw_hash: str):
    if db.query(User).filter_by(username=uname).first():
        raise HTTPException(400, "Username empty or already exists")
    coins = _coins_amount(body.initial_coins or 0)
    if coins < 0:
        raise HTTPException(400, "The first coins cannot be below zero")
    if coins > (me.balance or 0.0) + 1e-9:
        raise HTTPException(400, f"You hold {me.balance or 0.0:,.2f} coins. Ask for more before giving {coins:,.2f}")
    u = User(username=uname, display_name=(body.display_name or uname)[:128], password_hash=pw_hash,
             must_change_password=True, master_id=me.id)
    db.add(u); db.flush()
    _forget_number(db, u.id)
    if coins:
        engine._ledger(db, me, -coins, TO_USER, f"to {uname}: first coins")
        engine._ledger(db, u, coins, "ADMIN_CREDIT", "initial allocation")
    db.commit()
    _note(f"Master {me.username} created user {uname} ({u.display_name}) with {coins:,.2f} coins; his stock is now {me.balance or 0.0:,.2f}")
    return _user_dict(u)


@app.post("/api/master/users/{uid}/coins")
async def master_coins(uid: int, body: CoinsIn, me: User = Depends(current_master), db: Session = Depends(get_db)):
    """Deposit to a user from the master's stock (+), or withdraw from a user back into it (-)."""
    db.rollback()
    async with engine._lock:      # coins move one at a time (see admin_coins)
        db.expire_all()
        return _master_coins(db, uid, body, me)


def _master_coins(db, uid: int, body: CoinsIn, me: User):
    u = _his_user(db, uid, me)
    amt = _coins_amount(body.amount)
    if not amt:
        raise HTTPException(400, "Enter an amount")
    _b, _s = u.balance or 0.0, me.balance or 0.0
    if amt > 0 and amt > _s + 1e-9:
        raise HTTPException(400, f"You hold {_s:,.2f} coins. Ask for more before giving {amt:,.2f}")
    if amt < 0:
        can = max(0.0, min(engine.funds(db, u)["available"], _weekly.allocated(db, u)))
        if -amt > can + 1e-9:
            raise HTTPException(400, f"At most {can:,.2f} coins can be taken back from {u.username} right now (his free balance, and never more than he was given)")
    note = (body.note or "")[:200]
    engine._ledger(db, me, -amt, TO_USER if amt > 0 else FROM_USER, f"{'to' if amt > 0 else 'from'} {u.username}" + (f": {note}" if note else ""))
    engine._ledger(db, u, amt, "ADMIN_CREDIT" if amt > 0 else "ADMIN_DEBIT", note)
    db.commit()
    _note(f"Master {me.username} {'gave' if amt > 0 else 'took back'} {abs(amt):,.2f} coins {'to' if amt > 0 else 'from'} {u.username}: "
          f"user {_b:,.2f} → {u.balance or 0.0:,.2f}, his stock {_s:,.2f} → {me.balance or 0.0:,.2f}" + (f"; note: {note}" if note else ""))
    _emit(u.id, {"type": "refresh", "message": f"Master {'added' if amt > 0 else 'removed'} ₹{abs(amt):,.0f} coins"})
    return {"user": _user_dict(u), "stock": round(me.balance or 0.0, 2)}


@app.patch("/api/master/users/{uid}")
def master_patch_user(uid: int, body: UserPatch, me: User = Depends(current_master), db: Session = Depends(get_db)):
    if body.password and len(body.password) < 6:
        raise HTTPException(400, "Password must be at least 6 characters")
    return _patch_user(db, _his_user(db, uid, me), body)


@app.post("/api/master/users/{uid}/squareoff")
async def master_squareoff(uid: int, me: User = Depends(current_master), db: Session = Depends(get_db)):
    _note(f"Master {me.username}:")
    return await _squareoff(db, _his_user(db, uid, me))


@app.delete("/api/master/users/{uid}")
async def master_delete_user(uid: int, me: User = Depends(current_master), db: Session = Depends(get_db)):
    """A master deletes one of his users: the account is shut, its coins return to his stock, its records remain."""
    db.rollback()
    async with engine._lock:      # in its turn (see admin_delete_user)
        db.expire_all()
        return _delete_user(db, _his_user(db, uid, me), master=me)


@app.get("/api/master/users/{uid}/detail")
def master_user_detail(uid: int, me: User = Depends(current_master), db: Session = Depends(get_db)):
    return _user_detail(db, _his_user(db, uid, me, gone_ok=True))


@app.get("/api/master/positions")
def master_positions(me: User = Depends(current_master), db: Session = Depends(get_db)):
    return _positions_rows(db, me.id)


@app.get("/api/master/weekly")
def master_weekly(week_end: Optional[str] = None, me: User = Depends(current_master), db: Session = Depends(get_db)):
    try:
        rep = _weekly.report(engine, db, week_end, user_ids=[u.id for u in _book_users(db, me.id)])
    except (ValueError, OverflowError):
        raise HTTPException(400, "week_end must look like 2026-11-15")
    rep["share"] = _share_line(db, me, rep)
    return rep


@app.get("/api/master/weeks")
def master_weeks(me: User = Depends(current_master), db: Session = Depends(get_db)):
    return _master_weeks(db, me)


@app.get("/api/master/stock")
def master_stock(me: User = Depends(current_master), db: Session = Depends(get_db)):
    return _stock_ledger(db, me)


@app.get("/api/master/report")
def master_report(from_: Optional[str] = Query(None, alias="from"), to: Optional[str] = None, user_id: Optional[int] = None,
                  me: User = Depends(current_master), db: Session = Depends(get_db)):
    q = _book_users(db, me.id)
    if user_id:
        q = q.filter_by(id=user_id)
    return build_report(db, _listed(db, q.order_by(User.id).all()), from_, to)


@app.get("/api/admin/settings")
def admin_settings(admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    on, spread, stale = engine.liquidity_settings(db)
    mp = {ex: engine.margin_pct(db, ex) for ex in ("NFO", "BFO", "MCX", "STK", "CDS", "CRYPTO")}
    for g in config.MCX_GROUP_LABELS:
        v = get_setting(db, f"margin_pct_{g}"); mp[g] = float(v) if v else config.DEFAULT_MARGIN_PCT[g]
    from .feed.base import MAX_LEVERAGE as _maxlev
    return {"margin_pct": mp, "min_margin_pct": {"CRYPTO": round(100.0 / _maxlev["CRYPTO"], 4), "FOREX": round(100.0 / _maxlev["FOREX"], 4)},   # what the Settings page tells the Master (display only)
            "mcx_groups": config.MCX_GROUP_LABELS, "mcx_option_factor": engine.mcx_option_factor(db), "market_status": _market_status(),
            "commission_pct": engine.commission_pct(db), "commission_pct_forex": engine.commission_pct(db, "FOREX"),
            "commission_pct_options": (lambda v: float(v) if v not in (None, "") else engine.commission_pct(db))(get_setting(db, "commission_pct_options")),
            "commission_flat": float(get_setting(db, "commission_flat") or 0),
            "commission_pct_mcx": (lambda v: float(v) if v not in (None, "") else config.DEFAULT_COMMISSION_PCT_MCX)(get_setting(db, "commission_pct_MCX")),
            "liq_charge_flat": engine.liq_charge_terms(db)[0], "liq_charge_pct_crypto": engine.liq_charge_terms(db)[1],
            "commission_pct_crypto": (lambda v: float(v) if v not in (None, "") else engine.commission_pct(db))(get_setting(db, "commission_pct_CRYPTO")),
            "liquidity_check": on, "max_spread_pct": spread, "stale_minutes": stale, **engine.guard_settings(db),
            "feed": _feed_status(), "enforce_market_hours": config.ENFORCE_MARKET_HOURS,
            "underlyings": [u for u in config.ALLOWED_UNDERLYINGS if u != "STOCKS"], "stock_fno": config.ALLOW_STOCK_FNO}


_SETTING_NAMES = {"commission_pct": "futures commission %", "commission_pct_mcx": "MCX futures commission %", "commission_pct_forex": "forex commission %", "commission_pct_options": "options commission %",
                  "commission_flat": "flat fee per order", "liq_charge_flat": "auto square-off charge", "liq_charge_pct_crypto": "auto square-off charge on crypto %",
                  "commission_pct_crypto": "crypto commission %", "mcx_option_factor": "MCX option margin factor", "liquidity_check": "reject illiquid trades",
                  "max_spread_pct": "max bid-ask spread %", "stale_minutes": "stale price minutes",
                  "order_delay_sec": "order fill delay (seconds)", "fresh_price_sec": "newest price needed (seconds)",
                  "order_gap_sec": "time between one user's orders (seconds)", "fut_max_spread_pct": "new futures: max buy/sell gap %",
                  "fut_max_trade_age_sec": "new futures: last trade within (seconds)", "market_slippage_pct": "market order slippage %",
                  "min_hold_sec": "minimum holding time (seconds)",
                  "max_exchange_lag_sec": "price may arrive this late from the exchange (seconds)",
                  "stock_fut_slippage_pct": "stock futures: market order slippage %", "fair_gap_pct": "futures: fair-price fill when the book is behind by %",
                  "stock_fut_max_spread_pct": "stock futures, new position: max buy/sell gap %",
                  "stock_fut_max_trade_age_sec": "stock futures, new position: last trade within (seconds)",
                  "causal_wait_sec": "wait for a price born after the order (seconds)"}


def _settings_flat(admin, db) -> dict:
    """The settings a Master can change, as one flat table, for saying what a save changed."""
    s_ = admin_settings(admin, db)
    out = {k: s_.get(k) for k in _SETTING_NAMES}
    plain = {"NFO": "NFO (Nifty / Bank Nifty)", "BFO": "BFO (Sensex)", "STK": "Stock F&O", "MCX": "MCX (other commodities)", "CDS": "Currency", "CRYPTO": "Crypto"}
    for k, v in (s_.get("margin_pct") or {}).items():
        out[f"margin % {plain.get(k) or config.MCX_GROUP_LABELS.get(k, k).split(' (')[0]}"] = v
    return out


class SettingsIn(BaseModel):
    margin_pct: dict
    commission_pct: Optional[float] = None
    commission_pct_forex: Optional[float] = None
    commission_pct_options: Optional[float] = None
    commission_flat: Optional[float] = None
    commission_pct_mcx: Optional[float] = None
    liq_charge_flat: Optional[float] = None
    liq_charge_pct_crypto: Optional[float] = None
    commission_pct_crypto: Optional[float] = None
    mcx_option_factor: Optional[float] = None
    liquidity_check: Optional[bool] = None
    max_spread_pct: Optional[float] = None
    stale_minutes: Optional[int] = None
    order_delay_sec: Optional[float] = None
    fresh_price_sec: Optional[float] = None
    order_gap_sec: Optional[float] = None
    fut_max_spread_pct: Optional[float] = None
    fut_max_trade_age_sec: Optional[float] = None
    market_slippage_pct: Optional[float] = None
    min_hold_sec: Optional[float] = None
    max_exchange_lag_sec: Optional[float] = None
    stock_fut_slippage_pct: Optional[float] = None
    fair_gap_pct: Optional[float] = None
    stock_fut_max_spread_pct: Optional[float] = None
    stock_fut_max_trade_age_sec: Optional[float] = None
    causal_wait_sec: Optional[float] = None


@app.post("/api/admin/settings")
def admin_set_settings(body: SettingsIn, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    _b = _settings_flat(admin, db)
    for ex, v in body.margin_pct.items():
        set_setting(db, f"margin_pct_{ex}", str(float(v)))
    if body.mcx_option_factor is not None:
        set_setting(db, "mcx_option_factor", str(min(1.0, max(0.3, float(body.mcx_option_factor)))))
    if body.commission_pct is not None:
        set_setting(db, "commission_pct", str(max(0.0, float(body.commission_pct))))
    if body.commission_pct_forex is not None:
        set_setting(db, "commission_pct_FOREX", str(max(0.0, float(body.commission_pct_forex))))
    if body.commission_pct_mcx is not None:
        set_setting(db, "commission_pct_MCX", str(max(0.0, min(5.0, float(body.commission_pct_mcx)))))
    if body.commission_pct_options is not None:
        set_setting(db, "commission_pct_options", str(max(0.0, min(5.0, float(body.commission_pct_options)))))
    if body.liq_charge_flat is not None:
        set_setting(db, "liq_charge_flat", str(max(0.0, min(10000.0, float(body.liq_charge_flat)))))
    if body.liq_charge_pct_crypto is not None:
        set_setting(db, "liq_charge_pct_CRYPTO", str(max(0.0, min(5.0, float(body.liq_charge_pct_crypto)))))
    if body.commission_flat is not None:
        set_setting(db, "commission_flat", str(max(0.0, min(1000.0, float(body.commission_flat)))))
    if body.commission_pct_crypto is not None:
        set_setting(db, "commission_pct_CRYPTO", str(max(0.0, min(5.0, float(body.commission_pct_crypto)))))
    if body.liquidity_check is not None:
        set_setting(db, "liquidity_check", "true" if body.liquidity_check else "false")
    if body.max_spread_pct is not None:
        set_setting(db, "max_spread_pct", str(float(body.max_spread_pct)))
    if body.stale_minutes is not None:
        set_setting(db, "stale_minutes", str(int(body.stale_minutes)))
    import math as _m
    for k_, (_env, _d, lo_, hi_) in engine.GUARD.items():
        v_ = getattr(body, k_)
        if v_ is not None and _m.isfinite(v_):
            set_setting(db, k_, str(max(lo_, min(hi_, float(v_)))))
    _note("Settings: " + (_diff(_b, _settings_flat(admin, db), _SETTING_NAMES) or "saved, nothing changed"))
    return {"ok": True}


@app.get("/api/admin/leaderboard")
def leaderboard(master: Optional[int] = None, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    rows = []
    for u in _listed(db, _book_users(db, master).all()):
        f = engine.funds(db, u)
        credited = sum(l.amount for l in db.query(Ledger).filter_by(user_id=u.id)
                       .filter(Ledger.kind.in_(["ADMIN_CREDIT", "ADMIN_DEBIT"])))
        allp = f["equity"] - credited + _weekly.settled_total(db, u)       # all weeks, finished and running
        rows.append({"username": u.username, "display_name": u.display_name, "credited": round(credited, 2),
                     "equity": f["equity"], "pnl": round(allp, 2),
                     "pnl_pct": round(allp / credited * 100, 2) if credited else 0})
    rows.sort(key=lambda r: -r["pnl"])
    return rows


# ---- performance reports & Excel export ---------------------------------------------------------
IST = timedelta(hours=5, minutes=30)


def _range(from_: Optional[str], to: Optional[str]):
    """IST calendar range -> UTC datetimes [start, end)."""
    today = (datetime.utcnow() + IST).date()
    try:
        f = date.fromisoformat(from_) if from_ else date(2000, 1, 1)
        t = date.fromisoformat(to) if to else today
    except ValueError:        # a date typed by hand in the address used to crash the report ("500")
        raise HTTPException(400, "Dates must look like 2026-11-30")
    try:
        start = datetime.combine(f, datetime.min.time()) - IST
        end = datetime.combine(t + timedelta(days=1), datetime.min.time()) - IST
    except OverflowError:     # the first or the last day the calendar knows (0001-01-01, 9999-12-31) crashed six addresses ("500")
        raise HTTPException(400, "Dates must look like 2026-11-30")
    return start, end, f, t


def _ist_date(dt: datetime) -> str:
    return (dt + IST).date().isoformat()


def build_report(db: Session, users: List[User], from_: Optional[str], to: Optional[str]) -> dict:
    start, end, f, t = _range(from_, to)
    out = {"from": f.isoformat(), "to": t.isoformat(), "users": [], "daily": {}}
    all_days = {}
    for u in users:
        trades = (db.query(Trade).filter(Trade.user_id == u.id, Trade.created_at >= start, Trade.created_at < end)
                  .order_by(Trade.created_at).all())
        closing = [x for x in trades if x.realised_pnl]
        wins = [x.realised_pnl for x in closing if x.realised_pnl > 0]
        losses = [x.realised_pnl for x in closing if x.realised_pnl < 0]
        comm_total = round(sum(x.commission or 0 for x in trades), 2)
        pnl = round(sum(x.realised_pnl for x in trades) - comm_total, 2)   # net of commission
        daily = {}
        for x in trades:
            d = _ist_date(x.created_at)
            v = (x.realised_pnl or 0) - (x.commission or 0)
            daily[d] = round(daily.get(d, 0) + v, 2)
            all_days[d] = round(all_days.get(d, 0) + v, 2)
        credited = sum(l.amount for l in db.query(Ledger).filter(Ledger.user_id == u.id, Ledger.kind.in_(["ADMIN_CREDIT", "ADMIN_DEBIT"])))
        funds = engine.funds(db, u)
        # open positions valued at a weekly cut-off inside this period (booked without a trade)
        valuation = round(sum(l.amount for l in db.query(Ledger).filter(Ledger.user_id == u.id, Ledger.kind == _weekly.VALUATION,
                                                                        Ledger.created_at >= start, Ledger.created_at < end)), 2)
        settled = _weekly.settled_total(db, u)          # sum of finished weeks' results
        overall = round(funds["equity"] - credited + settled, 2)
        from .engine import ist_now as _inow
        pp = _period_pnl(db, u, f, t, overall) if from_ else None
        # Result of the period WITH open positions: exact from the day-start records where they exist; all
        # time = everything since the start; otherwise closed trades + positions valued at a week close in
        # the period + what is open right now (exact for a week, since every week starts from zero).
        _today = _inow().date()
        _settled = (get_setting(db, "week_closed") or "") >= _weekly.week_end_of(_today).isoformat()   # this week's cut-off has already run
        if from_ and f == _today - timedelta(days=_today.weekday()) and t >= _today and not _settled:
            total = round(funds["equity"] - credited, 2)        # the running week: exactly the week's result so far
        else:
            total = pp if pp is not None else (overall if not from_ else
                                               round(pnl + valuation + (funds["unrealised"] if t >= _today else 0.0), 2))
        out["users"].append({
            "total_pnl": total, "open_pnl": round(total - pnl, 2),
            "valuation": valuation, "settled_total": settled, "week_pnl": round(funds["equity"] - credited, 2),
            "id": u.id, "username": u.username, "display_name": u.display_name, "deleted": bool(u.deleted_at),
            "trades": len(trades), "closing_trades": len(closing), "wins": len(wins), "losses": len(losses),
            "win_rate": round(len(wins) / len(closing) * 100, 1) if closing else None,
            "gross_profit": round(sum(wins), 2), "gross_loss": round(sum(losses), 2), "commission": comm_total, "net_pnl": pnl,
            "best": round(max(wins), 2) if wins else 0, "worst": round(min(losses), 2) if losses else 0,
            "avg_win": round(sum(wins) / len(wins), 2) if wins else 0, "avg_loss": round(sum(losses) / len(losses), 2) if losses else 0,
            "profit_factor": round(sum(wins) / abs(sum(losses)), 2) if losses else None,
            "allocated": round(credited, 2), "equity": funds["equity"], "overall_pnl": round(funds["equity"] - credited + settled, 2),
            "period_pnl": _period_pnl(db, u, f, t, round(funds["equity"] - credited + settled, 2)) if from_ else None,
            "daily": dict(sorted(daily.items())),
        })
    out["daily"] = dict(sorted(all_days.items()))
    return out


@app.get("/api/admin/report")
def admin_report(from_: Optional[str] = Query(None, alias="from"), to: Optional[str] = None, user_id: Optional[int] = None,
                 master: Optional[int] = None, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    q = _book_users(db, master)
    if user_id:
        q = q.filter_by(id=user_id)
    return build_report(db, _listed(db, q.order_by(User.id).all()), from_, to)


@app.get("/api/report")
def my_report(from_: Optional[str] = Query(None, alias="from"), to: Optional[str] = None,
              user: User = Depends(current_user), db: Session = Depends(get_db)):
    return build_report(db, [user], from_, to)


def _weekly_rows(db, users, start=None, end=None) -> list:
    """Finished weeks whose cut-off falls in [start, end) for these users, oldest first, then the running week
    if the range reaches now. Each item: (week_end, final, row dict)."""
    ids = {u.id: u for u in users}
    out = []
    q = db.query(_weekly.WeekSettlement).filter(_weekly.WeekSettlement.user_id.in_(list(ids) or [0]))
    for r in q.order_by(_weekly.WeekSettlement.week_end, _weekly.WeekSettlement.user_id).all():
        cut = _weekly.cutoff_utc(date.fromisoformat(r.week_end))      # the week's own Sunday, even if it was closed late
        if (start is not None and cut < start) or (end is not None and cut >= end):
            continue
        row = _weekly.row_dict(db, r, ids[r.user_id])
        if _weekly.shown(row):          # a deleted account: only the weeks it did something in, as on the Weekly Settlement tab
            out.append((r.week_end, True, row))
    if end is None or end > datetime.utcnow():
        for u in users:
            row = _weekly.running_row(engine, db, u)
            if _weekly.shown(row):
                out.append((row["week_end"], False, row))
    return out


def _weekly_sheet(wb, db, users, start, end, many: bool):
    """Sheet 'Weekly Settlement': one line per user per week. Week Result = Closed Trades + Open Positions At
    Week Close - Commission; after the cut-off the coins are back to Allocated."""
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    ws = wb.create_sheet("Weekly Settlement")
    ws.append(["limeFX — Weekly Settlement"]); ws["A1"].font = Font(bold=True, size=14, color="0B172E")
    ws.append(["Week = Monday to Sunday. Cut-off: Sunday 11:59 pm. Week Result = Closed Trades + Open Positions At Week Close − Commission. "
               "Open positions are not squared off: they are valued at the week-close price and carried forward at it."]); ws["A2"].font = Font(color="6B7280")
    ws.append([])
    heads = ["Week", "Status"] + (["User"] if many else []) + ["Closed Trades", "Open Positions At Week Close", "Commission", "Week Result",
                                                                 "Of Which Crypto", "Of Which Other Markets", "Coins After Settlement", "Positions Carried Forward", "Note"]
    ws.append(heads)
    for c in ws[4]:
        c.font = Font(bold=True, color="FFFFFF"); c.fill = PatternFill("solid", fgColor="0B172E"); c.alignment = Alignment(horizontal="center")
    rows = _weekly_rows(db, users, start, end)
    money = '#,##0.00;[Red]-#,##0.00'
    cur = None; first = 5; tfill = PatternFill("solid", fgColor="ECFCCB")
    def total_line(a, b, label):
        r = ws.max_row + 1
        ws.cell(r, 1, label); m0 = 3 + (1 if many else 0)
        for col in range(m0, m0 + 6):
            L = get_column_letter(col); ws.cell(r, col, f"=SUM({L}{a}:{L}{b})")
        for c in ws[r]:
            c.font = Font(bold=True); c.fill = tfill
    for we, final, r in rows:
        if many and cur is not None and we != cur:
            total_line(first, ws.max_row, f"TOTAL {_weekly.week_label(date.fromisoformat(cur))}"); first = ws.max_row + 1
        cur = we
        crypto = round(r["closed_crypto"] + r["valuation_crypto"] - r["commission_crypto"], 2)
        note = ("" if final else "week in progress: open positions valued right now") + ("" if r["exact"] else "cut-off ran late") \
            + (f"{' · ' if not final or not r['exact'] else ''}{r['unpriced']} position(s) had no price and were left as they were" if r["unpriced"] else "") \
            + (f" · other {r['other']:+,.2f}" if r["other"] else "")
        ws.append([_weekly.week_label(date.fromisoformat(we)), "FINAL" if final else "PROVISIONAL"] + ([r["display_name"] + (" (deleted)" if r.get("deleted") else "")] if many else [])
                  + [r["closed"], r["valuation"], -r["commission"], r["result"], crypto, round(r["result"] - crypto, 2),
                     r["allocated"], r["carried"], note])
    if many and cur is not None:
        total_line(first, ws.max_row, f"TOTAL {_weekly.week_label(date.fromisoformat(cur))}")
    m0 = 3 + (1 if many else 0)
    for row in ws.iter_rows(min_row=5, max_row=ws.max_row):
        for c in row:
            if m0 <= c.column <= m0 + 6:
                c.number_format = money; c.alignment = Alignment(horizontal="right")
    for i, h in enumerate(heads, 1):
        ws.column_dimensions[get_column_letter(i)].width = max(14, min(46, len(h) + 4))
    ws.column_dimensions[get_column_letter(len(heads))].width = 60
    ws.freeze_panes = "A5"
    return ws


def build_xlsx(db: Session, users: List[User], from_: Optional[str], to: Optional[str], only: Optional[str] = None) -> bytes:
    """only: None = everything; 'orderbook' | 'pnl' | 'ledger' = one standalone statement.
    (Legacy comma lists like 'orders,trades' are mapped onto these.)

    Every sheet uses the same words, in the same order, as the screens:
    Allocated, Available Balance, Margin Used, Unrealised, Realised, P&L, Commission, Net P&L, Net Balance."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    if only:
        o = only.lower()
        only = "orderbook" if "order" in o else "ledger" if "ledger" in o else "pnl"
    rep = build_report(db, users, from_, to)
    start, end, f, t = _range(from_, to)
    period = "All Time" if not from_ else (rep["from"] if rep["from"] == rep["to"] else f"{rep['from']} to {rep['to']}")
    who = users[0].display_name if len(users) == 1 else f"All Users ({len(users)})"
    gen = (datetime.utcnow() + IST).strftime("%d %b %Y, %H:%M IST")
    wb = Workbook()
    hdr_font = Font(bold=True, color="FFFFFF"); hdr_fill = PatternFill("solid", fgColor="0B172E")
    title_font = Font(bold=True, size=14, color="0B172E"); bold = Font(bold=True); grey = Font(color="6B7280")
    tot_fill = PatternFill("solid", fgColor="ECFCCB")
    MONEY = '#,##0.00;[Red]-#,##0.00'

    def sheet(title, headers, rows, money_cols=(), statement=None, totals=None, summary=None, int_cols=()):
        """One statement: title, who / period / generated, an optional one-line summary, then the table.
        Text is left-aligned, numbers right-aligned, column widths follow the content."""
        ws = wb.active if wb.active.title == "Sheet" else wb.create_sheet(title)
        ws.title = title
        ws.append([f"limeFX — {statement or title}"]); ws["A1"].font = title_font
        ws.append([f"User: {who}   ·   Period: {period}   ·   Generated: {gen}"]); ws["A2"].font = grey
        ws.append([summary or ""]); ws["A3"].font = bold
        ws.append([])
        top = 5
        ws.append(headers)
        for c in ws[top]:
            c.font = hdr_font; c.fill = hdr_fill; c.alignment = Alignment(horizontal="center", vertical="center")
        for r in rows:
            ws.append(r)
        last_data = ws.max_row
        if totals:
            ws.append(totals)
            for c in ws[ws.max_row]: c.font = bold; c.fill = tot_fill
        for i, h in enumerate(headers, 1):
            L = get_column_letter(i)
            numeric = i in money_cols or i in int_cols
            width = len(str(h))
            for (cell,) in ws.iter_rows(min_row=top + 1, max_row=ws.max_row, min_col=i, max_col=i):
                v = cell.value
                if v is None:
                    continue
                if i in money_cols and isinstance(v, (int, float)):
                    cell.number_format = MONEY; width = max(width, len(f"{v:,.2f}") + 1)
                else:
                    width = max(width, len(str(v)))
                cell.alignment = Alignment(horizontal="right" if (numeric and isinstance(v, (int, float))) else "left", vertical="top")
            ws.column_dimensions[L].width = max(10, min(60, width + 3))
        ws.freeze_panes = f"A{top + 1}"
        return ws

    uid2name = {u.id: u.display_name for u in users}
    ids = [u.id for u in users]
    many = len(users) != 1
    tcol = ["User"] if many else []
    tval = (lambda uid: [uid2name.get(uid, "")]) if many else (lambda uid: [])
    sh = lambda n: n + (1 if many else 0)   # column shift when the User column is present
    sg = lambda v: f"{v:+,.2f}" if round(v, 2) else "0.00"

    # ---- Order Book -----------------------------------------------------------------------------
    if only in (None, "orderbook"):
        orders = db.query(Order).filter(Order.user_id.in_(ids), Order.created_at >= start, Order.created_at < end).order_by(Order.created_at, Order.id).all()
        cnt = lambda st: sum(1 for o in orders if o.status == st)
        sheet("Order Book", ["Date", "Time (IST)"] + tcol + ["Contract", "Side", "Type", "Lots", "Qty", "Limit Price", "Trigger Price", "Fill Price", "Status", "Note"],
              [[_ist_date(o.created_at), (o.created_at + IST).strftime("%H:%M:%S")] + tval(o.user_id) + [o.symbol, o.side, o.order_type,
                o.lots, o.qty, o.limit_price, o.trigger_price, o.fill_price, o.status,
                " · ".join(x for x in (engine.public_reason(o.reason), o.carry_note) if x)] for o in orders],
              money_cols=(sh(8), sh(9), sh(10)), int_cols=(sh(6), sh(7)), statement="Order Book",
              summary=f"Orders {len(orders)}   ·   Filled {cnt('FILLED')}   ·   Open {cnt('OPEN')}   ·   Rejected {cnt('REJECTED')}   ·   Cancelled {cnt('CANCELLED')}")
    # ---- P&L Statement --------------------------------------------------------------------------
    if only in (None, "pnl"):
        trades = db.query(Trade).filter(Trade.user_id.in_(ids), Trade.created_at >= start, Trade.created_at < end).order_by(Trade.created_at, Trade.id).all()
        cm = round(sum(x.commission or 0 for x in trades), 2)
        real = round(sum(x.realised_pnl or 0 for x in trades), 2)
        net = round(real - cm, 2)
        # trades the system made itself (auto square-off / margin call) are marked as liquidated
        t_orders = {o.id: o for o in db.query(Order).filter(Order.id.in_([x.order_id for x in trades if x.order_id])).all()} if trades else {}
        liq_orders = {i for i, o in t_orders.items() if (o.reason or "").startswith(("Auto square-off", "Liquidated"))}
        def tnote(x):
            o = t_orders.get(x.order_id)
            return " · ".join(v for v in ("Liquidated by system" if x.order_id in liq_orders else "", (o.carry_note or "") if o else "") if v)
        prow = [(x.created_at, x.id, [_ist_date(x.created_at), (x.created_at + IST).strftime("%H:%M:%S")] + tval(x.user_id) + [x.symbol, x.exchange,
                 x.side, x.qty, x.price, round(x.price * x.qty, 2), x.realised_pnl or 0, 0, -(x.commission or 0), round((x.realised_pnl or 0) - (x.commission or 0), 2),
                 tnote(x)]) for x in trades]
        # open positions valued at a weekly cut-off: booked without a trade, shown as their own lines
        vals = db.query(Ledger).filter(Ledger.user_id.in_(ids), Ledger.kind == _weekly.VALUATION, Ledger.created_at >= start, Ledger.created_at < end).order_by(Ledger.created_at, Ledger.id).all()
        val_total = round(sum(l.amount for l in vals), 2)
        prow += [(l.created_at, 10 ** 12 + l.id, [_ist_date(l.created_at), (l.created_at + IST).strftime("%H:%M:%S")] + tval(l.user_id) + [(l.note or "").split(" valued at")[0], "",
                  "WEEK CLOSE", "", "", "", 0, l.amount, 0, l.amount, "Open position valued at the week-close price and carried forward: " + (l.note or "")]) for l in vals]
        prow.sort(key=lambda r: (r[0], r[1]))
        # Net P&L of the period = Realised (closed trades) + Unrealised (open positions) − Commission: the
        # settlement figure, the same number as the Weekly Settlement tab and the Performance tab.
        open_all = round(sum(u["open_pnl"] for u in rep["users"]), 2)
        total_all = round(sum(u["total_pnl"] for u in rep["users"]), 2)
        now_ist = datetime.utcnow() + IST
        for u in rep["users"]:
            still = round(u["open_pnl"] - u["valuation"], 2)          # what is not already a WEEK CLOSE line above
            if still:
                prow.append((datetime.max, u["id"], [_ist_date(datetime.utcnow()), now_ist.strftime("%H:%M:%S")] + tval(u["id"]) + [
                    "OPEN POSITIONS", "", "OPEN", "", "", "", 0, still, 0, still,
                    "Unrealised P&L on positions still open, valued at the live price (closing price while the market is shut). Details in the Open Positions sheet."]))
        sheet("P&L Statement", ["Date", "Time (IST)"] + tcol + ["Contract", "Exchange", "Side", "Qty", "Price", "Value", "Realised", "Unrealised", "Commission", "Net P&L", "Note"],
              [r[2] for r in prow],
              money_cols=(sh(7), sh(8), sh(9), sh(10), sh(11), sh(12)), int_cols=(sh(6),), statement="P&L Statement",
              summary=(f"NET P&L (SETTLEMENT) {sg(total_all)}   =   Realised (Closed Trades) {sg(real)}   +   Unrealised (Open Positions) {sg(open_all)}   −   Commission {cm:,.2f}"
                       f"      ·   Trades {len(trades)}"),
              totals=["NET P&L (SETTLEMENT)"] + [""] * (sh(8) - 1) + [real, open_all, -cm, total_all])
        # the same figures per user, in the order the screens use, then how the account stands now
        sheet("Summary", ["User", "Username", "Realised", "Unrealised (Open Positions)", "Commission", "Net P&L (Settlement)", "Net P&L (Closed Trades)",
                          "Trades", "Closing Trades", "Wins", "Losses", "Win Rate %",
                          "Best Trade", "Worst Trade", "Avg Win", "Avg Loss", "Profit Factor", "Allocated", "Net Balance", "Net P&L (This Week)", "Net P&L (All Time)"],
              [[u["display_name"] + (" (deleted)" if u.get("deleted") else ""), _plain_name(u["username"]), round(u["gross_profit"] + u["gross_loss"], 2), u["open_pnl"], -u["commission"], u["total_pnl"], u["net_pnl"],
                u["trades"], u["closing_trades"],
                u["wins"], u["losses"], u["win_rate"], u["best"], u["worst"], u["avg_win"], u["avg_loss"], u["profit_factor"],
                u["allocated"], u["equity"], u["week_pnl"], u["overall_pnl"]] for u in rep["users"]],
              money_cols=(3, 4, 5, 6, 7, 13, 14, 15, 16, 18, 19, 20, 21), int_cols=(8, 9, 10, 11, 12, 17), statement="Summary",
              summary=("Net P&L (Settlement) = Realised + Unrealised (Open Positions) − Commission for the period: the figure the week is settled at. Realised and Net P&L (Closed Trades) "
                       "count closed trades only. Unrealised is the open positions: valued at the week-close price for a finished week, at the live or closing price for the running week. "
                       "Allocated, Net Balance and Net P&L (This Week) are as of now; Net Balance = Allocated + Net P&L (This Week). Net P&L (All Time) adds every finished week."),
              totals=(["TOTAL", "", real, open_all, -cm, total_all, net, len(trades)] + [""] * 9 + [round(sum(u["allocated"] for u in rep["users"]), 2),
                      round(sum(u["equity"] for u in rep["users"]), 2), round(sum(u["week_pnl"] for u in rep["users"]), 2), round(sum(u["overall_pnl"] for u in rep["users"]), 2)]) if many else None)
        days = sorted({d for u in rep["users"] for d in u["daily"]})
        cum = 0; rows = []
        for d in days:
            v = rep["daily"].get(d, 0); cum = round(cum + v, 2)
            rows.append([d] + ([u["daily"].get(d, 0) for u in rep["users"]] if many else []) + [v, cum])
        ncol = (len(rep["users"]) if many else 0) + 3
        sheet("Daily Net P&L", ["Date"] + ([u["display_name"] for u in rep["users"]] if many else []) + ["Net P&L (Closed Trades)", "Cumulative Net P&L (Closed Trades)"], rows,
              money_cols=tuple(range(2, ncol + 1)), statement="Daily Net P&L",
              summary="Net P&L per day = Realised − Commission on that day's closed trades. Open positions are not included — they land here on the day they close.")
        _weekly_sheet(wb, db, users, start if from_ else None, end if to else None, many)
        if end > datetime.utcnow():
            prow = []
            for p in db.query(Position).filter(Position.user_id.in_(ids), Position.is_closed == False).order_by(Position.user_id, Position.id).all():   # noqa: E712
                if not p.qty:
                    continue
                d = engine.position_dict(p)
                prow.append(tval(p.user_id) + [p.symbol, p.exchange, "BUY" if p.qty > 0 else "SELL", abs(d["lots"]), abs(p.qty),
                                               d["entry_avg"] if d["carried_week"] else d["avg_price"], d["avg_price"] if d["carried_week"] else None,
                                               d["carried_week"] or "", d["mark"], d["settled_earlier"], d["unrealised"], d["total_since_entry"], d["margin"]])
            sheet("Open Positions", tcol + ["Contract", "Exchange", "Side", "Lots", "Qty", "Original Avg", "Carried At", "Carried From Week Ending", "Now",
                                            "Settled Earlier", "This Week", "Total Since Entry", "Margin"], prow,
                  money_cols=(sh(6), sh(7), sh(9), sh(10), sh(11), sh(12), sh(13)), int_cols=(sh(4), sh(5)), statement="Open Positions (As Of Now)",
                  summary="A position carried over a weekly cut-off shows the price it is carried at, what earlier weeks already settled on it, this week so far, and the total since the original average. Settled Earlier + This Week = Total Since Entry.",
                  totals=["TOTAL"] + [""] * (sh(9) - 1) + [round(sum(r[sh(10) - 1] or 0 for r in prow), 2), round(sum(r[sh(11) - 1] or 0 for r in prow), 2),
                                                             round(sum(r[sh(12) - 1] or 0 for r in prow), 2), round(sum(r[sh(13) - 1] or 0 for r in prow), 2)])
    # ---- Ledger Statement -----------------------------------------------------------------------
    if only in (None, "ledger"):
        kinds = {"ADMIN_CREDIT": "Coins Added", "ADMIN_DEBIT": "Coins Removed", "REALISED_PNL": "Realised",
                 "EXPIRY_SETTLEMENT": "Expiry Settlement", "LOT_SIZE_CORRECTION": "Lot Size Correction", "COMMISSION": "Commission",
                 "LIQUIDATION": "Margin Call", "WEEKLY_VALUATION": "Weekly Valuation", "WEEKLY_SETTLEMENT": "Weekly Settlement"}
        led = db.query(Ledger).filter(Ledger.user_id.in_(ids), Ledger.created_at >= start, Ledger.created_at < end).order_by(Ledger.created_at, Ledger.id).all()
        rows = []; opening = None
        if not many:
            prev = db.query(Ledger).filter(Ledger.user_id == ids[0], Ledger.created_at < start).order_by(Ledger.created_at.desc(), Ledger.id.desc()).first()
            opening = prev.balance_after if prev else 0
            rows.append([rep["from"] if from_ else "", "", "Opening Balance", "", opening, ""])
        rows += [[_ist_date(l.created_at), (l.created_at + IST).strftime("%H:%M:%S")] + tval(l.user_id) + [
                  "Auto Square-off Charge" if (l.note or "").startswith("Auto square-off charge") else "Auto Square-off" if (l.note or "").startswith("Auto square-off") else kinds.get(l.kind, l.kind),
                  l.amount, l.balance_after, l.note] for l in led]
        cr = round(sum(l.amount for l in led if l.kind == "ADMIN_CREDIT"), 2); dr = round(sum(l.amount for l in led if l.kind == "ADMIN_DEBIT"), 2)
        # Realised = closed trades, as on every other sheet. The weekly valuation of positions still open is not a
        # closed trade and is already inside "Unrealised (Open Positions)" below: counted here as well, the three
        # parts of this line did not add up to its NET P&L for any period holding a cut-off with carried positions.
        pnl = round(sum(l.amount for l in led if l.kind not in ("ADMIN_CREDIT", "ADMIN_DEBIT", "COMMISSION", "WEEKLY_SETTLEMENT", "WEEKLY_VALUATION")), 2)
        cmm = round(sum(l.amount for l in led if l.kind == "COMMISSION"), 2)
        wset = round(sum(l.amount for l in led if l.kind == "WEEKLY_SETTLEMENT"), 2)
        closing = (led[-1].balance_after if led else opening) if not many else None
        _open = round(sum(u["open_pnl"] for u in rep["users"]), 2); _tot = round(sum(u["total_pnl"] for u in rep["users"]), 2)
        summ = (f"Entries {len(led)}   ·   Coins Added {sg(cr)}   ·   Coins Removed {sg(dr)}   ·   Realised {sg(pnl)}   ·   Commission {sg(cmm)}   ·   Net P&L (Closed Trades) {sg(round(pnl + cmm, 2))}"
                f"   ·   Unrealised (Open Positions) {sg(_open)}   ·   NET P&L (SETTLEMENT) {sg(_tot)}"
                + (f"   ·   Weekly Settlements {sg(wset)} (coins put back or taken out to return to Allocated)" if wset else ""))
        sheet("Ledger Statement", ["Date", "Time (IST)"] + tcol + ["Type", "Amount", "Balance After", "Note"], rows, money_cols=(sh(4), sh(5)),
              statement="Ledger Statement", summary=summ,
              totals=(["", "", "Closing Balance", "", closing, ""] if not many else None))
    buf = io.BytesIO(); wb.save(buf); return buf.getvalue()


def _stmt_tag(sheets: Optional[str]) -> str:
    if not sheets:
        return "AllStatements"
    s = sheets.lower()
    return "OrderBook" if "order" in s else "Ledger" if "ledger" in s else "PnL"


def _xlsx_response(data: bytes, name: str):
    return StreamingResponse(io.BytesIO(data), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _admin_rows(db):
    """One row per user with the reconciliation columns the master table shows."""
    rows = []
    for u in _listed(db, _book_users(db).order_by(User.id).all()):
        f = engine.funds(db, u)
        led = db.query(Ledger).filter_by(user_id=u.id).all()
        alloc = sum(l.amount for l in led if l.kind in ("ADMIN_CREDIT", "ADMIN_DEBIT"))
        # the week in progress: everything since the last weekly settlement brought the coins back to Allocated
        cut = _weekly.last_cutoff(db, u)
        comm = round(sum(t.commission or 0.0 for t in db.query(Trade).filter(Trade.user_id == u.id).filter(*([Trade.created_at > cut] if cut else []))), 2)
        realised = round(f["balance"] - alloc + comm, 2) + 0.0     # to the paisa; "+ 0.0" so no closed trades reads 0, never -0.00
        rows.append({"name": u.display_name, "username": u.username, "status": "deleted" if u.deleted_at else "active" if u.is_active else "frozen",
                     "settled_total": _weekly.settled_total(db, u),
                     "allocated": alloc, "exposure": f["used_margin"], "available": f["available"], "unrealised": f["unrealised"],
                     "realised": realised, "commission": comm, "net_balance": f["equity"], "net_pnl": f["equity"] - alloc,
                     "open_positions": db.query(Position).filter_by(user_id=u.id, is_closed=False).count(),
                     "trades": db.query(Trade).filter_by(user_id=u.id).count()})
    return rows


@app.get("/api/admin/summary.xlsx")
def admin_summary_xlsx(admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    """The Master panel as a sheet: the Dashboard row (our side) on top, the user table under it, the
    same columns in the same order as the screen."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    rows = _admin_rows(db)
    now = (datetime.utcnow() + timedelta(hours=5, minutes=30))
    wb = Workbook(); ws = wb.active; ws.title = "Master Summary"
    cols = ["User", "Username", "Status", "Allocated", "Available Balance", "Margin Used", "Unrealised", "Realised", "P&L",
            "Commission", "Net P&L", "Net Balance", "Open Pos", "Trades"]
    hfont = Font(bold=True, color="FFFFFF"); hfill = PatternFill("solid", fgColor="0B172E"); bold = Font(bold=True)
    tfill = PatternFill("solid", fgColor="ECFCCB")
    money = '"₹"#,##0.00;[Red]-"₹"#,##0.00'

    def header(r):
        for i, h in enumerate(cols, 1):
            c = ws.cell(r, i, h); c.font = hfont; c.fill = hfill; c.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[r].height = 22

    ws["A1"] = "limeFX — Master Summary"; ws["A1"].font = Font(bold=True, size=14, color="0B172E")
    wk_end = _weekly.week_end_of(now.date())
    n_gone = len([r for r in rows if r["status"] == "deleted"])
    ws["A2"] = (f"Generated: {now.strftime('%d %b %Y, %I:%M %p')} IST   ·   This Week ({_weekly.week_label(wk_end)}, running)   ·   {len(rows) - n_gone} Users"
                + (f" ({n_gone} deleted, records kept)" if n_gone else "")
                + "   ·   Earlier weeks are on the Weekly Settlement sheet"); ws["A2"].font = Font(color="6B7280")
    DASH_H, DASH_V, USERS_T, USERS_H = 4, 5, 7, 8
    first = USERS_H + 1; n = len(rows); last = first + n - 1; tot = last + 1
    # ---- users (their side) ----
    ws.cell(USERS_T, 1, "Users (Their Side)").font = bold
    header(USERS_H)
    for k, r in enumerate(rows):
        i = first + k
        for c, v in enumerate([r["name"], _plain_name(r["username"]), r["status"], r["allocated"], r["available"], r["exposure"], r["unrealised"], r["realised"],
                               f"=G{i}+H{i}", -r["commission"], f"=I{i}+J{i}", r["net_balance"], r["open_positions"], r["trades"]], 1):
            ws.cell(i, c, v)
    ws.cell(tot, 1, "TOTAL")
    for col in range(4, 15):
        L = get_column_letter(col)
        ws.cell(tot, col, f"=SUM({L}{first}:{L}{last})" if n else 0)
    for c in ws[tot]:
        c.font = bold; c.fill = tfill
    # ---- dashboard (our side): the totals with the P&L signs turned round ----
    ws.cell(DASH_H - 1, 1, "Dashboard (Our Side)").font = bold
    header(DASH_H)
    for i in (1, 2, 3):
        ws.cell(DASH_H, i, "").fill = hfill
    ws.cell(DASH_V, 1, "Dashboard").font = bold
    for col in range(4, 15):
        L = get_column_letter(col)
        flip = col in (7, 8, 9, 10, 11)          # Unrealised, Realised, P&L, Commission, Net P&L are the opposite for us
        ws.cell(DASH_V, col, f"={'-' if flip else ''}{L}{tot}").font = bold
    for c in ws[DASH_V]:
        c.fill = tfill
    # ---- check column ----
    ws.cell(USERS_H, 16, "Check (Should Be 0)").font = bold
    for i in range(first, last + 1):
        ws.cell(i, 16, f"=ROUND(D{i}+K{i}-L{i},2)").number_format = money
    # ---- formats and alignment ----
    for r in [DASH_V] + list(range(first, tot + 1)):
        for col in range(4, 13):
            c = ws.cell(r, col); c.number_format = money; c.alignment = Alignment(horizontal="right")
        for col in (13, 14):
            ws.cell(r, col).alignment = Alignment(horizontal="right")
        for col in (1, 2, 3):
            ws.cell(r, col).alignment = Alignment(horizontal="left")
    for i, w in enumerate([24, 14, 10, 17, 19, 17, 16, 16, 16, 15, 16, 18, 10, 9, 2, 20], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = f"B{USERS_H + 1}"
    # ---- how to read it ----
    w2 = wb.create_sheet("How It Adds Up")
    lines = [["limeFX — How It Adds Up", ""], ["", ""],
             ["Allocated", "Coins given to the user (added minus removed)."],
             ["Available Balance", "What the user can still trade with."],
             ["Margin Used", "Margin blocked by open positions and pending orders."],
             ["Unrealised", "Open positions valued at the price they could exit at right now."],
             ["Realised", "Profit or loss booked on trades closed this week, before commission. A position carried over from last week is measured from last week's closing price."],
             ["P&L", "Unrealised + Realised."],
             ["Commission", "Charged on every buy and sell: a percentage of the traded value (of the premium for options), plus the flat fee per order where one is set. Negative for the user, positive for us."],
             ["Net P&L", "P&L + Commission (commission is negative for the user)."],
             ["Net Balance", "Allocated + Net P&L. What the account is worth now."],
             ["Weekly Settlement", "Every Sunday at 11:59 pm each open position is valued at the closing price and carried forward at that price, the week's result is settled, and coins go back to Allocated. So this sheet shows the week in progress; finished weeks are on the Weekly Settlement sheet."],
             ["", ""],
             ["Dashboard (Our Side)", "The TOTAL row with Unrealised, Realised, P&L, Commission and Net P&L turned round: what users lose, we gain."],
             ["Check (Should Be 0)", "Allocated + Net P&L − Net Balance for each user."]]
    for l in lines:
        w2.append(l)
    w2["A1"].font = Font(bold=True, size=13)
    for i in range(3, 16):
        w2.cell(i, 1).font = Font(bold=True)
    w2.column_dimensions["A"].width = 24; w2.column_dimensions["B"].width = 110
    _weekly_sheet(wb, db, [u for u in _weekly.accounts(db) if not u.is_admin and not u.master_id], None, None, many=True)
    buf = io.BytesIO(); wb.save(buf)
    return _xlsx_response(buf.getvalue(), f"limefx_master_summary_{now.strftime('%Y-%m-%d')}.xlsx")


@app.get("/api/admin/export.xlsx")
def admin_export(from_: Optional[str] = Query(None, alias="from"), to: Optional[str] = None, user_id: Optional[int] = None,
                 sheets: Optional[str] = None, master: Optional[int] = None, admin: User = Depends(current_admin), db: Session = Depends(get_db)):
    q = _book_users(db, master)
    if user_id:
        q = q.filter_by(id=user_id)
    users = _listed(db, q.order_by(User.id).all())
    rep_name = f"limefx_{(_plain_name(users[0].username) if user_id and users else 'all')}_{_stmt_tag(sheets)}_{from_ or 'start'}_to_{to or 'today'}.xlsx"
    return _xlsx_response(build_xlsx(db, users, from_, to, sheets), rep_name)


@app.get("/api/export.xlsx")
def my_export(from_: Optional[str] = Query(None, alias="from"), to: Optional[str] = None, sheets: Optional[str] = None,
              user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _xlsx_response(build_xlsx(db, [user], from_, to, sheets), f"limefx_{user.username}_{_stmt_tag(sheets)}_{from_ or 'start'}_to_{to or 'today'}.xlsx")


# ---- Pulse (public): gainers / losers / most traded ---------------------------------------------
from .pulse import Pulse
pulse = Pulse(feed)


@app.get("/api/public/pulse")
def public_pulse(period: str = "today", kind: str = "all"):
    if period not in ("today", "week", "month"):
        period = "today"
    if kind not in ("all", "index", "stock", "mcx", "currency", "crypto", "forex", "global"):
        kind = "all"
    return pulse.snapshot(period, kind)


# ---- feed control (master) ----------------------------------------------------------------------
@app.post("/api/admin/feed/disconnect")
def feed_disconnect(admin: User = Depends(current_admin)):
    if not hasattr(feed, "disconnect"):
        raise HTTPException(400, "Not available for this feed")
    feed.disconnect()
    _note("Price feed of the Indian markets disconnected")
    log.info("live feed disconnected by master %s", admin.username)
    return feed.status()


@app.post("/api/admin/feed/crypto/disconnect")
def crypto_disconnect(admin: User = Depends(current_admin)):
    if not crypto:
        raise HTTPException(400, "Crypto feed is not enabled")
    crypto.disconnect()
    _note("Crypto price feed disconnected")
    log.info("crypto feed disconnected by master %s", admin.username)
    return crypto.status()


@app.post("/api/admin/feed/crypto/reconnect")
def crypto_reconnect(admin: User = Depends(current_admin)):
    if not crypto:
        raise HTTPException(400, "Crypto feed is not enabled")
    crypto.reconnect()
    _note("Crypto price feed reconnected from scratch")
    log.info("crypto feed reconnect by master %s", admin.username)
    # wait (up to 20 s) to tell the Master plainly whether prices are really arriving again
    t0 = time.time()
    while time.time() - t0 < 20:
        time.sleep(1)
        d = crypto.last_data_secs()
        if crypto.connected and d is not None and d < 3 and time.time() - t0 > 4:
            break
    st = crypto.status()
    d = crypto.last_data_secs()
    st["result"] = ("Connected: crypto prices are arriving again." if crypto.connected and d is not None and d < 5 else
                    "Not connected yet. The site keeps trying by itself. " + (f"Last drop: {st['drops'][0]['why']}" if st.get("drops") else st.get("message", "")))
    return st


class ForexTokenIn(BaseModel):
    token: str
    refresh_token: Optional[str] = None


@app.post("/api/admin/feed/forex/token")
def forex_token(body: ForexTokenIn, admin: User = Depends(current_admin)):
    """Master pastes the cTrader access token (from openapi.ctrader.com → Sandbox → Get token, or the OAuth flow)."""
    if not forex:
        raise HTTPException(400, "Forex feed is not configured (set PT_CTRADER_CLIENT_ID/SECRET)")
    t = body.token.strip()
    if t.startswith("http"):
        from urllib.parse import urlparse, parse_qs
        q = parse_qs(urlparse(t).query)
        t = (q.get("code") or q.get("access_token") or [""])[0]
    if not t:
        raise HTTPException(400, "No token found")
    forex.save_token(t, (body.refresh_token or "").strip() or None)
    forex.reconnect()
    _note("Forex / Global price feed: new access key saved, reconnecting")     # never the key
    log.info("forex token set by master %s", admin.username)
    return forex.status()


@app.get("/api/admin/feed/forex/symbols")
def admin_forex_symbols(admin: User = Depends(current_admin)):
    """Everything the connected forex account lists (not just what limefx offers) — for deciding what to add."""
    return getattr(forex, "all_symbols", []) if forex else []


@app.get("/api/admin/feed/forex/probe")
async def admin_forex_probe(names: str, admin: User = Depends(current_admin)):
    if not forex or not forex.connected:
        raise HTTPException(400, "Forex feed is not connected")
    return await forex.probe([n.strip() for n in names.split(",") if n.strip()][:25])


@app.get("/api/admin/feed/forex/global-check")
def admin_global_check(admin: User = Depends(current_admin)):
    """Every Global contract with the currency it is priced in, the rupee rate used and what one lot is worth — for checking conversions."""
    if not forex:
        return []
    out = []
    for tok, ins in forex.items.items():
        if ins.segment != "GLOBAL-SPOT":
            continue
        m = forex.meta.get(tok, {}); px = feed.ltp(tok); vf = forex.value_factor(ins); is_open, opens = forex.market_open(tok)
        out.append({"symbol": ins.symbol, "title": m.get("title"), "quote": m.get("quote"), "inr_per_quote": round(forex.quote_to_inr(m.get("quote", "USD")) or 0, 4),
                    "price": px, "lot": ins.lot_size, "one_lot_inr": round((px or 0) * ins.lot_size * vf, 2), "max_leverage": m.get("leverage"),
                    "open": is_open, "reopens": opens, "tick_age": feed.tick_age(tok)})
    return sorted(out, key=lambda x: x["symbol"])


@app.post("/api/admin/feed/forex/disconnect")
def forex_disconnect(admin: User = Depends(current_admin)):
    if not forex:
        raise HTTPException(400, "Forex feed is not configured")
    forex.disconnect(); _note("Forex / Global price feed disconnected"); return forex.status()


@app.post("/api/admin/feed/forex/reconnect")
def forex_reconnect(admin: User = Depends(current_admin)):
    if not forex:
        raise HTTPException(400, "Forex feed is not configured")
    forex.reconnect(); _note("Forex / Global price feed reconnected"); return forex.status()


@app.post("/api/admin/feed/reconnect")
def feed_reconnect(admin: User = Depends(current_admin)):
    if not hasattr(feed, "reconnect"):
        raise HTTPException(400, "Not available for this feed")
    ok = feed.reconnect()
    log.info("live feed reconnect by master %s -> %s", admin.username, ok)
    if not ok:
        raise HTTPException(400, "Today's Zerodha login is needed first — use Connect Zerodha")
    _note("Price feed of the Indian markets reconnected")
    return feed.status()


# ---- Zerodha connect -----------------------------------------------------------------------
@app.get("/auth/kite/login")
def kite_login(admin: User = Depends(current_admin)):
    if config.FEED != "kite":
        raise HTTPException(400, "Feed is not kite")
    global _kite_login_started
    _kite_login_started = time.time()      # the return address lets this one login through (see kite_callback)
    return RedirectResponse(feed.login_url())


_kite_login_started = 0.0
KITE_LOGIN_WINDOW = 600.0    # seconds a login the Master started may take to come back


@app.get("/auth/kite/callback")
async def kite_callback(request: Request, request_token: str = "", status: str = "", db: Session = Depends(get_db),
                        user: Optional[User] = Depends(optional_user)):
    # Only the Master's own browser comes back here (it left through /auth/kite/login a moment ago, which
    # needs the Master's login). Before 20 Nov 2026 this address answered anybody: each call from a visitor
    # with a made-up code was sent on to the broker under the site's own key and written to Site health as
    # a server error, as often as the visitor liked (the 20,000-line error store filled, real errors pushed
    # out, the "errors" alarm sent to the owner), and a code from somebody else's broker login would have
    # replaced the site's own price-feed login.
    # Let through: a browser that carries the Master's login, or the return of a login that a Master started
    # with the button in the last ten minutes (the return can arrive on another host name than the one the
    # Master is logged in on, and then carries no login; the button itself always needs the Master).
    global _kite_login_started
    try:
        if user is None:
            raise HTTPException(401, "Not logged in")
        current_admin(request, user)
    except HTTPException:
        if not (0 < time.time() - _kite_login_started < KITE_LOGIN_WINDOW):
            return RedirectResponse("/admin?kite=failed&msg=log in as Master first, then press the price-feed login button again")
    if config.FEED != "kite":
        raise HTTPException(400, "Feed is not kite")
    if not request_token:
        return RedirectResponse("/admin?kite=failed")
    try:
        tok = await asyncio.get_event_loop().run_in_executor(None, feed.exchange_request_token, request_token)
    except Exception as e:
        log.exception("kite login failed")
        return RedirectResponse(f"/admin?kite=failed&msg={e}")
    _kite_login_started = 0.0              # used up
    set_setting(db, "kite_access_token", tok)
    from .feed.kite import ist_today as _kite_today
    set_setting(db, "kite_token_date", _kite_today())
    await asyncio.get_event_loop().run_in_executor(None, feed.connect)
    engine.load_pending()
    return RedirectResponse("/admin?kite=ok")


@app.get("/api/feed/status")
def feed_status(user: User = Depends(current_user)):
    return _feed_status() if (user.is_admin and not user.is_sub) else _feed_public()


def _feed_public():
    """What the user app needs from the feeds, and no more: is each group of markets connected, and the
    dollar rate. The full status (who supplies the prices, status texts, the broker account, diagnostics) is
    for the Master only; it used to go to every user's browser and, through the public home address, to
    visitors without a login (19 Nov 2026). The screens never showed it."""
    s = _feed_status()
    out = {"connected": bool(s.get("connected")), "paused": bool(s.get("paused"))}
    for k in ("crypto", "forex"):
        if isinstance(s.get(k), dict):
            out[k] = {"connected": s[k].get("connected"), "paused": s[k].get("paused"), "usdinr": s[k].get("usdinr")}
    return out


def _feed_status():
    s = feed.status()
    if crypto:
        s["crypto"] = crypto.status()
    if forex:
        s["forex"] = forex.status()
    return s


app.add_middleware(_Turnstile)      # last = outermost: nothing below it runs before a turn is free
