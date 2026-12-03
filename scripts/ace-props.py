#!/usr/bin/env python3
"""
ace-props.py - Ace Props: NBA player points milestones, by plain code, as a
separate book on Ace's bankroll.

    ace-props.py run [--part early|late] [--dry]   settle, refresh, then bet up to the day's cap
    ace-props.py close            settle what finished; keep each open bet's latest price (its close)
    ace-props.py scan             today's board without betting, saved for the page
    ace-props.py boxscores [--since YYYY-MM-DD]   fill the box-score store (the first run reads last season)
    ace-props.py board --json     what the page draws
    ace-props.py show             the book in words

SINCE 2026-12-03 (owner, option C, after `replay-model`): each line's chance
is the minutes model's - his points a minute this season (recent games
weigh more) x his last 5 games' minutes x the opponent's points a minute
allowed to his position against the league - not his hit rate against the
bottom-10 defences, which on this season's 322 games forecast worse by
more than luck (Brier 0.260 against 0.202 on the lines it could bet). The
pull toward the price, the worth band, the shortest price in it and the
caps are unchanged. What follows is how it began.

THE IDEA (owner, 2026-10-26, from @linemakersports on TikTok, "Easiest Way
to Predict an NBA Players Points"): pick a player whose opponent is bottom
10 in the league at defending his position; his "true chance" of clearing
each alternate line (15+, 20+, 25+ ...) is how often he cleared it against
bottom-10 defences at his position; bet when that beats the chance the
price implies.

THE GUARDS (owner's option A, against the two ways that rule fools itself -
twenty games is a small sample, and the best-looking edge of hundreds each
day is mostly the luckiest one):
  * the hit rate is pulled SHRINK of the way back to the market's chance,
    as Ace's own estimates are;
  * this season's games only, as many or as few as there are (owner,
    2026-11-03, after 0-10: "games from this season only no minimum or max
    amount of games needed for a bet" - last season's games were most of
    every hit rate, and a player's role changes between seasons);
  * no price shorter than MAX_FAVOURITE or longer than MAX_LONGSHOT;
  * the price must be worth WORTH_MIN_PCT to WORTH_MAX_PCT at the shrunk
    chance - decimal x chance - 1 (owner, 2026-12-03: "what odds would it
    need to be a CLV of +1.5-+19%, that what i want it betting"). Under
    the floor it is not worth it; over the ceiling it is too good to be
    true - the market most likely knows something (an injury, a role) the
    box scores do not. Until 2026-12-03 the bar was +2 points of chance and
    nothing capped it: 34 of 37 bets since 2026-11-03 were "worth" over
    +19% by the bot's own numbers. Of the rungs inside the band it takes
    the shortest price (the owner's choice), and across players the most
    likely to land.

THE DATA is free and ESPN's: DraftKings' "Points Milestones" ladder with its
prices (sports.core.api.espn.com propBets - for the NBA they carry prices),
and every box score, which gives both halves of the rule at once: points
allowed to guards, forwards and centres (ESPN labels positions G, F and C
only, not the five the video names), and every player's points against
every opponent. A team's defence is every game it has played this season
(season_start); it was its last 40 games across seasons until 2026-11-03.

SEPARATE FROM ACE, ON HIS MONEY. The bets go into Ace's own state/bets.jsonl
with book "props", so his bankroll is theirs too. ace-book.py keeps them out
of everything his preregistration measures: his MAX_OPEN_BETS, his fault
stop, his closing-line value, his no-AI comparison. They have their own cap,
DAILY_CAP a day by when they were placed, and their own stop at STOP_USD of
settled losses on bets placed since STOP_FROM (the 2026-11-03 rule change
started the count again). Graded on the close, too: the last DraftKings price seen for
the same player and line before the tip (with the book's margin in it, so
the closing-line value is if anything understated).

No model is woken. Standard library only.
"""

import argparse
import importlib.util
import json
import math
import os
import random
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPTS))
import et_time  # noqa: E402

ROOT = Path(os.environ.get("ECOSYSTEM_ROOT", SCRIPTS.parent))
DATA = ROOT / "agents" / "ace" / "data"
STORE = DATA / "props-boxscores.json"
BOARD = DATA / "props-board.json"
CLOSES = DATA / "props-close.json"

BOOK = "props"                 # the tag ace-book.py keeps out of Ace's measures
CORE = "https://sports.core.api.espn.com/v2/sports/basketball/leagues/nba"
LADDER = "Points Milestones"   # DraftKings' 15+ / 20+ / 25+ ladder, as ESPN names it

DAILY_CAP = 2                  # bets a day (Eastern, by when placed) - the owner's number
STOP_USD = 1000.0              # settled props losses that pause props; Ace's own betting is untouched
STOP_FROM = "2026-12-04"       # ...counted from bets placed this Eastern day on: the rule changed
                               # (2026-11-03: this season's games only; 2026-12-04: the worth band)
                               # then, and the old rule's $1,000 is not the new one's (owner: "A")
SHRINK = 0.6                   # the same 60% as Ace's, its own number: one never moves the other
WORTH_MIN_PCT = 1.5            # the price's worth at the shrunk chance, in %: at least this...
WORTH_MAX_PCT = 19.0           # ...and no more than this (owner, 2026-12-03)
MAX_FAVOURITE = -400           # an 80% price: past it one loss costs four wins
MAX_LONGSHOT = 400             # a 20% price
BOTTOM = 10                    # "bottom 10 in the league at defending that position"
SEASON_FROM_MONTH = 8          # a season runs August to July: the NBA's is October to June
POSITIONS = ("G", "F", "C")
SEASON_TYPES = (2, 3)          # regular season and playoffs; never preseason
FIRST_SEASON_DAY = "2025-10-21"   # last season's first day: the store starts there
# Two runs a day, split by tip-off: early takes games before 17:45 ET (weekend
# afternoons), late the evening slate. Both bet within the one daily cap.
SPLIT_ET = (17, 45)
# Which half a run takes is decided by the clock at a time between the two
# runs - NOT at SPLIT_ET. Until 2026-10-29 it was SPLIT_ET, and the 17:30 run,
# being before 17:45, took the afternoon half: on a weekday that is no game at
# all, so no evening game was ever judged and no bet placed in three days.
LATE_RUN_FROM = (15, 0)
NOT_WITHIN_MIN = 20            # never bet a game starting in less than this
VOID_AFTER_HOURS = 72
GAP = 0.4
SAVE_EVERY = 50
STAMP = "%Y-%m-%d %H:%M:%S"


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def book():
    b = _load("ace_book_props", "ace-book.py")
    b.STATE = ROOT / "agents" / "ace" / "state"
    b.BETS, b.BANK = b.STATE / "bets.jsonl", b.STATE / "bankroll.json"
    return b


def espn():
    """ace-fetch.py's ESPN host and its get(): the datacentre-safe host and
    the retries are decided there."""
    return _load("ace_fetch_props", "ace-fetch.py")


