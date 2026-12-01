"""The paper book's pages (scripts/warren-pages.py) and the data the book
keeps for them (warren-book.py: dividends, analyst targets, Warren's value).

The owner (2026-12-01): "build them and lets install them" - the Analysis,
Valuations, Dividends, Returns and Updates tabs mocked on the canvas. Every
figure is code's; these tests pin the arithmetic and the rules on real
captured Yahoo and Nasdaq pages."""
import importlib.util
import io
import json
import sys
from contextlib import redirect_stdout
from unittest import mock
import unittest
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_warren_book as tb  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
NOW = tb.NOW


class Base(tb.Base):
    def setUp(self):
        super().setUp()
        spec = importlib.util.spec_from_file_location("warren_pages_t", ROOT / "scripts" / "warren-pages.py")
        self.p = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.p)
        self.p.B = self.b          # the same book module the test drives
        self.p.W = self.W

    def run_book(self, **kw):
        self.check(when=NOW)
        self.alert()
        return self.tick(tb.votes(bull="hold", bear="hold", risk="hold"), **kw)

    def chart_file(self, sym, closes, divs=()):
        self.W.write_json(self.b.CHARTS / f"{sym}.json", {"day": "2026-11-24", "closes": closes, "divs": list(divs)})


class TheBookKeepsWhatThePagesNeed(Base):
    def test_yahoos_dividends_are_kept_with_the_prices(self):
        self.b.chart("KMI", NOW, tb.fake_get)
        divs = self.b.cached("KMI", "divs")
        self.assertEqual(divs[0], ("2025-02-03", 0.288))
        self.assertTrue(all(a > 0 for _, a in divs))

    def test_a_chart_saved_without_dividends_is_fetched_again(self):
        # Bug 2026-12-01: the 07:40 run saved charts in the old format (no "divs"),
        # the update arrived, and every later run that day took them as fresh -
        # the Dividends tab said no stock had paid one.
        self.W.write_json(self.b.CHARTS / "KMI.json", {"day": NOW.strftime("%Y-%m-%d"), "closes": [["2026-11-20", 27.5]]})
        self.b.chart("KMI", NOW, tb.fake_get)
        self.assertTrue(self.b.cached("KMI", "divs"))
        calls = []
        self.b.chart("KMI", NOW, lambda url, ua=None, headers=None: calls.append(url))
        self.assertEqual(calls, [])                                                              # and once it has them, once a day

    def test_fetch_refreshes_without_meeting(self):
        self.run_book()
        self.W.write_json(self.b.CHARTS / "KMI.json", {"day": NOW.strftime("%Y-%m-%d"), "closes": [["2026-11-20", 27.5]]})
        out = io.StringIO()
        real = self.b.prefetch
        with mock.patch.object(self.b, "prefetch", side_effect=lambda book, now, get=None: real(book, now, tb.fake_get)), \
                mock.patch.object(self.b, "tick", side_effect=AssertionError("fetch must not run the panel")), redirect_stdout(out):
            self.assertEqual(self.b.main(["fetch"]), 0)
        self.assertIn("KMI", json.loads(out.getvalue())["fetched"])
        self.assertTrue(self.b.cached("KMI", "divs"))

    def test_analyst_targets_are_fetched_once_a_day(self):
        calls = []

        def get(url, ua=None, headers=None):
            calls.append(url)
            return tb.fake_get(url, ua, headers)
        self.b.target("KMI", NOW, get)
        self.b.target("KMI", NOW + timedelta(hours=3), get)
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.b.target_of("KMI")["avg"], 92.33)

    def test_warrens_cash_flow_value_is_the_stated_sum(self):
        n = {"fcf_ttm": 100.0, "market_cap": 1000.0, "price": 10.0, "revenue_years": [["2024", 100], ["2025", 110]]}
        g, f, total = 0.10, 100.0, 0.0
        for t in range(1, 11):
            f *= 1 + g + (0.03 - g) * (t - 1) / 9
            total += f / 1.09 ** t
        total += f * 1.03 / 0.06 / 1.09 ** 10
        self.assertEqual(self.b.cash_value(n), round(total / 100, 2))
        self.assertIsNone(self.b.cash_value(dict(n, fcf_ttm=-5)))                       # no cash, no value
        self.assertEqual(self.b.cash_value(dict(n, revenue_years=[["2024", 100], ["2025", 300]])),
                         self.b.cash_value(dict(n, revenue_years=[["2024", 100], ["2025", 120]])))  # growth capped at 20%

    def test_the_blend_is_the_average_of_what_it_has(self):
        self.check()
        self.b.target("KMI", NOW, tb.fake_get)
        fv = self.b.fair_values("KMI")
        self.assertEqual(fv["blend"], round((fv["cash"] + fv["target"]) / 2, 2))
        self.assertEqual(self.b.fair_values("ZZZZ"), {"cash": None, "target": None, "blend": None, "cash_left_out": None, "why": None})

    def test_dividends_are_paid_once_and_only_after_the_book_held_it(self):
        book = self.b.ensure_book(NOW)
        self.chart_file("KMI", [["2026-11-20", 27.5]], [["2026-11-20", 0.30], ["2026-11-30", 0.30], ["2026-12-20", 0.30]])
        cash = book["cash"]
        later = NOW + timedelta(days=10)
        paid = self.b.credit_dividends(book, later)
        self.assertEqual([(e["ex_date"], e["amount"]) for e in paid], [("2026-11-30", 1.2)])   # 4 shares x $0.30
        self.assertEqual(book["cash"], round(cash + 1.2, 2))
        self.assertEqual(self.b.credit_dividends(book, later), [])                              # not twice
        self.assertEqual(book["baseline_divs"], 1.2)                                            # the copy is paid too

    def test_every_run_records_warrens_value(self):
        self.run_book()
        h = self.b.load_book()["history"][-1]
        self.assertIn("fair", h)
        self.assertEqual(h["stocks"], self.b.stocks_value(self.b.load_book()))


