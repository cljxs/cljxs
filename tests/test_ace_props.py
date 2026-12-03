"""Ace Props: NBA points milestones by plain code, on Ace's bankroll and out
of his measures (scripts/ace-props.py).

    python3 -m unittest tests.test_ace_props -b

Owner, 2026-10-26, from a @linemakersports TikTok ("Easiest Way to Predict
an NBA Players Points"), option A: the rule with guards, a separate page in
Ace's house, two bets a day not counted in his four, the same bankroll. The
ladder, box score and scoreboard are real ESPN replies (tests/fixtures).
"""

import contextlib
import importlib.util
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
import unittest.mock
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
FIXTURES = ROOT / "tests" / "fixtures"
sys.path.insert(0, str(SCRIPTS))

LADDER = json.loads((FIXTURES / "espn-nba-propbets-401909868.json").read_text())
SUMMARY = json.loads((FIXTURES / "espn-nba-summary-401909850.json").read_text())
BOARD = json.loads((FIXTURES / "espn-nba-scoreboard-2026-10-25-seasons.json").read_text())


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class PropsCase(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "agents/ace/state").mkdir(parents=True)
        (self.root / "agents/ace/data").mkdir(parents=True)
        (self.root / "scripts").symlink_to(SCRIPTS)
        (self.root / "agents/ace/state/bankroll.json").write_text(json.dumps(
            {"starting_bankroll": 10000.0, "bankroll": 10000.0, "cycle_count": 3}))
        env = unittest.mock.patch.dict(os.environ, {"ECOSYSTEM_ROOT": str(self.root)})
        env.start()
        self.addCleanup(env.stop)
        self.p = load(f"ace_props_test_{id(self)}", "ace-props.py")
        self.b = self.p.book()
        # Patched for this test only. `self.p.time` is the one `time` module of
        # the whole run: assigning to it left sleep a no-op for every later
        # test, and tiktok-kit.py, loaded afterwards, bound that no-op as its
        # lock wait - so test_shop's OneKitAtATime gave up at once (2026-10-26).
        nap = unittest.mock.patch.object(self.p.time, "sleep", lambda s: None)
        nap.start()
        self.addCleanup(nap.stop)

    def store(self, games):
        """games: [(date, [[team, opp, aid, name, pos, minutes, points], ...]), ...]"""
        return {"games": {f"g{i}": {"date": d, "rows": rows} for i, (d, rows) in enumerate(games)}, "done": []}

    def season(self, aid="6583", name="Player One", pos="F", team="AAA", vs=("BAD",), pts=None, n=20):
        """n games of one player against `vs`, plus a league in which BAD
        allows the most points to forwards."""
        pts = pts or [25] * n
        games = []
        # This season's (2026-11-03: last season's games no longer count).
        for i in range(n):
            day = (datetime(2026, 8, 2) + timedelta(days=i)).strftime("%Y-%m-%d")
            games.append((day, [[team, vs[i % len(vs)], aid, name, pos, 34, pts[i]]]))
        # the rest of the league: BAD gives up the most to forwards, his own
        # games included
        for i, t in enumerate(["BAD", "T02", "T03", "T04", "T05", "T06", "T07", "T08", "T09", "T10", "T11", "T12"]):
            games.append(("2026-09-01", [["OPP", t, f"x{i}", "Someone", "F", 30, 40 if t == "BAD" else 15 - i]]))
        return self.store(games)

    def bet(self, **kw):
        f = {"book": "props", "sport": "nba", "event_id": "401909868", "match": "AAA @ BBB",
             "starts_utc": "2026-10-26T23:00Z", "selection": "Player One 20+ pts", "side": "over",
             "athlete_id": "6583", "athlete": "Player One", "line": 20.0, "price": -179}
        f.update(kw)
        return self.b.place(f)