def utc_now():
    return datetime.now(timezone.utc)


def parse_utc(s):
    for fmt in ("%Y-%m-%dT%H:%MZ", "%Y-%m-%dT%H:%M:%SZ", STAMP):
        try:
            return datetime.strptime(str(s or ""), fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _read(path, default):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return default


def _write(path, doc):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":")) + "\n")
    tmp.replace(path)


# ------------------------------------------------------------------ prices

def implied(american):
    """The chance a price implies, margin included, in percent."""
    try:
        a = float(american)
    except (TypeError, ValueError):
        return None
    if a <= -100:
        return round(-a / (-a + 100) * 100, 2)
    if a >= 100:
        return round(100 / (a + 100) * 100, 2)
    return None


def decimal_of(american):
    """The decimal price: what a 1-unit stake returns, stake included."""
    a = float(american)
    return 1 + (a / 100 if a > 0 else 100 / -a)


def ladder_from(items):
    """{athlete_id: [(line, price), ...]} off ESPN's propBets items - the
    Points Milestones ladder only, each rung with DraftKings' price."""
    out = {}
    for it in items or []:
        if ((it.get("type") or {}).get("name")) != LADDER:
            continue
        found = re.search(r"/athletes/(\d+)", ((it.get("athlete") or {}).get("$ref")) or "")
        line = (((it.get("current") or {}).get("target") or {}).get("value"))
        price = (((it.get("odds") or {}).get("american") or {}).get("value"))
        try:
            price = int(str(price).replace("+", ""))
        except (TypeError, ValueError):
            continue
        if not found or not isinstance(line, (int, float)):
            continue
        rungs = out.setdefault(found.group(1), {})
        rungs[float(line)] = price
    return {a: sorted(r.items()) for a, r in out.items()}


def fetch_ladder(event_id, get=None):
    """(ladder, note) for one game. Never raises: no ladder is no board."""
    get = get or espn().get
    try:
        odds = get(f"{CORE}/events/{event_id}/competitions/{event_id}/odds")
    except Exception as exc:
        return {}, f"no odds: {exc}"
    for item in odds.get("items") or []:
        ref = ((item.get("propBets") or {}).get("$ref")) or ""
        if not ref:
            continue
        base = ref.replace("http://", "https://", 1).split("?")[0]
        items, page, pages = [], 1, 1
        try:
            while page <= pages:
                d = get(f"{base}?limit=1000&page={page}")
                items += d.get("items") or []
                pages = int(d.get("pageCount") or 1)
                page += 1
        except Exception as exc:
            return {}, f"no props: {exc}"
        return ladder_from(items), None
    return {}, "no book has posted player props for this game yet"


# ------------------------------------------------------------------ box scores

def position(abbr):
    """ESPN's G / F / C, or a PG / SF / ... should it send one; a G-F is a G."""
    a = str(abbr or "").upper()
    if a.startswith("C"):
        return "C"
    if a.startswith(("G", "PG", "SG")):
        return "G"
    if a.startswith(("F", "SF", "PF")):
        return "F"
    return None


def shots_of(stats, labels):
    """Scoring chances: field-goal attempts + 0.44 x free-throw attempts (a
    trip to the line is about 0.44 of a possession), from "made-attempted"
    cells. None when the box score does not say."""
    def attempts(label):
        if label not in labels:
            raise ValueError(label)
        return float(str(stats[labels.index(label)]).split("-")[1])
    try:
        return round(attempts("FG") + 0.44 * attempts("FT"), 2)
    except (ValueError, IndexError, TypeError):
        return None


def rows_from(summary):
    """[[team, opp, athlete_id, name, pos, minutes, points, shots], ...] for
    every player in a finished game's box score - the one shape the store
    keeps. `shots` (2026-12-03, the usage step) is the eighth: rows stored
    before it have seven, and fill_shots reads their games again."""
    teams = (summary.get("boxscore") or {}).get("players") or []
    abbrs = [((t.get("team") or {}).get("abbreviation")) for t in teams]
    out = []
    for i, t in enumerate(teams):
        team = abbrs[i]
        opp = abbrs[1 - i] if len(abbrs) == 2 else None
        for block in t.get("statistics") or []:
            labels = block.get("labels") or []
            if "PTS" not in labels or "MIN" not in labels:
                continue
            for a in block.get("athletes") or []:
                stats = a.get("stats") or []
                ath = a.get("athlete") or {}
                if a.get("didNotPlay") or len(stats) != len(labels):
                    continue
                try:
                    minutes = int(str(stats[labels.index("MIN")]).split(":")[0] or 0)
                    pts = int(stats[labels.index("PTS")])
                except (TypeError, ValueError):
                    continue
                out.append([team, opp, str(ath.get("id")), ath.get("displayName"),
                            position((ath.get("position") or {}).get("abbreviation")), minutes, pts,
                            shots_of(stats, labels)])
    return out


def status_of(summary):
    return ((((summary.get("header") or {}).get("competitions") or [{}])[0].get("status") or {})
            .get("type") or {}).get("name")


def board_events(day, get):
    """The NBA scoreboard for an Eastern day, YYYYMMDD."""
    return (get(f"{espn().BASE}/basketball/nba/scoreboard?dates={day}") or {}).get("events") or []


def update_store(since=None, until=None, get=None, store=None, sleep=time.sleep):
    """Add every finished regular-season or playoff game from `since` to
    `until` (Eastern days) to the store. Days already complete are skipped;
    a day with a game not yet final is read again next time."""
    get = get or espn().get
    store = store if store is not None else _read(STORE, {"games": {}, "done": []})
    store.setdefault("games", {})
    done = set(store.setdefault("done", []))
    today = et_time.eastern_now().date()
    day = datetime.strptime(since or FIRST_SEASON_DAY, "%Y-%m-%d").date()
    last = datetime.strptime(until, "%Y-%m-%d").date() if until else today
    added = 0
    while day <= last:
        key = day.strftime("%Y%m%d")
        if key not in done:
            try:
                events = board_events(key, get)
            except Exception as exc:
                print(f"ace-props: scoreboard {key} not read - {exc}", file=sys.stderr)
                day += timedelta(days=1)
                continue
            complete = True
            for e in events:
                if ((e.get("season") or {}).get("type")) not in SEASON_TYPES:
                    continue
                state = e["competitions"][0]["status"]["type"]["name"]
                if state != "STATUS_FINAL":
                    # Postponed or cancelled will not come back to this day;
                    # anything else (scheduled, halftime ...) is read again.
                    complete = complete and state in ("STATUS_POSTPONED", "STATUS_CANCELED", "STATUS_CANCELLED")
                    continue
                if e["id"] in store["games"]:
                    continue
                try:
                    summary = get(f"{espn().BASE}/basketball/nba/summary?event={e['id']}")
                except Exception as exc:
                    print(f"ace-props: box score {e['id']} not read - {exc}", file=sys.stderr)
                    complete = False
                    continue
                rows = rows_from(summary)
                if rows:
                    store["games"][e["id"]] = {"date": day.isoformat(), "rows": rows}
                    added += 1
                    if added % SAVE_EVERY == 0:      # a first fill that is stopped keeps what it read
                        store["done"] = sorted(done)
                        _write(STORE, store)
                sleep(GAP)
            if complete and day < today:
                done.add(key)
        day += timedelta(days=1)
    store["done"] = sorted(done)
    _write(STORE, store)
    return store, added


