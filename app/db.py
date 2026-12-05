from datetime import datetime
from sqlalchemy import (create_engine, Column, Integer, String, Float, Boolean, UniqueConstraint,
                        DateTime, ForeignKey, Text, event)
from sqlalchemy.orm import declarative_base, sessionmaker, relationship
from .config import DB_URL

engine = create_engine(DB_URL, pool_size=40, max_overflow=-1, pool_timeout=60,   # never make the site wait for a connection; main._Turnstile bounds how many are in use
                       connect_args={"check_same_thread": False, "timeout": 30} if DB_URL.startswith("sqlite") else {})


@event.listens_for(engine, "connect")
def _sqlite_pragmas(dbapi_conn, _):
    if DB_URL.startswith("sqlite"):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA synchronous=NORMAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
Base = declarative_base()


def now():
    return datetime.utcnow()


class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    display_name = Column(String(128), default="")
    password_hash = Column(String(256), nullable=False)
    is_admin = Column(Boolean, default=False)
    # A master under the owner (25 Nov 2026): is_admin AND is_sub. He manages only the users he created, from the
    # coins the owner gave him (his balance is that stock). The owner's own pages and settings stay closed to him.
    is_sub = Column(Boolean, default=False)
    master_id = Column(Integer, index=True)          # the master this user belongs to; empty = the owner's own user
    share_pct = Column(Float, default=0.0)           # on a master: what the owner takes of his book, in percent
    # A master's user that he deleted (owner's decision, 25 Nov 2026): the account is shut for good and its coins are
    # back with the master, but everything it traded stays in his records and the owner's.
    deleted_at = Column(DateTime)
    is_active = Column(Boolean, default=True)
    must_change_password = Column(Boolean, default=False)   # set on creation / admin reset; cleared when the user changes it
    totp_secret = Column(String(64), default="")   # master 2FA (TOTP); empty = not set up
    totp_enabled = Column(Boolean, default=False)
    pw_changed_at = Column(Float, default=0.0)   # epoch seconds of the last password change / reset; older logins stop working
    balance = Column(Float, default=0.0)        # coins (₹ equivalent). Realised P&L flows in here.
    created_at = Column(DateTime, default=now)

    positions = relationship("Position", back_populates="user", cascade="all, delete-orphan")
    orders = relationship("Order", back_populates="user", cascade="all, delete-orphan")


class Ledger(Base):
    """Every change to a user's coin balance."""
    __tablename__ = "ledger"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    amount = Column(Float, nullable=False)       # +credit / -debit
    balance_after = Column(Float, nullable=False)
    kind = Column(String(32), nullable=False)    # ADMIN_CREDIT, ADMIN_DEBIT, REALISED_PNL, EXPIRY_SETTLEMENT
    note = Column(String(256), default="")
    created_at = Column(DateTime, default=now)


class Order(Base):
    __tablename__ = "orders"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    token = Column(Integer, nullable=False, index=True)     # instrument token
    symbol = Column(String(64), nullable=False)
    exchange = Column(String(8), nullable=False)
    side = Column(String(4), nullable=False)                # BUY / SELL
    order_type = Column(String(8), nullable=False)          # MARKET / LIMIT / SL
    lots = Column(Integer, nullable=False)
    qty = Column(Integer, nullable=False)                   # lots * lot_size
    limit_price = Column(Float)                             # for LIMIT / SL
    trigger_price = Column(Float)                           # for SL
    status = Column(String(12), nullable=False, default="OPEN")  # OPEN / FILLED / CANCELLED / REJECTED
    fill_price = Column(Float)
    reason = Column(String(256), default="")
    margin_blocked = Column(Float, default=0.0)
    leverage = Column(Float)                                # chosen leverage (crypto/forex), None = contract max
    validity = Column(String(4), default="DAY")              # DAY (cancelled at session close) / GTT (good till triggered)
    product = Column(String(8), default="NRML")              # MIS (intraday, auto square-off) / NRML (overnight)
    carry_note = Column(String(256), default="")             # set when this order closed lots of a position carried over a week
    created_at = Column(DateTime, default=now)
    updated_at = Column(DateTime, default=now, onupdate=now)

    user = relationship("User", back_populates="orders")


class Position(Base):
    __tablename__ = "positions"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    token = Column(Integer, nullable=False, index=True)
    symbol = Column(String(64), nullable=False)
    exchange = Column(String(8), nullable=False)
    lot_size = Column(Integer, nullable=False)
    qty = Column(Integer, nullable=False, default=0)       # signed: +long / -short (in units, not lots)
    avg_price = Column(Float, default=0.0)
    realised_pnl = Column(Float, default=0.0)               # cumulative realised on this position
    margin_blocked = Column(Float, default=0.0)
    expiry = Column(String(10))                             # YYYY-MM-DD
    product = Column(String(8), default="NRML")              # MIS / NRML
    # Weekly settlement: at each Sunday cut-off avg_price becomes the week-close price ("carried at") and
    # the P&L up to then is booked. entry_avg keeps the user's own average price for the lots still open,
    # so (avg_price - entry_avg) * qty is exactly what earlier weeks already settled on this position.
    entry_avg = Column(Float)                               # None = never carried (same as avg_price)
    carried_week = Column(String(10))                       # week_end (Sunday, YYYY-MM-DD) of the last weekly valuation
    last_mark = Column(Float)                               # last exit-side price seen, kept across restarts
    last_mark_at = Column(DateTime)
    last_vf = Column(Float)                                 # rupee value of one point on one unit when last seen (crypto / forex), see engine.pvf
    is_closed = Column(Boolean, default=False)
    opened_at = Column(DateTime, default=now)
    updated_at = Column(DateTime, default=now, onupdate=now)

    user = relationship("User", back_populates="positions")


