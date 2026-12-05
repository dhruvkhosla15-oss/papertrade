"""Order guard and trading watch (owner's decision, 2 Dec 2026). Run against the private copy:
   tools/selftest/run.sh keep ; python3 tools/selftest/guard_check.py
Prints one line per check and 'GUARD n passed, m failed'. Nothing here touches the live site."""
import os, sys, time, secrets, subprocess, threading, pathlib, json
import httpx

BASE = "http://localhost:8001"
ROOT = pathlib.Path(__file__).resolve().parents[2]
res = []


def ok(name, cond, info=""):
    res.append(bool(cond)); print("PASS" if cond else "FAIL", "|", name, "|", info if not cond else "")


def login(u, p, new=None):
    c = httpx.Client(base_url=BASE, timeout=120)
    r = c.post("/api/login", json={"username": u, "password": p})
    assert r.status_code == 200, (u, r.status_code, r.text)
    if new:
        assert c.post("/api/password", json={"old_password": p, "new_password": new}).status_code == 200
    return c


def settings(c, **kw):
    cur = c.get("/api/admin/settings").json()
    body = {"margin_pct": cur["margin_pct"], **kw}
    r = c.post("/api/admin/settings", json=body)
    assert r.status_code == 200, r.text


tag = secrets.token_hex(3)
own = login("admin", "admin123")
s = own.get("/api/admin/settings").json()
ok("owner's settings show the guard at its defaults",
   (s.get("order_delay_sec"), s.get("fresh_price_sec"), s.get("order_gap_sec"), s.get("fut_max_spread_pct"), s.get("fut_max_trade_age_sec"), s.get("market_slippage_pct"))
   == (1.5, 3.0, 1.0, 0.15, 120.0, 0.02) and s.get("min_hold_sec") == 0,      # run.sh starts the copy with the holding time off
   json.dumps({k: s.get(k) for k in ("order_delay_sec", "fresh_price_sec", "order_gap_sec", "fut_max_spread_pct", "fut_max_trade_age_sec")}))
pg = own.get("/admin").text
ok("the Settings page has the seven guard fields", all(f'id="{i}"' in pg for i in ("gDelay", "gFresh", "gGap", "gSpread", "gAge", "gSlip", "gHold")))

un = f"gu{tag}"
uid = own.post("/api/admin/users", json={"username": un, "password": "first123", "display_name": "Guard user", "initial_coins": 5000000}).json()["id"]
u = login(un, "first123", "mine12345")
futs = u.get("/api/futures", params={"exchange": "NFO", "name": "NIFTY"}).json()
T = futs[0]["token"]


def order(c, side="BUY", lots=1, **kw):
    t0 = time.time()
    r = c.post("/api/orders", json={"token": T, "side": side, "lots": lots, "order_type": "MARKET", **kw})
    return r, time.time() - t0


def held():
    return sum(p["lots"] for p in u.get("/api/positions").json() if p["token"] == T)


time.sleep(1.2)
r, dt = order(u)
ok("a market order is filled", r.status_code == 200 and r.json()["order"]["status"] == "FILLED", r.text[:200])
ok("...and only after the 1.5-second wait", dt >= 1.45, f"{dt:.2f}s")

time.sleep(1.1)
out = []
th = [threading.Thread(target=lambda: out.append(order(u)[0].status_code)) for _ in range(2)]
[t.start() for t in th]; [t.join() for t in th]
ok("two orders pressed together: one goes through, the other is told to wait", sorted(out) == [200, 429], str(out))
th = threading.Thread(target=lambda: order(u)); th.start(); time.sleep(0.3)
r, _ = order(u); th.join()
ok("an order straight after the last one is refused with a plain message", r.status_code == 429 and "wait a moment" in r.text, r.text[:200])
time.sleep(1.1)
r, _ = order(u, side="SELL")
ok("one second later the next order goes through", r.status_code == 200, r.text[:200])
# An order cannot be taken back by hanging up during the wait (3 Dec 2026): otherwise a user could send an order
# every second and keep only those he still liked after 1.4 seconds, and the wait would protect nothing.
import socket
time.sleep(1.1)
before = held()
body_ = json.dumps({"token": T, "side": "BUY", "lots": 1, "order_type": "MARKET"}).encode()
sk = socket.create_connection(("localhost", 8001))
sk.sendall(b"POST /api/orders HTTP/1.1\r\nHost: localhost:8001\r\nContent-Type: application/json\r\nCookie: "
           + "; ".join(f"{k.name}={k.value}" for k in u.cookies.jar).encode() + b"\r\nContent-Length: " + str(len(body_)).encode() + b"\r\n\r\n" + body_)