def fill_shots(store, get=None, sleep=time.sleep):
    """Shot attempts for games saved before rows carried them (2026-12-03):
    each such game's box score is read once more and its rows replaced. A
    game whose new rows still lack a figure keeps None there, so it is not
    read again. Returns how many games were filled."""
    get = get or espn().get
    old = [gid for gid, g in store.get("games", {}).items() if any(len(r) < 8 for r in g.get("rows") or [])]
    filled = 0
    for gid in old:
        try:
            rows = rows_from(get(f"{espn().BASE}/basketball/nba/summary?event={gid}"))
        except Exception as exc:
            print(f"ace-props: box score {gid} not re-read - {exc}", file=sys.stderr)
            continue
        if rows:
            store["games"][gid]["rows"] = rows
            filled += 1
            if filled % SAVE_EVERY == 0:
                _write(STORE, store)
        sleep(GAP)
    if filled:
        _write(STORE, store)
    return filled


# ------------------------------------------------------------------ the rule

def season_start(day):
    """The first day of the NBA season `day` (YYYY-MM-DD) falls in."""
    y, m = int(day[:4]), int(day[5:7])
    return f"{y if m >= SEASON_FROM_MONTH else y - 1}-{SEASON_FROM_MONTH:02d}-01"


def defense(store, before=None):
    """{position: {"allowed": {team: points a game}, "rank": {team: 1 = most allowed},
    "bottom": [the BOTTOM teams that allow the most]}} over every game each
    team has played this season - the season of `before` (an ISO date; by
    default the newest stored game's) - and before it."""
    games = sorted(store.get("games", {}).values(), key=lambda g: g["date"])
    since = season_start(before or (games[-1]["date"] if games else "2000-01-01"))
    per = {}
    for g in games:
        if (before and g["date"] >= before) or g["date"] < since:
            continue
        allowed = {}
        for team, opp, _aid, _name, pos, minutes, pts, *_shots in g["rows"]:
            if pos in POSITIONS and opp:
                allowed.setdefault(opp, {p: 0 for p in POSITIONS})[pos] += pts
        for team, by in allowed.items():
            per.setdefault(team, []).append(by)
    out = {}
    for pos in POSITIONS:
        avg = {t: round(sum(g[pos] for g in games) / len(games), 1) for t, games in per.items() if games}
        order = sorted(avg, key=lambda t: (-avg[t], t))
        out[pos] = {"allowed": avg, "rank": {t: i + 1 for i, t in enumerate(order)}, "bottom": order[:BOTTOM]}
    return out


def players(store):
    """{athlete_id: {"name", "team", "pos", "games": [(date, opp, minutes, points)]}},
    team and position from his latest game."""
    out = {}
    for g in sorted(store.get("games", {}).values(), key=lambda g: g["date"]):
        for team, opp, aid, name, pos, minutes, pts, *_shots in g["rows"]:
            p = out.setdefault(aid, {"games": []})
            p.update(name=name, team=team, pos=pos or p.get("pos"))
            p["games"].append((g["date"], opp, minutes, pts))
    return out


def game_board(event, ladder, store_players, dfn, state):
    """Every player on a game's ladder, each rung judged by the minutes model
    on his games this season (`state`, model_state_before the day). `dfn` is
    the bottom-10 table, kept for the page; the defence now enters as a
    scale (defence_factor), not a cut-off (owner, 2026-12-03, option C)."""
    comp = event["competitions"][0]
    teams = {t["homeAway"]: t["team"]["abbreviation"] for t in comp["competitors"]}
    lg, pps = league_ppm(state), league_pps(state)
    rows = []
    for aid, rungs in ladder.items():
        p = store_players.get(aid)
        if not p:
            rows.append({"athlete_id": aid, "name": None, "why": "no box score of his yet"})
            continue
        if p["team"] not in teams.values():
            rows.append({"athlete_id": aid, "name": p["name"], "why": f"last played for {p['team']}"})
            continue
        opp = teams["away"] if p["team"] == teams["home"] else teams["home"]
        pos = p.get("pos")
        if pos not in POSITIONS:
            rows.append({"athlete_id": aid, "name": p["name"], "why": "no position on his box scores"})
            continue
        d = dfn.get(pos) or {}
        allowed = state["allowed"].get((opp, pos), (0, 0, 0))
        games = [(m, pts, sh) for _o, m, pts, sh in state["hist"].get(aid, [])]
        row = {"athlete_id": aid, "name": p["name"], "team": p["team"], "opp": opp, "pos": pos,
               "opp_rank": (d.get("rank") or {}).get(opp), "opp_allowed": (d.get("allowed") or {}).get(opp),
               "def_factor": round(defence_factor(allowed, lg.get(pos)), 3),
               "rungs": [judge_model(line, price, games, allowed, lg.get(pos), pps) for line, price in rungs],
               "best": None, "why": ""}
        ok = [r for r in row["rungs"] if r["clears"]]
        # The shortest price inside the band (owner, 2026-12-03); a tie, the one worth more.
        row["best"] = max(ok, key=lambda r: (r["market_pct"] or 0, r["worth_pct"] or 0)) if ok else None
        row["mu"] = next((r["mu"] for r in row["rungs"] if r["mu"] is not None), None)
        row["why"] = row["best"]["why"] if row["best"] else (
            row["rungs"][0]["why"] if row["rungs"] and row["rungs"][0]["mu"] is None else "no rung inside the worth band")
        rows.append(row)
    rows.sort(key=lambda r: (r.get("best") is None, -((r.get("best") or {}).get("market_pct") or 0), str(r.get("name"))))
    return {"event_id": event["id"], "match": event.get("shortName"), "starts_utc": event.get("date"),
            "status": comp["status"]["type"]["name"], "players": rows}


# ------------------------------------------------------------------ the book

def props_bets(b=None):
    b = b or book()
    f = b.fold(b.events())
    return ([x for x in f["open"] if b.is_props(x)], [x for x in f["settled"] if b.is_props(x)], f)


def counted(settled):
    """The settled bets the stop counts: those placed on or after STOP_FROM."""
    return [x for x in settled if et_time.day(et_time.to_eastern(x.get("utc"))) >= STOP_FROM]