class AnOutOfReachCashFlowValueIsLeftOut(Base):
    """Owner, 2026-12-01: OSCR showed 877% undervalued. An insurer's cash flow is
    mostly customers' money (Oscar: about $4.1b in 12 months, half its market value),
    and Warren grew it 20% a year. "Do 1 and 2": no cash-flow value for banks,
    lenders, brokers and insurers, and none over 3x the price or the top target."""

    # Oscar Health as filed and quoted on 2026-12-01 (StockAnalysis cash flow and
    # revenue from its filings; Nasdaq's summary: market cap, previous close)
    OSCR = {"symbol": "OSCR", "cik": 1568651, "price": 27.20, "market_cap": 7666177050.0, "fcf_ttm": 4142e6,
            "revenue_years": [["2023", 5863e6], ["2024", 9178e6], ["2025", 11701e6]]}

    def test_the_sec_code_is_read_from_its_real_record(self):
        rec = (ROOT / "tests" / "fixtures" / "warren-sec-submissions-oscr.json").read_text()
        got = self.W.sec_industry(1568651, get=lambda url, ua=None, headers=None: rec)
        self.assertEqual(got, {"sic": 6324, "description": "Hospital & Medical Service Plans"})
        self.assertEqual(self.W.sec_industry(1568651, cached_only=True), got)                    # kept for the pages

    def test_a_missing_record_never_stops_a_check(self):
        def down(url, ua=None, headers=None):
            raise OSError("no network")
        self.assertIsNone(self.W.sec_industry(1568651, get=down))

    def test_insurers_and_banks_are_not_valued_on_cash_flow(self):
        # The SEC's own codes, read 2026-12-01: Oscar 6324, Lemonade 6331, JPMorgan 6021; Kinder Morgan 4922.
        ok = dict(self.OSCR, price=1000.0, fcf_ttm=1e8)                                         # a sane value on its own
        cv = self.b.cash_value(ok)
        for sic in (6324, 6331, 6021):
            why = self.b.cash_left_out(dict(ok, sic=sic, sic_description="x"), cv, None)
            self.assertIn(f"SEC industry {sic}", why)
        self.assertIsNone(self.b.cash_left_out(dict(ok, sic=4922), cv, None))
        self.assertIsNone(self.b.cash_left_out(dict(ok, sic=6798), cv, None))                   # a REIT is valued as before

    def test_oscars_real_figures_are_caught_even_without_its_code(self):
        cv = self.b.cash_value(self.OSCR)
        self.assertGreater(cv, 3 * self.OSCR["price"])                                           # what showed 877%
        self.assertIn("times the price", self.b.cash_left_out(self.OSCR, cv, None))

    def test_above_the_highest_analyst_target_is_left_out(self):
        n = dict(self.OSCR, price=100.0, fcf_ttm=4e8)
        cv = self.b.cash_value(n)
        self.assertLess(cv, 300)
        self.assertIn("highest analyst target", self.b.cash_left_out(n, cv, {"avg": 50, "high": cv - 1}))
        self.assertIsNone(self.b.cash_left_out(n, cv, {"avg": 50, "high": cv + 1}))

    def test_the_value_then_rests_on_the_analysts_alone_and_says_why(self):
        self.check()
        self.b.target("KMI", NOW, tb.fake_get)
        c = self.W.latest("KMI")
        c["numbers"].update(sic=6324, sic_description="Hospital & Medical Service Plans")
        self.W.save(c)
        fv = self.b.fair_values("KMI")
        self.assertIsNone(fv["cash"])
        self.assertEqual(fv["blend"], fv["target"])
        self.assertEqual(fv["cash_left_out"], self.b.cash_value(c["numbers"]))
        self.assertIn("customers' money", fv["why"])

    def test_older_checks_get_their_code_on_the_books_run(self):
        self.check()
        asked = []

        def get(url, ua=None, headers=None):
            if "submissions/" in url:
                asked.append(url)
                return '{"sic": "4922", "sicDescription": "Natural Gas Transmission"}'
            return tb.fake_get(url, ua, headers)
        book = self.b.ensure_book(NOW)
        self.b.prefetch(book, NOW, get)
        self.assertTrue(any("CIK0001506307" in u for u in asked))
        self.assertEqual(self.W.sec_industry(1506307, cached_only=True)["sic"], 4922)