time.sleep(0.5); sk.close()
time.sleep(3.5)
ok("an order whose sender hangs up during the wait is filled all the same (the wait cannot be used to pick orders)", held() == before + 1, f"{before} -> {held()}")

# ---- late prices ----
time.sleep(1.1)
own.post("/api/admin/test/stale", params={"token": T})
time.sleep(4.5)
before = held()
r, _ = order(u)
ok("a price several seconds old is fetched fresh, and the order is filled on it", r.status_code == 200 and r.json()["order"]["status"] == "FILLED", r.text[:200])
ok("...and the position grew by the one lot", held() == before + 1, f"{before} -> {held()}")
time.sleep(1.1)
own.post("/api/admin/test/stale", params={"token": T, "no_quote": True})
time.sleep(4.5)
before = held()
r, _ = order(u)
ok("no fresh price to be had: the order is refused with 'try again', nothing filled", r.status_code == 400 and "few seconds old" in r.text and held() == before, r.text[:200])
pos = [p for p in u.get("/api/positions").json() if p["token"] == T]
time.sleep(1.1)
r = u.post(f"/api/positions/{pos[0]['id']}/close")
ok("an Exit on a late price is refused the same way (no exit at an old price)", r.status_code == 400 and "few seconds old" in r.text, r.text[:200])
own.post("/api/admin/test/stale", params={"token": T, "no_quote": False})
time.sleep(4.5)
r, _ = order(u)
ok("once a fresh price can be had again, orders fill again", r.status_code == 200, r.text[:200])

# ---- a price that arrives late from the exchange (4 Dec 2026) ----
own.post("/api/admin/test/stale", params={"token": T, "no_quote": False, "stop": False})
time.sleep(4.5)
f0 = own.post("/api/admin/test/stale", params={"token": T, "late": 8}).json()["fetched"]
time.sleep(1.5)
r, _ = order(u)
f1 = own.post("/api/admin/test/stale", params={"token": T, "late": 8}).json()["fetched"]
ok("a streamed price that left the exchange 8 seconds ago is not filled on, although it has only just arrived: a fresh one is fetched first",
   r.status_code == 200 and r.json()["order"]["status"] == "FILLED" and f1 == f0 + 1, f"{r.text[:200]} fetched {f0}->{f1}")
_ip = u.get(f"/api/instrument/{T}").json().get("price") or {}
ok("the delay figure of a price is not sent to a user's browser (owner, 5 Dec): no 'lag', 'xts' or 'src' in the contract's price",
   _ip.get("ltp") and not any(k in _ip for k in ("lag", "xts", "src")), str(sorted(_ip))[:200])
settings(own, max_exchange_lag_sec=0)
time.sleep(2.5)
r, _ = order(u, side="SELL")
f2 = own.post("/api/admin/test/stale", params={"token": T, "late": 0}).json()["fetched"]
ok("...and with that rule set to 0 by the owner the late price is used as before", r.status_code == 200 and f2 == f1, f"fetched {f1}->{f2}")
settings(own, max_exchange_lag_sec=3)
time.sleep(1.5)

# ---- a fill only on a price born after the order (5 Dec 2026) ----
H = lambda **kw: own.post("/api/admin/test/stale", params={"token": T, **kw})
H(resume=1); time.sleep(1.5)
H(stamps=1); time.sleep(1.2)
h0 = held()
r, dt = order(u)
ok("causal fill: with the exchange's stamps on, an ordinary order is filled on a price born after it, in about the usual wait",
   r.status_code == 200 and r.json()["order"]["status"] == "FILLED" and held() == h0 + 1 and 1.4 <= dt < 3.2, f"{r.status_code} {dt:.2f}s {r.text[:160]}")
time.sleep(1.1); H(no_quote=True); time.sleep(0.3)             # this contract sends nothing new; the stream as a whole is on time
r, dt = order(u, side="SELL")
ok("causal fill: a contract that sends nothing new after the order is filled on its standing price once the stream has been on time for the whole wait (about 4 s)",
   r.status_code == 200 and held() == h0 and dt >= 3.9, f"{r.status_code} {dt:.2f}s {r.text[:160]}")
time.sleep(1.1); H(unhealthy=1)
r, dt = order(u)
ok("causal fill: the same contract with the stream behind: nobody can say what its price is, the order is refused as not available, nothing is filled",
   r.status_code == 400 and "not available for trading at the moment" in r.text and held() == h0, f"{r.status_code} {r.text[:200]}")