class TheLadderAndTheBoxScore(PropsCase):

    def test_draftkings_ladder_with_its_prices(self):
        lad = self.p.ladder_from(LADDER["items"])
        self.assertEqual(lad["6583"][:6], [(12.0, -1700), (15.0, -610), (18.0, -287), (20.0, -179),
                                          (22.0, -118), (25.0, 156)])
        self.assertEqual(len(lad), 4, "Total Points rows are not the ladder")

    def test_the_chance_a_price_implies(self):
        self.assertEqual((self.p.implied(-610), self.p.implied(156), self.p.implied(-100)), (85.92, 39.06, 50.0))

    def test_every_player_in_a_real_box_score(self):
        rows = self.p.rows_from(SUMMARY)
        boozer = next(r for r in rows if r[3] == "Cameron Boozer")
        self.assertEqual(boozer, ["MEM", "GS", "5041935", "Cameron Boozer", "F", 37, 25, 16.96])
        self.assertEqual({r[0] for r in rows}, {"MEM", "GS"})
        self.assertTrue(all(r[4] in ("G", "F", "C") for r in rows), "ESPN labels G, F and C")

    def test_positions(self):
        self.assertEqual([self.p.position(x) for x in ("G", "PG", "SG", "F", "SF", "PF", "C", "G-F", "", None)],
                         ["G", "G", "G", "F", "F", "F", "C", "G", None, None])

    def test_the_store_skips_preseason_and_keeps_finals(self):
        def get(url):
            return {"events": BOARD["events"]} if "scoreboard" in url else SUMMARY
        store, added = self.p.update_store("2026-10-25", "2026-10-25", get=get, store={"games": {}, "done": []},
                                           sleep=lambda s: None)
        finals = [e["id"] for e in BOARD["events"] if e["competitions"][0]["status"]["type"]["name"] == "STATUS_FINAL"]
        self.assertEqual(sorted(store["games"]), sorted(finals))
        self.assertIn("20261025", store["done"])
        pre = {"events": [dict(BOARD["events"][0], id="999", season={"year": 2026, "type": 1})]}
        store, added = self.p.update_store("2025-10-10", "2025-10-10", get=lambda u: pre if "scoreboard" in u else SUMMARY,
                                           store={"games": {}, "done": []}, sleep=lambda s: None)
        self.assertEqual(added, 0, "preseason games are never counted")


class TheRuleAndItsGuards(PropsCase):

    def test_bottom_ten_from_points_allowed_to_the_position(self):
        d = self.p.defense(self.season())
        self.assertEqual(d["F"]["bottom"][0], "BAD")
        self.assertEqual(len(d["F"]["bottom"]), 10)
        self.assertEqual(d["F"]["rank"]["BAD"], 1)

    def test_a_teams_defence_is_this_seasons_games_all_of_them(self):
        # Owner, 2026-11-03, after 0-10: "games from this season only no
        # minimum or max amount of games". It was the last 40, across seasons.
        last_season = [("2026-04-10", [["X", "GOOD", "a", "A", "G", 30, 60]])]
        this_season = [((datetime(2026, 10, 21) + timedelta(days=i)).strftime("%Y-%m-%d"),
                        [["X", "GOOD", "a", "A", "G", 30, 10 if i else 40]]) for i in range(50)]
        d = self.p.defense(self.store(last_season + this_season), before="2026-12-15")
        self.assertEqual(d["G"]["allowed"]["GOOD"], 10.6, "all 50 of this season's games (530/50), not last season's 60")
        self.assertEqual((self.p.season_start("2026-11-03"), self.p.season_start("2027-03-01"),
                          self.p.season_start("2026-06-10")), ("2026-08-01", "2026-08-01", "2025-08-01"))

    def test_the_model_counts_this_season_only(self):
        # Last season's games were most of every hit rate - a player whose role
        # shrank still showed his old numbers. The model reads this season only.
        last = [(f"2026-01-{1 + i:02d}", [["AAA", "BAD", "6583", "Player One", "F", 34, 25]]) for i in range(20)]
        now = [(f"2026-10-2{3 + i}", [["AAA", "BAD", "6583", "Player One", "F", 30, 12]]) for i in range(3)]
        store = self.store(last + now)                              # twenty 25s last season, three 12s now
        event = {"id": "1", "shortName": "AAA @ BAD", "date": "2026-11-03T23:00Z", "competitions": [
            {"competitors": [{"homeAway": "away", "team": {"abbreviation": "AAA"}},
                             {"homeAway": "home", "team": {"abbreviation": "BAD"}}],
             "status": {"type": {"name": "STATUS_SCHEDULED"}}}]}
        state = self.p.model_state_before(store, "2026-11-03")
        row = self.p.game_board(event, {"6583": [(20.0, 150)]}, self.p.players(store),
                                self.p.defense(store, before="2026-11-03"), state)["players"][0]
        r = row["rungs"][0]
        self.assertEqual(r["games"], 3)
        self.assertLess(r["mu"], 14, "three 12-point nights, not last season's twenty 25s")
        self.assertLess(r["model_pct"], 20)

    # The rule, since 2026-12-03 (option C): the minutes model's chance,
    # pulled 60% toward the price, the worth band, the caps.

    def judged(self, line, price, pts=25, n=20, minutes=34):
        games = [(minutes, pts)] * n
        return self.p.judge_model(line, price, games, (0, 0, 0), None)

    def test_the_models_chance_is_pulled_toward_the_price(self):
        r = self.judged(20.0, -250)
        q = self.p.implied(-250)
        self.assertEqual(r["p_used"], round(q + 0.4 * (r["model_pct"] - q), 1))
        self.assertEqual(r["worth_pct"], round((self.p.decimal_of(-250) * r["p_used"] / 100 - 1) * 100, 1))

    def test_the_videos_own_example_is_refused_at_minus_600(self):
        r = self.judged(15.0, -600)
        self.assertFalse(r["clears"])
        self.assertIn("shorter than -400", r["why"])

    def test_the_worth_band(self):
        # Owner, 2026-12-03: bet only a price worth +1.5% to +19%. 25 a night
        # in 34 minutes, twenty games: the model gives 20+ a 76% chance.
        inside = self.judged(20.0, -250)                 # 71.4% price: counted 73.3%, worth +2.6%
        self.assertEqual((inside["model_pct"], inside["worth_pct"], inside["clears"]), (76.0, 2.6, True))
        floor = self.judged(20.0, -300)                  # 75% price: worth +0.5%
        self.assertIn("under the +1.5% floor", floor["why"])
        crazy = self.judged(20.0, 300)                   # 25% price for a 76% chance: worth +81.6%
        self.assertIn("too good to be true", crazy["why"])
        self.assertEqual((self.p.WORTH_MIN_PCT, self.p.WORTH_MAX_PCT), (1.5, 19.0))

    def test_three_games_at_least(self):
        r = self.p.judge_model(20.0, 150, [(34, 30)] * 2, (0, 0, 0), None)
        self.assertFalse(r["clears"])
        self.assertIn("needs 3", r["why"])

    def test_a_game_he_did_not_play_is_not_a_game(self):
        state = self.p.model_state()
        self.p.model_add_game(state, [["AAA", "BAD", "a", "A", "F", 30, 20], ["AAA", "BAD", "b", "B", "F", 0, 0]])
        self.assertEqual(list(state["hist"]), ["a"])
        self.assertEqual(state["league"]["F"], (20, 30))