def stop_reason(settled):
    lost = -sum(float(x.get("profit") or 0) for x in counted(settled))
    if lost >= STOP_USD:
        return (f"props have lost ${lost:,.2f} settled since {STOP_FROM} - the ${STOP_USD:,.0f} props stop. "
                f"Ace's own betting is not affected")
    return None


def placed_on(bets, day):
    return [x for x in bets if et_time.day(et_time.to_eastern(x.get("utc"))) == day]


def pick(boards, open_bets, settled, day, now=None):
    """The bets to place now: each player's clearing rung (the shortest price
    in the worth band), the most likely to land first, one per game and per
    player a day, up to DAILY_CAP a day."""
    now = now or utc_now()
    if stop_reason(settled):
        return [], stop_reason(settled)
    today = placed_on(open_bets + settled, day)
    room = DAILY_CAP - len(today)
    if room <= 0:
        return [], f"{len(today)} props bet(s) placed today - the cap is {DAILY_CAP}"
    games = {str(x.get("event_id")) for x in today}
    people = {str(x.get("athlete_id")) for x in today}
    cands = []
    for g in boards:
        start = parse_utc(g["starts_utc"])
        if g["status"] != "STATUS_SCHEDULED" or not start or (start - now).total_seconds() < NOT_WITHIN_MIN * 60:
            continue
        for p in g["players"]:
            if p.get("best"):
                cands.append(((p["best"].get("market_pct") or 0, p["best"].get("worth_pct") or 0), g, p))
    out = []
    for _rank, g, p in sorted(cands, key=lambda c: c[0], reverse=True):
        if len(out) >= room or str(g["event_id"]) in games or str(p["athlete_id"]) in people:
            continue
        games.add(str(g["event_id"]))
        people.add(str(p["athlete_id"]))
        r = p["best"]
        out.append({"book": BOOK, "sport": "nba", "event_id": g["event_id"], "match": g["match"],
                    "starts_utc": g["starts_utc"], "selection": f"{p['name']} {r['line']:g}+ pts",
                    "side": "over", "athlete_id": p["athlete_id"], "athlete": p["name"], "line": r["line"],
                    "team": p["team"], "opp": p["opp"], "pos": p["pos"], "opp_rank": p["opp_rank"],
                    "price": r["price"], "novig_pct": r["market_pct"], "model_pct": r.get("model_pct"),
                    "mu": r.get("mu"), "def_factor": p.get("def_factor"),
                    "games": r["games"], "p_used": r["p_used"], "edge_pts": r["edge_pts"],
                    "worth_pct": r.get("worth_pct"),
                    "price_source": f"DraftKings via ESPN at {now.strftime(STAMP)} UTC",
                    "why": f"{p['opp']} defence x{p.get('def_factor') or 1:.2f} against {p['pos']}s; {r['why']}"})
    return out, None


def grade(bet, store, now=None):
    """(result, profit, detail) for an open props bet, or None while it waits."""
    now = now or utc_now()
    g = store.get("games", {}).get(str(bet.get("event_id")))
    start = parse_utc(bet.get("starts_utc"))
    if g is None:
        if start and now - start > timedelta(hours=VOID_AFTER_HOURS):
            return "void", 0.0, f"no final box score {VOID_AFTER_HOURS}h after the start"
        return None
    row = next((r for r in g["rows"] if r[2] == str(bet.get("athlete_id"))), None)
    if row is None or row[5] <= 0:
        return "void", 0.0, f"{bet.get('athlete')} did not play - DraftKings voids it"
    pts, line = row[6], float(bet.get("line"))
    if pts >= line:
        d = book().decimal_odds(bet.get("price"))
        return "won", round(float(bet.get("stake") or 0) * (d - 1), 2), f"{bet.get('athlete')} scored {pts}"
    return "lost", -float(bet.get("stake") or 0), f"{bet.get('athlete')} scored {pts}"


def settle(store, b=None, now=None):
    b = b or book()
    now = now or utc_now()
    done = []
    for bet in props_bets(b)[0]:
        got = grade(bet, store, now)
        if not got:
            continue
        word, profit, detail = got
        b.append({"kind": "settle", "id": bet["id"], "utc": now.strftime(STAMP), "result": word,
                  "profit": profit, "detail": detail})
        done.append(f"{bet['selection']}: {word} {profit:+,.2f} ({detail})")
    if done:
        b.rebuild()
    return done


def record_closes(open_bets, get=None, now=None):
    """The latest DraftKings price for every open bet's player and line until
    its game starts; the last one kept is its close."""
    now = now or utc_now()
    closes = _read(CLOSES, {})
    by_game = {}
    for bet in open_bets:
        start = parse_utc(bet.get("starts_utc"))
        if start and start > now:
            by_game.setdefault(str(bet["event_id"]), []).append(bet)
    for event_id, bets in by_game.items():
        ladder, _note = fetch_ladder(event_id, get)
        for bet in bets:
            price = dict(ladder.get(str(bet.get("athlete_id")), [])).get(float(bet["line"]))
            if price is not None:
                closes[bet["id"]] = {"price": price, "at": now.strftime(STAMP)}
    _write(CLOSES, closes)
    return closes


def clv_of(bet, closes, clv=None):
    """The price taken, valued at the close's implied chance: close x decimal
    - 1, in % - ace-clv.py's own clv_at."""
    c = closes.get(bet.get("id"))
    if not c:
        return None, None
    clv = clv or _load("ace_clv_props", "ace-clv.py")
    return clv.clv_at(bet.get("price"), implied(c["price"])), c["price"]


# ------------------------------------------------------------------ runs

def part_of(now_et):
    """The half of the day a run judges: the 12:30 run the early games, the
    17:30 run the evening slate."""
    return "early" if (now_et.hour, now_et.minute) < LATE_RUN_FROM else "late"


def in_part(start_utc, part):
    e = et_time.to_eastern(start_utc)
    if e is None:
        return False
    early = (e.hour, e.minute) < SPLIT_ET
    return early if part == "early" else not early


def scan(part=None, get=None, store=None, now=None):
    """Today's boards (Eastern), judged, saved for the page."""
    get = get or espn().get
    now = now or utc_now()
    day = et_time.day(et_time.to_eastern(now))
    store = store if store is not None else _read(STORE, {"games": {}})
    dfn, who = defense(store, before=day), players(store)
    state = model_state_before(store, day)
    boards = []
    for e in board_events(day.replace("-", ""), get):
        if ((e.get("season") or {}).get("type")) not in SEASON_TYPES:
            continue
        if part and not in_part(e.get("date"), part):
            continue
        ladder, note = fetch_ladder(e["id"], get)
        g = game_board(e, ladder, who, dfn, state)
        g["note"] = note
        boards.append(g)
        time.sleep(GAP)
    doc = {"asof_utc": now.strftime(STAMP), "day": day, "part": part, "games": boards,
           "defense": {p: {"bottom": d["bottom"], "allowed": {t: d["allowed"][t] for t in d["bottom"]}}
                       for p, d in dfn.items()},
           "store": {"games": len(store.get("games", {})),
                     "latest": max((g["date"] for g in store.get("games", {}).values()), default=None)}}
    old = _read(BOARD, {})
    if part and old.get("day") == day:
        keep = [g for g in old.get("games", []) if not in_part(g.get("starts_utc"), part)]
        doc["games"] = sorted(keep + boards, key=lambda g: str(g["starts_utc"]))
    _write(BOARD, doc)
    return doc