time.sleep(1.1); H(unhealthy=0); r, _ = order(u); time.sleep(1.1); H(unhealthy=1)
pos = [p for p in u.get("/api/positions").json() if p["token"] == T]
r = u.post(f"/api/positions/{pos[0]['id']}/close")
ok("causal fill: an Exit is refused the same way while the stream is behind (no exit on a price nobody can vouch for)",
   r.status_code == 400 and "not available for trading at the moment" in r.text and held() == h0 + 1, f"{r.status_code} {r.text[:200]}")
time.sleep(1.1)
lim_px = round(pos[0]["ltp"] * 1.01 / 0.05) * 0.05
r = u.post("/api/orders", json={"token": T, "side": "BUY", "lots": 1, "order_type": "LIMIT", "limit_price": lim_px})
ok("causal fill: a limit order cannot be placed either while the contract's price cannot be vouched for",
   r.status_code == 400 and "not available for trading at the moment" in r.text and held() == h0 + 1, f"{r.status_code} {r.text[:200]}")
H(unhealthy=0); H(resume=1); time.sleep(1.5)
f0 = H(late=8).json()["fetched"]; time.sleep(1.5)            # this contract's own stream is 8 s behind; the rest is on time
r = u.post("/api/orders", json={"token": T, "side": "BUY", "lots": 1, "order_type": "LIMIT", "limit_price": lim_px}); wid = r.json().get("order", {}).get("id")
f1 = H(late=8).json()["fetched"]
time.sleep(3.0)
ow = next((o for o in u.get("/api/orders").json() if o["id"] == wid), {})
ok("causal fill: a limit order placed through the market while its contract's prices arrive 8 s old is accepted on a fresh quote but NOT filled by those old prices: it waits",
   r.status_code == 200 and f1 == f0 + 1 and ow.get("status") == "OPEN" and held() == h0 + 1, f"{r.status_code} fetched {f0}->{f1} {json.dumps(ow)[:160]}")
H(late=0); time.sleep(3.0)
ow = next((o for o in u.get("/api/orders").json() if o["id"] == wid), {})
ok("causal fill: ... and is filled by the first price born after it once the contract is on time again", ow.get("status") == "FILLED" and held() == h0 + 2, json.dumps(ow)[:200])
f0 = H(late=8).json()["fetched"]; time.sleep(1.5)
r, _ = order(u, side="SELL")
f1 = H(late=0).json()["fetched"]
ok("causal fill: a market order in a contract whose own stream is 8 s behind: a fresh quote stamped after the order is fetched and used",
   r.status_code == 200 and f1 == f0 + 1 and held() == h0 + 1, f"{r.status_code} fetched {f0}->{f1} {r.text[:160]}")
settings(own, causal_wait_sec=0)
time.sleep(1.1); H(no_quote=True, stop=True); H(unhealthy=1); time.sleep(4.5)
r, _ = order(u, side="SELL")
ok("causal fill: set to 0 by the owner the rule is off and the earlier fresh-price rule alone decides ('few seconds old')",
   r.status_code == 400 and "few seconds old" in r.text, f"{r.status_code} {r.text[:200]}")
settings(own, causal_wait_sec=2.5)
H(unhealthy=0); H(stamps=0); H(resume=1); time.sleep(1.5)
r, _ = order(u, side="SELL")
ok("causal fill: tidy-up, the test position is closed", r.status_code == 200 and held() == h0, f"{r.status_code} {held()} {h0}")
time.sleep(1.5)

# ---- thin futures: new positions only ----
settings(own, fut_max_spread_pct=0.0001)
time.sleep(1.1)
before = held()
r, _ = order(u)
ok("new futures position refused when the buy/sell gap is wider than allowed", r.status_code == 400 and "Thin liquidity alert" in r.text and "gap between the buying price" in r.text and held() == before, r.text[:200])
time.sleep(1.1)
r, _ = order(u, side="SELL")
ok("...but reducing the position is allowed", r.status_code == 200 and held() == before - 1, r.text[:200])
# ...and not through a stop-loss entry or a limit order either (3 Dec 2026): the rule is asked again when a resting order fills
time.sleep(1.1)
before = held(); sid = None; reached = False
for _ in range(6):
    lp = u.get(f"/api/instrument/{T}").json()["price"]["ltp"]
    r = u.post("/api/orders", json={"token": T, "side": "BUY", "lots": 1, "order_type": "SL", "trigger_price": round((lp + 1.5) / 0.05) * 0.05})
    if r.status_code == 200:
        sid = r.json()["order"]["id"]; trg = r.json()["order"]["trigger_price"]; t0 = time.time()
        while time.time() - t0 < 20 and not reached:
            reached = u.get(f"/api/instrument/{T}").json()["price"]["ltp"] >= trg; time.sleep(0.2)
        if reached:
            break
        u.delete(f"/api/orders/{sid}"); sid = None
    time.sleep(1.1)