class TheHeader(Base):
    def test_since_start_is_against_the_books_first_day(self):
        self.run_book()
        book = self.b.load_book()
        first = book["history"][0]["value"]
        book["history"].append(dict(book["history"][0], value=first * 1.5))
        self.W.write_json(self.b.BOOK, book)
        h = self.p.tab("analysis", NOW)["header"]
        self.assertEqual(h["since"], self.b.pct(self.b.value(book) - first, first))


class TheAnalysisTab(Base):
    def test_scorecard_weighs_each_step_by_the_stocks_weight(self):
        self.run_book()
        a = self.p.tab("analysis", NOW)
        cash = next(x for x in a["scorecard"] if x["key"] == "cash")
        self.assertEqual((cash["score"], cash["lift"][0]["rating"]), (3.0, "Yellow"))           # KMI's only check: Cash is Yellow
        self.assertEqual(cash["covered"], 39)                                                   # TSLA has no check

    def test_each_measure_has_its_rule(self):
        self.run_book()
        h = next(x for x in self.p.holdings_of(self.b.load_book()) if x["symbol"] == "KMI")
        self.assertEqual(self.p.metric(h, "fcf_yield"), (4.4, False))                            # Warren's line is 5%
        self.assertEqual(self.p.metric(h, "interest_cover"), (3.1, False))                       # his line is 8x
        v, good = self.p.metric(h, "dilution")
        self.assertEqual((round(v, 2), good), (0.14, False))                                     # 2,220m -> 2,223m shares
        v, good = self.p.metric(h, "margin_trend")
        self.assertEqual((round(v, 1), good), (4.7, True))                                       # 13.3% -> 18.0%

    def test_a_stock_without_the_figure_is_named_not_plotted(self):
        self.run_book()
        a = self.p.tab("analysis", NOW)
        cash = next(t for c in a["charts"] if c["title"] == "Valuation" for t in c["tabs"] if t["label"] == "Cash-flow value")
        self.assertEqual([p["symbol"] for p in cash["points"]], ["KMI"])
        self.assertEqual(cash["note"], "No figure for TSLA.")

    def test_risk_measures_on_a_known_series(self):
        up = [("2026-01-%02d" % (i + 1), 100 * 1.01 ** i) for i in range(30)]
        rets = self.p.returns_of(up)
        self.assertAlmostEqual(self.p.beta(rets, rets), 1.0)
        self.assertEqual(self.p.drawdown([("a", 100), ("b", 120), ("c", 90), ("d", 130)]), 90 / 120 - 1)
        self.assertAlmostEqual(self.p.vol(rets), 0.0)
        self.assertEqual(self.p.risk_score(0.3, -0.25, 1.0), 50)


