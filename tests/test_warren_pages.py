"""The paper book's pages (scripts/warren-pages.py) and the data the book
keeps for them (warren-book.py: dividends, analyst targets, Warren's value).

The owner (2026-12-01): "build them and lets install them" - the Analysis,
Valuations, Dividends, Returns and Updates tabs mocked on the canvas. Every
figure is code's; these tests pin the arithmetic and the rules on real
captured Yahoo and Nasdaq pages."""
import importlib.util
import sys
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
        self.assertEqual(self.b.fair_values("ZZZZ"), {"cash": None, "target": None, "blend": None})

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


class TheDeckServesThem(unittest.TestCase):
    def test_routes_and_page(self):
        js = (ROOT / "mission-control-api" / "warren.js").read_text()
        self.assertIn("app.get('/api/warren/book/tab/:name'", js)
        self.assertIn("['analysis', 'valuations', 'dividends', 'returns', 'updates']", js)
        self.assertIn("app.get('/warren-book'", (ROOT / "mission-control-api" / "server.js").read_text())
        page = (ROOT / "mission-control-api" / "public" / "warren-book.html").read_text()
        for t in ("analysis", "valuations", "dividends", "returns", "updates"):
            self.assertIn(f"data-tab=\"{t}\"", page)
        self.assertIn("/warren#book", page)                                                     # Holdings is the book on Warren's page


if __name__ == "__main__":
    unittest.main()
