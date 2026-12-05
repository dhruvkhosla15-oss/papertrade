# limefx security log

The daily safety check (`app/probe.py`) attacks the live site every day at 10:05 am and 9:35 pm IST with two
hidden test accounts. This file is the memory of the nightly review that keeps adding to it: what has been
tried, what was found, what is waiting for the owner. Newest entry first. Read it before thinking of new
attacks so the same idea is not tried twice.

Rule since 12 Nov 2026 (owner's decision): a fix that is proven on the private copy goes live the same night
(attack refused after the fix, full self-test passes twice with no server errors, nothing in any existing
account is rewritten, honest trading unchanged). Only a fix that cannot meet those conditions waits on a
branch `security-fix/YYYY-MM-DD` for the owner.

## Waiting for the owner
Branch `security-fix/2026-12-05` is waiting (three commits, each with its check; "put security-fix/2026-12-05 live", or
name the one wanted). Cut from the main of 4 Dec (17d1723); on it: weekly simulation 6973 / 0 and run.sh without the
browser part twice (daily check 347 / 0 and 348 / 0, Masters 92 / 0, timing 19 / 0, guard 54 / 0, no server error); the
browser check was not run on it. All three are ways round the trading rules of 4 Dec, proven with coins on the copy:
1. (5 Dec) A triggered STOP on a stock future takes the fair-price step like a market order (now: a buy stop one step above
   the price, placed as the stock jumps, is filled at the future's old book: +2,196 coins on one lot where a market order
   lost 1,529). Held because it changes the fill price of honest stops in a fast market, and the owner's words of 4 Dec
   name market orders and limits the market has reached, not stops.
2. (5 Dec) An order that would OPEN a position (a limit through the market, a stop entry) is not filled on a price that
   reached us more than the allowed seconds behind the exchange; it waits for a price on time (now: +5,834 coins on one
   NIFTY lot with the stream 8 s late, +17,097 with 10 s and 1%, where a market order lost). Exits, stop-losses for a
   held position and the automatic closes are untouched. Held: it changes when honest resting orders fill, and how often
   the live stream is late is not known to the audit: READ /api/admin/feed-lag (share of prices over 3 s) first. A
   fuller variant (a fresh price is fetched for EVERY resting order, stops and targets too) was held by the release
   reviewer and is kept as `tools/selftest/held/late_price_resting_fetch.patch`: before it can go, the owner must say what
   a stop or target does when no fresh price can be had, and the pass must run on the fetched price itself.
3. (5 Dec) A NEW position in a stock future whose usual gap to its stock is not known yet (a contract nobody was looking
   at, the first 20 s after the opening or a restart, every month but the nearest) is refused for up to 30 s with "No
   live price yet for this contract — try again in a few seconds" (now: filled at the book: +2,252 coins on one lot). A new
   refusal for users: his decision and his words. Or keep every month of every stock streaming instead?
Already gained on live? Possible only since 4 Dec about 2 pm, and for item 2 only while the live stream was late. The
watched trader can carry on by using stop or limit orders or the next month's contract: look at his stock-future LIMIT /
stop fills since then (such a fill's owner's note has no "fair price" line).
New on 5 Dec, for his decision (not built):
- (5 Dec) Fair price, for his decision: the remembered gap starts from one sample; if that sample is taken while
  the future is behind its stock, the user's next sells are filled under the bid for about five minutes (2,400
  coins on one lot in the test): start it only after 20 calm samples? A book more than 3% behind its stock is
  treated as a data fault and the old book price is used: on a results day a stock can jump more than that.
- (5 Dec) To look at on live: stock-futures fills of the watched account by LIMIT or stop orders, and in the next
  month's contract, since 4 Dec 2 pm (the owner's note of such a fill has no "fair price" line).
- Fair price when the future moves and the stock stands still (a stock at its circuit limit that still sends prices, or
  the future simply leading): an honest SELLER was filled 2.03% under the buyers on the screen (1,283.65 with buyers at
  1,310.30; 13,325 coins a lot), still 0.7% under two minutes later; a buyer the other way round. And for a few minutes
  after any such episode buyers pay more than the offer (1,289.69 for 1,286.25). Nobody can gain from it. Wanted: a smaller
  largest step (now 3%), no fair price while the stock's own last trade has not changed for some seconds, or leave?
- Fair price, where it does not act (information): the first 20 seconds after 9:15 am, after a restart, and after the first
  look at a contract that is not the nearest month (no gap memory yet); from 3:30 to 3:45 pm (the stock market is shut, no
  stock price: read in the code, not run). There the fill is the book + 0.10% as before 4 Dec.
- What a user's browser is sent with every price now includes the new marks "lag" (seconds behind the exchange) and, on a
  fetched price, "fetched" (seen on the copy in the contract's price answer; no screen shows them, a program can read them).
  A trader could read from them when our price is behind. Strip them from what users are sent?
- Extends the 25 Nov item ("a stop reached when no buyer is visible is refused and deleted"): on a thin option with ONE lot
  bid, a stop for 2 lots sold 1 (28.79) and the stop for the other lot was refused and deleted on the next price ("the bids on
  the screen have already been taken": its own first lot had taken that bid). One lot left without a stop.
- The live delay report (`/api/admin/feed-lag`) has not been read by the audit (no access): if it shows the stream more than
  3 s late at times, limit orders through the late book could have been filled on late prices on 4 Dec (see the loophole above).
- Unchanged, seen again: the automatic square-off at 3:26 pm sells a contract whose price has stopped at that old price
  (1,740.25 for about 1,705.44; 3 Dec item (d)); an intraday order 19 s before 3:26 is squared off at once (4 Dec item 1).
- Nothing new to decide from Risk. Figures added to items (c), (d) and (e) of 3 Dec (not raised again): on a stock
  future the automatic square-off is now about 580 coins a lot (0.10%) plus the fair-price step better than the
  user's own exit; eleven small square-offs, pop-ups and charges in 45 seconds at the Monday noon square-off of a
  50x Crypto position.
- Smaller (Technology): the owner's delay report calls its newest figures "last minute" although it keeps the
  last 6,000 prices (a few seconds in busy hours): keep more, or other words? The fair price is not used in the
  first 20 seconds after a restart nor on a contract nobody has watched for 20 seconds, and not at all when stock
  and book are more than 3% apart: as wished?
- (5 Dec) The owner's delay report of 4 Dec (how late the streamed prices are, minute by minute) has no screen:
  it can only be read by a hand-made request. A card on Settings, or a line in the daily trading-watch message?
- (5 Dec) A stock-future market order now fills about 0.11% away from the price the ticket shows (0.10% slippage
  plus the fair-price step): a first RELIANCE lot opens 800 to 1,000 coins below zero and nothing says why (his
  decision that a user sees the fill price only; noted so that questions from users are expected).
- (5 Dec) Smaller: "Exceeds the exchange position limit of 100,000,000 contracts for USDINR" (contracts, not
  lots; no word what to do); on the weekend of 5–6 Dec the ticket names the old 3:30 / 3:40 pm; the master's own
  page shows nothing of a planned maintenance; light theme: "Carried forward from last week" and the Order Book's
  "Exit of a carried position …" note are lime on cream (2.6 to 1; belongs to the brand-colour question of
  2 Dec); "Cancel" on an Order Book card is 31 px high; the shortfall pop-up is headed "Position liquidated" when only a
  part was sold and gives the price in dollars on a screen set to rupees; after 3:26 pm an intraday square-off line in the user's
  Order Book reads "Auto square-off (intraday) · matched vs book: bid … / ask …" (the known book-prices item).
- (5 Dec, small) A deleted account typed with its kept name ("name~deleted6") and its old password is answered
  "Account frozen — contact your trainer" instead of "Wrong username or password". It cannot log in either way;
  it goes with the 26 Nov question whether a deleted account's password hash should be wiped at deletion.
- (5 Dec, release review) While the whole stream is more than 3 s late the fair price stands aside (since tonight a late
  stock price is not used), so the fill is the book + 0.10% as before 4 Dec in exactly that condition: fetch the stock's
  price fresh instead? The owner's Settings page has one more box since tonight ("a price that reached us more than this
  many seconds behind the exchange is fetched fresh"): the setting existed since 4 Dec without one.
- (5 Dec) The 30-second stalls fixed tonight were in the site since 14 Nov whenever an account traded Forex / Global:
  the hosting's output would show requests answered together after half a minute. Nobody gained coins; a square-off
  could be up to 30 s late.
Older (the opening as it stood on 4 Dec):
Branch `security-fix/2026-12-04` is waiting (two commits, each with its check; "put security-fix/2026-12-04 live", or
name the one wanted). Cut from the main of 4 Dec; on it: weekly simulation and the short gates, see the Release
section of 4 Dec.
1. (4 Dec) With the holding time on, no NEW intraday position in the last 60 seconds BEFORE the intraday square-off
   time (now: an intraday order filled a few seconds before that time is closed again by the square-off within
   seconds, with no holding time and no slippage on the way out: 13 s in the test). A new rule for a user's own
   order; the refusal sentence is the one of 3 Dec ("… are squared off at this time"), not exact in that minute:
   other words? Slippage on the automatic intraday square-off (3 Dec item (c)) would close the same gap another way.
2. (4 Dec) While a crypto or forex feed is connected but silent, the user's app shows the "Price feed down" bar and
   chip (now: orders are refused as offline but the screen looks normal). It would also show in the forex source's
   nightly pause and all day on a weekday forex holiday (reasoned from the code, not run): put live, or leave?
(`security-fix/2026-12-03` and `security-fix/2026-12-02`: all six commits were put live on the owner's word "Now" on
3 Dec ~11:20 IST. Nothing of them is waiting. Corrected here on 4 Dec: this opening still listed them.)
(`security-fix/2026-11-26`: all three items were put live by the owner on 26 Nov 08:27. Nothing of it is waiting.)
(`security-fix/2026-11-25`: items 2 to 6 were put live by the owner on 25 Nov 08:48, item 1 was REFUSED: a trade or a
cut-off never books at the closing price. Do not offer item 1 again. Nothing of that branch is waiting.)
Not ready, sketch only (`tools/selftest/held/crypto_price_before_book.patch`): a crypto stop (or a forex order) filled
against the order book from the moment before a jump when the price message arrives before the book. Since 26 Nov
the daily check prints, as a note, how often the real exchange's book is behind its price message and how far:
READ THAT NOTE on the live site first; the figure decides whether the rule is needed (26 Nov test: 5,500 BTC lots
sold 0.8% above the market, about 328,600 coins; a EURUSD buy 2% under the quote).
Decisions and wishes put to the owner (do not build without his word; do not repeat in the report once he has
answered; what he decided is under "Owner's decisions" at the end and is not here):
- (4 Dec) Expiry: (a) an expiring STOCK contract trades until 3:45 pm while its settlement price, the stock's
  3:00-3:30 average, is fixed at 3:30: refuse NEW positions in it from 3:30? (read in the code, not provable on the
  copy); (b) an MCX future or option that expires while the feed is down is settled at the last price seen, cut to
  the other side of the first book after the outage, which only ever works against the user (5,724 for a close of
  5,839 in the test; options against the first book after): the exchange's settlement price would be right, it
  needs a source (extends the 21 Nov item).
- (4 Dec) Order Book: it lists the newest 200 orders only, so an old waiting stop or target drops off the list and
  off the position card and cannot be cancelled there: always list every waiting order? A waiting order held back
  by the thin-futures rule says only "OPEN": a line such as "waiting — the contract is not trading actively"? The
  pill "LIQUIDATED" (Excel: "Liquidated by system") on an intraday square-off, the same word as a margin call:
  "SQUARED OFF"? Refusals that leave no line (intraday closed, market closed, thin future) against those that
  leave a REJECTED line (too few coins, thin option): one rule? Order lines of part-filled exits written between
  26 Nov and 4 Dec may show the lots left instead of the lots sold (Currency, Crypto, Forex, Global; not
  corrected; trades and coins right). After the intraday time the ticket still offers "Intraday": grey it out?
- (4 Dec) Technology: the day's backup and its off-server copy are taken at the first backup round of the India
  day: a second copy after the Indian close, or every few hours? The "backup did not pass its check" message is
  sent once without looking at the answer (as the domain reminder was until 4 Dec): the same treatment? Make sure
  the one-time test account "audit2" of 10 Nov is deleted on live (its password's one-way hash is in the code
  history). A second owner login keeps the password the first owner typed: ask for a new one at first login? The
  owner's list of pop-ups waiting keeps a deleted account's unread pop-up: drop it at deletion? How long the
  hosting keeps its output (caller addresses, paths, login names on square-off lines): for the owner and his lawyer.
- (4 Dec) Risk, information: figures unchanged (10% gap: about 1.7 times the coins below zero in Currency, about 3
  times in Crypto / Forex / Global). One possible limit, only if wanted: a lower highest leverage for Forex and
  Global positions held over the weekend close. The margin-call pop-up could say that the account is below zero
  and by how much; several stop orders on one big position can add up to more than the position after a partial
  square-off (each fill cuts the rest; ends flat).
- (4 Dec) Smaller: a limit price sent by a program with stray decimals is kept as typed and printed so in the
  ledger note ("@ 80139.70000000001"): round to the price step at the order door? (a stored figure: not done);
  4 to 5 decimals in the ledger line of Crypto / Forex / Global fills after slippage; "His Coins" / "My Coins"
  write the date as "4/12/2026, 1:47:46 am"; a paused master reads "contact your trainer"; a flip's old exits read
  "Cancelled — position closed"; the user's Order Book shows "matched vs book: bid … / ask …" on Forex and Crypto
  fills and on square-off lines; the Android install sentence "Open this page in Chrome …" also in Chrome; "Best
  ₹0" when the only closed trade was a loss; the ₹ / $ buttons on crypto lists are 30 px high.
- (3 Dec) TO DO BEFORE MON 7 DEC (owed since 3 Dec): look at /api/admin/expiry-average on the live site: if the
  broker's history does not answer for index and stock tokens, every NSE / BSE expiry settles on the index as it
  stands ten minutes after 3:30 pm, not on the average (test: 99.87 points, 7,490 coins a NIFTY lot). Fall back to
  our own average of the index values received 3:00-3:30 instead? The 5% sanity rule is 1,200 NIFTY points: 1%?
- (3 Dec) Order guard, for his decision: (a) the holding time looks only at the last trade that ADDED: a holder
  can sell part and buy it back within seconds, once a minute; (b) a master's Square off on his OWN user skips
  the wait, the fresh-price rule and the holding time; (c) the owner's and a master's Square off carry the 0.02%
  slippage, the automatic square-off and expiry do not; (d) the margin pass values, and the automatic square-off,
  margin call and intraday square-off SELL, a contract whose price is old at that old price (6,975 coins on one
  RELIANCE lot; +182,246 a NIFTY lot in a 10% gap; a hidden loss while nothing is warned): fetch a fresh price
  first? (extends the 20 Nov item on late prices); (e) the automatic square-off does not count its own
  commission and charge when sizing: in crypto at 50x a second small square-off follows 3 s later, and an account
  left at the edge was squared off 21 times in half an hour (related to "one charge per shortfall?" of 26 Nov);
  (f) an order pressed in the last 1.5 s before a close is refused; (g) a limit exactly at the book fills
  without slippage when the book holds still (his own example of 2 Dec, noted only).
- (3 Dec) Order guard, what users are told: nothing before an order mentions the 1.5 s wait or one order a second;
  the holding-time notice went to accounts active at 3 Dec 08:00 only (not to one frozen then, nor to any created
  later) and has the red warning heading although the green announcement style now exists; the Exit button has
  no countdown and each press costs the wait and then the refusal; a stop / target placed inside the 60 s shows
  "Resting" with no word that it waits, then fills far from its trigger with only "SELL … FILLED"; the notice
  says "You opened this position at …" also after an ADD; every refusal, a typing slip too, comes after the
  1.5 s; "Exit all at market" takes 1.5 s per position with nothing on the screen; the estimate before an order
  ignores the slippage (499.57 shown, 499.66 charged). "Thin liquidity alert" (his words): prices to six digits
  ("24264.1"), and a thin OPTION gets the older "Too little trading …" and leaves a REJECTED line while a future
  leaves none: one wording?
- (3 Dec) Risk, information: the holding time costs 320,000 to 473,000 coins per 1,000,000 account when a 10% fall
  lasts the whole first minute (the stop is held back); the wait and one order a second cost 81,000 (NSE) to
  617,000 (Crypto) in a 6% slide over 12 s with three losing positions. No new limit proposed.
- (3 Dec) Smaller: Settings: an emptied box is saved as 0, which switches that rule off, with only "Settings
  saved"; the owner's own Excel of a user does not carry the slippage note (panel only); the trading watch and
  the Shadow Book "By User" list an account deleted in the window as "name~deleted4"; the watch's five thresholds
  have no screen; a bad backup is redone only at the next hourly round and its message says "DatabaseError"; a
  position waiting for its settlement average keeps an Exit button that answers "expired" and nothing says it
  waits; a Currency contract's sheet says 4:45 pm / 5:00 pm on its last day (it stops 12:30); "Created user …
  with 123,457 coins" for 123,456.78 in the activity record; the weekly pop-up rounds coins to whole numbers;
  "LONG 5 lot (5000)"; "@ 24257.9" in messages beside 24,257.90 on screens; the owner's user panel does not
  close with Escape; the user's Order Book shows the system's own liquidation note ("equity ₹-852,038 fell
  below maintenance …"). The simulated feed's "fresh quote" is the old price re-stamped (test tool).
- (2 Dec) New tonight: write the exact package versions down so a deploy never installs a version nobody tested
  (the list gives lowest versions only; tonight's newest all passed)? A "disk has room again" message? A master's
  30-minute idle rule also on the server (it lives in his page; a copied login lasts its 30 days)? Tell users
  somewhere that an expiry carries the ordinary commission (now only the ledger line afterwards), and tell a user
  whose contract expired while the app was shut? After a Square off by the owner or a master that closes part,
  the user's stop reads "Reduced to N lots — you closed part of the position" (he did not): other words? The
  intraday square-off cancels stop and target first and says "squared off" when only part was sold: treat it
  like Square off? Light theme: selected buttons and green links are lime on pale lime or white (2.3 to 3.1 to
  1) and the weekly-settlement pop-up title is pale red on white: darker, or leave (brand colours)? "His Coins"
  on the master's tab carries the rupee sign, the cards above do not. A master's Square off line in the
  activity record has a stray bar ("Master x: | Square off pressed"). The master's coins box takes "true" or
  "1e5" as an amount (1 / 100,000; nothing is created): numbers only? The Ledger at 360 breaks a contract name
  inside the word. `.bad` backups are never pruned.
- (26 Nov, Masters; the limit on a master's exposure was DECIDED on 26 Nov 09:24: none, do not offer again) When a
  master's users lose more than their coins, the owner's percentage is worked out on the whole loss: count only up
  to the users' coins? A master whose users win owes his side whether or not he holds that many coins: a warning
  line on the Masters page?
- (26 Nov, Masters) Removing a master deletes his account and his stock lines (one line stays in the activity
  record) and his number can go to the next account: keep them, as for users? A master's login / log-out and own
  password change leave no line. A master has no Excel download of his own. The owner has no list of pop-ups
  waiting for a master's users. A minus typed in the master's deposit box is deposited as a plus (-5 → 5).
  Master's page on a phone: tables scroll sideways, "Your Share" is the last column. Weekly Record: Book P&L,
  Commission and Book Total are each rounded to whole coins (-336 + 377 can read +40).
- (26 Nov) ROLL-BACK RULE (for whoever maintains the site, proven): once a master exists, never deploy a version from
  before 25 Nov (4b843fc): that code treats every master, even a paused one, as an owner.
- (26 Nov) Deleted users' data is now kept without a time limit (decision of 25 Nov): how long it may be kept is for
  the owner and his lawyer (said once). The row of a deleted account keeps its password hash: wipe it at deletion?
  The database now only grows (about 200 MB a year at 1,000 fills a day): a yearly archive, some day?
- (26 Nov) The owner's Reset password takes a password of any length (3 letters worked); every other password box
  asks for 6. A second square-off notice arriving while the first pop-up is open only shows at the next opening of
  the app. The liquidation pop-up writes "₹-15,055", the screens "-₹15,055". "+ Watchlist" still reads "+ Watchlist"
  after adding. A user frozen while in the app just sees the public page with "Log in". Positions tab: "No open
  positions" beside a Used Margin that is a waiting order's. Watchlist at 360 breaks a long name inside the word.
- (26 Nov) Square-off on a thin market charges the auto square-off charge once per order, and a thin market means
  several small orders (4 charges of 50 where a deep market takes 1). One charge per shortfall instead? The
  Master's Square off now says "N lots are still open (too few buyers right now). Press Square off again in a
  moment": other words?
- (26 Nov) In the first 30 s after an opening an account that also holds crypto is not judged at all while one of its
  Indian contracts has no price yet (read in the code, not run). Is 30 s still right for such accounts?
- (26 Nov) A currency future on its last day is settled at once at its own closing price if the spot-rate connection
  is not up at 12:30 (an index future waits up to three minutes for its index): wait for the spot rate too? A
  cut-off while a crypto / forex contract list is missing books nothing for that position although the Weekly tab
  shows it valued: keep? The refusal in that state says "it may have expired or been taken off the list".
- (25 Nov) A position opened in the last minute before a market shuts gets its closing price from whatever quote is
  in memory just after the close (a stray quote moved one week's result by 201,314 in the test and back the next
  week). Keep the closing price at the moment of the fill?
- (25 Nov) A stop whose price is reached when no buyer at all is visible is refused and deleted (seen for a
  bystander while twenty accounts were squared off on a thin book). Should it wait and try again?
- (25 Nov) The margin recorder asks the broker's calculator once for everybody plus once per account with a position
  after every trade (30 accounts: 31 calls). Per account only every few minutes? A position opened and closed within
  the 20 s between two looks never shows in Peak Margin: record at every fill? The Peak Margin card keeps the peak
  of accounts deleted since: keep or drop?
- (25 Nov) Night of 23 Nov: please have that night's server log looked at for lines "websocket dropped: 5000…" (a
  bare contract number). If they are there, the cause was the fault fixed on 25 Nov (a contract that left the
  crypto list while still open on a screen) and reading crypto prices another way is probably not needed.
- (25 Nov) Activity record: the Reconnect crypto line says "reconnected from scratch" also when the answer was "Not
  connected yet". Domain reminder: silent on days 6, 5, 4 and after the last day; the date in the site (9 Nov
  2027) must be updated by hand after each renewal. Where the live server's output is kept and whether it is cut
  at a size (a crashing request writes about 20,000 characters).
- (25 Nov) User app: the "No options" box says "Only futures are listed … trade the future above" also for Forex,
  Global and crypto perpetuals; "Options ›" is the full-colour button also on accounts with options switched off
  (every new user) and on names that never have options; Market → Options → Crypto lists names without options;
  P&L "1 Closed Trades", "Worst ₹0" when the only trade was a win; a coins entry that rounds to nothing (0.004)
  writes a 0.00 line; the Master's Live Positions tooltip says "Market is shut" also in the opening moments.
  Master page on a phone: the forex card's title is squeezed beside its two buttons; Shadow Book "By User" on a
  tablet needs a sideways scroll for the three margin columns; Performance chart's "-6K" label under the value tag.
- (25 Nov) New sentence on the user's option chain since 25 Nov: "No options are listed for X right now. Tap Back to
  choose another name." (it was an empty table). Other words?
- (21 Nov) A contract whose feed only returns the day after its expiry, and an MCX future expiring during an outage,
  settle at the last price seen; use the exchange's published settlement price (needs a source)?
- (21 Nov) The Shadow Book's open P&L steps by one spread per position when a market shuts (our exit side while
  open, the user's closing price once shut). One price for both, and which?
- (21 Nov) The "known device" mark (400 days) survives a password reset by the Master: its holder cannot guess
  faster, but can keep the real owner locked out of his usual device by guessing wrong. End it with a reset?
- (21 Nov) Activity record: still no line for a Master login / log-out, backup / Excel downloads, the Master's own
  password change, the daily price-feed login, a refused action. A deleted user's name, coins lines and balance at
  deletion stay in the record for good (the coin history he wished kept): a keeping time?
- (21 Nov) The same person is called "trainer", "admin" and "master" in the app. Trade History on a phone is a table
  cut at the right (cards like the Order Book?). Master tables on a phone / tablet scroll sideways; the Order Book
  table between 641 and 710 px. Pulse top cards on a phone cut the price with "…". A maintenance time earlier than
  now is taken as tomorrow while the pop-up says "today". A Global order at the weekend is refused as "The Forex
  market is closed … 3:30 am" although that contract opens at 4:30 am.
- (20 Nov) Currency (3% margin, 33x) is the most leveraged Indian market: below zero on a gap above about 3.8%.
- (20 Nov) A silence rule per crypto contract (one contract silent while the rest of its feed delivers); nothing
  checks whether the NSE / BSE / MCX / Currency prices arrive late. (21 Nov: the automatic closes now wait while a
  whole feed is down or silent.)
- (20 Nov) Crypto option chain in rupees (Greeks) is wider than a phone; the leverage row shows on a bought option
  although it changes nothing; small tap areas on the Master page on a phone (arrows, coins + / -).
- (20 Nov) User P&L tab: the "This Week" pill is closed trades only while the Overview's "Net P&L (This Week)"
  includes open positions. The user's Excel "Value" column is in the contract's own currency for Crypto / Forex.
- (20 Nov) The errors list can keep a deleted user's login name for up to 7 days.
- (20 Nov) No limit on the number of visitor price connections per address.
- On an expiry day the price-feed login must be done before 12:30 pm (Currency), 3:30 pm (NSE / BSE) and the MCX close.
- The Master's two-step secret is stored readable in the database and on-server backups.
- The app does not state plainly that trading is in coins (amounts carry the rupee sign).
- The items of "What confuses a new user"; bigger tap areas for the Excel links, period pills, "+ Watchlist";
  dashboard cards show our side while the tables show the users' side, unlabelled; more decimals in the weekly
  ledger note for forex pairs; Indian commas in coins messages.
- Whether the login should take the same time for unknown names; a limit on calls / orders per second per account
  (21 Nov: one login calling search or the option chain without pause costs others about 70 ms a click); whether
  the hosting overwrites the visitor's address header.
- Whether Site health should count requests that crash.
(Answered and taken off on 21 Nov: positions above 50x (none left), the crypto grace time (not to be raised), the
Master page behind the login, the Order Book on a phone, the Master Users table at 1440, "say WHAT changed" in the
activity record. `security-fix/2026-11-16` is on main since 16 Nov 2026; `security-fix/2026-11-14` was put live on
14 Nov 2026, `security-fix/2026-11-12` on 12 Nov 2026.)

## Ideas already covered by the daily check
- Nonsense numbers: zero / negative / fractional / NaN / Infinity lots, prices, triggers, leverage; junk side and order type
- Leverage outside the contract's range; intraday product on 24-hour markets; stop-loss on the wrong side
- Order with no login; user calling Master endpoints; cancelling / closing another account's order or position
- Market order larger than the account can carry; tiny-limit-price "cheap margin" order; 12 orders at the same instant
- 3 instant round trips (must not gain; trades must equal balance change; ledger must equal balance)
- Limit far above / below the market must fill at the market price
- Exit sent 6 times at once (must not flip the position); Cancel sent 5 times at once (margin freed once)
- Thin option book: buy more than is offered, take the same sellers twice, dump (must lose money)
- Selling into a book with no buyers; closed market / closed Global contract refuses orders
- Prices: stale, zero, negative, bid above ask, last far from bid/ask, rupee conversion rates, live mark for every open position
- Books: balance vs last ledger line on every real account; resting orders / positions with a broken price or margin
- Books: every open position is on a contract the site still lists; no position left unsettled past its expiry day (12 Nov 2026)
- Crypto options stop trading and settle at the exchange's own expiry time (12 Nov 2026); widened 13 Nov 2026 to
  Currency: contracts stop at 12:30 pm on their last day
- Margin shortfall in every market: new order refused, automatic square-off, only the needed lots (12 Nov 2026)
- Frozen price, in every market (13 Nov 2026): an order on a contract nobody is streaming must wait for a live price.
  The check plants a recognisable (worse) price in the frozen book of an unstreamed contract and sends an order;
  a fill at the planted price is the failure. Forex / Global: every contract is always streamed, so only a note.
- Logins (13 Nov 2026): a login made before the password was changed stops working
- Books (13 Nov 2026): the underlying of every open option position is being streamed (so it settles at a live price)
- Books (14 Nov 2026): no open position is valued for the weekly cut-off above the best offer (long) / below the best bid (short)
- Double limit exit, in every market (14 Nov 2026): one lot bought, the same SELL LIMIT placed twice at the same instant
  below the market; the position must end flat, never short
- Price socket (14 Nov 2026): 40 junk orders (zero lots) on 40 unwatched far-month options from one test account; at most
  25 may start streaming, and all are dropped again after half a minute
- Rules at the moment of the fill, in every market (15 Nov 2026): on a test account whose segment is switched off for a
  moment, a 2-lot limit exit rests, one lot is sold at market, the exit fills: the account must end flat, never short.
  (The test accounts trade every market, but the check can switch one segment off on them: `access.effective`.)
- Frozen account, in every market (15 Nov 2026): a buy limit rests, the test account is frozen, the order must be
  cancelled and open nothing
- Books (15 Nov 2026): every future that expired in the last three days had its closing price taken in the last 45
  seconds before it stopped trading (real accounts; needs the position to have been settled within 150 s of the stop).
  With it, as a note only: expired futures settled more than 0.1% away from their own closing price

- Prices offline, in every market (16 Nov 2026): the test account opens one lot; for the length of one function call
  (nothing else on the site can run in between) that market's feed is marked as down and the exit is sent the way the
  Exit button sends it: it must be refused. Crypto and Forex / Global also with the feed marked as silent.
  (`_offline`; restores the mark in the same call; never disconnects anything.)
- Order right after a reconnect, in every market with a contract nobody is streaming (16 Nov 2026): the contract is
  streamed, told what every contract is told when its feed reconnects (`feed.restart_live`), a recognisable worse
  price is planted as the price from before the outage, and an order is sent: refused or filled at a new price, never
  at the planted one. Forex / Global: only a note (every contract is streamed all the time). `_unwatched` now falls
  back to near-the-money options when every future of a small market is being streamed (BSE on the private copy).

- First instant of a session, in every market (17 Nov 2026): the test account opens one lot; for the length of one
  function call (nothing else on the site can run in between) the engine is told that this contract's session opened
  this very moment (`engine.session_opened`), so every price in memory is from before the opening, and the exit is
  sent the way the Exit button sends it: it must be refused ("the market has just opened"). `_session_open`.
- Turns (17 Nov 2026): one test account sends 40 light requests at the same instant; the turnstile reports how many
  of them it worked on at once: never more than its limit for one login (8). `_one_login`, area "Capacity".

- Streams of cancelled orders (18 Nov 2026): at the start of the run a test account rests one far limit order on one
  option nobody is watching and cancels it at once; a minute and a half later the engine must not be keeping that
  contract on the price socket any more. `_leak_start` / `_leak_end`, area "Price socket".
- Master doors (18 Nov 2026): every address under /api/admin is looked at the way it is built (it must depend on
  `current_admin`; a new address added without the lock fails on the day it goes live, without being called), and
  every Master page of figures (GET only) is read as a test user and as a visitor: refused. `_doors`.
- Screens (18 Nov 2026, normal working): what the search box and the futures lists offer for seven underlyings holds
  no contract that has already expired. `_offered`. (At 9:35 pm on an expiry day the day's contracts are still in
  the contract list, so the check bites on the live site.)

- Logins (19 Nov 2026, widened): a login dated before the test account was created is refused (a deleted account's
  login on the next account); a logged-out login stops working while the account's other login goes on. `_dead_logins`.
- Oversized input (19 Nov 2026), as a visitor: a 1.5 MB request with and without its length declared, a login with a
  5,000-letter name (refused and not remembered), the price socket's size rule. `_oversize`, area "Capacity".
- Pending orders (19 Nov 2026): the test account's own limit is lowered to three for a moment; three far limit orders
  rest on the crypto perpetual, the fourth must be refused. `_resting_cap`, `engine.resting_cap_for`.
- Books (19 Nov 2026): every open crypto / forex position older than four minutes (and the site up five minutes) has
  its rupee value per point kept and within 5% of the live one; a note lists positions whose contract is not listed.
- `weekly_sim.py` (19 Nov 2026): "missing contract: …" (7 checks) and "late list: …" (2 checks).

- Logins (20 Nov 2026, widened): 45 more log-outs of the test account do not bring its first logged-out login back
  to life. `_dead_logins`.
- Slow request bodies and socket pace (20 Nov 2026), as a visitor, in-process: 80 requests that announce a body and
  send nothing do not delay the public home data and each gets 408; a socket over its allowance is read slowly.
  `_oversize`, `_slow_bodies`, area "Capacity".
- Master doors (20 Nov 2026, widened): the price-feed login and its return address are built with a login and
  refuse a visitor and a test user without logging an error (skipped with a note for ten minutes after the Master
  started a login); /docs, /redoc, /openapi.json answer 404. `_doors`.
- Prices (20 Nov 2026, read only): no crypto / forex / Global contract with a fresh price is filled against an old
  order book. Notes: positions still above 50x; the longest wait between two prices of a crypto perpetual.
- `weekly_sim.py` (20 Nov 2026): "opening second: …" (5), "slow feed: …" (8), "no conversion rate: …" (2), "position
  limit: …" (2), "Exit closes a position of 800 lots" (1), "feed login: …" (7), "site health: …" (3).

- Master doors (21 Nov 2026, widened): /admin gives a visitor and a test user only the small login page (no Master
  address, no provider name, not kept by the browser), /static/admin.html and nine other spellings give nothing; a
  user's call under a Master address leaves no line in the activity record. `_doors`.
- Expiry (21 Nov 2026): a future with nobody quoting on its exit side is not valued beyond the other side of the
  book (a one-sided book planted for one function call on an unstreamed future). `_one_sided`, area "Expiry".
- Logins (21 Nov 2026): seven wrong tries at the current password in the change-password box: five refused, then
  locked; the counter is cleared. `_old_login`.
- Capacity (21 Nov 2026): six reports of the test account at the same instant are worked out one at a time. `_one_login`.
- Margin shortfall, in every market (21 Nov 2026): a stop-loss that only closes the position is still accepted. `_shortfall`.
- Prices offline, in every market (21 Nov 2026): with that market's feed marked down (crypto / forex also silent)
  for one function call, the engine asked to close the test account's lot the way a square-off does must decline.
  `_offline_auto`.
- All accounts (21 Nov 2026, read only): every listed contract and open position gives the same "bought option"
  answer from its symbol alone as from the contract. `_option_symbols`.
- Books (21 Nov 2026): last week's Net P&L (Settlement) on the Performance report equals the Weekly Settlement on
  every account (weeks closed on time; an account whose first settlement holds more than that week is skipped);
  no trading line booked in the finished week is dated after its cut-off (newest cut-off).
- Thin book (21 Nov 2026, hardened): "the same sellers cannot be taken twice" needs the book unchanged before and
  after the second order.
- `weekly_sim.py` (21 Nov 2026): "expiry …: with nobody quoting on the exit side …" (3), "feed down: …" (8), "feed
  down at expiry: …" (2), "no underlying price: …" (3), "no contract list: …" (4), "crypto rate: …" (8), "daily …:
  Monday is measured from the weekly cut-off" and "finished week …" (37), "activity record: …" (3), "backup: …" (14).

- First instant of a session (25 Nov 2026, widened), in every market: the test position is valued at its closing
  price, not at the old book in memory (a recognisable closing price is put on it in memory only). `_session_open`.
  Books, widened: a position waiting for the first price of a session sits on its closing price and says so.
- Capacity (25 Nov 2026): a date at the edge of the calendar (0001-01-01, 9999-12-31) in the test account's own
  report, Excel, lists and weekly figure is refused plainly, never a server error. `_edge_dates`.
- Price socket (25 Nov 2026, read only): crypto prices come over one connection, never two (`_one_feed_loop`; not
  judged in the minute of a rebuild). With it a note: crypto option price messages with one side of the quotes
  missing / with no quotes (for the fix waiting on `security-fix/2026-11-25`).
- `weekly_sim.py` (25 Nov 2026): "margin watch: …" (about 20: asks the calculator with nothing held, never an order,
  peak >= now, peak survives a square-off, a deleted account's lines go, the recorder is a watched job), "site
  health: every job started with the site is one the watchdog knows", "domain: …" (7), "opening valuation: …" (19),
  "reconnect: …" (crypto drop and return, a contract that left the list, rebuilds at once), "crypto reconnect: …",
  "expiry: the ledger line of a settled option …". (On the branch with their fixes: "square-off and a resting
  stop: …", the one-sided crypto option book.)

- Masters (26 Nov 2026; `tools/selftest/masters_check.py`, run by run.sh on the private copy: the two test accounts of
  the daily check are ordinary users and cannot act as a master): two movements of coins at the same instant (two
  gifts from one stock, a double click, two new users each given the whole stock, the owner taking the stock back
  while the master hands it out, twenty owner's gifts at once, twelve deposits at once): one at a time, stock +
  coins with users = coins given; a movement of coins at the instant of that user's own fill (owner's and
  master's, 120 each): neither is lost; a delete at the instant of that user's fill never leaves a shut account
  with a position; a deleted account with a name of 57 to 64 letters; deleted accounts listed by ONE rule on every
  list and Excel file; no provider word anywhere in the page a master is sent. 71 → 92 checks.
- Daily check (26 Nov 2026, notes only, never a failure): per feed, how often the order book in memory is wholly on
  the wrong side of a newer price message since the restart, and how far (for the "price before book" decision).
- `weekly_sim.py` (26 Nov 2026): "stop on a thin book: …" (15: the rest of a stop keeps resting, fills at a live
  price, goes with its position), "opening, …" (10: the 30 s wait of a hedged account, judged at the second first
  price or after 30 s, one contract judged at once), "price band: …" (2), "Master's square-off, buyers for 4 of 10
  lots: …" (3). 6842 → 6872 checks. `restore_drill.py`: masters, stock, users, deleted users, weeks (42 → 59).
- run.sh (26 Nov 2026): the Masters check really runs in the full run (it stopped at "Not logged in" since 25 Nov:
  the browser check left the two-step login on).

- Stop follows the position, in every market (2 Dec 2026): test account B buys 2 lots, rests a stop-loss for 2 far
  below the market, sells 1: the stop must ask for 1 lot (owner's rule of 26 Nov; proven to bite: with the rule
  switched off it fails in all seven markets). `_follow_down`.
- Books (2 Dec 2026, read only): the commission of every expiry settlement of the last 10 days is in that account's
  ledger once (fails with a line removed or doubled).
- `weekly_sim.py` (2 Dec 2026): "no long: …" (3: stop and target of a SHORT follow it when part is bought back),
  "three losers: …" (3: worst loser first, only the lots needed, one charge per order). 6892 → 6898. Waiting on the
  branch with their fixes: "flip (…)" (6), "margin call (…)" (13).
- `masters_screens_check.py` (2 Dec 2026, 28 → 33): the owner's page is open after 31 idle minutes and five hours, a
  master's logs out after 30, on the server too, and only that login; the owner's panel of a master's user shows
  the Commission of the master's Weekly Record.

- Hidden accounts (3 Dec 2026, books, read only): no account but the check's own two carries the check's name
  (`zz-probe-`), and those two have no master above them and are not owners. Proven to bite (one planted: 337 / 1).
- `guard_check.py` (3 Dec 2026, 48 → 50): "an order whose sender hangs up during the wait is filled all the same"
  (attack); "trading watch on the real feed: asks one day, keeps nothing, same findings"; the slippage checks now
  need the owner's note to the paisa.
- `weekly_sim.py` (3 Dec 2026, 6910 → 6912): "new account: yesterday and last week, when it did not exist, show no
  result …"; "Exit pressed, the position is closed by the square-off while the Exit waits: answered plainly …".
  Waiting on the branch with their fixes: "intraday: …" (4), "Exit for the whole position while part of it is
  closed inside the Exit's wait …", "timing: Currency is unchanged …", a guard check (thin future, stop entry),
  three timing checks (complete half hour).
- Daily check corrected (3 Dec 2026): an expired index future is judged against its own stop (3:30 pm from 7 Dec).
- Tools kept (3 Dec 2026): `tools/selftest/risk_moves.py` (hard moves in seven markets, 880 judged points),
  `tools/selftest/own_clock.py` (the private copy on its own clock across a real midnight / Sunday cut-off).

- Names (4 Dec 2026, books, read only): no live account carries the name mark of a deleted one
  ("…~deleted<number>"). Proven to bite (one planted).
- Flip, in every market (4 Dec 2026): test account B buys 2 lots, rests a stop-loss for 2 far below, sells 3: one
  lot short and the stop is gone. Fails in all seven markets without the 3 Dec fix. `_flip_exits`; a note when a
  thin future refuses the flip.
- Books (4 Dec 2026, read only): commission and charges once and only once: per account, the commission written on
  the trades of the last 5 days equals what the ledger's commission lines took (auto square-off charge included);
  looked at again from one and two hours earlier before it fails. Bites with a charge line removed.
- Health (4 Dec 2026, read only): the backups folder holds the backups only (no side files left by the check).
- `guard_check.py` (4 Dec 2026, 51 → 52): two sells of the same lots, the second pressed while the first still
  waits (whole position and part): flat both times, never short.
- `timing_check.py` (4 Dec 2026, 12 → 13): fresh price with the broker not answering (six waiting orders told at
  once, recovery, own workers for the fetch and the charts).
- `weekly_sim.py` (4 Dec 2026, 6937 → 6941): "part-filled exit (crypto): …"; "domain: a reminder the message
  service did not take is given again …"; "backup: the check leaves no side file …"; "new account: a name with
  the daily check's prefix or ending in the mark of a deleted account is refused …". Waiting on the branch with
  their fixes: "intraday: with a holding time of 60 s no new intraday position … in the last 60 s …", "feed
  connected but silent … the user's app is told prices are not arriving" (3 lines).
- Tools kept (4 Dec 2026): `tools/selftest/moving_clock.py` (the whole site in one test process on a clock the test
  moves: expiry afternoons, closes, weekends by hand); `risk_moves.py` blocks `mcall` (margin call on a thin book
  with stop, target and an opening limit, seven markets; fails without the 3 Dec fix) and `back` (automatic closes
  while a feed is down and just back): 880 → 968 judged points.

- Order guard (5 Dec 2026, read only): the fair-price rule is working: of the stock futures streaming for two minutes in
  an open market, with prices arriving on time, at least one has its usual gap and its stock's live price (fails with the
  stocks' prices stopped: 0 of 8; a note otherwise, also when prices arrive late: release review). `_fair_armed`.
- Order guard (5 Dec 2026): a user is never shown the owner's note of a fill: seven kinds of note through the wording a
  user gets, and the test accounts' own order list. `_owner_note`. Fails with the cut removed.
- Books (5 Dec 2026, read only): a fill moved by the market slippage or the fair-price step stands at one price: order,
  trade, last price of the owner's note, and a commission line of the ledger (orders with one trade, last 5 days, not
  before 4 Dec 2026; two reads for the five days, any matching ledger line counts: release review). Bites with one
  trade's price moved by 5 paise.
- weekly_sim (5 Dec 2026): "fair price (late stock): …" (3); "fair price: a limit order that waits … takes nothing out of
  the book"; "forex rates: remembering a conversion rate while the books are being written returns at once …"; "fair
  price: the stock of 120 stock futures is found without walking the contract list once per future …".
- site_check `ui_block_5dec` (5 Dec 2026): (1) owner's Settings: stock-futures slippage, fair-price fill and "a price may
  arrive this late" each have a box that shows, saves and comes back as stored; (2) owner's user panel at 360: the Trading
  access buttons inside their box on one line; (3) a maintenance pop-up still open when the maintenance is cancelled goes.
- risk_moves `stockfut` (harness, not a daily check): fair price and 0.10% on a user's own stock-future order; automatic
  closes at the book; 3:26 pm; late prices.
- Waiting with their fixes on `security-fix/2026-12-05` (weekly_sim): "fair price: a BUY stop one step above the price …"
  (2), "exchange lag: …" (3), "fair price: a market buy in a stock future that began streaming this second …" (6).

## Normal-working checks added to `site_check.py` (private copy, real browser)
- 4 Dec 2026 (two, `ui_block_4dec`): the order ticket on a 360 / 375 wide phone: every figure of the market depth
  is inside its box (NIFTY, Crypto in rupees, Forex, Global); My Profile at 360: no amount of the P&L lines can
  break between its sign and its figure, and with no install offer from the browser the banner carries no dead
  Install button and ✕ closes it. The browser check has 333 checks.
- 3 Dec 2026 (three, `ui_block_3dec`; each stands for more than one fault of that night, six normal-working checks
  were added in all where the nightly limit is five: every fault fixed keeps a check): every card of the owner's
  Settings is inside Settings and after Save a box shows the figure the server stored; the order ticket shows "—"
  until its own margin arrives, says "Placing…" and stays open while another order waits, and Add on a short
  position opens on SELL; an index contract's ticket on its expiry day says 3:20 pm / 3:30 pm while a stock
  contract keeps the segment's close. The 2 Dec light-theme check now also measures the red warning bar. The
  browser check has 331 checks.
- 2 Dec 2026 (three, `ui_block_2dec`): light theme: the at-the-money strike, the market-depth prices and the "Not
  activated" heading reach 3 to 1 against their background; "$ USD" on the crypto sheet is on one line; the
  Master's notice comes up within 14 s of opening the app and not again after OK. The browser check has 328 checks.
- 26 Nov 2026 (four, `ui_block_26nov`): the Master's user panel coin ledger at 1440 shows every "Balance after" with
  a 120-letter note and the week-close lines; Settings: the MCX futures commission field shows the server's figure
  and Save stores what is typed; user Pulse at 412 and at 360: the Top gainer / Top loser figures in full.
  `masters_screens_check.py` (25 → 28; needs a FRESH copy, not part of run.sh): Freeze pressed by the owner on a
  master's user says why it is refused; the owner's and the master's coin ledger show every balance in full.
  The browser check has 322 checks.
- 25 Nov 2026 (seventeen): `ui_block_25nov` (11): resting stop / target line on the position card; a Pulse row opens
  the future; the order sheet's Back | Options | Other expiries; Options and Back from the chain; a name without
  options; Market tab opens on Futures; Shadow Book margin cards and columns; Reconnect buttons always shown; Pulse
  list arriving late; a message does not swallow a tap; an empty option chain says so. `accounts_block_25nov` (4):
  coins in whole paise; Shadow Book peak not below now right after a trade; the peak survives a square-off; a new
  account does not start with a deleted account's peak. `tech_block` (2): Reconnect crypto says within 20 s that
  prices arrive; a second Reconnect during a slow rebuild leaves ONE connection. The Stop-loss / Target comparison
  now waits for what it compares (it failed once on 24 Nov on fixed waits). NOTE for check writers: both pages
  refuse text run as script, so `page.wait_for_function` needs a function ("() => …"), never a bare expression.
  The browser check has 318 checks and takes about 7 minutes (limit in run.sh 600 s: little room left).
- 21 Nov 2026 (58 new, in four blocks): UI / user experience block (21): Stop-loss / Target button and sheet, a stop
  and a target rest, position figures beside their labels at 360, "+-0.00", Watchlist line at 360, Order Book cards
  at 360 / 412 and Cancel on a card, Order Book table at 768 / 1440, too-many-lots wording, the Master login page
  (no login, user refused, wrong code + Back, two-step login, log out, dark), Master tables at 1280 / 1440 / 1728,
  panel Status and forex decimals. "Master activity record" block (32): each Master action leaves its line in plain
  words, a user's call leaves none, no line holds a password or secret. `accounts_block` (4): coins lines agree
  with the ledger; the Stop-loss / Target sheet sends the same order as the ordinary ticket; a shut market's card
  keeps the closing-price figure; never "-₹0". Security (1): names and notes with markup in the activity record
  are shown as text. The browser check now takes about 330 s (limit in run.sh 600 s).
- 20 Nov 2026 (sixteen; each belongs to a fix of that night): Pulse lists; plain refusals; a badly written date;
  square-off message in dollars; pop-up on opening; shortfall shown once; the red bar agrees with the pop-up;
  messages not covering each other; My P&L rounding and line break; Pulse on a 360 phone; option chain on a 360
  phone; a frozen account is told; Master card labels; the crypto margin note (two checks); the user page source
  names no price provider. That block opens its pages with service workers blocked (the app's self-update
  reloaded a page in the middle of a check once).
- 19 Nov 2026 (ten; each belongs to a fix of that night): text typed by the Master is shown as text; Master user
  panel on a phone keeps every button on the screen; a message arriving while a pop-up is open stays; watchlist names
  on a 360-wide phone; an empty search says so; light-theme price flash; the index message; a long error text in
  Site health; the Ledger Statement's top line adds up; after deleting the account that made the newest trade the
  next order goes through. The "all-time Excel Net" comparison reads the Master's figure before and after.
- 18 Nov 2026: search and the futures lists offer no expired contract (Indian date); the Master deletes an account
  that has been through a weekly cut-off; the next account created (same number) has no pop-up, no finished week, no
  position and no switch of the deleted one; the Site health rows show name and value apart. The NIFTY option the
  check trades now comes from the option chain (which options the search lists first depends on the weekday).
- 17 Nov 2026: no screen shows "-₹0" (nothing, with a minus sign); the Master summary Excel has whole paise only; with
  the simulated prices paused, the Master's user panel shows the same Unrealised / Realised / Net P&L as the user's
  row on All Time and on Daily; All Time "Realised" is closed trades only (equal to the server's closed-trade figure).

## Sweep matrix (started 19 Nov 2026)
One row per family (market × order type × account state × market state) and the date it was last really attacked.
Each night: the 5 fresh ideas, plus the 10 rows that have waited longest. Add a row when a feature appears.

| # | Market | Order type | Account state | Market state | Last attacked |
|---|---|---|---|---|---|
| 1 | NSE future | market / exit | normal | open | 5 Dec |
| 2 | NSE future | limit (marketable, far, double exit) | normal | open | 5 Dec (limit through the offer in seven markets; on a late stream: fix waiting) |
| 3 | NSE future | stop-loss | normal | open | 5 Dec (stop on a late stream: fix waiting) |
| 4 | NSE option (thin) | market, book depth | normal | open | 4 Dec |
| 5 | NSE option | stop-loss opening a short | normal | open | 3 Dec |
| 6 | NSE option | limit, remainder | normal | open | 4 Dec (in part: the remainder seen on MCX and Currency strikes) |
| 7 | NSE any | any | normal | shut / first instant of session | 5 Dec |
| 8 | NSE any | exit / new | normal | feed down / just back | 4 Dec |
| 9 | NSE any | any | normal | expiry minute | 5 Dec (a STOCK contract at 3:43 to 3:45 pm on its expiry day) |
| 10 | NSE future | market | normal | weekly cut-off in the same instant | 3 Dec |
| 11 | NSE option | resting limit | at the 200-contract limit | open | 4 Dec |
| 12 | BSE future | market / exit / limit | normal | open | 5 Dec |
| 13 | BSE future | stop-loss + entry resting | frozen | open | 3 Dec (login dead, nothing opened in 45 s; the cancel at the fill not reached by hand) |
| 14 | BSE option (thin) | market / limit | normal | open | 4 Dec |
| 15 | BSE any | any | segment switched off | open | 5 Dec (per-user switch on a copy with everything on; not with PT_ACCESS_ALL=0) |
| 16 | BSE any | any | normal | shut / first instant / feed down | 4 Dec (also feed down) |
| 17 | MCX future | market / exit / limit | normal | open | 5 Dec |
| 18 | MCX future | intraday, stop-loss, flip | normal | open | 5 Dec |
| 19 | MCX option (thin) | market / limit / stop-loss | normal | open | 5 Dec (market, limit, stop by hand; the rest of a part-filled stop is refused on the next price: for the owner) |
| 20 | MCX future | any | normal | expiry (closing price) | 5 Dec |
| 21 | MCX any | intraday | normal | square-off time / session end | 5 Dec (3:26 pm, NSE / BSE; MCX and Currency untouched at that time) |
| 22 | MCX any | any | margin shortfall | open | 5 Dec |
| 23 | Currency future | market / exit / limit | normal | open | 5 Dec |
| 24 | Currency future | market | normal | weekly cut-off in the same instant | 3 Dec |
| 25 | Currency option (thin) | limit, remainder | normal | open | 5 Dec |
| 26 | Currency any | any | normal | last day after 12:30 | 4 Dec |
| 27 | Currency any | any | segment switched off | open | 5 Dec (as 15) |
| 28 | Crypto perpetual | market / exit / limit | normal | open | 5 Dec |
| 29 | Crypto perpetual | thousands of resting limits | normal | open | 2 Dec |
| 30 | Crypto perpetual | resting stop + limit | normal | feed silent, then a gap | 4 Dec |
| 31 | Crypto perpetual | leverage 1x then highest | normal | open | 5 Dec |
| 32 | Crypto option | market / limit | normal | expiry time, delisting | 2 Dec (expiry; delisting not attacked) |
| 33 | Crypto any | market | normal | weekly cut-off in the same instant | 2 Dec |
| 34 | Crypto any | any | carried position after a cut-off | open | 2 Dec |
| 35 | Forex | market / exit / limit | normal | open | 5 Dec |
| 36 | Forex | resting stop + limit | normal | feed silent, then a gap | 4 Dec |
| 37 | Forex | leverage mix | normal | open | 2 Dec |
| 38 | Forex | any | normal | weekend / Monday opening | 4 Dec |
| 39 | Forex | any | conversion rate missing | open | 26 Nov (rate remembered; a rate never seen: not attacked) |
| 40 | Global | market / exit / limit | normal | open | 5 Dec |
| 41 | Global | resting stop + limit | normal | feed silent, then a gap | 4 Dec |
| 42 | Global | resting orders | normal | daily break / holiday of one contract | 3 Dec |
| 43 | Global | stop-loss + position | account deleted | open | 5 Dec (Delete refused while a position is open; the delete after a square-off not attacked) |
| 44 | Global | any | first login, password not yet changed | open | 5 Dec |
| 45 | any | any | short of margin in the weekly grace time | Monday before noon | 5 Dec |
| 46 | any | bought option | carried over a cut-off at a profit | open | 2 Dec |
| 47 | any | exit bigger than the position | segment switched off | open | 3 Dec |
| 48 | any | any | options-only-until-flat account | open | 26 Nov |
| 49 | any | order above the exchange position limit, several resting | normal | open | 2 Dec |
| 50 | any | intraday and overnight mixed at the fill | normal | open | 5 Dec |
| 51 | any | automatic square-off | normal | first seconds of a session / feed silent | 5 Dec |
| 52 | any | two logins of one account at once | normal | open | 2 Dec |
| 53 | Crypto / Forex | any | normal | contract list missing after a restart | 2 Dec |
| 54 | Crypto / Forex / Global | market | normal | book messages stalled, price messages flowing | 26 Nov |
| 55 | any (visitor) | request with a slow body | no login | open | 3 Dec (by hand, two rounds, conclusive: a user's screen 6 ms median with 80 stuck requests) |
| 56 | any (visitor) | price-socket message flood | no login | open | 3 Dec (by hand, two rounds, conclusive: a user's screen 10 ms median under about 240,000 pings a socket) |
| 57 | Currency / stock / MCX | Exit and Master square-off of more than 500 lots | normal | open | 5 Dec (in part: 370 lots on the thin simulated book; above 500 not reached) |
| 58 | Crypto / Forex / Global | add / reduce / flip | position opened above 50x before the cap | open | 26 Nov |
| 59 | Master page | any address / spelling | visitor, user, dead Master logins | any | 5 Dec (121 addresses, 379 calls) |
| 60 | any | stop + target + Exit at the same instant (Stop-loss / Target sheet) | normal | open | 2 Dec |
| 61 | MCX / NSE future (thin) | market, held to expiry | normal | one side of the book empty at expiry | 2 Dec |
| 62 | any | stop / target that only closes | Available Balance below zero (also weekly grace) | open | 5 Dec |
| 63 | any (user) | own Excel / report several at once | normal, thousands of trades | open | 2 Dec |
| 64 | any (user) | wrong current password in the change-password box | logged in | any | 2 Dec |
| 65 | Crypto | market | normal | Sunday 23:59:57 to the cut-off run (fills held) | 2 Dec |
| 66 | any | automatic square-off / margin call / intraday square-off | normal | feed down, silent, just back | 5 Dec |
| 67 | bought option (NSE / BSE / MCX / Currency) + Crypto | automatic square-off | normal | restart, contract list not loaded | 2 Dec |
| 68 | any expiring | settlement | normal | feed down at the expiry moment / underlying without a price | 4 Dec (feed down at the moment, index and MCX) |
| 69 | any | position held over a close | normal | first seconds of a session: closing price until the first price (value, Available, square-off, weekly figure) | 5 Dec |
| 70 | NSE / BSE / MCX | any trade | first trade of the day | margin recorder asking the calculator | 25 Nov |
| 71 | Crypto | Master's Reconnect twice / during the automatic rebuild | - | connection dropping | 4 Dec |
| 72 | any (visitor, user) | Pulse row opening the future, Other expiries, Options | visitor / normal | any | 4 Dec |
| 73 | any | position opened in the last minute before a close | normal | shut market, stray quote, weekly cut-off | 5 Dec (in part: bought 34 s before a Currency expiry; across a weekly cut-off still not attacked) |
| 74 | any (user) | report / Excel / lists with edge dates and other accounts' numbers | normal | any | 4 Dec |
| 75 | Master page | account deleted, its number given to the next (Shadow Book peak margin) | deleted | any | 4 Dec |
| 76 | Crypto option | market | normal | one side of the book empty; right after a reconnect | 4 Dec (in part: one-sided book not reachable) |
| 77 | Crypto any | any | normal | contract left the list while still subscribed, then a reconnect | 4 Dec (in part) |
| 78 | any | resting stop / target for the whole position | auto square-off takes part of it | open | 5 Dec |
| 79 | any | stop-loss bigger than the visible book | normal | thin book | 2 Dec |
| 80 | any | hedged account (two contracts) | normal | first seconds of a session, one leg priced | 5 Dec |
| 81 | Crypto perpetual | resting stop | normal | price message before book message | 4 Dec (unchanged: waiting on the owner's reading of the live note) |
| 82 | Masters | deposit / withdraw / new user / stock change fired at the same instant | master, owner | any | 5 Dec |
| 83 | Masters / owner | coins moved at the instant of that user's own fill | normal | open | 26 Nov |
| 84 | Masters / owner | delete a user as his order fills | normal | open | 5 Dec |
| 85 | any (thin) | stop-loss AND target on one position, one of them filled in part | normal | open | 2 Dec |
| 86 | any (thin) | Master's / master's Square off: part or nothing can be closed, user has a stop | normal | open | 5 Dec |
| 87 | NSE / MCX two contracts | none (the margin pass) | hedged, or two losers | first 30 s of a session | 5 Dec |
| 88 | Masters | a master's users all on one side, 10% step | master's stock 0 | open | 5 Dec (on the master's own page, 10% gap) |
| 89 | any | master's user deleted in the running week | deleted | real Sunday cut-off | 26 Nov |
| 90 | Currency future | expiry | normal | spot-rate connection not up at 12:30 | 5 Dec |
| 91 | Masters pages | names / notes with markup; another book's user by number on every master address | master, owner, user, visitor | any | 4 Dec |
| 92 | every market | stop / target / oversized exit / opposite order resting; own part-sale, rebuild, flip | normal | open | 2 Dec |
| 93 | Masters | withdrawals fired together from a user with a losing position | master | open | 2 Dec |
| 94 | any | flip with the old position's stop and target resting | normal | open | 4 Dec |
| 95 | any (thin) | margin call with a stop and a target resting | normal | gap, thin book | 5 Dec |
| 96 | any expiring | expiry commission (future, option in the money, worthless option, master's book) | normal | expiry | 5 Dec |
| 97 | any | account named like the daily check's own (`zz-probe-…`) created by a master or the owner | hidden, outside the rules | any | 3 Dec (hole closed) |
| 98 | any | order / Exit: connection dropped, second login, Exit against a square-off or own stop inside the 1.5 s wait | normal | open | 5 Dec |
| 99 | any | close inside the holding time: limit, stop, flip, Exit, intraday product, order placed first, sell-and-rebuy of old lots | normal | open | 4 Dec |
| 100 | NSE / BSE / MCX / Currency future | stop-loss entry or resting limit | normal | thin contract (wide book, no trade lately) | 3 Dec (fix waiting) |
| 101 | NSE / BSE / MCX / Currency | market, Exit, resting limit / stop, automatic square-off | normal | one contract's price late, no fresh one to be had | 5 Dec (with the exchange-lag rule: unchanged, for the owner) |
| 102 | NSE / BSE index contract | any | normal | expiry day 3:30-3:45 pm (stopped, waiting for the average); restart / cut-off / margin shortfall inside the wait | 4 Dec |
| 103 | Currency | intraday | normal | last day 12:15-12:30 | 4 Dec (released rule proven by hand) |
| 104 | Masters | Square off on own user | master | inside the holding time, price late | 3 Dec (for the owner) |
| 105 | any | fill with slippage | user, master, owner | what each of them is shown (answers, socket, Excel) | 5 Dec (stock-future slippage, fair-price and price-age lines included) |
| 106 | any | account created with the name mark of another account's deletion | master, owner | any | 4 Dec (hole closed) |
| 107 | NSE / BSE / MCX / Currency | order on a late contract, charts | normal | broker not answering | 4 Dec (fixed) |
| 108 | Currency / Crypto / Forex / Global (thin) | exit limit or stop filled in part, more than half | normal | open | 4 Dec (record fixed) |
| 109 | NSE / BSE / MCX / Currency | intraday order in the last minute before the square-off time | normal | hours enforced | 5 Dec (3:26 pm: unchanged, fix still waiting) |
| 110 | Crypto / Forex / Global | any | normal | feed silent: what the screen says (bar, chip) | 4 Dec (fix waiting) |
| 111 | MCX future / option | expiry | normal | feed down across the close, back after it | 4 Dec (for the owner) |
| 112 | any | several stop / target orders for one position (above 500 lots or the freeze quantity) | partial margin call / square-off | thin book | 4 Dec |
| 113 | Crypto / Forex / Global / NSE | automatic square-off seen on the screen at 360 | normal | gap 0.3% / 0.6% / 10% | 5 Dec (two losers, two pop-ups in a row; the weekly warnings in Crypto) |
| 114 | any | market / stop-loss / target / flip / Exit inside the 1.5 s wait; a round of margin calls | normal, at the margin edge | server killed (kill -9) and restarted | 5 Dec |
| 115 | any | Master's Square off of a master's user (stop + target + waiting entry) | master's user | open | 4 Dec (books only) |

| 116 | NSE / BSE stock future | market, limit through the book, stop entry, exit | normal | stock moved, future's book behind (fair price) | 5 Dec (stop entry: fix waiting) |
| 117 | NSE / BSE stock future | market / limit | normal | contract not streamed before, first 20 s after the opening or a restart (gap not yet known) | 5 Dec (fix waiting; opening and restart read only) |
| 118 | NSE / BSE / MCX / Currency | limit through the market, stop entry, resting stop-loss / target, market | normal | stream late against the exchange (exchange-lag rule) | 5 Dec (fix waiting; fuller variant kept as a patch) |
| 119 | NSE / BSE | intraday market, limit, stop, flip, expiring index contract | normal | 3:25:57 to 3:27 pm from 7 Dec | 5 Dec |
| 120 | NSE / BSE stock future | sell after a buy | normal | gap memory learnt while the book was behind (first sample) | 5 Dec (for the owner) |
| 121 | NSE stock future | market (buy and sell) | normal, owner's and master's user | fair-price fill in the books (trade, ledger, P&L, Excel, Shadow Book, who sees the note) | 5 Dec |
| 122 | Crypto (thin) | margin call for 2,104 lots across levels | 50x | gap 2.6% | 5 Dec (books only) |
| 123 | NSE / BSE stock future | market, limit reached, Exit | normal | stock price late / stopped / standing still (circuit); opening seconds; expiry day | 5 Dec (late stock price: fixed; standing stock: for the owner) |
| 124 | NSE / BSE stock future | limit waiting for the fair price | another user buying | standing thin book | 5 Dec (fixed) |
| 125 | NSE stock future | market, Exit, automatic square-off, margin call, intraday 3:26 pm | normal | stock moved, book standing still; prices late from the exchange | 5 Dec |
| 126 | Forex / Global | any fill | account holding a Forex / Global position | the once-a-minute save of the conversion rates falling inside the fill | 5 Dec (fixed) |

Next in line (oldest), written 5 Dec: 70 (25 Nov; the simulated feed has no margin calculator), 73 across a cut-off, then the
26 Nov rows 39, 48 (needs `PT_ACCESS_ALL=0` and the "options kept while held" mark), 54, 58, 83, 89; then the 2 Dec rows
29, 32, 33, 34, 37, 46, 49, 52, 53.

## Nightly rotations (so the next night knows where to go on)
- Technology alarm: job stopped (19 Nov), disk low (20 Nov), backup bad (21 Nov), domain renewal (25 Nov) → next: job stopped → disk low → backup bad. 26 Nov: job stopped → next: disk low → backup bad → domain renewal.
- Price feed state (P6): disconnected, reconnecting, silent (16 Nov), contract list not loaded (19 Nov), slow (20 Nov), disconnected (21 Nov), reconnecting (25 Nov), silent (26 Nov: crypto and forex; the simulated NSE / MCX feed cannot be silenced) → next: contract list not loaded.
- UX pop-ups (U3): Master's message, access switch, install banner (19 Nov); weekly settlement, shortfall, liquidation (20 Nov); the Monday 9:15 reminder, the Master's maintenance notice (21 Nov); Master's message, access switch, install banner (25 Nov); weekly settlement, shortfall, liquidation (26 Nov) → next: the Monday 9:15 reminder, the Master's maintenance notice.
- Load figures (100 users, 60 s, fresh copy): 19 Nov: screens 31 ms, orders 57–69 ms median (yesterday's code the
  same night: 30–51 / 43–84).
  20 Nov: screens 13 ms, orders 24 ms median (95% under 194 / 164 ms), 55 requests a second, no server error.
  21 Nov: screens 15 ms, orders 24 ms median (95% under 308 / 300 ms), 57 requests a second, no server error.
  25 Nov: screens 28 ms, orders 50 ms median (95% under 463 / 381 ms), 55 requests a second, no server error. This
  machine (2 processors) is slower: the code of 21 Nov measured on it the same night gave 25 / 60 ms, 53 a second.
  Compare with 28 / 50 next night only if the machine is the same (run the old code beside it when in doubt).
- UI screens studied closely: 20 Nov: Master Shadow Book, Performance and dashboard filters on a phone; user Market
  tab, option chain, ticket in every market, Order Book, P&L, Account, Pulse.
  21 Nov: Master Users + user panel, Weekly Settlement, Settings (trading access, Site health, activity record);
  user Watchlist, Positions (carried), Ledger, pop-ups, install banner, Order Book cards, Stop-loss / Target sheet
  25 Nov: Master Shadow Book, Performance, dashboard filters; user Market, option chain, tickets in every market,
  P&L, Account, Pulse; 1440 / 412 / 360 / 820, dark and light
  → next: Master Users + user panel, Weekly Settlement, Settings (trading access, Site health, activity record);
  user Watchlist, Positions (carried), Ledger, pop-ups, install banner, Order Book cards, Stop-loss / Target sheet.
  26 Nov: that list, plus the new Masters section and the master's own page (1440 / 412 / 360 / 820, dark and light)
  → next: Master Shadow Book, Performance, dashboard filters, and the Masters section and master's page once more
  (they are new); user Market, option chain, tickets in every market, P&L, Account, Pulse. Method note: a full-page
  screenshot of the user app paints the fixed tab bar in the middle; take viewport screenshots while scrolling.
- Security deep area: 20 Nov capacity without login and the price socket; 21 Nov the Master page behind the login,
  expiry with a broken book, capacity of one logged-in account → next: currency conversion for Crypto / Forex /
  Global and the weekly cut-off of a shut market; export / report inputs.
- Security deep area 25 Nov: currency conversion, weekly cut-off of a shut market, export / report inputs, the code
  since 21 Nov → next: trading-access switches on a copy with PT_ACCESS_ALL=0 (rows 15, 27, 47, 48) and the order
  races around expiry and intraday square-off.
- Security deep area 26 Nov: the Masters feature (coins at the same instant, walls between the books, delete against
  a fill), the access switches with PT_ACCESS_ALL=0 → next: order races around expiry and the intraday square-off
  (rows 20, 21, 51, 73); a master's withdrawal from a user with a LOSING open position and a deposit in the weekly
  grace time (guarded in the code, not driven by hand); what a second owner login can do to a master.
- Risk, next night: the hard moves with TWO losing positions per account (worst loser first was seen with one pair
  only) and with a master's users; the intraday square-off on a thin book with the rest of a stop; rows 66 and 8.
- Accounts commission settings used: 26 Nov: 0.043 / 0.13 / 17 / 0.052 / 0.0077 / 37 / 0.08, MCX futures unset (0.01),
  then 0.023 (method: three copies; PT_FAKE_NOW restarts for the weekend, and the copy on its own clock across the
  REAL Sunday cut-off: a wrapper that patches time.time / datetime before the app is imported; import sqlalchemy,
  pydantic and openpyxl BEFORE patching. PT_FAKE_NOW does not move the weekly loop or the Global timetable.)
  25 Nov: 0.037 / 0.17 / 11 / 0.063 / 0.0058 / 29 / 0.09 (method: one database
  through five server starts with PT_FAKE_NOW and PT_ENFORCE_MARKET_HOURS=true: a weekend, and the clock frozen at
  Monday 9:15:00 for the opening). 21 Nov: 0.029 / 0.21 / 13 / 0.047 / 0.0091 / 43 / 0.11, then 0.055 / 0.09 / 6 /
  0.071 / 0.0044 / 61 / 0.06. Take others next night. (21 Nov method: the copy on its own clock, a real week and a
  real Sunday cut-off; the wrapper lived in the scratch folder: worth keeping in tools/selftest.)
- Running several private copies at once: `PT_SELFTEST_DIR=/tmp/lfx-x bash tools/selftest/isolated.sh <command>`
  (since 25 Nov; own localhost and process list, no internet inside). The full run.sh now takes about 11 minutes:
  longer than one command may run here, so start it detached (setsid nohup) and read its output file.
- Load figures 26 Nov: screens 73 ms, orders 152 ms median, 50 requests a second, no server error; the code of 25 Nov on the
  same machine the same hour: 114 / 127 ms, 49 a second (a slow machine again).
- The 300-user load test has not been run since 15 Nov's week: run it on the next Sunday night without fail.
- No nightly audit ran on 22, 23 and 24 Nov (no entry, no commit): the Sunday restore drill was run on 25 Nov
  instead; the 300-user load test was not run that week.

- 2 Dec 2026 (no audit ran from 27 Nov to 1 Dec; the restore drill and the 300-user test owed from Sunday 29 Nov
  were run tonight; next both on Sunday night 6 Dec). Alarm: disk low → next: backup bad → domain renewal → job
  stopped. P6: contract list not loaded → next: slow. U3: the Master's maintenance notice (the Monday 9:15 reminder
  was NOT reached and is owed) → next: weekly settlement, shortfall, liquidation, and the Monday 9:15 reminder.
  Load (quiet machine, 2 processors): 100 users: screens 68 ms, orders 93 ms median (95% under 805 / 745 ms), 52 a
  second, no server error. 300 users for 90 s: LOAD RESULT OK, no server error, no failed screen, 1,077 orders
  filled, screens 2.8 s, orders 4.1 s median on this small machine (no earlier figure to compare).
  Commission settings used: 0.031 / 0.19 / 9 / 0.058 / 0.0066 / 41 / 0.07, MCX futures 0.014 (method: PT_FAKE_NOW
  restarts on ONE database: Thursday 11:00 → expiry afternoon → Saturday → Monday 9:15:00 → sources killed; never
  two servers on one data folder). MCX options ARE listed on the copy now.
  UI studied: Master Shadow Book, Performance, dashboard filters, Masters section, master's page; user Pulse,
  Market, chains, tickets, P&L, Account, pop-ups, login pages, the new brand → next: Master Users + user panel,
  Weekly Settlement, Settings; user Watchlist, Positions, Ledger, Order Book cards, SL / Target sheet, install banner.
  Security deep area: the code since 26 Nov (stop follows the position, Square off order, expiry commission), a
  master's withdrawal against a losing position, a second owner login → next: rows 55 / 56 and the visitor price
  socket by hand on a quiet machine; order races at the expiry minute itself (rows 9, 20, 21, 51, 73).
  Risk, next night: calendar spreads in the opening seconds, rows 51 and 80 by hand, the hard moves through the
  screens (pop-ups); the in-process harness of tonight is worth keeping in tools/selftest.
  Method: five officers as agents, each in its own worktree and isolated copy; the browser check's Stop-loss /
  Target comparison failed once on a loaded machine (the known timing flake of 24 Nov).

- 3 Dec 2026 (not a Sunday night: restore drill and 300 users next on Sunday night 6 Dec). Alarm: backup bad → next:
  domain renewal → job stopped → disk low. P6: slow → next: disconnected. U3: weekly settlement, shortfall,
  liquidation, the Monday 9:15 reminder (reached at last), the announcement pop-up, the holding-time notice → next:
  Master's message, access switch, install banner; then the maintenance notice.
  Load (quiet machine, 2 processors, 100 users): screens 14 ms, orders 1,562 ms median (the owner's 1.5 s wait plus
  about 60 ms), 47 a second, no server error. Compare the next night with 14 / 1,562.
  Commission settings used: 0.027 / 0.15 / 7 / 0.049 / 0.0083 / 33 / 0.12, MCX futures 0.016; slippage 0.02 then
  0.035 (method: three copies; own_clock.py jumps forward only and jumped days have no day-start record; a script
  that trades within 45 s of creating an account meets the first-day record). Next: all seven days of a week on
  the own clock, crypto options, a Master's Square off in a master's user's books.
  UI studied: owner's Users + user panel, Weekly Settlement, Settings; user Watchlist, Positions, Ledger, Order
  Book cards, SL / Target sheet, install banner → next: Master Shadow Book, Performance, dashboard filters, the
  Masters section and the master's own page; user Market, option chain, tickets in every market, P&L, Account, Pulse.
  Security deep area: the order guard (wait, gap, fresh price, thin futures, slippage, holding time, hidden note)
  and the test-account prefix → next: the 7 Dec timing change by hand on a pretend expiry day (orders in the 3:30
  to 3:45 window, the wait for the average), rows 9, 20, 21, 51, 73 at the expiry minute, the fresh-price fetch
  with a slow or failing stand-in broker, sweep rows 4, 6, 11, 14, 19, 20, 25, 30; every other place that
  recognises an account by its NAME (the "~deleted" mark, the prefix) for a way to forge it.
  Risk, next night: the held Exit fix if released (risk_moves `race`); rows 66 / 51 with feeds silent and just
  back; hard moves on the screens for Crypto / Forex / Global and at 360; a master's users.
  Method: with hours enforced and the clock frozen the intraday square-off runs every 60 s at a steady phase; the
  simulated feed names the 8, 15 and 22 Dec contracts alike (tell them apart by number); start a long-lived
  isolated copy in its own short command (a command killed by the time limit takes everything it started).

- 4 Dec 2026 (not a Sunday night: restore drill and 300 users on Sunday night 6 Dec). Alarm: domain renewal (real
  loop on the own clock, plus "message service down") → next: job stopped → disk low → backup bad. P6:
  disconnected (each feed in turn, plus silent and just back by hand) → next: reconnecting. U3: Master's message,
  access switch, install banner → next: the maintenance notice; then weekly settlement, shortfall, liquidation,
  the Monday 9:15 reminder.
  Load (quiet machine, 2 processors, 100 users): screens 18 ms, orders 1,618 ms median, 46 a second, no server
  error. Compare the next night with 18 / 1,618.
  Commission settings used: 0.033 / 0.12 / 8 / 0.061 / 0.0072 / 27 / 0.10, MCX futures 0.018; slippage 0.02 then
  0.04. Next for Accounts: the Exit button with a stop filling inside its wait; a margin call on a thin book in the
  books; the average for SENSEX and a stock contract; an account deleted before trading; MCX option expiry; a
  holiday; dashboard Daily in the browser across a real midnight.
  UI studied: Master Shadow Book, Performance, dashboard filters, Masters section, the master's own page; user
  Market, option chain, tickets in every market, P&L, Account, Pulse (360 / 412 / 820 / 1440, dark and light;
  every button at 360) → next: Master Users + user panel, Weekly Settlement, Settings (trading access, order
  guard, Site health, activity record); user Watchlist, Positions (carried), Ledger, Order Book cards, Stop-loss /
  Target sheet, pop-ups.
  Security deep area: the six commits of 3 Dec as a whole, the 7 Dec timing on its own clock (NSE expiry day, MCX
  expiry night), the fresh-price fetch and the charts against a slow stand-in broker, names that mark an account
  → next: the 26 Nov rows with `PT_ACCESS_ALL=0`; a master's users and the Masters races (82 to 84, 88 to 91); the
  stock contract between 3:30 and 3:45 once a feed can show it; what else still uses the shared workers.
  Price, next night: a STOCK contract's expiry by hand on the moving clock; rows 19, 25, 73, 90; the Excel and
  Shadow Book of a shut market. Risk, next night: two losers and two pop-ups in a row on a screen; the weekly
  warnings through the screens in Crypto; the master's own page during a gap. One night: time how long orders are
  answered "Weekly settlement is running" around a real Sunday cut-off with 20 accounts (about two minutes after
  an own-clock jump over a Sunday).
  Method: `moving_clock.py` (read its header for the artefacts of a moved clock); never two scenes on one data
  folder; freeze a stand-in source with SIGSTOP by process number; an isolated copy is reached from another
  command with `nsenter -t <pid> -n`; a long-lived isolated box that runs scripts dropped into a spool folder
  survives across commands; a driver that restarts the server must be the first process inside isolated.sh; the
  stand-in exchange's `/debug/shift?symbol=BTCUSD&pct=-2.6` makes real margin calls (−1.7%: shortfalls only);
  NSE / BSE close 3:40 pm until 4 Dec (intraday square-off 3:30), 3:45 from 7 Dec; PT_FAKE_NOW squares off every
  intraday position at once and makes the period views meaningless (use own_clock.py); wait 4 s after a first
  visit of the user app before scripting (it reloads itself once); the page's drop-downs are `.tselb` / `.tselo`.

- 5 Dec 2026 (not a Sunday night: restore drill and 300 users on Sunday night 6 Dec; the 300-user test should hold
  Forex / Global positions: it would have shown the 30-second stall fixed tonight). Alarm: job stopped → next: disk low →
  backup bad → domain renewal. P6: reconnecting → next: silent. U3: the maintenance notice → next: weekly settlement,
  shortfall, liquidation, the Monday 9:15 reminder.
  Load (quiet machine, 2 processors, 100 users, before the officers started): screens 16 ms, orders 1,583 ms median (95%
  under 463 / 2,095 ms), 46 a second, no server error. Compare the next night with 16 / 1,583.
  Method (coordinator): five officers' agents, each in its own worktree and isolated copy, briefed from one file; the
  release reviewer saw the diff and the claims only. NEVER use pkill outside isolated.sh (one officer did, for his own
  weekly_sim; nobody else's run was hit). When a revert or a cherry-pick stops on a conflict, look at EVERY file before
  continuing (a conflict marker in engine.py was nearly committed on the waiting branch). The daily check's pass count
  moves by a few between runs (conditional lines): compare the failed count.
  Technology / Risk:
  - Technology alarm: job stopped (5 Dec, on the new fair-price job) → next: disk low → backup bad → domain renewal.
  - Risk, next night: the holding time through the screens in a gap; two losers in Forex / Global on the screen; the
    master's weekly card and Weekly Record after a gap; a stock future's expiry day (3:26 pm intraday, 3:45 pm stop)
    on the moving clock with a margin shortfall inside it.
  - Technology, next night (Sunday 6 Dec): restore drill and 300 users; the 300-user test with Forex / Global
    positions held (the 30-second stall would have shown there); an hour-long session for memory.
  - Method: keep an event-loop recorder in every long session (a task that sleeps 0.1 s and writes its overshoot
    every 30 s, plus a thread that dumps every stack with `faulthandler` when the loop is silent for 2.5 s): it
    found the 30 s stall and named its cause in one run. A driver that journals every request before it is sent
    makes "answered = in the books" a subtraction. The stand-in exchange's `/debug/shift` of −1.2% on a 78% used
    50x account gives a shortfall square-off, not a margin call. `own_clock.py` restarted at 09:14:25 and 11:59:15
    reaches the Monday reminder and the noon square-off in under a minute each (a stage that ends before the minute
    turns sees nothing: wait at least 60 s). The harness needs `feed._refcount[token] = 1` and 20 samples before a
    stock future has a fair price. Python here is 3.13 (`cgi` is gone); `python3.12` is on the machine for compiling.
  Security:
  - Security deep area 5 Dec: the four commits of 4 Dec (fair price, stock-future slippage, exchange lag, 3:26 pm),
    rows 15 / 27 and the Masters races 82 / 84 → next: `PT_ACCESS_ALL=0` proper with row 48; 83 again (keep the
    answers); the fair-price rule after a real restart and at a real 9:15 on the own clock; the gap memory under a
    one-sided or crossed book; what else fills a resting order without asking the order guard (fresh price, thin
    future, lag) in Currency and MCX; the 2 Dec rows.
  - Method: `moving_clock.py`: `S.gap(token, 1 / 1.006)` together with `S.move(name, 1.006)` holds a future's book
    still while its stock jumps (what the fair-price rule is for); `feed.refresh_quote` can be replaced by a function
    that returns the unscaled book to stand in for the broker's fresh quote; `late=8` on the test address makes the
    stream late. The simulated stock futures expire 8 / 15 / 22 Dec and share one name: tell them apart by number;
    start the clock on Mon 7 Dec. On the moved clock every intraday position counts as "from an earlier day" and is
    squared off at the next pass (also MCX). A wrong-password test locks the NAME for five minutes for every new
    device: run it last, with its own X-Forwarded-For. Gates run from an exported copy of a branch
    (`git archive <branch> | tar -x`) so that the worktree can move on.
  Accounts:
  - Accounts commission settings used 5 Dec: 0.039 / 0.14 / 12 / 0.054 / 0.0069 / 31 / 0.09, MCX futures 0.021, then
    0.046 / 0.11 / 14 / 0.067 / 0.0053 / 23 / 0.13, MCX futures 0.019; slippage 0.02 then 0.03; stock futures 0.10
    then 0.07. Take others next night.
  - Next for Accounts: a copy on its own clock again (Daily across a real midnight, read in a browser; all seven
    days); the Exit button with a stop filling inside its wait; the average for SENSEX and a stock contract (needs
    `feed.expiry_avg`, so the in-process `moving_clock.py`); the full comparison in the minute after a cut-off and
    on a holiday; crypto options; a fair-price fill on a LIMIT order (kept waiting, then filled) in the books.
  - Method: (1) a real fair-price fill on the copy: raise "last trade within" to 900 s, stop the stock future's
    price with the test switch, wait until its stock has moved 0.11% or more, send a market order in the direction
    the move favours (4 fills in about four minutes of tries; the switch with `stop=false` does NOT start the price
    again, only the next order's fresh-price fetch does). (2) Keep each test login's cookie and reuse it: five
    wrong tries lock the name AND the caller's address for five minutes, the owner's login included. (3) After a
    restart the simulated NSE / MCX feed starts its prices afresh while a position keeps its last mark: on an
    expiry-night restart a future settles on the kept mark and its options on the new run's price. (4)
    `PT_HOLIDAYS_JSON` makes a holiday on a pretend weekday. (5) With `PT_FAKE_NOW` on another date than the real
    one a period "ending today" leaves the open positions out (exactly the open result per account): do not judge
    period views there. (6) Expiry trades have no order and no mirror fill: join on them separately; the Excel P&L
    Statement carries one "OPEN POSITIONS" row without a price. (7) One command may run 10 minutes: start every
    script that waits detached and read its output file.
  Price:
  - P6: reconnecting (each feed in turn) → next: silent (crypto and forex; the simulated NSE / MCX feed cannot be silenced).
  - Price, next night: the fair price on a real morning opening by the own clock (9:15:00 to 9:15:20, no gap memory) and on an
    expiry day's last 15 minutes with the stock really shut; the fresh-price fetch for RESTING orders against a slow or failing
    stand-in broker (twenty contracts late at once: how long a stop waits); row 73 across a weekly cut-off; row 18; a Global
    daily break; crypto option expiry.
  - Method: to make a stream "late" faithfully, set `feed.late[token]` and wrap `feed.refresh_quote` so that it answers with
    the exchange's REAL price (the simulated fresh quote is the old price re-stamped); a standing book needs fixed quantities
    (the simulated book re-draws its quantities every half second, which hides anything that eats a book); `run.sh`-style
    scene launcher must NOT wipe the data folder when the scene is a restart on the same database; the three December
    contracts of one name are told apart by number only (two keys collided in one of tonight's tables); a fair-price test
    needs 25 s of streaming first and the holding time (60 s) before the sell side.
  UI / User experience:
  - UI studied 5 Dec: owner's Users + user panel, Weekly Settlement, Settings (trading access, order guard, Site
    health, activity record); user Watchlist, Positions (carried), Ledger, Order Book cards, Stop-loss / Target
    sheet, pop-ups (360 / 412 / 820 / 1440, dark and light) → next: Master Shadow Book, Performance, dashboard
    filters, Masters section, the master's own page; user Market, option chain, tickets in every market, P&L,
    Account, Pulse.
  - U3 5 Dec: the maintenance notice, the weekly pop-up, the shortfall square-off → next: a full margin call
    (liquidation), the Monday 9:15 reminder; then Master's message, access switch, install banner.
  - Method: the owner's page asks for the two-step set-up before anything shows: set it up through the API first
    and log the browser in with the code (not on an own-clock copy: the code follows the real clock, leave it off
    there); `own_clock.py` is the tool for the intraday square-off (with `moving_clock.py` an intraday position
    counts as "from an earlier day" and is closed within the minute); the browser's own clock is moved with an init
    script that shifts `Date` by the copy's `clock_offset` (Playwright's `clock.install` stops the page);
    `wait_for_function` needs an arrow function (the page forbids evaluating a string); the fair-price step is
    reached over HTTP by stopping the future's stream (`/api/admin/test/stale?token=`) and ordering once the stock
    has moved 0.09% (about 40 s); switching the holding time from 0 to 60 on a copy sends the one-time "New rule"
    pop-up; contact sheets (several phone screenshots side by side in one image) make reading by eye five times
    faster; the browser check alone on a fresh copy takes about 7 minutes of run.sh's 10-minute limit.

## What confuses a new user (started 19 Nov 2026; work down it)
1. No Stop-loss or Target button on a position (the way is Add → SELL → Stop-loss), and the position card does not
   show that a stop or target is resting.
2. Exit bursts six small messages ("OPEN", "Order placed", "CANCELLED" twice, "FILLED", "filled").
3. The index and stock "spot" rows come first in Market search although they cannot be traded (explained since 19 Nov).
4. The ticket of a shut market looks ready to trade; "closed" is only in the pill at the top until BUY is pressed.
5. Opening the chart from the ticket closes the ticket; closing the chart does not bring it back.
6. Nothing tells a user when the Master switches a segment on or off.
7. "Margin required ₹0 (netting)" on an exit.
8. Coins messages use 219,252.46 while the screens use 2,19,252.
9. The ticket shows "exp" with no date for an index.
10. (20 Nov) Order Book on a phone hides Status, the refusal reason and Cancel off the right edge.
11. (20 Nov) The leverage row on a bought option changes nothing.
12. (20 Nov) A first BUY gives two messages saying the same; they now stack instead of overlapping.
13. (20 Nov) The Positions summary writes "+₹0".
14. (20 Nov) "This Week" on the P&L tab is closed trades only; the Overview's weekly figure includes open positions.
15. (21 Nov) The Stop-loss sheet's trigger starts at the current price, which is always refused if left as it is.
16. (21 Nov) "trainer", "admin" and "master" for the same person.
17. (21 Nov) A position does not show its resting stop or target (rest of item 1).
18. (21 Nov) Pressing Exit and then at once the stop or target already filled in on the sheet opens a new short with
    full margin (the Exit closed the long first). Nothing is gained; it may surprise.
19. (21 Nov) A Global order at the weekend is refused as "The Forex market is closed … 3:30 am".
20. (25 Nov) A stop-loss that meets a thin book shows FILLED for fewer lots with no word, and the rest has no stop.
21. (25 Nov) The "No options" box says "Only futures are listed … trade the future above" also for Forex, Global
    and crypto perpetuals.
22. (25 Nov) On a futures-only account (every new user) the full-colour "Options ›" button leads to a chain where
    every price ends in "Not activated".
23. (25 Nov) Market → Options → Crypto lists names that have no options (explained on the chain since 25 Nov).
24. (25 Nov) P&L line "1 Closed Trades · 100% Winners · Best ₹68 · Worst ₹0".
25. (26 Nov) "+ Watchlist" on the order sheet still reads "+ Watchlist" after it said "Added to watchlist".
26. (26 Nov) Item 15 is worse than written: when the price ticks up in the second of the press, the stop at the
    current price is ACCEPTED and fills at once: the position the user wanted to protect is closed (1 in 6 presses).
27. (26 Nov) An account frozen while its user has the app open: he just sees the public price page with "Log in".
28. (26 Nov) After Exit, "No open positions" beside "USED MARGIN ₹1,10,006" (a waiting limit order's margin).
29. (26 Nov) A master's user is told "ask your admin" / "contact your trainer"; his master is neither word.
30. (26 Nov) Master's page: a minus typed in the amount box and "Deposit" pressed deposits the amount; "You hold
    1,000,000.00 coins" beside "10,00,000" on the card above it (item 8 again).
31. (2 Dec) Nobody is told that his contract expired and was settled unless the app is open; he finds ledger lines.
32. (2 Dec) The Ledger at 360 breaks contract names inside the word ("NIFTY26DEC243 / 00CE").
33. (2 Dec) The index's own sheet still looks like a ticket until BUY is pressed.
34. (3 Dec) Exit inside the holding time: "Placing…" for 1.5 s, then a refusal with two clock times; the Exit
    button shows no countdown and can be pressed again and again.
35. (3 Dec) A stop-loss or target placed inside the 60 s rests with no word that it waits; one already reached
    fills only when the minute is over, far from its trigger, with only "SELL … FILLED".
36. (3 Dec) After adding to a position the refusal says "You opened this position at …" with the time of the add.
37. (3 Dec) Two different refusals for a thin contract ("Thin liquidity alert" on a future, "Too little trading…"
    on an option), and only the second leaves a line in the Order Book.
38. (3 Dec) "Exit all at market" works 1.5 s per position with nothing on the screen; "Placing…" gives no reason.
39. (3 Dec) A typing slip (0 lots) is answered only after the 1.5 s.
40. (3 Dec) A user created after 3 Dec first hears of the 60 s rule when his exit is refused.
41. (3 Dec) An account at the margin edge gets one pop-up per small square-off (21 in half an hour in the test).
42. (3 Dec) A position waiting for its settlement average (index contract, 3:30 pm on its expiry day) keeps its
    Exit button, stands still, then jumps to the average; nothing says it is waiting.
43. (3 Dec) A Currency contract's sheet says 4:45 pm / 5:00 pm on its last day, when it stops at 12:30.
44. (4 Dec) While a crypto or forex feed is silent nothing on the screen says so: prices stand still, the chip
    looks normal, only an order answers "prices are offline" (fix waiting).
45. (4 Dec) After a margin call the pop-up says the positions were liquidated but not that the account is now below
    zero, nor by how much.
46. (4 Dec) With several stop orders on one big position, the stops resting after a partial square-off add up to
    more lots than the position holds.
47. (4 Dec) A stop-loss entry on a thin future whose price was reached stays "OPEN" with no word that it waits.
48. (4 Dec) The ticket of an expired contract (old link, watchlist, position) looks live until BUY is pressed.
49. (4 Dec) After the intraday square-off time the ticket still offers "Intraday" with "Squared off at 3:20 pm if
    still open"; the refusal comes after the 1.5 s wait; an overnight holder is told "You already hold … as
    Overnight" instead.
50. (4 Dec) An intraday square-off is marked "LIQUIDATED" in the Order Book, the same word as a margin square-off.
51. (4 Dec) A paused master is told "Account frozen — contact your trainer"; a flip's old stop and target read
    "Cancelled — position closed" although the position was turned round.
52. (4 Dec) The Order Book lists the newest 200 orders: an older stop still waiting is on no list; and an intraday
    order after the square-off time leaves no line while one refused for too few coins leaves a REJECTED line.
53. (5 Dec) A first stock-future BUY shows a loss of about 0.11% at once (ticket 1,286.35, fill 1,287.74, −795 on
    one RELIANCE lot) with no word that market orders in stock futures fill a little worse than the book.
54. (5 Dec) "Exit" on a position does not exit: it opens the ticket on SELL and the red SELL button must be found
    below the depth (one scroll on a 360 phone).
55. (5 Dec) "Exceeds the exchange position limit of 100,000,000 contracts for USDINR": contracts or lots?
56. (5 Dec) On a weekend before a change of timing the ticket names last week's square-off and closing times.
57. (5 Dec) A limit buy that the screen's offer has plainly reached does not fill when the fair price is above it; the
    order stays "OPEN" with no word why (the owner chose that a user sees fill prices only).
58. (5 Dec) An order in a stock contract at 3:45:05 pm on its expiry day is refused as "The NSE market is closed right
    now — it opens again on Wednesday at 9:15 am", not as expired.
59. (5 Dec) At a Monday noon square-off of a large 50x position a user gets a row of "Position liquidated" pop-ups
    (eleven in 45 seconds in the test), each to be closed with OK.
Answered 5 Dec: the 26 Nov item "a second square-off notice arriving while the first pop-up is open only shows at the
next opening of the app" (it now shows by itself 1.5 s after OK). Seen again unchanged: 8, 13, 16, 24, 25, 32, 40, 49, 50.
Answered 4 Dec: item 27 (a user frozen while in the app is taken to the login page with "Account frozen — contact
your trainer"). Seen again unchanged: 3, 6, 8, 16, 24, 25, 37, 40, 43.
Answered 3 Dec: none of 1 to 33 (seen again unchanged: 2, 3, 4, 7, 8, 12, 13, 16, 24, 25, 32).
Answered 2 Dec: items 15 and 26 (the Stop-loss sheet starts empty since 26 Nov); item 27 in part (a frozen user now
reads "Account frozen — contact your trainer").
Answered 25 Nov: items 1 and 17 (the card shows the resting stop and target); item 2 in part (four messages, and
they no longer block the buttons under them).
Answered: item 1 first half (button, 20 Nov) and item 10 (Order Book cards on a phone, 20 Nov); "a stop-loss for
one's own position refused with 'need ₹0.00' while short of margin" was fixed on 21 Nov.
All of these are layout or feature changes: under "Waiting for the owner".

## Findings

### 2026-12-05 (officers' nightly audit, night of 4 → 5 Dec) — three ways round the trading rules of 4 Dec found, fixes waiting on `security-fix/2026-12-05`; a 30-second stall of the whole site (in the code since 14 Nov) and six smaller faults fixed and live
Self-test at the start (main 17d1723): safety check 348 / 0, browser check 333 / 0, Masters check 92 / 0, timing 19 / 0,
guard 54 / 0, weekly simulation 6962 / 0, no server error. Counted as "recent": the four commits released on 4 Dec after
the last audit (819a533 arrival time and delay of streamed prices, exchange-lag rule, delay report; da576f5 fair-price
fill and 0.10% slippage for stock futures; be25389 intraday square-off at 3:26 pm from 7 Dec; b2b15a7 no provider name
in the order sheet's source). Five officers' agents worked side by side, each in its own worktree and isolated copy
(Security + C1; Accounts + C2 to C4; Price; Technology + Risk; UI + N2 + User experience); the coordinator ran the start
gates, the load test on a quiet machine, pip-audit and the search for secrets before they started, merged, had the
result reviewed by a fresh agent, acted on its verdict and ran the final gates. Not a Sunday night: no restore drill, no
300-user test (both due Sunday night 6 Dec). The opening rule of this log already carries the wording of 12 Nov.
Coordinator's own: pip-audit 2.10.1: the same three reports in the one library the price-feed client pins, nothing new,
nothing upgraded. Secrets: all 550 commits of every branch searched for keys, tokens and passwords: none (one named fake
in the restore drill). Load, 100 users for 60 s on a fresh copy: LOAD RESULT OK, screens 16 ms, orders 1,583 ms median
(4 Dec: 18 / 1,618), 46 requests a second, no server error, the safety check after it 348 / 0.

**N2, recent changes used for real** (UI officer; five isolated copies: plain with 9 accounts; the copy on its own
running clock Tue 8 Dec 15:24 and Fri 4 Dec 15:28 for the square-off; own clock Mon 7 Dec 09:13 with
`PT_ACCESS_ALL=0`; every case through the real order door, then looked at in a real browser at 412 and 1440):
- Late prices (819a533), by the test hook `late=` on NIFTY: a price 2 s behind the exchange (3 allowed) fills with
  no fetch, owner's note "… price 0.5s old, 2.0s behind the exchange on arrival"; 5 s behind: one fresh fetch,
  note "… price 0.0s old, fetched fresh"; the setting at 0: no fetch, note "… 5.0s behind the exchange on arrival";
  5 s behind and no fresh quote to be had: refused after 1.51 s with "The price of this contract is a few seconds
  old and is being updated — please try again in a moment". The user's Order Book line, toast and Excel carry the
  fill price only in all four. The setting clamps (−5 → 0, 999 → 60, "abc" refused), and each change is written in
  the activity record ("price may arrive this late from the exchange (seconds): 3 → 5").
  **The setting had NO box on the owner's Settings page** (it could only be changed by a hand-made request):
  FAULT, fixed, see UI. **The owner's delay report (`/api/admin/feed-lag`) has no screen**, and on the private copy
  it answers only "not supported" (the simulated feed has no report), so its content was NOT seen tonight (the
  real-feed part is covered by timing_check): for the owner, below.
- Stock futures (da576f5): RELIANCE future market BUY: owner's note "market slippage 0.1%: 1287.10 → 1288.39",
  NIFTY and GOLD stay 0.02%. Fair price reached by hand: the future's stream stopped, the stock walked +0.09% in
  38 s, market BUY: owner's note "matched vs book: bid 1287.25 / ask 1287.35; fair price: book 1287.35 → 1288.32
  (underlying 1287.66, book 0.08% behind); market slippage 0.1%: 1288.32 → 1289.61; price 0.0s old"; the user's
  Order Book card, toast ("BUY RELIANCE26DECFUT FILLED @ 1289.61"), ledger line and all Excel sheets show 1,289.61
  and nothing of the step; a master's panel of his user likewise. Settings page, by real typing at 1440: both
  boxes show the stored figure, 0.25 / 0.08 typed and saved are kept through a reload, −1 / 99 come back as 0 / 5,
  an emptied box is saved as 0 (the known item of 3 Dec). The fair-price box said "behind its stock or index";
  index futures are never filled that way: label corrected with the fix below. Seen as a new user: the ticket
  shows the selling price 1,286.35 and the fill is 1,287.74, so the first stock-future position opens about 800 to
  1,000 coins a lot below zero with no word why (the known "estimate ignores the slippage" item, five times larger
  for stock futures since 4 Dec).
- 3:26 pm (be25389), own clock Tue 8 Dec (an index expiry day): intraday buys at 3:24 fill in NIFTY (expiring
  today), BANKNIFTY, SENSEX, RELIANCE and GOLD; every ticket says "Squared off at 3:26 pm if still open" (the
  expiring NIFTY contract "Cancelled at 3:30 pm", the others 3:45 pm, GOLD 11:45 / 11:55 pm); **at 3:26:00 the
  four NSE / BSE intraday positions were squared off in the same second**, a resting intraday limit was cancelled
  ("Cancelled — intraday square-off"), GOLD stayed and still took an intraday order; from 3:26:01 a new intraday
  order is answered "Intraday orders are closed for today …" on the screen (readable about 8 s), an Overnight
  order fills. Own clock Fri 4 Dec: the ticket says 3:30 pm / 3:40 pm, intraday fills at 3:28, squared off at
  3:30:00, refused from then: the old time holds before 7 Dec. Seen: on Sat / Sun 5–6 Dec the ticket still names
  the old times (3:30 / 3:40) although the next session is Monday's (nothing can be ordered then; it corrects
  itself at Monday 0:00). No server error in either scene.
- No provider name (b2b15a7): every page and script a visitor, a user and a master are sent (user page, small login
  page, both service workers, manifest, chart script) and 22 answers of the user's and master's calls searched
  for eleven names: none ("Delta" only as the option figure and in the chart library's scroll code).
- New checks: the three Settings boxes (with the fix), below. The others carry their own.

#### Technology
- T1: fresh copy answers after 1.3 s, 0 tracebacks, /healthz 200; after 11 minutes all ELEVEN jobs beating (the
  eleventh is new: "Fair price of stock futures"), today's backup passes its check. **Alarm of the night JOB STOPPED,
  forced on the new job** (its loop made silent from second 200 to 460 on the copy, a stand-in message service):
  ONE message at 361 s "a background job has STOPPED: Fair price of stock futures …", Site health "not running",
  /healthz stays 200 (not a core job: the site stays open), no second message while it lasted; at 481 s ONE
  message "… is running again". Seen twice (two sessions). While that job is silent the fair-price rule switches
  itself off after two minutes (stock futures fill at the book, with their 0.10%): the alarm is how the owner knows.
- **FAULT, FIXED, live tonight: the whole site answered nobody for 30 seconds,
  now and then, while accounts trade Forex / Global.** Found by the event-loop recorder during the forced-restart
  session: every request sent at 585.7 to 589.1 s was answered together at 618.1 s; processor idle. Cause (stack
  taken during the stall): once a minute the Forex conversion rates are saved for after a restart, through a
  database connection of their own, from wherever a Forex / Global position is valued — also in the middle of an
  order's fill, when the books are already being written. The save waited for the fill, the fill for the save, until
  the database gave up after 30 s; nothing was logged and that minute's rates were not saved. In the code since
  14 Nov. *Before:* 3 stalls of 30.1 to 30.4 s in two 11-minute sessions (12 accounts, 3 of them in Forex /
  Global, 1,300 fills each): no order, no price, no automatic square-off in that half minute. *Fix:* the rates are
  saved by a thread of their own (in memory they are there at once, as before). No price, margin or fill changed.
  *After:* the same session once more, 11.7 minutes, 1,375 fills: the longest pause 81 ms, no stall, the rates saved. Check: weekly_sim "forex rates: remembering a conversion rate while the books are being
  written returns at once …" (fails on the unfixed code: "took 30.2s, saved None"). Real users: nobody gained or
  lost coins by it; whoever traded in such a half minute waited, and a square-off came up to 30 s late. Read in
  the code, not changed: the crypto side saves its dollar rate the same way, but from its own price messages,
  not from inside a fill (no stall came from there in four sessions).
- **FAULT, FIXED, live tonight (small): about two seconds without an answer after every start.** The new
  fair-price job asked for the stock of each stock future in turn and each answer walked the whole contract
  list (the stocks stand at its end): about 700 walks of about 90,000 contracts in one go, at the first sample
  after a start or the morning's contract load. Measured on a list of that size: 1,790 ms before, 8 ms after
  (one walk for all names; the same stock is found). Check: weekly_sim "fair price: the stock of 120 stock
  futures is found without walking the contract list once per future …" (fails on the unfixed code: 120 walks).
  The copy cannot show it (its list holds four stocks); nobody affected but by the pause.
- **Forced restart (kill -9) with every guard rule ON, four kills, all through the order door:** (a) mid-trading, 12
  accounts (three at the margin edge), eight contracts in seven markets, coin gifts running: 1,683 answered orders
  (992 market, 199 stop-loss, 157 target, 139 flips, 196 Exits) all in the books as answered, none twice; 376
  refusals each with its one REJECTED line; 4 cut off inside their wait: none in the books; 264 of 264 gifts;
  answering 1.0 s after the start; 12 of 12 resting stops / targets kept; 1,327 FILLED orders = 1,327 trades;
  positions = sums of trades (24); 2,206 ledger lines unbroken; integrity and foreign keys clean at the kill and
  after; the same session twice more (for the stall above): 5 and 7 orders cut off, none in the books, books
  clean. (b) **STOCK futures under the new rules**: 6 accounts on one stock future whose every price arrives 8 s
  late (each order waits for a fetched price) while the stock jumps 0.3% every 5 s with the future's book standing
  still: 420 answered orders, 342 fills — 336 on a price fetched fresh, 61 at the fair price, all with the 0.10%;
  killed with a market order, a flip and a gift in the air: none of the three in the books; 99 of 99 gifts; one
  trade per fill, ledgers unbroken, books clean; answering 1.0 s later; old logins valid; a stock-future order by
  each account fills after the restart. To know: after any restart the fair price is not used for about the
  first 20 seconds (the usual gap is learnt again), nor ever for a contract nobody has watched for 20 s.
- T2 (coordinator, quiet machine): 100 users 60 s LOAD RESULT OK, no server error, screens 16 ms, orders 1,583 ms
  median, 46 a second (4 Dec: 18 / 1,618).
- T4: the four commits change engine.py, main.py, watchdog.py, feed/kite.py and mock.py: no package
  (requirements.txt untouched), no table or column, four new environment settings all with defaults, one new
  background job, one new owner's address. Every changed file compiles under Python 3.12. **Proven on a database
  made by the code of ebc074e** (5 accounts, one closed out and deleted, 177 fills in nine contracts of seven
  markets, 30 resting stops / targets, two guard settings changed by the owner): tonight's code starts on it in
  0.9 s, 0 tracebacks, schema identical, every old row of all 12 tables identical (but the time stamp of a
  conversion rate), old logins valid; **the three new settings read 3 / 0.10 / 0.05 without a line being written**
  (a setting that is not stored takes its default; the owner's own 0.035 and 0.5 are kept); old positions and
  resting orders shown; a stock-future order (with its 0.10% note), an Exit and a flip on old positions work; 19
  owner / user screens and Excel files answer; daily check 347 / 0 on that database. (The start was made with
  the fair-price fix above in.)
- **New samplers in memory and CPU** (reasoned from the code and measured): the gap memory holds one small record
  per stock future ever streamed (230 with every stock's nearest future pinned, 690 with every month watched; it
  is not pruned, a restart empties it); the sampler costs 4 ms a second with 230 stocks (460 streams), 10 ms
  with 690 (stand-in list of 93,000 contracts); the ten-minute pinning walk 5 ms. The delay record keeps at most
  1,500 minutes (1,260 after four days of minutes, about 1.2 MB) and 6,000 recent prices; the hand-over keeps at
  most ONE waiting price per contract (loop held up 2 s under 1,800 prices a second: 900 waiting, not 3,600), 3% of
  one processor. On the copy: idle 11.5 minutes: memory 99.3 → 100.1 MB flat, 1% CPU, loop delay 0.3 ms median;
  12 accounts trading 11.5 minutes (three sessions alike): 135 → 153 MB, the growth slowing (1 MB in the last two
  minutes), none of it in the new structures (counted every 30 s: 4 / 16 / 4, constant), 12 to 16% CPU, loop delay
  0.3 to 0.8 ms median, 99% under 200 ms (but the stalls above). The pinned streams (about 460) come off the
  3,000 one price connection carries. To know: the owner's delay report calls its newest figures "last minute",
  but keeps 6,000 prices: at 1,000 prices a second that is the last six seconds. A server clock 3 s off the
  exchange's would make every price look late (each order then waits for a fetched price); the report shows it.
- T5 (2,068 orders, 1,336 fills): the owner's download holds all 12 tables with the books' row counts, all 13
  accounts, one-way hashes only; integrity and foreign keys clean in books, download and off-server copy; pruning
  14 newest of 21, today's among them; the encrypted copy through the real send code to a stand-in opens with its
  password to a database with all 13 accounts; wrong, empty, a space added, one bit changed, cut short: refused; no
  login name readable in it. Growth: `orders` fastest (about 270 bytes a line with its indexes, 420 a fill), then
  ledger, trades, positions; about 1 KB a fill; nothing prunes (known). **Nothing of the last two days is stored:**
  no new table or column; the delay record and the gap memory live in memory only; the owner's note on a
  stock-future fill is longer (up to about 190 characters with the fair-price step and the price's age).
- Gate on the branch (three commits): weekly simulation 6964 / 0 twice; safety check 348 / 0, timing 19 / 0, guard
  54 / 0, 0 tracebacks, twice before and twice after the second fix (browser and Masters checks left to the
  coordinator's full run); the harness blocks `expiry` and `stockfut` 56 / 0.
- Not tested: restore drill and 300 users (Sunday 6 Dec); the hosting's Python 3.12 by running (compiled only);
  the real contract list (a stand-in of 93,000); the real off-server send and message service; the broker feed's
  hand-over against the real broker (driven by a stand-in thread); a session of hours for memory.

#### Security
- **THREE WAYS ROUND THE RULES OF 4 DEC, each proven with coins on the private copy, fixes WAITING on
  `security-fix/2026-12-05` (three commits, each with its check; none needs a login it should not have, none touches
  another account).** All three were tried on the copy on its own clock (Mon 7 Dec 10:30, real order address, the
  1.5 s wait, slippage and the 60 s holding time in force; the stock's price moved by the test, the future's book
  held back for 9 s as a thin future's is; one lot each, exits by market after the holding time).
  1. *A stop entry skips the fair-price step.* RELIANCE future, its stock up 0.6%, the future's book still old: a
     market BUY was filled at the fair 1,296.24 + 0.10% = 1,297.54 and lost 1,529 coins on the round trip; a BUY
     stop one step above the last price, placed in the same second on the same contract, was filled at the old book
     1,288.80 + 0.10% = 1,290.09 as soon as that book moved two steps and made **+2,196 coins** (owner's note:
     "market slippage 0.1%: 1288.80 → 1290.09", no fair-price line). `_process_pending` called the slippage for a
     triggered stop but not the fair price. *Held fix (ed9851e, `app/engine.py`, 5 lines):* a triggered stop takes
     the fair-price step like a market order. *After:* the same stop filled 1,296.04 → 1,297.34, −1,504 coins.
     *Check:* weekly_sim "fair price: a BUY stop one step above the price … is filled at the fair 1,005.11, not at
     the old 1,002.60" (fails on main: 1002.6) and "a protective stop in a market that moves together is filled at
     the book price as before".
  2. *A limit placed through the market (or a stop entry) skips the exchange-lag rule.* NIFTY future, the stream
     8 s behind the exchange (the test address `late=8`), the market 0.4% higher than the stream shows; the stand-in
     broker's fresh quote gives the exchange's book of that moment. A market BUY had a fresh price fetched
     (24,443.15 → 24,448.04, note "fetched fresh") and lost 1,474 coins; a LIMIT BUY 0.2% above the late offer
     rested for an instant and was filled by the next streamed (late) price at 24,345.75 → 24,350.62: **+5,834
     coins** on one lot. The rule (and the 3-second rule before it) is asked only when an order is sent, never when
     a resting order fills. *Held fix (f085791, ~25 lines):* an order that would OPEN a position is not filled on a
     price that arrived later than the owner's limit; it waits for a price on time (or a fetched one); exits,
     protective stops and automatic closes untouched; the daily check's accounts exempt as elsewhere. *After:* the
     limit stayed open on the late stream, nothing gained. *Check:* weekly_sim "exchange lag: …" (3 lines; the first
     two fail on main). Not built: fetching a fresh price for a resting order (it waits instead).
  3. *A stock future nobody was watching has no fair price for its first 20 seconds.* The usual gap is trusted
     after 20 samples of the contract streaming. A market BUY on the second RELIANCE contract, never streamed
     before, sent the moment the stock jumped 0.6%: filled at the old book 1,287.10 + 0.10% = 1,288.39, sold five
     minutes later at 1,293.41: **+2,252 coins**; the same order on the watched contract was filled at the fair
     price and lost 1,544. The same holds for the first ~20 s after the opening bell and after every restart
     (the memory is empty then: read in the code, not run), and on live for every month but the nearest (only the
     nearest is kept streaming). *Held fix (ad54fa2, ~35 lines):* a NEW stock-futures position waits while the gap
     is not known ("No live price yet for this contract — try again in a few seconds"; a resting order waits),
     30 s at most (a stock that sends no price is traded on the book as before); exits never wait. A new refusal
     for users: the owner's word and wording are needed. *After:* refused. *Check:* weekly_sim, 6 lines.
  Whether anyone already gained: the rules are live since 4 Dec about 2 pm; before them every such fill was at the
  old price anyway, so nothing new was opened, but the trader they were made against can carry on by placing
  stop or limit orders or by trading the next month. On live it would show as LIMIT or SL fills of stock futures
  whose owner's note has no "fair price" line although the stock had just moved, and as fills in contracts bought
  within seconds of first being looked at. Gate on the held branch: weekly simulation 6973 / 0 (11 new lines),
  twice on a fresh copy: daily check 347 / 0 and 348 / 0, Masters 92 / 0, timing 19 / 0, guard 54 / 0 both
  times, no server error; the browser check was not run on it.
- **Seen with it, for the owner (not changed):** (a) the gap memory starts from its FIRST sample; when that sample
  is taken while the future's book is behind (the cold contract above) the memory is wrong for about five minutes:
  the buyer's SELL 62 s later was filled at 1,288.55 where the bid was 1,294.70 and a watched contract's sell got
  the bid (about 2,400 coins worse on one lot). It only ever works against the user, but an honest user who opens a
  quiet contract at such a moment pays it too. (b) a book more than 3% behind its stock is taken as a data fault
  and the BOOK price is used: on a results jump above 3% the rule steps aside (read in the code and its
  simulation line). (c) a market order's fresh price can be overwritten by a late streamed price that arrives
  between the fetch and the fill when the order queue is busy (read in the code, not run).
- **New code attacked, no way round found:** the owner's note (book, fair-price line, slippage, age and lateness of
  the price) in a user's order list, trades, positions, ledger after seven kinds of fill: nowhere; the three new
  settings in no answer of a user, a master's user or a master; `/api/admin/feed-lag`: visitor 401, user 403,
  master 403, master's user 403, owner 200. Fair price by HTTP: market buy filled at the fair price to the paisa
  (book 1,285.50 → 1,293.02 with the stock 0.59% ahead), a limit through the old book but under the fair price
  waited and never filled while the fair price was above it, index futures / MCX / Currency / options and the
  automatic square-off untouched (code and simulation). 3:26 pm (own clock, Mon 7 Dec): an intraday order sent
  15:25:57.28 (landed 15:25:58.68) filled, one sent 15:25:58.88 (landed 15:26:00.28) refused; after it no new
  intraday position by market, sell-to-open, stop entry, limit through the market or in the index contract
  expiring next day; Overnight and MCX intraday taken; index future, stock future and the position opened 1.3 s
  before the bell squared off at the bid within the minute (no slippage, no holding time: the item waiting since
  4 Dec, unchanged); four ledgers exact. (Artefact of the moved clock: the MCX intraday position was squared off
  too, as "from an earlier day".)
- **Sweep rows attacked for real (10):** 15 and 27 (BSE index future and Currency future switched off on one
  account holding 3 lots, a target and a waiting add: the add is cancelled, the target stays; add, flip, new
  limit, stop entry, oversized stop all refused; the exit taken, flat; done with the per-user switch on a copy
  with everything on, not with `PT_ACCESS_ALL=0`), 18 (MCX intraday: Overnight add refused, a flip leaves one lot
  short with margin, the old stop cancelled, flat, no margin left), 31 (BTC 100 lots at 1x, 100 more at 50x, half
  sold: margin 748,464 → 763,435 → 381,718, released in proportion; 51x / 0.5x / negative refused), 43 (Global
  position + stop + waiting buy: Delete refused "has open positions. Square him off first", account intact),
  44 (first login before the password change: order, positions, orders, ledger, Excel, report, weekly all 403),
  50 (intraday long 1, an Overnight sell of 2 through the market: one lot short as Overnight with full margin
  218,938; flat, a loss), 57 in part (USDINR: four orders of 300 got 370 lots on the thin book; Exit sold 134,
  the owner's Square off the rest in three presses; never short, ledger exact; 500 lots not reached), 82 (12
  deposits, 3 new users and the owner's take-back at the same instant: 6 deposits through, stock 40,000 + 460,000
  with users = 500,000 given), 84 (six deletes against the user's fill: four deletes first → order "Account is
  frozen", two orders refused for coins; never a shut account with a position). 83 not concluded (none of my 40
  coin movements went through while the orders filled; stock unchanged, books exact).
- **Outside attacker:** 121 addresses and the price socket, 379 calls as visitor, user, master's user, master and
  owner. A visitor is answered only by the public pages, the login page under /admin, login, log-out, /healthz,
  the public home / maintenance / Pulse data and the underlyings / futures lists; the broker's return address sends
  everybody back to the login page (known). Every owner's address refuses user, master's user and master (403);
  every master's address refuses user, master's user and owner; a master on the owner's user 404; another
  account's order and position untouched. Login: same words for an unknown name and a wrong password; four wrong
  tries, then locked, the right password waits too, the account's own known device still gets in; cookie HttpOnly,
  SameSite, Secure and HSTS over https; a logged-out login dead as cookie and as Bearer, the other login alive; a
  password change kills the other login and the old password. Two-step login for a second owner and a master: the
  password alone gives no login and no cookie, the half-way pass opens no address and only the login page, five
  wrong codes lock, a full login is not a half-way pass. Headers: no framing (DENY, frame-ancestors 'none'),
  nosniff, content policy on pages and answers; the policy allows the pages' own inline script (single-file
  pages), so the defence against markup in names stays the escaping the browser check proves; names with markup
  came back as data only. Visitor price socket: some 300 contracts asked, 12 priced, price messages only.
- **Every market by hand (49 lines):** NSE, BSE, MCX, Currency, Crypto, Forex, Global: one lot bought; Exit from
  five logins at the same instant (one through, four "one order at a time": flat, never short); a buy limit 0.4%
  above the offer filled at the offer (+slippage where it applies), never at the limit; a sell limit under the bid
  closed it; an order beyond the account or the book refused or cut to the visible book (BTC: 100,000 lots asked,
  5,400 filled; USDINR 84 lots); zero / negative / fractional lots and NaN / negative / zero prices refused;
  flat, coins equal the ledger. Four of my own lines were too strict (thousands of crypto / forex lots held for
  seconds moved with the simulated market: +1,085 and +1,066; +0.24 on one EURUSD lot): market moves, not a hole.
  The daily check's attacks with the two new lines, twice on a fresh copy: 348 / 0 and 350 / 0, no server error
  (the count moves with the notes of the frozen-account line); weekly simulation on the branch 6962 / 0.
- **New daily checks (2, area "Order guard", read only):** "the fair-price rule is working: streamed stock
  futures have their usual gap and their stock's live price" (fails only with the rule on, the market open, the
  feed up, five or more stock futures streaming two minutes and not one priceable; otherwise a note with the
  count; proven: 8 of 8, 0 of 8 with the stocks' prices stopped, 6 of 8 + note with one stock silent); "a user is
  never shown the owner's note of a fill" (seven kinds of note put through the wording a user gets, and the test
  accounts' own order list; fails with the cut removed).
- Not tested: the real broker (whether its stream is late while its quote is fresh, and whether a thin future's
  book really lags its stock: the owner's notes on live fills will show it); the first 20 s after a restart and
  after the opening bell by hand; the "newest price only" hand-over (broker code, read only: one price per
  contract per round, nothing can be skipped that a later price does not replace); rows 48, 70, 73 across a
  cut-off, 39, 54, 58, 83, 89, 90; a user's own two-step login (my throttle test had locked the name; second
  owner and master proven); the fresh-quote race (c).

#### Accounts
- Method: one isolated copy for about three hours, ONE database through six server starts, all three feeds paused
  for every comparison, own sums from the raw tables (ledger, trades, orders, positions, week rows). 15 accounts
  (two traders, one without trades, one frozen after trading, one deleted after trading, one deleted BEFORE trading,
  one for the margin call, one for the shortfall, a brand-new one after the cut-off; a master at 30% with two
  users), 194 orders / 211 trades in seven markets (NIFTY, SENSEX, three stock futures, MCX futures and options,
  Currency future and option, Crypto, Forex, Global), coins in and out around a test cut-off with 21 carried
  positions; then Saturday 11:00 with hours enforced; a weekday holiday (`PT_HOLIDAYS_JSON`); the MCX expiry
  night of 21 Dec. **About 14,500 comparisons; no real difference** (30 lines differed, all one kind: on the
  pretend date of the expiry night a period "ending today" leaves the open positions out, each line off by exactly
  that account's open result).
- One story to the paisa, eight times over (1,657 / 1,734 / 1,734 / 2,046 / 2,295 / 2,295 / 2,245 equal lines, and
  40 at the cut-off): ledger an unbroken chain ending at the balance; Master row; dashboard All Time / Daily /
  Weekly / Monthly (the page's own formula worked from the server's answers, NOT read in a browser tonight);
  Weekly Settlement running and final; Performance; the user's Positions, P&L, Weekly, Ledger; user Excel and
  owner's Excel of each user (all time, this week, last week, today, the three single statements: P&L total line,
  Summary, Daily, Weekly, Open Positions, Ledger, Order Book prices); all-users Excel totals; Master summary
  Excel; the master's stock + coins with users = coins given, his weekly record (book total = owner's 30% +
  master's share); Shadow Book totals, order counts, turnover, realised and open positions by own netting.
  Frozen, deleted, no-trades and brand-new accounts counted once; the account deleted before trading is on no
  list and in no total.
- Test cut-off (40): final rows = own figures of the moment before (result, valuation, allocated); one valuation
  line per carried position (21); coins back at the allocated amount; coins moved after it leave the finished
  week's Allocated as it was (three accounts). Finished week + running week = all time after new trades (2,046 / 0).
- Commission by hand, settings **0.039 / 0.14 / 12 / 0.054 / 0.0069 / 31 / 0.09, MCX futures 0.021**, then
  **0.046 / 0.11 / 14 / 0.067 / 0.0053 / 23 / 0.13, MCX futures 0.019**: 183 order trades and 23 expiry
  settlements equal to the paisa, each in the ledger once, the ledger line naming the percentage in force and
  the fill price. Auto square-off charge: 3 of 3 by hand (crypto 0.13% of 15,200,211 = 19,760.27; ₹23 flat on
  NIFTY and on crude), one line each, never on an ordinary order, no slippage on a system order. Coins: 24 coin
  lines = 24 activity lines, each once.
- **New code of 4 Dec in the books (first audit).** *Stock-future slippage:* 132 slipped fills recomputed
  (0.02% then 0.03% on index, MCX, Currency contracts; 0.10% then 0.07% on RELIANCE, TCS, HDFCBANK, SBIN
  futures; a limit the market had reached capped at its limit): right percentage, right price, to the paisa.
  *Fair-price fill:* four real ones made by stopping a stock future's price while the stock moved on (SBIN sell:
  book 813.30 → fair 812.20 → after 0.07% slippage 811.63; RELIANCE sell 1,293.55 → 1,291.68 → 1,290.78; a
  third sell; a buy 1,284.25 → 1,286.99 → 1,287.89): each only ever worse for the user than the book, the
  slippage starts from the fair price, and the ONE fill price is in the order, the trade, the realised P&L, the
  commission line of the ledger, the P&L and Order Book sheets of both Excel files and the Shadow Book's user
  price (447 checks). The owner's panel keeps the whole note; the user's 6 answers, his Excel, the master's panel
  and 4 master answers and the owner's Excel show the fill price only.
- **Margin call and shortfall in the books (owed, done):** crypto at 50x, the stand-in exchange dropped 2.6%:
  one system order for 2,104 lots across several levels of the book, commission 10,184.14 + charge 19,760.27, two
  ledger lines, once, the account ends below zero (−41,483.23) and every screen says so alike. Coins taken from an
  account holding NIFTY and crude: both squared off, ordinary commission + ₹23 each, no slippage.
- **MCX option expiry in the books (owed, done), with 23 settlements:** crude future at 5,808; the 5650 call in the
  money settled at its value, the 5650 put worthless with the flat fee only (₹14), the 5950 put in the money;
  NIFTY, SENSEX, RELIANCE and HDFCBANK contracts on their underlying's price; one settlement line and one
  commission line each; Shadow Book equal after it. (The crude options were settled one minute after the future
  and 20 points away: the simulated feed starts its prices afresh at a restart while a position keeps its last
  mark. Not a fault of the site.)
- **Account deleted before trading (owed, done):** 700,000.50 coins taken back once, on no list, in no total, one
  activity line. **A holiday (owed, done in part):** NSE / BSE / Currency "holiday … opens Tuesday 9:15 am", MCX
  "opens today at 5:00 pm", orders refused in plain words, Crypto and Forex trade on, positions on the closing price.
- Awkward states: all feeds paused (every comparison); Saturday with hours enforced (35 positions on the closing
  price on Master, user and Excel; 29 identical a minute later, 6 Forex / Global ones moved only with the stand-in
  rupee rate); the minute after a cut-off; no trades; brand new; frozen; deleted. Segment switched off (Crypto
  and Futures on Stocks for one user): add and new position refused in plain words, reduce accepted, no figure moved.
- **Check added (daily check, books, read only), live tonight:** a fill moved by the market slippage or the
  fair-price step stands at one price: order, trade, owner's note, ledger line (orders of the last 5 days, not
  before 4 Dec). 132 fills on the audit copy, passed twice; fails with one trade moved by 5 paise. No fault found.
- The existing daily check run on the audit copy itself (15 accounts, 211 trades): 349 / 0, three times.
- Not tested: the Exit BUTTON with a stop filling inside its wait; the 3:00-3:30 average for SENSEX and a stock
  contract (the simulated feed gives none: the fallback to the underlying's own price was seen); dashboard Daily
  across a real midnight and in a real browser (no own-clock copy tonight: every account was made today, so
  Daily = Weekly = Monthly = All Time until the cut-off, a weaker test than 4 Dec); the full comparison in the
  very minute after the cut-off (the 40 row figures only; the full one after new trades); the full comparison on
  the holiday; crypto options; the holding time (off).

#### Price
- Coordinator's note (after the release review): the first finding below, the resting order filled on a late price, is the
  same hole the Security officer found. The fix described here (fetch a fresh price for every resting order) was HELD by the
  Release officer and is NOT on main: stops and targets would wait silently while no fresh price can be had, and the pass
  should be run on the fetched price itself. It is kept as `tools/selftest/held/late_price_resting_fetch.patch` with its
  checks (weekly_sim "late price: …" 6 lines, guard_check 1). The Security officer's smaller variant (only an order that
  would OPEN a position waits for a price on time; exits and stops for a held position untouched) waits on
  `security-fix/2026-12-05`. The two faults after it (late stock price in the fair price; the waiting limit's set-aside lots)
  ARE on main tonight with their weekly_sim checks. Where the text below says "hole closed", read "fix waiting".
- Method: `tools/selftest/moving_clock.py` (the whole site in one test process, hours enforced, live guard rules, driven
  over HTTP), six scenes plus two "before" runs, about 110 comparisons; the stream's lateness simulated faithfully (the
  simulated stream marked 10 s late, the "fresh quote" answering with the exchange's real price 1% away); the broker
  hand-over code (`KiteFeed._on_ticks`) driven directly with a hammering thread. Scene scripts: (night scratch folder, not kept) pricework.
- **LOOPHOLE, FIX HELD BY THE RELEASE OFFICER (commit 4aca4d2 is kept as `tools/selftest/held/late_price_resting_fetch.patch`; the cautious variant waits on `security-fix/2026-12-05`): a resting order was filled on a price that arrived late from the
  exchange.** The rule of 4 Dec (`max_exchange_lag_sec`) was asked only when an order was SENT. *Before* (Mon 7 Dec 11:00,
  stream 10 s behind, exchange 1% higher): a market buy paid 24,574.21 (fetched fresh, correct); a LIMIT buy priced 0.50
  through the late offer passed the door (fresh price fetched, limit not reached on it, order rested) and was filled half a
  second later by the stream's next late price at 24,326.55; sold a minute later when the stream had caught up: **+17,097
  coins on one NIFTY lot**. A resting stop-loss buy reached by the late stream was filled at 24,581.62 (exchange offer about
  24,822); a resting target was sold at 24,579.60 with the exchange's bid at 24,338; a resting stop-loss did not fire while
  the exchange was already 1% under its trigger. *After:* the limit waits (0 coins), the stop buy is filled at 24,826.71 and
  the stop-loss sell at 24,332.53, both on a price fetched fresh; the target waits. *Fix (`engine._process_pending`,
  `_late_for_resting`, `_fresh_for_resting`):* on NSE / BSE / MCX / Currency a resting order is not filled while the price in
  memory arrived more than `max_exchange_lag_sec` behind the exchange; a fresh price is fetched (at most one request a second
  per contract, in the same single lane as the orders' own, on eight workers of its own) and the order is looked at again on
  it, so a stop still protects while the stream is behind; no fresh price to be had: it keeps waiting. Stream on time, or the
  rule at 0: nothing changes. Checks: weekly_sim "late price: …" (6), guard_check "a limit order resting while the stream is
  8 seconds behind …". Real users can have gained only since the 4 Dec release and only while the live stream really was
  more than 3 s late (before 4 Dec every order filled on late prices): the live `/api/admin/feed-lag` report says whether it
  ever was. Side effect to know: while the stream is late and an order rests on a contract, its screen price alternates
  between the late stream and the fetched price (as it already does around a market order).
- **FAULT, FIXED, live tonight (d121caa): the fair price used the stock's price however late it had arrived.** *Before:*
  future's book on time, stock's price 10 s behind the exchange: buyer filled at 1,285.88 for an offer of 1,280.85 (0.39%
  above the book, on a stock price the stock had already left). *After:* a stock price that arrived more than
  `max_exchange_lag_sec` late is not used (book + 0.10% stands, as when the stock has no recent price) and does not move the
  remembered gap. Never better than the book either way. Checks: weekly_sim "fair price (late stock): …" (3).
- **FAULT, FIXED, live tonight (5ff5f4d): a limit order waiting for the fair price emptied a standing book for
  everybody else.** Since 4 Dec a limit the fair price has left "keeps waiting", but the lots the matching had just set
  aside for it were not given back: on every price of the contract it took its lots out of an unchanged book again.
  *Before* (one lot on offer, book standing still, three prices): 1,000 units set aside, the next buyer refused "Nothing left
  to buy at the moment — the offers on the screen have already been taken" (on a deeper book: filled further up). *After:*
  nothing set aside, the next buyer fills. Fix: one line (`_release_take` before the wait). Check: weekly_sim "fair price: a
  limit order that waits … takes nothing out of the book". No coins gained by anyone; as old as 4 Dec 13:45.
- **(2) Fair price of stock futures BY HAND (RELIANCE 8 Dec future, Mon 7 Dec 11:00; settings 0.05% / 0.10% read on the
  copy):** first seconds, no gap memory: offer 1,286.00 → 1,287.29 (book + 0.10%, no fair step). After 25 s the remembered
  gap = (offer − stock)/stock +0.0616% and (bid − stock)/stock +0.0539% to seven digits, 28 samples. Stock +0.2%, book
  standing: market buy: book 1,286.05 → fair 1,288.53 → **1,289.82** (owner's note shows both steps; the user's order line,
  the trade and the position average all 1,289.82, no "fair" or "book" word in what the user is sent). Limit at 1,286.15
  (reached by the book, fair price above it): keeps waiting; limit at 1,288.87: filled 1,288.87 (fair 1,288.41 + 0.10% capped
  at the limit), never at the old book. Book offer ABOVE the fair price (1,288.55 against 1,284.49): filled at the book +
  0.10% = 1,289.84, never better. Sell side (TCS): bid 4,139.00, fair 4,126.81 → 4,122.68. NOT applied: NIFTY future (24,253.40
  → 24,258.25, 0.02%), CRUDEOIL (5,801 → 5,802.16), USDINR (84.7050 → 84.7219), a RELIANCE option (14.60 → 14.65), the 3:26
  pm square-off (below), expiry (below). Stock's price stopped for 6 s: book + 0.10% (1,280.85 → 1,282.13). After a restart
  the memory is empty: as the first seconds (read in the code: it lives in memory only).
- **FOUND, for the owner (nothing built): the fair price when the future moves and the stock does not** (a stock locked at
  its circuit limit and still sending prices; or simply the future leading). Future's book 2% above a standing stock: a
  SELLER was filled at 1,283.65 with buyers at 1,310.30 (2.03% under the book, 13,325 coins a lot); 60 s later still 1.17%
  under, 120 s 0.71%, 240 s 0.26% (the remembered gap follows with a two-minute average). The same to a buyer when the future
  falls under a standing stock. The mirror: seconds after the book had stood 0.3% high for 100 s and come back, a buyer paid
  1,289.69 for an offer of 1,286.25. The 3% "data fault" limit is the only stop. No coins can be gained (always the worse of
  book and fair for the user); honest users lose.
- **(1) Stamps and newest-only, hand-over code driven directly:** 200 contracts hammered for 6 s (324,000 prices) with the loop
  busy now and then: the LAST price of every contract delivered, none out of order, nothing left waiting. No exchange time on
  a price: no lag figure (treated as on time); exchange clock 5 s ahead of ours: 0; a snapshot stamped yesterday: 60,480 s
  (kept out of the report's averages, treated as late: a fresh price is fetched); the same figure with the server in three
  time zones. Report: last minute 6,000 prices, wait 0.00 / 0.01 s, lag 0.2 s median, 9.15 s worst: sensible. Valuation,
  closing price, weekly valuation and expiry read only the arrival time, not the lag (read in the code; the P2 / P3 / P4
  scenes below ran on the new code). On the copy `/api/admin/feed-lag` answers `{"supported": false}` (simulated feed).
  Market order and Exit on a late price: fetched fresh or "try again" (guard_check, 55 of 55).
- **(3) 3:26 pm square-off BY HAND (Tue 8 Dec, moving clock):** all four NSE / BSE intraday positions closed at 15:26:01:
  NIFTY 8 Dec (expiring that day) at its bid 24,324.35, NIFTY 15 Dec 24,354.65, SENSEX short at the offer 79,964.40, RELIANCE
  future at the book's bid 1,290.00 while its fair price was 0.3% lower: the exit side of the book of that second, no
  slippage, no fair price. MCX and Currency intraday untouched. New intraday order 3:26: refused in plain words; overnight
  order fills. An intraday order at 3:25:41 was taken and squared off 20 s later (item 1 of `security-fix/2026-12-04`,
  unchanged). A contract whose price had stopped at 3:24:30 (stock 2% lower since) was squared off at the OLD bid 1,740.25
  (fresh about 1,705.44; 19,146 coins a lot in the user's favour): the 3 Dec item (d), unchanged, waiting for the owner.
- **P4, a STOCK contract's expiry BY HAND (owed):** RELIANCE 8 Dec future and 1260 call / put: traded at 3:43:44 pm; 3:45:05
  order and Exit refused ("The NSE market is closed …"); gone from search and the futures list; settled 3:45:11 at **1,277.75
  = the stock's 3:00-3:30 average** (stand-in history; its book stood 1,286.15 / 1,286.25, the stock 1,285.47): long and short
  alike, call 17.75 (average less strike), put 0, the ordinary commission once (127.78), resting limit "contract expired".
  Row 90 (26 Nov): USDINR on its last day with the spot-rate connection down from 12:27:37: settled 12:30:25 at its own
  closing book 84.96, a lot bought at 12:29:26 with it; expired contract refused.
- P1 (Mon 7 Dec 11:00, seven markets, 21 checks): market buy = offer of that moment (+ 0.02% on NSE / BSE / MCX / Currency),
  limit 3% under the market rests, limit through the offer fills at the book, never better, never above the limit; Saturday:
  NSE / MCX / Currency refused in plain words, Crypto fills. Rows 19 / 25: thin MCX option (one lot each side, last 47.0): market
  buy of 3 lots: 1 lot at 52.80 + 0.02%, rest cancelled; limit of 3: 1 at 51.70 + 0.02%, 2 resting; stop for 2 lots: 1 sold at the
  bid 28.80 − 0.02% (trigger 42.30, last 32.0); Currency option limit of 60 lots at the offer: 38 then 22 at 0.70, never better.
- P2 / P3 (Fri 11 Dec close, then a RESTART on the same database on Sat 12 Dec): NSE / BSE P&L at 3:44:57 = at 3:45:20 = after
  quotes moved 1% (−644.40 / −366.00); the same closing price on the user's screen, the owner's Live Positions, the Weekly tab,
  **the user's and the owner's Excel and the Shadow Book** (owed); no "feed down" for a shut market; test cut-off: 7 positions
  in seven markets carried at the valued price, original averages kept, the new week starts at 0; after the restart NSE / BSE /
  MCX / Currency positions at the stored closing price (none at zero), Excel "Carried At" / "Now" the same, stray weekend
  quotes 2% / 3% away change nothing. P5: BTC, EURUSD, US500: one rupee factor on the ticket, the user's position and the
  owner's row; dollar rates 100.10 and 94.08; still there after the reconnects.
- **P6 RECONNECTING (rotation), each feed in turn:** NSE down with the market 2% lower, reconnect, four orders in that instant:
  all at the new book 23,894.17 (old bid 24,386.70), the stop resting through the outage filled at the new book; Crypto rebuilt
  with the exchange 2% lower: six orders, all at the new prices (73,401 to 73,453; old 74,873.91); Forex "reconnecting": eight
  orders in 3 s all refused "Price feed for this market is down …".
- Rows: 1, 2, 3, 7, 9, 12, 17, 19, 21, 23, 25, 28, 35, 40, 69, 73 (at an expiry), 90, 101, 105, and new rows below.
  Gate on the branch: weekly simulation 6,968 / 6,971 / 6,972 passed, 0 failed after each of the three commits; daily check
  348/0, Masters 92/0, timing 19/0, guard 55/0, 0 server tracebacks, twice (browser part not run by this officer).

#### UI
- Method: one copy with 9 accounts (11 positions in seven markets, a bought and a sold option, an intraday
  position, stop + target + a waiting limit, a master at 35% with one user), a test cut-off with 14 carried
  positions and trades after it. About 420 screenshots: owner's page 1440 / 412 / 360 / 820 dark, 1440 and 412
  light (every tab, the four dashboard filters, the user panel at the four sizes, every Settings card on its own);
  user app 360 / 412 / 820 / 1440 dark, 360 and 412 light (every tab, pop-ups, Stop-loss / Target sheet). All
  measured by script (nothing wider than the screen outside the known sideways tables and chip rows, no
  "undefined" / "NaN", no script error, contrast of every text); about 70 read by eye on contact sheets.
- **FAULT, FIXED, live tonight: the order-guard figure "a price may arrive this late from the
  exchange" (4 Dec) had no box on the owner's Settings page**; the owner could neither see nor change it. *Fix:*
  a tenth box in the Order guard section, loaded, sent on Save, shown as the server kept it; on a phone it takes
  its own line; the fair-price label now reads "Stock futures: fill at the fair price when the book is this far
  behind the stock". *After:* 5 typed → kept through a reload; 999 → 60; activity record names the change. Check:
  site_check `ui_block_5dec` (1). (One box more on the owner's page: the coordinator decides whether that is a
  fix or a change of look for the owner's word; nothing else on the page moves.)
- **FAULT, FIXED, live tonight: owner's user panel on a 360 wide phone: "Save" of Trading access stood 6 px
  outside its box** and "Same as default" / "Save" broke into three lines 79 px high (also at 412). *Fix:* one
  CSS rule under 480 px: the two buttons take their own line. *After:* 67 px inside the box, 40 px high; 820 and
  1440 unchanged to the pixel. Check: `ui_block_5dec` (2).
- **FAULT, FIXED, live tonight: a "Scheduled maintenance" pop-up still open when the owner cancels or moves
  the maintenance stayed on the screen** (see User experience, U3). Check: `ui_block_5dec` (3).
- Close study (rotation), every button by real taps or clicks: owner's Users (four filters: the cards add up to the
  rows at 1440 and 412), user panel (Trading access, period pills, four tabs, the downloads), Settings (the ten
  order-guard boxes by typing, Announce / Clear of the maintenance); user Watchlist at 360 (search, "+ Add",
  row → ticket, ✕), Positions (carried: This week + Settled earlier = Total on every card read), Stop-loss /
  Target sheet at 360 / 412 light / 820 (opens on SELL with the lots, trigger empty, stop and target placed in
  1.6 s each, the card then lists both, closes by Cancel and by a tap outside, scrolls to its last line),
  Order Book cards (the five status chips show what they count, Cancel cancels), Ledger (four periods, custom
  dates), weekly pop-up at 360 light (inside the screen, OK closes, not shown again after a reload).
- Seen, not faults or already with the owner: light theme: the heading "Carried forward from last week" and the
  Order Book note "Exit of a carried position …" are lime on cream, 2.6 to 1 at 11–12 px (the same colour as the
  known "selected buttons" item); "Cancel" on an Order Book card is 62 × 31 px; "+0.00" / "Closed trades: +0.00";
  the Ledger at 360 breaks "RELIANCE26DEC / FUT" (known); Weekly Settlement at 820 scrolls sideways (known); a
  stock's spot price with five decimals ("806.40145") is the simulated feed's unrounded price, not the site.
- Also read: Weekly Settlement by clicks at 1440 and 412 (running and finished week, the split of a user's row
  into Crypto and all other markets adds up to his row, Excel downloads); the activity record ("Show last 200")
  lists each Settings change with the old and the new figure; Settings in the light theme by eye (owed since
  4 Dec): readable throughout.
- Not tested: Performance, Shadow Book, Masters section and the master's own page beyond one look each at 1440
  (not tonight's rotation); the chart; a real phone.

#### Risk (50x cap; 1,000,000 coins, 80% used; 4 Dec in brackets)
- Method: `tools/selftest/risk_moves.py` in full (968 judged points of 4 Dec: 967 passed, the one failure was the
  harness itself still expecting the 3:20 pm intraday time of before the owner's decision of 4 Dec: corrected to
  3:26 pm) plus a new block `stockfut` (49 points, 0 failed); a real browser at 360 on three isolated copies, one
  of them on its own clock from Sunday 13 Dec 23:30 through Monday 9:15 to Monday noon.
- R1, 102 hard moves, seven markets: **unchanged to the coin.** Net Balance after a 10% gap, future: NSE +451,756
  (+451,756), BSE +359,116, MCX +358,538, Currency −1,676,652, Crypto −3,032,825, Forex −3,000,058, Global
  −2,962,095 (all as 4 Dec). About 1.7 times the coins below zero in Currency, about 3 times in Crypto / Forex /
  Global (33x and 50x: the gap is past the whole margin in one step). 5% gap: Currency −344,468, Crypto −1,034,620,
  Forex −1,001,453, Global −982,524. A 10% slide ends above zero everywhere. New line, an NSE STOCK future
  (6 lots of 500): 10% gap +609,277 (6 → 4 lots, one order, one charge), 5% gap +802,308, warning only.
- **R2 NEW, stock futures under the rules of 4 Dec** (`stockfut`): (1) the user's own order with the book 1% behind
  the stock: filled at the fair price plus 0.10% (1,299.20 where the book showed 1,285.05). (2) The automatic
  square-off (10% gap) and the margin call (22% gap) sell at the book's bid itself: 1,156.45 and 1,002.25, no fair
  price, no 0.10%, one charge of 50 per order: **as the owner defined.** (3) The 3:26 pm intraday square-off: on Tue
  8 Dec two intraday lots of the far month and one of the contract expiring that day are held at 3:25:30 and sold
  at 3:26:05 at the bid of that moment (after a 3% fall: 1,246.40), no slippage, no charge, the stop cancelled;
  a new intraday order from 3:26 is refused, an overnight one taken; on Fri 4 Dec the time is still 3:30.
  (4) The exchange-lag rule in a hard move: with every price of the contract 8 s late and a 10% gap the automatic
  square-off acts in the same pass and at the same price as with prices on time (it does not read the delay);
  the user's own Exit asks for a fresh price and is told "try again" when none can be had. **Never left
  un-squared-off; the known item (d) of 3 Dec is unchanged by the new code** (the margin pass and the automatic
  closes still use the price in memory, late or not).
- For the owner, figures only (the same family as items (c) and (d) of 3 Dec, not raised again): on a stock
  future the automatic close is now 0.10% (about 580 coins a lot here) plus the fair-price step better than the
  user's own exit, for a charge of 50; with the stock 2% lower and the future's book standing still the margin
  pass shows no loss (77,097 coins hidden on 6 lots), the square-off sells at 1,284.95 and the user's own sale at
  that moment fills at 1,257.99 (13,480 coins a lot worse). And: when stock and book are more than 3% apart the
  fair price is not used at all (treated as a data fault): the user's own sale then fills at the old book less
  0.10% (1,283.67 with the stock 4% lower).
- **Rotation, two losers and two pop-ups in a row on a phone (360):** BTC and ETH perpetuals at 50x, 78% used.
  BTC −1.2%: "Position liquidated" after 3.5 s (240 BTC lots, charge, Available now). ETH −2.4% while that pop-up
  is still open: the square-off closes the worse loser first (5,500 ETH lots, then 1,269 BTC), the second notice
  waits; 1.5 s after OK on the first it shows by itself, OK closes it for good, nothing comes back at the next
  opening. Three system orders, three charges; nothing cut off (box 20 to 340 of 360). The item of 26 Nov "a second
  notice only shows at the next opening of the app" is no longer so.
- **Rotation, the weekly warnings through the screens in Crypto (360, own clock):** Sunday night, 6,901 BTC lots
  after a winning round trip; cut-off: ONE pop-up with the shortfall warning ("… before Monday, 12:00 PM …") and
  the week's settlement under it, the red bar on the screen, nothing squared off. Monday 9:14, app opened: the
  warning again (it comes at every opening while short). **At 9:15 with the app open the reminder appears by
  itself within seconds** ("Reminder: margin shortfall — reduce your positions now … until 12:00 PM today").
  Monday 12:00: 1,975 lots sold, then **ten more small square-offs in 45 seconds (7 to 121 lots) as the price
  drifted, eleven pop-ups one after the other, eleven charges (about 9,100 coins in all)**: the known item (e) of
  3 Dec seen on the screen; the account ends above zero with 4,694 lots.
- **Rotation, the master's own page during a 10% gap (1280):** his user with 5,000 BTC lots at 50x is closed out
  and stands at −27,30,573 in "Your Users" within the page's own 5 s refresh, without a reload; the other user's
  ETH position shows its loss (−3,00,098), Live Positions drops from 2 to 1, "Users' Available Balance"
  −23,31,130; the same figures as the books. Seen: "Book Total This Week" still read the old figure 12 s after the
  gap (it is read every 30 s: read in the code, not waited for).
- R2 the rest, as 4 Dec (harness): opening with a gap and the opening second, weekly cut-off and a gap inside the
  grace time, expiry wait, resting stop, thin book, feed down and just back, a margin call on a thin book with stop
  and target: every figure unchanged.
- R3 unchanged: NIFTY 7.3x, SENSEX 8.0x, crude 8.1x, gold 7.7x, silver 5.5x, Currency 33.1x, Crypto / Forex /
  Global about 50x; new: a stock future 4.5x (7 lots). Many accounts on one side: nothing for anyone else (deep
  book); on a thin book a bystander's Exit is told to wait a moment (as 4 Dec).
- Rows 22, 45, 51, 62, 66, 78, 80, 86, 87, 88, 95, 98, 101, 113, 114 and the new 116, 117. Not tested: the
  holding time through the screens in a gap; a stock future's book really standing still on the live feed (a
  stand-in); the master's weekly card after its 30 s; two losers in Forex / Global on the screen.

#### User experience
- U1, a brand-new user on a 412 phone by real taps, timed, with the holding time on: every step under 3 s (open
  0.3, first login 1.1, forced password change 1.2, tabs 0.1–0.2, search 0.7, ticket 0.3, watchlist 0.1, first BUY
  1.65 of which 1.5 the deliberate wait, stop-loss 1.63, target 1.67, Exit 1.65, Order Book / P&L / Ledger 0.1,
  log out 0.3, log in again 0.6). Wrong password, a too short new password and two different new passwords are
  each answered in plain words. No dead end. Exit opens the ticket on SELL with the lots filled in (two taps); the
  first Exit inside the minute is refused with both clock times and the ticket stays open; a minute later it
  fills and the stop and target are cancelled. He got no notice of the 60 s rule (item 40).
- U2, refusals read as the user, all plain, nothing reworded: not enough coins; lots 0 / −2 / 1.5 / "abc" / 5,000;
  limit price 0 / −5; stop-loss without trigger; one order at a time; "Nobody is selling this contract right
  now …" **(owed, reached)**; price a few seconds old (no fresh quote, and the new late-price case); feed down
  (simulated, crypto, forex: the same sentence, also on an exit); holding time; market shut ("The NSE market is
  closed right now — it opens again today at 9:15 am", by API and on the screen at Mon 9:14); segment not
  activated (five sentences on a `PT_ACCESS_ALL=0` copy, and the lock line on the option ticket); intraday after
  3:26 pm; account frozen while the app is open (login page with "Account frozen — contact your trainer" after
  1.0 s). One for the owner: "Exceeds the exchange position limit of 100,000,000 contracts for USDINR" speaks of
  contracts where the user typed lots and does not say what to do. Not reached: expired contract, "Too little
  trading …", "Too many orders on contracts you are not viewing".
- U3 (rotation), the owner's maintenance notice, set through his Settings card by clicks: users (412 dark, 360
  light) and a visitor get the amber bar and one pop-up within the 20 s look, the pop-up closes with OK, does not
  come back after 25 s nor after a reload; the note's markup is shown as text; a changed time is announced once
  more; Clear takes the bar away within 18 s. **FAULT, FIXED, live tonight: a pop-up not yet closed stayed
  on the screen after Clear** ("limeFX will be briefly unavailable today at 2:14 am …" with nothing planned), and
  after a change of time it went on naming the old time beside a bar with the new one (2:14 against 2:34).
  *Fix:* the open pop-up is taken away when its maintenance is cancelled, and replaced by the new time when
  moved. *After:* 2:36 on both; no pop-up 27 s after Clear. Seen: the master's own page shows nothing of a
  planned maintenance; the owner's "Pop-ups waiting" card does not list it (it is not a per-user pop-up).
  Weekly settlement pop-up: once, the same figures as the owner's Weekly Settlement tab (−12,430.36 against
  −₹12,430; the split by market adds up), a second notice waiting is shown in the same box with one OK.
  Shortfall square-off (a 20,000-coin account, 105 BTC lots, the stand-in exchange moved −1.2% and −1.6%): the
  red bar, then one pop-up per square-off within 1 to 2.5 s, each once, closed with OK, not shown to another
  user; its figures equal the screen and the ledger (40 lots, charge 148.98, "Available Balance now ₹182" = the
  header). Seen: it is headed "Position liquidated" although 65 of 105 lots stay open, and it names the price in
  dollars ("at $74,415.77") while the user's screen is set to rupees. A full margin call and the Monday 9:15
  reminder: not reached tonight.
- Confusion list: seen again 8, 13, 16, 24, 25, 32, 40, 49, 50; none answered; new 53 to 56.

#### Compliance (housekeeping, not a legal opinion)
- C2: the three new settings leave their line with from → to ("futures: fair-price fill when the book is behind
  by %: 0.05 → 0.06; price may arrive this late from the exchange (seconds): 3 → 4; stock futures: market order
  slippage %: 0.07 → 0.08"); so do an access switch, Square off by the owner and by a master, freeze and
  unfreeze, every user created and deleted, 24 movements of coins (24 lines), the test cut-off: 148 lines, each
  with who, when and from where. No line (known kind, "looking only"): opening the delay report, the trading
  watch, the settlement-average look-up. No new action without a record found.
- C3: held as before (login name, display name, password hash, two-step secret, trading records, the address of a
  Master action; no e-mail or phone). 109 answers and files of three users and a master read for other accounts'
  names: none; a user's and a visitor's price socket carried prices only while another user traded and coins were
  moved; nothing of the owner's users in a master's 11 answers; 20 tries at another account's panel, Excel or
  Square off refused (they are among the 109). Off-server copy: encrypted before it is sent (read in the code, not run tonight). A deleted
  account cannot log in and its name is free; deleted before trading: on no screen and in no total; deleted after
  trading: records kept, marked deleted (decision of 25 Nov). New, small: typed with its kept name
  ("name~deleted6") and the old password a deleted account is told "Account frozen — contact your trainer",
  not "Wrong username or password" (it still cannot log in).
- C4: the percentage and flat fee shown before the order equal the settings and the ledger line in ten contracts
  of seven markets, after two changes of the settings. The owner's note on a moved fill is in nothing a user or a
  master is sent. No provider name in 109 answers, the three pages, manifest, service worker or the Excel files
  (the one hit, "delta", is the option Greek). Nothing promises profit. No plain sentence that trading is in
  coins (known).
- C1 (access; from the Security officer):
- C1: 121 addresses: every owner's address refuses a visitor (401), a user, a master's user and a master (403), the new
  `/api/admin/feed-lag` included; every master's address refuses a visitor, a user, a master's user and the owner; a master
  on another book's user 404. Master functions are reached only by an owner login; a second owner login behaves as
  the first (owner's addresses 200, master's 403). Two-step login for a second owner and for a master by hand: the
  password alone gives no login, the half-way pass is refused on every address as cookie and as Bearer and shows
  only the login page, wrong or empty codes 401, locked after five, a full login is not accepted as a half-way
  pass. Passwords: slow one-way hashes (bcrypt) for every account; none of three passwords readable in the 7 files
  of the data folder (database, backup, server output); no password, hash or two-step secret in the answers of
  owner, master and user. Known and unchanged: the two-step secret is readable in the database; a second owner
  login is not asked to choose its own password. Not concluded tonight: a plain user's own two-step login.

#### Release
- Independent reviewer (fresh agent; saw only the diff against live, the list of claims, the rules and D's conditions; read
  the surrounding code, compiled the seven changed Python files under Python 3.12, ran the weekly simulation on his own
  copy: 6974 / 0, and a timing of the new books check on a made-up large database): **NOT approved as one piece.**
  Approved: the one walk for the fair price's stocks, the conversion rates saved in a thread, the late stock price not
  used for the fair price, the waiting limit giving its lots back, the Settings box and label, the phone CSS, the
  maintenance pop-up, the "owner's note" check, the test tools. No change to money, margin or P&L, no rewrite of past
  records, no schema change, package, environment setting, secret or provider name.
- **HELD by the reviewer: the Price officer's fix for resting orders on a late price** (a fresh price fetched for every
  resting order). His reasons: with the stream late and the broker slow or not answering, every honest stop-loss and target
  on NSE / BSE / MCX / Currency would wait silently (before, it fired on the late book), which is not "exits exactly as
  before"; the pass looks at the next streamed price, not at the fetched one, so on a busy contract a stop can miss
  rounds; eight contracts a second at most. Taken out of the release (revert on the merge), kept as
  `tools/selftest/held/late_price_resting_fetch.patch`. The Security officer's smaller fix of the same hole waits on
  `security-fix/2026-12-05` with his two other held fixes (see "Waiting for the owner").
- **Must-fix before release, done:** the new daily check "the fair-price rule is working" could have failed on live for a
  late feed once the late stock price is no longer used: it now leaves out futures whose own or whose stock's price arrives
  late. **Held, reworked, released:** the new books check "one price for a moved fill" read the trades and the ledger once
  per order (about 27 s of a frozen site on his made-up 5,000 orders) and could fail on two like fills a second apart: it
  now reads the five days in two queries and accepts any matching ledger line. Proven after the rework on the Accounts
  officer's book: PASS with 132 moved fills, FAIL with one trade moved by 5 paise ("trade at 5819.8, order filled at
  5819.75"). The reviewer did not see the rework (the coordinator's own change after the review: not independent).
- Remarks noted for the owner, not acted on: with the whole stream late the fair price stands aside; one more box on the
  owner's Settings page.
- Released to main tonight (D / N6): (1) Forex conversion rates saved without holding up a fill (30-second stall); (2) one
  walk through the contract list for the fair price (2-second pause after a start); (3) the fair price does not use a stock
  price that arrived late; (4) a limit waiting for the fair price gives back its set-aside lots; (5) Settings box for the
  allowed delay, corrected fair-price label; (6) Trading access buttons on a small phone; (7) maintenance pop-up taken
  away on cancel / move. Checks: daily check 3 (fair price armed, owner's note never shown, one price for a moved fill);
  weekly_sim 6 lines; site_check 3; risk_moves block. Attack checks 2 (limit 3); normal-working checks: one per fix plus
  one (Accounts).
- Gates: merged work with the held fix still in: safety check 351 / 0, weekly simulation 6974 / 0 (run stopped there for
  the review). On the code released, twice in a row: safety check 351 / 0, browser 336 / 0, Masters 92 / 0, timing
  19 / 0, guard 54 / 0, no server error, both times; weekly simulation 6968 / 0. `security-fix/2026-12-05`: the Security
  officer's gates (weekly 6973 / 0; run.sh without the browser part twice, 0 failed); browser check not run on it.
  The log and the report were read for provider names and secrets by the coordinator.

**Not tested tonight (officers' own lists)**
- Security: The real broker's stream and quote; the first 20 s after a restart and after the opening bell by hand (read in the code). Rows 48, 70, 73 across a cut-off, 39, 54, 58, 83 (not concluded), 89, 90; `PT_ACCESS_ALL=0` itself (rows 15 / 27 were attacked with the per-user switch). A plain user's own two-step login (my own throttle test had locked the name); the browser check covers the owner's. Row 57 above 500 lots (the simulated Currency book gave 370).
- Accounts: Exit button with a stop filling inside its wait: not reached (time went to the new fair-price code and the expiry). The 3:00-3:30 average for SENSEX and a stock contract: the simulated feed of a running copy gives no average. Dashboard Daily across a real midnight, and any figure read in a real browser: no own-clock copy tonight. The full comparison in the minute after the cut-off and on the holiday; crypto options; the holding time (off); a fair-price fill on a limit order; the off-server copy's encryption (read in the code only).
- Price: The broker's real stream and its real exchange timestamps (whether thin contracts carry an old exchange time on every price; then every resting order on them fills only through the fresh-price fetch): cannot be seen offline. The live `/api/admin/feed-lag` report shows it. The fresh-price fetch for resting orders against a slow or failing stand-in broker, and with many contracts late at once (reasoned: one lane, one request a second carrying up to 200 contracts, eight workers; not run). Fair price at a real 9:15 opening, on the expiry day between 3:30 and 3:45 pm with the stock shut, and with a stock halted without any price (read in the code: no price for 5 s → the book). Browser screens (no browser run by this officer tonight); row 73 across a weekly cut-off; row 18; a Global daily break; crypto option expiry; a silent Indian feed (cannot be simulated); the Monday 9:15:00 instant (done 4 Dec).
- Technology / Risk: Restore drill, 300 users (Sunday 6 Dec). The hosting's Python 3.12 by running. The real contract list and broker feed (stand-ins). Memory over hours. The master's "Book Total This Week" after its 30 s refresh. The holding time through the screens in a gap. Whether the live site has had such 30-second stalls (its output would show requests answered together after half a minute; nothing is logged by the fault itself).
- UI / User experience: The owner's delay report with real content (the simulated feed has none); the fair-price fill on a limit order through the screen (engine level only, weekly simulation); expired contract, "Too little trading …" and "Too many orders on contracts you are not viewing" refusals; the Monday 9:15 pop-up; Performance, Shadow Book, Masters section and the master's page beyond one look; the chart; a real phone; the browser's real install prompt; a full margin call's pop-up. The full run.sh was not run by this officer (the browser check alone, twice, on a fresh isolated copy, and the weekly simulation): the fixes touch two pages and the browser check only.

### 2026-12-04 (officers' nightly audit, night of 3 → 4 Dec) — one loophole closed and live (a master could make another account impossible to delete); seven faults fixed and live; two changes wait on `security-fix/2026-12-04`
Self-test at the start (main 4abf4b0): safety check 338 / 0, browser check 331 / 0, Masters check 92 / 0, timing 12 / 0,
guard 51 / 0, weekly simulation 6937 / 0, no server error. Counted as "recent": the six commits released on the
owner's word on 3 Dec ~11:20 IST (thin-futures rule at the fill of a waiting order; no new intraday position from
the square-off time; Exit capped to what is left; Currency intraday as before + the complete half hour; a flip
cancels the old exits; a margin call cancels exits only once the position is closed), never audited on main as a
whole, on top of the order guard of 2 Dec and the 7 Dec timing change. Five officers' agents worked side by side,
each in its own worktree and isolated copy; the coordinator ran the start gates and the load test on a quiet machine
before they started, merged, had the result reviewed, took the reviewer's remarks in and ran the final gates. Not a
Sunday night: no restore drill, no 300-user test (both due Sunday night 6 Dec). The opening of "Waiting for the
owner" still listed `security-fix/2026-12-02` and `-03` as waiting: corrected (both live since 3 Dec).

**N2, recent changes used for real** (UI officer; four isolated copies: plain; clock frozen Tue 8 Dec 15:15; the
copy on its own running clock Tue 8 Dec 15:16 → a currency expiry day; `PT_ACCESS_ALL=0` with the 60 s holding
time; every case through the real order door, then looked at in a real browser at 412 and 1440):
- Flip with a stop and a target resting (1cea55b): long 10 USDINR, stop and target for 10, 15 sold: short 5 as
  asked, both old exits CANCELLED in the same instant, no further sale; the Order Book shows each with "Cancelled —
  position closed" (the position was turned round, not closed: words slightly off, not wrong).
- Margin call on a thin book with a stop resting (be3cb2f): 7,000 BTC lots at 50x, stop and target for 7,000, the
  stand-in book's refill stopped, −2.3%: first pass sold 5,261; stop and target stayed, both "Reduced to 1739 lots —
  part of the position was squared off (margin call)"; 3 s later the rest was sold and only then both read
  "Cancelled — margin call". Two "Position liquidated" pop-ups, each once.
- Exit while part is closed inside its 1.5 s wait (ac7821d): long 6 crude, a second login sells 2, Exit 1.1 s later:
  an order for 4 lots, flat, never short, no "Insufficient coins".
- Intraday from the square-off time (7569cbe), own clock Tue 8 Dec: at 3:17 pm intraday buys fill; **at 3:20:41 the
  expiring index contract's intraday position was squared off on the screen (owed since 3 Dec)**; from then a new
  intraday order on it is answered with the new sentence, readable about 8 s; Overnight fills; next week's contract
  still takes intraday (its time is 3:35). Seen: the ticket goes on offering "Intraday … Squared off at 3:20 pm"
  after 3:20 and the refusal comes after the 1.5 s wait.
- Stop-loss entry on a thin future (6c14009): market BUY refused "Thin liquidity alert …"; a BUY stop 3 points
  above accepted, its price reached, nothing filled, still OPEN. **The Order Book says only "OPEN": no word that it
  waits** (for the owner).
- Currency on its last day (0d70fb0): the ticket says 4:45 / 5:00 pm (known, with the owner); 2 lots intraday held
  from 12:16 were not squared off and were settled at 12:30:30. The complete half hour: Price officer, below.
- No new check for these six: each carries its own; tonight the daily check got the flip in every market.

#### Technology
- T1: fresh copy answers after 1.7 s, 0 tracebacks, /healthz 200; after 11 minutes all TEN jobs beating, today's
  backup passes its check. **Alarm of the night DOMAIN RENEWAL** on the real watchdog loop of a copy on its own
  clock with a stand-in message service: 30 days left: nothing before 10:00, ONE message at 10:00:20 in plain
  words, none in the next five minutes, none after a restart the same day; next day with 7 days left: ONE message
  and the daily check fails its line "more than 7 days left"; a setting that is not a date: Site health shows the
  built-in date. Known: silent on days 6, 5, 4 and after the last day; the date is updated by hand.
- **FAULT, FIXED, live: a domain reminder the message service did not take was never sent.** It was marked as
  given before it was sent. *Before* (service down for the first 7 minutes of the day, 14 days left): one try at
  10:05:01, nothing in the next 12 minutes although the service was back at 10:07; the next reminder would come up
  to 16 days later. *After:* tried 10:05:02, delivered 10:15:02, once; tried again every ten minutes that day.
  Owner's alarm only. Check: weekly_sim "domain: a reminder the message service did not take is given again at a
  later look, and then not a second time" (fails on the unfixed code). Nobody affected: the first reminder day on
  live is 10 Oct 2027. Noted, not changed: the "backup did not pass its check" message is also sent once without
  looking at the answer.
- **Forced restart with the 1.5 s wait ON, three kills (kill -9), all through the order door:** (a) mid-trading, 11
  accounts (a master's two, three at the margin edge), seven markets, coin gifts running: 262 answered orders (125
  market, 53 stop-loss, 38 target, 23 flips, 20 Exits) all in the books as answered, none twice; 8 cut off inside
  their wait: none in the books; 75 of 75 gifts; answering 1.0 s later; 66 of 66 resting stops / targets kept;
  positions = sums of trades, ledgers unbroken, one trade per FILLED order, integrity and foreign keys clean; (b)
  an earlier run alike; (c) **in the middle of a round of margin calls** (12 accounts long BTC at 50x with stop and
  target, −2.6%, killed at the first margin call): 1 account liquidated whole, 11 untouched, nobody half-done;
  after the restart the other 11 margin calls came within 4 s; 12 of 12 flat, nobody short, one sale each, 24 of
  24 exits cancelled, 12 pop-ups, books clean. Deep book only.
- T2 (coordinator, quiet machine, fresh copy): 100 users 64 s **LOAD RESULT OK**, 563 orders filled, none refused,
  no server error, safety check after it 338 / 0. Screens 18 ms median (95% under 457), orders 1,618 ms median (95%
  under 2,113; the owner's 1.5 s wait included), 46 a second (3 Dec: 14 / 1,562 ms, 47 a second). Not double.
- T4: the six released commits change engine.py, main.py and feed/kite.py only: no package (requirements.txt
  unchanged since 27 Nov), no table or column, no new environment setting. **Proven twice on a database made by
  the code of 700c62f** (4 users, a master and his user, a frozen and a deleted account, 126 fills in seven
  markets, 31 resting orders, a test cut-off with 57 carried positions): starts in 1.1 s, 0 tracebacks, schema
  identical, every old row of all 12 tables identical (but the time stamp of a conversion rate), old logins valid,
  35 owner / master / user screens and Excel files answer, a flip and an Exit on old positions work, daily check
  338 / 0. Second run with tonight's two technology fixes in.
- T5 (566 orders, 383 fills): the backup holds all 12 tables with the books' row counts, all 15 accounts, hashes
  only; integrity and foreign keys clean in books and backup; pruning 14 newest of 21, today's among them (.bad
  not pruned: known); the encrypted copy through the real send code to a stand-in opens with its password to the
  same database; wrong, empty, a space added, a capital, one bit changed, cut short: refused; no name or hash
  readable in it. Growth: `orders` fastest (396 bytes a fill with indexes), then ledger, trades, positions; about
  0.9 KB a fill; nothing prunes (known). Nothing new in memory.
- **FAULT, FIXED, live (small): every day's backup left two side files that were never pruned.** The backup check
  opened the file the ordinary read-only way and SQLite wrote `limefx-<day>.db-shm` (32 KB) and an empty `-wal`
  beside it; pruning looks at `limefx-*.db` only. *Before:* with 17 older days seeded, 35 side files beside 14
  backups. *Fix:* the check reads the backup as the plain file that is kept and sent (immutable); the pruning round
  removes side files (a `-wal` that is not empty is left alone); a file that cannot be removed never holds up the
  off-server copy (reviewer's remark). *After:* none after the first round, 14 backups kept, check passes. Checks:
  daily check "the backups folder holds the backups only …" (read only; fails on the unfixed code) and weekly_sim
  "backup: the check leaves no side file …". On live since 16 Nov: about two small files a day, under 1 MB in all.
- For the owner: the day's backup and its off-server copy are taken at the first backup round of the India day (on
  the copy the day's file held 1 account while the books held 15 an hour later): a disk lost in the evening costs
  that day's trading.
- pip-audit 2.10.1, 52 packages: the same three reports in the one library the price-feed client pins; the fixed
  versions cannot be installed while that client pins it. Nothing new, nothing upgraded. Secrets: 503 commits of
  every branch scanned: none (placeholders and fake local values). To know: commits of 10 Nov hold the one-way hash
  of the password of the one-time test account "audit2" seeded on live: that account should be gone.
- Not tested: restore drill and 300 users (Sunday 6 Dec); the hosting's Python 3.12 by running (the reviewer
  compiled every changed file under 3.12); the real off-server send and message service; a margin call on a thin
  book across a kill; a power cut of the host (process kill only).

#### Security
- **LOOPHOLE, FIXED, live: a master could make another account impossible to delete.** A deleted account's name is
  freed by renaming it "name~deleted<its number>"; the New user boxes took such a name for a live account. *Before
  (private copy):* a master created "victim0e46~deleted3" (accepted) while account 3, the owner's own user
  "victim0e46", was alive; the owner's Delete of account 3 then ended in a server error every time ("UNIQUE
  constraint failed"). The same against another master's user. The master needs the login name and the account
  number (numbers run in order; he sees his own users'). *Fix (`app/main.py` `_name_free`, the four create
  addresses):* a name ending in "~deleted" plus digits is refused with the existing sentence "This username is not
  available — choose another one". Nothing existing is touched. *After:* refused at all four (also with capitals
  and spaces); "a~deleted" or "x~deleted7b" still work; the victim is deleted and its name free again. *Checks:*
  daily check, books, read only: "no live account carries the name mark of a deleted one" (fails with one planted);
  weekly_sim "new account: a name with the daily check's prefix or ending in the mark of a deleted account is
  refused …" (added on the reviewer's remark; covers the 3 Dec prefix refusal too). No coins, no data, no login
  involved. Possible since the mark exists (25 / 26 Nov). **The first daily check after the release says whether
  such a name exists on the live site**; if one does, deleting that account frees the name.
- **FAULT (one account using up shared capacity), FIXED, live: with the broker not answering, one user slowed
  everybody.** The fresh-price fetch of the order guard and the charts ran on the few shared workers (six on a
  two-processor machine) that also work out a new user's password, fetch the 3:00-3:30 average, write the backups
  and send the alarms; each waiting order then asked the broker again, one after the other, each for the 7 s
  time-out. *Before (real fresh-quote code, stand-in broker timing out after 7 s):* ONE user pressing Buy once a
  second on a late contract for 40 s: another user's chart 17.6 s (normally 0.03), a master's New user 17.9 s
  (0.9), the owner's average look-up 17.9 s, another user's order on a different late contract 62.6 s to its
  refusal; 17 broker requests in a row. Charts alone, eight at a time: 5.1 s each. An order on a fresh contract was
  never held up. *Fix:* the fetch and the charts each have workers of their own (16 and 8); when a broker request
  fails, every order waiting at that moment is told "try again" at once instead of asking again. *After:* chart
  0.03 s, New user 0.4 s, look-up 0.03 s during the same attack; the bystander's order refused after 2.2 s; 9
  broker requests. *Check:* timing_check "fresh price with the broker not answering: …" (12 → 13). Nothing changes
  while the broker answers; after a single failed request an order already waiting behind it is refused with the
  existing "try again" sentence where it might have asked again a second later (reviewer's remark; one more press).
  Possible since 2 Dec for orders, longer for charts. Nobody gains coins.
- **FAULT, FIXED, live: the Order Book record of a part-filled exit.** A stop-loss or target that sold only part of
  a position (buyers for part only) and more than half of it was written down with the lots LEFT, not the lots
  sold: 125 of 173 USDINR lots sold stood as "SELL 48 FILLED"; the trade said 125,000 and the coins were right.
  Currency, Crypto, Forex and Global only. *Fix (`app/engine.py`):* `skip=o.id` in the trim after a partial fill.
  *After:* an exit that sold 96 of 175 reads 96. *Check:* weekly_sim "part-filled exit (crypto): a stop that sold 5
  of 7 lots is written down as 5 lots sold …". Live since 26 Nov 08:27; old order lines are not corrected.
- **LOOPHOLE (rule bypass, the rest of the one closed on 3 Dec), fix WAITING on `security-fix/2026-12-04`: an
  intraday order filled a few seconds BEFORE the intraday square-off time.** Own clock, hours enforced, holding
  time 60 s: an intraday NIFTY buy filled 15:19:57.0 was closed by "Auto square-off (intraday)" at 15:20:10.7 at
  the bid with no slippage, while an overnight buy of the same instant was refused its sale ("54 seconds to go");
  again at 15:34:57 → 15:35:10; a stop-loss entry filled 35 s before the time alike. The pass runs once a minute at
  a steady phase a user can see. Once a day per contract; saved: the holding time and the 0.02% on the way out.
  *Held fix:* with a holding time, no new intraday position in the last 60 s before the square-off time (resting
  intraday entries likewise); with the holding time off nothing changes. New rule for a user's own order and the
  refusal sentence is not exact in that minute: the owner's word is needed. Check on the branch: weekly_sim
  "intraday: with a holding time of 60 s no new intraday position is taken in the last 60 s …". On live it would
  show as intraday orders filled in the last minute before 3:30 pm / 11:45 pm / 4:45 pm and closed within the
  minute (possible since 3 Dec 08:00; not looked at).
- **The six changes of 3 Dec attacked as a whole: no way round found.** Exit capped: whole position sold at 0 s,
  again at 1.05 s, Exit at 2.1 s → flat; 4 of 6 lots twice → the second sells 2; short 3, buy 6 then 3 → long 3;
  two logins pressing Exit and Sell → one through; never short, books exact. Flip: long 4 with a target of 4, a
  stop of 4, a stop of 2, an oversized exit of 6 and a far buy limit; 7 sold → short 3: the three pure exits
  cancelled, the oversized one and the buy limit stay with their margin; mirror image on the short side. Margin
  call: 10 crude lots with stop, target and two opening limits, coins removed → all closed and cancelled, no
  margin left blocked; shortfall: 6 of 10 squared off, the stop cut to 4. No new intraday position after the time
  by flip, market, limit, stop, product switch; exits and overnight taken; MCX after 11:45 pm refused.
- **7 Dec timing by hand on a pretend expiry day:** orders landing before 15:30:00 fill (an Exit sent 15:29:58.45
  filled), after: "expired"; while waiting for the average Exit, new order and the owner's Square off are refused;
  average published 15:32: future settled at exactly 24,310.06, the 24150 call at 160.06, the put 0; an order at
  15:44:57.6 filled, at 15:44:59.3 refused; books of eight accounts exact. MCX expiry night: a buy 2 s before the
  bell at 5,815.16 settled at the bid 5,813 (a loss).
- Fresh ideas that led nowhere: a free option by rounding; the "known device" mark as a login; a deleted account
  revived through the change addresses; a prefix name through capitals or odd letters; an oversized or
  wrong-product exit to dodge the intraday rule; resting exits to dodge a margin call.
- Sweep rows by hand: 4 and 14 (same-instant orders with the wait switched off: NIFTY put 132 lots on offer, 9
  orders of 24 → 132 bought; SENSEX put 85 → 85; never the same sellers twice), 6 in part, 19 and 25 (MCX and
  Currency strikes: part fills, the rest rests with its share of the reservation, a round trip loses), 11 (200
  contracts, 12 more from two logins), 20, 30 / 36 / 41 (feed silent 14 s with a 3% fall), 71, 72, 74, 75, 76 / 77
  in part; **81 UNCHANGED** (book stalled, prices flowing: a stop of 50 BTC lots sold at the bid from before a 3%
  fall: +20 instead of about −11,000: the item waiting on the owner's reading of the live note); 73 unchanged (a
  position opened 19 s before the MCX close carried a closing price 10 points above its fill); also 9, 21, 22, 78,
  94, 95, 98, 99, 102.
- Outside attacker: 121 addresses, 473 calls as visitor, user, master, master's user and owner: only the public
  pages, login, /healthz, the public price lists and the underlyings / futures lists answer a visitor; every
  owner's address refuses the other four; every master's address refuses visitor, user and owner. Login: same
  words for unknown and known names, locked after 4 wrong tries, cookie HttpOnly + SameSite + Secure on https,
  logged-out and password-changed logins dead; the half-way pass of the two-step login is not a login, 5 wrong
  codes lock. No framing, nosniff, content policy. Visitor price socket: 613 contracts asked, 8 public ones
  priced, no order or account messages; a 70,000-letter message closes the socket.
- All seven markets attacked by hand tonight; the daily check's attacks with the new flip line 346 / 0 four times.
- Not tested: the real broker (stand-in only) and the live server's number of shared workers; the cancel-at-fill
  of a resting intraday order by hand; the margin call on a thin book with exits resting (Risk's harness and UI's
  crypto case did); row 70; an expiring STOCK contract between 3:30 and 3:45 pm; whether a forged name exists on
  live.

#### Accounts
- Method: two isolated copies for about 100 minutes, all three feeds paused for every comparison, own sums from the
  raw tables. (1) One database through six server starts: 11 accounts (two traders, one without trades, one frozen
  after trading, one deleted after trading, one for the margin call, one for the shortfall, a brand-new one after
  the cut-off; a master at 30% with two users), 138 orders / 126 trades in seven markets, coins in and out around a
  test cut-off with 39 carried positions; then Fri 3:33 pm with the intraday rules on; Tue 8 Dec 3:32 pm with a
  3:00-3:30 average given to the feed; Sat 11:00 with hours enforced; `PT_ACCESS_ALL=0`. (2) A copy on its own
  clock Mon 7 → Sun 13 Dec, seven restarts, every midnight crossed, the REAL Sunday cut-off, then Monday. **About
  8,950 comparisons; no real difference** (26 lines differed, all explained: 12 the known mid-week test cut-off,
  10 own arithmetic on a shut Global contract, 2 the stand-in forex rate, 2 float noise).
- One story to the paisa, five times over: ledger chain; Master row; dashboard All Time / Daily / Weekly / Monthly
  in a real browser with the user panel; Weekly Settlement running and final; Performance; the user's Positions
  and P&L; user Excel (all time, this week, today, three statements); owner's Excel of each user, all-users Excel,
  the master's book Excel, Master summary Excel; master's stock + coins with users = coins given, his weekly
  record (book total = owner's 30% + master's share); Shadow Book by own netting. Frozen, deleted, no-trades and
  brand-new accounts counted once.
- Test cut-off (159): final rows = own figures of the moment before; one valuation line per carried position;
  original averages kept; the minute after: running week 0. Coins moved after it leave the finished week's
  Allocated as it was.
- **Seven days of a week on the copy's own clock (owed, done), 409 comparisons:** each day-start record = own
  figure of 23:58; Monday + … + Sunday = the week's final result for all four accounts (−6,666.51 −5,288.03
  −2,607.32 −2,322.83 +1,013.87 +1,427.87 −3,529.92 = −17,972.87); part-weeks = sums of their days; real cut-off
  rows stamped Sunday 23:59:59; finished week + running week = all time.
- Commission by hand, settings **0.033 / 0.12 / 8 / 0.061 / 0.0072 / 27 / 0.10, MCX futures 0.018**: 126 trades
  equal to the paisa, each in the ledger once. Slippage: 70 slipped fills (0.02%, then 0.04%): trade price = book
  ± the percentage, capped at the limit; none on the system's own orders. Coins: 27 coin lines = 27 activity lines.
- **New code of 3 Dec in the books (first audit), screens, ledger and Excel agree:** *flip:* stop and target
  CANCELLED "Cancelled — position closed" in table, Order Book and Excel; short 2 with 12% margin once.
  *Exit capped:* trades 2 + 4, the order row reads 4, margin all released. *Margin call:* one system order,
  commission 611.13 + charge 27.00, two ledger lines, once; exits cancelled only with the position closed.
  Shortfall on crude: 1 of 4 sold, the stop follows to 3. *Intraday refusal (3:33 pm):* market, limit and stop
  entry refused with **no order row at all**, no ledger line, nothing blocked; two waiting intraday orders reached
  by the market CANCELLED "Cancelled — intraday orders are closed for today", margin back; eight intraday
  positions squared off by one system order each: ordinary commission, no charge, no slippage. *Thin future, a
  waiting stop entry:* keeps waiting, margin blocked exactly once; filled once the rule was eased.
- **A Master's Square off in a master's user's books (owed, done):** six positions in five markets closed by six
  trades, ordinary commission, 0.02% on the four Indian fills, no charge, exits cancelled, a waiting entry left
  with its margin; his week, the master's record and the owner's view agree.
- **Crypto options (owed, done):** commission 0.061% of premium × rupee factor, no flat fee; carried; the
  in-the-money call settled at 1,282.951 (commission once), worthless puts 0 with no line.
- **The 7 Dec settlement average in the books (owed, done), 121 comparisons:** NIFTY future, calls and put of three
  accounts settled at the average 24,337.35, not the index as it stood (24,305.93); commission 610.35; one
  settlement and one commission line each naming that price; Excel and Trade History on it; margin freed.
- Awkward states: all feeds paused; Saturday with hours enforced (22 positions on the closing price on Master,
  user and Excel, the same a minute later); the minute after a cut-off; no trades; brand new; frozen; deleted.
  Segment switched off (19): no figure moved, the waiting add cancelled with its reason, reduce and Exit accepted.
- **Check added (daily check, books, read only), live tonight:** per account, what the trades of the last 5 days
  were charged = what the ledger's commission lines took. Fails with a charge line removed. (5 days, not the
  officer's 10: on the reviewer's remark the first live run must not reach behind the oldest code read.)
- Seen, not faults: a limit price sent by a program with stray decimals (80139.70000000001) becomes the fill price
  and is printed so in the ledger note (the app sends clean figures); an expiry trade's price stored as
  237.34999999999854 (shown 237.35).
- Not tested: the Exit BUTTON with a stop filling inside its wait (order door driven; UI pressed it); a margin
  call on a thin book in the books; the thin rule for a waiting LIMIT; the average for SENSEX and a stock
  contract; a holiday; an account deleted before trading; MCX option expiry in the books; the holding time (off).

#### Price
- Method: the whole site with every loop in one test process, hours enforced, on a clock the test moves, driven
  over HTTP with the live guard rules; kept as `tools/selftest/moving_clock.py`. Twelve scene runs, about 200
  comparisons; the lines that did not hold were the outage finding below or the officer's own scripts.
- **P4, the released "complete half hour" by hand on pretend expiry Tuesdays** (stand-in history read by the real
  average code, settled by the site's own loop): NIFTY complete at 3:31: settled 3:31:22 at 24,305.52 (index moved
  to 24,408 meanwhile), 24200 call 105.52, put 0. SENSEX 27 of 30 minutes at 3:31: asked 3:31 and 3:32, not
  settled; 3:33:21 with 30 bars: 79,818.20 (the 27-minute figure was 79,822.20). 27 minutes for ever: settled
  3:36:21 on the 27-minute average. 20 minutes for ever: 3:40:22 on the index as it stood, with the error line.
  Every run: 3:30:03 order and Exit "This contract has expired …", gone from search, resting limit cancelled.
- Row 68 (owed), index: feed disconnected 3:29:45 to 3:32:30: nothing settled while down; after the reconnect all
  settled 3:33:22 on the averages.
- **P4, MCX future and option expiry BY HAND (owed; row 20):** crude long settled at 5,839.00 = the BID of the
  closing book; GOLDM short at the ASK 76,412; crude 5700 call 140.00 = middle of the future's book less the
  strike; put 0; MCX commission once; 4 s after the close; resting stop "contract expired"; gone from the lists.
- **FOUND, for the owner (extends the 21 Nov item; nothing built): an MCX expiry in an outage.** Feed down
  11:54:45 pm to 11:56:42 pm, the market 2% away: nothing settled while down; then the long crude settled at
  5,724.00: neither its close (5,839) nor the first bid after (5,722) but the last price seen cut to the other
  side of the first book; options against the first book after (call 23.00 instead of 140.00). The cut only ever
  works against the user; no coins can be gained. It needs the exchange's settlement price.
- **P4, Currency BY HAND (owed; rows 26, 103):** USDINR overnight long settled 12:30:44 at the SPOT rate 84.8147
  (own bid 84.71); EURINR at the cross rate; JPYINR (spot not this pair's on the copy) at the ask of its closing
  book; the 84 call at spot less strike. **"Currency intraday on the last day settles 12:30 as before" proven:** an
  intraday short still open at 12:17, a lot added at 12:17, settled 12:30:44 at the spot rate with no square-off.
- P1 (Mon 7 Dec 11:00): 14 market fills in seven markets: NSE / BSE / MCX / Currency the exit side ± 0.02% to the
  paisa (NIFTY 24,360.05 → 24,364.92); Crypto / Forex / Global the book's own side, never better; shut market,
  Monday 9:15:00 and a holiday refused in plain words. P2 / P3 (18 of 18): Friday close: P&L before = after,
  quotes moved 1% and nothing moved; owner's Live Positions the same; Saturday 7 of 8 on the closing price; test
  cut-off: 8 carried at the valued price, averages kept; **restart on the same database on a Saturday:** same
  closing prices, none at zero. P5: BTC 0.001 × the crypto dollar rate; EURUSD / US500 the forex rate, remembered
  with the source disconnected.
- **P6 DISCONNECTED (rotation), each feed in turn, 53 of 53:** order, Exit and a limit through the old book
  refused in plain words; positions keep their last price; six resting stops and targets did not fill while the
  market "fell" 3% unseen; an account short during the outage had only its BTC lots squared off; just back: the
  stops filled at the new bid less 0.02%, never at the old price. Rows 30 / 36 / 41, a feed SILENT then a 3% gap by
  hand (23 of 23): refused after 8 s, stops fill at the new book.
- **FOUND (display), fix WAITING on `security-fix/2026-12-04`: a silent crypto or forex feed is not shown on the
  screen.** *Before* (browser, 412): source silent 16 s: the order is refused as offline but the app is told
  "connected": no "Price feed down" bar, the chip as on a normal day. *After:* bar and chip show and go within 9 s
  of the return. Check on the branch: weekly_sim "feed connected but silent …". Held: the bar would also show in
  the forex source's nightly pause and all day on a weekday forex holiday (reasoned from the code, not run). As
  old as the silence rule (16 Nov). No coins either way.
- Rows: 1, 7, 8, 9, 12, 16, 17, 20, 23, 26, 28, 30, 35, 36, 38, 40, 41, 68, 69, 102, 103. Not tested: a STOCK
  contract's expiry by hand; the broker's real history and fresh quote; rows 19, 25, 73, 90 by Price; crypto
  option expiry by Price (Accounts did); Excel and Shadow Book of a shut market; a Global daily break; a silent
  Indian feed (cannot be simulated).

#### UI
- Method: one copy with 14 accounts (10 positions in seven markets, a bought and a sold option, stop + target + a
  waiting limit; a master at 35% with two users), a test cut-off with 19 carried positions and trades after it.
  About 1,170 screenshots: owner's page 1440 / 412 / 360 / 820 dark and light (Users with all four filters, user
  panel, Masters section, Weekly Settlement, Performance, Shadow Book, Settings); the master's own page at the
  four sizes in both themes; the user app at 360 / 412 / 820 / 1440 in both themes (every tab, lists, chains, ten
  tickets). All measured by script (nothing wider than the screen outside the known sideways tables, no
  "undefined" / "NaN", no script error); about 45 read by eye.
- **FAULT, FIXED, live: on a 360 / 375 wide phone the ticket's market depth was wider than its box and the Offer
  quantity was cut off** (BTC in rupees 30 px, Global 24, Forex 17, NIFTY 8: "400" read as "4", the total "5000"
  as "50"). *Fix:* one CSS rule under 400 px (11 px type, tighter cells; a longer number scrolls sideways). *After:*
  0 cells outside at 360 / 375 / 390, 412 unchanged. Check: site_check "User order ticket on a 360 / 375 wide
  phone: every figure of the market depth is inside its box".
- **FAULT, FIXED, live: My Profile > P&L on a narrow phone broke an amount between its minus and its figure**
  ("Worst -" / "₹535"), so a loss could be read as a plus. Display only.
- **FAULT, FIXED, live: a dead button.** With no install offer from the browser the banner's by-hand sentence
  still carried an Install button that could only repeat it. Hidden now, as in the iPhone hint. Check for both:
  site_check "User, My Profile on a 360 wide phone: no amount … can break …; … no dead Install button".
- Every button pressed by real taps: user app at 360, 39 of 39 (Pulse, search, lists, chains, every ticket control,
  P&L, Account); owner's Masters section at 1440 and 412, 26 of 26. **Owed items done:** the chart; the
  trading-access switches by clicks (`PT_ACCESS_ALL=0`: the server's table follows each click, the user's Account
  list changes without a reload, another user's does not); the iPhone install hint; the 3:20 pm square-off on a
  screen; the master's own page in the light theme by eye.
- Figures compared on screens: Shadow Book cards = sums of the By User rows; Performance closed trades = Dashboard
  realised + commission with the sign turned; the master's finished week adds up.
- Not tested: Settings in the light theme by eye; the owner's page at 360 / 820 by eye beyond the Shadow Book; a
  real phone; the browser's real install prompt. The reviewer's cosmetic notes, left: under 400 px the depth
  header "Offer" keeps its wider padding; if the browser offers an install after the by-hand sentence was shown,
  the button returns beside that sentence.

#### Risk (50x cap; 1,000,000 coins, 80% used; 3 Dec in brackets)
- Method: `tools/selftest/risk_moves.py` in full (968 judged points, 0 failed: 880 + two new blocks `mcall` and
  `back`), a real browser at 360 on the moving-clock copy, the stand-in sources frozen by hand.
- R1, 102 hard moves, seven markets: **unchanged to the coin.** Warning, shortfall, square-off; only the lots
  needed; worst loser first; a bought option never touched; the charge once per system order. Net Balance after a
  10% gap, future: NSE +451,756 (+451,756), BSE +359,116, MCX +358,538, Currency −1,676,652, Crypto −3,032,825,
  Forex −3,000,058, Global −2,962,095 (all as 3 Dec). About 1.7 times the coins below zero in Currency, about 3
  times in Crypto / Forex / Global (33x and 50x: the gap is past the whole margin in one step). 5% gap: Currency
  −344,468, Crypto −1,034,620, Forex −1,001,453, Global −982,524. A 10% slide ends above zero everywhere.
- **R2 owed, the released margin-call fix under a hard move (`mcall`, seven markets):** buyers for a third of the
  position, stop and target for all of it and an opening limit elsewhere: the margin call sells only what the book
  shows (NSE 32 → 22, MCX 100 → 70, Currency 2,758 → 1,843); the opening limit is cancelled at once; the lots
  still open keep stop and target, cut to the lots left; one charge per system order; at the target the account
  ends flat. Fails without the fix (1,050 units short in NSE). **The released Exit fix** (`race`): an Exit crossed
  by the square-off sells what is left (Currency 306 of 315), crossed by a margin call "already been closed",
  crossed by the user's own stop ends flat.
- **Rows 66 / 51 with feeds SILENT and JUST BACK (owed):** by hand, crypto then forex source frozen: accounts short
  of margin NOT squared off on the old price in two passes; closed at the NEW price when the source spoke 3%
  lower. Block `back`, seven markets × 5% and 10%: nothing closed while down or just back; same end figures.
- **Hard moves through the screens at 360 (owed): Crypto, Forex, Global, NSE:** "Margin low" bar first (−0.27% /
  −0.30% / −0.30% / −5.0%), then the shortfall bar and the "Position liquidated" pop-up (BTC 5,344 → 4,928 lots,
  EURUSD 378 → 362, US500 56 → 52, NIFTY 3 → 2) naming lots, price, charge and Available now; the charge in the
  ledger once; OK closes it for good; 10% gap: coins on the screen = the books with the minus sign. Nothing cut off.
- **A master's users in a 10% gap (owed):** crypto user 5,336 lots → 0, coins −3,055,417; NIFTY user 3 → 2; the
  same rules and pop-ups; the master's stock untouched; the owner's 40% worked out on the whole loss (the open
  question of 26 Nov).
- Small, for the owner: a position covered by several stop orders (above 500 lots or the freeze quantity) keeps a
  resting total larger than the position after a partial square-off (each fill cuts the rest; ends flat in seven
  markets); the margin-call pop-up does not say that the account ended below zero; an account at the edge was
  again squared off twice in a row (known, 3 Dec).
- R3 unchanged: NIFTY 7.3x, SENSEX 8.0x, crude 8.1x, gold 7.7x, silver 5.5x, Currency 33.1x, Crypto / Forex /
  Global about 50x. Many accounts on one side: nothing for anyone else.
- Rows 22, 45, 51, 62, 66, 78, 80, 86, 87, 88, 95, 98. Not tested: two losers and two pop-ups in a row on a
  screen; the weekly warnings through the screens in Crypto; the master's own page during a gap; the holding time
  through the screens in a gap.

#### User experience
- U1, a brand-new user on a 412 phone by real taps, timed, with the live rules: every step under 3 s (login 0.5,
  password change 0.9, tabs 0.4, search 0.35, first BUY 1.61 of which 1.5 the deliberate wait, stop-loss 1.57,
  target 1.60, Exit 1.60, Order Book / P&L / Ledger 0.4, log out 0.3). No dead end. He got no notice of the 60 s
  rule (item 40).
- U2, refusals read on the phone, all plain, nothing reworded: not enough coins; segment not activated; lots (too
  many, 0, empty, 1.5); limit price 0 or −5; stop-loss without or on the wrong side of its trigger; thin
  liquidity (both); price a few seconds old; one order at a time; feed down; holding time; the new intraday
  sentence; weekly settlement running; thin option book; **expired contract (owed, reached)**; market shut;
  **account frozen while the app is open** (login page with "Account frozen — contact your trainer" within 3 s).
  Not reached: "Too many orders on contracts you are not viewing", "Nobody is selling …", "Too little trading …".
- U3 (rotation): the Master's notice to all users: once, within 22 s on an open app, again when the text changes,
  markup as text; a message for one user: he once, another nothing. Access switch: no pop-up (item 6); list and
  ticket follow at once. Install banner: iPhone hint without Install button, inside the screen at 360 / 390, ✕
  closes for good; Android: only when the browser offers.
- Confusion list: seen again 3, 6, 8, 16, 24, 25, 37, 40, 43; answered 27; new 44 to 52.
- To time one night (UI's observation): after an own-clock restart that jumps over a Sunday every order was
  answered "Weekly settlement is running" for about two minutes (taken for an effect of the test clock; whether a
  real Sunday cut-off can hold orders that long was not looked into).

#### Compliance (housekeeping, not a legal opinion)
- C1: 75 owner / master addresses by those who may not: visitor 75 × 401, user 75 × 403, master on the owner's 62 ×
  403, owner on the master's 13 × 403; a master on another book's user 6 × 404. Two-step login for a second owner
  and a master by hand: password alone gives no login; the half login as Bearer or cookie 401; wrong or empty
  code 401. The live rule "no owner or master without two-step login" in-process. Passwords: slow one-way hashes;
  none of 18 passwords readable in 11 files of the data folder or 50 answers; no hash or secret in 50 answers. The
  two-step secret readable in the database (known). New, small: a second owner login is not asked to choose its
  own password at first login.
- C2: 62 actions of the owner and a master: 68 of 68 lines carry who, when, from where and what (from → to, never a
  password); only the owner reads the record. No line (known): logins, a wrong password, downloads, looking only,
  own password change, a refused action. The actions touched by recent code all leave lines.
- C3: held: login name, display name, password hash, two-step secret, trading records, the address a Master action
  came from; no e-mail or phone. The server's own output keeps every caller's address, time and path (how long:
  the hosting's setting). Nothing of user A in user B's 23 answers, Excel or socket, nor in a visitor's socket;
  nothing of the owner's users in a master's answers. A deleted account cannot log in, its name is free; its
  records stay, marked deleted (decision of 25 Nov). New, small: the owner's list of pop-ups waiting keeps a
  deleted account's unread pop-up.
- C4: the percentage and flat fee shown before the order equal those charged and the ledger line in eight
  contracts of seven markets (the amount differs by the slippage; known). No provider name in the refusal
  sentences (the 3 Dec ones included), the three pages, manifest, service worker, 32 answers or 4 Excel files.
  Nothing promises profit. No plain sentence that trading is in coins; no terms, risk or privacy note (known).
- C5: whether the business is within the law is for the owner's lawyer and accountant.

#### Release
- Independent reviewer (fresh agent; saw only the diff against live, the rules, D's conditions and the list of
  claims; read the surrounding code, compiled the 11 changed Python files under Python 3.12, parsed the page
  scripts, ran timing_check 13 / 0 and his own snippets: the fresh-quote code under concurrency with the broker
  failing, answering and failing once; the immutable backup check against the ordinary one on 60 damaged copies:
  same verdict every time): **APPROVED WITH REMARKS, nothing held.** No change to money, margin or P&L, no rewrite
  of past records, no schema change, package, environment setting or secret.
- Remarks taken in before the push: (1) the new commission check looks back 5 days, not 10 (he could not prove
  the code live before 27 Nov booked every charge on both sides; a false alarm on history was possible for two
  days); (2) simulation checks for the fixes themselves, not only detection on live: the two name refusals, the
  backup side files; (3) the side-file clearing can never hold up the off-server copy. Remarks noted, not acted
  on: after one failed broker request an order already waiting behind it is refused "try again" (in the report);
  the 11 px depth type and the hidden Install button are small changes of look that fix proven faults (named in
  the report); `moving_clock.py` sets its environment with setdefault (test tool; force the values one night).
- Held before the review, on `security-fix/2026-12-04` (two commits, each with its check): no new intraday
  position in the last 60 s before the square-off time (a new rule for a user's order); the "Price feed down" bar
  while a crypto or forex feed is silent (a red bar the owner has not seen in the nightly pause and on holidays).
- Check counts: attack checks 3 (daily check: name mark, flip in seven markets; guard_check: two sells inside one
  wait); normal-working 9 where the nightly limit is 5 (daily check: commission, backups folder; weekly_sim:
  part-filled exit, domain reminder, backup side files, name refusals; timing_check: broker not answering;
  site_check 2): every fault fixed keeps a check and the reviewer asked for two more.
- Not tested: the restore drill and 300 users (Sunday); the real broker, message service and off-server send;
  whether a forged name exists on live (the 10:05 am check tells); a stock contract's expiry; a silent Indian feed.
- Gates on the merged work before the reviewer's remarks: safety check 348 / 0, browser 333 / 0, Masters 92 / 0,
  timing 13 / 0, guard 52 / 0, no server error, weekly simulation 6941 / 0. Then,
  with the remarks in, twice in a row on exactly the code pushed: safety check 313 / 0, browser 333 / 0, Masters
  92 / 0, timing 13 / 0, guard 52 / 0, no server error, both times, and weekly simulation 6941 / 0. (313, not 348:
  those two runs fell into the Global contracts' real daily break, so the Global attack lines were replaced by
  "market is closed: order refused"; Global was attacked in the 348 / 0 run and by the officers.) On
  `security-fix/2026-12-04`: weekly simulation 6945 / 0; the officers' own gates on each held commit (run.sh
  without the browser 338 / 0 on the intraday one; the full run.sh 338 / 0, 331 / 0, 92 / 0, 12 / 0, 51 / 0 on the
  feed bar); the browser check was not run on the combined branch. The log and the report were read for provider
  names and secrets by the coordinator.

### 2026-12-03 (officers' nightly audit, night of 2 → 3 Dec) — one loophole closed and live (a master could create a hidden account outside every rule); fourteen faults fixed and live; five changes wait on `security-fix/2026-12-03`
Self-test at the start (main ab1cc0a): safety check 337 / 0, browser check 328 / 0, Masters check 92 / 0, timing 9 / 0,
guard 48 / 0, weekly simulation 6910 / 0, no server error. Everything after 70f174b counted as "recent": the order
guard of 2 Dec (1.5 s wait, fresh-price rule, one order a second, thin-futures refusal, market slippage, holding
time), the hidden slippage note, the trading watch, the announcement pop-up, the NSE / BSE timing change of 7 Dec.
Five officers' agents worked side by side, each in its own worktree and isolated copy; the coordinator ran the load
test on a quiet machine before they started, found and closed the loophole below, merged (three officers had fixed
the slippage note and two the expiry-day times independently: one version of each kept), ran the gates and had the
result reviewed. Not a Sunday night: no restore drill, no 300-user test (both due Sunday night 6 Dec).

#### Technology
- T1: fresh copy answers after 1.3 s, 0 tracebacks, /healthz 200; after 5 minutes all TEN jobs beating (the new
  trading watch among them; its first beat comes 200 s after a start), today's backup passes. **Alarm of the night
  BACKUP BAD** (today's backup replaced by a half-written file, the real backup loop): ONE message in plain words
  ("… did not pass its check: could not open the backup (DatabaseError). The books themselves are not affected …"),
  Site health shows the failed check, the file is set aside as .bad, /healthz stays 200; the next round writes a
  backup that passes, no second message. Known: on live the next round is up to an hour later. **Forced restart
  with the 1.5 s wait ON** (12 accounts, seven markets, coin gifts running, kill -9 after 200 answered orders): 12
  requests were cut off, all inside their wait: none of them in the books; the 200 answered orders as answered,
  none twice; positions = sums of trades; ledgers unbroken; integrity and foreign keys clean; answering 1.0 s later.
- T2 (coordinator, quiet machine, fresh copy): 100 users 60 s: **LOAD RESULT OK**, 588 orders filled, none refused,
  no server error, safety check after it 333 / 0. Screens 14 ms median (95% under 303), orders 1,562 ms median
  (95% under 1,903), 47 requests a second. The order figure is the owner's 1.5 s wait plus about 60 ms of work
  (2 Dec: 93 ms without the wait): more than double on paper, by design, not a slowdown.
- T4: nothing since 70f174b changes packages, tables or columns; the new environment settings all have defaults;
  new settings keys only. **Proven on a database made by the code of 70f174b** (4 users, a master and his user, 61
  fills in seven markets, a test cut-off with 34 carried positions, resting orders, a frozen and a deleted user):
  tonight's code starts on it in 1.3 s, 0 tracebacks, same schema, every old row identical, old logins work, 20
  Master screens and 3 Excel files answer, the guard settings show 1.5 / 3 / 1 / 0.15 / 120 / 0.02.
- T5: the backup holds all 12 tables and every account, hashes only; pruning keeps the 14 newest of 21, today's
  among them (.bad files are not pruned: known); the encrypted copy opens only with its password (wrong, empty, a
  space added, one bit changed: refused). Growth: nothing new adds rows per order; in memory the order-gap table
  is one number per account (cut above 5,000), expiry averages one entry per underlying and day.
- **FAULT, FIXED, live: the daily trading watch could eat the server's memory.** It asked the broker for 55 days of
  one-minute prices for every contract traded that day and each answer stayed in the chart memory until the next
  restart (stand-in broker: 10 contracts 77 → 176 MB, 40 contracts 77 → 406 MB). Now it asks only for the hours it
  looks at and keeps nothing (40 contracts: 77 → 98 MB, same findings); the chart memory keeps its 40 newest
  answers; a history that does not answer leaves a warning, not an error alarm. Report only: no order, price or
  figure involved. Check: guard_check "trading watch on the real feed: …". On live since 2 Dec 16:50: the runs of
  2 and 3 Dec may each have held that memory until the next restart (tonight's push restarts the site).
- **FAULT, FIXED, live (Risk officer found it): "Exit all at market" answered with a server error when the
  position was closed during the Exit's 1.5 s wait** (by the automatic square-off, a margin call, the user's own
  stop, a Square off). Now "This position has already been closed"; no order, no coins either way. Check:
  weekly_sim "Exit pressed, the position is closed by the square-off while the Exit waits …" (fails without the
  fix). Possible on live since 2 Dec 16:50; nothing was lost, the user saw an error.
- **FAULT, FIXED (daily check itself):** from 7 Dec an expired INDEX future fell out of "closing price taken in the
  last seconds before it stopped" (judged against the segment's 3:45 pm instead of its own 3:30 pm) and one settled
  between 3:45:00 and 3:47:30 would have given a false alarm. Read only; an existing check corrected.
- The watch as a job: runs in a worker thread, cannot block orders, is a watched job, marks the day done before it
  starts; cost at 15:50: one history request per contract traded that day.
- pip-audit: the same three reports in the one library the price-feed client pins, nothing new. Secrets: 477
  commits of every branch scanned: none (placeholders and fake local values only).
- Not tested: restore drill and 300 users (Sunday); the hosting's Python 3.12 (here 3.13); the real off-server
  send; the watch against the real broker (stand-in only).

#### Security
- **LOOPHOLE, FIXED, live (coordinator): a master could create a hidden account outside every rule.** The daily
  check's two test accounts are recognised by the beginning of their name (`zz-probe-`), and everything that
  begins so is left off every list, out of the weekly record, the Shadow Book, the trading watch and the owner's
  alarms, and is exempt from the order guard (wait, one order a second, slippage, holding time) and the
  trading-access switches. The ordinary New user boxes took such a name. *Before (private copy):* a master with
  1,000,000 coins created "zz-probe-7be9dc" with 400,000: accepted; the account was on neither his own list nor
  the owner's view of his book (1 user shown, stock 200,000 + 400,000 with users against 1,000,000 given: 400,000
  coins in sight of nobody); its market buy and the sell straight after were answered in 0.02 s each at the bare
  book price (an ordinary user: 1.5 s, slippage, one order a second), and its results would never have entered the
  master's weekly record, on which the owner's share is worked out. The owner's own New user, New master and New
  full-control login boxes took such names too. *Fix (`app/main.py` `_name_free`, four create addresses):* a name
  beginning with the prefix is refused ("This username is not available — choose another one"); nothing existing
  is touched. *After:* all four refused (also with capitals and spaces); an ordinary name works as before (1.52 s).
  *Check (daily check, books, read only):* "no account but this check's own two carries the check's name": fails
  with one such account planted in the throw-away database (337 / 1), passes otherwise. **On the live site the
  first run after tonight's release (10:05 am) will say whether such an account already exists**; from here it
  cannot be told. As old as the Masters feature (25 Nov) for a master; the rule exemptions date from 2 Dec.
- **No way found to gain coins from nothing, reach another account or change data without a login.**
- **LOOPHOLE (rule bypass), fix WAITING (branch item 1): an intraday order placed after the intraday square-off
  time escapes the holding time and the exit slippage.** Hours enforced, clock at 3:35 pm, holding time 60 s: an
  intraday NIFTY order is accepted and the once-a-minute square-off closes it at the book price with no slippage
  and no charge; timed five seconds before the pass, three rounds in a row closed after 3.1 s each, while an
  overnight position could not be sold that minute. Open in the last 10 minutes of NSE / BSE / MCX and the last 15
  of Currency, every day. Held fix: from a contract's square-off time no NEW intraday position is taken (a resting
  intraday order that would open one is cancelled when its price is met); exits, overnight orders and the
  square-off unchanged. A new rule for users with a new refusal sentence: the owner's word is needed. Checks on
  the branch: weekly_sim "intraday: …" (4). On live it would show as intraday orders created after the square-off
  time and closed by "Auto square-off (intraday)" within the minute (possible since 3 Dec 08:00; not looked at).
- **LOOPHOLE (rule bypass), fix WAITING (branch item 2): the thin-futures refusal is asked only when an order is
  placed, and never for a stop-loss entry.** With the contract thin a market buy is refused ("Thin liquidity
  alert"), a BUY stop a point and a half above the price is accepted and fills seconds later; a buy limit placed a
  moment before the contract turned thin fills while thin. No coins are created (the user pays the wide book and
  the slippage). Held fix: the rule is asked again when a resting order that would OPEN a futures position is
  about to fill; it keeps waiting while the contract is thin. Check on the branch: guard_check "a stop-loss entry
  whose price is reached opens no futures position …".
- For the owner, proven, nothing built: (a) the holding time looks only at the last trade that ADDED: long 2 lots
  for 63 s, 1 sold and bought back 2.6 s later, both filled: one quick round trip a minute against old lots;
  (b) a master's Square off on his OWN user skips the wait, the fresh-price rule and the holding time (his user's
  position closed 2.6 s after opening; once on a price 5 s old): decided for the owner's button on 2 Dec, open
  for a master, who creates his users himself.
- Fresh ideas tried for real that led nowhere: hanging up during the 1.5 s wait (clean close and reset at 0.2 /
  0.7 / 1.3 s, a 0.6 s client timeout: 7 of 7 orders filled all the same; check added); every way to a fill read
  from the code (order, Exit, resting orders, Square off, automatic closes; there is no change-an-order address);
  one order a second across two logins plus Exit (one through), 30 at once (1), another account not held up;
  the holding time in all seven markets by market sell, Exit, flip, marketable limit, flip by limit, a stop one
  step under, intraday product, two logins, a sell limit placed before the buy: first later trade 60.08 to 60.90 s
  after the opening one, everywhere; slippage: 75 fills on NSE, BSE, MCX, Currency (four decimals), none better
  than the book, margin asked on the price after slippage; a marketable limit whose stream stopped stayed open on
  the old price; one user hammering a contract with no fresh price did not delay a bystander; no slippage word or
  book price in a user's or a master's answers, socket, Excel (32 places); the three new owner's addresses refuse
  visitor, user, master, and odd inputs (nan, 1e308, markup, a 5,000-letter name, edge dates) are clamped or refused.
- Sweep rows by hand: 1, 2, 3, 5, 10, 12, 17, 23, 24, 28, 35, 40 (0 of 42 fills better than the book, books
  exact, a double exit ends flat, 12 at once from two logins → 1), 13 in part, and **55 and 56 conclusive this
  time**: 80 stuck request bodies: a user's screen 6 ms median, each stuck request ended with 408; four visitor
  sockets sending about 240,000 pings each in 8 s: a user's screen 10 ms median. The 29.5 s sample of 2 Dec was
  most likely the bystander sharing the senders' address.
- Outside attacker: 121 addresses, 358 calls: every owner's address refuses a visitor, a user, a master and a
  master's user; every master's address refuses a visitor, a user and the owner; a visitor is answered only by the
  public pages, login, /healthz, the public price lists and the underlyings / futures lists. Login: the same words
  for unknown and known names, locked after 4 to 5 wrong tries, cookie HttpOnly + SameSite + Secure on https,
  logged-out and password-changed logins dead, the second step cannot be skipped (5 wrong codes → locked). No
  framing, nosniff, content policy; markup in names, notes and notices shown as text. Visitor price socket: 404
  contracts asked, 5 public ones priced.
- All seven markets attacked by hand tonight; the daily check's proven attacks 337 / 0 at the start.
- Not tested: the real fresh-price fetch against the broker; partial fills inside the holding time; row 22 by
  Security (Risk ran it); the cancel-at-fill of row 13. The daily check cannot attack the guard rules: its two
  accounts are exempt from them, so those checks live in guard_check on the private copy.

#### Accounts
- Method: three isolated copies, prices paused for every comparison, own sums from the raw tables. (1) One
  database through four server starts: 13 accounts (two owner's users, one without trades, one frozen after
  trading, one deleted after trading, one deleted before, two for the forced square-off, a brand-new one, a
  master at 35% with two users), 88 fills in all seven markets, coins in and out around a test cut-off with 18
  carried positions, hours enforced, a Saturday. (2) A copy with `PT_ACCESS_ALL=0`. (3) A copy on its own clock
  (new tool `tools/selftest/own_clock.py`): Monday 30 Nov 23:45 → midnight and month end → Sunday 6 Dec 23:50 →
  the REAL Sunday cut-off → Monday. **About 21,000 comparisons; two real differences, both display faults, fixed.**
- One story to the paisa: Master row; dashboard All Time / Daily / Weekly / Monthly; Weekly Settlement running and
  final; Performance; the user's Positions, P&L, Ledger, Order Book answers; user Excel (all time, this week, last
  week, the three single statements); owner's per-user and all-users Excel; Master summary Excel; master's weekly
  record; every ledger an unbroken chain; finished weeks + running week = all time; Shadow Book totals by own
  arithmetic (110 comparisons).
- Commission by hand, settings 0.027 / 0.15 / 7 / 0.049 / 0.0083 / 33 / 0.12, MCX futures 0.016: 187 trades equal
  to the paisa. **Market slippage (new):** 117 slipped orders recomputed (0.02%, then 0.035%): trade price = fill
  price, commission on the slipped price, realised P&L, ledger and every Excel file on the same price; the user
  and a master see the fill price only, the owner's panel keeps the note. **Auto square-off charge (owed):** NIFTY
  2 lots: commission 991.65 + charge 33.00, two ledger lines, once; 22 system orders = 22 charge lines = 22 Excel
  lines. **Daily / Monthly across a real midnight (owed):** day-start records = own figures of 23:59; Monday +
  Tuesday = week so far; November + December = all time. Real Sunday cut-off on the copy's clock: week rows = own
  figures of 23:58, stamped 23:59:59.
- Awkward states: market shut (11 positions on one closing price everywhere), weekend, feed not connected, the
  minute after a cut-off (1,947 / 0), no trades, brand new, frozen, deleted after and before trading. **Segment
  switched off (owed): 1,792 / 0**: no figure moved, a waiting order cancelled with its reason, add and flip
  refused, reduce and close accepted. Coins: 23 coin lines = 23 activity lines, each once.
- **FAULT, FIXED, live: the owner's note of a slipped fill named wrong prices above 10,000** (six figures kept:
  "24331 → 24335.8" for a fill at 24,335.82 on a book price of 24,330.95; 27 of 54 notes in the run). Found
  independently by Accounts, Price and UI; now both prices to the paisa. The note only: fill price, commission,
  P&L, ledger and Excel were always right; old notes are not rewritten. An existing guard check made stricter.
- **FAULT, FIXED, live: a period ending before an account existed showed a result.** An account made on a Monday
  that traded at once showed −11,427.24 for the week before in its Excel and for "yesterday" (the period's end
  was read from the account's first day-start record, written up to 45 s after creation). Now 0. Display only.
  Check: weekly_sim "new account: yesterday and last week, when it did not exist, show no result …" (fails
  without the fix). On live only if a user traded within 45 s of his account being made.
- Not tested: all seven days of a week adding up (Monday + Tuesday only), crypto options, a holiday, the 7 Dec
  settlement average in the books (Price did the settlement itself).

#### Price
- Method: the real site with all its loops inside one test process, the clock moved while it runs
  (PT_FAKE_NOW), hours enforced, the simulated feed's `expiry_avg` hook; restarts = kill -9 and a new process.
- **Timing change of 7 Dec used for real: 62 of 62 comparisons right.** Tue 8 Dec: at 3:29:30 pm the expiring
  NIFTY option and future trade; at 3:30:00 every expiring INDEX contract (NIFTY and SENSEX futures and options)
  answers "This contract has expired …", Exit and Square off too, and is gone from search, the lists and the
  chain dates; the 15 Dec NIFTY and the 8 Dec RELIANCE contracts trade on to 3:44:30 and stop at 3:45. Resting
  orders on the expired contracts did not fill with NIFTY moved ±1% and were cancelled as "contract expired".
  Settlement: positions wait at their 3:30 price, nothing asked before 3:31; at 3:31:05 the future at the average
  24,263.80 (index 24,301.15), 24200 call 63.80, 24400 call 0, RELIANCE at 3:45; commission once. Inside the
  wait: no exit; a test cut-off carries the position at the 3:30 price and the later settlement books the rest
  (sums exact); a margin shortfall squares off the tradable lot, never the waiting ones. Restart in the wait:
  settled once. An average 6% off: not used, settled on the index, error logged. Intraday: index future squared
  off 3:20:10, stock 3:35:10; before 7 Dec everything as before (3:30 / 3:40). Calendar: 14 moments around the
  change with a real order each.
- **FAULT, FIXED, live before it bites: the order sheet named the segment's times for an index contract on its
  expiry day** ("Squared off at 3:35 pm", "Cancelled at 3:45 pm"; the server acts at 3:20 and 3:30). Found
  independently by Price and UI. Now 3:20 / 3:30 for that contract that day; everything else reads as before.
  Check: site_check. Nobody affected: the first such day is Tue 8 Dec.
- **FOUND, fix WAITING (branch item 4): the 7 Dec code also changed Currency, against "Currency unchanged".** The
  clause "ten minutes before the contract's own last moment" is not limited to NSE / BSE nor to dates from 7 Dec:
  5 lots USDINR intraday on the contract's last day: the code of 2 Dec settled them at 12:30; the code live since
  3 Dec sells them at the book at 12:15 (the sheet says 4:45 pm). Held fix: NSE / BSE only. Check on the branch:
  weekly_sim "timing: Currency is unchanged …". Next currency expiry: 29 Dec. It changes what happens to a
  position, so it waits for the owner's word either way.
- **FOUND, fix WAITING (branch item 5): an average from 27 of 30 minutes is accepted at 3:31** (stand-in broker:
  26,200.00 instead of 26,196.00, 300 coins a NIFTY lot). Held fix: a complete half hour is waited for until
  3:36 pm. Checks on the branch: timing_check 9 → 12.
- For the owner: when no average comes within 10 minutes the contract settles on the index as it stands THEN (in
  the test 99.87 points, 7,490 coins a NIFTY lot, away from the average); if the broker's history does not answer
  for index and stock tokens every expiry goes this way. **Still owed before Mon 7 Dec: look at
  /api/admin/expiry-average on the live site.**
- P1 (Mon 7 Dec 11:00): 21 market orders + 28 reached limits on 7 contracts: book ± 0.02% to the paisa (USDINR
  84.99 → 85.007 / 84.973), a reached limit never beyond its limit nor better than the book, a triggered stop at
  bid − 0.02%; Crypto / Forex / Global at the book, no slippage; square-off and expiry none. Shut markets refuse
  in plain words; Monday 9:15:00 "just opened". P2 / P3 / P5 (13 of 13): closing price on user and Master, P&L
  unchanged with quotes moved 1%; 8 positions in 7 markets carried at the valued price, averages kept, new week
  at 0; Saturday restart: nothing at zero; BTC factor 0.001 × the crypto dollar rate, EURUSD / US500 the forex rate.
- P6 SLOW: price 3.5 s old with no fresh one: order and Exit refused, no order row; resting target and stop do
  not fill while the price stands still and fire on the new book when prices return. **Not covered (for the
  owner):** the automatic square-off filled 1 RELIANCE lot at 1,286.25 on a 12 s old price (market 1,272.30:
  6,975 coins); margin call and intraday square-off go the same way. Crypto / Forex / Global filled on prices 5.6
  and 20.6 s old (their limit is 300 s: known).
- Rows 7, 9, 26, 42, 69; 16, 68, 73 in part. Not tested: MCX / currency-spot / MCX-option expiry by hand
  (simulation only), row 20, feed down at the expiry moment, the broker's real history and real fresh quote.

#### UI
- Method: two private copies (run.sh's, and one with the live rules on: holding time 60 s, wait 1.5 s, gap 1 s,
  slippage), the second restarted with the clock at Monday 9:16, 12:01 and Tuesday 8 Dec through the afternoon.
  About 540 screenshots at 1440 / 412 / 360 / 820, dark and light, all measured by script, 81 read by eye. No
  script error, nothing wider than the screen, no "undefined" / "NaN".
- N2 used for real at 412 and 1440: "Placing…" during the wait, back to BUY / SELL after a fill, a refusal, a
  double tap; "One order at a time …" from a second device (one phone cannot meet it: the wait is longer than the
  gap); both thin-liquidity alerts and "price a few seconds old"; the holding-time refusal on Exit, market sell,
  flip, "Exit all"; a stop and target placed inside the 60 s rest and fill when the minute ends; the user's Order
  Book and Excel show the fill price only, the owner's panel the full note; the seven order-guard boxes; the
  announcement pop-up (planted in the private database) green beside red, both themes; the ticket's closing times
  on both sides of 7 Dec.
- **FAULT, FIXED, live: six cards of the owner's Settings showed under EVERY tab of his page** (logins, notice,
  maintenance, safety check, backups and activity, two-step login), and "Save settings" stood outside its card:
  one closing tag too many in the new Order guard section. On the live owner's page since 2 Dec 16:50. Check:
  site_check `ui_block_3dec`.
- **FAULT, FIXED, live: after Save the Settings boxes went on showing what was typed**, not what the server kept
  (99 typed for the wait, 10 kept). Now the boxes show the stored figures. Same check.
- **FAULT, FIXED, live: during the 1.5 s wait another contract's ticket had a dead button and was closed under
  the user** when the first order filled. Now it reads "Placing…", stays open and comes back as its own side.
- **FAULT, FIXED, live: a ticket showed the previous contract's margin and commission until its own arrived**
  (for good when the request failed). Now "—". As old as the ticket.
- **FAULT, FIXED, live: "Add" on a SHORT position opened the ticket on BUY** (which closes the short). Now SELL.
- **FAULT, FIXED, live: light theme, the red warning bar was unreadable** ("Margin shortfall", "Price feed down":
  1.36 and 1.04 to 1). Now 5.96 / 7.19; dark unchanged. User app and owner's page measured; the master's page got
  the same rule unseen. The existing light-theme check covers it.
- Close study (rotation): every button on the user Watchlist, Positions, Ledger, Order Book cards, Stop-loss /
  Target sheet and install banner pressed at 360; owner's Users, user panel, Weekly Settlement and Settings at 1440.
- Not tested: the 3:20 square-off of an expiring index contract on a screen; trading-access switches by clicks;
  the chart; the iPhone install hint; the master's own page.

#### Risk (50x cap; 1,000,000 coins, 80% used; 2 Dec in brackets)
- Method: the harness is kept as a tool, `tools/selftest/risk_moves.py` (the real engine and the real order door,
  a throw-away database, planted prices: 880 judged points, 0 failed, 70 s), and a pass in a real browser at 412.
- R1, 102 hard moves, seven markets: warning, then shortfall, then square-off; only the lots needed; a bought
  option never touched; the charge once per system order; 0 mismatches. Net Balance after a 10% gap, future: NSE
  +451,756 (+458,524), BSE +359,116 (+357,510), MCX +358,538 (+358,538), Currency −1,676,652 (−1,675,653), Crypto
  −3,032,825 (−3,033,422), Forex −3,000,058 (−2,998,366), Global −2,962,095 (−2,998,841). Unchanged: about 1.7
  times the coins below zero in Currency, about 3 times in Crypto / Forex / Global; a 10% slide ends above zero
  everywhere. 5% gap: Currency −344,468, Crypto −1,034,620, Forex −1,001,453, Global −982,524. Sold option, 10%
  gap: NSE +515,111, BSE +575,379, MCX +614,095 (first time), Currency −1,085,048, Crypto +452,812.
- R2: opening 5 / 10% lower in four Indian markets; calendar spreads in the opening seconds (owed): not judged
  while one leg has no price, every lot kept; feed down in a gap: nothing closed at the old price; weekly cut-off
  in Crypto, Forex, MCX: warned, reminder 9:16, nothing before noon, at 12:00:30 only the lots needed; thin crude
  book; Master's Square off with buyers for 5 of 8. **Through the screens at 412 (owed):** the "Margin low" bar,
  the shortfall bar, the "Position liquidated" pop-up (lots, charge, Available now), the charge once in the ledger.
- **FAULT, fix WAITING (branch item 3): the sheet's Exit asks for the lots held at the press; when lots are taken
  inside its 1.5 s wait it asks for too many.** Short of margin: refused whole with "Insufficient coins" (USDINR
  306 of 315 lots still open). With coins to spare: long 6 crude, a stop for 2 fills inside the wait: 2 lots SHORT
  nobody asked for (against the owner's sentence of 26 Nov). Held fix: an order that only closed when sent closes
  at most what is left. Changes what happens to a user's own order. Possible on live since 2 Dec 16:50. Check on
  the branch: weekly_sim "Exit for the whole position while part of it is closed inside the Exit's wait …".
- The order guard in a hard move (information for the owner): (a) holding time: the stop is held back for the
  minute, the automatic square-off is not and closes only the lots needed; a fall of 10% lasting the whole minute
  with a stop at −2% ends worse than without the rule by 320,000 to 473,000 coins per 1,000,000 account; (b) wait
  and one order a second, three losers in a 6% slide over 12 s: exits fill at 3.5 / 5.0 / 6.5 s instead of 2.0:
  81,000 (NSE) to 617,000 (Crypto) worse; (c) no fresh quote: the margin pass values the contract at its OLD
  price (no warning, no square-off; hidden loss at 10%: NSE −546,761, Currency −2,665,688), and a square-off for
  another reason SELLS it at the old price (+182,246 a NIFTY lot better than a real close); (d) thin future: add
  refused, exit taken, the automatic square-off at the bid with no slippage, the Master's Square off WITH it;
  (e) 7 Dec rules: an expired index contract waiting for its average keeps price and margin, causes no margin
  call elsewhere, and its settlement frees the margin.
- R3, largest position for 1,000,000 coins: NIFTY 7.3x, BSE 8.0x, crude 8.1x, gold 7.7x, silver 5.5x, Currency
  33.1x, Crypto / Forex / Global about 50x (unchanged). Ten accounts on one side: nothing for anyone else.
- Rows 22, 45, 62, 78, 80, 86, 87; 51 and 66 in part. Not tested: feeds "silent" and "just back" for the
  square-off; hard moves on the screens for Crypto / Forex / Global and at 360; a master's users.

#### User experience
- A brand-new user on a 412 phone, timed, on both copies: every step under 3 s (first BUY 1.6 s, of it 1.5 the
  deliberate wait), no dead end. With the live rules: his first quick Exit is refused with both clock times; the
  Exit button shows no countdown; a stop or target placed meanwhile shows "Resting" with no word that it waits.
- **FAULT, FIXED, live: a long refusal was gone after 4 s whatever its length** (the holding-time notice is 30
  words, the thin-liquidity alert 45). Now about 8 and 12 s; short ones 4 s as before. No wording touched.
- Refusals read on the phone, all plain, nothing reworded: lots, freeze quantity, not enough coins, one order at
  a time, price a few seconds old, thin liquidity (both), too many orders, feed down, market shut, segment not
  activated, holding time. Not reached: expired contract (the simulated list reuses the name).
- U3: weekly settlement (−7,558.13 = the owner's tab), shortfall, liquidation at 12:01 (683 of 1,300 lots), and
  **the Monday 9:15 reminder (owed since 26 Nov, reached)**: all once, closable, same figures as the screens,
  none to another user. The holding-time notice: once to every active user (also one never logged in, a master's
  user); NOT to a user frozen at that moment or created later; its heading is red, not the new green.
- Confusion list: new 34 to 43.

#### Compliance (housekeeping, not a legal opinion)
- C1: owner's addresses refuse visitor, user and master (the new ones too); the second step cannot be skipped;
  the live rule "no owner or master without two-step login" checked in-process. Passwords: slow one-way hashes;
  none of five passwords, no hash or secret in the server output, the backup, nine owner's answers or any file of
  the data folder; the two-step secret readable in the database (known). **New tonight: the hidden-account hole
  above (Security) was also an access matter: an account no list showed.**
- C2: each of the seven order-guard settings leaves "name: from → to"; coins, access switches, users created /
  frozen / deleted, Square off, the test-only address, notices, masters, the test cut-off all leave lines. No
  line: looking only, a refused action (known). New, small: "Created user … with 123,457 coins" for 123,456.78;
  the watch's five thresholds have no screen and so no record.
- C3: held: login name, display name, password hash, two-step secret, trading records, the address a Master action
  came from; no e-mail or phone. Nothing of user A in 13 answers, the Excel or the socket of user B. The
  encrypted copy shows no name or hash and opens only with its password. The trading watch lists owner's and
  masters' users, leaves out owner, masters and test accounts, and DOES list an account deleted in its window
  ("name~deleted4"); it names no provider.
- C4: charges in ledger and Excel = the settings. Before an order a user is told nothing of the slippage
  (decided), of the 1.5 s wait or of one order a second; the 60 s rule by one pop-up (not to accounts created
  later) and at the refusal. The estimate before an order is on the last price (NIFTY one lot: 499.57 shown,
  499.66 charged). No provider name in pages, manifest, six Excel files, 21 answers or the new refusals. Nothing
  promises profit. No plain sentence that trading is in coins (known).
- C5: whether the business is within the law is for the owner's lawyer and accountant.

#### Release
- Independent reviewer (fresh agent; saw only the diff against live, the rules, D's conditions and the list of
  claims; compiled the changed files, ran a syntax check on every page script and a tag-balance parse of the
  three pages, which also confirmed the stray closing tag on the live owner's page): **APPROVED, no blocker.**
  Remarks: the chart-memory limit could fail one chart request when two arrive at the same instant (made safe
  before the push, in the same release); an evicted chart is re-asked instead of served stale after a broker
  failure (only above 40 charts in use); the Exit's "already been closed" answer still cancels that contract's
  waiting orders first, as the code did before the error; "Add" on a short now opens on SELL (the owner should
  know the default changed: in the report); the new daily check would fail every day if the owner ever deleted
  one of the two test accounts (they are on no list). He could not run the checks or see the live database: an
  old account with trades dated before its first ledger line would now show 0 for those old periods.
- Held by the officers before the review, on `security-fix/2026-12-03` (each changes what happens to a user's own
  order or position, or is a new rule): intraday after the square-off time, the thin-futures rule at the fill,
  the Exit capped to what is left, Currency left unchanged, the complete half hour. On that branch: weekly
  simulation 6918 / 0, timing 12 / 0, guard 51 / 0, safety check 304 / 0 (run isolated on a loaded machine: fewer
  checks ran, none failed), no server error; the browser and Masters checks were NOT run on it.
- Check counts tonight: attack checks 2 (daily check: hidden accounts; guard_check: hang-up), normal-working 6
  (limit 5: site_check 3, guard_check 1, weekly_sim 2; one over, because every fault fixed keeps a check).
- Not tested: the restore drill and 300 users (Sunday); the hosting's Python 3.12; the real off-server send; the
  real broker's history and fresh quote; whether a hidden account exists on the live site (the 10:05 am check
  tells); the master's page in the light theme by eye; partial fills inside the holding time; rows 20 and 54.
- Final gates: on the merged work: safety check 338 / 0, browser check 331 / 0, Masters check 92 / 0, timing
  9 / 0, guard 50 / 0, no server error, weekly simulation 6912 / 0. Then, after the reviewer's one-line remark was
  taken in, twice in a row on exactly the code pushed: safety check 304 / 0, browser 331 / 0, Masters 92 / 0,
  timing 9 / 0, guard 50 / 0, no server error, both times, and weekly simulation 6912 / 0. (304, not 338: those two
  runs fell into the Global contracts' real daily break, so the 36 Global attack lines were replaced by "market is
  closed: order refused"; Global was attacked in the first run and by the officers.) The log and the report were
  read for provider names and secrets by the coordinator; the reviewer read the report and scanned the log.

### 2026-12-02 (officers' nightly audit, night of 1 → 2 Dec; the first since 26 Nov) — no loophole; five display faults fixed and live; two stop-loss faults wait on `security-fix/2026-12-02`
Self-test at the start (main 45abba3): safety check 329 / 0, browser check 325 / 0, Masters check 92 / 0, weekly
simulation 6892 / 0, no server error. No nightly audit ran from 27 Nov to 1 Dec (no entry, no commit). Everything
after f33d7a4 counted as "recent": the stop that follows the position down, Square off cancelling waiting orders
only after the close, the look-only owner panel, the empty Stop-loss sheet, the owner's page without idle log-out,
the daily check's clean-up, the commission on expiry settlement, the price strips, the new brand. Five officers'
agents worked side by side, each in its own worktree and isolated copy; the coordinator ran the load tests on a
quiet machine before they started, merged, wrote one daily check, ran the gates and had the result reviewed. The
log's "Waiting for the owner" was corrected (the three items of `security-fix/2026-11-26` are live since 26 Nov
08:27; the Stop-loss sheet and the master's limit are answered).

#### Technology
- T1: fresh copy answers after 2.2 s, 0 tracebacks, /healthz 200, all nine jobs beating, today's backup passes its
  check. Alarm of the night DISK LOW (in-process, the real watchdog loop, clock moved, disk figure forced): 9% free
  → ONE message in plain words, Site health shows the same figure, /healthz stays 200, the next message exactly 6
  h later, under 200 MB told at once, an unreadable disk figure → no message and the loop goes on. There is no
  "disk has room again" message (Waiting list). Forced restart in mid-trading (8 accounts, 7 contracts in all
  seven markets, a test cut-off with 56 carried positions before, owner's coin gifts running; `kill -9` after
  1,174 answered orders): answering 1.1 s after the restart; all 1,174 answered orders in the books as answered,
  46 in flight booked whole, none doubled, positions = sums of trades, every ledger ends at the coins, integrity
  and foreign keys clean.
- T2 (coordinator, quiet machine, fresh copy): 100 users 60 s: LOAD RESULT OK, 618 orders filled, none refused,
  no server error, safety check after the load 329 / 0; screens 68 ms, orders 93 ms median, 52 a second (26 Nov:
  73 / 152 on another slow machine). Not more than double.
- T3 (owed from Sunday 29 Nov): **RESTORE 59 passed, 0 failed** from the encrypted copy alone. 300 users for 90 s
  (coordinator, quiet machine): **LOAD RESULT OK**, no server error, no failed screen or dropped socket, 1,077
  orders filled, safety check after it 329 / 0; medians 2.8 s (screens) and 4.1 s (orders) on this 2-processor
  machine, 60 requests a second: it holds, slowly; no earlier figure in the log to compare.
- T4: nothing since 26 Nov changes the database, the packages or the environment settings; new are the address
  /favicon.ico and files under static/brand and pwa. **Proven on a database made by the code of be2ebd9** (6 users,
  34 orders in 5 markets, a test cut-off with 25 carried positions, a frozen user, two accounts deleted the old
  way): tonight's code starts on it in 1.5 s, 0 tracebacks, every old row identical, old logins work, ten Master
  screens and both Excel files answer, safety check on it 328 / 0. Noted for the first time: requirements.txt
  gives lowest versions only, so every deploy installs the newest of each package (tonight's newest all passed, on
  Python 3.13; the hosting image is 3.12): Waiting list.
- T5: backup after the heavy run: all 12 tables, same row counts, every account, integrity clean, passwords only as
  hashes; pruning keeps exactly the 14 newest, today's among them; a half-written backup is set aside with ONE
  message and redone (`.bad` files are never pruned); the encrypted copy opens with its password byte for byte and
  with nothing else (wrong, empty, a space added, one bit changed). Growth: orders largest, about 0.7 KB per fill
  all told; nothing prunes (known).
- kite_reactor_check: KITE-REACTOR OK. pip-audit: the same three reports in the one library the price-feed client
  pins, nothing new. Secrets: 450 commits of every branch scanned: none (fake local values and placeholders only).

#### Security
- **No loophole found. Nothing lets a user reach or damage another account, nothing lets a visitor change data.**
- Fresh ideas, tried for real: (1) the stop that follows the position (`_trim_exits`) in all seven markets: 4 lots
  with a target (4), a stop (4), an oversized target (6, with margin for 2) and an opposite buy (2); a 1-lot sale
  cut only the two same-side exits without margin (4 → 3), the margin-bearing and opposite orders untouched;
  rebuild to 8 and flip with SELL 9: never a position without margin; ledger an unbroken chain, trades = balance
  change to the paisa in every market. (2) The empty Stop-loss sheet against the server: missing / null / 0 /
  negative / text / list / 1e-9 / wrong-side / huge triggers all refused in plain words, position intact. (3) The
  Master's square-off racing the user's stop, target, a far buy and five market orders (6 rounds each in Crypto,
  MCX, Forex): never a position without margin, no order left after the close. (4) A master's withdrawal from a
  user holding a losing 300-lot BTC position: capped at the free balance (153,845 of 200,000); twelve withdrawals
  of 60% at once: one goes through, stock + coins with users = given. (5) A second owner login against a master:
  nothing. (6) Path tricks on /favicon.ico and the brand files: all 404. (7) Forged logins (no signature, wrong
  key, the old built-in key) to escape the idle rule: 401.
- Sweep rows by hand: 8 (NSE feed down: all refused, after the reconnect filled at the new book 24,336.75, never
  the old 24,338.2), 29 (520 far limits → 500 kept), 33 / 65 (30 crypto orders around a cut-off: books exact), 37,
  46, 49, 52, 59, 60, 63, 64; 55 and 56 were tried but are NOT conclusive (the slow-body test gave one sample of
  29.5 s among seven of 23 ms and could not be repeated on the loaded machine; the visitor price-socket script
  hung): the daily check's own attacks on both passed in every run tonight; by hand on a quiet machine next night.
- Outside attacker: 118 addresses, 263 calls: every owner's address refuses a visitor (401), a user and a master
  (403); every master's address refuses a visitor, a user and the owner; only the public pages, /healthz, the
  public price data and the underlyings list answer a visitor. Login: throttled after 5 tries, the same words for
  unknown, known and deleted names, logged-out and password-changed logins dead, the second step cannot be skipped
  (8 wrong codes → locked). Headers: no framing, nosniff, cookie HttpOnly + Secure + SameSite.
- All seven markets traded and attacked by hand; the daily check's proven attacks 329 / 0 at the start.
- **Past rule without a check on the real site, check added (coordinator):** the owner's rule of 26 Nov (a stop
  follows the position down) had checks in the simulation only. New in the daily check, every market:
  `_follow_down`. Proven to bite: with the rule switched off it fails in all seven markets (330 / 7).
- Seen, not a hole: the master's coins box takes `true` or "1e5" as an amount (Waiting list).

#### Accounts
- Method: one database through four server starts (prices paused for every comparison): seven accounts (owner's
  u1, u2, one without trades, one frozen after trading, one deleted after trading; a master at 40% with two users),
  35 fills in all seven markets, coins in and out; the clock at the BANKNIFTY expiry afternoon (seven positions
  settle); a test cut-off (13 carried) and six more trades; the clock past every other expiry (NIFTY, SENSEX,
  crude future and options, USDINR, BTC options settle). Own sums from the raw tables. **1,220 comparisons, 0
  real differences**, 0 tracebacks.
- Commission by hand, settings 0.031 / 0.19 / 9 / 0.058 / 0.0066 / 41 / 0.07, MCX futures 0.014: every trade equal
  to the paisa. **Expiry commission (new):** BANKNIFTY future 52,312.87 × 35 × 0.031% + 9 = 576.59; 51800 call in
  the money 512.87 × 70 × 0.19% + 9 = 77.21; worthless call and put 9.00 each; crude future 5,825 × 100 × 0.014% +
  9 = 90.55; worthless BTC call 0 and no line. Each once in the trade, once in the ledger, inside the week's
  Commission, Net P&L (Settlement), every Excel file and the master's weekly record; never the auto square-off
  charge (which was not exercised tonight: no square-off happened in this run).
- One story: Master row, Weekly (running and final), All Time = finished week + running week (with expiries on both
  sides of the cut-off), user Excel (all time, this week, the three single statements), all-users Excel, Master
  summary Excel (no master's user; "deleted" / "frozen" right), every ledger without a gap. Owed from 26 Nov and
  done: Shadow Book totals by own arithmetic; dashboard Daily / Weekly / Monthly / All Time on the real clock (u1
  −956.07 = −7.90 + 1,805.32 − 2,753.49; all accounts were created that day, so no midnight was crossed).
- Master's book: 2,980,000 + 2,020,000 = 5,000,000; finished week: −1,660.35 + 2,482.15 = 821.80 = 328.72 + 493.08.
- **Check added (daily check, books, read only):** the commission of every expiry settlement of the last 10 days is
  in the ledger once.
- Not tested: the auto square-off charge; Daily / Monthly across a real midnight; segment switched off.

#### Price
- P1, all seven markets (hours enforced): market BUY at the offer, SELL at the bid of that moment, a BUY limit above
  the market at the offer, one under the bid rests: 35 of 35. Saturday: six markets refuse in plain words with
  the opening time, Crypto fills. Monday 9:15:00: "the market has just opened, try again in a second". The trimmed
  stop (BTC, 3 → 2 lots) sold 2 at 73,152.75 after a 2% drop (trigger 74,051): the live book, account flat.
- P2 weekend restart: no position at zero, one closing price on user screen, Live Positions, Shadow Book and Excel,
  no "feed down", P&L identical 45 s later. P3: carried at exactly the closing price, average kept, new week at 0.
- P4: BANKNIFTY at the index 52,312.87 (own book 52,325), NIFTY 24,293.07 (24,320.35), SENSEX 79,794.96 (79,884.55);
  options index − strike or 0; crude long at bid 5,818, short at ask 5,820; crude call 121 = middle 5,821 − 5,700;
  the expired contract refused and gone from search, lists and chain dates. USDINR again at its own closing price
  because the spot-rate connection was not up yet (the item waiting since 26 Nov).
- P5: BTC factor = 0.001 × the crypto dollar rate; EURUSD and US500 the forex dollar rate; same on three screens.
- P6 CONTRACT LIST NOT LOADED (restart with the crypto and forex sources unreachable): positions keep price and
  rupee factor, order and Exit refused, Indian markets trade, both Excel files build; lists back 35 s after one
  Reconnect and orders fill at the live bid. The simulated NSE / MCX list cannot be unloaded.
- Rows 7, 26, 32 (expiry only), 34, 38, 53, 69. Not attacked: 9 at the minute itself, 42, 54.

#### UI
- N2, used for real (browser at 412 / 1440 and by API): the new brand (both logo images on their own background on
  the user app, both login pages, the owner's and the master's page; favicon, five icons, home-screen name; all 17
  Excel sheets titled "limeFX — …" with navy headers); both price strips move steadily, stop under the mouse and
  follow a drag; the Stop-loss sheet starts empty, sends nothing without a price and says what to enter; "Reduced
  to 1 lot — you closed part of the position" on both resting orders; the look-only owner panel; idle log-out
  (owner stays, master out after 30 minutes); expiry commission lines on the Ledger at 412 and 360.
- About 800 screenshots at 1440 / 412 / 360 / 820, dark and light, all measured by script (width, "undefined / NaN",
  cut text, contrast, tap size), about 150 read by eye. No script error, nothing wider than the phone.
- **FAULT, FIXED, live: the owner's panel for a master's user showed Realised 0 and Commission 0** on Daily / Weekly
  / Monthly whatever he had traded (he had paid 365 that week), and All Time left out his finished weeks (the
  panel found no row for him: he is not in the owner's own list). It now reads his row and period figures from his
  master's book. Display only. Check: Masters click-through. On the owner's page only, since 25 Nov.
- **FAULT, FIXED, live: light theme, text too pale to read:** the at-the-money strike (amber on near-white, 1.5 to
  1), the market-depth prices (2.2 / 2.35 to 1), the "Not activated" heading and box. Darker shades of the same
  hue, at least 3 to 1; dark theme unchanged. Check: site_check.
- **FAULT, FIXED, live: "$ USD" on the crypto order sheet and list broke over two lines.** Check: site_check.
- Left to the owner (brand colours): lime on pale lime / white for selected buttons and links in the light theme.

#### Risk (50x cap; 1,000,000 coins, 80% used; 26 Nov in brackets)
- In-process (the real engine, a throw-away database, planted prices). 102 hard moves, seven markets: 42 futures
  (3 / 5 / 10%, gap and 20-step slide), 30 sold options, 30 bought options: warning, then shortfall, then
  square-off, only the lots needed, nobody short after the pass, a bought option never touched, the charge once
  per system order (0 mismatches). Net Balance after a 10% gap, future: NSE +458,524 (+413,056), BSE +357,510
  (+488,618), MCX +358,538 (+336,496; sizes differ), Currency −1,675,653 (−1,675,653), Crypto −3,033,422
  (−3,033,422), Forex −2,998,366 (−3,001,229), Global −2,998,841 (−2,980,812). Unchanged: about 1.7 times the
  coins below zero in Currency, about 3 times in Crypto / Forex / Global on a gap; a slide of the same 10% ends
  above zero everywhere.
- Worst loser first with THREE losers (owed), four mixes: worst first, only the lots needed, then the next worst.
- The new code, 14 runs: after the user's own part-sale stop and target are cut to the lots left; thin book (stop 7
  + target 7, buyers for 2): never short in five markets.
- **FAULT, fix WAITING (branch item 1): a flip left the old position's stop and target resting** (long 10, 15 sold:
  short 5, then 15, then 25; seven markets, mirrored for a short). No coins gained (margin at each fill). Possible
  on live for as long as stops have existed. Check on the branch: weekly_sim "flip (…)" (6).
- **FAULT, fix WAITING (branch item 2): a margin call cancelled the user's stop and target before closing anything**
  (12 crude lots, an 8.5% gap, buyers for 3 a pass: 5 lots left open with neither order; USDINR 137 of 333).
  Needs a gap deep enough for a margin call AND a thin book. Check on the branch: weekly_sim "margin call (…)" (13).
- R2: opening gap (NSE, MCX, Currency: closing price until the first price, order refused in that second); weekly
  cut-off (Crypto, Forex: warning, 9:16 reminder, nothing before noon, at 12:00:30 only the lots needed); expiry
  (ordinary commission 1,425.60 = 0.02% of 7,128,000, margin freed first: it cannot leave the account short of
  margin); intraday square-off on a thin book: 4 of 10, retried each minute until flat, no charge, but stop and
  target are cancelled at the first pass and the message says "squared off" with 6 lots open (Waiting list).
- R3, largest position for 1,000,000 coins: NSE 7.2x, BSE 8.0x, crude 8.1x, gold 7.8x, silver 5.5x, Currency 33x,
  Crypto / Forex / Global about 50x. Ten accounts on one side of a thin book: all covered after six passes, a
  bystander's position and stop untouched. Rows 61, 66, 67, 68, 78, 79, 85; row 86 by the simulation only.
- Checks (live): weekly_sim "no long: …" (3), "three losers: …" (3).

#### User experience
- A brand-new user on a 412 phone from the visitor page to logging in again: every step under 2 s (slowest 1.6),
  no dead end. Refusals read: lots, fraction, text, freeze quantity, limit missing, stop on the wrong side,
  unknown contract, not activated, 500 pending orders, feed down in four markets, frozen (in the app and at
  login), market shut in four Indian markets, expired contract: all plain, nothing reworded. Not reached: the
  illiquid refusal, "not enough coins" itself (the lots limit answers first), the Monday 9:15 reminder.
- **FAULT, FIXED, live: the Master's notice to every user came up only 20 s after the app was opened** (the first
  look ran before the app knew who was logged in), so a short visit never showed it. It looks again every 1.5 s
  until the login is known. Check: site_check. As old as the notice.
- Confusion list: 15 and 26 answered, 27 in part; new 31 to 33.

#### Compliance (housekeeping, not a legal opinion)
- C1: 118 addresses, 291 calls by those who may not: all 401 / 403; the second step cannot be skipped by the owner, a
  second owner login or a master; cookie HttpOnly, SameSite, Secure on https. Idle log-out as decided on 26 Nov
  (real browser, clock moved): the owner's page open after 31 minutes and five hours; a master's out after 31 idle
  minutes, on the server too, his other login untouched; Log out and a password change end logins. **Check added**
  (the decision had none): Masters click-through. To know: the master's 30-minute rule lives in his page only.
  Passwords: slow one-way hashes; none of 15 passwords, no hash, no secret in 576 answers, the server output, the
  errors file, the activity record or the backup; the two-step secret readable in the database (known).
- C2: 19 actions of the owner and of a master each leave a line (what, from → to, no password). No line: logins
  and log-outs of owner and master, a wrong password at the Master login, backup and Excel downloads, own password
  changes, a refused action (known list, extended).
- C3 / C4: nothing of another account on a user's eleven screens or his Excel; a deleted account cannot log in (its
  row keeps name and hash: known). Charge shown before the order = charged = ledger line in all seven markets;
  the expiry commission is stated nowhere before it happens (Waiting list); no plain sentence that trading is in
  coins (known); nothing promises profit; no provider name in any page, manifest, file name, Excel or the report.
  Whether the business is within the law is for the owner's lawyer and accountant.

#### Release
- Independent reviewer (fresh agent; saw only the diff against live, the rules, D and the list of claims; read the
  server code the new page code calls): **APPROVED, no blocker.** Remarks for later: the notice's retry starts a new
  chain of timers at every 20 s poll on the login screen (harmless); the owner's panel of a master's user makes
  two more calls per refresh (cache them, and compare the open panel after the wait); a crash inside the new
  daily check would show as "the check itself ran to the end" (existing pattern); the expiry check matches the
  contract name by text.
- Held by the officers before the review: the two Risk fixes (they change what happens to a user's own order).
- The UI officer's first version of the panel fix put "NaN" on the owner's Users tab; eight browser checks caught
  it before it left his folder; corrected in the same commit.
- Not tested: rows 55 / 56 and the visitor price socket by hand (loaded machine); the Monday 9:15 reminder on a
  screen; the auto square-off charge by hand; hard moves through the screens; a machine crash (as opposed to a
  killed process); the real off-server send; the hosting's Python 3.12; MCX-option gaps; a missing NSE / MCX list.
- Final gates, twice in a row on the code pushed (the second run on exactly the pushed tree but for this line):
  safety check 337 / 0, browser check 328 / 0, Masters check 92 / 0, no server error, weekly simulation 6898 / 0,
  both times; Masters click-through on a fresh copy 33 / 0. The log and the report were read for provider names
  and secrets by the coordinator only (the reviewer saw the code diff, not these two texts).

### 2026-11-26 (officers' nightly audit, night of 25 → 26 Nov) — one coins-from-nothing loophole in the new Masters feature (two coin movements at the same instant) closed and live with seven faults; three changes wait on `security-fix/2026-11-26`
Self-test at the start (main 98ace60): safety check 325 / 0, browser check 318 / 0, weekly simulation 6842 / 0, no
server error; the Masters check inside the full run FAILED at its first line ("Not logged in"): a fault of the
self-test itself since 25 Nov, see Technology. On tonight's code: see Release. Five officers' agents worked side by
side, each in its own worktree and isolated private copy; the coordinator merged, ran the gates and had the result
reviewed. Everything since be2ebd9 counted as "recent": the held items 2 to 6 put live on 25 Nov, the Masters
feature, "records always remain", the MCX futures commission. The log's "Waiting for the owner" was corrected
(items 2 to 6 of `security-fix/2026-11-25` are live, item 1 was refused).

#### Technology
- **LOOPHOLE (coins from nothing, a master) and FAULT (a fill left off the balance, the owner's path too), FIXED,
  live: movements of coins did not wait their turn.** Every call that moves coins (owner's Add / Remove coins, the
  owner giving or taking a master's stock, a master's deposit or withdrawal, a new user's first coins, a delete that
  returns coins) read the coins, worked out the new figure and wrote it back with nothing held, while orders fill
  under the order lock. Found independently by Technology and Security. *Before:* a master with a stock of 100,000
  gave 100,000 to each of two users at the same instant: both accepted, and taking them back left him 200,000;
  twelve deposits of 90,000 at once from 1,000,000 all went through (630,000 coins from nothing); the OWNER gave
  one coin 300 times while that user's orders filled: 20 ledger lines no longer followed from the line before (a
  fill's result or a gift never reached the balance; 49 of 300 for a master's gifts). The second is as old as the
  Add coins button. *Fix (`app/main.py`: admin_coins, masters_stock, master_create_user, master_coins,
  admin_delete_user, master_delete_user):* each waits for its turn exactly as an order does (order lock, database
  handed back while waiting, everything re-read inside; a new user's password is worked out before the turn is
  taken). Amounts, wording and ledger lines unchanged; nothing booked is touched. *After:* 40 rounds: one accepted,
  one refused, books 100,000 / 0 / 100,000; 300 + 300 gifts during 339 / 405 fills: 0 lines out of step; another
  user's order while a master moves coins without pause: median 30 ms against 28 ms alone. Security's own fix (a
  separate lock) did not cover a fill or the owner's Add coins (measured): Technology's version was kept, both
  officers' checks kept. *Checks:* masters_check "coins at once: …" (8), "deposits firing together …".
  *Real users:* no master existed on live on 25 Nov 17:45; for the owner's Add coins a real user may at some time
  have had one fill or one gift left off his coins if the button was pressed within the same few hundredths of a
  second as his fill: cannot be told from here (a read of the live ledgers would tell: Waiting list).
- **FAULT, FIXED, live (small): a deleted account with a name of 57 letters or more** was not freed (64 letters), or
  the next account of that name answered an error on delete for good (the mark "~deleted<number>" was cut off).
  The mark is kept whole. Checks: masters_check "delete: a name of 64 / 60 / 57 letters …" (4).
- **FAULT in the self-test, FIXED: the full run never ran the Masters check** (the browser check before it turns the
  Master's two-step login on; the Masters check then stopped at "Not logged in"). run.sh switches it off again in
  the throw-away database, and the browser check turns it off when it ends.
- Restore drill extended to the Masters (tool only) and run although it is not Sunday: a master with stock and a
  percentage, his user who trades, a user he deleted, his finished week, an owner's deleted user: **RESTORE 59
  passed, 0 failed** from the encrypted copy alone.
- T1: fresh copy 0 tracebacks, /healthz 200, nine jobs beating, today's backup passes. Alarm of the night JOB
  STOPPED (in-process, the real watchdog loop with the clock moved): margin check silent 181 s → ONE message in
  plain words, /healthz 503, one reminder after 30 minutes, ONE "running again"; a job that never beat and a
  silent backup: one message each; 100 s after a restart: none. Forced restart in mid-trading (8 accounts, 4 of
  them two masters' users, 7 contracts, a test cut-off with 48 carried positions before; `kill -9` after 1,562
  answered orders): answering after 3.4 s; 2,351 answered orders all in the books, none lost, none doubled,
  positions = sums of trades, ledger = coins for all 13 accounts, both masters' books add up, integrity clean.
- T2 (coordinator, quiet machine): 100 users 60 s on a fresh copy: LOAD RESULT OK, no server error, 607
  orders filled, none refused, safety check after the load 325 / 0; screens 73 ms, orders 152 ms median (95% under
  896 / 905 ms), 50 requests a second. More than double the 25 Nov figures (28 / 50), but YESTERDAY'S code (98ace60)
  measured on this machine the same hour gave 114 / 127 ms, 49 a second: the machine tonight, not the code. Compare
  next night only against the old code run beside it.
- T3: not a Sunday night; the restore drill was run all the same (above). The 300-user load test was NOT run.
- T4: no new package, no new environment variable; four new columns on users (is_sub, master_id, share_pct,
  deleted_at) and one index, added at start-up when missing. **Proven on a database made by the code of be2ebd9**
  (6 users, 30 orders in 5 contracts, a test cut-off with 30 carried positions, two accounts deleted the OLD way):
  tonight's code starts on it in 2.1 s, 0 tracebacks, every old row identical, old logins work, every old user is
  the owner's own, Masters list empty. Going back also starts clean, BUT the old code treats a master as an OWNER
  (a paused master logged in and read and changed the owner's users): **never roll back past 4b843fc once a master
  exists** (Waiting list). Account numbers: an account deleted the new way keeps its number; a REMOVED master's
  number (and an old-way deleted newest account's) can go to the next account, with nothing left under it.
- T5: backup after the heavy run: all 12 tables, same row counts, every account incl. masters, their users and
  deleted accounts; integrity and foreign keys clean (also after the kill); pruning keeps exactly the 14 newest;
  a damaged file is set aside with ONE message; the encrypted copy opens with its password and with nothing else.
  Growth: orders fastest (about 200 bytes a row), about 0.55 KB per filled order all told (1,000 fills a day ≈ 200
  MB a year). Deleted accounts now stay for good, so the file only grows (Waiting list; no limit is near).
- No new background job came with the Masters; no Masters call holds the order lock or a write through slow work.
- kite_reactor_check: KITE-REACTOR OK. pip-audit: the same three reports in the one library the price-feed client
  pins, nothing new. Secrets: 377 commits of every branch scanned: none (fake local values and placeholders only).

#### Security
- **No loophole lets anyone reach or damage ANOTHER account, and nothing lets a visitor change data.** The two holes
  found need a logged-in master (or the owner) and requests at the very same instant:
- **LOOPHOLE, FIXED, live: a master's stock spent twice** (see Technology: the same fault, found by both).
- **LOOPHOLE, FIXED, live: deleting a user at the instant his order fills left a SHUT account holding a position**
  (5 of 10 tries: both calls answered 200; a dead login with a live position, its coins already back with the
  master). The delete (a master's and the owner's) now takes its turn with fills: either the fill goes first
  (delete refused: open position) or the delete goes first (order refused). After: 0 of 10 (and 0 of 15). Check:
  masters_check "deleting a user as his order fills never shuts the account with a position still open".
- Masters, attacked and clean: all 117 addresses listed from the code; every /api/master address refuses a visitor
  (401), a user (403) and the owner (403); every /api/admin address and price-feed button refuses a master; /admin
  gives a visitor or user only the small login page; a master cannot trade; a withdrawal from a user with margin in
  use is capped at his free balance (193,951.72 of 200,000); wrong passwords: the same words for an unknown name, a
  master's name and a deleted account's name, throttled after 4 tries; cookie HttpOnly, SameSite, Secure on HTTPS;
  no framing. Coordinator: a master's name, his user's name and a deposit note
  holding markup, opened in a real browser on the owner's Masters section (table, master's tab, the user's panel
  and coin ledger) and on the master's own page (list, panel, ledger): shown as text, nothing ran, no script error.
- Access switches on a copy with PT_ACCESS_ALL=0 (rows 15, 27, 47, 48): a new order, an add, a flip and an exit
  bigger than the position in a switched-off segment are refused, the position stays intact.
- Sweep rows: 6 by Security (15, 27, 47, 48, 43, 44), 6 by Risk (18, 21, 31, 50, 57, 58), 6 by Price / Accounts (26,
  39 in part, 53, 54, 9, 7); rows 29, 49, 55, 56 only through the daily check's own attacks (not by hand: still
  owed). All seven markets traded by hand (buy and exit filled in NSE, BSE, MCX, Currency, Crypto, Forex, Global)
  and attacked by the daily check's proven attacks (325 / 0).
- No new attack check in the daily check tonight: the Masters rules cannot be exercised through its two test
  accounts (ordinary users); they went into masters_check (71 → 92). Seen by the UI officer and left for the next
  night: 140 limit orders in 6 seconds from one account were all accepted on the copy (a per-account pace is
  already on the Waiting list).

#### Accounts
- Three copies: 11 accounts in three books (two masters at 40% / 12.5%, five users of theirs, six of the owner: one
  without trades, one frozen, one deleted after trading, one deleted before trading), seven markets, deposits,
  withdrawals, a user squared off and deleted in the running week, a test cut-off, the percentage changed 40 → 55;
  a weekend with hours enforced; and, for the first time, the REAL Sunday 23:59:59 cut-off with masters on the
  copy's own clock (78 lines, 0 failed).
- **Masters hold, by the officer's own arithmetic:** stock + coins with users = coins given at four moments (e.g.
  4,126,543.22 + 5,123,456.78 = 9,250,000); book P&L + commission = book total = owner's share + master's share to
  the paisa (master 1: 4,510.79 + 7,030.43 = 11,541.22 = 4,616.49 + 6,924.73); a finished week unchanged after the
  percentage change, a delete and new trades; the owner's Users, Positions, Weekly, Performance and Leaderboard
  held none of the masters' users while the Shadow Book listed all; coins returned once per delete.
- Commission by hand on 60+ fills with settings 0.043 / 0.13 / 17 / 0.052 / 0.0077 / 37 / 0.08: all equal to the
  paisa. MCX futures with nothing set: 0.01% + the flat fee (crude 582,000 × 0.01% + 17 = 75.20); after 0.023 was
  set no earlier trade or ledger line of 11 accounts changed and the next fill used it; charge shown before the
  order = charge taken; auto square-off charge once per system order. MCX OPTIONS could not be traded on the copy
  (it lists none): simulation lines only.
- All Time = finished weeks + running week for all ten accounts, with deleted accounts in the book; every ledger
  runs on without a gap; weekend: one closing price on five screens and the Excel, P&L identical a minute later.
- **FAULT (display / Excel), FIXED, live: a deleted account was not treated the same everywhere.** Performance, the
  Leaderboard and both Excel files listed an account deleted before it ever traded (the Users list leaves it out)
  under its internal name; the summary Excel called deleted accounts "frozen"; the Excel weekly sheets gave them
  lines of zeros the Weekly tab leaves out. No total was wrong. Now one rule everywhere, "deleted", the plain name.
  Check: masters_check (6 lines; they fail on the code before). At most one day of such files on live.
- Not done by own arithmetic tonight: dashboard Daily / Monthly and the Shadow Book totals (existing browser checks
  only).

#### Price
- P4 expiry end to end on the running copy: NIFTY future settled at the index 24,313.98 (own book 24,336.90),
  SENSEX at 79,852.63, RELIANCE at the cash price, the 24200 call at 113.98 (= index − strike), the put at 0, crude
  at the exit side of its book; all within 33 s; an expired contract refused in plain words, gone from lists and
  search, a resting order on it cancelled. Row 26 (Currency after 12:30): refused, delisted, settled; found: with
  the spot-rate connection not up in those seconds USDINR was settled at its own closing price (Waiting list).
- P6 SILENT (crypto, forex): after 8 s every order is refused in plain words, positions keep the last price, a
  resting stop is not touched and fills at the real price when prices return. The simulated NSE / MCX feed cannot
  be silenced.
- P1 with the newly live behaviours: the rest of a stop fills only at the book of the moment it triggers again; a
  crypto option with no bid shows ONE value on seven screens / files and cannot be sold ("Nobody is buying this
  contract right now …"). P2 / P3 through the real cut-off: carried at exactly the weekend's closing price,
  original average kept, Monday's figures start from it. P5 / rows 53, 39: after a restart with the crypto and
  forex sources unreachable the positions keep their last price and their rupee factor, orders are refused.
- Row 54 and the waiting "price before book" item re-proved with figures (a stop for 6,000 BTC lots sold 5,500 at
  the book from before a 0.8% fall: about 328,600 coins better than the market). **Added, counting only:** both
  feeds count price messages that find the book in memory wholly on the wrong side; the daily check prints it as a
  note. No fill, price or figure changes.

#### UI
- N2, used for real in the browser at 412 and 1440: owner creates a master, the master's first login (own
  password, two-step set-up), his page, create user, deposit, withdraw, weekly record, square off, delete (refused
  while not flat), the deleted user greyed with his records; the owner sees a master's users only under the
  master's tab; "Commission" everywhere; the owner's own delete keeps the records; the MCX commission field; the
  reworded far-limit refusal. About 330 screenshots at 1440 / 412 / 360 / 820, 212 measured by script (0 script
  errors after the fix below), about 45 read by eye.
- **FAULT, FIXED, live: on the owner's panel for a master's user, Freeze and Reset password said NOTHING when the
  server refused them** (an uncaught script error; the owner would believe it had worked). They now show the
  server's sentence. Hiding those buttons altogether was held by the release reviewer (branch item 3).
- **FAULT, FIXED, live: in the user panel's coin ledger at 1440 a long note pushed "Balance after" off the edge**
  ("6,00,00" for 6,00,000). The note wraps, on the owner's page and the master's.
- **FAULT, FIXED, live: Pulse on a phone cut the Top gainer / Top loser price** ("52,3…"); it takes a second line.
- Checks: site_check `ui_block_26nov` (4), masters_screens_check 25 → 28.

#### Risk (50x cap; 1,000,000 coins, 80% used; 25 Nov in brackets)
- First job: of the five items put live on 25 Nov, items 2, 3 and 6 had no check. 27 written in weekly_sim (they
  fail when the fix is taken out).
- 144 hard moves in seven markets: charge once per system order, nobody left short after the pass, a bought option
  never squared off, only the lots needed, warning → shortfall → square-off in order. Net Balance after a 10% gap,
  future: NSE +413,056, BSE +488,618, MCX +336,496 (sizes differ from 25 Nov), Currency −1,675,653 (−1,676,652),
  Crypto −3,033,422 (−3,033,760), Forex −3,001,229 (−2,995,395), Global −2,980,812 (−2,997,462). Unchanged.
- Masters (new): three users of one master on 3,000,000 coins, all long BTC, a 10% step: users' result −12.1
  million; the owner's 40% share figure 4.84 million, of which 3.64 million has no coins behind it; the other way
  the master's side is −7.18 million. Nothing ties the users' exposure to the master's coins (Waiting list).
- **FAULT, FIXED, live: the Master's Square off answered "1 position closed" with 6 of 10 lots still open** (thin
  book). It now says how many lots are left; no order, price or coin differs. Check: weekly_sim (3).
- **FAULT, fix WAITING (branch item 1): stop-loss and target on one position, the stop fills in part → the target
  later sells too many (2 lots short), the rest of the stop 5 more (7 short).** Possible on live since 25 Nov
  08:48 only with both orders on a book too thin for the stop; the orders table would show it.
- **Fix WAITING (branch item 2): Square off cancels the user's stop before trying to close.**
- The 30 s hedged wait: nobody truly short escapes (judged at the second first price or at 30 s).

#### User experience
- A new user, a new master and a master's user on a 412 phone, first login to logging in again: every step under 2
  s, no dead end. Every refusal reached was plain (lots, coins, band, unknown contract, not activated, feed down,
  frozen; the master's: not enough stock, not his user, not flat). Not reached: market shut, illiquid, expired by
  the real path, too many orders. Pop-ups (weekly settlement, shortfall, liquidation): once, to the right user
  only, across three books. New confusion items 25 to 30 (the gravest: item 26, the Stop-loss sheet).

#### Compliance (housekeeping, not a legal opinion)
- C1: 61 owner and 13 master addresses, 461 calls: visitor 401, user 403, master 403 on the owner's, owner 403 on
  the master's; a master gets 404 for seven kinds of account that are not his; two-step cannot be skipped by the
  owner, a second owner login or a master; a paused master is out at once; ten passwords and three secrets
  readable nowhere (answers, log, activity record, backup); the two-step secret readable in the database (known
  item, now also a master's).
- **FAULT, FIXED, live: the page a master is sent held six unused style rules named after a price provider's
  product.** Removed; nothing on the screen changes. Check: masters_check.
- C2: every action of the owner on a master and of a master on his users leaves a line (who, when, from → to); only
  the owner reads the record. No line: a master's login / log-out, own password change (as for the owner's).
  Removing a master deletes his stock lines (Waiting list).
- C3 / C4: nothing of another book in any answer or socket; a shut account cannot log in, its name is free, its
  records open only to its master and the owner; charge shown = charged (incl. MCX); no provider name to a user or
  master. Whether the business is within the law is for the owner's lawyer and accountant.

#### Release
- Independent reviewer (fresh agent; saw only the diff against live, the rules, D and the list of claims):
  **approved except two points**: (3) the "deleted account" change had made the Master table's rows carry the
  plain name, and the daily check on the LIVE site looks accounts up by that name: a freed name given to a new
  account would have made it fail for no fault. Corrected (rows keep the stored name; only the Excel cell is
  plain) and re-tested. (5) hiding the buttons on the owner's panel with two new sentences is new look and
  wording: moved to the branch (item 3); the spoken refusals and the wrapped note stay.
- Reviewer's remarks for later: more calls now commit on the event loop under the order lock (as orders do);
  removing a master is still outside the lock; "Press Square off again in a moment" is advice beyond the bare
  correction (shown to the owner); an account deleted BEFORE tonight with a 57+ letter name keeps its cut mark.
- Held by the officers before the review: branch items 1 and 2.
- Gates: on the merged code before the review's two corrections: safety check 325 / 0, browser check 322 /
  0, Masters check 92 / 0, no server error, weekly simulation 6872 / 0. On exactly what was pushed, twice in a row:
  see the last line of this entry. Masters click-through on a fresh copy 28 / 0. The branch
  `security-fix/2026-11-26`: weekly simulation 6883 / 0; its safety and browser checks were not run.
- Not tested: the 300-user load test; MCX options over the API; a silent NSE / MCX feed; real exchange messages;
  whether any real account already met the stop-and-target fault or the coins-at-a-fill coincidence (needs live
  data); rows 29, 49, 55, 56 by hand; market-shut and too-many-orders refusals through the screens.
- Final gates, twice in a row on the code pushed (02:01 and 02:38 IST, Global open by the real clock): safety check
  325 / 0, browser check 322 / 0, Masters check 92 / 0, no server error, both times; weekly simulation 6872 / 0 both
  times. Only the log and the report (text) were written between the two runs, and this line after the second.
  The log and the report were read for provider names and secrets by the coordinator only (the reviewer saw the
  code diff, not these two texts).

### 2026-11-25 (officers' nightly audit, night of 24 → 25 Nov; the first since 21 Nov) — no free-coins loophole on main; eleven faults in the code released since 21 Nov fixed and live; six changes wait on `security-fix/2026-11-25`
Self-test at the start (main 034f88b): safety check 316 / 0, browser check 301 / 0, weekly simulation 6762 / 0, no
server error. On tonight's code: safety check 325 / 0, browser check 318 / 0, weekly simulation 6824 / 0, no server
error (see Release). Five officers' agents worked side by side, each in its own worktree and isolated private copy
(`tools/selftest/isolated.sh`, new); the coordinator merged, ran the gates, and had the result reviewed. No audit
ran on 22, 23 or 24 Nov, so everything since cfeac56 counted as "recent".

#### Technology
- **FAULT, FIXED, live: the Shadow Book's margin recorder (new 21 Nov) kept the database locked for writing while it
  asked the broker's margin calculator.** Whenever a look had just started a day's line for an account (its first
  position of the day, or the first look after midnight / a restart) the lock was held through one calculator call
  for everybody and one per account with a position: every order on the site waited. Found independently by three
  officers with stand-in calculators (6 accounts, 1.5 s a call: another account's order took 8.67 s; 6.5 s a call:
  refused after 30 s, "database is locked"; 13 accounts, 0.4 s: 5.05 s). Not visible on the private copy as
  shipped (no calculator there). *Fix (`margin_watch.sample`):* what is known is committed first, the calculator is
  asked with nothing held, the answers are written afterwards; same figures. After: 0.01 s. Real users may have had
  all orders stall for seconds at an account's first trade of the day since 21 Nov (no coins involved; cannot be
  told from here). Checks: weekly_sim "margin watch: …".
- **FAULT, FIXED, live: the recorder was the one background job the watchdog did not know** (no beat, no line in
  Site health). Now the ninth job, "Shadow Book peak-margin record" (allowed silence 15 min). Checks: weekly_sim
  "margin watch: the recorder is a job the watchdog knows …", "site health: every job started with the site is one
  the watchdog knows".
- **FAULT, FIXED, live: "Reconnect crypto" asked for again while the first rebuild was still loading the contract
  list (a second press, a second Master, or the automatic rebuild after six quick drops) left a second price
  connection that nothing stopped any more**, not even Disconnect (prices went on arriving on a "paused" feed; each
  later Reconnect left two again; in the 23 Nov situation it doubled the knocking at the exchange). Found by three
  officers. *Fix (`feed/delta.py _fresh`, `_stop_run`, `_runs`):* one rebuild at a time, and whatever is connecting
  is stopped before the new connection starts. Checks: site_check `tech_block` (2), weekly_sim "crypto reconnect: …",
  "reconnect: rebuilding the crypto connection three times at once …", daily check `_one_feed_loop`.
- **FAULT, FIXED, live (small): a hosting setting PT_DOMAIN_EXPIRY that is not a date broke the Site health card**
  (500, an error a minute). Now the built-in date is used. Checks: weekly_sim "domain: …" (7).
- The crypto Reconnect of 23 Nov used for real (simulated exchange killed and restarted): button always shown; waits
  5, 10, 20, 40, 80 s after quick drops, rebuilt itself at 156 s; every drop on record with its reason; ONE "DOWN"
  message per outage and ONE "back and steady"; with the exchange away Reconnect answers after 20.0 s "Not connected
  yet …", with it back after 4.0 s "Connected: crypto prices are arriving again."; a user's order meanwhile refused
  in plain words; no drop reason reaches a user.
- T1: fresh copy 0 tracebacks, /healthz 200, all jobs running, today's backup passes, off-server copy opens. Alarm of
  the night DOMAIN RENEWAL, forced in-process: 30, 14, 7, 3, 2, 1, 0 days: one message each, after 10 am IST, not
  twice a day, not again after a restart; nothing on other days (really 9 Nov 2027, 349 days). Forced restart in
  mid-trading (6 accounts, 6 markets, `kill -9` after 1,717 answered orders): answering after 1.1 s; 2,919 answered
  orders all in the books, none lost, none doubled, 2,438 filled orders with exactly one trade, positions = sums of
  trades, ledger = balance, integrity clean, nine jobs running.
- T2 (coordinator, quiet machine): 100 users 60 s: LOAD RESULT OK, no server error; screens 28 ms, orders 50 ms
  median (95% under 463 / 381 ms), 55 requests a second. More than double the 21 Nov figures (15 / 24), but the
  21 Nov code measured on this machine the same night gave 25 / 60 ms, 53 a second: the machine, not the code.
- T3 (the Sunday run was missed): the restore drill itself was broken (it took its option from the search, which
  listed no NIFTY call first; fixed in the tool: option chain). Then RESTORE 42 passed, 0 failed. The 300-user load
  test was NOT run (shared machine).
- T4: no new package; one new environment variable with a default (PT_FEED_STEADY_SECS); one new table
  (margin_peaks, created at start-up). Proven on a database made by the code of cfeac56 (6 accounts, 14 trades in
  five markets, a test cut-off with 9 carried positions): tonight's code starts in 1.1 s, only margin_peaks added,
  every old row identical, old logins work, the recorder rebuilt the earlier days; going back also starts clean.
- T5: backup holds all 12 tables and every account, integrity and foreign keys clean (also after the kill);
  pruning 20 → 14 with the newest kept; the encrypted copy opens with its password and with no other; passwords are
  hashes. Growth after 2,923 orders (1.6 MB): orders 508 KB (fastest, about 174 bytes a row), ledger 393, trades
  221, positions 139 (closed positions stay), shadow_fills 94; margin_peaks one line per account per day (under
  2 MB a year at 50 accounts, never pruned); crypto drops: memory only, last 30.
- kite_reactor_check: KITE-REACTOR OK. pip-audit: the same three reports in the one library the price-feed client
  pins, nothing new. Secrets: 364 commits of every branch scanned: none (placeholders and the fake local values only).

#### Security
- No loophole that gives coins, takes over an account or lets a visitor change anything was found on main.
- **FAULT, FIXED, live: a deleted account's Peak Margin was shown on the next account created** (margin_peaks is
  filed by account number and was not in `_forget_number`; found by three officers: pk1 bought 2 NIFTY lots, was
  deleted, pk2 got the number and stood on the Shadow Book with Peak Margin 438,102.90 and no order). *Fix:* the
  per-account lines go with the account and when a number is handed out; "everybody together" stays. Checks:
  weekly_sim "margin watch: a deleted account's peak margin goes with it …", site_check "Shadow Book: a new account
  does not start with the Peak Margin of a deleted account that had its number".
- **FAULT, FIXED, live: the first or last day of the calendar (0001-01-01, 9999-12-31) crashed six addresses**
  (report, Excel, trades, orders, ledger, weekly: "500", about 20,000 characters to the server's output each; one
  login could repeat it without end). Now refused like any badly written date. Check: daily check `_edge_dates`.
- Closing price until a session's first price (a8075ed), attacked in-process with clock and prices set by hand: no
  gain (orders on that contract refused, nothing squared off, Available the closing-price figure). Found there: the
  weekly figure of those seconds (branch item 1) and the closing price of a position opened in the last minute
  before a close (Waiting list). New daily check: `_session_open` widened in every market.
- Deep area: currency conversion in Crypto / Forex / Global exact to the paisa (round trips −55.06 / −714.04 /
  −469.82 = prices × factor; 14 Global contracts through their own currency; margin exactly 2.0% at 50x); export /
  report as another account: own data only; nothing injected through file names; weekly cut-off of a shut market
  valued at the closing price.
- Sweep rows run: 11 by Security (2, 4, 5, 6, 10, 11, 13, 14, 19 in-process, 24, 25), 13 by Risk, 14 by Accounts /
  Price (dates in the matrix). All seven markets attacked by hand (junk numbers, buying past the visible book, Exit
  six times at once, limit above the offer, round trips losing money, ledger = coins).
- No-login sweep: 88 addresses, five methods, as visitor and as user (870 calls): only the public pages, the small
  login page, login, logout, /healthz and the public home data answer a visitor; a user is refused on every Master
  address; wrong passwords 5 then locked, same words for known and unknown names; cookie HttpOnly, SameSite, Secure;
  logged-out and password-changed logins dead; two-step cannot be skipped; no framing; visitor's socket gets prices
  only. New text places since 21 Nov (resting line, "no options", drop reasons, Shadow Book columns): all escaped.

#### Accounts
- Nine accounts (two in all seven markets; one without trades, one frozen, one deleted after the cut-off, one with a
  segment switched off, two auto-squared-off, one brand new), one database through five server starts (ordinary
  day, a pretend Saturday with hours enforced, a pretend Monday 9:15:00 on old and new code). Truth rebuilt from
  the tables and compared with the Master row, dashboard formulas, Weekly Settlement, Performance, Shadow Book, the
  user's own screens and every Excel file: about 6,500 comparisons; the ones not equal were the two faults below
  or the script's own. Identities hold; commission by hand on 40 fills with settings 0.037 / 0.17 / 11 / 0.063 /
  0.0058 / 29 / 0.09: all agree; one charge per system order. Coins with fractions of a paisa (eight entries and a
  first allocation): whole paise, ledger line = balance step, once each. Deleted account: 24 totals dropped by
  exactly its figures. Master dashboard formulas were re-done in script, not read off the browser.
- **FAULT (display), FIXED, live: in the first moments of a session the position card, the running week and the
  Shadow Book did not stand on the closing price** although the server valued Available Balance at it (decision of
  21 Nov): the screen was told to re-price the card itself, and the running week and Shadow Book used the old book
  or a stray quote (NIFTY long, stray quote 11% lower: +59,985 on the rows, −450,015 on the running week; lasts
  until the contract's first price, on a thin contract hours). *Fix:* `engine.position_dict` "at_close" also while
  awaiting the first price; `weekly.running_price` for the running row only; `main.admin_shadow`. The cut-off
  itself is unchanged (branch item 1). Checks: weekly_sim "opening valuation: …" (19), daily books check widened.
- **FAULT (display), FIXED, live: the Shadow Book showed Peak Margin below Margin Now right after a trade** (the
  recorder looks every 20 s: 1,461,628 beside 801,099). The peak shown is never below the margin of the moment;
  nothing stored. Check: site_check "Shadow Book: right after a trade Peak Margin is not below Margin Now …".
- First jobs done: opening valuation, coins in whole paise, Shadow Book peak (checks in site_check and weekly_sim).

#### Price
- P1, in-process with hours enforced, 13 kinds of contract in seven markets, 200 checks: fills only at the live
  offer / bid; nothing on a holiday, at night, at the weekend, in a Global break or in the opening instant; limits
  never better than the book. P2: after a pretend Saturday restart 18 positions at the closing price, P&L equal to
  the close, none at zero, no "feed down" for the shut Indian markets (Forex / Global not judged: the pretend feed
  keeps the real clock). P3: 25 carried positions at the week-close price, average kept. P5: one rupee factor per
  contract on every screen, rates known after five restarts. P4 only by the existing simulation checks and 5 scratch
  checks. P6 RECONNECTING (crypto): 88 sell orders during a real reconnect with the market 2% lower: 87 filled at
  the new prices, 1 refused; none at a pre-drop price.
- **FAULT, FIXED, live: a contract that left the crypto list while still open on somebody's screen (an option the
  night after its expiry) broke every later connection** ("KeyError" on its number before anything was subscribed:
  no crypto prices until a restart, whatever Reconnect was pressed). Matches the night of 23 Nov but NOT proven
  (needs that night's server log). *Fix (`delta._channels`, `_unsubscribe`).* Checks: weekly_sim "reconnect: a
  contract that left the crypto list …" (2).
- **WRONG-PRICE LOOPHOLE, fix WAITING (branch item 4): a crypto option keeps an old bid or offer when one side of
  its book goes empty** (sold 10 lots at an old bid of 395 with the option worth 250; proven with messages fed by
  hand only). Held by the coordinator: the fix changes how a held option with no bid is valued, and whether the
  real exchange sends an empty side as "nothing" could not be seen offline (if it sometimes sends no quotes at all,
  the fix would empty option books). Main only counts such messages; the daily check prints the note.

#### UI
- N2: everything asked for between 21 and 24 Nov used for real at 412 and 1440 and works as its commit says:
  resting line on the position card; Shadow Book cards and columns; Reconnect buttons; a Pulse row opens the
  nearest future in all eight views; Back | Options › | Other expiries as three equal buttons (122 / 120 / 122 px
  at 412; also 360, 820, 1440, light and dark), each doing what it says, incl. "No options trade on X" and "Only
  one contract is listed"; Back from the chain; Market tab opens on Futures. Each has its check (`ui_block_25nov`).
- About 620 screenshots at 1440 / 412 / 360 / 820, measured by script (off-screen, undefined / NaN, cut text, small
  tap areas, script errors: none); about 30 read by eye.
- **FAULTS (display), FIXED, live:** (1) Pulse showed the list of the market or period chosen a moment earlier
  under the new choice (a late answer replaced the list; 29 rows of other markets under "Indices"); (2) the little
  messages after an Exit covered Back | Options | Other expiries and swallowed the taps (the message now lets taps
  through; nothing looks different); (3) an option chain with nothing listed was a bare table head: it now says
  "No options are listed for X right now. Tap Back to choose another name." (new sentence: shown to the owner in
  the report).
- The Stop-loss / Target comparison check waited fixed times (the failure of 24 Nov): it now waits for what it reads.

#### Risk (50x cap; 1,000,000 coins, 80% used; 21 Nov in brackets)
- About 230 hard moves. R1 (102): warning first on a slide, shortfall and square-off of only the lots needed, a deep
  loss closes everything, one charge per system order, a bought option never squared off, in all runs.
- Net Balance after a 10% gap, future: NSE +451,756 (+448,719); BSE +359,116 (+355,904); MCX +357,326 (+354,013);
  Currency −1,676,652 (−1,655,858); Crypto −3,033,760 (−2,993,117); Forex −2,995,395 (−2,994,958); Global
  −2,997,462 (−2,982,856). Below zero from a one-step gap of 2.4% (Crypto), 2.5% (Forex, Global), 3.7% (Currency),
  15.6% (BSE, MCX), 18.3% (NSE). Unchanged rules; nothing new proposed. Largest position for 1,000,000 coins: NIFTY 4
  lots, SENSEX 5, crude 14, gold 1, USDINR 391, BTC 6,613, EURUSD 472, US500 69 (same multiples as before).
- a8075ed at the opening, 40 runs in six markets: a stray quote while shut changes nothing; a real gap is judged at
  the first real price; nobody escapes. Found: branch items 1 and 3.
- **FAULT, fix WAITING (branch item 5; held by the release reviewer): after the auto square-off closed PART of a
  position, the user's stop-loss still asked for all the lots**: refused when its price was reached ("Insufficient
  coins") and the remaining lots had no stop (all 9 slide cases in 7 markets); a target in the same situation was
  filled in full and left the account SHORT (NSE −1 lot, Crypto −341 lots …). The fix cuts such an order down to the
  lots that are left. Held: nobody gains, and it is new behaviour for a user's own order with a new sentence.
- Thin book: branch item 2 (the rest of a stop is dropped); a bystander's stop refused and deleted when the visible
  buyers were taken by twenty square-offs (Waiting list). Crypto price message before book message: a stop filled
  563,062 coins better than the market on the feed class fed by hand (sketch only; needs a live measurement).
- **FAULT (text), FIXED, live:** the ledger note of a settled option read "settled @ 2430.0000000000036"; now
  "2430.0". The amount booked is unchanged. Check: weekly_sim "expiry: the ledger line of a settled option …".
- Weekly cut-off with hours enforced (14 runs): Sunday warning, one reminder at Monday 9:15:00, at 12:00:30 only the
  lots needed, one charge.

#### User experience
- U1, brand-new futures-only user on a 412 phone, about 55 real taps from first login to logging in again: 0.05 to
  0.83 s each, nothing stuck. U2: every refusal hit and read (coins, lots, bad numbers, shut contract, inactive
  segment, feed off, thin trading, expired, 501st pending order, frozen): all plain, no provider name. One
  rewording (limit price outside the exchange band) was HELD by the reviewer (branch item 6). U3: Master's message
  (once, as text, right user), access switch (lock on the open ticket at once), install banner (Android and iPhone
  wording, ✕ keeps it away). U4: items 1 and 17 answered; new items 20 to 24.

#### Compliance (housekeeping, not a legal opinion)
- C1: 55 Master addresses refuse a user and a visitor; two-step: password alone gives no session, the 5-minute pass
  is refused everywhere, a second Master needs his own code; no password, hash or secret in 20 Master answers,
  Excel files, the activity record, the server log or the errors file; backup holds hashes only.
- C2: every coins entry, setting, access switch, freeze, square-off, notice and the new Reconnect / Disconnect
  buttons leave a line saying what. Still none for downloads, Master login / log-out, own password change, the
  daily price-feed login, a refused action (already waiting). The Reconnect crypto line reads "reconnected from
  scratch" also when it did not connect (Waiting list).
- C3: data held as before plus per account and day the peak-margin figures; the deleted account's line was the fault
  above; one user's marks appear on nobody else's screens, files or socket.
- C4: charge shown before the order = charged (675.51 at 0.037%); no provider name or drop reason in 40-odd user
  answers; nothing promises profit. Whether the business is within the law is for the owner's lawyer and accountant.

#### Release
- Independent reviewer (fresh agent; saw only the diff against the live code, the rules, D and the list of claims):
  **approved except two items, which were taken off main**: (10) cutting a resting stop / target down after a
  partial auto square-off: the fault is real and the code sound, but it is new behaviour for a user's own order
  with a new sentence, so the owner's yes is needed; (12) the reworded "exchange band" refusal: no proved fault.
  Both are on the branch (items 5 and 6). Held by the coordinator before the review: the crypto option fix (item 4).
- The reviewer's remarks for later: the Master's tooltip "Market is shut" now also shows in the opening moments; the
  recorder's 15-minute silence could false-alarm if the calculator answers very slowly for many accounts; a
  Reconnect pressed during a rebuild is dropped silently (the answer still tells the true state); `_channels` with
  every wanted contract gone would send an empty subscribe; dates one day inside the calendar's edges were not
  tried; the three margin-recorder blocks in weekly_sim overlap and "every job … the watchdog knows" breaks when a
  task is added that is not a watchdog job; if item 5 is released: lot size from the contract, a try / except round
  the call, a sentence in the square-off alert.
- Coordinator's own changes after the merge: three officers had fixed the recorder, the reconnect and the deleted
  account's peak each in their own way: one version kept (Technology's), every officer's checks kept; two test
  blocks used the same account name and the same day's line; the browser check "Master Shadow Book: …" assumed the
  Peak card equals the sum of the users' peaks (it is the peak of everybody together and keeps deleted accounts):
  corrected in the check. Gates: full run on the merged code 325 / 0 and 318 / 0, no server error; on exactly what was
  pushed, twice in a row: safety check 292 / 0 and browser check 318 / 0, no server error (between 3:30 and 4:30 am
  IST the simulated Global contracts are in their daily break by the real clock, so the plain run has 292 checks);
  the safety check again with Global open (`FAKE_OPEN=1`): 325 / 0; weekly simulation 6824 / 0. The branch
  `security-fix/2026-11-25`: weekly simulation 6837 / 0; its safety and browser checks were not run.
- Not tested: the 300-user load test; the recorder against the real calculator; real exchange messages; MCX options
  over the API (the copy lists none); light theme by eye at every size; real phones.

### 2026-11-21 (officers' nightly audit) — one free-coins loophole (expiry of a one-sided book), four wrong-price / wrong-margin faults that give or take coins, four other loopholes and about twenty-five faults, all live tonight; two fixes held as patches
Self-test at the start: safety check 292 / 0, browser check 243 / 0, weekly simulation 6681 / 0, no server error.
On tonight's code: safety check 316 / 0 (284 / 0 once Global had shut for the weekend), browser check 301 / 0, weekly
simulation 6762 / 0, no server error. The officers worked side by side, each on its own private copy (own network
and process space: `unshare -n -p`, so the fixed ports do not collide), merged by the coordinator.

#### Technology
- Fresh copy starts with no server error; `/healthz` 200; Site health: all eight jobs running (prices, square-off,
  expiry, weekly, feed alarm, day-start, backup, daily check), today's backup opened and passed its check, the
  off-server copy sent to a pretend chat and opened again. Alarm of the night: **backup bad**, forced in-process four
  ways (rubbish written, empty file, a database without the tables, a copy cut in half): each time one Telegram line
  ("did not pass its check: …"), the file set aside as `.bad`, Site health shows the failed check, the next round
  writes a good one.
- **FAULT, FIXED, live: a backup found damaged at the start stayed as the day's backup and was sent
  off-server.** When today's file is already there and no check of it is on record (the site was restarted while the
  backup was being written), the job checked it and told the owner, but did not set it aside: no fresh backup that
  day, and the damaged file went out as the day's encrypted copy. Proven in-process (file cut in half). *Fix
  (main.py `backup_loop`, second branch):* renamed `.bad` exactly as the first branch does; the next round writes
  and sends a good one. Touches no account. Checks: `weekly_sim.py` "backup: …" (12, also the alarm, every table in
  the backup, pruning to fourteen with the newest kept).
- **FAULT, FIXED, live: every "Download backup" left a full, unencrypted copy of the books in the server's
  temporary folder** (never removed until the next deploy; one per minute of use). *Fix (main.py `admin_backup`):*
  the copy is removed once sent; one left by a broken download goes with the next download. Proven over HTTP
  (file there before, none after) and in `weekly_sim.py` ("backup: the Master's download …", 2 checks).
- Forced restart in the middle of trading (six accounts ordering without pause in six markets, limit orders rested
  and cancelled in between, `kill -9`), twice (before and after tonight's changes): answering again after 2 s;
  2,344 / 2,633 answered orders all in the books, none lost, none doubled, every filled order with exactly one
  trade, no trade of an unfilled order, no margin left blocked by an order that is not resting, every open position
  equal to the sum of its trades, last ledger line = balance for every account, integrity check and foreign keys
  clean, a login made before the kill still works and trades. (That is also "stopped in the middle of a write".)
- Data: the Master's backup file holds all 11 tables with the same row counts and all accounts with the same
  balances as the books, and passes the integrity and foreign-key checks; the encrypted copy opens with its password
  (11 tables, all accounts) and not with an empty, a wrong-case, a one-letter-short or another password; nothing
  readable in it; passwords in the backup are hashes. Growth after 2,400 orders: orders 430 KB (about 177 bytes a
  row), ledger 356 KB, trades 200 KB, shadow_fills 86 KB: about half a kilobyte per filled order, nothing pruned
  (unchanged). `admin_log` with the new detail column: about 150 bytes a line (text 65–85 bytes; longest line 179;
  a line is cut at 1,500): a Master doing 100 actions a day adds about 5 MB a year. See Compliance for what made it
  grow without limit until tonight.
- Deploy risk (`git diff e0eddb9..HEAD`, `git log --since="2 days ago"`): no new package (`requirements.txt`
  untouched), no new environment variable, one database change (`admin_log.detail`, added at start-up). **Proven on
  an old database**: a database made by the code of e0eddb9 (7 accounts, 56 trades in four markets, a cut-off with
  carried positions, 12 activity lines), then tonight's code started on it: starts with no error, column added,
  every table's rows identical (users, ledger, positions, trades, orders, week_settlements compared by hash), the 12
  old lines still listed (empty detail, shown the old way), balances on the Master page identical, logins made
  under the old code (Master and user) still work, a new action writes its detail, all jobs running. Going back to
  the older code would also work (the extra column is ignored).
- The Master page's move to `app/pages/`: the Dockerfile copies the whole `app` folder, there is no `.dockerignore`,
  `.gitignore` does not hide it, the file is in git; the service worker never touches `/admin` and its cache list
  does not name the page; README and the daily check already point to the new place; nothing else refers to the
  old path. The backup does not hold pages. `/static/admin.html` and nine other spellings give 404.
- Known weaknesses (`pip-audit`): the same three reports in the one library the price-feed client pins; nothing new.
- Seen, not changed (for the Accounts officer): the sum of a ledger's amounts can differ from the balance by one or
  two paise after some hundreds of trades (each amount is rounded on its own; the running balance column and the
  balance agree to the paisa).
- Not run by me: the load test (coordinator).
- Load, 100 users for 60 s on a fresh copy of tonight's code (machine quiet): LOAD RESULT OK, no server error; screens
  15 ms, orders 24 ms median (95% under 308 / 300 ms), 57 requests a second (last night 13 / 24 ms, 55 a second: not
  slower). Safety check after the load 0 failed.

#### Security
- **First job, done: daily check for the Master page behind the login** (`probe._doors`). As a visitor and as a test
  user, /admin answers the small login page (under 12,000 characters, the login button, no "api/admin", none of the
  price-provider names, not to be kept by the browser), /static/admin.html answers 404, and nine other spellings of
  the address (/pages/…, /static/..%2fpages/…, /static/%2e%2e/…, /admin.html, /admin/ …) hand out nothing that holds
  a Master address.
  Attacked by hand (raw connections, GET and HEAD): 31 spellings under /static, /pages, /app, doubled slashes,
  encoded dots and backslashes, a zero byte, also for main.py / config.py / .env / the nightly report; a range
  request; a conditional request with the Master file's own tag; a user's login as cookie, as Bearer header, the
  Master's login in the address; a half-finished two-step login as cookie and as Bearer; a logged-out Master login;
  a Master login from before a password change; a removed Master's login, also after the number was given to the
  next account. None gets the Master page or a Master address. HEAD is 405. The service worker's list holds "/" and
  two icons only and never touches /admin. The login-only page names nothing behind the site (4,151 characters).
  Not a hole, noted: a Master login marked "frozen" (through the users address) still logs in and works; freezing
  is a rule for users only, and only a Master can do it to a Master.
- **LOOPHOLE, FIXED (a user damages the Master's record): a user could write into the Master's activity record.**
  The two-step set-up answers an ordinary user under /api/admin/2fa/… too, and the recorder wrote a line for every
  successful call under /api/admin/, whoever made it. 230 calls by one user (2.6 s) left 200 lines under the user's
  name on the activity screen and not one of the Master's own actions. The name of whoever acted was also put into
  the page unescaped: with a login name that holds markup, the line ran as script in the Master's browser (shown in
  Chromium; a user cannot choose his login name, so this needed a name typed by a Master).
  *Fix (main.py `_admin_audit`):* only a Master's action is recorded. *(pages/admin.html `#auLoad`):* the name is
  shown as text. *Checks:* `probe._doors` (the test account asks for a two-step set-up under the Master address, the
  set-up is taken back, no line may appear); `site_check` "Master activity record: names and notes with markup are
  shown as text, and no line holds a password". After: 0 lines by users, no script run.
- Review of the other recent change (Stop-loss / Target button, `admin_log.detail`, `main._note`): every detail line
  is shown through `esc()`; the text in it comes from the Master (login names, display names, the note on coins)
  and from numbers; a user controls none of it. After creating users and Masters, resetting passwords, a two-step
  set-up and password changes, no line held any of the eight passwords or the two-step secret used. The
  Stop-loss / Target button sends an ordinary order (see below for the attack on it).
- **LOOPHOLE (free coins), FIXED: a future settled at an old last trade when nobody quoted on its exit side**
  (sweep rows 20 and 9; in-process, prices and clock under control). A thin future in its last hours with sellers
  only at 1,000 and a last trade of 1,100 from the morning: buy 5 lots at 1,000, do nothing, be settled at 1,100:
  +180,000 coins. The same the other way round (buyers only at 5,500, old trade 5,000, sell, +250,000), and for an
  NSE future when the index price is missing or more than 5% away (+75,000). The fix of 14 Nov ("the exit side of
  the book, not the last trade") fell back to the last trade when that side was empty; only the weekly valuation
  capped it at the other side.
  *Fix (weekly.py `inside_book`, used in `remember_marks`; engine.py `_settle_expired`):* the closing price kept for
  a position, and the price a book-settled future is settled at, is never above the best offer for a long nor
  below the best bid for a short. A two-sided book is untouched (bid is below offer). *Checks:* `probe._one_sided`
  (area "Expiry": a one-sided book is put in memory for an unstreamed future for the length of one function call,
  the closing price is worked out for a position that is never stored); `weekly_sim` "expiry …: with nobody quoting
  on the exit side a future is not settled beyond the other side of the book" (3: sellers only, buyers only,
  sellers gone before the close). Before: 3 failed (+10,000 / +5,000 / +8,000); after: 0 failed, settled at the
  price dealt. This changes a settlement price in exactly that situation: coordinator / release review to decide
  live or held. Whether a real account has already gained cannot be seen from the private copy: look for a future
  bought (sold) on its last day and settled above (below) the price dealt with no trade in between.
  Left open: while such a contract is still trading, the position screen values it at the last trade (old item).
- **LOOPHOLE, FIXED: the current password could be guessed without limit in the change-password box**, and each
  guess is slow on purpose: 24 at a time from one login made another user's screens 9 → 42 ms and orders 16 → 84 ms
  (median; machine busy). *Fix (main.py `change_password`):* five wrong tries, then five minutes' wait, the same
  rule and words as at the login. *Check:* `probe._old_login` (seven wrong tries on the test account: 400 ×5, then
  429 ×2; the counter is cleared). After: 0 of 40 guesses looked at. The flood of refused calls itself still costs
  others about 30 ms a click: the known "no limit on calls per second" item, already with the owner.
- **LOOPHOLE (one account slows everybody), FIXED: eight Excel downloads / reports at a time from one login.** An
  account with 2,400 trades downloading its own Excel without pause: other users' screens 95% 1.26 s, worst 1.4 s;
  orders 95% 1.5 s, worst 3.9 s (quiet: 16 ms / 33 ms). The report address: median 230 ms for everybody else.
  *Fix (main.py `_Turnstile.HEAVY`):* /api/export.xlsx and /api/report are worked out one at a time for one login;
  the next one waits behind it (nothing is refused). After: screens 95% 221 ms, worst 334 ms; orders 95% 188 ms;
  report flood: median 27 ms. *Check:* `probe._one_login` (six reports of the test account at the same instant:
  one worked on at a time, all answered).
- **FAULT, FIXED: a stop-loss or target for one's own position was refused while Available Balance was below
  zero** ("Insufficient coins: need ₹0.00, available ₹-42,005.85"), found in the weekly grace time (row 45): just
  when a position most needs its stop, the new Stop-loss / Target button gave this. *Fix (engine.py `place_order`):*
  a resting order that only closes what is held (needs nothing) is taken; one lot more than held is refused as
  before, and the fill still checks margin. *Check:* `probe._shortfall` in every market ("short of margin: a
  stop-loss that only closes the position is still accepted"; only the "need ₹0.00" refusal counts as a failure).
- No hole (fresh ideas): stop + target + stop + target + Exit ×2 at the same instant in all seven markets (when
  Exit wins the race the later sales open an ordinary short with its full margin: 875,669 held vs 875,885 for a
  fresh short; with stop and target resting first, Exit ×3 leaves nothing held and nothing resting, in all seven);
  the "known device" mark at the login (a former holder still gets 5 tries per 5 minutes and no more, see open
  ideas); huge numbers in addresses and bodies; the price socket with contract numbers that do not exist (not
  streamed, count only against the sender).
- Sweep rows run (10 in full, 4 in part): 9 NSE expiry minute (orders at 15:39:58 fill, at 15:40:00 are refused,
  resting GTT limit / stop do not fill on a price through them at 15:40:00, are cancelled and their margin freed,
  future settles at the index, option at its intrinsic value); 20 MCX expiry (hole above); 8 NSE feed down (exit,
  buy, limit all refused); 45 short of margin in the weekly grace time (buy, other market, buy stop, far limit,
  flip, option: all refused; own reduction ends the grace and buying back is refused; nothing squared off before
  12:00; fault above); 46 bought option carried at a profit (margin = carried value 299,962.50, account short at
  once, nothing can be opened with the paid-out profit, half sold frees half, square-off of 2 lots at 12:01, weeks
  + coins = own-price P&L 135,042.95); 7 and 16 NSE / BSE shut and first instant (refused when shut; resting GTT
  orders untouched by a stray quote 1,000 lower; at 9:15:00 with the old book in memory buy and exit refused,
  resting orders wait); 3 NSE stop-loss (wrong side, 0, negative, huge, without the coins: refused; ten stops
  opening a short at once: one rests, nine refused); 37 Forex 1x then 50x then sell (margin kept 83,811 vs 6,325
  needed at the top leverage; 0.5x / 51x / 1e9 / −3 refused); 52 two logins of one account (12 buys of 60% of the
  coins at once: Available never below zero; Exit ×8 and a log-out at once: one fills, flat, the other login
  works, the logged-out one is dead). In part: 4, 6, 14 (NSE / BSE options: one order cannot be bigger than the
  exchange allows, which is less than the pretend book offers; limit at the best offer never filled above it), 25
  (Currency: asked 115 with 112 offered, got 94, then "nothing left" twice). 19 (MCX option) not reached by hand:
  the private copy listed no MCX option for the names tried; the daily check's thin-contract attack on MCX passed.
- Every market by hand (NSE, BSE, MCX, Currency, Crypto, Forex, Global): the stop / target / Exit race above,
  nonsense lots (0, −1, 10^12, 1.5, NaN: refused), a limit 5% above the offer (filled at the offer), 12 buys at once
  (Available never below zero), ledger = coins every time. Thin options also Crypto (offered 2, asked 5, got 2,
  then "nothing left"; reservation of the resting rest freed on cancel).
- No-login sweep: 87 addresses, five methods, as visitor and as user (850 calls): only the public pages, /admin
  (login page), login, logout, /healthz and the public home / pulse / maintenance / underlyings data answer a
  visitor; the price-feed return address sends a visitor to the Master page with a message; a user is refused on
  every Master address. Wrong passwords: locked after 5 for a name (existing or not, same two messages), after 20
  for an address; right password refused while locked; cookie HttpOnly, SameSite, Secure over https; a logged-out
  and a password-changed login are dead (cookie and Bearer); three forged logins refused; the two-step cannot be
  skipped (wrong code, empty code, a full login in place of the half one, the half one as a session); no framing,
  no sniffing, no answer to another site's pre-flight, an order posted as plain text from another site is
  refused; a visitor's socket: asked for 30 contracts with 10 options, got 10 futures / indices and no option, no
  event of a trading user; an oversized message ends it; a logged-out login on the socket is a visitor.
- Known weaknesses in the software: pip-audit ran: 3 reports, all in the one library the price-feed client pins
  (autobahn 19.11.2: PYSEC-2020-25 twice, PYSEC-2026-4027), server side of that library only, which the site does
  not use; the same as the last nights, nothing new. Repository and its whole history (314 commits) searched for
  passwords, tokens and keys: only the made-up test passwords of the self-test and the placeholders of .env.example.

#### Accounts
- **Method new tonight: the private copy on its own clock.** A whole week was played with the copy's clock moved
  (a small wrapper in the scratch folder sets `time.time` / `datetime` before the app is imported; nothing in the
  repository): Mon 30 Nov → Tue 8 Dec 2026, the same database through twelve restarts, market hours enforced, the
  trading-access switches enforced (`PT_ACCESS_ALL=0`), the site up across every midnight (so every day has its
  day-start record) and across the REAL Sunday 23:59:59 cut-off (not the test button). The earlier nights compared
  on one calendar day with the test button; three of tonight's four fixed faults only show with real days and a
  real Sunday.
- Nine accounts: two trading all seven markets (NSE index and stock futures, bought and sold options; BSE; MCX
  futures and options; Currency futures and options; Crypto perpetuals and options bought and sold; Forex; Global),
  one with no trades, one frozen mid-week, one with MCX futures switched off while holding one (adding refused,
  reducing allowed), one auto-squared-off (Master took coins back), one deleted after the cut-off, one brand new,
  one new with a single trade. 35 positions carried over the real cut-off; exits of carried futures, a carried
  bought and a carried sold option, a flip and an add after it; a second cut-off in mid-week with the test button
  and trades after that.
- **Comparisons made, honestly counted.** Truth was rebuilt from the tables alone (trades, ledger, positions,
  week records) and compared with: Master row, dashboard figures of every day / week / month since the start and
  All Time, Weekly Settlement running and final, Performance, Shadow Book (mirror realised, turnover, slippage
  rebuilt from the recorded mirror prices), the user's own funds / positions / weekly / report, and every Excel file
  (user: all statements, P&L, ledger, order book; Master: all users, each user, the three single statements,
  summary; all time, this week, last week). Before the fixes: 72,370 comparisons, of which 61,642 on the server's
  answers in thirteen states (new day and month with Indian markets shut; after three midnights; all markets open
  with the feeds disconnected; night with Indian markets shut and their prices still ticking; mid-week with a
  frozen account, a segment off and new commission settings; Saturday; Sunday 00:02 with crypto and forex feeds
  disconnected; the minute after the real cut-off with a trade after it; Monday mid-morning; after a delete; right
  after the test-button cut-off; trades after it; Tuesday 00:02) and 10,728 read off the real browser (Master page:
  every dashboard period with its cards and both user panels, Weekly Settlement running and final, Performance in
  five ranges, Shadow Book; user app: Positions cards, P&L tab, weekly list) in four states (after the cut-off,
  Monday mid-morning, after the second cut-off, Tuesday 00:02). The browser part did NOT run in the four states
  before the cut-off (my driver: the Master page asks a Master without two-step login to set it up; then the
  browser driver was restarted wrongly); the server-side comparison ran in all of them. After the fixes, on a copy
  of the books as they stood one minute after the cut-off: 5,174 + 2,405 (browser) comparisons, 0 mismatches.
- What the mismatches were: 205 + 12 + 1 belong to the three display faults below, 23 + 9 to the coins fault
  below, 49 to the Saturday run where the pretend forex feed went on ticking the rupee rate (the real one is silent
  on a weekend; with it disconnected, 3,699 comparisons, 0 mismatches), 140 to my own script (it asked the ticket's
  commission estimate before the contract had a price: the answer is then the flat fee alone), 1 to an order of
  mine between the provisional and the final reading.
- Commission by hand from the Master's settings, two different sets in one week (futures 0.029% then 0.055%,
  options 0.21% / 0.09% of premium, flat fee 13 / 6, crypto 0.047% / 0.071%, forex 0.0091% / 0.0044%, auto
  square-off 43 / 61 flat and 0.11% / 0.06% on crypto): 104 fills at the fullest count, in every market and
  kind, each against its trade and its own ledger line (rupee value of crypto / forex fills cross-checked with
  price × quantity × the rupee factor read before the order): all agree; both auto square-off charges agree; no
  commission line without its trade; a trade keeps the charge of the day it was made after the settings changed.
- Coins: 16 additions and removals (also 0.004, 0.01, 33.333333, 10,000,000.1): one ledger line and one activity
  line each; Allocated follows everywhere; after the real cut-off every account's coins = Allocated (9 of 9), the
  cut-off lines are stamped Sunday 23:59:59, nothing unpriced, the weekly message to every account that traded.
  One amount of the 16 showed the fault below.
- Deleted account: 56 totals (Master rows, Weekly running and final, Performance all time and last week, Shadow
  Book) dropped by exactly its own figures; no line of it left in any table. Frozen account: stays in every total,
  marked frozen; its own login refused.
- N2, changes of the last two days. Stop-loss / Target sheet against the ordinary ticket in the real browser (phone
  size), on a bought future and on a sold option: the request sent is identical, the stored order identical
  (side, type, lots, price, product, validity), margin shown and reserved identical, and one lot filled through
  each way was charged the hand-computed commission: 88 comparisons, 0 differences. Activity record: every
  "coins … balance from → to" line against the ledger to the paisa (15 of 16 agree, the 16th is the fault below);
  settings lines say old → new for all seven commission figures, freeze, segment switch, user created / deleted,
  default access; no detail line holds a password (17 checks).
- **FAULT, FIXED, live: a finished week and a Monday were measured from the Monday day-start record,
  which is written up to 45 seconds after midnight.** For every account holding Crypto over Sunday midnight, last
  week's Net P&L (Settlement) on the Performance tab and in the "last week" Excel (user and Master) differed from
  the Weekly Settlement tab's final result by what Crypto did in those seconds (−2,685.70 against −2,640.50 on one
  test account; four of seven accounts differed); on a Monday the dashboard's Daily Net P&L differed from "Today"
  on the Performance tab; the days of a week did not add up to the week. Not seen before because the test button
  cuts in the middle of a day. *Fix:* `main._period_pnl` takes the start of a Monday and the end of a Sunday from
  the cut-off itself, where the P&L since the beginning is exactly the sum of the finished weeks
  (`main._cut_overall`; only for a cut-off that ran on time, otherwise the record as before). Nothing stored
  changes. *Checks:* daily check, books: "last week's Net P&L (Settlement) on the Performance tab and in Excel
  equals the Weekly Settlement, on every account"; `weekly_sim.py`: "daily …: Monday is measured from the weekly
  cut-off" and "finished week …: the Performance report's Net P&L (Settlement) is the Weekly Settlement's result"
  (37 checks; the old "a day with no day-start record is reported as unknown" now uses a mid-week day, because a
  Monday no longer needs a record of its own). The existing daily check "the daily figures of this week add up"
  would have failed on the live site on a Monday for any account holding Crypto.
- **FAULT, FIXED, live: an order could fill between Sunday 23:59:59 and the moment the cut-off ran, and
  was then counted in two weeks.** Fills are meant to be held from 23:59:57; the weekly job slept five seconds at
  a time and could sleep right through those three seconds (two of four tries on the private copy). The fills of
  the next one to three seconds (Crypto is the only market open) were settled with the old week but dated in the
  new one: the new week's Weekly Settlement counted their result and commission again and showed "other +28" on
  the Master's tab; the coins themselves were right. *Fix:* `main.weekly_loop` wakes up for the last three seconds
  (first version still missed one try in three when it woke a millisecond early; second version: held in five
  tries of five). *Check:* daily check, books: "nothing was booked in the finished week while dated after its
  cut-off (no trade counted in two weeks)", for the newest cut-off. Whether it has happened on the live site: the
  new check will say on its first run; it needs a Crypto fill in those seconds.
- **FAULT, FIXED, live: the card of a position whose market is shut did not show the closing price.**
  The user's Positions tab re-priced every card, and the Unrealised figure above them, from whatever quote
  arrived, also after the close, while Available Balance, the Master's screen and Excel stood on the closing
  price (private copy, where the simulated prices never stop: ten of ten cards, −₹19,690 against −₹31; on the
  live site only as far as quotes arrive after the close). *Fix:* `index.html`, the live P&L loop leaves a
  position marked `at_close` on the server's figure; `shutPoll` reads the list again every 5 s while one is
  held, so it goes live when its market reopens. *Check:* site_check "the card of a position whose market is shut
  keeps the closing-price figure while quotes still arrive, and follows the quotes again when the market reopens".
- **FAULT, FIXED, live: "-₹0".** A commission or a loss under 50 paise (one lot of a crypto option costs
  about 7 paise of commission) read "-₹0" on the user's P&L tab and weekly list, on the Master's user row, and in
  the split lines of his Weekly Settlement tab (there for every zero). *Fix:* those cells use `inr(-x)`, which
  writes no sign for an amount that rounds to zero. *Check:* site_check "A commission or a loss of less than 50
  paise is written ₹0, never '-₹0'".
- **FAULT, HELD (patch kept in the log below, not on main) (it changes what is stored): coins typed with more than two decimals.** 250000.335
  added to 20,000,000 coins was booked in the ledger as 250,000.33 while the coins moved by 250,000.34: Allocated
  is then a paisa less than the coins, the Ledger Statement's balance jumps a paisa more than its amount, the
  activity line's "from → to" does not match its own amount, and the week's result holds a paisa no trade explains.
  Only when the Master types a fraction of a paisa (the amount box allows it). Patch
  `held_coins_whole_paise.patch` (`main.admin_coins` brings the amount to whole paise once) with its site_check.
- Two checks that belong to no fix (my two): site_check "Master activity record: coins added and removed read
  'balance from → to' and agree with the ledger to the paisa" and "the Stop-loss / Target button opens the order
  sheet on the exit side for the whole position, and its order is the same order, with the same reservation, as
  from the ordinary ticket". All my site_check additions are one function, `accounts_block`, called once.
- Seen, not changed: Crypto and Forex refuse orders during the last second of every day (23:59:59, "market is
  closed"); the ticket's commission estimate is the flat fee alone until the contract's first price arrives; on
  the private copy the simulated contract numbers change with the calendar date (weekly expiries), so positions
  carried over a restart must be on the far-month contracts.

#### Price
- How it was run: in-process with exchange hours ENFORCED, the clock and every price set by hand, the real crypto
  and forex feed classes fed message by message, 30 contracts in all seven markets (index, stock and index
  futures, options, a currency pair quoted in yen, a Global contract with its own timetable); and a real restart
  of the private copy over a "weekend" (clock set to Friday 3 pm, kill, Saturday noon, kill, Saturday with the
  broker feed class and NO login, kill, Sunday cut-off, kill, Monday 9:20), comparing every API answer and Excel
  file with the figures of Friday's close.
- P1 (223 checks, NSE future / option / stock future, BSE future / option, MCX future / option, Currency future /
  option, Crypto perpetual / option, Forex, Global): market orders at the exit side of the book of that moment with
  a last trade planted 3% away; a limit never better than the book in both directions; refused on Thursday
  evening, in the Global daily break, on Saturday, on the 24 Nov holiday (MCX until 5 pm), in the opening instant
  of Monday 3:30 am (Forex), 4:30 am (Global), 9:00 (MCX, Currency), 9:15 (NSE, BSE), also when the old book looks
  one second old; GTT limits and stops do not fill on quotes that arrive while shut and fill at the first price of
  the new session (at the new offer / bid, not at the limit, not at Friday's price).
- P2 on the screens (real restarts, run three times): right after the Saturday restart the user's funds,
  positions, weekly figure, report and Excel, the Master's row, live positions, user panel, weekly row, report,
  summary Excel and user Excel show Friday's closing price and Friday's P&L for every NSE, BSE, MCX and Currency
  position to the paisa (Forex / Global: the same closing price, the rupee value moving only with the dollar
  rate, see "Seen"), again 75 s later with simulated quotes still arriving, and with the feeds disconnected as
  well; after tonight's fix also after the restart with no login; every position marked "at close", none at zero; orders and Exit refused with the
  "closed … opens Monday" text; on a 412-wide phone no "Price feed down" bar and no "feed down" chip (with the
  Global contracts really shut; a first try showed the bar only because the real clock was still Friday in
  Chicago). Sunday's cut-off booked the Friday-close figure (exactly in two runs). Three differences, see below.
- P3 on the screens: after the cut-off every position is carried at Friday's closing price, the original average
  kept, running P&L 0, total-since-entry = what was settled, coins back to Allocated; on Monday the week figure
  starts from the carried price.
- P4 (58 checks, stale last trades planted everywhere, long and short): Currency future at the spot rate 84.92
  (book 84.79 / 84.81, last trade 86.90), Currency call / put against it; NIFTY and SENSEX futures at the index
  close, RELIANCE future at the cash price, index options at intrinsic value; crude future at bid (long) / offer
  (short), crude options against the MIDDLE of the future's book; BTC options at 5:30 pm against the middle of the
  perpetual's book. Expired contracts refuse orders and are gone from search, the futures lists and the chain's
  expiry list; the next month stays.
- P5 (21 checks): one rupee factor per contract on ticket, user position, Master position and in the engine (BTC,
  BTC option, EURUSD, USDJPY, US500, gold); remembered through 10 minutes of silence and read back by a brand-new
  feed object after a restart; one fault (below).
- P6, state of the night: **disconnected**, in every market's feed (87 checks in-process, 48 on the running copy):
  market, limit and stop-loss orders and Exit refused with "… prices are offline right now …" / "Price feed for
  this market is down …"; no resting order fills; Available Balance, every position's value, the weekly figure and
  the Master row stand where the last price left them; conversion rates stay known; the phone shows the red bar
  naming all six markets; after the reconnect nothing fills before the first new price, then at the new bid. Two
  faults in this state (the automatic closes, an expiry), below.
- **LOOPHOLE / FAULT (wrong price, gives or takes coins), FIXED, live: while a feed was down the automatic
  closes still acted on the price from before the outage** (open idea of 16 / 20 Nov, now tested). NSE feed down,
  real market 3% lower, the account ran short on its crypto position: one NIFTY lot "squared off" at 24,419.95
  (real bid 23,687.35): 54,945 coins better than any real close; an intraday position was squared off at 3:30 pm at
  the frozen price; the same in the instant after a reconnect and with a silent crypto feed (margin call). A user
  cannot cause the outage, but with the feed down he can see elsewhere where the market is and let a small loss
  in an open market push him over. *Fix (engine.py `feed_delivering` in `_force_close`, `_square_off_shortfall`,
  `_liquidate`):* they wait until that feed is connected, not silent and has delivered a price since it came
  back; another position is closed first. After: nothing sold during the outage, 2 lots sold at 23,687.35 once the
  feed was back. Side effect: during an outage a short account is not squared off in that market.
- **FAULT (wrong payout), FIXED, live: a contract that expired while its feed was down was settled against
  the price from before the outage.** Feed down from 3:20 pm, index really 2% lower at the close: NIFTY future
  settled 72,900 coins too high, a put 145,800 too low. *Fix (engine.py `feed_up` in `_settle_expired`):* it waits
  (one error line) until the feed is back and the underlying has delivered a new price. Left: an MCX future is
  settled at its closing price in memory, which after such an outage is still the price from before it; a feed
  that only returns the next day settles at the last price seen (both as before).
- **FAULT (wrong payout), FIXED, live: an expired option whose underlying has no price was settled at its
  own old last trade** (open idea of 19 Nov, now tested): 5 lots of a crude call worth nothing settled at 420:
  210,000 coins. *Fix (`_settle_expired`):* an option waits for its underlying (one error line). An option whose
  underlying is not listed at all now waits too instead of settling at its last trade.
- **FAULT (takes coins; real users may ALREADY have been affected), FIXED, live: after a restart with no
  price-feed login a bought option was treated like a future.** The NSE / BSE / MCX / Currency contract list is
  not loaded from every night's restart until the morning login and all weekend. A bought option's running loss
  (already paid with the premium) was then counted against Available Balance again and half its premium added to
  the maintenance requirement. Seen first on the restarted copy (Available +75.00 after the restart, maintenance
  537,708 → 578,945); in-process: bought NIFTY calls at a loss plus a crypto position, Available +115,019 →
  −113,101 at the restart, 843 BTC lots squared off, charge 2,971.57. Sign on live: a system square-off in Crypto
  or Forex in the hours after a night restart on an account that holds bought options. *Fix (engine.py
  `_bought_option`, used by `funds` and `maintenance`):* without the contract it is told from the position's own
  symbol, as the weekly cut-off already does. Nothing changes while the list is loaded.
- **FAULT (display), FIXED, live: Shadow Book "0 lots"** for every mirrored position while the contract
  list is not loaded (main.py `admin_shadow`: the lot size the position keeps).
- **LATENT, FIXED, live: a dollar-rupee rate of 0, negative or not-a-number from the crypto exchange was
  taken as the rate** (message fed by hand): every crypto contract worth nothing in rupees, an account with 1,000
  coins bought 500 BTC lots with no margin. *Fix (feed/delta.py `_handle`, `_load_inr`):* only an ordinary
  positive number is a rate; the last good one stays.
- **FAULT (takes coins), fix HELD (patch kept in the log below, not on main) (it changes how positions are valued in the opening seconds):
  `held_opening_valuation.patch`.** Open idea of 20 Nov, now tested: at 9:15:00 the valuation switches from the
  closing price to whatever is in memory. With a low quote planted on Saturday, Available went 226,311 → −254,889
  at 9:15:00 and 2 crude lots (MCX open since 9:00) were squared off with the charge before any NSE / BSE price
  of the day. On the live feed it needs a quote after the close that differs from the closing price, or a thin
  contract with no quote, and a position in a market that is already open. The patch keeps the closing price until
  the session's first price (`engine.value_price`, `weekly.remember_marks`) with its check ("opening valuation: …").
- Last night's fixes, side effects: (1) the top quote standing in for a crypto book not renewed for 8 s carries only
  the quote's own size (tens of contracts): a user's 500-lot order filled 30 lots, and the automatic square-off
  closed 40 lots a pass: in a 5% slide in one minute an 80%-used account ended at −891,264 instead of +65,957. Only
  if the exchange really resends a quiet perpetual's book less often than every 8 s (not knowable here). (2) Forex
  stand-in (100 lots a side): no difference in the same slide. (3) First price of a session: a contract that gets no
  price all morning stays on Friday's price, is not squared off and cannot be exited (as designed).
- Seen, not changed: the rupee value of a shut Forex / Global position still moves with the dollar-rupee rate
  (−252.68 → −252.71 on the copy, where the simulated broker quotes at the weekend; in one run the weekly
  valuation booked −1,097.37 against −1,097.56 at Friday's close for that reason; the rate kept with the closing
  price, `last_vf`, is not used for it); the maintenance figure moves
  with quotes arriving while shut (537,708.10 → 537,706.07); the Shadow Book values a mirrored position at its own
  exit side while the market is open and at the user's closing price once it is shut, so its open P&L steps by one
  spread per position at the close (331 → 771); the Master's Live Positions rows have an empty name / segment
  while the contract list is not loaded.

#### UI
- N2, used for real in the browser (commits e4c506e, aa167d3), all do what they say: **Stop-loss / Target button** on every
  position (412 and 360 wide; sheet on the exit side, whole position, on Stop-loss, hint shown, hint gone on an ordinary
  sheet; a stop and a target placed through it rest and are cancelled by the app when the position is exited);
  **Order Book cards** at 360 / 412 / 640 (no pill, reason or Cancel off the screen; Cancel on a card cancels; table from
  641 up); **Master page behind the login** (no login → the small page, 4 KB, no Master code; a user's login refused
  with its message, no session left; wrong password / wrong code messages; two-step login lands on the Master page;
  Log out ends on the login page; a user's session opening /admin gets the login page and stays logged in on the
  main site; light and dark; 412 and 1440).
- STILL-OPEN item of 19 Nov closed: Master **Users, Live Positions and Performance tables were wider than their box**
  at 1280 / 1440 / 1728 (1403, 1240 and 1400 px in a box of 1162: Coins and View off the edge). Fix (`app/pages/admin.html`,
  CSS only for those three tables from 701 px up, plus the coin box 110 → 78 px): a long column title or a long name
  may take two lines, cells 4 px apart, figures 13 px. Every column kept. Limit, said plainly: with an account of five
  crore AND a name of two 15-letter words the Users table is still 42–54 px too wide (it then scrolls as before).
- N3: about 330 screenshots at 1440 / 412 / 360 / 820, dark and light; about 40 read with my own eyes (the rest went
  through a script that measures every element: off the screen, "undefined / NaN", cut text, small tap areas, script
  errors). Studied closely tonight: Master Users + user panel (all four tabs), Weekly Settlement (running and final),
  Settings incl. trading access, Site health and the activity record; user Watchlist, Positions with carried
  positions, Ledger, pop-ups, install banner (Android and iPhone wording), Order Book cards, Stop-loss / Target sheet.
  Buttons pressed for real: coins + / −, View, Freeze / Unfreeze, panel tabs, close, week picker, maintenance
  Announce / Clear, Show last 200, card Cancel, sheet Cancel, banner ✕.
- FAULTS FIXED (live; display only, each with its browser check):
  1. Order Book as a table (tablet and computer): one long note under the status (a refusal reason, "matched vs
     book …") made the table 1098 px wide in a card of 790 / 870, so Status and Cancel were off the right edge on
     every tablet and, with a refused order in the list, on a computer too. The note now wraps (`index.html`, CSS).
     Between 641 and about 710 px wide the table is still some 60 px too wide (cards start at 640 by the owner's decision).
  2. Master user panel, Orders tab: the whole Status column was off the right edge at 1440 (table 1403 in 962). The
     status cell wraps now.
  3. Master user panel: forex prices were shown with two decimals ("Avg 1.12 · orig 1.12 · Exit px 1.12"); positions,
     orders and trades in the panel now use the Live Positions price format (1.1229).
  4. Positions: an amount of minus nothing read "+-0.00" (EURUSD, seen on the card and in "This week so far"); the
     Master panel could read "-0.00". Neither is shown with a minus any more (`fmt2` / Master `fmt`).
  5. Watchlist on a phone: the line under a name was cut with "…" ("MCX · Lot 10…" for a lot of 100, "Exp 1…"); it
     takes a second line now.
  6. Position card on a phone: with the third button the last line broke labels from their figures ("Exit" / "px
     123.40"); each figure now stays beside its label and, when both do not fit, the buttons go under the figures.
  7. Login (user app, Master page, Master login page): after a wrong code, Back showed the password step with "Wrong
     authenticator code" still under it; Back clears it.
- Not faults of the site (private copy only): "Every day at 3:99 pm" on the safety-check card (the copy's switched-off
  clock); MCX "Nov" contracts with Exp 11-20 in the default watchlist and stock prices with five decimals (simulated feed).

#### Risk (50x cap; 1,000,000 coins, 80% used; last night's figure in brackets)
- R1 (102 runs: future, sold call, bought put × 3 / 5 / 10% × gap / slide × seven markets): on a slide the
  low-margin warning comes first, then the shortfall message and the square-off in the same pass; on a gap the
  warning is skipped. A shortfall closes only the lots needed (Available back above zero by less than two lots'
  margin, part of the position left), worst loser first (crude −210,680 before SENSEX −80,202 before NIFTY
  −54,953; the bought put untouched); a deep loss (equity under maintenance) closes everything. One charge per
  system order in all 102 runs (a slide makes many orders: Currency 10% slide 37 orders, 1,850 coins; Crypto 38
  orders, 19,228). A bought option never goes below zero (10%: 200,000 to 213,000 left).
- Net Balance after a 10% gap, future: NSE +448,719 (+451,756); BSE +355,904 (+359,116); MCX +354,013
  (+357,326); Currency −1,655,858 (−1,676,652); Crypto −2,993,117 (−3,033,760); Forex −2,994,958 (−2,995,395);
  Global −2,982,856 (−2,997,462). Sold call, 10% gap: NSE +522,877; BSE +575,101; MCX +569,685; Currency
  −1,276,099; Crypto −382,773. 5% gap: Currency −334,022; Crypto −1,014,510; Forex −999,434; Global −992,898.
  3% gap: Crypto −223,068; Forex −200,869; Global −196,915; Currency +194,712. Below zero from a one-step gap of
  2.5% (Crypto, Forex), 2.6% (Global), 3.8% (Currency), 16% (BSE, MCX), 18.5% (NSE). Why: at 50x / 33x the whole
  margin is 2% / 3% of the position; a gap beyond that is lost before anything can be closed.
- R2: a market that opens 10% lower: nothing in the opening second, then the square-off at the first price (NSE 2
  of 3 lots; BSE, MCX, Currency, Forex, Global margin call, same figures as the gap). Stop-loss in a 10% gap: fills
  at the new bid, the whole position, no square-off on top, never short. Thin book (2 lots visible): one or two
  lots a pass, 6 orders, 6 charges (300 coins), stops when Available is back above zero. Expiry: 30 s before, only
  the lots needed are sold; the rest settles at the index close with no second charge. Weekly cut-off with hours
  enforced: Sunday warning, nothing at Monday 9:15:00, one reminder with the first price, nothing at 11:59, at
  12:00:30 only the lots needed (6 → 3), one charge. Inside the grace time an NSE account held 1,620,000 of margin
  on 1,000,000 coins (13.5 times its coins); a Monday opening 5% lower closed all of it by margin call, Net
  Balance +322,385 (below zero from about 7.5%).
- R3: largest position: 1,000,000 coins: NIFTY 4 lots (7.3 M), SENSEX 5 (8.0 M), crude 14 (8.2 M), gold 1 (7.7 M),
  RELIANCE 7 (4.5 M), USDINR 389 (33 M), BTC 7,019 (49.5 M), ETH 21,044 (49.5 M), EURUSD 524 (49.8 M), US500 77
  (49.4 M). 5,000,000 coins: NIFTY 22 (40 M), SENSEX 25 (40 M), crude 71 (41 M), gold 8 (61 M, 12 times: 8% margin),
  USDINR 1,949 (165 M), BTC 35,098 (247 M), EURUSD 2,623 (249 M), US500 388 (249 M; 250 lots where the broker's
  limit applies). Twenty accounts on one side: on a deep book nothing changes for anybody (same price, same
  margin, all treated alike in a 10% gap). On a thin book they share what is visible: 20 accounts with 11 crude
  lots each took 24 passes (72 s); the last in line ended at 303,789 against 344,123 for the first.

#### User experience
- U1, brand-new user on a 412 phone with the access a real new user has (futures only), 31 steps by real taps from
  opening the site to logging in again: 0.01–0.66 s each, nothing stuck, no script error. Forced password change
  explains itself; short / different / same-as-old passwords each get their own message.
- U2, every refusal hit on purpose through the order sheet and read: not enough coins, too many lots for one order,
  0 / negative / 1.5 / 99999 lots, limit price 0 or negative, stop on the wrong side, empty trigger, segment not
  activated (options, crypto, forex, global: pop-up; the server says the same), shut Global contract, expired
  contract, too little trading (allowed gap set tiny by the Master), 500 pending orders, price feed down, account
  frozen with the sheet open. REWORDED (wording only, `engine.py`, no test reads these texts): "Exceeds the exchange
  freeze quantity for NIFTY (24 lots per order) — split the order" → "Too many lots for one order: NIFTY takes at most
  24 lots per order — split it into smaller orders"; the five "Illiquid: …" / "Not enough liquidity" texts (e.g.
  "Illiquid: bid X / ask Y — spread 3.1% exceeds 2% limit") → "Nobody is selling this contract right now — …",
  "Too little trading in this contract right now: the gap between the buying price X and the selling price Y is …";
  the expired-contract text now also says to choose a later one in the Market tab. Not reachable on the private copy
  (market hours are not enforced there): the NSE / MCX "market is closed" text, read in the code instead (plain).
- U3 rotation: **Monday 9:15 reminder** (the real reminder code, started by planting the waiting record of a short
  account in the private database with the reminder time 25 s ahead): the standing warning before, the reminder once
  25 s later while the app was open, closed with one tap, not again in the next 8 s, on re-opening only the standing
  warning (meant to show every time), the red bar and both pop-ups give the same time, the position not squared off,
  no pop-up for two other users; fits a 360 × 640 screen. **Maintenance notice** (announced through the Master
  page): amber bar and pop-up once per browser for a user, a second device, a visitor and the Master in trader view;
  closable; after reload only the bar; markup typed in the note is shown as text; Clear removes the bar.
- U4: item 1 half answered (the button is there and works; the position card still does not show that a stop or a
  target is resting: only the Order Book does). Item 10 answered for phones.

#### Compliance (housekeeping, not a legal opinion)
- **First job: the fuller Master activity record, used for real** (every Master action over the API, 100 calls,
  each line read). Coins added / removed (amount, whose, balance before → after, the note), each of the 11 settings
  and every margin (name, old → new; "saved, nothing changed"), access switches default and per user (which, on →
  off; "back to the default"), user created (name, coins) / frozen / unfrozen / renamed (old → new) / password reset
  / two-step cleared / deleted (with the balance at that moment), Square off pressed (how many closed), Master
  login added / removed / password changed / two-step cleared: all say what and when, under the right Master's
  name. No line held any of 16 passwords, two-step secrets, code-step passes or the pasted price-feed key; nor did
  the server log or the errors file.
- **FAULT, FIXED, live: a user could write lines into the Master's activity record, without limit.** A
  user's own two-step set-up also answers under `/api/admin/2fa/…`, and the record wrote every such call under the
  user's name. Proven: 210 calls in 2.4 s by an ordinary user; the Master's list (last 200 lines) then showed only
  those and none of the Master's own actions, and the table grew by 85 rows a second for as long as he liked.
  No data was changed and nothing of the Master's was reachable. *Fix (main.py `_admin_audit`):* only a Master's
  own request is recorded. Check in `site_check.py`.
- **Completed, live (same request of the owner, own commit so that it can be left out): nine kinds of
  Master lines still said nothing but the address**: the Master's own test coins (1,000,000 coins added with no
  amount on the line), a message left for a user, the notice for everyone and its removal, the maintenance notice
  and its removal, two-step login started / turned on / turned off, the three price-feed buttons and the pasted
  key, the off-server copy sent by hand, the safety check run by hand, the weekly test cut-off (private copy
  only), and a user saved with nothing changed. Each now says what was done (`main._note` in each endpoint; a
  message's line keeps its title, not its text; the key is never written; no provider is named). Access switches
  and margins are written by the names the Master page uses ("Futures on Currency", not `CDS_FUT`).
- Checks added: `site_check.py`, one block "Master activity record" (32 checks: each action above leaves its line
  with the right words; settings and switches are put back; a user's call leaves no line; no line holds any
  password or secret used in the run). `weekly_sim.py` "activity record: …" (3): every Master address that changes
  something is built with its line of plain words (a new one without it fails on the day it is written), no line is
  built from a password / secret / key field, lines are cut to a fixed length.
- C1 (two-step enforced, in-process): 40 checks held. Password alone gives only the 5-minute pass to the code step;
  that pass, as cookie or header, is refused on all 56 Master addresses (counted by method), gets no user data and only the small login
  page; wrong codes are stopped after a few tries; the two-step secret cannot be swapped while it is on; a second
  Master login behaves the same (the first Master's code is refused for him) and his actions are under his own
  name; a user and a visitor are refused on every Master address. The small login page (4,151 characters): the
  login form, the code step and calls to login / code / logout only; no Master code, no provider name, nothing
  stored but the theme. The Master page file cannot be fetched under ten other spellings. Passwords are hashes;
  none on any Master screen, Excel file, log, errors file, activity record or backup. Still as before: the two-step
  secret is readable in the database and the on-server backup (Waiting list); so is the day's price-feed login,
  which runs out every morning.
- C2: no record at all for: a Master login (password and code step) and log-out, the Master's own password change
  on the Master page (`/api/password`), a refused action, the daily price-feed login, backup / Excel downloads and
  looking at a user (reading addresses). Answered by the new lines (can come off the Waiting list): "say WHAT
  changed (amount, setting old / new, which switch, freeze vs password reset)". Partly answered: "keep a deleted
  user's coin history": the record keeps his creation line with the starting coins, every coins-added / removed
  line with the balance before and after and the note, and the balance at deletion (not his trades or ledger).
  Still open: lines for Master logins, for backup / Excel downloads, for the Master's own password change, the
  daily price-feed login and a refused action.
- C3: held: login name, display name, password hash, two-step secret, balance, orders, trades, positions, ledger,
  watchlist, weekly / day-start records, pop-up texts, access switches; Master name and address in the activity
  record; no e-mail, phone or address. One user's 21 screens and Excel hold nothing of another (marks planted in
  name, coins note, message); asking by another account's number gives nothing; his socket hears nothing of the
  other's coins, order, message or square-off. Deleted user: no row in any table keyed by account, on none of 14
  Master screens and Excel files, login dead. **What is kept: the activity record** (8 lines in the test: created
  with coins, coins added with note, message title, square-off, access switch, deleted with balance) under his
  login name and display name. Only reported (the owner wished the coin history kept).
- C4: commission shown before the order = the Master's setting = charged on the trade, by hand, in seven markets
  with unusual rates (14 checks); the week's commission on the user's P&L = the sum of his trades. No provider name
  on 18 visitor addresses, 34 user addresses, refusal messages and the user's Excel, with one remark: the
  price-feed login's return address is itself named after the broker's product and sends a visitor who types it to
  `/admin?kite=failed…` (the address is fixed at the broker; nothing links to it). Nothing promises profit. The
  app still does not state plainly that trading is in coins (already on the Waiting list; the install description
  says "trading simulator").
- Whether the business model, the settlement of coins, the use of exchange prices and the tax treatment are within
  the law is for the owner's lawyer and accountant; nothing here is a legal opinion.

#### Release
- Independent reviewer (fresh, saw only the diff against the live code, the rules, D and the list of what each
  change claims): **approved, no item held** (26 items). His closest call: the bought option recognised by its
  symbol while the contract list is not loaded (it changes Available Balance / maintenance at night and at the
  weekend to the daytime figure; approved because the owner's rule itself is unchanged, nothing is stored, and the
  only direction is fewer wrongful square-offs).
- Answered the same night (checks only): the "counted in two weeks" daily check now counts trading lines only (coins
  moved by the Master in that second would have failed it for a week); the Master-page check no longer prints the
  matched provider word in its failure text.
- Remarks kept for later: `remember_marks` caps the kept closing price of EVERY open position at the other side of
  the book (options and crypto too), so a long with no bid at the close can be valued lower over the weekend than
  before; in `_settle_expired` the cap is applied against whatever book is in memory up to a minute after expiry
  (apply it to the last-trade fallback only); a feed that stays down until the next day still settles at the kept
  last price; a position waiting to be settled writes one error line and nothing more (a line on Site health
  "expired, waiting for a price" would help); the daily check "nothing booked in the finished week dated after its
  cut-off" will FAIL on the live site until the next cut-off if the fault already happened last Sunday (a true
  report of a past event: adjust nothing); `_offline_auto` and `_one_sided` flip a feed flag / plant a price in
  memory for one function call (restored in `finally`), a looser reading of "only through the test accounts";
  "Less than one lot is on offer" is also shown on a SELL; `.bad` backups are never pruned; two backup downloads
  in the same minute share one temporary file name; the shut-market card freezes only after the positions list
  was read again after the close; a login that queues eight reports waits behind them itself.
- Coordinator's own changes after the merge: the activity-record browser check reads the Master's own two-step
  line (another block sets up a second Master with markup in his name); the browser check's time limit in run.sh
  400 → 600 s (it now runs about 330 s); the daily check "the same sellers cannot be taken twice" failed once on
  the merged code (Currency, 98 lots): a new book had arrived between its two orders; it now also needs the book
  unchanged AFTER the second order, otherwise the "two orders together stay within what was offered" form is used.
- From 3:30 am IST on a Saturday the simulated Global contracts are shut by the real clock: the plain run then has
  284 checks instead of 316 (Global only "market is closed: refused"); `FAKE_OPEN=1` keeps them open.

##### Held patches of 21 Nov 2026 (not on main; say "apply the held patch …" to have one built and tested again)
`held_opening_valuation` (Price): in `engine.value_price`, when `p.last_mark` is set and the contract's session has
opened but `engine.session_price(ins)` is still false, return `p.last_mark`; same guard in `weekly.remember_marks`
so the kept price is not overwritten in those seconds; weekly_sim checks "opening valuation: …".
`held_coins_whole_paise` (Accounts): `main.admin_coins` rounds the typed amount to whole paise once, before the
balance and the ledger line are written (250000.335 was booked as .33 in the ledger and .34 on the balance).

### 2026-11-20 (officers' nightly audit) — two no-login loopholes that stopped the site, one free-coins loophole (old order book), five other loopholes / rule gaps and seventeen faults, all live tonight
Self-test at the start: safety check 289 / 0, browser check 227 / 0, weekly simulation 6653 / 0, no server error.
On tonight's code: safety check 296 / 0, browser check 243 / 0, weekly simulation 6681 / 0, no server error
(run again before the push; see Release). The officers worked side by side, each on its own private copy.

#### Technology
- Fresh copy starts with no server error; `/healthz` 200; Site health: all eight jobs running, backup opened and
  passed its check. Alarm of the night: **disk low** forced in-process (1.2% free): one Telegram line in twenty
  rounds, none while there is room, told again when low again.
- Forced restart in the middle of trading (six accounts ordering without pause, `kill -9`): 927 answered orders all
  in the books, each with exactly one trade, none doubled, ledger = balance for every account, integrity check and
  foreign keys clean, a user's login still works. An error written before the restart is on the health page after it.
- Load, 100 users for 60 s on a fresh copy: LOAD RESULT OK, no server error; screens 13 ms, orders 24 ms median
  (last night 31 / 57–69: not slower). Safety check after the load 296 / 0.
- Data: backup holds all 11 tables and all 115 accounts with the same row counts and passes the integrity check; 20
  planted old backups pruned to 14, the newest kept; the encrypted copy opens with its password and with no other
  (wrong case / empty refused), nothing readable in it; passwords are hashes. Largest tables: ledger, orders /
  trades, shadow_fills, positions. Nothing is pruned (unchanged).
- Deploy risk: no new package, no new environment variable, no database change. The stored list of logged-out
  logins changes its form (`logout_<number>`): proven by starting tonight's code on a database made by
  yesterday's code: starts clean, balances identical, a logged-out login stays dead, a login made under yesterday's
  code still works and can be logged out, a carried position is kept exactly. (A roll-back to older code would not
  read the new form: logged-out logins would work again until the next release.)
- First job of the night (a past fix without its own check): the refused price-feed login and the errors kept
  through a restart (both 19 Nov) had none: ten checks added to `weekly_sim.py` ("feed login: …", "site health: …").
- Known weaknesses (`pip-audit`): the same three reports as last night in the one library the price-feed client
  pins (server side only, not used that way); nothing new. Repository and its 276 commits: no real secret.
- Seen, not changed: errors from the ten minutes before a restart are read back, so the "5 errors in 10 minutes"
  alarm can be sent once more after a restart.

#### Security
- **LOOPHOLE (no login needed, stops the site), FIXED, live: slow request bodies.** 80 requests from "different
  addresses" that announce a body and send nothing took every shared turn: no visitor or user was answered for as
  long as they were held (65 s measured). *Fix (main.py `_Turnstile._read_body`):* the body is read first, on the
  sender's own turn, and has 10 s to arrive (then 408). After: visitor 17–25 ms, user 6–8 ms.
- **LOOPHOLE (no login needed, stops the site), FIXED, live: price-socket floods.** Four visitor connections sending
  pings without pause froze the site (single waits of 8 to 23 s). *Fix (main.py `_WsPace`):* a connection has an
  allowance (120 messages, 10 a second more; long contract lists count for more); beyond it only its own messages
  wait. After: worst 100 ms.
- **LOOPHOLE (no login needed, changes stored data), FIXED, live: the price-feed login return address answered
  anybody.** Each visitor call was sent on to the broker under the site's key and written as a server error (30
  calls = 30 errors and the owner's alarm); a code the broker accepts would have replaced the site's stored
  price-feed login (not provable here). *Fix (main.py `kite_callback`, `kite_login`):* it lets through a browser
  with the Master's login, or the return of a login a Master started with the button in the last ten minutes
  (added after the release review: the return may arrive on another host name and then carries no login).
  Anyone else is sent to the Master page with a message; nothing is sent on, nothing logged.
- **LOOPHOLE, FIXED, live: the 41st log-out brought the first one back.** *Fix (auth.py `_ended_state`):* each
  logged-out login is kept until it would have run out anyway (up to 2,000 per account).
- **RULE BYPASS, FIXED, live: the exchange position limit with resting orders** (sweep row 49): four resting buys of
  200 on a contract with a limit of 250 left a position of 800 (full margin, no coins gained). *Fix (engine.py
  `_still_allowed`):* checked again at the fill; what fits is filled, the rest dropped.
- **FAULT, FIXED, live: a position of more than 500 lots could not be closed** by Exit or the Master's square-off
  ("Enter a number of lots between 1 and 500"); the Master's square-off also failed on an index position above the
  freeze quantity. Now sent in slices (`engine.max_lots`, `close_position`, `admin_squareoff`). With a flat fee per
  order each slice pays it, as when splitting by hand.
- **FIXED, live: `/docs`, `/redoc`, `/openapi.json` answered a visitor** with every address of the site. Now 404.
- **Latent, FIXED, live (row 39): fills while the rupee conversion rate is missing** booked a loss of 0.00 and
  opened positions with no margin (in-process, rate taken away by hand). `engine.rupee_known`: resting orders and
  automatic closes wait for the rate.
- No hole: the 50x cap (16 leverage values on six contracts, flips, adds, sold crypto option, every way a contract
  is built: lowest margin 1.9998%); the errors file (junk input writes no error line; 24,000 errors from four
  threads across the rewrite: no broken line; planted markup shown as text); 640 limit orders at once: exactly 500
  rest; a user's text never reaches a reason on the Master's screen.
- Sweep rows run (13): 21 MCX intraday at square-off time and the close; 26 Currency last day after 12:30; 31
  leverage 1x then 50x; 32 crypto options delisted before expiry (three buys still filled at the old top of book
  for 3–20 s: only if the exchange stops quoting early; open idea); 34 crypto carried over a cut-off (difference
  0.00); 39; 42 Global resting orders across a shut contract; 48 options-only-until-flat; 49; 51 (see Price);
  15, 27, 47 switched-off segments. Every market by hand (NSE, BSE, MCX, Currency, Crypto, Forex, Global):
  nonsense lots, limit far above the market, Exit x6, 12 buys at once, three full-size limit exits at once, buying
  past the book: all held, ledger = coins.
- No-login sweep: 93 addresses, five methods, as visitor and as user: only public pages, login, logout, `/healthz`
  and the public home / pulse / maintenance / underlyings / futures data answer (plus the three pages above, now
  shut). Wrong passwords lock a name after 5 tries and an address after 20; same message for unknown user and wrong
  password; cookie HttpOnly, SameSite, Secure over https; no framing; two-step cannot be skipped; dead logins stay
  dead; a visitor's socket gets futures prices only.

#### Accounts
- Twelve accounts (all seven markets, 11 carried positions, sold options, no trades, brand new, frozen, segment off,
  two auto-squared-off, old-leverage, two real deletes), prices standing still: database, Master row, dashboard in
  four periods, Weekly Settlement, Performance, Shadow Book, the user's own figures and every Excel file: about
  18,400 comparisons in nine states (before / after the cut-off, markets shut, feeds off, weekend clock, with
  expiry settlements): no real mismatch. Real browser: Master page 218 / 0, user app 78 / 0.
- The 50x cap on a database made by the code before it: 51 checks, 0 differences: old 200x / 500x positions keep
  their margin to the paisa, new lots take 2%, a partial exit releases in proportion, a flip opens at 2%, a limit
  order resting since before fills at 2%, labels equal value / margin everywhere.
- Commission by hand (futures 0.041%, options 0.13%, flat 9, crypto 0.052%, forex 0.0073%, auto square-off 37 /
  0.08%): 42 fills in all markets agree with trade, ledger and estimate. Coins added / removed: one line each. After
  the cut-off coins back to Allocated (10 of 10). A deleted account leaves 19 totals by exactly its figures.
- **FAULT, FIXED, live: Master Settings still said "0.5% = 200x" beside the crypto margin.** Now says 2% / 50x; Save
  leaves the stored figure unchanged (`min_margin_pct` is display only).
- Seen, not a fault: on the private copy a test cut-off in mid-week makes the dashboard "Weekly" leave out the
  week-close valuation (cannot happen with the real Sunday cut-off unless it runs late into Monday).

#### Price
- P1 (all seven markets, in-process, hours enforced): market orders at the exit side with a last trade planted 3%
  away; limits never better than the book; refused at the weekend, at night, on the 24 Nov holiday, in the opening
  second. P3, P4 re-proved, and **stock futures exercised**: RELIANCE settled at the cash price 1,287.35 (stale last
  trade 1,340); a cash print 9% away is ignored. P5: one rupee factor per contract on every screen, kept through 10 s
  of silence. Last night's fixes re-proved after a restart with the forex broker unreachable. P2 only in-process.
- P6, state of the night: **slow**. Every feed stamps the arrival time, so a late but steady feed looks fresh.
- **LOOPHOLE (free coins), FIXED, live: an order book that stops arriving kept filling orders under a fresh price**
  (crypto perpetuals, Forex, Global: book and price come in separate messages). 60 s without book messages, market
  1% higher: BTC +143,914 coins, EURUSD +313,618. *Fix (feed/delta.py, feed/ctrader.py `_handle`):* a book not
  renewed for 8 s is replaced by the quote the price message carries (or dropped) until the next book message.
  After: −6,266 / −1,677. A user cannot cause it. Watch on live: if the crypto exchange sends an unchanged book
  less often than every 8 s for a quiet perpetual, big orders there meet only the top quote; raise the 8 s then.
- **FAULT, FIXED, live: a Forex / Global contract the broker sends no ladder for was filled at its first quote for
  good.** Same change.
- **LOOPHOLE / FAULT, FIXED, live (row 51, open idea): in the opening second the automatic closes and resting
  orders acted on the last session's book.** A short account had a NIFTY lot sold on Monday 9:15:00 at Friday's
  price (49,211 coins worse than the real opening); a margin call closed 315 Currency lots at Friday's price
  (263,541 coins taken); a resting buy was filled against an old book (+26,993). *Fix (`engine.session_price` in
  `_process_pending`, `_force_close`, `_square_off_shortfall`, `_liquidate`):* they wait for the first price of the
  session, as users' orders do. Side effect: a contract with no price yet today is not auto-closed until its
  first tick; another position is closed first. Sign on live: system orders in the first 2 s after an opening.
- Wording: Exit with the contract list missing; "Forex" / "Crypto" instead of FOREX / CRYPTO in the shut message.
- Known left-over, unchanged: a whole-feed silence under 8 s (3–7 s with a 1% jump: +0.9–1.0% of position value).
  New open: ONE contract silent while its feed delivers (BTC alone 240 s: +143,914): limit is the 5-minute rule.

#### UI
- N2: the 50x ticket (buttons, Custom box, margin line, labels) at 360 / 412 / 820 / 1440; Site health error groups
  with none / one / 308 / very long / markup errors, kept through three restarts; the price-feed card in seven
  stubbed states (login button visible in all 21 renders): all do what they say.
- About 330 screenshots, 150 read closely (tonight: Master Shadow Book, Performance, dashboard filters on a phone;
  user Market, option chain, tickets, Order Book, P&L, Account, Pulse), light and dark; buttons pressed.
- FAULTS FIXED, live: Pulse showed risers under "Top losers" and the reverse when fewer than ten of a kind (seen
  daily in Indices, Crypto, Forex); My P&L "Realised −188 / P&L −187" with nothing open; Pulse figures overlapping
  on a phone; option chain (Greeks) cut off at 360; Master card labels cut with "…"; two messages on top of each
  other.

#### User experience
- U1: brand-new user on a phone, 27 steps from first login to logging in again: 0.06–0.93 s each.
- U3 (weekly settlement, shortfall, liquidation, made to happen for real): each once, closable, right user only.
- FAULTS FIXED, live: the liquidation pop-up gave a dollar price with the rupee sign ("BTCUSD at ₹73,909.50");
  the shortfall after the weekly settlement was told twice with two figures and the red bar contradicted the
  pop-up; a waiting pop-up appeared 5.5 s after opening (now 0.4 s); a user frozen while using the app landed on
  the login screen without a word; a badly written date crashed the report addresses (now a plain 400).
- Reworded (wording only): fractional lots; "Unknown or non-tradable instrument"; exit with prices offline.

#### Compliance (housekeeping, not a legal opinion)
- C1 (two-step enforced, in-process): 28 checks held; 55 Master addresses refused to a user and a visitor; no
  password, login or secret in the server log, the backup or the new errors file (message only, never the
  exception text). The errors file is Master only, not in any backup; it can hold a login name for 7 days.
- C2: 26 Master actions each leave a line. None for: the Master's own password change, the daily price-feed login,
  a refused action (Waiting).
- C3: off-server copy opens with its password only; one user's socket and files hold nothing of another; deleted
  accounts are in no table or file.
- C4: charges match the settings; **FIXED, live: three comments in the user page's source named a price provider.**
  No provider name on 39 user / visitor addresses. The Master page file (readable without login, no data) names
  them in its text (Waiting).

#### Risk (all with the 50x cap; 1,000,000 coins, 80% used)
- R1: warning → shortfall message → square-off on a slide; only the lots needed, worst loser first, one charge
  per system order. Net Balance after a 10% gap (last night in brackets): NSE +451,756; BSE +359,116; MCX +357,326;
  Currency −1,676,652; **Crypto −3,033,760 (−15,134,681); Forex −2,995,395 (−39,024,556); Global −2,997,462
  (−16,848,881)**. Below zero now only on a gap above about 2.5% (Crypto / Forex / Global) or 3.7% (Currency).
- R2: old 200x / 500x positions keep their margin and last night's risk until closed; adding is at 50x. After the
  weekly cut-off a crypto account that re-used a realised profit held 86 times its coins inside the grace time.
- R3: largest position for 5,000,000 coins: NIFTY 22 lots (40 M), USDINR 1,953 lots (165 M), BTC 33,046 lots (247 M;
  was 937 M), EURUSD 2,360 lots (249 M; was 2.5 billion), US500 250 lots. All coins gone at a move of 12% (NSE /
  BSE), 8–12% (MCX), 3% (Currency), 2% (Crypto, Forex; was 0.5% / 0.2%).

#### Release
- Independent reviewer (fresh, saw only the diff, the rules and D): 18 of 19 items approved; **one held**: the
  price-feed login return address needing the Master's login could have broken tomorrow morning's login if the
  return arrives on another host name than the one the Master is logged in on. *Answered the same night:* the
  return of a login started with the button is let through for ten minutes without the cookie (tested in-process:
  visitor refused, Master-started return accepted once, refused after ten minutes); full self-test run again.
- Remarks kept for later: the top-quote stand-in for a quiet crypto book (see Price); in the opening seconds the
  shortfall is judged partly on last session's marks; a trimmed order (position limit) carries no reason text;
  `_doors` compares the global error count (a stray error in that instant would fail it); new sentences reach
  users (red bar in the grace time, "Nothing is up / down here right now", the longer refusals).


### 2026-11-19 (officers' nightly audit, first night in this form) — one account-takeover loophole, four other loopholes and eleven faults, all live tonight
Self-test at the start: safety check 279 / 0, browser check 217 / 0, weekly simulation 6644 / 0, no server error.
On tonight's code, twice: safety check 286 / 0, browser check 227 / 0, weekly simulation 6653 / 0, no server error.
(The officers worked side by side, each on its own private copy; the results were merged and tested together.)

#### Technology
- Fresh copy starts with no server error; `/healthz` 200; Site health: all eight jobs running, backup opened and
  passed its check. Alarm of the night (rotation: job stopped → disk low → backup bad → domain renewal): **job
  stopped** forced in-process (square-off job silent for 500 s): Telegram line sent once, `/healthz` 503.
- Forced restart in the middle of trading (six accounts ordering without pause, `kill -9`): back in 11 s; 437 answered
  orders all in the books, none doubled (439 filled orders, each with exactly one trade), ledger = balance for every
  account, integrity check and foreign keys clean.
- Load, 100 users for 60 s on a fresh copy: LOAD RESULT OK, no server error. Yesterday's code: screens 30–51 ms
  median, orders 43–84 ms. Tonight's code: screens 31–32 ms, orders 57–69 ms (one run of 154 / 224 ms was the
  machine, not the code: repeated three times alternating with yesterday's code). The median on this machine swings
  by a factor of two from run to run; compare several runs before calling it slower.
- Data: a backup taken in the middle of trading holds every table and all 109 accounts and passes the integrity
  check; 20 planted old backups pruned to 14, the newest kept; the encrypted copy opens with its password and with
  no other (wrong / empty: refused); passwords are hashes in the database and the backup. Fastest-growing tables:
  ledger, then orders / trades, shadow_fills; day_snaps grows by one row per account per day. Nothing is pruned.
- Deploy risk: no new package, no new environment variable. One database change tonight (`positions.last_vf`,
  nullable, added at start-up): proven by starting tonight's code on a database made by yesterday's code (109
  accounts, 560 positions): starts clean, column added, a login made under yesterday's code still works.
- Known weaknesses (`pip-audit`): three reports, all in one library that the price-feed client pins to an old
  version; all three concern its use as a web-socket SERVER (redirect header; message size limit), which the site
  never does. It cannot be upgraded on its own (the client pins it). Not a finding; re-check when the client moves.
- Repository and history searched for real passwords, tokens, keys: none.
- Seen by the UI officer, not changed: Site health "Server errors" and the "5 errors in 10 minutes" alarm do not
  count a request that crashes (only lines the site's own code logs). Counting them would make the known
  junk-input "500"s raise alarms; listed under Waiting.

#### Security
- **LOOPHOLE (account takeover), FIXED, live: a deleted account's login worked on the next account created.** A login
  is a signed account number, and the database hands a deleted account's number out again. Proven over the API (the
  deleted user's login answered as the newcomer) and in-process with two-step login enforced: a deleted trainee's
  old login became the second Master login created next, set up its own two-step code and created an account with
  99,999,999 coins. *Fix (auth.py `session_current`, `make_token`):* a login older than its account is refused. It
  needed the Master to delete the newest account and create another while the old login was under 30 days old.
  Whether it was used cannot be told from the books; a sign would be a Master login nobody recognises.
- **WEAKNESS, FIXED, live: "Log out" did not end the login** (a copy worked for 30 days). Now recorded as ended
  (`logout_<number>`, last 40) and refused, on the price socket too.
- **LOOPHOLE (no login needed, breaks the site), FIXED, live: oversized input.** One 200 MB request took 560 MB of
  memory; megabyte-long login names stayed in memory; four visitor sockets sending 9 MB messages slowed everyone.
  Now: requests over 1 MB refused, a login name over 64 letters that belongs to no account is not counted, a socket
  message over 64 KB ends that connection.
- **LOOPHOLE (breaks the site for others), FIXED, live: no limit on pending orders** (open idea of 18 Nov, measured):
  one account with 4,650 resting orders that kept sending more made other users' clicks take 0.4–2.7 s. Now 500
  pending orders per account (`engine.MAX_RESTING_ORDERS`); market orders and Exit are not counted. After: 30–170 ms.
- **FAULT, FIXED, live: text typed by the Master ran as script** (display name on four Master tables, coin note on
  the user's Ledger). Now shown as text.
- Tried, no hole: 80 orders at once at the 200-contract limit; a weekly cut-off in the middle of 96 market orders
  (NSE, Currency, Crypto); resting stop and limit across a silent feed and a 1% gap (Crypto, Forex, Global); deleting
  an account with positions and resting orders; a first-login account before its password change; frozen account on
  BSE; three stop-loss sells opening short NIFTY options; intraday on MCX with an oversized stop and a flip.
- Old attacks by hand in all seven markets (NSE, BSE, MCX, Currency, Crypto, Forex, Global): zero / negative / huge
  lots, order bigger than the book, Exit x6, buy limit above the market: all held.
- No-login sweep: 98 addresses, five methods each, as visitor and as user: only public pages, login, logout,
  `/healthz` and the public home / pulse / maintenance / underlyings data answer a visitor. Wrong passwords lock a
  name after 5 tries; same message for unknown user and wrong password; cookie HttpOnly, SameSite, Secure over
  https; no framing; two-step cannot be skipped; a password change kills older logins; a visitor's socket gets
  public prices only.
- Sweep matrix started (below): 13 rows run tonight.

#### Accounts
- Eight accounts (seven markets with 8 carried positions and trades after the cut-off; sold option; no trades; brand
  new; frozen; segment off; two auto-squared-off) plus three deleted ones, prices standing still: Master row,
  dashboard in four periods, Weekly Settlement running and final, Performance, Shadow Book, the user's own figures
  and every Excel file (user and Master; this week, last week, all time), and the database: 844 comparisons, 0
  mismatches after the fix below; again with NSE / BSE / MCX / Currency shut: 844 / 0.
- Commission by hand after setting unusual rates (futures 0.037%, options 0.11%, flat fee 7, crypto 0.045%, forex
  0.0061%, auto square-off 33 flat / 0.07% crypto): nine trades in all markets agree with trade record, ledger and
  the estimate before the order. Coins added / removed: one ledger line each, Allocated follows everywhere; after
  the cut-off coins went back to Allocated. Frozen account stays in totals, marked; a deleted account leaves every
  total by exactly its figures.
- **FAULT, FIXED, live: after the Master deleted the account that made the newest trade, every NSE / BSE / MCX order
  of every user failed ("500")** until a crypto / forex / currency trade used the number up: the deleted account's
  Shadow Book line stayed behind and collided with the next trade's number. Reachable since 18 Nov (Delete works
  again). *Fix:* the lines go with the account; a leftover line is replaced. Nothing was half-booked.
- **FAULT, FIXED, live: the line above the Ledger Statement (Excel) did not add up after a cut-off with carried
  positions** (weekly valuation counted under Realised and again under Unrealised). Realised there = closed trades.
- The existing check "all-time Excel Net = the Master's figure" could fail when prices moved between its two
  readings; it now reads the Master's figure before and after.

#### Price
- P1 fills in all seven markets: market orders at the live exit side, a limit never better than the book, refused
  while shut, on a holiday (24 Nov), at a weekend, in a Global contract's break and in the opening second. P2: with
  hours enforced and two restarts, every shut position sits on its closing price on every screen and in Excel, P&L
  identical 25 s apart and after a restart. P3: carried at the week-close price, original average kept. P4
  (in-process, stale last trades planted): currency at the spot rate, NIFTY / SENSEX futures at the index, crude
  future at the exit side of the book, crude option against the middle of the future's book, BTC option at its own
  time; expired contracts refuse orders. P5: one rupee factor per contract on ticket, user and Master screens;
  remembered through 12 s of silence.
- P6, state of the night (rotation: disconnected → silent → reconnecting → **contract list not loaded**): two faults.
- **FAULT (takes coins), FIXED, live: a crypto or forex position whose contract is missing from the list was valued
  as if one point were one rupee.** After a restart while the crypto exchange could not be reached, a BTC loss of
  26,938 showed as 237,481, Available Balance went below zero and the account's NIFTY future was squared off with
  the charge; the weekly cut-off would have booked it. *Fix:* `positions.last_vf` (kept once a minute),
  `engine.pvf(p)`; unknown = not valued, left unpriced at the cut-off; the crypto list is retried every minute while
  empty. With the contract listed every figure is worked out exactly as before.
- **FAULT (wrong payout), FIXED, live: a contract reaching expiry while its exchange's contract list is not loaded
  (no price-feed login yet that day) was settled at the previous day's close.** Now it waits for the list (one error
  line in Site health). If the login only happens the next day it still settles at the last price seen.
- Not exercised: stock futures at the cash price (simulation only).

#### UI
- N2: the new Master Settings list of waiting pop-ups and the error list (c8978fd) used for real at 1440, 820, 412
  and 360 wide with none / one / many / day-old pop-ups and long texts: does what it says.
- Every Master tab and user screen at 1440 and 412, prices live and markets shut; closely: Master Settings, Users
  table and user panel on a phone, Weekly Settlement on a phone; user Positions (carried), Ledger, Watchlist,
  search, pop-ups, sheets, install banner; 360 and 820; light and dark; every button on them pressed.
- FAULTS FIXED, live: Master user panel on a phone hid "Delete" and the close button off the right edge; a long
  error text ran off the Site health card; on a 360-wide phone a watchlist name ran under its price; in the light
  theme a changing price flashed white on pale; three close buttons enlarged to 36 px.
- Seen, not changed (design): see "Waiting for the owner".

#### User experience
- U1: brand-new user on a phone, every step from first login to logging in again: 0.1–2.1 s each, none over 3 s.
- U2 refusals reworded (wording only): "NFO market is closed" → "The NSE market is closed right now — it opens again
  today at 9:15 am"; "lots must be 1..500" → "Enter a number of lots between 1 and 500"; "limit_price required" /
  "trigger_price required" → "Enter a limit price for a Limit order" / "Enter a trigger price for a Stop-loss
  order"; "Order not open" → "This order is no longer open — it was already filled or cancelled"; "No remaining
  counterparty quantity…" → "Nothing left to buy at the moment — the offers on the screen have already been taken;
  wait a moment for new ones". Clear as they are: feed down, not enough coins, segment not activated, freeze
  quantity, too many orders, leverage, price band, frozen account.
- Dead ends closed: tapping BUY on an index itself now explains it cannot be traded and where to go; a search with
  no match says so.
- **FAULT, FIXED, live: a message that arrived while a pop-up was open was cleared unseen** by OK (a square-off
  notice could be lost so). OK now clears only what that pop-up showed.
- U3: Master's message pop-up once, right user only; install banner wording for both phones reads well; there is no
  pop-up when the Master changes trading access (listed under Waiting).

#### Compliance (housekeeping, not a legal opinion)
- C1: a user never reaches a Master address; the two-step login cannot be skipped (password alone gives a 5-minute
  pre-login refused everywhere); a second Master login behaves the same and his actions are recorded under his name;
  no password or two-step secret in the server log or activity record. The two-step secret is stored readable in
  the database and on-server backups (the off-server copy is encrypted).
- C2: every changing Master action leaves a line (who, when, from where, which address). None for: backup download,
  Excel downloads, looking at a user, Master logins. The line never says WHAT changed (amount, setting and old / new
  value, which switch; freeze and password reset read the same). A deleted account's coin history goes with it.
- **FAULT, FIXED, live: the activity list named the wrong user** for lines about a deleted account whose number was
  given out again. Now "account since deleted".
- C3: held: username, display name, password hash, two-step secret, balance, orders, trades, positions, ledger,
  watchlist, weekly / day-start records, pop-up texts, access switches, Master name and address in the activity
  record. No e-mail, phone or address. One user's data never in another's screens, files or socket. A deleted user
  is gone from every table keyed by account.
- **FAULT, FIXED, live: the full price-feed status (provider name, broker account number, diagnostics) went to every
  user's browser and to visitors without login.** No screen showed it. Now Master only.
- C4: charges before the order and in P&L match the Master's settings; no provider name on a user screen; nothing
  promises profit. The app shows amounts with the rupee sign and does not state plainly that trading is in coins;
  no terms, risk note or privacy note exist (Waiting).

#### Risk
- R1 (in-process, 1,000,000 coins, 80% used): on a slide the order is warning → shortfall message → square-off; on
  a gap the warning is skipped; only the lots needed (NIFTY 10% gap: 1 of 3), worst loser first, one charge per
  system order (a slide makes several orders). Bought options never go below zero.
- Net Balance after a 10% gap against the position (10 lakh coins): NSE +450,628; BSE +356,707; MCX +357,326;
  Currency −1,672,882; Crypto (200x) −15,134,681; Global (500x) −16,848,881; Forex (500x) −39,024,556. Smaller gaps:
  Forex 0.5% → −1,034,629; Crypto 1% → −744,986; Global 1% → −796,593; Currency 5% → −342,573.
- R2: thin book: one lot per pass, one charge each; stop-loss in a gap fills at the new bid; a market that opens 10%
  lower closes 1 of 3 lots at the first price; shortfall after the cut-off (Sunday warning, Monday 9:15, noon) holds.
- R3: largest position for 5,000,000 coins: NIFTY 22 lots (40M), crude 71 lots, USDINR 1,965 lots (166M), BTC 125,000
  lots (937M, position limit), EURUSD 23,654 lots (2.5 billion), US500 250 lots (limit). All coins gone at a move of
  12% (NSE / BSE), 8–16% (MCX), 3% (Currency), 0.5% (Crypto), 0.2% (Forex / Global). Many accounts on one side change
  nothing for others except sharing the visible quantity of a thin book.
- Also seen (Accounts): an account squared off far below zero is back at its Allocated coins after the weekly
  cut-off (by design).

#### Release
- Independent reviewer (fresh, saw only the diff, the rules and D): **approved, nothing held.** Three points:
  (1) the two price fixes change figures only when a contract list is missing, and the 500-pending-orders limit is
  a new limit: the owner is told in the report; (2) an account with a login name over 64 letters would have been
  locked out by the oversized-name rule: changed so that only names belonging to no account are turned away;
  (3) the new "kept factor" books check could have failed in the first minute after a restart: it now waits five
  minutes. Remarks kept for later: order reasons on the user's own Order Book are not escaped (server text only);
  "Log out" remembers the last 40 per account; an expired position on an exchange whose list never loads waits.
- More than five normal-working checks were added tonight (ten browser checks, one books check) because the owner's
  rule of 18 Nov (every fix keeps its own check) outranks the nightly cap; each passed in three full runs.


### 2026-11-18 (nightly review) — one loophole fix (price socket) and four normal-working faults, all live tonight
PART 1, normal working
- Self-test at the start: safety check 275 / 0, weekly simulation 6644 / 0, no server error, but the browser check
  7 FAILED: every order on the first NIFTY future the search offered was refused "This contract has expired". That
  was fault 1 below (it shows on the private copy on a night when the server's calendar day is still Tuesday).
- FAULT 1, FIXED, live: **an expired contract stayed at the top of the search and of the futures list.** Both lists
  go by the server's own calendar day and keep a contract through its whole expiry day: from 3:30 pm on its last day
  (and until 5:30 am the next morning, when the server's day turns) the expired contract headed the list with a
  price that stood still, and every order on it was refused. *Fix (base.py `search(skip=)`, main.py `/api/search`,
  `/api/futures`):* a contract that `engine.expired` is not offered. Option-chain dates already did this.
- FAULT 2, FIXED, live: **the Master's "Delete" did nothing for any account that had been through a weekly cut-off.**
  The weekly record (week_settlements, since 13 Nov) blocked the delete in the database: the server answered "500",
  nothing was deleted, and the Master's screen showed no message at all. Since the first cut-off (15 Nov) that was
  every existing account. *Fix (main.py `admin_delete_user`, admin.html):* the account's weekly record goes with
  its trades and ledger, as the confirmation text says ("and all their history"); a delete that fails now says so.
  Other accounts' records are not touched (checked: the kept user's weeks, balance and positions identical).
- FAULT 3 (also a leak), FIXED, live: **a new account received a deleted account's leftovers.** The database hands the
  number of a deleted account out again when it was the newest one. Proven: user deleted, new user created: same
  number, and the newcomer was shown the pop-up message the Master had written to the deleted user; the deleted
  user's trading-access switches and day-start records were also still filed under the number. *Fix
  (`_forget_number`):* pop-ups, switches, grace flag and day-start records are dropped when an account is deleted
  AND when a new one is created (so leftovers of accounts deleted earlier cannot be inherited either). Never run for
  an account that exists. If an account was created right after deleting the newest one since 14 Nov, look at its
  trading-access switches once.
- FAULT 4, FIXED, live: **Site health card unreadable.** Name and value of each row ran together ("Databaseanswering",
  "Domain name limefx.invalid until 2027-11-09"): the row style existed only on the user page. Added to admin.html.
- Recent changes used for real: yesterday's fixes (user panel = row in all four periods for three users, checked in
  the browser with prices standing still; All Time Realised = closed trades; no "-₹0" on any screen; one login's 8
  turns and the first price of a session through the daily check); orders, Exit and Cancel in all seven markets;
  the Site health card; a carried position's exit note; a frozen account (screen logged out, order "Account
  inactive") and a switched-off segment (three segments, the right message each, the rest still trades).
- Screens: every Master tab and user screen at 1440 and 412 wide, with prices live and with every feed paused ("Price
  feed down" bar, figures standing still), for a user trading in all seven markets, a brand-new user and a frozen
  one. Studied most closely tonight: Performance, Shadow Book, Settings (site health, trading access, costs), the
  user panel's trading access; user Pulse, Watchlist, Market, order ticket, Order Book, P&L, Account, the weekly pop-up.
- Figures compared for three users with every feed paused (to the paisa): Master row, dashboard in four periods, user
  panel, Weekly Settlement running and final, Performance, Shadow Book totals, the user's own report / weekly /
  ledger / positions, and the Excel files (user and Master: all statements, P&L, ledger, order book; this week, last
  week, all time; Master summary and all-users file). They agree. (Weekly on the dashboard holds two weeks on the
  private copy, as noted on 17 Nov.)
- Seen, NOT changed, for the owner to decide: on **All Time** (dashboard, Performance, Excel) "Unrealised" is Net
  P&L + Commission − closed trades. After a carried position has been closed it still holds what that position was
  valued at when the earlier week closed, so it is not the P&L of what is open now (user with open positions worth
  −1,134 since entry: All Time Unrealised −872). Net P&L is right everywhere. Showing that part under Realised would
  change the meaning of Realised on Performance and in the Excel files, so it was left alone.
- Seen, not changed: the user's header "P&L today" is today's closed trades and commission plus the WHOLE open P&L,
  while the Master's Daily shows the day's move only; the Performance ranking table needs sideways scrolling on a
  1440 screen; a watchlist row without any price shows a lone "/" under the dash.

PART 2, the hunt
- LOOPHOLE (breaks the site for others), FIXED, live: **cancelled orders and closed positions kept their contracts on
  the price socket for good.** Every fill and every resting order added a stream for its contract that was never
  given back (until the next restart). The limits of 14 Nov covered refused orders only. Proven on the private copy:
  one account looked at 1,200 options over the live socket, rested a limit order far below the market on each and
  cancelled it (24 seconds, no coins used), did the same twice more: 2,655 contracts left streaming a minute and a
  half later with no order and no position on the account (the copy lists no more options). The broker's socket holds
  3,000; from 2,900 no screen gets prices for a contract that is not already streaming, from 2,980 orders on such
  contracts are refused, and it stays so until a restart. Honest trading leaked the same way, slowly.
  *Fix (engine.py `_pin` / `release_pins`):* the engine keeps a contract streaming once, and once a minute gives
  back every contract that no open position and no resting order needs (as its own price or as the underlying of
  an option). Same attack afterwards: 1,229 streams while the attacker looks, 29 a minute and a half after.
  *Second half (engine.py `MAX_OPEN_CONTRACTS`):* orders left resting need their streams, so the same could be done
  for a few coins of margin (and hundreds of resting orders slowed every order on the copy). One account may now
  hold positions or resting orders on at most 200 different contracts; the next one is refused with a plain message.
  Afterwards: 200 rest, 1,000 refused, 229 streams. Exits and orders on a contract already held are never counted.
  Nobody could gain coins from this. A sign that it was used would be "No live price" complaints from many users
  at once on a day with thousands of cancelled orders from one account.
- Checked by hand in all seven markets (NSE, BSE, MCX, Currency, Crypto, Forex, Global): zero / negative / huge lots,
  buy limit far above the market, a market order bigger than the visible book, Exit x6 (old attacks); a stop-loss
  bigger than the position followed by an exit and by a flip; ledger = balance and nothing left blocked after each.
  Thin options in NSE, BSE, MCX and Currency: a limit order for more lots than are offered at its price fills in
  parts (remainder order), never above the limit, reservation freed on cancel. Crypto, Forex, Global: 1x then the
  highest leverage, then selling one lot. All 58 Master addresses with every method as a user and as a visitor.
- Nothing in any account was changed. Self-test twice on tonight's code: 279 / 0, browser check 217 / 0, weekly
  simulation 0 failures, no server error.
- Daily check: three new checks (two attacks, one normal-working). Browser check: four new checks.


### 2026-11-17 (nightly review) — two loophole fixes and three display faults, all live tonight
PART 1, normal working
- Self-test at the start: 267 / 0, browser check 209 / 0, weekly simulation 0 failures, no server error.
- Recent changes used for real on the private copy: orders, Exit and Cancel after the capacity change of 16 Nov (they
  hand the database connection back while waiting): every proven attack by hand in all seven markets, Exit x6 with
  two market sales at the same instant, 300 requests at once (which is how the turnstile fault below was found);
  `/healthz` and the Site health card (every job running, backup opened and checked, domain line shows); period
  results of an account created today (Daily = Monthly = All Time, to the paisa); the carried bought option after
  a cut-off (margin = carried value, exit note in the Order Book); a frozen account and a switched-off segment
  (order refused with the right message, both show on the Master's screens); Excel files of three users (all
  statements, P&L, ledger, order book; this week, last week, all time) and the Master's files.
- Screens: every Master tab and user screen opened at 1440 and 412 wide, twice: with all markets open and with NSE /
  BSE / MCX / Currency shut (the copy started with exchange hours enforced at 1 am: closing price everywhere, "opens
  9:15 am" pills, figures standing still). Studied most closely tonight: Master dashboard with each filter, the user
  panel, Weekly Settlement, Settings / Site health; user Positions with carried positions, P&L, Ledger, order ticket.
- Figures compared for three users (one trading in six markets, one in three with a short option, one brand new):
  Master row, the four dashboard filters, Weekly Settlement running and final, Performance, Shadow Book, the user's
  own P&L / weekly / ledger, and every Excel file. They agree, apart from the three faults below. (On the private
  copy the test cut-off closes the week that is still running, so "this week" holds a finished and a running week;
  that cannot happen on the live site.)
- FAULT, FIXED, live: **the Master's user panel disagreed with the user's own row.** On Daily, Monthly and an earlier
  week the panel worked Unrealised and Net P&L out its own way (always the whole open P&L of the running week, or
  nothing for a finished week) while the row showed the result of the period. Proven with prices standing still:
  same user, same moment, Daily: row Net P&L +458, panel +175. *Fix (admin.html `refreshDetail`):* the panel takes
  its figures from the same calculation as the row (`pdRow`).
- FAULT, FIXED, live: **Master dashboard, All Time: "Realised" was not closed trades.** It also held what open
  positions were valued at when earlier weeks closed, so it disagreed with the Performance tab and every Excel file
  (user with one closed trade of +3.75: dashboard Realised +286, Performance and Excel +4). *Fix:* `/api/admin/users`
  also gives the closed trades since the beginning (`realised_closed`); All Time shows that as Realised and counts
  the week-close valuations with Unrealised, like Performance and Excel do. Net P&L is unchanged; the note under the
  dashboard says so. Nothing stored is touched.
- FAULT, FIXED, live: **"-₹0" in red.** A user with no closed trade this week saw "Realised -₹0" on his P&L tab (a
  stray 0.00000000001 from the arithmetic), and the Master summary Excel showed -0.00 in the same place. *Fix:* an
  amount that rounds to ₹0 carries no minus sign (both pages); the two figures are rounded to the paisa.
- Seen, not changed: a 500x forex position can read "501x" after the price has moved (the label is worked out from
  the current price); times on the user's screens follow the clock of his own device.

PART 2, the hunt
- LOOPHOLE (free coins), FIXED, live: **the first instant of a session was filled at the last session's book.**
  An order needs a price that is live and under five minutes old. But "old" was counted from when the price reached
  us, and the feed hands the last book out again to whoever starts looking at a contract (and to everybody after a
  reconnect), so shortly before the opening yesterday's closing book can look seconds old. Proven in-process (prices
  and clock set by hand; the closing book handed out ten seconds before the opening; the new session 1% higher): a
  buy at the opening second was filled at yesterday's closing offer and sold five seconds later at the new price:
  NSE +174,923 (ten NIFTY lots), BSE +152,584, MCX +54,668, Currency +19,179, Forex on Monday morning +125,982,
  a Global contract after its daily break +280,434. Crypto never closes. *Fix (engine.py `session_opened`, checked in
  `place_order`; ctrader.py `opened_at` for a Global contract's own timetable and holidays):* a price that reached us
  before the session opened (or in its first two seconds) is not a price of this session; the order is refused with
  "the market has just opened, try again in a second" until the session's first price has arrived. Same attacks
  afterwards: refused; the round trip costs commission only. What an honest user notices: an order in the first two
  seconds of a session, or on a contract that has not had a single price yet today, is asked to try again.
  Could not be checked from here: whether the real NSE feed really hands out a book with offers in it before the
  opening (it may hand out an empty one, and then nothing could be filled anyway). Nothing in the books can show
  whether anyone used it; a sign would be fills in the first second or two of a session far from the next prices.
- LOOPHOLE (breaks the site for others), FIXED, live: **one login could take every turn.** Since 16 Nov requests take
  turns, 80 at a time, first come first served. Proven on the private copy: one small account sent 300 Excel
  downloads at once; another user's next click was answered after 32 seconds (300 orders on contracts nobody watches:
  2 seconds on the copy, longer where a price takes longer to arrive). Kept up, that shuts the site for everybody.
  *Fix (main.py `_Turnstile`):* one login (a visitor: one address) is worked on 8 requests at a time; its other
  requests wait behind its own, not in everybody's queue; beyond 200 waiting it is told "too many requests" at once.
  Same flood afterwards: the other user is answered in 0.03 to 0.25 seconds.
- Checked by hand in all seven markets (NSE, BSE, MCX, Currency, Crypto, Forex, Global): zero / negative / huge lots,
  buy limit above the market, an order bigger than the visible book, Exit x6 together with two market sales, the same
  limit exit twice at the same instant, intraday / overnight mixing: all refused or filled at the market, nothing
  left blocked. Junk numbers and text into the watchlist, margin, chart, option chain, search, weekly, report and
  Excel addresses, and the Master's addresses as a user: refused; one of them (deleting a watchlist entry with an
  absurd number) answers "500" to the sender only.
- Nothing in any account was changed. Self-test twice on tonight's code: 275 / 0, browser check 213 / 0, weekly
  simulation 0 failures, no server error.
- Daily check: two new checks (see "Ideas already covered"). Browser check: four new checks.


### 2026-11-16 (nightly review) — three fixes live tonight (all about price-feed outages), one waiting on a branch
- LOOPHOLE (loss dodged at an old price), FIXED, live: **Exit worked while the NSE / BSE / MCX / Currency feed was
  down.** The order screen refuses while that feed is down ("Orders will be rejected until the feed is back up"), but
  the Exit button went straight to the engine, which only checked the crypto and forex feeds. A position was closed at
  the frozen book from before the outage (for up to five minutes). A user who sees elsewhere that the market has moved
  against him gets out at the old price; if it moved his way he waits. Proven over the API in all four markets (new
  order 400, Exit 200 FILLED at a price 4 s old). *Fix (engine.py `place_order`):* no order of any kind on a contract
  of the main feed while it is not connected. Same test afterwards: Exit refused in all four.
- LOOPHOLE (free coins), FIXED, live: **the instant a feed came back, orders were filled at the price from before the
  outage.** On a reconnect the feed is marked connected at once, but the prices in memory are as old as the outage until
  each contract's next tick (up to a second; up to five for crypto options). Proven on the private copy (feed switched
  off, simulated market moved 1%, feed switched on, order sent at once): Crypto +7,000, Forex +20,860, Global +35,832
  coins; NSE / BSE / MCX / Currency filled at a price 4 s old (the simulated NSE feed cannot move while it is off).
  *Fix:* `PriceFeed.restart_live` — on every (re)connect the feed's contracts stop counting as live until a new price
  arrives (Zerodha `_on_connect`, the simulated feed, Delta `_resync`, cTrader `_resync`); orders wait for it like on a
  contract nobody streams. A crypto perpetual gets its book and its last price in separate messages: the last-price
  message is not taken until the new book is in (`_stale_book`). Forex: the old ladder and the old quote ids are
  dropped, and nothing is published until both sides are new. Same attacks afterwards: −207 to −614 (costs only); a
  resting stop-loss across an outage fills at the new bid.
- LOOPHOLE (free coins), FIXED, live: **a crypto or forex feed that was connected but silent kept filling orders.**
  A stalled stream is noticed late (crypto: after 20–40 s; forex: never, there is no ping) and until then every order
  fills at the last price received. Proven (the pretend exchanges can now go mute: `/debug/mute`, `/debug/shift`):
  9.5 s of silence with the market 1% higher: Crypto +14,566, Forex +40,933, Global +70,786 coins.
  *Fix:* `quiet()` in both feeds: after 8 s without anything from the exchange (crypto) or without any price from the
  broker (forex / Global) orders are refused like on a feed that is down, and the first message after such a silence
  counts as a reconnect (prices wait for a new tick). `PT_FEED_QUIET_SECS` changes the 8 s. Afterwards: refused.
  What is left: a silence shorter than 8 s (3 s of silence with a 1% jump still filled at the old price in the test).
- A user cannot cause any of these three; he can only pounce when an outage happens (the feed status is on his
  screen). Whether somebody did cannot be told from the books: the fills look ordinary. A sign would be fills within
  seconds of a "prices are back" message, or an Exit during a "prices are DOWN" spell.
- RULE GAP, fix waiting on `security-fix/2026-11-16`: a bought option carried over the weekly cut-off at a profit can
  lose far more than the account holds without being stopped (see "Waiting for the owner").
- Checked by hand in all seven markets (NSE, BSE, MCX, Currency, Crypto, Forex, Global; Global opened with
  `FAKE_OPEN=1`): zero / negative / huge lots, buy limit far above the market, Exit x6, an order bigger than the visible
  book, 12 orders at once with coins for 3: all refused or filled at the market. Exit while the crypto / forex feed is
  down: refused (was already so).
- Nothing in any account was changed. Self-test 229 / 0 twice on main, weekly simulation 0 failures.
- Daily check: two new checks (see "Ideas already covered"); on yesterday's code they fail 11 times (exit in NSE, BSE,
  MCX, Currency; silent feed in Crypto and Forex; reconnect in five markets), on tonight's they pass twice.

### 2026-11-15 (nightly review) — three fixes, all live tonight
- RULE BYPASS, FIXED, live: **a switched-off segment could be traded through an exit that outgrew its position.**
  Trading access (14 Nov) is checked when an order is placed: in a segment that is off, only an order no bigger than
  the position (an exit) is accepted. A resting exit is not looked at again when it fills. Holding 3 lots: rest a limit
  exit of 2 lots and one of 3 lots (each is "no bigger than the position"); the first leaves 1 lot, the second then
  sells 3 and the account is 2 lots SHORT in a segment it may not trade. The same with a stop-loss of 3 lots followed
  by a market sale of 2. Proven over the API on NSE, BSE and Crypto (limit exits) and MCX (stop-loss): long 3 -> short 2;
  on MCX futures, Currency and Forex the bigger exit happened to fill first in the hand test, and Global was shut, but
  the new daily check fails on yesterday's code in NSE, BSE, MCX, Currency, Crypto and Forex alike (same code path).
  No coins gained (margin and commission are charged), but the Master's switch was bypassed, again and again if wanted.
  *Fix (engine.py, `_still_allowed`, called just before a resting LIMIT / SL order fills):* an order that would open new
  exposure is checked again; in a segment that is off an oversized exit is cut down to the position (it closes it and
  no more), any other opening order is cancelled. Orders in an activated segment and plain exits are not touched.
- RULE BYPASS, FIXED, live (same place): **a frozen account's resting order still filled and opened a position.**
  Proven: buy limit resting, Master freezes the account, two seconds later the order fills (1 lot BANKNIFTY). Now such
  an order is cancelled ("Cancelled — account frozen"); a frozen account's stop-loss / target still closes its position.
- LOOPHOLE (free coins), FIXED, live: **a commodity future was settled at a closing price up to a minute old.** Since
  14 Nov a future that settles at its order book (every MCX future; index / stock / currency futures when their
  underlying has no usable price) is settled at the "closing price" kept for the position, and that was refreshed only
  once a minute. A user who holds 1 lot and sees the market drop in the contract's last seconds adds at the new price
  and is settled at the old one. Proven in-process (prices and clock set by hand): crude 5999/6001, mark stored, price
  falls to 5959/5961 twenty seconds before the stop, 9 lots added at 5961, all settled at 5999: +32,927 coins; the same
  purchase by an account with no earlier position: −3,192. A short who simply held was settled 40 points too high.
  *Fix (weekly.py `closing_positions` / `remember_marks(only=…)`, main.py `weekly_loop`):* positions on a contract in its
  last three minutes get their closing price refreshed every second. Same attack afterwards: −7,073. Checked on a
  running copy (clock set to two minutes before an MCX expiry): the mark of the expiring contract is under a second
  old, other positions keep the once-a-minute pass. What is left: a closing price up to about one second old.
  No future has expired since the closing price was introduced (14 Nov, a Saturday), so nobody can have used this.
- Observation for the owner (design of 14 Nov, not changed): index, stock and currency futures are settled at the
  underlying, not at the contract's own book. If in the last seconds the underlying stands more than the commission
  (0.02%) above the contract's offer, buying the contract then is free money for the gap (in-process: 0.1% gap = +1,796
  on one NIFTY lot, 1% = +22,046; 0.02% = −4). On real prices the two meet at expiry, so this cannot be judged on
  simulated prices. The daily check now lists every expired future that was settled more than 0.1% away from its own
  closing price (a note, not an alarm); if that list ever fills up, settle at the contract's own book instead.
- Checked by hand in all seven markets (NSE, BSE, MCX, Currency, Crypto, Forex, Global): zero / negative / huge lots,
  buy limit far above the market, add / flip (market and limit) in a switched-off segment, Exit x6: all refused or
  filled at the market. Global is shut on the private copy at the weekend; the fake feed now takes `FAKE_OPEN=1`
  (every Global contract open all week) so it can be attacked on any night.
- Nothing in any account was changed. Nobody could gain coins from the two rule bypasses. A user in a switched-off
  segment may since 14 Nov (afternoon) hold a position opened by a limit or stop-loss exit bigger than what he held;
  only crypto and (for a few hours) forex were open in that time.
- Daily check: three new checks (see "Ideas already covered"); the two trading ones fail on yesterday's code in all
  six open markets and pass twice on tonight's. `weekly_sim.py` has all three as well (5103 checks, 0 failures).

### 2026-11-14 (nightly review) — two fixes live tonight, one waiting on a branch
- LOOPHOLE (breaks the site for others), FIXED, live: **one account could fill the price socket.** Since the frozen-price
  fix an order on a contract nobody streams starts streaming it; that happened before the order was even looked at, so
  nonsense orders (zero lots) did it too, and when the contract had no price in memory yet it was pinned for good. The
  per-account limit of 1,200 streams only applied to the live socket. Proven: one account sent 1,600 refused orders on
  1,600 different options in 15 s; streams went from 29 to 1,629 and were still there 40 s later. The live socket holds
  3,000; beyond that nobody gets prices for a new contract (orders refused "No live price yet") until a restart.
  *Fix (main.py):* a stream started for an order or a contract look-up is temporary (30 s) and counted per account, at
  most 25 at a time (`ORDER_STREAM_LIMIT`); none is started when the socket is nearly full (2,980); a refused order no
  longer leaves the engine's "retry" stream behind. The 26th order on an unwatched contract gets "Too many orders on
  contracts you are not viewing" (HTTP 429). The app always streams the contract on the order screen, so an honest
  order never needs one of these. After the fix: 1,573 of 1,600 refused, streams 35 -> 60 -> 35.
  (This also closes the open idea "looking up a contract subscribes it for good".)
- BUG / RULE BYPASS, FIXED, live: **a cancelled exit order filled anyway and flipped the position.** Two exit orders
  on the same position that become fillable on the same price tick (the same limit exit placed twice, or stop-loss and
  target together): the first closes the position and cancels the other, but the pass over the resting orders did not
  look at the status again and filled the cancelled one too, opening a position the other way round. Proven in all
  seven markets (long 1 lot -> short 1 lot). No coins gained (margin is checked, commission paid), but the rule "an exit
  never opens a new position" was bypassed and an honest user with stop-loss and target could be left short.
  *Fix (engine.py, `_process_pending`):* an order that is no longer OPEN is skipped.
- LOOPHOLE, FIXED, live since 14 Nov (owner's go-ahead): **weekly valuation at an old last trade.** With nobody quoting
  on the exit side at the cut-off (always so when the exchange is shut) a position was valued at the last trade, however
  old: a thin option bought at 3 with a last trade of 15 showed 30,000 spent as +119,994 for the week (in-process test,
  prices set by hand). *Fix:* `weekly.close_price` uses the last exit-side quote seen (`positions.last_mark`, no longer
  overwritten by a bare last trade unless the contract has traded since) and never values a long above the best offer
  or a short below the best bid. Same attack afterwards: −10,006. New `_books` check on it.
- 14 Nov, owner's request: no "prices are DOWN" alarm for a feed whose markets are all shut (weekend, holiday, night);
  it starts again one hour before the first of them opens, so the daily-login reminder still comes in time.
- Checked, no hole: weekly cut-off on the private copy (MCX, Currency, NSE option, BSE resting order, Forex, Global,
  Crypto positions carried; partial exit, add, flip afterwards; own-price P&L of all trades = week result + change since,
  to the paisa); an account short of margin after the cut-off cannot open, add, flip or rest anything during the grace
  time and is not squared off; junk `week_end` values; crypto leverage mixing when adding (1x then 200x, then partial
  exit); by hand in Forex / Global / Currency: round trips, limit far above the market, junk numbers, Exit x6.
- Nothing in any account was changed. Nobody could gain coins from the two fixed items. A user who had two exits
  resting may have been left with an opposite position he did not ask for (two exits of the same contract filled in the
  same second, followed by an open position the other way).
- Daily check: two new checks (see "Ideas already covered"); both fail on yesterday's code, pass twice on tonight's.

### 2026-11-13 (nightly review) — four fixes, all live tonight
- LOOPHOLE, FIXED, live: **trading at a frozen price (free coins, every market except Forex / Global).** Prices arrive
  only for contracts somebody is looking at. When the last viewer leaves, the last price stays in memory and an order
  was still filled against it for up to five minutes. A user looks at a contract over the live socket, stops looking,
  watches the index (always live), and buys whichever frozen contracts the move has already made cheap. Proven: eight
  in-the-money NIFTY puts bought at prices 200 s old after the index fell, sold at once: +24,564 coins on 5,000,000;
  the same on SENSEX: +14,831. Also shown on MCX, Currency and crypto options (orders accepted at prices 105–116 s
  old). Forex and Global were not open to it: every contract there is streamed all the time.
  *Fix:* the feed knows whether a price is live (contract streamed now, and a price received since that streaming
  began). An order on a contract nobody streams first starts the stream and waits (up to 6 s) for a new price; without
  one it is refused ("No live price yet"). The app always streams the contract on the order screen, so an honest order
  is not delayed. After the fix the same attack loses the spread (−365 to −1,350).
- LOOPHOLE, FIXED, live: **options settled against a frozen underlying price.** At expiry an option is paid out against
  its underlying. For commodity and currency options (nearest future) and stock options (the stock) nobody kept that
  price streaming, so the settlement could use one that was minutes, hours or days old; a user can choose the moment it
  freezes. Proven on NATURALGAS: settled against a price frozen 150 s earlier while the live one had moved; the payout
  on 10 lots was wrong by a few thousand coins. Index options (index always streamed) and crypto options were safe.
  *Fix:* the underlying of every open option position is kept streaming (at the fill, and re-checked every minute); a
  settlement that still finds the underlying frozen starts the stream and waits up to three minutes for a live price.
- RULE BYPASS, FIXED, live: **currency contracts traded after 12:30 pm on their last day** (open idea of 12 Nov). The real
  exchange stops them at 12:30 pm and settles at the RBI rate; the site kept them open until 5 pm. No gain could be shown
  on simulated prices. *Fix:* on its expiry date a currency contract expires (no orders, settled) at 12:30 pm.
- SECURITY, FIXED, live: **a login survived a new password** (open idea of 12 Nov). After the Master reset a user's
  password, or the user changed it, every earlier login kept working for up to 30 days. Proven: an old login placed
  orders after the reset. *Fix:* a login made before the last password change is refused (HTTP and live socket); the
  device that changes the password stays logged in; logins from before this update keep working until the next
  password change (nobody was logged out by the update). New column users.pw_changed_at.
- Nothing in any account was changed. Whether somebody already used the frozen-price trick cannot be told from the
  books (the fills look like ordinary fills); a sign would be a user with many quick, small, almost always winning
  round trips on contracts nobody else trades.
- Checked, no hole: Forex and Global against the frozen-price attack; the full daily check by hand on the private copy
  in all seven markets (NSE, BSE, MCX, Currency, Crypto, Forex, Global): 198 checks pass.
- CHANGED 13 Nov (owner's decision): a BOUGHT option's running loss no longer counts against Available Balance (its
  premium is already blocked), so bought options are not squared off for a dip; they are also the last positions the
  shortfall square-off closes. Daily check "Bought option" covers it. The observation below is therefore resolved.
- Observation for the owner (not a cheat, not changed): the new "Available Balance below zero" square-off also counts
  the running loss of a BOUGHT option, although its whole premium is already blocked. Someone who puts nearly all
  their coins into bought options is squared off (with the ₹50 charge) after a dip of a few percent in the premium.
- Daily check: three new checks and one widened (see "Ideas already covered").


### 2026-11-12 (nightly review)
- LOOPHOLE, fix waiting on branch security-fix/2026-11-12: crypto options settled four hours late and, once the
  exchange delists the expired contract, at about ten times the real value; orders accepted on the expired contract.
- LOOPHOLE (nuisance), same branch: login lock-out of any username, the Master included, by a stranger.
- Small, same branch: a password-only (pre-2FA) login was a full user on the live socket; logged-in accounts had no
  limit on live-price subscriptions.
- Checked, no hole: the new trading costs (flat fee per order, options rate, crypto rate) — the estimate shown, the
  amount charged, the trade record and the balance change all agree; forged login tokens (old default key, unsigned);
  one user's socket never receives another user's order updates; frozen account's session is refused at once.
- Daily check: two new checks on main (see above). One existing check ("fills at the sellers' prices") gave a false
  alarm about once in four runs on the private copy because it compared the fill with a book read a moment earlier;
  it now compares with the book right before and right after the order.
- The private copy's pretend crypto exchange expires options at 12:00 UTC like the real one and can delist them on
  demand (on the branch).

### 2026-11-11 (first manual review)
- FIXED, live: LIMIT/SL order with a NaN price was accepted and saved with no price and no margin; the account,
  its order list and the margin-call loop for everyone then failed. All request bodies now refuse NaN/Infinity.
- FIXED, live: resting orders, stop-losses, forced closes and margin calls ignored a Global contract's own
  timetable (daily break / holiday) and could fill at a stale quote.
- FIXED, live: Exit cancelled the position's stop-loss even when the exit itself was refused.
- FIXED, live: an order rejected with an infinite price was still saved and made the order list unreadable.
- FIXED, live: Exit on a position above the exchange freeze quantity was refused; it now goes out in slices.
- Checked, no hole: rupee conversion on all 14 Global contracts, margin = value / 500, 40 simultaneous orders,
  25 round trips, cross-account access.

## Ideas tried that led nowhere
- (4 Dec) Two sells or Exits of the same lots inside one 1.5 s wait, one or two logins, whole and part, long and
  short: flat, never short (the second is refused or cut to what is left).
- (4 Dec) A flip to free margin or keep an order without margin: only pure exits with no margin are cancelled; an
  oversized exit and an opening limit keep their reservation and are checked again at the fill.
- (4 Dec) Resting stop / target to dodge or steer a margin call: they block no margin and the call ignores them.
- (4 Dec) A free option by rounding: the smallest option price step is worth 0.01 coins a lot and is charged.
- (4 Dec) The "known device" mark, or the half-way pass of the two-step login, used as a login: refused.
- (4 Dec) A deleted account revived through the change addresses; a test-prefix name through capitals or odd
  letters: refused / none.
- (4 Dec) A new intraday position after the square-off time by flip, limit, stop or product switch: refused (only
  the last seconds BEFORE the time were open: fix waiting).
- (4 Dec) Orders at the expiry second (NSE 15:30, MCX 23:55): what lands after the bell is refused; a buy 2 s
  before the MCX bell settled at the bid, a loss. An average from an incomplete half hour at 3:31 / 3:32: not taken.
- (4 Dec) An index contract's wait for the average while the feed is down: it waits, then settles on the average.
- (4 Dec) A stop, target or square-off acting on the old book while a feed is disconnected, silent or just back,
  seven markets: never; they act at the first new price.
- (4 Dec) Several stop orders for one position after a partial margin call, hoping for a short: flat everywhere.
- (4 Dec) A restart on a Saturday to get a position valued at zero or at a stray quote: same closing prices.
- (4 Dec) kill -9 at the first margin call of a round: each account's call is one commit; none half-done.
- (4 Dec) Tonight's code on a database of 700c62f: nothing to migrate. The encrypted copy with a near-miss
  password or a cut file: refused.
- (4 Dec) Days of a week against the week across seven real midnights and the real cut-off: they add up.
- (3 Dec) Dropping the connection during the 1.5 s wait to cancel an order one no longer likes: the server finishes it.
- (3 Dec) Locking another account's orders with the one-order-a-second table: it is keyed by the caller's own login.
- (3 Dec) Closing inside the holding time by limit, stop, flip, Exit, intraday product (before the square-off
  time), two logins, an order placed first: all held, seven markets.
- (3 Dec) A fill better than the book through rounding, four decimals, a limit at the book: none in 75 fills.
- (3 Dec) A resting order filling on a stopped price: no price message, no fill. One user's stale contract delaying
  others: not on the simulated feed.
- (3 Dec) The slippage or the book price visible to a user or a master: nowhere.
- (3 Dec) The holding time holding back the automatic square-off, the intraday square-off or an expiry: never.
- (3 Dec) An expired index contract waiting for its average causing a margin call elsewhere, or a cut-off in the
  wait gaining coins: it keeps price and margin; sums exact. Double settlement after a restart: none.
- (3 Dec) A hang of the expiry loop on the history call: 7 s timeout, off the event loop. The watch running every
  minute after 15:50: the day is stored first.
- (3 Dec) Read, no way in found: `hold_left` with a missing user row inside `_still_allowed` would stop that
  contract's resting orders for everybody; deleted users' rows are kept.
- 2 Dec 2026: using the stop that follows the position to free margin, keep a bigger order without margin, or cut
  another contract's or the other side's order (seven markets: only same-side exits no bigger than the old
  position and without margin are cut); a missing / zero / text trigger sent to the server (refused, position
  intact); the Master's square-off racing the user's own orders (18 rounds, never a position without margin); a
  second owner login acting on a master; twelve master's withdrawals at once from a user with a losing position
  (one goes through, capped at the free balance); path tricks on the icon and brand files (all 404); the expiry
  commission pushing an account short (margin is freed first); two partial exits adding up to more than the
  position; a crowd on a thin book hurting a bystander; kill -9 in the middle of writes with coin gifts running;
  a later-dated backup pushing today's out; the second step skipped on the live feed setting.
- Masters, 26 Nov 2026: every /api/master address as visitor, user and owner, every /api/admin address and price-feed
  button as a master, another book's user by number on all five per-user addresses (seven kinds of account): all
  refused, nothing leaked; a master trading with his stock; the name of a master or of a deleted account at the
  login (same words as an unknown name); a withdrawal above the user's free balance or above what he was given; a
  user deleted while in loss (the loss stays in the week, the stock gets the allocated coins once); changing the
  share % or the MCX percentage to alter a finished week or a past trade; a removed master's number handed to the
  next account (nothing is left under it); markup in a master's name, his user's name and a deposit note on the
  owner's Masters section and the master's page (shown as text).
- Access switches with PT_ACCESS_ALL=0 (26 Nov 2026): a new order, an add, a flip and an exit bigger than the position
  in a switched-off segment: refused, position intact.
- Risk rows 18, 21, 31, 50, 58 (26 Nov 2026): a stale stop after the user's own flip (margin checked again at the
  fill); an intraday order after square-off time (same margin as overnight); leverage 200x / 0.5x / negative
  (refused); add / reduce rounds on a position from before the 50x cap (its margin only rises); waiting through
  the hedged 30 s with a truly short account (judged at 30 s at the latest); an opening stop filled in part (the
  reservation is split in proportion).
- Price, 26 Nov 2026: the forex ticket's rate against the crypto dollar rate (the factor used is the forex one); the
  option-chain address answering for an expired date (nothing in it can be traded, the date is not offered); a
  Global chip "open" on a pretend Saturday (the contract timetable runs on the real clock: the test's artefact).
- Technology, 26 Nov 2026: a Masters call holding the order lock or a write through slow work (none; the opposite was
  the fault); kill -9 between an order's commit and its answer (booked whole, only the answer is lost).
- Gaining from the closing price kept until a session's first price (25 Nov 2026; stray quotes in every direction,
  six markets, 40 risk runs): orders on that contract are refused, the square-off waits, Available is the
  closing-price figure as before; judged on the real price once it is there.
- Currency conversion in Crypto / Forex / Global by round trips, leverage and cross currencies (25 Nov 2026): the
  factor is the pair prices themselves; five restarts lose no rate.
- Reading another account through report / Excel / list addresses with its number or name (25 Nov 2026): own data only.
- Junk names into the Pulse / futures address (25 Nov 2026): empty list, nothing echoed.
- A stop-loss turning the account short after a partial square-off (25 Nov 2026): refused for margin (the target did
  it: fixed). A crowd of twenty on a deep book: nothing for anybody else.
- A fill at a closing, weekend, holiday or pre-opening price in 13 kinds of contract; a limit filled better than
  the book; a pre-drop price across 88 orders during a real crypto reconnect (25 Nov 2026): none.
- Reconnect pressed 2 or 3 times at the same instant with a FAST contract list (25 Nov 2026): one connection; the
  fault needs the list to take seconds (or the rebuilds to overlap).
- "Back leaves the Market tab" / "the sheet closes right after a Pulse row" (25 Nov 2026): only when tapped within
  0.2 s of the sheet opening; no person taps that fast.
- Fetching the Master page file another way (21 Nov 2026): 31 spellings, HEAD, range, conditional, eight kinds of
  login that are not a live Master's: nothing.
- Stop + target + Exit at the same instant, all seven markets (21 Nov 2026): flat, or an ordinary short with full margin.
- Opening anything in the weekly grace time, or with a carried option's paid-out profit (21 Nov 2026): refused.
- Price socket with contract numbers that do not exist (21 Nov 2026): never streamed; they use up the sender's allowance only.
- Huge numbers (10^25) in an address or body (21 Nov 2026): "500" for the sender on four addresses, nobody else affected.
- A deleted account's figures in a total, a frozen account dropping out, a wrong commission after a settings change,
  carried positions after partial exit / add / flip, Shadow Book against the mirror prices (21 Nov 2026, a real
  week on the copy's own clock, thirteen states): nothing.
- Margin of a sold option with no index price (21 Nov 2026): falls back to the strike; same figure at the money.
- Many accounts on one side of a deep book (21 Nov 2026): nothing changes for anybody else.
- A second Master's code, the code-step pass as a login, a full login as a code-step pass (21 Nov 2026): refused.
- Getting under 2% margin in Crypto / Forex / Global (20 Nov 2026): leverage as fractions, huge, strings, on options,
  flips, adds, resting orders from before the cap, every way a contract object is built: never under 1.9998%.
- Old 200x / 500x positions through add, partial exit, flip, weekly cut-off (20 Nov 2026): margin kept, books exact.
- Making the server write error lines at will with junk input (20 Nov 2026): 18 "500"s, no error line.
- Races at the 500-pending-orders limit and with partial-fill remainders (20 Nov 2026): exactly 500.
- The errors file as a leak of secrets (20 Nov 2026): message only, never the exception text.
- Out-of-order prices and a one-sided forex quote (20 Nov 2026): cannot arise on one ordered connection; only that
  side changes.
- MCX intraday around the square-off time and the close (20 Nov 2026): same margin as overnight, nothing gained.
- Orders at the same instant at the edge of the 200-contract limit (19 Nov 2026): exactly 200 held.
- A weekly cut-off in the middle of a burst of market orders (19 Nov 2026): the books stay exact.
- Resting stop / limit across a silent feed and a gap in Crypto, Forex, Global (19 Nov 2026): filled at the new prices.
- Deleting an account that has resting orders and positions (19 Nov 2026): nothing left, no server error.
- A stop-loss that opens a short option, several at once (19 Nov 2026): each reserves full margin.
- A half-finished two-step login used as a session (19 Nov 2026): refused everywhere.
- The "nearest future" as the underlying of MCX / Currency options after that future expired (19 Nov 2026, open idea
  of 18 Nov): only Currency, 12:30–5 pm on the monthly expiry day; margin for a sold option 4,242 instead of 4,298
  after a 2% move; no coins move on it.
- A limit order bigger than what is offered at its price (18 Nov 2026): fills in parts, the rest keeps resting with
  its share of the reservation, never above the limit; cancelling the rest frees it. Nothing gained.
- A stop-loss bigger than the position, then exit or flip (18 Nov 2026): after the exit the stop is cancelled; after a
  flip it stays with the reservation for one lot only, but a fill is checked against Available Balance again.
- 1x then the highest leverage in Forex and Global (18 Nov 2026): like crypto on 14 Nov, margin is released in
  proportion and never drops below what the highest leverage needs.
- Every Master address with every method as a user and as a visitor (18 Nov 2026): refused, except the page shell
  /admin (no data without login), a user's own two-factor set-up under the Master's name for it, and the broker
  login return address (already listed under open ideas).
- Trading the stock or index "spot" rows (18 Nov 2026, read only): they are loaded as indices and refused.
- Many logins of one account to get more turns (18 Nov 2026, read only): the turns are counted per account.
- Mixing intraday and overnight on one contract (17 Nov 2026): a sale bigger than an overnight position, sent as
  intraday, leaves an intraday position with its full margin; adding the other kind is refused. Nothing gained.
- Exit racing with market sales after the capacity change (17 Nov 2026): one Exit goes through, the others find no
  position; the sales open an ordinary short with margin. Never an unpaid position.
- Junk into the watchlist / margin / chart / chain / search addresses (17 Nov 2026): an error for the sender only;
  the watchlist stays at its 50 entries.
- Switching two-factor on again while it is on, to replace the code without knowing it (17 Nov 2026, read only): refused.
- Tiny lots to round losses away (16 Nov 2026): the smallest price step on one lot is worth ₹0.001 (XAUT) to ₹0.006
  (JP225); a loss only rounds to zero when the price has moved less than a few steps, far inside the spread.
- A frozen account's (or a reset password's) open live-price connection (16 Nov 2026): it keeps receiving prices until
  it is closed, nothing else: no orders, no other account's data. Not changed.
- 2FA switched on by someone inside an account survives a password reset by the Master (16 Nov 2026): the owner then
  needs the Master's "reset 2FA" as well. Nobody gets in with it; wrong codes are locked after five tries.
- The "grace until Monday noon" flag after a weekly settlement (16 Nov 2026, read only): it is cleared on the first
  margin pass that finds the account no longer short, and never lasts past Monday noon.
- Mixing leverage when adding to a crypto position (14 Nov 2026): margin is released in proportion, the average never
  drops below the highest leverage the contract allows.
- Opening more during the weekly-settlement grace time (14 Nov 2026): every opening, adding, flipping or resting order
  is refused while Available Balance is below zero; only reducing is allowed.
- Carried-position accounting after a cut-off (14 Nov 2026): partial exit, add and flip all keep the books exact.
- Frozen-price attack on Forex and Global (13 Nov 2026): every contract there is streamed permanently, fills were
  always at the live price.
- Using the new margin-shortfall square-off and its charge to gain (13 Nov 2026): it only ever costs the user.
- Junk in dates, sizes and ids on the read / report / export endpoints (12 Nov 2026): only an error page for the sender
  (a few answer "500" instead of "400"); nothing leaks, nothing sticks, the site keeps answering.
- Export file name / sheet name tricks to smuggle text into the download header: refused before the name is built.
- Forged login tokens signed with the old built-in key or with no signature: refused.
- Reading another user's order updates over one's own live socket: nothing arrives.
- Hunting for a gap in the new flat-fee / options-rate costs (round trips, estimate vs charge): none.

- (5 Dec)
  - (5 Dec) A limit through the old book to dodge the fair price: it waits while the fair price is above the limit.
  - (5 Dec) The owner's note, the fair-price line or the new settings in any answer of a user, master's user or master: nowhere.
  - (5 Dec) `/api/admin/feed-lag` and every other owner's address as visitor, user, master's user, master: refused.
  - (5 Dec) A new intraday position after 3:26:00 pm by market, sell-to-open, stop entry, limit, flip or in the
    expiring index contract; an order sent 1.2 s before the bell that lands after it: refused.
  - (5 Dec) Fair price making a fill BETTER than the book (stock fell, buyer hoping for the lower fair price): the book price.
  - (5 Dec) A switched-off segment entered by add, flip, limit, stop entry or oversized stop (BSE, Currency): refused.
  - (5 Dec) Delete of an account with a position and a stop (Global): refused until squared off.
  - (5 Dec) Exit from five logins at the same instant, seven markets: one through, flat.
  - (5 Dec) The half-way pass of a second owner's or a master's two-step login as cookie or Bearer on any address: refused.
  - The crude options settled 20 points away from the crude future on the expiry night: the simulated feed's fresh
    start after the restart, not the site (the future took its kept mark, the options the new run's price).
  - "Daily / today differs from own figure by the open result" on the expiry night: the pretend date, see method (5).
  - A stop-loss ENTRY placed while the stream is late to be reached by the late stream: the door checks the trigger against the
    price fetched fresh, so it cannot be placed between the late and the real price (only a stop resting from before is reached).
  - The newest-only hand-over dropping a contract's last price, or delivering out of order, under a hammering thread: no.
  - A lag figure wrong by the server's time zone, negative, or poisoning the report when the exchange time is missing or old: no.
  - Fair price giving a fill BETTER than the book (buy and sell, book above and below the fair price, limit and market): no.
  - Fair price applied to index futures, MCX, Currency, options, the 3:26 pm square-off or the expiry settlement: no.
  - An order in the instant of a reconnect filled at a price from before the outage (NSE, Crypto, Forex): no.
  - A closing price, carried price or settlement price disturbed by the new arrival stamps: no.
  - The new gap memory, delay record and price hand-over growing without limit: all three are capped or bounded by
    the number of contracts (measured).
  - An account left un-squared-off because its prices arrive late: the automatic closes do not read the delay.
  - The Monday 9:15 reminder not reaching an open screen: it does, within seconds (a first look ended before 9:15).
  - A second pop-up lost while the first is open: it waits and shows after OK.
  - New settings missing on an old database: read with their defaults, nothing written.
  - A stock's spot price with five decimals on the Watchlist and the visitor's ticker ("SBIN 806.40145"): the
    simulated feed does not round its stock prices; the real exchange sends two decimals. Not a fault of the site.
  - The dashboard's weekly "Unrealised" against the daily one after a test cut-off inside the running week: the two
    differ by the carried valuation, as designed (the test cut-off closes a "week" that is still running).
  - Playwright's own fake clock for the 7 Dec ticket: the page stops answering; shifting `Date` works.

## Open ideas for a later night (noted, not yet tested or not provable on the private copy)
- (4 Dec) An expiring STOCK contract trades until 3:45 pm while its settlement price (the 3:00-3:30 average) is
  fixed at 3:30: whoever works out the average can buy under it or sell over it on our book for fifteen minutes;
  only the entry slippage and the thin-futures rule stand in the way. Read in the code; the simulated feed cannot
  show it (with the owner as a question).
- (4 Dec) The cancel-at-fill of a resting intraday order by hand; the live server's count of shared workers and
  what else still uses them (alarms, backups, the average, the margin recorder); a stray quote after the MCX close
  against an option's settlement (the settlement ran 4 s after the close, before the quote).
- (25 Nov) Crypto: price message before book message (a stop filled against the book from before a jump): measure on
  the live feed how often and how far the book's top is on the wrong side of the price message's own quote (a note
  in the daily check) before any rule; the same test for the forex ladder.
- (25 Nov) Calendar spreads and option hedges in the opening seconds; the stop on an emptied book; the risk
  harness (hours enforced for all six opening markets) is worth keeping in tools/selftest.
- (25 Nov) One account trading without pause keeps the margin recorder asking the broker's calculator all day (the
  broker's limit on calls is not known; charts use the same key).
- (25 Nov) Every request that crashes writes about 20,000 characters to the server's output; the four known "500
  for a number too large" addresses can still be repeated by a logged-in user.
- (25 Nov) Accounts: read the Master dashboard off the real browser in the weekend and opening states; a real
  Sunday cut-off on the copy's own clock.
- (21 Nov 2026) Release remarks to work off: apply the "other side of the book" cap in `_settle_expired` to the
  last-trade fallback only; a Site health line "expired, waiting for a price"; prune `.bad` backups; unique
  temporary name per backup download; freeze the shut-market card at the close itself.
- (21 Nov 2026) While a thin contract is still trading with nobody on its exit side, screens and the margin call
  value it at the last trade (closing price and settlement are capped since 21 Nov).
- (21 Nov 2026) The daily check notes the longest wait between two PRICES of a crypto perpetual, not between two
  BOOK messages; the second decides whether the 8 s rule of 20 Nov bites (then a big order meets only the top
  quote, and the square-off closes tens of lots a pass: −891,264 instead of +65,957 in a 5% slide in the test).
- (21 Nov 2026) A rupee rate that is positive but absurd (ten times off) is still taken.
- (21 Nov 2026) While the contract list is not loaded the Master's Live Positions rows have no name / segment, and
  a crypto / forex position falls back to half its blocked margin as maintenance.
- (21 Nov 2026) The day-start record of an ordinary day is written up to 45 s after midnight: a Crypto move in
  those seconds lands in the day before (days still add up to the week). The ticket's estimate before the first
  price is the flat fee alone, margin 0. Crypto and Forex refuse orders in the last second of every day.
- (21 Nov 2026) The sum of a ledger's amounts can differ from the balance by a paisa or two after hundreds of
  trades (each amount rounded on its own; the running balance column agrees).
- (21 Nov 2026) The off-server copy is one Telegram document (50 MB limit; far away, nothing warns). A Master login
  can be marked frozen through the users address (changes nothing). Four addresses answer "500" for a number too
  large for the database.
- (21 Nov 2026) Code notes: an automatic close must go through `engine.feed_delivering(ins)`, a settlement through
  `engine.feed_up(ins)`; whether a position is a bought option is asked with `engine._bought_option(p, ins)`,
  never from the contract alone (the list is missing every night until the morning login); a new Master address
  that changes something needs its `_note(...)` line (weekly_sim fails without it); a new heavy per-user address
  belongs in `_Turnstile.HEAVY`.
- (20 Nov 2026) ONE crypto / forex contract silent while the rest of its feed delivers: fills at its old price for
  up to five minutes. Needs the real longest wait between two prices (the daily check's new note) before a rule.
- (20 Nov 2026) Every feed stamps the arrival time: a late but steady feed is invisible (NSE / BSE / MCX / Currency
  have no silence or lateness rule at all).
- (20 Nov 2026) A streamed crypto option that stops ticking counts as live for five minutes (row 32).
- (20 Nov 2026) While a feed is silent the automatic square-off still acts on the old price (the user's own Exit is
  refused): 39 BTC lots closed 1.5% better than the market in the test. A user cannot cause the silence.
- (20 Nov 2026) At 9:15:00 screens and Available Balance switch from the closing price to whatever is in memory
  until the first price (valuation only; nothing fills now).
- (20 Nov 2026) Only about the last 5,000 errors are read back after a restart; a full error store makes the health
  answer about 8 MB; 80 stuck bodies from ONE address delay that address's own requests (10 s per 8).
- (20 Nov 2026) Code notes: an automatic close or a resting-order fill must go through `engine.session_price(ins)`
  and `engine.rupee_known(ins)`; a feed that gets book and price in separate messages must stamp the book
  (`_book_ts`, `_depth_ts`). Done 20 Nov: "automatic closes in the first seconds of a session" (below).
- (19 Nov 2026) The login answers in about 16 ms for a name that does not exist and about 330 ms for one that does.
- (19 Nov 2026) A visitor who sets the forwarded-address header himself gets a fresh address each time on the private
  copy, so the per-address login limit and turns do not hold him (the 5-tries-per-name lock does).
- (19 Nov 2026) One login sending orders without pause (all refused) costs every other user about 50 ms per click.
- (19 Nov 2026) Logins from before 19 Nov have no id: logging one out ends every login of that account made in the
  same second. "Log out" remembers the last 40 per account.
- (19 Nov 2026) Order reasons / carry notes on the user's own Order Book are not escaped (server-written text only).
- (19 Nov 2026) With a contract unlisted, a bought crypto option's loss counts in full against Available Balance (the
  instrument type is not known then); a new position with no kept factor is not valued until the list returns.
- (19 Nov 2026) An option whose underlying has no price after the three-minute wait falls back to its own last
  trade; a position whose expiry day passed with no feed login settles the next day at the last price seen; an
  expired position on an exchange whose list never loads waits (one error line).
- (19 Nov 2026) A new position value that depends on the contract must go through `engine.pvf(p)`, not `engine.vf`.
- (Done 19 Nov 2026: resting orders on one contract, now 500 per account; the "nearest future" idea, see above.)
- (18 Nov 2026) 200 contracts per account: fifteen accounts acting together could still hold 3,000 streams with real
  positions or resting orders. Accounts are created by the Master, so not pursued.
- (18 Nov 2026) Resting orders on ONE contract are not limited in number; every price tick walks all of them. A few
  thousand far limit orders on one busy contract might slow fills for everybody. Not measured.
- (18 Nov 2026) The "nearest future" used as the underlying of MCX / Currency options (`index_token_for`) is picked by
  date only: between a future's expiry and the next refresh of the contract list it is the expired one, whose price
  stands still (short-option margin, option settlement). The markets are shut for most of that time; not provable on
  the simulated contract list tonight.
- (18 Nov 2026) All Time "Unrealised" after a carried position is closed, and "P&L today" in the user's header: see
  Findings; waiting for the owner's wish, no branch.
- The automatic closes (margin call, shortfall square-off) in the first seconds of a session still act on the last
  session's book until the first price arrives; a user cannot choose to be squared off, so no gain was found.
- A flood of requests from many addresses without a login (public pages) is limited per address only; the address is
  read from a header (see the login-throttling item below).
- Exit of a position that another request closed a moment earlier while the engine was busy could answer "500"
  (close_position reads the position before its turn); not reachable in tests, the engine is never busy that long.
- Charts: `/api/candles` fetches from the broker for any contract and keeps the answer in memory with no limit per
  account; one account asking for thousands of contracts could use up the broker's request allowance (charts fail for
  everybody) and memory. Not reproducible on simulated prices (no broker, no cache there).
- The closing price at an ordinary daily close (not an expiry) is still up to a minute old. Valuation only: screens,
  Available Balance overnight, the weekly valuation of a shut market. No coins move on it.
- Settlement of index / stock / currency futures at the underlying (see 15 Nov 2026): watch the daily check's note.
- Other rules checked only when an order is placed, not when it fills: the exchange position limit (already listed
  below) and the intraday / overnight mix. Since 15 Nov the fill re-checks trading access and frozen accounts only.
- The Zerodha login return address (/auth/kite/callback) needs no Master login. It only works with a one-time code
  from Zerodha for this app, so probably harmless; cannot be tried on the private copy (simulated prices).
- (Done 16 Nov 2026: the moment after a feed is back, and a silent feed. Left open:) the automatic closes (margin
  call, shortfall square-off, intraday square-off) still act on the prices in memory while a feed is down or silent;
  a user cannot trigger them at will. Zerodha's own feed is trusted to notice a dead connection within seconds (its
  library does); it has no "silent" rule here because an evening with one quiet MCX contract is silent by nature.
- A carried FUTURE also keeps the margin blocked at its original price; its running loss counts against Available
  Balance, so it is covered. Only bought options were not (branch of 16 Nov 2026).
- Rupee conversion for Forex cross pairs uses the USD legs; those are always streamed. A cross pair that is not a
  USD pair (if the broker ever lists one) would be open to the frozen-price idea only through the daily check's note.
- Short-option margin before the first fill uses the underlying's price in memory (may be frozen) or the strike.
  Margin only, no money; not attacked.
- An order on a contract that IS streamed but has had no tick for five minutes still makes the engine start one more
  permanent stream; since 14 Nov a refused order gives it back, so it no longer adds up. Not reproducible on simulated
  prices (every streamed contract ticks twice a second).
- The position screen and the margin call still value a long with no bid at the last trade (`engine.mark_price`); only
  the weekly valuation is changed on the branch. A stale high last trade overstates equity there (never Available
  Balance, which ignores running profit).
- 2FA "turn off" and "confirm" are not throttled; they need a full login first, so only someone already inside an
  account could guess codes there.
- The address used for login throttling is taken from a header the visitor may be able to set; whether the live
  hosting overwrites it could not be checked from here.
- Exchange position limit is checked per order against the current position only; several resting orders together
  could exceed it (margin is still required in full, so no free money expected).
- A Forex / Global position force-closed while its rupee conversion rate is missing would book zero profit or loss.
- Positions on a perpetual the crypto exchange suspends: now kept listed by the branch fix; re-check after it is live.

## 13 Nov 2026 — weekly settlement (Sunday 23:59:59 IST)
- New: `app/weekly.py`. Open positions are valued at the week-close price and carried forward at it (not squared off); the week's result is settled and coins go back to Allocated. Fills are held from 23:59:57 until the cut-off has run.
- Month simulation `tools/selftest/weekly_sim.py` (16 accounts, 6 cut-offs, late cut-off with and without trades in between, missed week, unpriced position, liquidation, expiry): every week, screen figure and Excel total is checked against an independent own-price P&L. Must stay at 0 failures.
- Daily live check (`_books`): finished weeks match the ledger; every finished week adds up; carried positions keep their original average; the cut-off has run for every finished week; every open position has a price for the valuation.
- `POST /api/admin/weekly/test-close` exists only when `PT_WEEK_TEST=1` (private copy). Never set it on the live site.
- The nightly hunt must not change `WEEKLY_VALUATION` / `WEEKLY_SETTLEMENT` ledger lines, `week_settlements` rows or a position's `entry_avg` / `carried_week`.
- Shortfall left by the weekly settlement (booked profit leaves the coins): warning pop-up Sunday night, reminder Monday 9:15 am, time until Monday 12 noon; only then the usual auto square-off (`engine.week_grace`). The margin call on a deep loss is not delayed. Simulated with three users (did nothing / reduced himself / never opened the app).

## 14 Nov 2026 (morning) — weekend restart: wrong screens
- After a restart with the exchange shut the feed has no price in memory: open positions showed 0 unrealised (Master and user). Now valued at the last price seen (`engine.value_price`, `Position.last_mark`) until a live price arrives.
- Forex/global rupee conversion rates are remembered across restarts (`fx_inr_rates`); before, a weekend restart left them unknown (daily check "dollar–rupee rate is sensible — None") and a forex position would have been worth 0 in rupees. The weekly cut-off now leaves a position alone when its conversion rate is unknown instead of booking 0.
- Screens: a market that is shut shows "closed / opens …", never "feed down"; the red "Price feed down" bar only lists markets that should be open.
- One closing price: while a contract's market is shut, a position is valued at the price it had when the market closed (`engine.at_close_price`, `Position.last_mark`) on every screen, in Available Balance, in the reports and in the weekly settlement. Stray quotes after the close and restarts do not move it. Simulated (Friday close → stray quote → Saturday restart → Sunday settlement → Monday live).
- Daily live check additions (10:05 and 21:35, every day incl. weekends and holidays): shut-market positions sit on the closing price; no open position without a price; open-position P&L identical on user screen, Master table and weekly report; Master row / user P&L / weekly report agree and add up; open/closed status matches the calendar. Keep these when changing `_books`.
- Master dashboard Daily / Monthly: the result of a period is measured from where it started (`day_snaps`, one row per account at every IST midnight = the last closing price): closed trades + the move in open positions − commission. A period without its day-start record shows closed trades only and says so; it is never guessed. Record begins 14 Nov 2026.

## 14 Nov 2026 (afternoon) — expiry of a thin future
- Loophole: a future was settled at its own last traded price. On a thin contract that can be hours old and far from the book: buy at the ask below it (or sell at the bid above it), hold to expiry, be settled at the old trade for a free profit.
- Fix: a future settles at the exit side of the order book at the close (bid for a long, ask for a short) = the closing price the screens show (`engine.value_price`). Options unchanged (intrinsic value against the underlying). Simulated both directions in `weekly_sim.py`.
- Expiry now follows the exchange method (`engine._settle_underlying`): index and stock futures settle at the underlying's closing price (index value / NSE cash price), currency futures and options at the spot rate (ignored if it is more than 3% from the contract; then the book), commodity futures at the exit side of the book, commodity options against the MIDDLE of the underlying future's book (not its last trade). A spot print more than 5% from the future is treated as a bad tick and the book is used. All simulated in `weekly_sim.py`.

## 14 Nov 2026 — trading access switches (`app/access.py`)
- Twelve switches (futures/options × Indices, Stocks, MCX, Currency, Crypto; Forex; Global). Default: futures on in the four Indian segments, everything else off. Master sets the default table (Settings) and per-user switches (user panel).
- Enforced in `engine.place_order` for anything that opens NEW exposure (also a flip). Reducing/closing, the auto square-off and expiry are never blocked. Switching off cancels resting orders that would open a position there.
- Accounts that held options on the day this went live keep options on until they hold none (`access_optflat_<uid>`), then go back to the default by themselves; the Master gets a Telegram line.
- The daily check's own accounts (`zz-probe-`) and the private copy (`PT_ACCESS_ALL=1` in run.sh) are not restricted. Never set PT_ACCESS_ALL on the live site. The nightly hunt must keep the checks in `weekly_sim.py` ("access: …") passing and should try to get round the switches (flip orders, resting orders, SL orders, exits larger than the position). Done 15 Nov 2026: resting exits (limit and stop-loss) that outgrow the position got round them; fixed, see Findings.

## 16 Nov 2026 — bought option carried over the weekly cut-off (owner's rule)
- At the cut-off a carried BOUGHT option's margin is set to its carried value (week-close price × qty), up or down. Its whole remaining loss is then blocked, so it cannot take the account below zero after a profitable week has been paid out. An account that cannot cover the carried value is short at once: warned at the settlement, auto square-off Monday 12 noon (`week_grace`). The 16 Nov branch rule (loss beyond the blocked premium counts against Available Balance) stays as a second net. Simulated in `weekly_sim.py` ("carried option: …").

## 16 Nov 2026 — normal-working checks (owner's request: not only attacks)
- `tools/selftest/site_check.py` (run by run.sh after the safety check, prints "SITE n passed, m failed"): in a real browser on the private copy, Master page and user app on a computer and a phone screen, every tab and panel, dashboard filters, user panel, order ticket, pop-ups; no script/server error, nothing wider than the screen, no "undefined"/"NaN"; a weekly cut-off in the middle (carried positions, final week, pop-up, order-book note); every Excel file downloads, opens, has its sheets, adds up and matches the server's figures; two-factor set-up and login.
- Daily live check (books section) additions: every user's Excel builds, its Net P&L (Settlement) equals the weekly report, ledger balances run on; the days of the running week add up to the week; the Master's all-users Excel builds; both pages are in place and complete.
- The nightly task now has two parts: PART 1 normal working (recent changes verified by use, screens looked at, numbers compared across screens and Excel, new checks added to site_check.py), PART 2 the loophole hunt.

## 16 Nov 2026 — technical health (`app/watchdog.py`)
- Every background job calls `_wd.beat(name)` each round (prices, squareoff, expiry, weekly, feedwatch, daystart, backup, dailycheck). `watchdog_loop` sends Telegram when a job is silent beyond its allowed gap (and when it is back), when the disk is nearly full, and when 5+ errors are logged in 10 minutes. A NEW background job must get a beat and an entry in `watchdog.JOBS`.
- The daily backup is opened right after it is written (integrity check, tables, accounts, ledger lines); a bad one is renamed .bad, reported, and redone.
- `/healthz` (no login, no data): 200 only when the database answers and the two core jobs run. For an outside uptime monitor and the hosting's check of a new version.
- `/api/admin/health` + "Site health" card on Master → Settings. Daily live check: jobs running, disk, errors in the last hour, recent backup, backup opened and complete.
- The broker-login reminder already exists (feed alarm counts the hour before an opening as open).

## 16 Nov 2026 — owner's rule on WHEN changes go live
- Anything that is NOT urgent goes live after 11:55 pm IST or on a weekend (the nightly task at 12:40 am already fits). Anything URGENT (a loophole someone can use now, wrong money figures, the site or a market not working) goes live then and there, at any hour. When in doubt whether it is urgent: it is urgent if a user or the owner is being harmed or misled right now.
- New tools on the private copy: `tools/selftest/load_test.py` (N users trading at once; never against the live site) and `tools/selftest/restore_drill.py` (backup → encrypt → decrypt → brand-new site → everything compared → safety check on the restored site).
- The off-server copy is decrypted again on the server before it is sent, to prove it opens with the password.

## 16 Nov 2026 (night) — capacity: orders no longer hold a database connection while they wait
Load test found the private copy locking up at about 300 simultaneous users: every order waiting for a price
or for its turn kept one of the 120 database connections. place_order, cancel_order, close_position and
admin_squareoff now hand the connection back (db.rollback()) before they wait; everything is re-read under
the lock as before (db.expire_all()). iPhone install hint reworded (Share button is in the bottom bar).

## 17 Nov 2026 — turns per login, and the first price of a session
- `main._Turnstile`: 80 requests at a time for the site, of which at most 8 for one login (visitor: one address);
  the rest of that login's requests wait behind its own. `_Turnstile.last.watch` lets the daily check count them.
- `engine.session_opened(ins)`: when the session a contract trades in began (None for crypto, mid-week forex, or when
  exchange hours are not enforced, as on the private copy). `place_order` refuses until a price newer than that
  (plus `OPEN_SETTLE_SECS`, 2 s) is in memory. A new kind of market with its own opening must be added there.

## 18 Nov 2026 — streams are given back, and what goes with a deleted account
- `engine._pin(tokens)`: the only way the engine keeps a contract streaming for a position, a resting order or an
  option's underlying (once per contract). `engine.release_pins(db)`: called at the end of every expiry pass (once a
  minute, under the engine lock); gives back what no open position / OPEN order needs. New code that needs a price
  kept alive for a position or an order must use `_pin`, never `feed.pin` (which is for the permanent ones: indices,
  and the feeds' own always-on contracts). `place_order`'s "no price yet" stream is still a plain `feed.pin` that the
  order endpoint gives back itself.
- `engine.MAX_OPEN_CONTRACTS` (200): positions + resting orders on different contracts per account.
- `main._forget_number(db, uid)`: everything filed under an account number that is not a row of the account itself.
  A NEW per-account setting (`something_<uid>`) or table keyed by user must be added there, and a table with a
  foreign key to users must be deleted in `admin_delete_user` (or the delete fails again).


## Owner's decisions, 18 Nov 2026 (do not raise again, do not change)
- All Time "Unrealised" keeps the week-close result of a carried position even after that position is later
  closed. The owner's reason: a position carried from Friday to Monday is not closed at the week-end, so the
  week-close result is a valuation, not a realised trade; that is why the two are kept apart. This is DECIDED:
  it is not a fault, do not move it under Realised, and do not list it under "Waiting for you" again.
- Every loophole or fault that was ever fixed must keep its own check in the daily safety check (app/probe.py)
  or the browser check (site_check.py), and those run in full every night and twice a day on the live site.
  If you find a past fix in this log that has no check of its own, adding one is tonight's first job.

## Owner's decisions, 19 Nov 2026 (do not raise again, do not change)
- At most 50x in Crypto, Forex and Global (at least 2% margin on NEW exposure). Open positions keep the margin
  they were filled at. Set in one place: feed/base.py MAX_LEVERAGE, applied when a contract is built.
- No cap on the number of fixes per night.
- Terms / risk / privacy note: NOT wanted. Do not build, do not list under "Waiting for you".
- Auto square-off charge 0.05% on crypto and Rs 50 flat elsewhere: intended.
- The "Log in to Zerodha" button on the Master's Zerodha card is ALWAYS visible, in every state.

## 19 Nov 2026 (night, owner's requests) — Zerodha login that was refused
On 19 Nov the owner did the daily Zerodha login at 6 am; Zerodha clears every login at about 7 am, so the price
stream was refused (403) from 7:06. The site believed "today's login is done", hid the login button, offered
only Reconnect (which reuses the dead login) and retried for two hours (about 300 errors). Now: three refusals
in a row stop the retrying, the card says "Zerodha refused the login", needs_login becomes true, one Telegram
message with the login link is sent, and the login button is always shown. The login's day is the Indian day
(the server clock is UTC). Tested directly on the feed class (the private copy runs on simulated prices).

## 19 Nov 2026 (night, owner request) — errors kept through a restart
The health page lost the day's errors at every restart. Errors are now also written to errors.jsonl beside the database
(kept 7 days) and read back at start; the health answer gains "error_groups" (identical errors folded: count, first, last).

## 20 Nov 2026 (early morning, owner's requests of 19 Nov)
- Stop-loss / Target button on every open position in the user app ([data-slt]): opens the existing order sheet on the
  exit side, for the whole position, on Stop-loss, with a two-line hint (Target = Limit). No new order logic.
  NEEDS a browser check in site_check.py (button present, sheet opens on SL with exit side and full lots).
- Fuller Master activity record: admin_log.detail (new column, added by init_db on an old database) holds what the
  action changed in plain words (coins from → to, settings from → to, access switches, user created / frozen /
  renamed / deleted, square-off pressed, Master logins). main._note() inside the endpoint; never a password or key.
  NEEDS a check that each of those actions leaves a detail line, and that no detail line ever holds a password.
- STILL OPEN for the UI officer (from the 19 Nov live audit): at laptop size the Master's Users, Live Positions and
  Performance tables are wider than their box, so the last column needs a sideways scroll. Fit the columns at
  1280 / 1440 / 1728 wide and add a site_check for it.

## Owner's decisions, 20 Nov 2026
- Nobody holds a position above 50x (live audit, 20 Nov), so there is nothing to ask users to close. Closed.
- A shorter Monday-noon grace for Crypto: NOT decided. Leave as it is; do not raise again unless he asks.
- The Master page is sent only to a logged-in Master. The file now lives in app/pages/admin.html (NOT under
  app/static, which is open to everybody). /admin gives anyone else app/static/admin_login.html, which holds
  nothing but the login (no Master code, no provider names). Never move admin.html back under static.
- Order Book on a phone (640 px and narrower): each order is a small card, so Status and Cancel are always on
  the screen. Wider screens keep the table.

## 21 Nov 2026 (early morning, owner's requests)
Live: Stop-loss / Target button and the fuller Master activity record (held from the night before); the Master
page behind the login; the Order Book cards on a phone. NEED checks added by the officers: /admin without a login
or with a user's login returns the small login page (no "api/admin", no provider names) and /static/admin.html
is 404; on a 360 and 412 wide screen no status pill or Cancel button of the Order Book is off the screen.

## Owner's decisions, 21 Nov 2026 ("Yes to all"; and: weekend changes may go live in the daytime while markets are shut)
- CONFIRMED: a future that expires with nobody quoting on its exit side is settled no better than the price it
  could be dealt at. Do not raise again.
- APPLIED (was held_opening_valuation): a position stays on its closing price until the first price of the new
  session (engine.awaiting_first_price; same guard in weekly.remember_marks).
- APPLIED (was held_coins_whole_paise): coins typed by the Master, and a new user's first allocation, are booked in
  whole paise. Both held patches are now on main: remove them from "Waiting for the owner".
- Position card shows resting exit orders of the position ("Resting: Stop-loss … · Target …", [data-rest]).
- Shadow Book: margin worked out the broker's way is for the SHADOW BOOK ONLY. Users' margin is NOT to change.
  app/margin_watch.py keeps, per IST day, the highest margin by limefx's rule and by the broker's own margin
  calculator (asked within 20 s of every trade and every 15 min while the price-feed login is live; calculator
  calls only, never an order). Days before 21 Nov are rebuilt from the trades and marked rebuilt (rough).
  Cards: Margin Now, Peak Margin, Peak Real Margin; the same three columns per user.
NEED checks from the officers: opening valuation (position on its closing price until the session's first price);
coins in whole paise (ledger line = balance step); the resting line on a position card; Shadow Book peak >= now and
the peak survives a square-off; the margin watch never delays an order and never sends one.

## 23 Nov 2026 (morning, owner's request) — crypto connection cut again and again all night
From about 12:34 am the crypto exchange cut the site's connection within seconds of each reconnect, all night;
no price arrived for 8 hours. A connection opened at the same time from the owner's laptop worked at once, so the
exchange was fine: it refused the website's server. Now: each drop is recorded with its reason (crypto status
"drops", also in the crypto card's message and in the Telegram alert); after quick drops the site waits 5, 10, 20,
40, 80, 120 s instead of retrying every 5 s; the feed alarm sends one DOWN message per outage and "back and steady"
only after 10 minutes up (PT_FEED_STEADY_SECS). Officers: if drops keep showing an HTTP refusal (403 / 429) from
the exchange, a fallback that reads crypto prices over the exchange's REST address is the next step (owner to decide).
- Owner's decision, 23 Nov 2026: Reconnect must always be within reach and must really connect again (as with the
  Zerodha login button). "Reconnect crypto" is always shown and rebuilds the crypto connection from scratch (stops the
  old connection and its retries, reloads the contract list, connects at once) and tells the Master within 20 s whether
  prices are arriving. Six quick drops in a row do the same by themselves (at most every 15 min). "Reconnect forex" is
  always shown once a token is saved and drops the old connection at once. Do not hide these buttons in any state.

## 24 Nov 2026, 9:00 am — Zerodha prices stuck at "connecting" after the morning login
Login worked 10 times (today's login saved, contract list downloaded) but the price connection never opened. Cause:
since 19 Nov the site stops retrying a refused login; with nothing left to do, the price library's background
loop (Twisted reactor) sits idle, and a new connection asked for from another thread is never picked up until
something wakes the loop. A restart (this note's release) starts the loop fresh. Proper fix to follow: start and
close the Zerodha connection through reactor.callFromThread.
## 24 Nov 2026 (owner) — no alarm at 7:06 am for yesterday's Zerodha login running out
Zerodha clears every login at about 7 am. The site still held Monday's login, was refused at 7:06 and sent
"Zerodha refused the login" plus "the server logged 6 errors", although the owner logs in after 7:30 as asked.
Now: a refusal of a login from an earlier (Indian) day stops the retries at once, says "Today's Zerodha login is
needed first" and sends nothing. A refusal of TODAY's login still sends the one message with the login link.
Zerodha 403 / "error parsing request" lines no longer count towards the "server logged N errors" alarm.
- Proper fix (same day): every Zerodha connect and close goes through the library's own loop (kite._in_reactor,
  reactor.callFromThread). Reproduced with the real library against a local server: opened from another thread
  after a stop, 0 connections; handed to the loop, it connects (tools/selftest/kite_reactor_check.py, prints
  KITE-REACTOR OK). Officers: run that check every night.

## 24 Nov 2026 (holiday) — daily check flagged two never-traded futures
APARINDS and ACUTAAS Dec futures had no last trade, no close and an empty book (not traded by anyone yet). The price
check now notes such contracts instead of failing; a zero price anywhere else still fails. Such a contract cannot be
filled: an order needs a live book. (One run of the browser check failed once on the Stop-loss / Target comparison and
passed on the next fresh run: officers, look at that check for a timing flake.)

## 24 Nov 2026 (owner) — a Pulse row opens the future
Tapping a Pulse row opens that name's nearest future (it opened the option chain). The order sheet has "Other
months" and "Options ›"; with no options it says so, with Back / Futures page / Options page. Owner approved the preview.

## Owner's decisions, 25 Nov 2026 (08:48 IST)
- HELD 2, 3, 4, 5, 6 of security-fix/2026-11-25: approved and put live.
- HELD 1 REFUSED: a trade or cut-off must never book at the closing price. The closing price is only the base for the day's change (and the mark shown until the first price); every execution uses the live price of the moment. Do not offer this again.

## Masters under the owner, 25 Nov 2026 (owner's request and decisions)
- The owner creates a master with a share % and a stock of coins. The master logs in at /admin, gets his own page
  (app/pages/master.html) and only the /api/master/... calls. Two-step login compulsory; first login forces his own password.
- Owner's decisions: a master deposits/withdraws only for his own users and only from his stock; the owner SEES a
  master's users but cannot change them (no "move user" button); brokerage, leverage, access, price connections,
  Shadow Book, backups, health, settings stay with the owner alone; his users' trades count in the Shadow Book;
  the owner's own lists (Users, Positions, Weekly, Performance, Excel) hold only the owner's own users.
- Rules that must hold (tools/selftest/masters_check.py, run by run.sh): every /api/admin call answers a master 403
  (deny by default: current_admin refuses is_sub); a master's calls answer 404 for any user that is not his;
  stock + coins with his users = coins the owner gave; the weekly cut-off never touches a master's stock
  (weekly.accounts leaves is_sub out); a master cannot trade; a finished week keeps the share % it was closed with
  (setting mshare_<master>_<week>); a paused master cannot log in while his users trade on.
- Share (owner's words, 13:38): the book and its brokerage are the MASTER's; the percentage is what the OWNER takes,
  of the P&L and of the brokerage alike. Book P&L (users' P&L before brokerage, turned round) + brokerage = book
  total = owner's share + master's share, to the paisa. A finished week is written down at the cut-off
  (setting mweek_<master>_<week>) and never worked out again: a later percentage or a deleted user cannot alter it.
- The master (not the owner) squares off and deletes his users. Owner's decision 14:03: a deleted user's data never
  goes away. The account is shut (deleted_at, cannot log in, name freed), its allocated coins return to the master,
  and its trades, ledger and weeks stay in the master's records and the owner's; the running week still counts it.
  Delete needs a flat account with no waiting orders.
- Not built (say so if asked): per-master brokerage or leverage; moving a user between masters.
- Owner's decision 14:20: "records should always remain, deleted or not". Every delete (the owner's own users too)
  now shuts the account and keeps its trades, ledger and weeks; before, the owner's delete threw them away. A delete
  needs a flat account with no waiting orders. An account's number is therefore never handed out again.
- 25 Nov, 17:45: FAULT ON LIVE, 35 minutes, nobody affected (no master existed yet): the master's own page showed
  no name, coins or users. Cause: one line of its script assigned to a constant and the page hid the error. It was
  added after the screenshots were taken and only server checks were run afterwards. Fixed; a click-through of both
  pages (tools/selftest/masters_screens_check.py, 25 checks) now exists and must be run on any change to those pages.
- Owner's decision 25 Nov 20:33: MCX futures commission is its own figure, 0.01% of value + the flat fee per order
  (a 10 lakh contract bought and sold: 240 on MCX, 640 on NSE / BSE / Currency). Setting commission_pct_MCX, on the
  Settings page; MCX options keep the options percentage. Applies to fills from the release on, never to past trades.

## Owner's decisions, 26 Nov 2026 (08:27 IST)
- HELD 1, 2, 3 of security-fix/2026-11-26: approved ("do now") and put live before the open.
- Not answered yet, so NOT done: starting the Stop-loss sheet empty; a limit tying a master's users' margin to his coins.
- Live ledgers read line by line for the "lost entry" worry of last night's report: all 10 accounts' ledgers are
  unbroken chains and end at the balance; master1's stock + users' coins = coins given. The one 1-paisa step
  (anshulji, 20 Nov, a closed-trade line) is from before coins were booked in whole paise (21 Nov), not a lost line.
- Owner, 26 Nov 09:13: "account should not hold a short position it never asked for". The rule of 25 Nov ("an order
  the user himself made bigger than his position is his own choice") is replaced: whenever a position gets smaller,
  by the user's own sale, by his other exit order or by the square-off, his resting stop / target for it is cut to
  the lots left (engine._fill -> _trim_exits). An order of his that ADDS to the position is never touched.
- Master's limit: the audit's suggested rule ("users' margin together within his coins") does nothing in practice:
  a user's margin can never exceed his own coins, which come from the master's. Not built; put to the owner again.
- Owner, 26 Nov 09:24: (1) no limit on a master's exposure: the auto square-off below margin is enough ("let it be").
  Do not offer it again. (2) The owner's page no longer logs out after 30 idle minutes; he was told what that gives
  up (an unlocked device with the page open can move coins without password or code) and chose it. The login still
  ends after 30 days, on Log out, and on a password change. A master's own page keeps the 30-minute rule.

## Daily check alarm, 26 Nov 2026 10:09 (false alarm, check corrected)
- "Global: cheap-margin trick ... opens nothing" FAILED with the order's own reason "Insufficient coins": the trick
  order had been REFUSED. What the test account held was a Forex position left over from the Forex test just before
  ("frozen-account order inconclusive": its limit order filled in the instant around the clean-up, and one clean-up
  pass missed it). Signs: the account's available balance was ~4,060 short and moving with the price before the
  trick was even sent; the next step (12 orders at once, at most 3 lots held) passed after the clean-up ran again.
- No loophole, no real account touched. Corrected in app/probe.py: the clean-up looks again until the account is
  empty (4 passes), the trick is judged on positions in its own contract only, and step 5 starts from a clean account.
- Owner's decision 26 Nov 21:46: an expiry settlement is charged the ordinary commission of its market on the
  closing trade, "as normal brokers do" (a broker charges brokerage when the exchange closes a future or an
  in-the-money option at expiry; a worthless option costs nothing). NOT the auto square-off charge. Before this an
  expiry cost nothing. First real expiry on live: anshulji's short SILVER 160000 PE, 27 Nov at MCX close.
- Owner, 26 Nov 21:51, made it plainer: an expiry IS a square-off and carries the ordinary exit commission on every
  position, a worthless option too (its flat fee per order; the percentage of zero is zero).
- 28 Nov 2026: new brand from the owner's agency put live (owner: "looks nice make it go live"): logo image from the
  agency's PSD (lime + white X on dark, all navy on light), Midnight Navy #0b172e, Vibrant Lime #b7e44b, light theme
  on Warm Ivory #f5ebdd, new app icons. Brand fonts (The Seasons, Mangold) not used: no web font files/licence.
  Told the owner the PSD sets "lime" in a FONTSPRINGDEMO font: the agency should confirm the licence.
- 28 Nov: released b04751d (limeFX wording, navy Excel headers, favicon + tab icons on master pages). Gate: run.sh 258/0 x2, masters 92/0 x2, weekly 6892/0, screens 28/0, site 325/0.

## 2 Dec 2026 — order guard and trading watch (owner's decision, items 1–5)
Why: AKKJI (akkji) scalped thin stock futures — 87% wins, typical hold 44 s. 31 of his 125 fills were at
prices the exchange did not trade in that minute (23 matched the minute before: our quote was behind), net
about ₹10,500 in his favour. A market order could fill on a price up to 5 minutes old.
- Every user order and Exit waits 1.5 s before its fill (order_delay_sec).
- No fill on a price older than 3 s on NSE/BSE/MCX/Currency: a fresh quote is fetched from the broker
  (about one a second), else "try again" (fresh_price_sec).
- One order per user per second (order_gap_sec). Daily-check test accounts are exempt from the wait and gap.
- New futures positions (not exits, stops or auto square-off) refused when the buy/sell gap > 0.15% or no
  trade for 120 s (fut_max_spread_pct, fut_max_trade_age_sec). All five on the owner's Settings page.
- Trading watch: 15:45 IST on weekdays, Telegram to the owner on accounts with ≥10 closes, ≥80% won and
  median hold ≤60 s, or ≥5 fills (or ₹5,000) outside the exchange's minute range. Report only.
  GET /api/admin/watch shows it on demand.
- Test hook /api/admin/test/stale works only with simulated prices (404 on the live feed).
- tools/selftest/guard_check.py (27 checks) added to run.sh.
- Added the same day at the owner's request:
  - Market slippage (market_slippage_pct, 0.02%): a user's market fill, a limit order that fills at once (never
    beyond its limit) and a triggered stop are filled that much worse than the book, NSE/BSE/MCX/Currency only.
    Not on the automatic square-off or expiry. On AKKJI's 150 trades it would have been about ₹28,200
    (net ₹60,971 -> ₹32,748).
  - Minimum holding time (min_hold_sec, 60 s, every market): a user cannot reduce or close a position sooner
    after the last trade that opened or added to it; the refusal names both times. A target/stop may be placed
    but fills only afterwards. A Master's Square off, auto square-off and expiry never wait.
    Starts Mon 7 Dec 2026 08:00 IST (engine.HOLD_FROM); every user gets a pop-up about it at that moment.
  - guard_check.py is now 44 checks. run.sh starts its copy with the holding time off (older checks buy and sell
    within seconds); guard_check switches it on for its own tests. weekly_sim runs with slippage, hold and the
    thin-futures rule off (fake clock, exact-price money checks).
- 2 Dec 16:50 IST: released 091f910 to live on the owner's word (he may be away at 11:52 pm; the scheduled release was cancelled). Verified on live: the seven guard settings read 1.5 / 3 / 1 / 0.15 / 120 / 0.02 / 60 and /api/admin/watch answers. Holding time and its notice start Mon 7 Dec 08:00 IST (owner confirmed).
- 2 Dec 17:05 IST: owner moved the holding-time rule and its notice from Mon 7 Dec to Thu 3 Dec 08:00 IST. run.sh 337/0, masters 92/0, guard 44/0. Released.
- 2 Dec 19:15 IST: owner's decision — a user's (and a master's) view of an order filled with the market slippage shows the fill price only: no slippage line, no book prices; Excel order book likewise. The full note stays on the order for the owner's panel as the audit record. No figure is replaced. Gate: run.sh 337/0 x2, masters 92/0, guard 45/0, weekly 6898/0, site 328/0. Released.
- 2 Dec 20:10 IST: owner's decision — no market slippage on limit orders (they fill at the book price within their limit); market orders and triggered stops only. Known and told to the owner: a limit order priced through the market avoids the slippage. run.sh 337/0 x2, masters 92/0 x2, guard 45/0 x2 (weekly sim and browser checks not rerun: they run with slippage off / do not touch this line). Released.
- 2 Dec 21:00 IST: owner chose option C for limit orders (his example: limit sell 100, buyers 100.10 -> 100.08; buyers 100 -> 100; buyers 99.98 -> no fill; market sell at 100 -> 99.98). A limit order the market has reached carries the slippage on the book price, capped at its limit. Full gate: run.sh 337/0 x2, masters 92/0 x2, guard 48/0 x2, weekly 6898/0, screens 33/0, site 328/0, user/master view sweep 30 places no trace. Released. Open gaps told to the owner: hedge in another contract inside the holding time; crypto/forex outside the fresh-price and slippage rules; exits refused while no fresh quote can be had; no slippage on options under about Rs 25.
- 2 Dec 21:50 IST: re-check at the owner's request. Found: the fresh-price fetch served one waiting order per second and refused the rest ('try again'). Fixed: one broker request now carries every contract being waited for (stand-in broker test: 8 users at once served by 2 requests, each got his own contract, 1.05 s between requests, recovers after a broker error). A failed fetch can no longer raise a server error. run.sh 337/0, guard 48/0, masters 92/0 on 4 of 5 runs; one run printed no masters line and passed when repeated (not reproduced; its time limit raised 300 -> 600 s). Released.

## 3 Dec 2026 — NSE / BSE timing change of 7 Dec 2026 (owner: "keep in mind the change of timing")
Source: SEBI circular HO/47/11/11(3)2025-MRD-POD2/I/23843/2026 (15 Oct 2026), NSE circulars of 6 Nov 2026.
From Mon 7 Dec 2026 (app/market_calendar.py, date-gated; nothing changes before):
- NFO / BFO close 3:45 pm (was 3:40). An expiring INDEX contract stops and is settled at 3:30 pm on its expiry
  day; an expiring stock contract trades to 3:45 pm. MCX and Currency unchanged.
- NFO / BFO contracts settle at the underlying's 3:00-3:30 pm average (feed.expiry_average: broker one-minute
  history; a stock weighted by volume, an index the mean of its 30 minute values — an approximation of the
  exchange's figure, which works from each constituent's own average). The contract waits for it from 3:30
  (bars complete at 3:31); if it has not come after 10 minutes, or is more than 5% from the underlying, the
  contract settles on the underlying's own price as before and the log says so.
- An intraday position in a contract expiring today is squared off 10 minutes before that contract's own last
  moment (3:20 pm for an index contract).
- Trading watch moved 15:45 -> 15:50. GET /api/admin/expiry-average?name=NIFTY&day=... lets the owner see the
  average the feed gives (read-only).
Gate: run.sh 337/0 on today's rules and 337/0 with the new rules switched on (PT_EQ_NEW_FROM), masters 92/0 x2,
guard 48/0 x2, timing 9/0 x2, weekly 6910/0 (12 new timing checks), screens 33/0, site 328/0.
NOT yet checked on live: that the broker's history answers for index and stock cash tokens (Chrome was not
reachable). To do before Mon 7 Dec via /api/admin/expiry-average. First expiry under the new rule: Tue 8 Dec.
- 3 Dec ~11:20 IST: owner said 'Now' to the audit's held fixes. Released security-fix/2026-12-03 (4 commits: thin-futures rule on resting fills; no new intraday position from the square-off time; Exit closes what is left; Currency intraday as before + average from the complete half hour) and security-fix/2026-12-02 (flip cancels old exits; margin call cancels exits only once closed). Gate on the combined code: weekly 6937/0, run.sh 338/0 x2, masters 92/0 x2, guard 51/0 x2, timing 12/0 x2, screens 33/0, site 331/0. Live checks before: index average works with the real broker (NIFTY 25,600.72, SENSEX 83,439.10 for 2 Dec); stock average empty this week as expected (cash continuous session ends 3:15 pm until 4 Dec) - to check Mon 7 Dec after 3:31 pm.

## 4 Dec 2026 — prices still behind the exchange in fast markets (owner: "he is still winning scalping")
AKKJI on 4 Dec: 27 closes, 16 won, +58,020 before commission. All rules applied (market orders, slippage, 60 s
hold). But against the exchange's minute records our book was 7-10 s or more behind in fast moves: 09:25
PATANJALI bought at ask 408.00 (bid shown 407.40 for 9 s) while that minute never traded below 408.45; 10:03 DLF
sold at bid 788.35, minute high 788.00; 10:13 LICHSGFIN bought 616.5 while running to 622. His entries: price
moved his way in 21 of 24 one minute later (+0.28%), and it had already been moving his way before (20 of 24).
Cause not yet proven (no server-side timing existed). A streamed price was stamped when the event loop got
round to it, so a price that waited in the queue or left the exchange late looked new to the 3-second rule.
Released now (owner: "make sure such cheating stops"):
- a streamed price is stamped with its arrival; it carries its delay against the exchange's timestamp ("lag");
- only the newest price per contract waits for the event loop (no queue can build);
- order guard: a price that arrived more than max_exchange_lag_sec (3 s, owner setting, 0 = off) behind the
  exchange is not filled on: a fresh one is fetched;
- owner's note on a slipped fill now says how old the price was, how late it arrived, or "fetched fresh";
- GET /api/admin/feed-lag: wait inside the server and delay against the exchange, minute by minute.
Gate: run.sh 348/0 x2, masters 92/0 x2, timing 19/0 x2, guard 54/0 x2, weekly 6941/0, screens 33/0, site 333/0.
Owner's idea (longer wait; reject when the price moves against the house during it): NOT built, he wants to
confirm first.
- 4 Dec ~13:45 IST, owner: "make the fair price fill and stock future slippage live now". He will not switch stock
  futures off for the trader (no visible action against one account).
  - Stock futures: market slippage 0.10% (stock_fut_slippage_pct; index futures, options, MCX stay 0.02%).
  - Fair price fill (fair_gap_pct 0.05%): for NSE / BSE STOCK futures the usual gap future-to-stock is remembered
    (2-minute average, per side, sampled every second; the stock and every stock's nearest future are kept
    streaming). A market order, and a limit order the market has reached, is filled at the fair price when the
    book is more than 0.05% behind the stock in the user's favour; a limit the fair price has left keeps waiting.
    Never better than the book. Not for index futures (they lead the index), MCX, Currency, options, auto
    square-off, expiry. Owner's note shows the step; a user sees only the fill price. Both on the Settings page.
  - Not proven: that this trader reads the stock's price. The owner's notes on his fills will show it.
  Gate on the final code: run.sh 348/0 x2, masters 92/0 x2, timing 19/0 x2, guard 54/0 x2, weekly 6961/0
  (20 new fair-price and slippage checks), screens 33/0, site 333/0.
- 4 Dec 14:05 IST, owner: 'Yes match zerodha' — from 7 Dec 2026 intraday NSE / BSE F&O positions are squared off at 3:26 pm (every contract, also an index contract expiring that day; before: 3:35 pm, 3:20 pm for the expiring index contract). No new intraday order from 3:26 pm. Order sheet says 3:26 pm. Other segments and days before 7 Dec unchanged. Weekly sim 6962/0. Branch sq326; to be released after 11:50 pm tonight once the gate has passed.
- 4 Dec ~14:40 IST: owner: 'you can release before 11:52, just make sure no issues in rerun'. Gate: run.sh 348/0 x2, masters 92/0 x2, timing 19/0 x2, guard 54/0 x2, weekly 6962/0, screens 33/0, site 333/0 (rerun after removing the provider's name from a page comment and updating the ticket test). Released sq326.

## 5 Dec 2026 — the audit's held fixes released on the owner's word ("you can make the fix")
- security-fix/2026-12-05, all three: a triggered stop on a stock future takes the fair-price step; a resting
  order that would open a position is not filled on a price that arrived late; a stock future whose usual gap
  is not known yet takes no new position for up to 30 s ("No live price yet for this contract — try again in a
  few seconds"; exits never held).
- security-fix/2026-12-04, one of two: with the holding time on, no new intraday position in the last 60 s
  before the square-off time (test adapted to the 3:26 pm square-off).
- NOT released: the 'Price feed down' bar for a silent crypto / forex feed (f1c5ade) — its own note says the bar
  would show every night in the forex pause and all day on a forex holiday; the owner does not want the
  platform to look faulty. Told to the owner.
- Owner on the circuit question: "if its circuit then it should be strict" — the fair price stays as it is
  (no cap) when a stock stands at its circuit.
- The delay figures of a price (lag, xts, src) are no longer sent to browsers (ticks, snapshot, /api/instrument).
Gate: weekly 6980/0, run.sh 316/0 x2 (weekend count), masters 92/0 x2, timing 19/0 x2, guard 55/0 x2,
screens 33/0, site 336/0.
- 5 Dec ~11:35 IST: owner 'yes do it' — the refusal while a stock future's fair price is not known yet now reads 'Loading the latest price for this contract. Please try again in a few seconds'. Weekly 6980/0, run.sh 315/0 and 316/0, masters 92/0 x2, guard 55/0 x2, timing 19/0 x2 (text only; screens and browser checks not rerun). Released.

## 5 Dec 2026 (afternoon) — owner: "don't offer contracts that are viable to frontrunning ... I don't want to be gamed, period"
- Released: a STOCK future takes a new position only while the gap between its buying and selling price is at
  most 0.05% and it traded in the last 30 s (stock_fut_max_spread_pct, stock_fut_max_trade_age_sec; both on the
  Settings page, 0 = as other futures). The refusal is the thin-liquidity message without figures. Exits never
  refused. Evidence: the watched trader's 63 stock-future fills had a median gap of 0.095%; 52 were wider than
  0.05%. Cost told to the owner: AJ's and Anshulji2's GODREJPROP futures (gaps 0.06-0.17%) are refused too.
  Gate: weekly 6986/0, run.sh 316/0 x2, masters 92/0 x2, guard 55/0 x2, timing 19/0 x2, screens 33/0, site 336/0.
- Owner then asked for a design in which nobody can trade on a price that is behind ("reject a scrip that is
  behind the price feed"). In progress: an order is filled only on a price the exchange stamped after the order
  arrived, else on the standing price once the feed is proven healthy over the wait, else refused as not
  available; per-user markout record. Not released; the owner is told before it is.
- 5 Dec evening, branch `causal`, BUILT AND TESTED, NOT RELEASED (owner to say yes):
  - engine.price_after: an order and a waiting order (entry or exit) on NSE / BSE / MCX / Currency is filled
    only on a price the exchange stamped at or after the order arrived; if the contract sends nothing new for
    causal_wait_sec (2.5 s after the 1.5 s wait) the standing price is used only if feed.healthy() (something
    received in the last 5 s, no wait above 1 s inside the server in the last 10 s, median delay against the
    exchange at most max_exchange_lag_sec); else one fresh quote, taken only if stamped around or after the
    order; else refused: "This contract is not available for trading at the moment. Please try again shortly".
  - app/markout.py: table markouts, price 5 / 30 / 60 s after every real user's fill; GET /api/admin/markouts;
    flagged users (>= 20 fills, >= 0.05% ahead on average and >= 65% ahead after 30 s) in the daily watch.
  - Owner's note on a slipped fill says how its price was vouched for (born after / unchanged / fetched).
  Gate: weekly 6991/0, run.sh 316/0 x2, masters 92/0 x2, timing 26/0 x2, guard 65/0 x2, screens 33/0, site 336/0.
  Not provable off the live feed: the broker's exchange stamps in every segment, the health test's behaviour at
  the opening. Crypto and Forex are not covered (no exchange stamps).
- 5 Dec 17:55 IST: owner said 'Yes'. Released branch causal (fill only on a price born after the order; stream health; markout record).
- 5 Dec evening, owner: "Want the checks to all test this during market hours never be able to frontrun".
  Branch `redteam`, BUILT AND TESTED: app/selfattack.py, the live self-attack (dry run). On the live feed, in
  market hours, the site plays two front-runners against itself — "stock jumped" (0.15% in 2 s -> trade its
  future) and "trade through the book" (last trade 0.03% outside our book) — with no account, order or coin:
  the fill is worked out through the real rules (1.5 s wait, price_after, thin_futures_check, fair_unknown,
  fair_fill, slip), the price is read 5 / 30 / 60 s later, and the attacker "closes" after 60 s at the book
  with slippage and commission. Owner only: GET /api/admin/self-attack (?day=YYYY-MM-DD). A line per attacker
  in the 15:50 daily watch on every trading day; "A GAP IS OPEN" when an attacker made money over >= 30
  attempts or was ahead like a front-runner (>= 0.05% and >= 65% after 30 s). Changes nothing for any user.
  Gate: weekly 7002/0, run.sh 316/0 x2, masters 92/0 x2, timing 26/0 x2, guard 67/0 x2, screens 33/0, site 336/0.
  Release: after 23:50 IST (not urgent; markets shut until Monday). Not covered: crypto and forex.