class TheValuationsTab(Base):
    def test_a_check_over_30_days_old_is_out_of_date(self):
        self.run_book()
        v = self.p.tab("valuations", NOW + timedelta(days=31))
        kmi = next(r for r in v["rows"] if r["symbol"] == "KMI")
        self.assertEqual((kmi["age_days"], kmi["stale"]), (31, True))
        self.assertEqual(kmi["news"]["title"], "Kinder Morgan cuts its dividend")

    def test_warrens_value_line_is_what_each_run_recorded(self):
        self.run_book()
        v = self.p.tab("valuations", NOW)
        self.assertEqual(v["fair_since"], "2026-11-24")
        self.assertTrue(all(x["fair"] is None or x["date"] >= v["fair_since"] for x in v["history"]))


class TheDividendsTab(Base):
    def test_next_dates_follow_the_usual_gap_and_the_checks_are_warrens(self):
        self.run_book()
        self.chart_file("TSLA", [["2026-11-20", 350.0]])                                       # Tesla pays none
        d = self.p.tab("dividends", NOW)
        kmi = d["payers"][0]
        self.assertEqual((kmi["symbol"], kmi["per_year"]), ("KMI", 4))
        self.assertTrue(all(e["date"] > "2026-11-24" for e in kmi["next"]))
        self.assertEqual(kmi["next12"], round(4 * kmi["last"]["amount"] * 4, 2))
        checks = {c["text"]: c["ok"] for c in kmi["checks"]}
        self.assertFalse(checks["Free cash flow covers it 1.5 times or more"])                   # 1.17x
        self.assertTrue(checks["Never cut in the years the filings show"])
        self.assertEqual(kmi["score"], sum(checks.values()))
        self.assertEqual([o["symbol"] for o in d["others"]], ["TSLA"])


class TheReturnsTab(Base):
    def test_the_columns_add_up_and_a_sale_locks_in_its_gain(self):
        self.run_book()
        book = self.b.load_book()
        self.b.sell(book, "KMI", 2.0, 30.0, tb.NOW.isoformat(), "x", "test sale")
        book.setdefault("dividends", []).append({"utc": NOW.isoformat(), "symbol": "KMI", "ex_date": "2026-11-30", "per_share": 0.3, "shares": 2.0, "amount": 0.6})
        self.W.write_json(self.b.BOOK, book)
        r = self.p.tab("returns", NOW)
        kmi = next(x for x in r["rows"] if x["symbol"] == "KMI")
        self.assertEqual(kmi["realized"], 10.0)                                                  # 2 shares x ($30 - $25)
        self.assertEqual(kmi["dividends"], 0.6)
        self.assertEqual(kmi["total"], round(kmi["unrealized"] + kmi["realized"] + kmi["dividends"], 2))
        self.assertEqual([t["kind"] for t in kmi["tx"]], ["Start", "Sell", "Dividend"])
        self.assertEqual(r["start_cash"], self.b.START_CASH)   # the page once typed its own $500 for this
        t = r["total"]
        self.assertEqual(t["total"], round(t["unrealized"] + t["realized"] + t["dividends"], 2))


class TheUpdatesTab(Base):
    def test_news_carries_what_the_panel_did(self):
        self.run_book()
        u = self.p.tab("updates", NOW)
        news = u["items"][0]
        self.assertEqual((news["cat"], news["unread"]), ("Live news", True))
        self.assertTrue(news["act"].startswith("Hold - 3 hold. Looks again 2026-12-08"))

    def test_read_and_dismiss_are_kept(self):
        self.run_book()
        first = self.p.tab("updates", NOW)["items"][0]["id"]
        self.p.mark([first])
        self.assertFalse(self.p.tab("updates", NOW)["items"][0]["unread"])
        self.p.mark([first], dismiss=True)
        self.assertNotIn(first, [i["id"] for i in self.p.tab("updates", NOW)["items"]])

    def test_no_book_yet(self):
        self.assertEqual(self.p.tab("returns", NOW), {"started": False})

    def test_every_id_is_one_the_deck_will_take(self):
        # Bug 2026-12-01 (preview): a Risks id carried its check's name, "Profit
        # margin", and the space failed warren.js's id pattern - Mark read and
        # Dismiss did nothing. The pattern is read from warren.js, its one place.
        import re
        js = (ROOT / "mission-control-api" / "warren.js").read_text()
        pattern = re.compile(re.search(r"/(\^\[\\w:\.\\-\+\|\]\{1,160\}\$)/", js).group(1))
        self.W.write_json(self.W.HOLDINGS, {"holdings": [{"symbol": "HIMS", "amount": 300, "avg_price": 30.0}]})
        self.check("HIMS", when=NOW)
        self.run_book()
        items = self.p.tab("updates", NOW)["items"]
        self.assertTrue(any(i["cat"] == "Risks" for i in items))
        for i in items:
            self.assertRegex(i["id"], pattern)
            self.assertNotIn(" ", i["id"])          # the page splits its button data on spaces