time.sleep(2.0)
st = next((o for o in u.get("/api/orders").json() if o["id"] == sid), {})
ok("a stop-loss entry whose price is reached opens no futures position either while the gap is wider than allowed: it keeps waiting"
   + ("" if reached else " (its price was not reached in six tries: not tested this run)"), not reached or (st.get("status") == "OPEN" and held() == before), json.dumps(st)[:300])
if sid:
    u.delete(f"/api/orders/{sid}")
time.sleep(1.1)
settings(own, fut_max_spread_pct=0.15, fut_max_trade_age_sec=2)
own.post("/api/admin/test/stale", params={"token": T})
time.sleep(4.5)
before = held()
r, _ = order(u)
ok("new futures position refused when nobody has traded the contract lately", r.status_code == 400 and "Thin liquidity alert" in r.text and "not trading actively" in r.text and "more active contract" in r.text and held() == before, r.text[:200])
pos = [p for p in u.get("/api/positions").json() if p["token"] == T]
time.sleep(1.1)
own.post("/api/admin/test/stale", params={"token": T})
time.sleep(0.2)
r = u.post(f"/api/positions/{pos[0]['id']}/close")
ok("...but Exit closes the whole position", r.status_code == 200 and held() == 0, r.text[:200])
settings(own, fut_max_trade_age_sec=120)
settings(own, fut_max_spread_pct=99, order_gap_sec=-3)
s = own.get("/api/admin/settings").json()
ok("guard figures are kept within their limits", s["fut_max_spread_pct"] == 5.0 and s["order_gap_sec"] == 0.0, f"{s['fut_max_spread_pct']} {s['order_gap_sec']}")
settings(own, fut_max_spread_pct=0.15, order_gap_sec=1)
aud = own.get("/api/admin/audit").json()
ok("the owner's activity record says what changed", any("new futures: max buy/sell gap" in (a.get("detail") or "") for a in aud[:20]),
   json.dumps(aud[:2])[:300])

# ---- market slippage ----
import re


def owner_note(oid):
    return next((o.get("reason") or "" for o in own.get(f"/api/admin/users/{uid}/detail").json()["orders"] if o["id"] == oid), "")


def book(o):
    m = re.search(r"bid ([\d.]+) / ask ([\d.]+)", owner_note(o.get("id")))
    return (float(m.group(1)), float(m.group(2))) if m else (None, None)


own.post("/api/admin/test/stale", params={"token": T, "no_quote": False})
time.sleep(4.5)
r, _ = order(u); ob = r.json().get("order", {}); bid, ask = book(ob)
ok("a market buy is filled 0.02% above the selling price in the book", r.status_code == 200 and ask and abs(ob["fill_price"] - round(ask * 1.0002, 2)) < 0.006
   and ob["fill_price"] > ask and "market slippage 0.02%" in owner_note(ob["id"])
   and f"{ask:.2f} → {ob['fill_price']:.2f}" in owner_note(ob["id"]),      # the owner's note names both prices to the paisa (3 Dec 2026: it wrote 24351.15 → 24356.02 as "24351.2 → 24356")
   json.dumps(ob)[:300] + " | " + owner_note(ob.get("id")))
mine = next(o for o in u.get("/api/orders").json() if o["id"] == ob["id"])
ok("the user sees the fill price only: no slippage line and no book prices on his order (the owner's panel keeps the full note)",
   not ob.get("reason") and not mine.get("reason") and mine["fill_price"] == ob["fill_price"], json.dumps(mine)[:300])
time.sleep(1.1)
r, _ = order(u, side="SELL"); os_ = r.json().get("order", {}); bid, ask = book(os_)
ok("a market sell (and so an exit) is filled 0.02% below the buying price in the book", r.status_code == 200 and bid and abs(os_["fill_price"] - round(bid * 0.9998, 2)) < 0.006
   and os_["fill_price"] < bid, json.dumps(os_)[:300])