class TheBookItKeeps(PropsCase):

    EVENT = {"id": "401909868", "shortName": "AAA @ BBB", "date": "2026-10-26T23:00Z", "season": {"type": 2},
             "competitions": [{"status": {"type": {"name": "STATUS_SCHEDULED"}},
                               "competitors": [{"homeAway": "home", "team": {"abbreviation": "BBB"}},
                                               {"homeAway": "away", "team": {"abbreviation": "AAA"}}]}]}
    NOW = datetime(2026, 10, 26, 21, 30, tzinfo=timezone.utc)          # 17:30 ET

    def boards(self, n_players=3):
        """Several games, each with a player who clears."""
        out = []
        for i in range(n_players):
            out.append({"event_id": f"e{i}", "match": f"G{i}", "starts_utc": "2026-10-26T23:30Z",
                        "status": "STATUS_SCHEDULED",
                        "players": [{"athlete_id": f"a{i}", "name": f"P{i}", "team": "AAA", "opp": "BAD", "pos": "F",
                                     "opp_rank": 1, "best": {"line": 20.0, "price": -150, "market_pct": 60.0 - i,
                                                             "hit_pct": 80.0, "games": 15, "p_used": 68.0,
                                                             "edge_pts": 8.0, "worth_pct": 3.0 + i, "clears": True,
                                                             "why": "w"}}]})
        return out

    def test_two_a_day_most_likely_first(self):
        bets, why = self.p.pick(self.boards(3), [], [], "2026-10-26", self.NOW)
        self.assertEqual([b["athlete"] for b in bets], ["P0", "P1"])
        self.assertEqual({b["book"] for b in bets}, {"props"})
        for b in bets:
            self.b.place(b, now=self.NOW)       # stamped on the test's day, not the day it runs
        open_bets, settled, _ = self.p.props_bets(self.b)
        bets, why = self.p.pick(self.boards(3), open_bets, settled, "2026-10-26", self.NOW)
        self.assertEqual(bets, [])
        self.assertIn("the cap is 2", why)

    def test_one_a_game_and_none_about_to_start(self):
        b = self.boards(2)
        b[1]["event_id"] = "e0"
        self.assertEqual(len(self.p.pick(b, [], [], "2026-10-26", self.NOW)[0]), 1)
        soon = self.boards(1)
        soon[0]["starts_utc"] = (self.NOW + timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%MZ")
        self.assertEqual(self.p.pick(soon, [], [], "2026-10-26", self.NOW)[0], [])

    def test_the_props_stop(self):
        settled = [{"profit": -100.0, "utc": "2026-12-05 17:00:00"}] * 10
        bets, why = self.p.pick(self.boards(1), [], settled, "2026-10-26", self.NOW)
        self.assertEqual(bets, [])
        self.assertIn("props stop", why)
        self.assertIn("Ace's own betting is not affected", why)

    def test_the_stop_counts_from_the_rule_change(self):
        # Owner, 2026-11-03 ("A"): a rule change starts its own count - again
        # on 2026-12-04, the worth band.
        old = [{"profit": -100.0, "utc": f"2026-11-{10 + i} 17:00:00"} for i in range(10)]
        self.assertIsNone(self.p.stop_reason(old), "the old rule's losses do not pause the new one")
        late_night = [{"profit": -100.0, "utc": "2026-12-04 03:30:00"}]          # 22:30 ET on Dec 3
        self.assertEqual(self.p.counted(late_night), [], "placed on Dec 3 Eastern")
        new = [{"profit": -100.0, "utc": "2026-12-04 16:00:00"}] * 9
        self.assertIsNone(self.p.stop_reason(old + new), "$900 since")
        self.assertIn("lost $1,000.00 settled since 2026-12-04",
                      self.p.stop_reason(old + new + [{"profit": -100.0, "utc": "2026-12-05 16:00:00"}]))

    def test_graded_by_his_points_and_voided_if_he_sat(self):
        bet = self.bet()
        store = self.store([("2026-10-26", [["AAA", "BBB", "6583", "Player One", "F", 33, 24]])])
        store["games"] = {"401909868": store["games"]["g0"]}
        self.assertEqual(self.p.grade(bet, store, self.NOW + timedelta(hours=4))[:2], ("won", 55.87))
        store["games"]["401909868"]["rows"][0][6] = 19
        self.assertEqual(self.p.grade(bet, store, self.NOW)[:2], ("lost", -100.0))
        store["games"]["401909868"]["rows"][0][5] = 0
        self.assertEqual(self.p.grade(bet, store, self.NOW)[0], "void")
        self.assertIsNone(self.p.grade(bet, {"games": {}}, self.NOW), "waits for the final")
        self.assertEqual(self.p.grade(bet, {"games": {}}, self.NOW + timedelta(hours=80))[0], "void")

    def test_a_dry_run_end_to_end_on_the_real_ladder(self):
        store = self.season(aid="6583", team="AAA", vs=("BAD",), pts=[24] * 18 + [15, 16])   # 90% at 20+
        event = json.loads(json.dumps(self.EVENT))
        event["competitions"][0]["competitors"][0]["team"]["abbreviation"] = "BAD"

        def get(url):
            if "scoreboard" in url:
                return {"events": [event]}
            return LADDER if "propBets" in url else {"items": [{"provider": {"name": "DraftKings"},
                                                                "propBets": {"$ref": "http://x/propBets?lang=en"}}]}
        doc = self.p.scan("late", get, store, self.NOW)
        player = next(p for p in doc["games"][0]["players"] if p["athlete_id"] == "6583")
        self.assertEqual((player["opp"], player["opp_rank"]), ("BAD", 1))
        # Option C (2026-12-03): the minutes model. 24 a night (twice 15-16)
        # against the defence that gives forwards the most (x1.18): it expects
        # 26.6. 15+ at -610 is past the -400 cap; 25+ at +156 is worth +21.6%,
        # too good to be true; of 18+, 20+ and 22+ inside the band the
        # shortest price is 18+ at -287, worth +6.7%.
        self.assertEqual((player["mu"], player["def_factor"]), (26.6, 1.181))
        best = player["best"]
        self.assertEqual((best["line"], best["price"]), (18.0, -287), "the real rung, the real price")
        self.assertEqual((best["model_pct"], best["worth_pct"]), (86.6, 6.7))
        rung = {r["line"]: r for r in player["rungs"]}
        self.assertIn("shorter than -400", rung[15.0]["why"])
        self.assertEqual((rung[25.0]["worth_pct"], rung[25.0]["clears"]), (21.6, False))
        self.assertTrue(rung[20.0]["clears"] and rung[22.0]["clears"], "in the band too, at longer prices")
        bets, _ = self.p.pick(doc["games"], [], [], doc["day"], self.NOW)
        self.assertEqual([b["selection"] for b in bets], ["Player One 18+ pts"])
        self.assertEqual((bets[0]["worth_pct"], bets[0]["mu"]), (6.7, 26.6))
        self.assertTrue(json.loads((self.root / "agents/ace/data/props-board.json").read_text())["games"])


class EachRunTakesItsHalf(PropsCase):
    """2026-10-29, owner: "Why hasn't this placed any bets so far". The 17:30
    run decided its half by the 17:45 split between afternoon and evening
    games, so it took the afternoon - nothing, on a weekday - and the evening
    slate was never judged. Its board was saved with no games at all."""

    def test_the_timers_two_runs_take_the_two_halves(self):
        timer = (ROOT / "deploy" / "ace-props.timer").read_text()
        times = [l.split()[1] for l in timer.splitlines() if l.startswith("OnCalendar=")]
        parts = [self.p.part_of(datetime(2026, 10, 28, int(t[:2]), int(t[3:5]))) for t in times]
        self.assertEqual(dict(zip(times, parts)), {"12:30": "early", "17:30": "late"})

    def test_a_run_with_no_part_given_judges_the_evening_games_at_1730(self):
        event = {"id": "e1", "shortName": "CLE @ ATL", "date": "2026-10-29T23:30Z", "season": {"type": 2},
                 "competitions": [{"status": {"type": {"name": "STATUS_SCHEDULED"}},
                                   "competitors": [{"homeAway": "home", "team": {"abbreviation": "ATL"}},
                                                   {"homeAway": "away", "team": {"abbreviation": "CLE"}}]}]}
        get = lambda url: {"events": [event]} if "scoreboard" in url else {"items": []}
        at_1730 = datetime(2026, 10, 29, 21, 30, tzinfo=timezone.utc)
        part = self.p.part_of(self.p.et_time.to_eastern(at_1730))
        doc = self.p.scan(part, get, {"games": {}}, at_1730)
        self.assertEqual([g["match"] for g in doc["games"]], ["CLE @ ATL"], "the 19:30 ET game is on the board")


class AcesOwnBookIgnoresIt(PropsCase):
    """The bankroll is shared; nothing else is."""

    def ace_bet(self, i):
        return self.b.place({"sport": "nba", "event_id": f"ace{i}", "match": f"M{i}", "selection": f"T{i} ML",
                             "side": "home", "starts_utc": "2026-10-27T00:00Z", "price": 110})

    def test_the_money_is_shared(self):
        self.bet()
        doc = json.loads((self.root / "agents/ace/state/bankroll.json").read_text())
        self.assertEqual(doc["bankroll"], 9900.0)
        self.assertEqual((len(doc["open_bets"]), len(doc["props_open_bets"])), (0, 1))

    def test_not_in_his_four(self):
        for i in range(4):
            self.bet(event_id=f"p{i}", selection=f"P{i} 20+ pts", athlete_id=str(i))
        self.assertIsNone(self.b.refusal("nba", "ace1", "T1 ML"), "four props bets do not fill his cap")
        for i in range(4):
            self.ace_bet(i)
        self.assertIn("cap is 4", self.b.refusal("nba", "ace9", "T9 ML"))

    def test_not_in_his_fault_stop(self):
        for i in range(31):
            e = self.bet(event_id=f"p{i}", selection=f"P{i} 20+ pts", athlete_id=str(i))
            self.b.append({"kind": "settle", "id": e["id"], "utc": "2026-10-27 05:00:00", "result": "lost",
                           "profit": -100.0, "detail": "x"})
        self.assertIsNone(self.b.fault_stop(), "$3,100 of props losses do not stop Ace")

    def test_his_settle_leaves_it_to_props(self):
        self.bet()
        (self.root / "agents/ace/state/results.json").write_text(json.dumps(
            {"nba|401909868": {"status": "STATUS_FINAL", "winner": "home", "home": "BBB", "away": "AAA",
                               "home_score": 100, "away_score": 90, "match": "AAA @ BBB"}}))
        self.assertEqual(self.b.settle(results_path=self.root / "agents/ace/state/results.json"), [])
        # Three days on with no result, his settle voids his own bets; a props
        # bet waits for its box score, which only ace-props.py reads.
        late = datetime(2026, 10, 30, tzinfo=timezone.utc)
        self.assertEqual(self.b.settle(results_path=self.root / "nothing.json", now=late), [])

    def test_his_checker_still_balances(self):
        e = self.bet()
        self.b.append({"kind": "settle", "id": e["id"], "utc": "2026-10-27 05:00:00", "result": "won",
                       "profit": 55.87, "detail": "x"})
        self.ace_bet(1)
        self.b.rebuild()
        verify = load("ace_verify_props", "ace-verify.py")
        problems = []
        with contextlib.redirect_stdout(io.StringIO()):
            verify.reconcile(json.loads((self.root / "agents/ace/state/bankroll.json").read_text()), problems)
        self.assertEqual(problems, [])
        # 2026-10-30: drift() counted the props bets against his own lists, so
        # the first props bet failed every cycle after it - "4 open bets
        # listed, the bets give 5; 56 settled listed, the bets give 57".
        self.bet(event_id="401909999", selection="Player Two 25+ pts", athlete_id="7")
        self.b.rebuild()
        self.assertIsNone(self.b.drift())
        problems = []
        verify.check_book(problems)
        self.assertEqual(problems, [])
        doc = json.loads((self.root / "agents/ace/state/bankroll.json").read_text())
        doc["props_open_bets"] = []                                    # a hand edit is still seen
        (self.root / "agents/ace/state/bankroll.json").write_text(json.dumps(doc))
        self.assertIn("0 Ace Props open bets listed, the bets give 1", self.b.drift())

    def test_not_in_his_coach(self):
        e = self.bet()
        self.b.append({"kind": "settle", "id": e["id"], "utc": "2026-10-27 05:00:00", "result": "won",
                       "profit": 55.87, "detail": "x"})
        coach = load("coach_props", "coach.py")
        self.assertEqual(coach.ace_rows(), [])

    def test_not_in_his_no_ai_comparison(self):
        src = (SCRIPTS / "ace-baselines.py").read_text()
        self.assertIn('b.get("side") in ("home", "away")', src, "a props bet's side is 'over'")


class TheResultsCanBeFiltered(PropsCase):
    """Owner, 2026-11-23: "Can we sort the results with wins and loses". The
    page filters by result, so it needs every settled bet: the latest 40
    left older wins out of "Won"."""

    def test_every_settled_bet_reaches_the_page_newest_first(self):
        now = datetime(2026, 11, 20, 12, tzinfo=timezone.utc)
        for i in range(45):
            e = self.b.place({"book": "props", "sport": "nba", "event_id": str(i), "match": "A @ B",
                              "selection": f"P{i} 20+ pts", "price": 100, "starts_utc": "2026-11-20T23:00Z"},
                             now=now + timedelta(minutes=i))
            self.b.append({"kind": "settle", "id": e["id"], "utc": "2026-11-21 05:00:00",
                           "result": "won" if i % 3 == 0 else "lost", "profit": 100.0 if i % 3 == 0 else -100.0,
                           "detail": "x"})
        settled = self.p.board_json()["settled"]
        self.assertEqual(len(settled), 45)
        self.assertEqual(settled[0]["selection"], "P44 20+ pts", "newest first")
        self.assertEqual(sum(1 for x in settled if x["result"] == "won"), 15)

    def test_the_page_has_the_filter(self):
        page = (ROOT / "mission-control-api" / "public" / "ace-props.html").read_text()
        for bit in ("data-rf=", "['won', 'Won']", "['lost', 'Lost']", "rf = f.dataset.rf"):
            self.assertIn(bit, page)


class WhatIsWinning(PropsCase):
    """Owner, 2026-11-23, "Do a, b and c": the bets since the rule change,
    grouped by price, games behind the hit rate, claimed edge, position,
    opponent's rank and the close - each group's profit with a luck range,
    and a group called real only when the range does not reach zero."""

    def settle_many(self, specs, placed=datetime(2026, 12, 10, 16, tzinfo=timezone.utc), first=0):
        for i, (price, won, games) in enumerate(specs, start=first):
            e = self.b.place({"book": "props", "sport": "nba", "event_id": str(i), "match": "A @ B",
                              "selection": f"P{i} 20+ pts", "price": price, "starts_utc": "2026-11-10T23:00Z",
                              "games": games, "edge_pts": 25.0, "pos": "G", "opp_rank": 2},
                             now=placed + timedelta(minutes=i))
            profit = round(100 * (self.b.decimal_odds(price) - 1), 2) if won else -100.0
            self.b.append({"kind": "settle", "id": e["id"], "utc": "2026-11-11 05:00:00",
                           "result": "won" if won else "lost", "profit": profit, "detail": "x"})

    def test_a_steady_winner_is_more_than_luck_and_a_coin_flip_is_not(self):
        self.settle_many([(100, True, 3)] * 30 + [(250, i % 2 == 0, 1) for i in range(10)] + [(350, False, 2)] * 2)
        bd = self.p.board_json()["breakdown"]
        price = {r["label"]: r for r in bd["groups"][0]["rows"]}
        self.assertEqual((price["+100 to +199"]["bets"], price["+100 to +199"]["won"]), (30, 30))
        self.assertTrue(price["+100 to +199"]["real"], "30 wins from 30 at evens")
        self.assertFalse(price["+200 to +299"]["real"], "5 of 10 at +250 is inside luck")
        self.assertEqual(price["favourites (minus)"]["bets"], 0)
        games = {r["label"]: r["bets"] for r in bd["groups"][1]["rows"]}
        self.assertEqual((games["1 game"], games["2 games"], games["3 or more"]), (10, 2, 30))
        self.assertEqual(bd["all"]["profit"], 30 * 100.0 + 5 * 250.0 - 5 * 100.0 - 2 * 100.0)
        self.assertEqual(price["+300 and longer"]["bets"], 2)
        # Every bet is in exactly one group under each heading (the close needs a close, so not that one).
        for g in bd["groups"][:5]:
            self.assertEqual(sum(r["bets"] for r in g["rows"]), bd["all"]["bets"], g["title"])

    def test_only_bets_since_the_rule_change(self):
        self.settle_many([(100, False, 30)] * 4, placed=datetime(2026, 11, 20, 16, tzinfo=timezone.utc))
        self.settle_many([(100, True, 2)] * 2, first=10)
        bd = self.p.board_json()["breakdown"]
        self.assertEqual((bd["all"]["bets"], bd["all"]["won"], bd["since"]), (2, 2, self.p.STOP_FROM))
        self.assertEqual(bd["judge_at"], 100)

    def test_beat_the_close_counts_only_bets_since_the_rule_change(self):
        # Owner, 2026-11-23, option A: two old-rule Mathurin bets (+372 closing
        # +152, +236 closing +134) carried the whole-history average to +1.6%.
        self.settle_many([(372, False, 22)], placed=datetime(2026, 10, 29, 21, tzinfo=timezone.utc))
        self.settle_many([(150, False, 2)], first=10)
        f = self.b.fold(self.b.events())
        ids = {x["selection"]: x["id"] for x in f["settled"]}
        self.p._write(self.p.CLOSES, {ids["P0 20+ pts"]: {"price": 152, "at": "x"},
                                      ids["P10 20+ pts"]: {"price": 160, "at": "x"}})
        s = self.p.board_json()["summary"]
        clv = load("ace_clv_since", "ace-clv.py")
        self.assertEqual((s["with_close"], s["avg_clv_pct"]), (1, clv.clv_at(150, self.p.implied(160))))
        self.assertLess(s["avg_clv_pct"], 5, "not the old bet's +87%")

    def test_the_page_draws_it(self):
        page = (ROOT / "mission-control-api" / "public" / "ace-props.html").read_text()
        for bit in ("${winning(D.breakdown)}", "What's winning", "No group is outside luck yet"):
            self.assertIn(bit, page)


class TheMinutesModel(PropsCase):
    """Owner, 2026-12-03, step 1: every game he played this season, not his
    one or two against the weakest defences - points a minute (recent games
    weigh more) x his minutes of late x the opponent's points a minute
    allowed to his position against the league. Replayed against the
    current rule before it bets anything."""

    def test_recent_games_weigh_more(self):
        old_then_hot = [(30, 15)] * 10 + [(30, 30)] * 10        # 0.5 a minute, then 1.0
        self.assertGreater(self.p.weighted_ppm(old_then_hot), 0.75)
        self.assertEqual(self.p.expected_minutes([(10, 5)] * 10 + [(36, 20)] * 5), 36)

    def test_a_defence_is_a_scale_pulled_to_one_while_it_has_few_games(self):
        self.assertEqual(self.p.defence_factor((0, 0, 0), 0.5), 1.0)
        one = self.p.defence_factor((60, 100, 1), 0.5)               # 0.6 a minute vs 0.5: 1.2 raw
        many = self.p.defence_factor((600, 1000, 30), 0.5)
        self.assertLess(one, many)
        self.assertAlmostEqual(many, 1 + 0.2 * 30 / 35)

    def test_the_chance_of_a_line(self):
        self.assertAlmostEqual(self.p.chance_over(20, 5, 20), 0.5398, places=3, msg="20+ includes 20")
        self.assertLess(self.p.chance_over(20, 5, 30), 0.05)
        self.assertIsNone(self.p.model_forecast([(30, 20)] * 2, (0, 0, 0), 0.5), "three games at least")

    def league(self, n_days=30, star_last=None):
        """A league of ten teams; player S on AAA scores 20 in 30 minutes,
        every night, against anyone."""
        games, d0 = [], datetime(2026, 10, 25)
        teams = ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG", "HHH", "III", "JJJ"]
        for i in range(n_days):
            day = (d0 + timedelta(days=i)).strftime("%Y-%m-%d")
            opp = teams[1 + i % 9]
            pts = star_last if (star_last is not None and i == n_days - 1) else 20
            rows = [["AAA", opp, "S", "Star", "F", 30, pts], [opp, "AAA", f"x{opp}", "Other", "F", 30, 15]]
            games.append((day, rows))
        return self.store(games)

    def test_the_live_bot_learns_only_from_games_before_today(self):
        store = self.league(n_days=10)
        last_day = max(g["date"] for g in store["games"].values())
        state = self.p.model_state_before(store, last_day)
        self.assertEqual(len(state["hist"]["S"]), 9, "not the day it judges")

    def test_the_replay_never_sees_the_game_it_forecasts(self):
        recs = []
        self.p.replay_model(self.league(star_last=200), draws=50, collect=recs)
        last = [r for r in recs if r["aid"] == "S" and r["game"] == "g29"]      # the 200-point night
        self.assertTrue(last)
        last = last[0]
        self.assertLess(last["mu"], 25, "his 200-point night is not in its own forecast")
        self.assertEqual(last["hit"], 1.0)

    def test_a_steady_scorer_is_read_better_than_by_a_few_games(self):
        r = self.p.replay_model(self.league(), draws=50)
        self.assertGreater(r["lines"], 0)
        self.assertLess(r["brier"]["new"], 0.1, "20 every night is easy to forecast")
        self.assertTrue(any(c["happened"] for c in r["calibration"]))
        self.assertIn("Replay since", self.p.replay_lines(r)[0])


class TheUsageStep(PropsCase):
    """Owner, 2026-12-03, option C step 2: add a factor only if the replay
    shows it helps. Usage did (Brier 0.2010 -> 0.1996 on the season's
    second half, luck range -0.0023 to -0.0005); pace and a teammate out did
    not. So: his shots a minute x minutes x points a shot, pulled toward the
    league's. Rows saved before shots were kept carry seven figures and are
    read again once."""

    def test_shots_are_field_goal_tries_and_some_free_throws(self):
        rows = self.p.rows_from(SUMMARY)
        boozer = [r for r in rows if r[3] == "Cameron Boozer"][0]
        self.assertEqual(boozer[7], 16.96, "6-13 FG, 9-9 FT: 13 + 0.44 x 9")
        self.assertIsNone(self.p.shots_of(["30", "12"], ["MIN", "PTS"]), "no FG column: unknown, not zero")

    def test_a_hot_shooter_is_pulled_toward_the_league(self):
        hot = [(30, 20, 10)] * 10                       # 20 points on 10 shots a night
        with_usage = self.p.model_forecast(hot, (0, 0, 0), 0.5, league_pps=1.0)[0]
        self.assertAlmostEqual(with_usage, 15.0, msg="(200 + 100) / (100 + 100) = 1.5 a shot, x 10 shots")
        self.assertAlmostEqual(self.p.model_forecast(hot, (0, 0, 0), 0.5)[0], 20.0, msg="no league figure: points a minute")
        old_rows = [(30, 20)] * 10
        self.assertAlmostEqual(self.p.model_forecast(old_rows, (0, 0, 0), 0.5, league_pps=1.0)[0], 20.0,
                               msg="games without shots: points a minute, as before")
        one_missing = [(30, 20, 10)] * 9 + [(30, 20, None)]
        self.assertAlmostEqual(self.p.model_forecast(one_missing, (0, 0, 0), 0.5, league_pps=1.0)[0], 20.0)

    def test_the_league_figure_counts_only_rows_with_shots(self):
        state = self.p.model_state()
        self.p.model_add_game(state, [["AAA", "BBB", "S", "Star", "F", 30, 20]])
        self.assertIsNone(self.p.league_pps(state))
        self.p.model_add_game(state, [["AAA", "BBB", "S", "Star", "F", 30, 30, 20.0]])
        self.assertEqual(self.p.league_pps(state), 1.5)
        self.assertEqual(state["hist"]["S"], [("BBB", 30, 20, None), ("BBB", 30, 30, 20.0)])

    def test_older_games_are_read_once_more_for_their_shots(self):
        store = {"games": {"401909850": {"date": "2026-10-25",
                                         "rows": [r[:7] for r in self.p.rows_from(SUMMARY)]}}}
        calls = []
        get = lambda url: calls.append(url) or SUMMARY
        self.assertEqual(self.p.fill_shots(store, get, sleep=lambda s: None), 1)
        self.assertTrue(all(len(r) == 8 for r in store["games"]["401909850"]["rows"]))
        self.assertIn("event=401909850", calls[0])
        self.assertEqual(self.p.fill_shots(store, get, sleep=lambda s: None), 0)
        self.assertEqual(len(calls), 1, "not read again")
        saved = json.loads((self.root / "agents/ace/data/props-boxscores.json").read_text())
        self.assertEqual(len(saved["games"]["401909850"]["rows"][0]), 8)


class WhereItShowsAndWhenItRuns(unittest.TestCase):

    def test_a_page_in_aces_house(self):
        server = (ROOT / "mission-control-api" / "server.js").read_text()
        self.assertIn("app.get('/ace-props'", server)
        self.assertIn("acePropsRoutes.register(app);", server)
        self.assertIn("app.get('/api/ace-props'", (ROOT / "mission-control-api" / "ace-props.js").read_text())
        village = (ROOT / "mission-control-api" / "public" / "village.html").read_text()
        self.assertIn("aceprops: '/ace-props?embed=1'", village)
        self.assertIn("['aceprops', '🎯', 'Ace Props']", village)
        self.assertIn("'aceprops-close'", village)
        ace = (ROOT / "mission-control-api" / "public" / "ace.html").read_text()
        self.assertIn('href="/ace-props"', ace)
        self.assertIn("props_profit", (ROOT / "mission-control-api" / "ace.js").read_text())

    def test_the_timers(self):
        t = (ROOT / "deploy" / "ace-props.timer").read_text()
        self.assertIn("OnCalendar=*-*-* 12:30 America/New_York", t)
        self.assertIn("OnCalendar=*-*-* 17:30 America/New_York", t)
        self.assertIn("ace-props.py run", (ROOT / "deploy" / "ace-props.service").read_text())
        self.assertIn("ace-props.py close", (ROOT / "deploy" / "ace-props-close.service").read_text())
        self.assertIn('"$ROOT"/deploy/"$AGENT"-*.timer', (SCRIPTS / "deploy.sh").read_text(),
                      "deploy.sh ace installs ace-props too")

    def test_logged_in_the_preregistration_as_not_a_rule_change(self):
        prereg = (ROOT / "agents" / "ace" / "PREREGISTRATION.md").read_text()
        self.assertIn("2026-10-26 — not a rule change: Ace Props", prereg)

    def test_its_files_stay_off_the_repo(self):
        ignore = (ROOT / ".gitignore").read_text()
        self.assertIn("agents/ace/data/*", ignore)          # props-boxscores, props-board, props-close


if __name__ == "__main__":
    unittest.main()