class TheHoldingsTab(Base):
    """The owner, 2026-12-01: "I want my holdings page to look like this as well
    note the sidebar section as well" - Simply Wall St's Holdings layout."""

    def test_the_snapshot_keeps_each_stocks_value_for_the_stacked_chart(self):
        self.run_book()
        last = self.b.load_book()["history"][-1]
        self.assertEqual(set(last["parts"]), {"KMI", "TSLA"})
        self.assertAlmostEqual(sum(last["parts"].values()), last["stocks"], places=1)

    def test_history_keeps_every_run_for_a_month_then_one_a_day(self):
        # Guards: 1,000 runs at 8 a day was four months - too short for 1Y and All time.
        book = self.b.ensure_book(NOW)
        old = [{"utc": (NOW - timedelta(days=40, hours=h)).isoformat(timespec="seconds"), "value": float(h)} for h in (1, 3, 5)]
        new = [{"utc": (NOW - timedelta(days=2, hours=h)).isoformat(timespec="seconds"), "value": float(h)} for h in (1, 3)]
        book["history"] = old + new
        self.b.snapshot(book, NOW)
        utc = [x["utc"][:10] for x in book["history"]]
        self.assertEqual(utc.count((NOW - timedelta(days=40)).strftime("%Y-%m-%d")), 1)       # three runs that day -> its last
        self.assertEqual(book["history"][0]["value"], 1.0)                                       # the latest of the three
        self.assertEqual(len(book["history"]), 1 + 2 + 1)

    def test_the_figures_are_the_other_tabs_figures(self):
        self.run_book()
        h = self.p.tab("holdings", NOW)
        r = self.p.tab("returns", NOW)
        self.assertEqual((h["total_return"], h["total_return_pct"]), (r["total"]["total"], r["total"]["pct"]))
        kmi = next(x for x in h["rows"] if x["symbol"] == "KMI")
        ret = next(x for x in r["rows"] if x["symbol"] == "KMI")
        self.assertEqual((kmi["total"], kmi["tx"]), (ret["total"], ret["tx"]))
        self.assertEqual(kmi["fair"], self.b.fair_values("KMI")["blend"])
        self.assertEqual(kmi["fair_gap"], self.b.pct(kmi["fair"] - kmi["price"], kmi["price"]))
        self.assertEqual(h["cards"]["est_dividends"], self.p.tab("dividends", NOW)["next12"])

    def test_one_day_move_is_the_last_two_closes(self):
        self.run_book()
        self.chart_file("KMI", [["2026-11-20", 25.0], ["2026-11-21", 26.0]])
        kmi = next(x for x in self.p.tab("holdings", NOW)["rows"] if x["symbol"] == "KMI")
        self.assertEqual(kmi["day_pct"], 4.0)
        self.assertEqual(kmi["day"], round(1.0 * kmi["shares"], 2))

    def test_rewards_and_risks_are_warrens_green_and_red_rows(self):
        self.run_book()
        kmi = next(x for x in self.p.tab("holdings", NOW)["rows"] if x["symbol"] == "KMI")
        c = self.W.latest("KMI")
        greens = [r["check"] for st in c["steps"].values() for r in st["rows"] if r["rating"] == "Green"]
        self.assertEqual([x["check"] for x in kmi["rewards"]], greens)
        self.assertEqual(kmi["risks"], [])                                                       # KMI's check has no Red row
        self.assertEqual([x["score"] for x in kmi["snowflake"]], [self.p.RATING[c["steps"][k]["rating"]] for k, _ in self.p.STEPS])

    def test_no_yearly_rate_from_a_few_days(self):
        self.run_book()
        self.assertIsNone(self.p.tab("holdings", NOW)["annual"])
        later = NOW + timedelta(days=200)
        h = self.p.tab("holdings", later)
        book = self.b.load_book()
        v, start = self.b.value(book), self.p.start_value(book)
        self.assertEqual(h["annual"], round(((v / start) ** (365 / h["days"]) - 1) * 100, 1))

    def test_the_sidebar_shows_how_warrens_value_was_made(self):
        # Owner, 2026-12-01: "Where does the over/under valued numbers come from, how
        # does he calculate them." The sidebar shows both halves and the growth used.
        self.run_book()
        kmi = next(x for x in self.p.tab("holdings", NOW)["rows"] if x["symbol"] == "KMI")
        self.assertEqual(kmi["fair_parts"], self.b.fair_values("KMI"))
        n = self.W.latest("KMI")["numbers"]
        self.assertEqual(kmi["growth_used"], round(100 * min(max(self.b.growth_rate(n), 0), self.b.MAX_GROWTH), 1))
        self.assertEqual(kmi["fcf_ttm"], n["fcf_ttm"])

    def test_news_in_the_sidebar_keeps_its_link(self):
        self.run_book()
        doc = self.W.read_json(self.W.ALERTS, {})
        doc["alerts"][0]["link"] = "https://www.reuters.com/kmi"
        self.W.write_json(self.W.ALERTS, doc)
        kmi = next(x for x in self.p.tab("holdings", NOW)["rows"] if x["symbol"] == "KMI")
        self.assertEqual(next(i for i in kmi["updates"] if i["cat"] == "Live news")["link"], "https://www.reuters.com/kmi")

    def test_your_notes_reach_the_sidebar(self):
        self.run_book()
        self.W.write_json(self.W.NOTES, {"KMI": [{"id": "ab12cd34", "text": "Hold for the dividend", "when_utc": NOW.isoformat()}]})
        kmi = next(x for x in self.p.tab("holdings", NOW)["rows"] if x["symbol"] == "KMI")
        self.assertEqual(kmi["notes"][0]["text"], "Hold for the dividend")