tr = u.get("/api/trades").json()
ok("the trade, the result and the ledger all stand on the slipped price", tr[0]["price"] == os_["fill_price"] and tr[1]["price"] == ob["fill_price"]
   and abs(tr[0]["realised_pnl"] - (os_["fill_price"] - ob["fill_price"]) * tr[0]["qty"]) < 0.02, json.dumps(tr[:2])[:300])
time.sleep(1.1)
r = u.post("/api/orders", json={"token": T, "side": "BUY", "lots": 1, "order_type": "LIMIT", "limit_price": round(ask * 1.01 / 0.05) * 0.05})
lim = r.json().get("order", {}).get("limit_price"); oid = r.json().get("order", {}).get("id")
time.sleep(2.5)
ol = next((o for o in u.get("/api/orders").json() if o["id"] == oid), {})
bid, ask = book(ol)
mine = next(o for o in u.get("/api/orders").json() if o["id"] == oid)
ok("a limit order the market has reached gets the book price with the 0.02% slippage, never worse than its limit",
   ol.get("status") == "FILLED" and ask and ask < ol["fill_price"] <= lim and abs(ol["fill_price"] - round(ask * 1.0002, 2)) < 0.006
   and "market slippage" in owner_note(oid), json.dumps(ol)[:300] + " | " + owner_note(oid))
ok("...and the user sees only that fill price on the order", not mine.get("reason") and mine["fill_price"] == ol["fill_price"], json.dumps(mine)[:300])
time.sleep(1.1)
far = round(ask * 0.97 / 0.05) * 0.05
r = u.post("/api/orders", json={"token": T, "side": "BUY", "lots": 1, "order_type": "LIMIT", "limit_price": far}); wid = r.json().get("order", {}).get("id")
time.sleep(3)
ow = next((o for o in u.get("/api/orders").json() if o["id"] == wid), {})
ok("a limit order the market has not reached is not matched: it waits", ow.get("status") == "OPEN", json.dumps(ow)[:200])
u.delete(f"/api/orders/{wid}")
time.sleep(1.1)
pos = [p for p in u.get("/api/positions").json() if p["token"] == T]
r = u.post(f"/api/positions/{pos[0]['id']}/close")
settings(own, market_slippage_pct=0)
time.sleep(1.1)
r, _ = order(u); o0 = r.json().get("order", {}); bid, ask = book(o0)
ok("slippage set to 0 by the owner: the fill is the book price again", r.status_code == 200 and "slippage" not in owner_note(o0["id"]) and "matched vs book" in (o0["reason"] or "") and abs(o0["fill_price"] - ask) < max(0.5, ask * 0.0001), json.dumps(o0)[:300])
settings(own, market_slippage_pct=0.02)
time.sleep(1.1)
pos = [p for p in u.get("/api/positions").json() if p["token"] == T]
u.post(f"/api/positions/{pos[0]['id']}/close")

# ---- minimum holding time ----
settings(own, min_hold_sec=12)
time.sleep(1.1)
r, _ = order(u); t_open = time.time()
ok("holding time on: a new position opens as usual", r.status_code == 200 and held() == 1, r.text[:200])
time.sleep(1.1)
r, _ = order(u, side="SELL")
ok("selling it straight away is refused, with the time it was opened and the time it can be closed",
   r.status_code == 400 and "You opened this position at" in r.text and "can be reduced or closed from" in r.text and "second" in r.text and held() == 1, r.text[:300])
pos = [p for p in u.get("/api/positions").json() if p["token"] == T]
time.sleep(1.1)
r = u.post(f"/api/positions/{pos[0]['id']}/close")
ok("...and so is the Exit button", r.status_code == 400 and "You opened this position at" in r.text and held() == 1, r.text[:300])
time.sleep(1.1)
r = u.post("/api/orders", json={"token": T, "side": "SELL", "lots": 1, "order_type": "LIMIT", "limit_price": round(pos[0]["ltp"] * 0.99 / 0.05) * 0.05})
ok("a target (or stop-loss) can be placed at once", r.status_code == 200 and r.json()["order"]["status"] == "OPEN", r.text[:200])
time.sleep(3)
ok("...but even one whose price is already met does not close the position inside the holding time", held() == 1)
time.sleep(max(0, 12 - (time.time() - t_open)) + 3)
ok("once the holding time is over, that order closes the position", held() == 0, str(held()))
time.sleep(1.1)
r, _ = order(u)
time.sleep(1.1)
r, _ = order(u)
ok("adding to a position is not held back", r.status_code == 200 and held() == 2, r.text[:200])
r = own.post(f"/api/admin/users/{uid}/squareoff")
ok("the Master's Square off does not wait out the holding time", r.status_code == 200 and r.json()["closed"] == 1 and held() == 0, r.text[:200])
settings(own, min_hold_sec=0)