def run(part=None, dry=False, get=None, now=None):
    now = now or utc_now()
    part = part or part_of(et_time.to_eastern(now))
    store, added = update_store(since=_resume_from(), get=get)
    filled = fill_shots(store, get)
    b = book()
    lines = [f"box scores: {added} new game(s), {len(store['games'])} stored"]
    if filled:
        lines.append(f"box scores: shot attempts added to {filled} older game(s)")
    lines += settle(store, b, now)
    doc = scan(part, get, store, now)
    open_bets, settled, _f = props_bets(b)
    # Only this run's half of the day: the other half's rows on the board
    # were judged at its own run and their prices have moved since.
    mine = [g for g in doc["games"] if in_part(g["starts_utc"], part)]
    bets, why = pick(mine, open_bets, settled, doc["day"], now)
    for f in bets:
        if dry:
            lines.append(f"would bet {f['selection']} ({f['match']}) {f['price']}: {f['why']}")
        else:
            e = b.place(f)
            lines.append(f"BET {e['selection']} ({e['match']}) {e['price']} ${e['stake']:,.2f}: {e['why']}")
    if not bets:
        lines.append(f"no props bet ({part}): {why or 'nothing cleared the bar'}")
    return lines


def close(get=None, now=None):
    now = now or utc_now()
    day = et_time.eastern_now()
    store, _added = update_store(since=(day - timedelta(days=1)).strftime("%Y-%m-%d"), get=get)
    b = book()
    lines = settle(store, b, now)
    open_bets = props_bets(b)[0]
    record_closes(open_bets, get, now)
    return lines + [f"{len(open_bets)} props bet(s) open"]


def _resume_from():
    """Where an incremental update starts: two days before the newest day the
    store holds - a late final is re-read - or last season's first day."""
    store = _read(STORE, {})
    done = store.get("done") or []
    if not done:
        return FIRST_SEASON_DAY
    last = datetime.strptime(done[-1], "%Y%m%d") - timedelta(days=2)
    return last.strftime("%Y-%m-%d")


# ------------------------------------------------------------------ what is winning
#
# Owner, 2026-11-23, after reading the 48 results: "Do a, b and c" - keep it
# running and judge it at JUDGE_AT bets by the close (a); a box on the
# Results tab that groups the bets since the rule change and says which
# groups are more than luck (b). With a few dozen bets nearly every group is
# luck, and the box says so rather than inviting a rule change per split.

JUDGE_AT = 100                 # bets since STOP_FROM before its closing-line value is read as a verdict
LUCK_DRAWS = 2000
LUCK_SEED = 20261123

BREAKDOWN = (
    ("Price", (("favourites (minus)", lambda b: b["price"] < 0), ("+100 to +199", lambda b: 100 <= b["price"] < 200),
               ("+200 to +299", lambda b: 200 <= b["price"] < 300), ("+300 and longer", lambda b: b["price"] >= 300))),
    ("Games behind his hit rate", (("1 game", lambda b: b["games"] == 1), ("2 games", lambda b: b["games"] == 2),
                                   ("3 or more", lambda b: b["games"] >= 3))),
    ("Edge the rule claimed", (("under 20 pts", lambda b: b["edge"] < 20), ("20 to 27.9", lambda b: 20 <= b["edge"] < 28),
                               ("28 and over", lambda b: b["edge"] >= 28))),
    ("Position", (("guards", lambda b: b["pos"] == "G"), ("forwards", lambda b: b["pos"] == "F"),
                  ("centres", lambda b: b["pos"] == "C"))),
    ("Opponent's rank (1 = allows the most)", (("1 to 3", lambda b: b["rank"] <= 3), ("4 to 7", lambda b: 4 <= b["rank"] <= 7),
                                               ("8 to 10", lambda b: b["rank"] >= 8))),
    ("Beat the close?", (("yes", lambda b: b["clv"] is not None and b["clv"] > 0),
                         ("no", lambda b: b["clv"] is not None and b["clv"] <= 0))),
)


def group_stats(rows, seed=LUCK_SEED, draws=LUCK_DRAWS):
    """Bets, wins, the win rate the prices implied, profit, and the profit's
    luck range: the same number of bets re-drawn at random from these, 95%
    of the time. `real` when the range does not reach zero."""
    n = len(rows)
    if not n:
        return None
    profit = sum(b["profit"] for b in rows)
    rng = random.Random(seed)
    sums = sorted(sum(rows[rng.randrange(n)]["profit"] for _ in range(n)) for _ in range(draws))
    lo, hi = round(sums[int(0.025 * (draws - 1))], 2), round(sums[int(0.975 * (draws - 1))], 2)
    clv = [b["clv"] for b in rows if b["clv"] is not None]
    return {"bets": n, "won": sum(1 for b in rows if b["won"]),
            "win_pct": round(100 * sum(1 for b in rows if b["won"]) / n, 1),
            "price_pct": round(sum(b["implied"] for b in rows) / n, 1), "profit": round(profit, 2),
            "luck": [lo, hi], "real": not (lo <= 0 <= hi),
            "clv_pct": round(sum(clv) / len(clv), 2) if clv else None}


def breakdown(settled, closes, clv_mod=None):
    """The settled won-or-lost bets since STOP_FROM, grouped every way the
    owner asked about, each group with its luck range."""
    clv_mod = clv_mod or _load("ace_clv_props", "ace-clv.py")
    rows = []
    for x in counted(settled):
        if x.get("result") not in ("won", "lost"):
            continue
        clv, _close = clv_of(x, closes, clv_mod)
        rows.append({"won": x["result"] == "won", "price": int(x.get("price") or 0), "implied": implied(x.get("price")) or 0,
                     "profit": float(x.get("profit") or 0), "games": int(x.get("games") or 0),
                     "edge": float(x.get("edge_pts") or 0), "pos": x.get("pos"), "rank": int(x.get("opp_rank") or 99),
                     "clv": clv})
    return {"since": STOP_FROM, "judge_at": JUDGE_AT, "all": group_stats(rows),
            "groups": [{"title": title, "rows": [dict(group_stats([b for b in rows if f(b)]) or {"bets": 0}, label=label)
                                                 for label, f in parts]}
                       for title, parts in BREAKDOWN]}