class TheDeckServesThem(unittest.TestCase):
    def test_routes_and_page(self):
        js = (ROOT / "mission-control-api" / "warren.js").read_text()
        self.assertIn("app.get('/api/warren/book/tab/:name'", js)
        self.assertIn("['holdings', 'analysis', 'valuations', 'dividends', 'returns', 'updates']", js)
        self.assertIn("app.get('/warren-book'", (ROOT / "mission-control-api" / "server.js").read_text())
        page = (ROOT / "mission-control-api" / "public" / "warren-book.html").read_text()
        for t in ("holdings", "analysis", "valuations", "dividends", "returns", "updates"):
            self.assertIn(f"data-tab=\"{t}\"", page)
        self.assertIn('href="/warren#book" id="panel"', page)                                    # Panel is the book view on Warren's page
        self.assertIn("app.post('/api/warren/notes'", js)                                        # the sidebar's notes save through it
        self.assertIn("#check=${encodeURIComponent(r.symbol)}", page)                            # Warren's full analysis

    def test_an_update_opens_its_article_and_only_a_web_link(self):
        # Owner, 2026-12-01: "Make the news on the side interactive so i can click on
        # it as a link." A feed's link reaches an href, so only http(s) ever does.
        import re
        import shutil
        import subprocess
        page = (ROOT / "mission-control-api" / "public" / "warren-book.html").read_text()
        self.assertIn("const to = dest(i);", page)                                               # the sidebar item is a link
        if not shutil.which("node"):
            self.skipTest("node is not installed")
        web = re.search(r"const webLink = .*", page).group(0)
        out = subprocess.run(["node", "-e", web + "; console.log(JSON.stringify(['https://a.com/x', 'http://b.com', 'javascript:alert(1)', ' JavaScript:x', 'data:text/html,x', null].map(webLink)))"],
                             capture_output=True, text=True, timeout=30).stdout
        self.assertEqual(out.strip(), '["https://a.com/x","http://b.com",null,null,null,null]')

    def test_warrens_page_is_the_panel_tab_and_opens_a_linked_check(self):
        page = (ROOT / "mission-control-api" / "public" / "warren.html").read_text()
        self.assertIn('<span class="booktab on">Panel</span>', page)
        self.assertIn("${t('holdings', 'Holdings')}", page)
        self.assertIn("location.hash.startsWith('#check=')", page)
        # Bug 2026-12-01 (preview): opened from the link before /api/warren answered,
        # open() redrew the page and put "Could not reach Warren" over the check.
        self.assertIn("if (D) draw();", page)
        self.assertIn("/warren-book?tab=holdings", page)                                         # the book card opens Holdings


if __name__ == "__main__":
    unittest.main()