class Trade(Base):
    """Executed fills."""
    __tablename__ = "trades"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    order_id = Column(Integer, ForeignKey("orders.id"))
    token = Column(Integer, nullable=False)
    symbol = Column(String(64), nullable=False)
    exchange = Column(String(8), nullable=False)
    side = Column(String(4), nullable=False)
    qty = Column(Integer, nullable=False)
    price = Column(Float, nullable=False)
    realised_pnl = Column(Float, default=0.0)
    commission = Column(Float, default=0.0)
    created_at = Column(DateTime, default=now)


class ShadowFill(Base):
    """Dry run only: the price the OPPOSITE order of a user fill would have got from the live order book
    at that same instant. Nothing here is ever sent to a broker."""
    __tablename__ = "shadow_fills"
    id = Column(Integer, primary_key=True)
    trade_id = Column(Integer, unique=True, index=True, nullable=False)   # no foreign key: trades of a deleted account go, this stays harmlessly
    side = Column(String(4), nullable=False)          # our side (opposite of the user's)
    price = Column(Float, nullable=False)             # volume-weighted price our order would have filled at
    bid = Column(Float)
    ask = Column(Float)
    basis = Column(String(12), default="book")        # book = walked the live depth; quote = best bid/ask only
    created_at = Column(DateTime, default=now)


class DaySnap(Base):
    """Where each account stood at the start of an IST day: its P&L since the very beginning (finished
    weeks + the running week, open positions included). The difference between two of them is the true
    result of the days in between, closed trades and the move in open positions together."""
    __tablename__ = "day_snaps"
    __table_args__ = (UniqueConstraint("day", "user_id", name="uq_day_user"),)
    id = Column(Integer, primary_key=True)
    day = Column(String(10), index=True, nullable=False)        # the IST day that STARTS here, YYYY-MM-DD
    user_id = Column(Integer, index=True, nullable=False)
    overall = Column(Float, nullable=False, default=0.0)
    exact = Column(Boolean, default=True)                       # False: taken late, not at midnight
    created_at = Column(DateTime, default=datetime.utcnow)


class WeekSettlement(Base):
    """One row per user per finished week (Mon 00:00 – Sun 23:59:59 IST). Written once at the cut-off and
    never changed afterwards."""
    __tablename__ = "week_settlements"
    __table_args__ = (UniqueConstraint("week_end", "user_id", name="uq_week_user"),)
    id = Column(Integer, primary_key=True)
    week_end = Column(String(10), index=True, nullable=False)   # the Sunday, YYYY-MM-DD
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    closed = Column(Float, default=0.0)            # booked on trades closed in the week
    valuation = Column(Float, default=0.0)         # open positions valued at the week-close price
    commission = Column(Float, default=0.0)        # charged in the week (positive number)
    other = Column(Float, default=0.0)             # anything else that moved coins (should be 0)
    result = Column(Float, default=0.0)            # closed + valuation - commission + other
    closed_crypto = Column(Float, default=0.0)
    valuation_crypto = Column(Float, default=0.0)
    commission_crypto = Column(Float, default=0.0)
    allocated = Column(Float, default=0.0)         # coins the account goes back to
    coins_before = Column(Float, default=0.0)      # coins just before the settlement line
    carried = Column(Integer, default=0)           # open positions carried forward
    unpriced = Column(Integer, default=0)          # open positions that had no price and were left as they were
    exact = Column(Boolean, default=True)          # False = the cut-off ran late (site was down at Sunday midnight)
    created_at = Column(DateTime, default=now)


class Watch(Base):
    __tablename__ = "watchlist"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    token = Column(Integer, nullable=False)
    symbol = Column(String(64), nullable=False)
    exchange = Column(String(8), nullable=False)
    position = Column(Integer, default=0)
    created_at = Column(DateTime, default=now)


class AdminLog(Base):
    """What a master did and when (never request bodies — those can hold passwords)."""
    __tablename__ = "admin_log"
    id = Column(Integer, primary_key=True)
    admin_id = Column(Integer, index=True)
    admin_name = Column(String(64), default="")
    action = Column(String(160), nullable=False)
    detail = Column(Text, default="")       # what the action changed, in plain words (never a password or key)
    ip = Column(String(64), default="")
    created_at = Column(DateTime, default=now)