# ---- the daily trading watch, on its own throw-away database ----
code = r'''
import json, sys, os
from datetime import datetime, timedelta
from app.db import init_db, SessionLocal, User, Trade
init_db()
from app import watch
db = SessionLocal()
def user(n, **kw):
    u = User(username=n, password_hash="x", display_name=n.upper(), **kw); db.add(u); db.commit(); return u.id
scal, calm, probe, mst = user("scalper"), user("calm"), user("zz-probe-a"), user("mst", is_admin=True, is_sub=True)
sub = user("subuser", master_id=mst)
now = datetime(2026, 12, 2, 9, 0, 0)
def rt(uid, k, pnl, hold, tok=111, price=100.0, ex="NFO"):
    t0 = now - timedelta(minutes=5 * k + 2)
    db.add(Trade(user_id=uid, token=tok, symbol="TFUT", exchange=ex, side="BUY", qty=10, price=price, realised_pnl=0, created_at=t0))
    db.add(Trade(user_id=uid, token=tok, symbol="TFUT", exchange=ex, side="SELL", qty=10, price=price, realised_pnl=pnl, created_at=t0 + timedelta(seconds=hold)))
for k in range(12):
    rt(scal, k, 500 if k < 11 else -100, 40)
    rt(probe, k, 500, 40)
    rt(sub, k, 500, 40, tok=222)
for k in range(12):
    rt(calm, k, 500 if k % 2 else -400, 200, tok=333)
db.commit()
def bars(tok):
    out = []
    t = datetime(2026, 12, 1, 0, 0)
    while t < now + timedelta(minutes=5):
        ep = int((t - datetime(1970, 1, 1)).total_seconds())
        lo, hi = (95.0, 99.0) if tok == 111 else (99.0, 101.0)      # scalper's fills at 100 lie above the real range
        out.append({"time": ep, "low": lo, "high": hi}); t += timedelta(minutes=1)
    return out
from types import SimpleNamespace as NS
from app import main as M
e = M.engine; fut = NS(exchange="NFO", tick_size=0.05); usr = NS(username="someone")
slips = {"buy": e.slip(db, usr, fut, "BUY", 3400.0)[0], "sell": e.slip(db, usr, fut, "SELL", 3400.0)[0],
         "capped": e.slip(db, usr, fut, "BUY", 3400.0, limit=3400.2)[0], "capped_sell": e.slip(db, usr, fut, "SELL", 3400.0, limit=3399.9)[0],
         "crypto": e.slip(db, usr, NS(exchange="CRYPTO", tick_size=0.5), "BUY", 3400.0)[0],
         "probe": e.slip(db, NS(username="zz-probe-a"), fut, "BUY", 3400.0)[0],
         "ex_limit_better": e.slip(db, usr, fut, "SELL", 100.10, limit=100.0)[0], "ex_limit_at": e.slip(db, usr, fut, "SELL", 100.0, limit=100.0)[0],
         "ex_market": e.slip(db, usr, fut, "SELL", 100.0)[0]}
os.environ["PT_MIN_HOLD_FROM"] = "2099-01-01T08:00"
early = (watch.hold_notice(e), e.hold_left(db, db.get(User, scal), 111, 10)[0])
db.add(Trade(user_id=scal, token=111, symbol="TFUT", exchange="NFO", side="BUY", qty=10, price=100.0, created_at=datetime.utcnow())); db.commit()
before_start = e.hold_left(db, db.get(User, scal), 111, 10)[0]
os.environ["PT_MIN_HOLD_FROM"] = "2026-01-01T08:00"
after_start = e.hold_left(db, db.get(User, scal), 111, 10)[0]
sent = (watch.hold_notice(e), watch.hold_notice(e))
from app.db import get_setting
al = {n: json.loads(get_setting(SessionLocal(), f"user_alerts_{i}", "[]") or "[]") for n, i in (("scalper", scal), ("probe", probe), ("mst", mst), ("subuser", sub))}
notice = {"early": early, "before_start": before_start, "after_start": after_start, "sent": sent, "alerts": al}
r = watch.review(None, hours=24, now=now, candles=bars)
# with the real feed class and a stand-in broker: what the watch asks for, and what it leaves in memory
import types
from app.feed.kite import KiteFeed
from app.feed.base import Instrument
kf = object.__new__(KiteFeed); kf.token_valid_today = lambda: True; asked = []
kf.instruments = {t: Instrument(t, "TFUT", "T", "NFO", "NFO-FUT", "FUT", "2026-12-29", 0, 10, 0.05) for t in (111, 222, 333)}
def _hist(token, frm, to, interval, **kw):
    asked.append((to - frm).total_seconds() / 86400.0)
    out, t = [], frm.replace(second=0, microsecond=0)
    while t <= to:
        out.append({"date": t, "open": 97.0, "high": 99.0 if token == 111 else 101.0, "low": 95.0 if token == 111 else 99.0, "close": 97.0, "volume": 5}); t += timedelta(minutes=1)
    return out
kf.kite = types.SimpleNamespace(historical_data=_hist)
r2 = watch.review(kf, hours=24, now=now)
lean = {"asked": len(asked), "days": max(asked) if asked else None, "kept": sum(len(v["data"]) for v in getattr(kf, "_candle_cache", {}).values()),
        "same": {x["username"]: [x["fills_checked"], x["off_market_fav"], x["off_market_against"]] for x in r2["accounts"]}
                == {x["username"]: [x["fills_checked"], x["off_market_fav"], x["off_market_against"]] for x in r["accounts"]}}
note_big = e.slip(db, usr, fut, "SELL", 24283.75)
print(json.dumps({"flagged": [x["username"] for x in r["flagged"]], "rows": {x["username"]: x for x in r["accounts"]}, "msg": watch.message(r), "slips": slips, "notice": notice, "lean": lean, "note_big": note_big}, default=str))
'''
d = f"/tmp/lfx-watch-{tag}"
os.makedirs(d, exist_ok=True)
p = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), env={**os.environ, "PT_DATA_DIR": d, "PT_FEED": "mock"},
                   capture_output=True, text=True, timeout=120)