# ------------------------------------------------------------------ the minutes model (replay only, for now)
#
# Owner, 2026-12-03, step 1: instead of his record against the ten weakest
# defences - one or two games, mostly - every game he has played this
# season: his points per minute (recent games weigh more) x his minutes of
# late x how many points a minute the opponent gives up to his position
# against the league, as a scale rather than a cut-off. His game-to-game
# spread turns that expected total into a chance for each line. It does not
# bet: `replay-model` replays this season, game by game, using only what was
# known before each game, and scores it against the current rule on the same
# lines - the Brier score, as Peter's card does.

HALF_LIFE_GAMES = 10           # a game this many games back counts half
MINUTES_FROM_LAST = 5          # expected minutes: the average of his last games
MODEL_MIN_GAMES = 3            # games played this season before a forecast
DEF_SHRINK_GAMES = 5           # a defence's factor is pulled to 1 by this many games' worth
SPREAD_PRIOR_K = 2.2           # spread: K x sqrt(expected points)...
SPREAD_PRIOR_GAMES = 20        # ...weighted as this many games against his own
                               # Chosen 2026-12-03 on the first half of the season's days and judged on
                               # the second: at 1.4 / 8 it said 6% for what happened 11.6% and 85% for
                               # 77% - too sure, which would make fake worth for the band.
PPS_PRIOR_SHOTS = 100         # his points a shot, pulled toward the league's by this many shots
REPLAY_LINES = (5, 8, 10, 12, 15, 18, 20, 22, 25, 28, 30, 35, 40)
REPLAY_DRAWS = 500


def weighted_ppm(games):
    """Points a minute over (minutes, points) games, oldest first, each game
    weighing half as much HALF_LIFE_GAMES games further back."""
    n = len(games)
    w = [0.5 ** ((n - 1 - i) / HALF_LIFE_GAMES) for i in range(n)]
    mins = sum(wi * m for wi, (m, _p) in zip(w, games))
    return sum(wi * p for wi, (_m, p) in zip(w, games)) / mins if mins else None


def expected_minutes(games):
    last = [m for m, _p in games[-MINUTES_FROM_LAST:]]
    return sum(last) / len(last) if last else None


def defence_factor(allowed, league):
    """allowed: (points, minutes, games) the defence gave up to the position
    this season; league: points a minute to the position. Above 1 gives up
    more than the league; pulled toward 1 while it has few games."""
    pts, mins, n = allowed
    if not mins or not league:
        return 1.0
    raw = (pts / mins) / league
    return 1 + (raw - 1) * n / (n + DEF_SHRINK_GAMES)


def model_forecast(games, allowed, league, league_pps=None):
    """(expected points, spread) for his next game, or None with fewer than
    MODEL_MIN_GAMES played. games: his (minutes, points[, shots]), oldest
    first. With shots on every game (the usage step, 2026-12-03 - better than
    points a minute by more than luck on the season's second half): his
    shots a minute (recent games weigh more) x minutes x points a shot,
    pulled toward the league's by PPS_PRIOR_SHOTS. Without them, points a
    minute, as before."""
    if len(games) < MODEL_MIN_GAMES:
        return None
    mp = [(g[0], g[1]) for g in games]
    ppm, mins = weighted_ppm(mp), expected_minutes(mp)
    if not ppm or not mins:
        return None
    dfac = defence_factor(allowed, league)
    shots = [g[2] if len(g) > 2 else None for g in games]
    if league_pps and all(x is not None for x in shots):
        spm = weighted_ppm([(m, sh) for (m, _p), sh in zip(mp, shots)])
        pps = (sum(p for _m, p in mp) + PPS_PRIOR_SHOTS * league_pps) / (sum(shots) + PPS_PRIOR_SHOTS)
        mu = (spm or 0) * mins * pps * dfac
    else:
        mu = ppm * mins * dfac
    games = mp
    avg_min = sum(m for m, _p in games) / len(games)
    resid = [p - ppm * avg_min for _m, p in games]
    own = sum(r * r for r in resid) / len(resid)
    prior = (SPREAD_PRIOR_K ** 2) * max(mu, 1.0)
    sd = math.sqrt((len(resid) * own + SPREAD_PRIOR_GAMES * prior) / (len(resid) + SPREAD_PRIOR_GAMES))
    return mu, max(sd, 1.0)


def chance_over(mu, sd, line):
    """P(points >= line), a normal around mu with half a point of continuity."""
    z = (line - 0.5 - mu) / sd
    return 0.5 * math.erfc(z / math.sqrt(2))


def model_state():
    """What the model knows: each player's (opponent, minutes, points, shots)
    this season, the league's points and shots (points a shot), what each defence gave up to each position (points, minutes,
    games), the league's points and minutes by position, and each defence's
    points allowed a game to a position (for the bottom-10 lists)."""
    return {"hist": {}, "allowed": {}, "league": {}, "per_game": {}, "shots": [0.0, 0.0]}


def model_add_game(state, rows):
    """Fold one finished game's box score into the state - the one place the
    live bot and the replay both learn from a game."""
    hist, allowed, league, per_game = state["hist"], state["allowed"], state["league"], state["per_game"]
    seen = {}
    for row in rows:
        team, opp, aid, name, pos, minutes, pts = row[:7]
        shots = row[7] if len(row) > 7 else None
        if minutes <= 0 or pos not in POSITIONS:
            continue
        hist.setdefault(aid, []).append((opp, minutes, pts, shots))
        if shots:
            state["shots"][0] += pts
            state["shots"][1] += shots
        a = allowed.get((opp, pos), (0, 0, 0))
        allowed[(opp, pos)] = (a[0] + pts, a[1] + minutes, a[2])
        l = league.get(pos, (0, 0))
        league[pos] = (l[0] + pts, l[1] + minutes)
        seen[(opp, pos)] = seen.get((opp, pos), 0) + pts
    for k, v in seen.items():
        per_game.setdefault(k, []).append(v)
        a = allowed[k]
        allowed[k] = (a[0], a[1], a[2] + 1)


def league_ppm(state):
    return {pos: (v[0] / v[1] if v[1] else None) for pos, v in state["league"].items()}


def league_pps(state):
    pts, shots = state.get("shots") or (0, 0)
    return pts / shots if shots else None


def model_state_before(store, day):
    """The state from this season's games played before `day` (Eastern)."""
    state = model_state()
    since = season_start(day)
    for g in sorted(store.get("games", {}).values(), key=lambda g: g["date"]):
        if since <= g["date"] < day:
            model_add_game(state, g["rows"])
    return state


