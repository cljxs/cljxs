# Handoff: Ace, Belfort and Bolt (and their Coach)

Written 2026-10-21 by the Claude session that built most of this repo, for a
new chat that will look after the three paper-money agents: **Ace** (sports
bets), **Belfort** (stocks) and **Bolt** (crypto), plus the **Trading
Coach** that journals Belfort's and Bolt's trades. Read it top to bottom once;
the rest of the repo will make sense after.

- This repository, on the branch everything lives on:
  https://github.com/cljxs/cljxs/tree/claude/ai-agent-ecosystem-setup-0280zz
- This note as raw text (easiest for another AI to read):
  https://raw.githubusercontent.com/cljxs/cljxs/claude/ai-agent-ecosystem-setup-0280zz/HANDOFF-ACE-BELFORT-BOLT.md
- Read before changing anything: [CLAUDE.md](https://github.com/cljxs/cljxs/blob/claude/ai-agent-ecosystem-setup-0280zz/CLAUDE.md)
  (how to change things without breaking them) and
  [ROUTING.md](https://github.com/cljxs/cljxs/blob/claude/ai-agent-ecosystem-setup-0280zz/ROUTING.md)
  (which files, anchors and tests each agent touches - start there instead of
  reading the repo). In a Claude Code session on this repo both load by
  themselves.

The repository is **public**. Nothing secret is in it and nothing secret may
ever be put in it: no API keys, tokens, passwords, IP addresses, email
addresses, or live data from the agents (books, bets, reports are gitignored).

**All money here is paper.** No brokerage, exchange or sportsbook is
connected. Nothing in this repo can place a real order or wager, and nothing
should be added that could.

---

## 1. Who the owner is, and how to work with them

- **Not a programmer.** Explain in plain words; say what a timer, a commit
  or a "stop" does. Short answers with the outcome first.
- **Works from an iPad**: Termius (terminal) to reach the server, Safari for
  the web pages.
  - **Every command you give must be ONE line**, and give it in a code block
    to paste: the terminal flattens multi-line pastes, and the iPad keyboard
    turns `--` into a long dash when typed (they paste commands rather than
    type them).
  - Pages must work on a tablet and a phone.
- **They like to choose.** For anything sizeable, give 2-4 options with a
  recommendation. They often bring a prompt or idea from another AI (or a
  friend's bot, "Trev") and want your honest view of it, not agreement.
- **Money matters.** Say what something costs before building it, build caps in.
- After each piece of work they expect: tested, committed and pushed to the
  branch above, then the single-line commands to run on the server.
- **Say "verified" (you ran it and read the output) or "believed" (it should
  work)** - every bad surprise here came from believed presented as verified.
- When they decline something ("No not right now"), do not raise it again
  unprompted.

---

## 2. The ecosystem, briefly

One Ubuntu server (a DigitalOcean droplet), repo cloned at `/root/ecosystem`.
Each agent wakes on a **systemd timer**, does its work by **calling Python
scripts** in `scripts/`, and **a verifier script judges the cycle by what is
on disk**, not by what the agent says.

Other agents (not yours, but they share the server, the budget and the web
app): Peter (NFL/NBA props), Scout and Emily (Etsy shop), Paul (local-business
websites), Clip (video clips), Stan, the Agent Room, and Fury, the manager (the GM was retired into him on 2026-10-30). ROUTING.md
has a row for each.

**Which engine wakes a model** is `tasks/engines.json`, read only by
`scripts/wake.py`. Ace and Belfort run on **Haiku on the owner's Claude plan**
(`claude -p`, max 40 turns); if the plan refuses a wake before it starts it
falls back to OpenClaw on OpenRouter. Bolt's news book asks the plan one
question at a time (Haiku, 1 turn, no fallback). The Coach asks Sonnet one
question a week (no fallback). `python3 scripts/wake.py engines` shows what
runs where; `python3 scripts/wake.py check` tests the plan's login.

**The Command Deck** is the web app: `mission-control-api/` (Node/Express,
port 3001, reachable from the iPad over Tailscale). The JavaScript holds no
rules - each route runs the Python script that owns the answer and returns its
JSON. Pages and their village houses:

| Page | Module | Page file | Agent |
|---|---|---|---|
| `/ace` | `mission-control-api/ace.js` | `public/ace.html` | Ace |
| `/markets` | `mission-control-api/belfort.js` | `public/markets.html` | Belfort |
| `/bolt` | `mission-control-api/bolt.js` | `public/bolt.html` | Bolt (both books) |
| `/coach` | `mission-control-api/coach.js` | `public/coach.html` | Trading Coach |

`/village` is a pixel-art map; each agent's house opens its page in a frame
(`mission-control-api/public/village.html`: `const NAV`, `const FRAMES`).
A changed `public/*.html` needs only a reload; a changed `.js` module needs
`python3 scripts/restart-deck.py` (never `systemctl restart` - it kills jobs
the Deck started).

**Free, always-safe checks** (no AI woken, no money):

    python3 scripts/preflight.py      could each agent run? (files, units, model, credit)
    python3 scripts/health-check.py   did it run? (systemd vs disk vs Deck)
    python3 scripts/budget.py         today's OpenRouter spend vs the cap
    python3 scripts/last-run.py <agent>   what the agent actually did on its last wake

**Money for AI:** OpenRouter's shared daily budget is $1.50 (`tasks/limits.json`);
the agents on the Claude plan spend none of it unless they fall back. Cost
scales with **turns**, not tokens - a loop is the most expensive bug there is.

---

## 3. Ace - paper sports bets (NBA, NFL, college football)

$10,000 paper bankroll, flat **$100** bets, max 4 open. **Code keeps the
money** (`scripts/ace-book.py`); Ace never writes a number into the bankroll.

**The scientific frame - do not break it.** `agents/ace/PREREGISTRATION.md`,
frozen **2026-10-01 until 2026-12-01**: what is measured and the pass/fail
lines, written before the results so they cannot be fished. **Changing a
betting rule before 2026-12-01 restarts the clock** (results under two rule
sets cannot be added). Only bug fixes, each logged in that file with its date.
If the owner asks for a rule change, tell them this first and let them choose.

- **Gate 1 - blind forecasts:** before seeing any price, Ace gives every game
  on `data/blind.json` the home team's chance. Brier score vs DraftKings'
  no-vig chance, after 300 finished games. Fail = Ace is a data tool, not a
  forecaster.
- **Gate 2 - closing-line value (CLV):** did the price taken beat the close,
  Pinnacle's especially. 150 bets for a first read, 200 for a verdict.
- **Six no-AI bettors** (`scripts/ace-baselines.py`) bet the same games by
  fixed rules; if the mechanical fresh-news bettor matches Ace, the AI adds
  nothing. The sixth, `underdog` (owner 2026-10-29: the close underdog,
  38-48%, game day from 10:00 ET), is the strategy run beside him to compare
  on profit. Each has a tab on Ace's page (`/api/ace/no-ai` <- `ace-baselines.py
  board`): records side by side, and every open and settled pick.
- **Evidence stop reached, betting restarted (2026-11-06):** 60 bets at -5.30%
  closing-line value stopped him; the owner kept the blind estimates and
  restarted betting ("keep the estimates but don't stop the betting"). The
  stop counts again from that day (`ace-judge.py EVIDENCE_FROM`).
- **Looking for an edge** (`scripts/ace-edge.py`, read-only, owner 2026-11-06):
  every bettor side by side; every bet they made pooled; and both sides of
  every game 6 hours out - grouped by sport, favourite or underdog, home or
  away, time before, the move in the 2 hours before, Pinnacle against
  DraftKings. An idea needs 30+ bets, a positive closing-line value and money
  in both halves.
- **Grading (bug fixed 2026-11-04):** a bet is graded by its own game id
  only, never before its start (`ace-book.py find_result`, `outcome`). A
  wrong settle is corrected, never erased: `ace-book.py regrade` lists any
  settled bet its own game now grades differently, `--apply` writes a
  `correct` event beside the old settle (`fold` uses the latest). First use:
  MIL @ TB's second game, booked won from the first night's score.
- **What his record says** (`scripts/ace-study.py`, read-only, owner
  2026-10-29: find a second strategy to run beside him; better = more
  profit): profit split into closing-price worth + luck, his blind forecasts
  against the market (is his number squeezed toward 50-50, does it carry
  anything the market's does not), where the money went, and candidate rules
  replayed at the price when he estimated - in-sample ideas, not proof.
- **Stops:** fault stop at -30% of the start; evidence stop after 60 bets with
  average CLV at or below zero. Both refuse new bets; the owner decides.

**How bets are made since 2026-10-12:** the *math rule* bets from the blind
estimates - the estimate is pulled 60% toward the market, must still clear it
by 2 points (or 3%) with positive expected value, sides priced 30-75% only.
`ace-judge.py blind` places them the moment the last estimate is in. Since
2026-10-29 each estimate names its team (`"1:BUF:55"`, `BLIND_EXAMPLE` in
ace-judge.py) - bare home chances went in the wrong way round. News is
optional. (Under the old cited-news rule there was not one bet in a month.)
A **focus day** (`scripts/ace-focus.py`) points Ace at one sport and a short slate.

| Timer (Eastern) | Runs | Costs |
|---|---|---|
| `ace-fetch` every 30 min 09:00-23:30 | `scripts/ace-fetch.py`: ESPN data, grades finished bets, runs the no-AI bettors, writes the blind sheet | nothing |
| `ace-close` every 5 min 10:00-23:55 | `ace-fetch.py --close`: re-prices games starting within 2 h (the closing line) | nothing |
| `ace-cycle` 11:30 and 23:30 | `scripts/ace-cycle.sh` -> wake.py -> Ace, then `scripts/ace-verify.py` | 2 plan wakes a day |

**Ace Props (2026-10-26, owner, from a TikTok - option A):** `scripts/ace-props.py`
bets NBA player points milestones (DraftKings' 15+/20+/25+ ladder, free through
ESPN) by plain code: opponent bottom 10 at the player's position (G/F/C, this
season's games), his hit rate against those defences this season shrunk 60%
toward the price, any number of games, -400 to +400, +2 pts. (Until
2026-11-03 it was the last 40 games across seasons and 10+ games; after 0-10
the owner made it this season only, no minimum or maximum - `season_start`.) At most 2 a day, $100, page `/ace-props` (a
button on Ace's page, and in the village menu). Its bets go into Ace's
`bets.jsonl` as `book: "props"`: his bankroll, none of his measures (cap, fault
stop, CLV, baselines, coach) - `ace-book.py is_props`. Own stop at -$1,000,
counted on bets placed since the 2026-11-03 rule change (`STOP_FROM`; the old
rule had lost its $1,000, 0-10, and the owner chose a fresh count).
Logged in the preregistration as not a rule change. `ace-props.py show`.

Since 2026-12-04 (owner: "what odds would it need to be a CLV of +1.5-+19%,
that what i want it betting") the bar is a worth band, not +2 points: at the
shrunk chance the price must be worth +1.5% to +19% (decimal x chance - 1).
Over +19% is refused as too good to be true - the market likely knows
something. Of the rungs inside the band it bets the shortest price; across
players the likeliest first. Replay on the 37 bets since 2026-11-03: 34 were
"worth" over +19% by its own numbers. `STOP_FROM` moved to 2026-12-04, so
the stop, the "since" tiles and the What's-winning box count the new rule only.

The minutes model (owner, 2026-12-03, step 1 - replay only, it does not bet):
`ace-props.py replay-model`. Expected points = his points a minute this season
(recent games weigh more) x his last 5 games' minutes x the opponent's points a
minute allowed to his position against the league (a scale, pulled to 1 while
the defence has few games); a normal spread turns that into each line's chance.
On this season's 322 games (replayed here from ESPN): Brier 0.2016 against
0.2599 for the current rule on the lines it could bet - better by more than
luck, most of all on 1-game records (0.206 vs 0.397) - and 0.2013 against
0.2053 for his plain hit rate in all games. The spread (`SPREAD_PRIOR_K`) was
chosen on the season's first half and judged on the second.

Since 2026-12-03 (option C) it bets on the model: `judge_model` replaces the
old hit-rate `judge`; `model_state_before` builds the same state the replay
learns from (`model_add_game`, one place) from this season's games before the
day; the defence is the scale, no longer the bottom-10 cut-off. The pull to the
price, the worth band, the shortest price and the caps are unchanged. A
calibration correction was tried (logit, chosen on the first half) and left
out: on the second half it moved Brier 0.2010 to 0.2009 and over-corrected the
ends. On the 2026-12-03 slate it judged 378 lines, 81 inside the band; the
shortest-price choice lands near the -400 cap (Davion Mitchell 10+ at -396).

Step 2 (option C: a factor goes in only if the replay shows it helps, judged on
the season's second half with whole-game luck ranges). Usage went in: points =
his shots a minute (FGA + 0.44 FTA, recent games weigh more) x minutes x his
points a shot, pulled toward the league's by 100 shots (`PPS_PRIOR_SHOTS`) x
the defence scale. Second half 0.2010 -> 0.1996 (luck -0.0023 to -0.0005);
all lines 0.2013 -> 0.1983. Pace (+0.0002) and a starter teammate out
(-0.0002) were inside luck and left out. Box-score rows carry shots as an
eighth figure (`shots_of`); rows saved before have seven and `fill_shots`
reads those games once more (each run, and `boxscores`). A player with any
game lacking shots, or no league figure yet, falls back to points a minute.

**Line Shopper (2026-11-11, owner, from WinnerOdds' True Odds Calculator):**
`scripts/ace-shop.py`. Pinnacle's moneyline with its margin taken out five
ways (equal margin, additive, Shin, odds ratio, log - the page's methods;
its "margin proportional to odds" equals additive), against the best fresh
price at nine US books (DraftKings, FanDuel, BetMGM, BetRivers, theScore
Bet, Hard Rock, Bally, betPARX, Fliff - Caesars and Fanatics are paid-plan
only). Bets when a price is worth +2% under EVERY method. The guards
(owner's option B, 2026-11-11): a US price counts however old its stamp (a
slow price is the edge); Pinnacle's must be under 60 minutes old; and the
crowd check - Pinnacle's no-vig chance within 3 pts of the median of the US
books' (at least 2), else Pinnacle is taken to be stale and nothing is bet.
Also refused: worth over 10% (a wrong line), a true chance outside 20-80%.
`check` prints each book's price ages, to see what the stamps really mean. One a game, 5 a day, $100, NFL/NBA/college football. Its OWN
paper $10,000 in `agents/ace/state/shop/` through ace-book.py - Ace's book,
bankroll and preregistered measures never see it. Graded by Pinnacle's
close, the worst method again. The second free Odds API account
(`ODDS_API_KEY_NFL`, never Ace's key): one credit per sport per check (ten
bookmakers count as one region - verified in the API docs), four checks a
day, a close call per sport per bet window; `ace-shop.py check nba` spends
one credit to show which books answer and the best edges. A tab on Ace's
page ("Line Shopper"), merged into `/api/ace/no-ai` by ace.js. The margin
methods are pinned to the page's own example in tests/test_ace_shop.py.

Scripts: `ace-judge.py` (blind/list/bet/pass/rest/verdict/mark - Ace's only
way to record judgements), `ace-book.py` (the money, from `state/bets.jsonl`),
`ace-clv.py` (CLV and Brier; `closing` decides what counts as a close: the last 60 minutes before the start and after the decision it grades - logged as a bug fix 2026-10-26), `ace-sharp.py` (Pinnacle prices from The Odds
API; key `ODDS_API_KEY` via `scripts/set-credential.py ace ODDS_API_KEY`;
`ace-sharp.py budget` shows credits; the daily decision snapshot is 2:30pm ET, but 10:30 CT on college football Saturdays - `EARLY_DECISION`, owner 2026-10-26 - and `ace-cycle.sh` runs the fetch and waits for it before every wake), `ace-baselines.py`. Data: ESPN's public
API through `site.web.api.espn.com` (the usual `site.api.espn.com` host is
blocked from datacentre IPs). Rules for the model:
`agents/ace/_ace-agents-header.md`. Tests: `tests/test_ace_board.py`, and
`tests/test_parsers.py` classes starting `Ace`.

---

## 4. Belfort - paper swing trader (stocks)

$10,000 paper portfolio, a watchlist of 79 names in 14 groups (chips, software,
space, quantum...). The model decides *what* and *why*; **every change to
the book goes through `scripts/belfort-trade.py`**, which does all the money.
This exists because a hand-kept book once read **-41%** when the real loss
was under 4% (sales never credited to cash).

| Timer (Eastern, Mon-Fri) | Runs | Costs |
|---|---|---|
| `belfort-fetch` every 10 min 09:00-16:50 | `scripts/belfort-fetch.py`: quotes, indicators, news, earnings, candidates | nothing |
| `belfort-exits` every 10 min 09:45-15:55 (since 2026-10-22) | `belfort-trade.py exits --apply`: the sell rules, by code | nothing |
| `belfort-cycle` 09:35, 12:00 (since 2026-10-22) and 15:55 | `scripts/belfort-cycle.sh`: exits, then wake.py -> Belfort, then `scripts/belfort-verify.py` | 3 plan wakes a trading day |
| `belfort-review` 1st of the month 08:05 | `scripts/belfort-learn.py review --write`: the monthly review of his record | nothing |

**Exits (code, before every wake and every 10 minutes):** each position's own stop
(2x its average daily move under the price paid, 5-15%; older ones -10%);
take half at +20% and let the rest run; once +8%, the stop trails the best
close by 8%, never below cost (owner, 2026-10-22, from the replay: the trail
was 10% or the stop's own distance, and half was sold at +25%); dead money (within 2% after 8 trading days and behind QQQ)
sold. Only a **broken thesis** is the model's own exit.

**Entries (model, at most one a wake):** trend (price > SMA20 > SMA50), RSI
40-65 with MACD positive, a **catalyst cited by headline id** from that
name's news under 7 days old, written as `TYPE: fact`, and a score of 7+/10.
Code refuses: over 25% in one name, under 5% cash, over 40% in a cluster,
more than 8 names, buying in an unfavourable market regime (the name's index below its
falling 50-day average - QQQ alone since 2026-10-28; since 2026-11-04 each name by its own
index, `index_for`: tech and growth by QQQ, `SPY_CLUSTERS` - healthcare, financials,
industrials and energy, consumer and retail, fintech, drones and defense - by SPY, after QQQ
fell while SPY rose and health-care and travel names were blocked for tech's weakness;
`BREADTH` in belfort-trade.py, and `belfort-learn.py blocked` measures each breadth on his
passes, by QQQ), a name reporting earnings within 5 trading days, or more than a
1% portfolio risk at the stop (`belfort-trade.py size SYMBOL` gives the most
allowed). He also writes a score and reason for every candidate he passed on
(`state/calls.txt` -> `belfort-trade.py calls`) - the owner reads those on
the Markets page. **A no-AI "shadow" book** trades the same candidates by the
mechanical rules beside him (`belfort-trade.py shadow`); it has done worse
than Belfort, which is what prompted Bolt's news book. `belfort-learn.py`
gives him his record (by catalyst type and score) as evidence, never as a rule
change - rules change only when the owner changes them.
`python3 scripts/belfort-learn.py replay` (2026-10-22) walks every position he has
held through real daily prices under the sell rules now and before 2026-10-22
(`--trail N` tries any trail); it changes nothing.

**Reddit chatter (owner, 2026-10-26)**: `belfort-cycle.sh` puts a REDDIT block
in his wake message - `scripts/reddit_search.py belfort`, the names he holds
and weighs, read through web search once a day (Reddit's own API is closing).
Background only: a buy still cites a news.json headline, checked by code. Ace
gets none until after his 2026-12-01 read-out (his inputs are frozen).
**OFF since 2026-10-26**: Claude's web search cannot reach reddit.com at all, so
`reddit_search.ENABLED` is False and nothing is asked until another search is chosen.

**Three ideas from TradingAgents (owner approved 2026-10-26)**, all for
grading, none changes a rule:
* **Beyond SPY.** Every buy, sale and call keeps SPY's price (`spy_now`), and
  `closed_trades` gives each trade `spy_pct` and `vs_spy` (`spy_move`; older
  trades use SPY's closes on the two days). His wake record and the monthly
  review show it.
* **The case against.** After his wake, `belfort-cycle.sh` runs
  `belfort-trade.py bear`: each buy of that wake is put to his own model on
  the plan as one question (worry 1-5, a risk, why), using only what was known
  when he bought. It's kept on the BUY trade, and he never sees it. Unanswered
  questions are written down, not retried. `bear --test` asks about his latest
  buy and writes nothing.
* **Point in time.** `pass_outcomes` measures only on final closes
  (`et_time.final_bar_day`): the 10-day marks were being read at the 09:35
  wake from today's half-formed bar. A call with no saved price is based on
  the last close before it. Rows measured before the fix are measured again
  (`MEASURE_VERSION`). The Coach's "early exit" reads the close on the day of
  the sale, not the price whenever the journal ran.
The Coach shows all three: vs SPY and the case against on each journal row,
"Against the market", "Case against" patterns and "Names he passed on" (got
away / dodged) in the daily analysis. The Sunday question gets `against_spy`
and `passed_on` too.

Rules for the model: `agents/belfort/_belfort-agents-header.md`. Tests:
`tests/test_parsers.py` classes starting `Belfort` and `TheMarketsPage`.

---

### Belfort Quick - short swings on his stocks, plain code (2026-11-06)

`scripts/belfort-quick.py`, its own $10,000 in `state/quick-portfolio.json`,
run by `belfort-exits` every 10 minutes (`tick`). Owner's brief: like Bolt
Quick - a 5% target, Bolt Quick's stop - with its own entry and exit rules
instead of Belfort's market check. Chosen: his 79 stocks; up to 10 trading
days; 15/20/25/30% of the account at a score of 7/8/9/10, at most 4 held and
2 from one cluster; no new buys on a day SPY is down 1.5%+. The score buys a
pullback in an uptrend on the day it turns up (`score`); never near earnings
(Belfort's `earnings_soon`), up 7%+ on the day, or a stock moving under 1.5%
or over 6% a day (`refusal`). Exits: stop -2.5% trailing 2.5% (breakeven at
+2.5%), all sold at +5%, 10 trading days, out the day before earnings.
One buy a day, at the 15:30 ET check: `belfort-quick.py replay` over two
years of Yahoo daily prices (2025-02 to 2026-11, a day touching both stop
and target counted a loss) made +24.1% against SPY's +22.5%, worst fall
7.6%; three checks a day made +18.8% with a 20% fall, and the owner chose
one. Quick tab on the Markets page; Belfort's coach journals it.

## 5. Bolt - paper crypto, plain code (two books)

**No model trades Bolt** (`agents/bolt/NO_MODEL`): every rule is a formula in
`scripts/bolt.py`, run by `bolt-cycle` **every 10 minutes**, free.

- Ten coins (BTC, ETH, SOL, BNB, XRP, ADA, AVAX, LINK, DOT, LTC), one
  CoinGecko call a tick; 20- and 50-hour averages from 7 days of hourly prices.
- **Buys** every 1.5 hours (00:00, 01:30 ... UTC): at most one coin, the best
  scoring 7+ on a 10-point rubric, 15% of the account, keeping 5% cash; no buy
  of a coin up 20%+ on the day.
- **Exits, every tick (swing exits since 2026-10-19):** stop -8%; trailing stop
  8% under the best price since buying (only rises); 14-day time limit; BTC
  down 5% on the day sells every other coin. Fills at the tick's price with a
  0.1% fee each way.
- **Take profit and buy back (owner, 2026-10-30):** at +10% on the average
  price paid, 3/4 is sold and the quarter kept trails 5% under its best
  (`TAKE_PROFIT_PCT`, `TAKE_FRACTION`, `KEPT_TRAIL_PCT`). A coin with profit
  taken may be bought again on a 7+, back up to 15% of the account
  (`top_up`): the price paid becomes the average, and the stop, the target
  and the 14 days restart. Chosen by `python3 scripts/bolt.py replay` (run()
  over 90 days of hourly CoinGecko prices): trail only +$553, sell all at
  +10% +$1,092, this +$1,181. Re-run it to check the rules on new prices.
- Down 15%: no buys for 24 hours, then he restarts counting by himself.
- **Bolt + News, a second $10,000 book** (2026-10-16): the same rules and exits,
  but before a buy the coin's last 48 hours of headlines (CoinDesk,
  Cointelegraph, The Block, Decrypt) go to Haiku on the Claude plan as one
  question; code buys only on a 7+ that cites one of those headlines, with no
  bad news. At most **5 questions an Eastern day** (`NEWS_WAKES_PER_DAY`).
  Exits never wait for a model. The two books side by side say whether news
  helps crypto.
- **Bolt Quick, a third $10,000 book (owner, 2026-11-03):** small moves, a
  tight stop, bigger buys for better scores - `QUICK_RULES`: stop -2.5% under
  the price paid, trailing 2.5% under its best since 2026-11-05 (up 2.5% = at
  breakeven; replay -$136 against -$168 without), all sold at +5% (2:1), sold after 5 days, buys of
  10/15/20/25% of the account at scores 7/8/9/10 (`SIZE_BY_SCORE`). Same coins,
  score, ticks and breakers. run() trades it inside `rules(QUICK_RULES)`, the
  same mechanism the replay uses; files `state/quick-portfolio.json`,
  `quick-equity.jsonl`; a "Quick book" tab on Bolt's page; journaled by Bolt's
  coach as `bolt-quick`. Replayed first over 90 days to 2026-10-30: -$168
  (Bolt +$1,181); the owner chose to run it on paper anyway as the live test.
  `bolt.py replay` shows it beside Bolt's rules.

Commands: `python3 scripts/bolt.py show` (the book in words), `check` (does it
balance?), `board` (the screen's JSON). Pause: `systemctl stop bolt-cycle.timer`.
Tests: `tests/test_parsers.py` classes starting `Bolt`.

The owner tested a "7-day buy filter" for Bolt (2026-10-19) and said **"No
not right now"** - do not re-propose it unprompted.

---

## 6. The Trading Coach (Belfort and Bolt)

`scripts/coach.py`, page `/coach`. From the owner's own prompt (2026-10-19):
journal every trade, analyse daily **without changing any rule**, and every
Sunday propose STOP / START / CONTINUE / updated rules.

- **The journal and the daily analysis are code** (`coach-daily`, 00:20 ET):
  every trade read from the agents' own books, and the mistakes a script can
  see (a loss past the stop, a buy under the bar, chasing, an early exit, a
  gain given back), each with its number. Belfort is judged against his widest
  stop (15%).
- **The weekly review** (`coach-weekly`, Sunday 20:10 ET) asks Sonnet on the
  plan one question with the week's measured numbers and the current rules.
  Fewer than 5 closed trades in the week: no proposals (noise). The answers
  are **proposals only**, saved for the owner; nothing edits a rule. The
  first real Sunday review is **2026-10-25**.
- **Ace too (2026-10-22, owner's option A):** his settled bets are journaled
  from `ace-book.py`, each with its edge (`ace-judge.py bar`) and closing-line
  value (`ace-clv.py headline_clv`). The daily mistakes for him are "beaten by
  the close" and "bet under the bar" - never a plain loss. Until
  `ace-judge.py FROZEN_UNTIL` (2026-12-01) the Sunday review only comments on
  him, under its own heading, and proposes nothing; after it he is reviewed
  like the others. `coach.py backfill --book ace --since YYYY-MM-DD` journals
  his past days and keeps every other book's saved rows.
- **Three coaches since 2026-10-23** (owner: "all separate from each other"):
  Belfort, Bolt (both books together - they are one comparison) and Ace each
  keep their own files in `coach/<name>/journal` and `coach/<name>/weekly`,
  and each Sunday question sees only its own agent's numbers and rules
  (`COACHES`, `rules_for`). The one combined journal was split once by
  `coach.py split` (it also runs by itself); the old files are in
  `coach/combined-before-split/`. The Coach page has a Belfort / Bolt / Ace switch.
- Commands: `python3 scripts/coach.py journal`, `daily`, `weekly --dry` (each takes `--coach`), `backfill`, `split`, `show --json`.
  Tests: `tests/test_coach.py`.

---

## 7. The rules this ecosystem paid for (apply them here)

1. **A model will claim work it did not do.** Every cycle is judged by a
   verifier reading the disk (`ace-verify.py`, `belfort-verify.py`,
   `scripts/signoff.py`). Never trust a report's prose.
2. **Anything a script can compute exactly belongs in a script.** Prices,
   P&L, stakes, sizes, CLV, stops - code. Bolt has no model at all for this reason.
3. **One fact, one place.** `belfort-verify.py` imports `book_gap` from
   `belfort-trade.py` rather than restating it. Import, never copy.
4. **Times are Eastern, stored as UTC.** `scripts/et_time.py` owns the clock and
   the wake slots, and `_meta.json`'s `report_name` is the report filename -
   agents filed reports under the wrong date twice by reading the UTC clock.
5. **Exits are code, not the model's discretion** - Belfort's sell rules were
   only followed once they moved into code.
6. **Tests use real captured data** (`tests/fixtures/`: ESPN payloads,
   `_meta.json`, CoinGecko replies). Every test names the bug it guards and was
   checked by putting the bug back. Run before a push:
   `python3 scripts/run-tests.py --changed` and `python3 scripts/check-secrets.py`;
   for money-touching changes, the full `python3 scripts/run-tests.py` too
   (CLAUDE.md, "Running the tests", says which and why).
7. **Changing an agent's instructions:** edit `agents/<name>/_<name>-agents-header.md`
   (AGENTS.md is generated), then on the server `scripts/deploy.sh <name>`.
8. **Credentials never leave the server.** `agents/<name>/state/credentials.env`,
   mode 600, entered by the owner with `scripts/set-credential.py`. Never ask
   for a key in chat; never print one.
9. **Never `pkill -f` a pattern** on the server - it has killed the session
   running it. Stop processes by PID.
10. **Every commit ends with the session's attribution lines; no model names in
    commits, code or pull requests. Pull requests only when the owner asks.**

---

## 8. Open threads (check with the owner; some may already be done)

- **Coach deploy:** `scripts/deploy.sh coach` on the server, and the first
  journal backfill, were given to the owner on 2026-10-20 - confirm the
  `coach-daily` and `coach-weekly` timers exist (`systemctl list-timers | grep coach`).
- **Bolt's swing exits** (2026-10-19) take effect on `git pull` - `bolt.py show`
  shows the trailing stop on each position when they are live.
- **First Coach weekly review: Sunday 2026-10-25.** Read it with the owner; it
  proposes, the owner decides, a rule changes only by a commit.
- **Ace's preregistration runs to 2026-12-01.** Plan the read-out of Gate 1
  (300 games) and Gate 2 (150-200 bets) with `python3 scripts/ace-clv.py` and
  `python3 scripts/ace-baselines.py report` when the samples are there.
- A model-trial comparison exists (`scripts/model-trial.py`) if the owner asks
  whether a different model would do better; cost scales with turns.

---

## 9. Links

- Repo (branch): https://github.com/cljxs/cljxs/tree/claude/ai-agent-ecosystem-setup-0280zz
- CLAUDE.md: https://github.com/cljxs/cljxs/blob/claude/ai-agent-ecosystem-setup-0280zz/CLAUDE.md
- ROUTING.md: https://github.com/cljxs/cljxs/blob/claude/ai-agent-ecosystem-setup-0280zz/ROUTING.md
- Ace's preregistration: https://github.com/cljxs/cljxs/blob/claude/ai-agent-ecosystem-setup-0280zz/agents/ace/PREREGISTRATION.md
- The agents' rules: `agents/ace/_ace-agents-header.md`, `agents/belfort/_belfort-agents-header.md`, `agents/bolt/README.md`
- ESPN's public API (unofficial): `site.web.api.espn.com`; The Odds API: https://the-odds-api.com
- CoinGecko API: https://docs.coingecko.com
- Claude Code on the web: https://code.claude.com/docs/en/claude-code-on-the-web