try:
    w = json.loads(p.stdout.strip().splitlines()[-1])
except Exception:
    w = None
ok("trading watch runs", w is not None, (p.stderr or p.stdout)[-500:])
if w:
    rows = w["rows"]
    ok("the quick scalper is flagged (12 closes, 11 won, 40-second holds)", "scalper" in w["flagged"]
       and rows["scalper"]["closes"] == 12 and rows["scalper"]["won"] == 11 and rows["scalper"]["median_hold_sec"] == 40, json.dumps(rows.get("scalper"))[:300])
    ok("his fills above the exchange's real range are counted for and against him",
       rows["scalper"]["off_market_fav"] == 12 and rows["scalper"]["off_market_against"] == 12 and rows["scalper"]["off_market_net"] == 0,
       json.dumps(rows.get("scalper"))[:300])
    ok("a slow trader with ordinary results is not flagged", "calm" not in w["flagged"] and rows["calm"]["closes"] >= 11 and rows["calm"]["median_hold_sec"] == 200, json.dumps(rows.get("calm"))[:400])
    ok("the safety check's own test accounts and masters are left out", "zz-probe-a" not in rows and "mst" not in rows)
    ok("a master's user is watched too, under his master's name", "subuser" in w["flagged"] and rows["subuser"]["master"] == "MST")
    sl = w["slips"]
    ok("the owner's example: limit sell at 100 with buyers at 100.10 -> 100.08; buyers at 100 -> 100; market sell at 100 -> 99.98",
       sl["ex_limit_better"] == 100.08 and sl["ex_limit_at"] == 100.0 and sl["ex_market"] == 99.98, json.dumps(sl))
    for k_ in ("ex_limit_better", "ex_limit_at", "ex_market"):
        sl.pop(k_, None)
    ok("slippage sums: buy 3400 -> 3400.68, sell -> 3399.32; a limit caps it; crypto and the check's own accounts are untouched; the owner's note carries the figures in full (24283.75 → 24278.89)",
       sl == {"buy": 3400.68, "sell": 3399.32, "capped": 3400.2, "capped_sell": 3399.9, "crypto": 3400.0, "probe": 3400.0}
       and w["note_big"][0] == 24278.89 and w["note_big"][1].endswith("24283.75 → 24278.89"), json.dumps(sl) + " " + json.dumps(w["note_big"], ensure_ascii=False))
    ln = w["lean"]
    ok("trading watch on the real feed: the broker is asked only for the day it looks at (one request a contract, not 55 days of minutes), nothing stays in the chart memory, same findings",
       ln["asked"] == 3 and ln["days"] is not None and ln["days"] < 1.1 and ln["kept"] == 0 and ln["same"], json.dumps(ln))
    nt = w["notice"]
    ok("holding time: before its starting day nothing is held back and no notice goes out", nt["early"] == [0, 0] and nt["before_start"] == 0, json.dumps(nt)[:300])
    ok("holding time: from its starting day a fresh position is held for the 60 seconds", 55 < nt["after_start"] <= 60, str(nt["after_start"]))
    ok("holding time: every user gets the notice once (a master's users too; not masters, not the check's own accounts)",
       nt["sent"] == [3, 0] and len(nt["alerts"]["scalper"]) == 1 and len(nt["alerts"]["subuser"]) == 1 and not nt["alerts"]["probe"] and not nt["alerts"]["mst"]
       and "60 seconds" in nt["alerts"]["scalper"][0]["text"] and "willing to hold" in nt["alerts"]["scalper"][0]["text"], json.dumps(nt)[:500])
    ok("the message names the account and says nothing was changed", "SCALPER (scalper)" in w["msg"] and "Nothing was changed" in w["msg"]
       and "MST's user" in w["msg"], w["msg"][:300])