def judge_model(line, price, games, allowed, league, pps=None):
    """One rung by the minutes model (2026-12-03, the owner's option C): its
    chance, pulled SHRINK of the way to the price as the hit rate was, and
    the price's worth at that chance inside the WORTH band."""
    q = implied(price)
    fc = model_forecast(games, allowed, league, pps)
    out = {"line": line, "price": price, "market_pct": q, "games": len(games), "model_pct": None, "mu": None,
           "p_used": None, "edge_pts": None, "worth_pct": None, "clears": False, "why": ""}
    if q is None:
        out["why"] = "no price"
        return out
    if not fc:
        out["why"] = f"{len(games)} game(s) this season - the model needs {MODEL_MIN_GAMES}"
        return out
    mu, sd = fc
    pm = round(chance_over(mu, sd, line) * 100, 1)
    p_used = round(q + (1 - SHRINK) * (pm - q), 1)
    worth = round((decimal_of(price) * p_used / 100 - 1) * 100, 1)
    out.update(model_pct=pm, mu=round(mu, 1), p_used=p_used, edge_pts=round(p_used - q, 1), worth_pct=worth)
    said = (f"expects {mu:.1f} pts from {len(games)} games; {line:g}+ {pm:g}%, counted {p_used:g}% "
            f"against the price's {q:g}%")
    if price < 0 and price < MAX_FAVOURITE:
        out["why"] = f"{price} is shorter than {MAX_FAVOURITE}"
    elif price > 0 and price > MAX_LONGSHOT:
        out["why"] = f"+{price} is longer than +{MAX_LONGSHOT}"
    elif worth < WORTH_MIN_PCT:
        out["why"] = f"{said} - worth {worth:+.1f}%, under the +{WORTH_MIN_PCT:g}% floor"
    elif worth > WORTH_MAX_PCT:
        out["why"] = (f"{said} - worth {worth:+.1f}%, over +{WORTH_MAX_PCT:g}%: too good to be true, "
                      f"the market likely knows something")
    else:
        out["clears"] = True
        out["why"] = f"{said}: worth {worth:+.1f}%"
    return out


def replay_model(store, draws=REPLAY_DRAWS, seed=LUCK_SEED, collect=None):
    """Every player-game this season, scored three ways on the lines near his
    average, each from what was known before that day:
      new     - the minutes model
      current - his hit rate against the bottom BOTTOM defences at his
                position (the rule's own number, before the pull to the price)
      simple  - his hit rate on that line in all his games this season
    `current` exists only where the rule could bet: the opponent bottom
    BOTTOM and at least one game against those defences."""
    games = sorted(store.get("games", {}).items(), key=lambda kv: kv[1]["date"])
    if not games:
        return None
    since = season_start(games[-1][1]["date"])
    games = [(eid, g) for eid, g in games if g["date"] >= since]
    state = model_state()
    hist, allowed, per_game = state["hist"], state["allowed"], state["per_game"]
    recs = []
    by_day = {}
    for eid, g in games:
        by_day.setdefault(g["date"], []).append((eid, g))
    for day in sorted(by_day):
        lg, pps = league_ppm(state), league_pps(state)
        bottom = {}
        for pos in POSITIONS:
            avg = {t: sum(x) / len(x) for (t, p), x in per_game.items() if p == pos and x}
            bottom[pos] = set(sorted(avg, key=lambda t: (-avg[t], t))[:BOTTOM])
        for eid, g in by_day[day]:
            for team, opp, aid, name, pos, minutes, pts, *_shots in g["rows"]:
                if minutes <= 0 or pos not in POSITIONS:
                    continue
                mine = hist.get(aid, [])
                fc = model_forecast([(m, p, sh) for _o, m, p, sh in mine], allowed.get((opp, pos), (0, 0, 0)),
                                    lg.get(pos), pps)
                if not fc:
                    continue
                avg_pts = sum(p for _o, _m, p, _sh in mine) / len(mine)
                vs_bottom = [p for o, _m, p, _sh in mine if o in bottom[pos]]
                for line in REPLAY_LINES:
                    if not 0.5 * avg_pts <= line <= 1.6 * avg_pts:
                        continue
                    hit = 1.0 if pts >= line else 0.0
                    simple = (sum(1 for _o, _m, p, _sh in mine if p >= line) + 0.5) / (len(mine) + 1)
                    cur = None
                    if opp in bottom[pos] and vs_bottom:
                        cur = sum(1 for p in vs_bottom if p >= line) / len(vs_bottom)
                    recs.append({"game": eid, "aid": aid, "line": line, "mu": fc[0],
                                 "new": chance_over(fc[0], fc[1], line), "current": cur,
                                 "simple": simple, "hit": hit, "n_current": len(vs_bottom)})
        for eid, g in by_day[day]:
            model_add_game(state, g["rows"])
    if collect is not None:
        collect.extend(recs)
    return replay_summary(recs, since, len(games), draws, seed)


def _brier(rs, key):
    return sum((r[key] - r["hit"]) ** 2 for r in rs) / len(rs) if rs else None


def replay_summary(recs, since, n_games, draws=REPLAY_DRAWS, seed=LUCK_SEED):
    both = [r for r in recs if r["current"] is not None]
    out = {"since": since, "games": n_games, "lines": len(recs), "rule_lines": len(both),
           "brier": {k: _brier(recs, k) for k in ("new", "simple")},
           "rule_brier": {k: _brier(both, k) for k in ("new", "current", "simple")}, "by_games": [], "calibration": []}
    # The luck range of new minus current, games re-drawn whole.
    per = {}
    for r in both:
        g = per.setdefault(r["game"], [0, 0.0, 0.0])
        g[0] += 1
        g[1] += (r["new"] - r["hit"]) ** 2
        g[2] += (r["current"] - r["hit"]) ** 2
    gl = list(per.values())
    if gl:
        rng = random.Random(seed)
        diffs = []
        for _ in range(draws):
            pick = [gl[rng.randrange(len(gl))] for _ in gl]
            n = sum(x[0] for x in pick)
            diffs.append((sum(x[1] for x in pick) - sum(x[2] for x in pick)) / n)
        diffs.sort()
        out["new_minus_current"] = [round(diffs[int(0.025 * (draws - 1))], 4), round(diffs[int(0.975 * (draws - 1))], 4)]
    for label, f in (("1 game", lambda n: n == 1), ("2 games", lambda n: n == 2), ("3 or more", lambda n: n >= 3)):
        rs = [r for r in both if f(r["n_current"])]
        out["by_games"].append({"label": label, "lines": len(rs), "new": _brier(rs, "new"), "current": _brier(rs, "current")})
    for lo in range(0, 100, 10):
        rs = [r for r in recs if lo <= r["new"] * 100 < lo + 10 or (lo == 90 and r["new"] * 100 >= 100)]
        if rs:
            out["calibration"].append({"from": lo, "lines": len(rs), "said": round(100 * sum(r["new"] for r in rs) / len(rs), 1),
                                       "happened": round(100 * sum(r["hit"] for r in rs) / len(rs), 1)})
    return out