class Setting(Base):
    __tablename__ = "settings"
    key = Column(String(64), primary_key=True)
    value = Column(Text)


def init_db():
    from . import margin_watch as _mw_tables      # its table must be known before create_all
    from . import markout as _mo_tables           # likewise
    Base.metadata.create_all(engine)
    # lightweight migrations for columns added after first release
    from sqlalchemy import text, inspect
    cols = {c["name"] for c in inspect(engine).get_columns("watchlist")}
    if "position" not in cols:
        with engine.begin() as con:
            con.execute(text("ALTER TABLE watchlist ADD COLUMN position INTEGER DEFAULT 0"))
            con.execute(text("UPDATE watchlist SET position = id"))
    if "detail" not in {c["name"] for c in inspect(engine).get_columns("admin_log")}:
        with engine.begin() as con:
            con.execute(text("ALTER TABLE admin_log ADD COLUMN detail TEXT DEFAULT ''"))
    ucols = {c["name"] for c in inspect(engine).get_columns("users")}
    with engine.begin() as con:
        if "totp_secret" not in ucols:
            con.execute(text("ALTER TABLE users ADD COLUMN totp_secret VARCHAR(64) DEFAULT ''"))
        if "totp_enabled" not in ucols:
            con.execute(text("ALTER TABLE users ADD COLUMN totp_enabled BOOLEAN DEFAULT 0"))
        if "pw_changed_at" not in ucols:
            con.execute(text("ALTER TABLE users ADD COLUMN pw_changed_at FLOAT DEFAULT 0"))
        if "is_sub" not in ucols:
            con.execute(text("ALTER TABLE users ADD COLUMN is_sub BOOLEAN DEFAULT 0"))
            con.execute(text("ALTER TABLE users ADD COLUMN master_id INTEGER"))
            con.execute(text("ALTER TABLE users ADD COLUMN share_pct FLOAT DEFAULT 0"))
            con.execute(text("CREATE INDEX IF NOT EXISTS ix_users_master_id ON users (master_id)"))
        if "deleted_at" not in ucols:
            con.execute(text("ALTER TABLE users ADD COLUMN deleted_at DATETIME"))
        if "must_change_password" not in ucols:
            con.execute(text("ALTER TABLE users ADD COLUMN must_change_password BOOLEAN DEFAULT 0"))
            # users created earlier who have never placed an order still get the first-login prompt
            con.execute(text("UPDATE users SET must_change_password = 1 WHERE is_admin = 0 "
                             "AND id NOT IN (SELECT DISTINCT user_id FROM orders)"))
    ocols = {c["name"] for c in inspect(engine).get_columns("orders")}
    if "leverage" not in ocols:
        with engine.begin() as con:
            con.execute(text("ALTER TABLE orders ADD COLUMN leverage FLOAT"))
    if "validity" not in ocols:
        with engine.begin() as con:
            con.execute(text("ALTER TABLE orders ADD COLUMN validity VARCHAR(4) DEFAULT 'DAY'"))
            con.execute(text("ALTER TABLE orders ADD COLUMN product VARCHAR(8) DEFAULT 'NRML'"))
    pcols = {c["name"] for c in inspect(engine).get_columns("positions")}
    if "product" not in pcols:
        with engine.begin() as con:
            con.execute(text("ALTER TABLE positions ADD COLUMN product VARCHAR(8) DEFAULT 'NRML'"))
    pcols = {c["name"] for c in inspect(engine).get_columns("positions")}
    with engine.begin() as con:
        if "entry_avg" not in pcols:
            con.execute(text("ALTER TABLE positions ADD COLUMN entry_avg FLOAT"))
            con.execute(text("ALTER TABLE positions ADD COLUMN carried_week VARCHAR(10)"))
            con.execute(text("ALTER TABLE positions ADD COLUMN last_mark FLOAT"))
            con.execute(text("ALTER TABLE positions ADD COLUMN last_mark_at DATETIME"))
    pcols = {c["name"] for c in inspect(engine).get_columns("positions")}
    if "last_vf" not in pcols:
        with engine.begin() as con:
            con.execute(text("ALTER TABLE positions ADD COLUMN last_vf FLOAT"))
    ocols = {c["name"] for c in inspect(engine).get_columns("orders")}
    if "carry_note" not in ocols:
        with engine.begin() as con:
            con.execute(text("ALTER TABLE orders ADD COLUMN carry_note VARCHAR(256) DEFAULT ''"))
    tcols = {c["name"] for c in inspect(engine).get_columns("trades")}
    if "commission" not in tcols:
        with engine.begin() as con:
            con.execute(text("ALTER TABLE trades ADD COLUMN commission FLOAT DEFAULT 0"))


def get_setting(db, key, default=None):
    row = db.get(Setting, key)
    return row.value if row else default


def set_setting(db, key, value):
    row = db.get(Setting, key)
    if row:
        row.value = value
    else:
        db.add(Setting(key=key, value=value))
    db.commit()