own.post("/api/admin/test/stale", params={"token": T, "no_quote": False})
ok("the test switch for a stale price does not exist on a real feed (refused unless simulated prices)",
   "isinstance(feed, MockFeed)" in (ROOT / "app" / "main.py").read_text().split("def admin_test_stale", 1)[1][:600])
# The Exit capped to what is left (released 3 Dec 2026), attacked with two presses inside ONE wait (4 Dec 2026). An
# order waits 1.5 s and the next may follow after 1 s, so a second sell of the same lots can be on its way while
# the first has not filled yet. Sent on as it was, the second sold the lots a second time and left the account
# short. An ordinary user (the daily check's own accounts do not wait, so this cannot be tried there).
_hold0 = own.get("/api/admin/settings").json().get("min_hold_sec") or 0
settings(own, min_hold_sec=0)
xn = f"gx{tag}"
own.post("/api/admin/users", json={"username": xn, "password": "first123", "display_name": "Guard exit", "initial_coins": 20000000})
x = login(xn, "first123", "mine12345")
XT = x.get("/api/futures", params={"exchange": "BFO", "name": "SENSEX"}).json()[0]["token"]
_xo = lambda side, lots: x.post("/api/orders", json={"token": XT, "side": side, "lots": lots, "order_type": "MARKET"})
_xheld = lambda: sum(p["qty"] for p in x.get("/api/positions").json() if p["token"] == XT)
got = {}
for case, n in (("whole", 4), ("part", 3)):
    time.sleep(1.1); _xo("BUY", 4); time.sleep(1.1)
    out2 = {}
    ta = threading.Thread(target=lambda: out2.update(a=_xo("SELL", n))); ta.start(); time.sleep(1.05)
    tb = threading.Thread(target=lambda: out2.update(b=_xo("SELL", n))); tb.start(); ta.join(); tb.join(); time.sleep(0.3)
    got[case] = (out2["a"].status_code, out2["b"].status_code, out2["b"].text[:120], _xheld())
ok("two sells of the same lots, the second pressed while the first still waits: the account ends flat both times (whole position: the second is told it is closed; part: the second sells only what is left), never short",
   got["whole"][0] == 200 and got["whole"][1] == 400 and "already been closed" in got["whole"][2] and got["whole"][3] == 0
   and got["part"][0] == 200 and got["part"][1] == 200 and got["part"][3] == 0, json.dumps(got))
settings(own, min_hold_sec=_hold0)
w2 = own.get("/api/admin/watch")
ok("the owner can see the trading watch any time", w2.status_code == 200 and "accounts" in w2.json(), w2.text[:200])
sa = own.get("/api/admin/self-attack"); sa2 = u.get("/api/admin/self-attack"); sa3 = own.get("/api/admin/self-attack?day=../x")
ok("the live self-attack: the owner reads its count; a user is refused; a made-up day is refused",
   sa.status_code == 200 and "attackers" in sa.json() and "gap_open" in sa.json() and sa2.status_code in (401, 403) and sa3.status_code == 400,
   f"{sa.status_code} {sa.text[:120]} | {sa2.status_code} | {sa3.status_code}")
hl = own.get("/api/admin/health").text
ok("the live self-attack runs on the site (its heartbeat is on the health page)", "self-attack" in hl, hl[:200])
print(f"\nGUARD {sum(res)} passed, {len(res) - sum(res)} failed")
sys.exit(0 if all(res) else 1)