def replay_lines(r):
    if not r:
        return ["no box scores in the store - run: ace-props.py boxscores"]
    f = lambda v: "-" if v is None else f"{v:.4f}"
    rb, b = r["rule_brier"], r["brier"]
    out = [f"Replay since {r['since']}: {r['games']} games, {r['lines']} player-lines; Brier score, lower is better.",
           "",
           f"Where the current rule could bet ({r['rule_lines']} lines: opponent bottom {BOTTOM}, 1+ game against those defences):",
           f"  current rule (hit rate vs the bottom {BOTTOM})  {f(rb['current'])}",
           f"  minutes model                             {f(rb['new'])}",
           f"  simple (his hit rate, all games)           {f(rb['simple'])}"]
    if r.get("new_minus_current"):
        lo, hi = r["new_minus_current"]
        verdict = ("the model is better, by more than luck" if hi < 0 else
                   "the current rule is better, by more than luck" if lo > 0 else "not distinguishable from luck")
        out.append(f"  model minus current: {lo:+.4f} to {hi:+.4f} (luck range) - {verdict}")
    out += ["", "  by games behind the current rule's hit rate:"]
    out += [f"    {x['label']:<10}{x['lines']:>6} lines   current {f(x['current'])}   model {f(x['new'])}" for x in r["by_games"]]
    out += ["", f"Every line ({r['lines']}): model {f(b['new'])}, simple {f(b['simple'])}",
            "", "  Model calibration - when it says this, how often it happened:"]
    out += [f"    {c['from']:>2}-{c['from'] + 9:<3}%  said {c['said']:5.1f}%  happened {c['happened']:5.1f}%  ({c['lines']} lines)"
            for c in r["calibration"]]
    return out


def board_json(now=None):
    """Everything the page shows, worked out here."""
    b = book()
    open_bets, settled, f = props_bets(b)
    closes = _read(CLOSES, {})
    clv_mod = _load("ace_clv_props", "ace-clv.py")

    def row(x):
        clv, close_price = clv_of(x, closes, clv_mod)
        return dict({k: x.get(k) for k in ("id", "selection", "match", "starts_utc", "price", "stake", "line",
                                            "athlete", "team", "opp", "pos", "opp_rank", "hit_pct", "model_pct", "mu", "games",
                                            "p_used", "novig_pct", "edge_pts", "worth_pct", "why", "utc", "result",
                                            "profit", "detail", "settled_utc")}, clv_pct=clv, close_price=close_price)
    graded = [row(x) for x in settled]
    # The closing-line value counts the bets since STOP_FROM only, as the
    # "since" profit does (owner, 2026-11-23, option A): two old-rule
    # Mathurin bets at +43.6% and +87.3% made the whole-history +1.6%.
    since_ids = {x.get("id") for x in counted(settled)}
    with_close = [x for x in graded if x["clv_pct"] is not None and x["result"] in ("won", "lost")
                  and x["id"] in since_ids]
    real = [x for x in settled if x.get("result") in ("won", "lost")]
    day = et_time.day()
    return {
        "board": _read(BOARD, {}),
        "open": [row(x) for x in open_bets],
        # Every settled bet, newest first - the page filters them by result
        # (owner, 2026-11-23), and the latest 40 left older wins out of "Won".
        "settled": list(reversed(graded)),
        "summary": {"profit": round(sum(float(x.get("profit") or 0) for x in settled), 2),
                    "won": sum(1 for x in real if x["result"] == "won"),
                    "lost": sum(1 for x in real if x["result"] == "lost"),
                    "void": len(settled) - len(real), "open": len(open_bets),
                    "today": len(placed_on(open_bets + settled, day)), "cap": DAILY_CAP,
                    "avg_clv_pct": round(sum(x["clv_pct"] for x in with_close) / len(with_close), 2)
                    if with_close else None,
                    "with_close": len(with_close), "beat_close": sum(1 for x in with_close if x["clv_pct"] > 0),
                    "stopped": stop_reason(settled), "bankroll": f["bankroll"],
                    "stop_from": STOP_FROM,
                    "since_profit": round(sum(float(x.get("profit") or 0) for x in counted(settled)), 2)},
        "breakdown": breakdown(settled, closes, clv_mod),
        "rules": {"cap": DAILY_CAP, "stake": b.flat_stake(), "stop_usd": STOP_USD, "shrink": SHRINK,
                  "worth_min_pct": WORTH_MIN_PCT, "worth_max_pct": WORTH_MAX_PCT, "max_favourite": MAX_FAVOURITE,
                  "max_longshot": MAX_LONGSHOT, "bottom": BOTTOM, "season_from": season_start(day)},
    }


def show_lines():
    d = board_json()
    s = d["summary"]
    out = [f"Ace Props: {s['won']} won, {s['lost']} lost, {s['void']} void, ${s['profit']:+,.2f}; "
           f"{s['open']} open; {s['today']}/{s['cap']} placed today; shared bankroll ${s['bankroll']:,.2f}"]
    if s["avg_clv_pct"] is not None:
        out.append(f"closing-line value since {STOP_FROM} {s['avg_clv_pct']:+.2f}% a bet over {s['with_close']}, "
                   f"beat the close on {s['beat_close']}")
    if s["stopped"]:
        out.append("STOPPED: " + s["stopped"])
    for x in d["open"]:
        out.append(f"  open  {x['selection']} ({x['match']}) {x['price']}: {x['why']}")
    for x in d["settled"][:10]:
        out.append(f"  {x['result']:<5} {x['selection']} ({x['match']}) {x['price']} {float(x['profit'] or 0):+,.2f}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Ace Props: NBA points milestones by plain code, on Ace's bankroll")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--part", choices=["early", "late"])
    r.add_argument("--dry", action="store_true")
    sub.add_parser("close")
    s = sub.add_parser("scan")
    s.add_argument("--part", choices=["early", "late"])
    x = sub.add_parser("boxscores")
    x.add_argument("--since", help=f"YYYY-MM-DD; default {FIRST_SEASON_DAY}, or where the store left off")
    j = sub.add_parser("board")
    j.add_argument("--json", action="store_true")
    sub.add_parser("show")
    sub.add_parser("replay-model", help="replay the minutes model against the current rule (step 1, no bets)")
    a = ap.parse_args(argv)
    if a.cmd == "run":
        print("\n".join(run(a.part, a.dry)))
    elif a.cmd == "close":
        print("\n".join(close()))
    elif a.cmd == "scan":
        doc = scan(a.part)
        n = sum(1 for g in doc["games"] for p in g["players"] if p.get("best"))
        print(f"{len(doc['games'])} game(s) on the board, {n} player(s) clearing the bar")
    elif a.cmd == "boxscores":
        store, added = update_store(since=a.since or _resume_from())
        filled = fill_shots(store)
        print(f"{added} game(s) added; {filled} given shot attempts; {len(store['games'])} stored")
    elif a.cmd == "board":
        print(json.dumps(board_json()))
    elif a.cmd == "replay-model":
        print("\n".join(replay_lines(replay_model(_read(STORE, {"games": {}})))))
    else:
        print("\n".join(show_lines()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
