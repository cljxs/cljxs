#!/usr/bin/env python3
"""The paper book's pages - Analysis, Valuations, Dividends, Returns and
Updates - worked out by code from what the book already keeps.

The owner asked for these on 2026-12-01 after seeing Simply Wall St's
portfolio pages ("build them and lets install them"). Every figure comes
from the book's ledger, Warren's saved checks (SEC filings), and the Yahoo
charts and Nasdaq analyst targets the book fetches once a day
(warren-book.py `prefetch`). Nothing here fetches or asks a model: a page
opens from local files only.

    warren-pages.py analysis|valuations|dividends|returns|updates   JSON for one tab
    warren-pages.py read ID [ID ...] | readall | dismiss ID          the Updates tab's read and dismissed marks
"""
import importlib.util
import json
import math
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent


def _load(name, file):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = _load("warren_book_for_pages", "warren-book.py")
W = B.W
UPDATES = B.BOOK_DIR / "updates.json"
RATING = {"Green": 6, "Yellow": 3, "Red": 0}
STEPS = (("business", "Business"), ("growth", "Growth"), ("cash", "Cash"), ("debt", "Debt"), ("price", "Price"),
         ("risk", "Risk"))
TRADING_DAYS = 252
RISK_SPAN = 252
CORR_SPAN = 120
NEWS_DAYS = 14


# ------------------------------------------------------------------ shared

def now_utc():
    return datetime.now(timezone.utc)


def r2(x):
    return None if x is None else round(x, 2)


def median(xs):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    m = len(xs) // 2
    return xs[m] if len(xs) % 2 else (xs[m - 1] + xs[m]) / 2


def check_of(sym):
    return W.latest(sym) or {}


def nums(sym):
    return check_of(sym).get("numbers") or {}


def holdings_of(book):
    """[{symbol, shares, price, value, cost, weight, sector, name}] - weight of the whole book."""
    total = B.value(book)
    out = []
    for p in book["positions"]:
        price = B.mark_of(book, p["symbol"]) or 0
        c = check_of(p["symbol"])
        out.append({"symbol": p["symbol"], "shares": p["shares"], "price": price, "value": round(p["shares"] * price, 2),
                    "cost": p["cost"], "weight": B.pct(p["shares"] * price, total), "opened": p.get("opened_utc"),
                    "sector": c.get("sector") or (c.get("numbers") or {}).get("nasdaq_sector") or "Unknown",
                    "name": c.get("company") or (c.get("numbers") or {}).get("name") or p["symbol"],
                    "decision": c.get("decision")})
    return sorted(out, key=lambda h: -h["value"])


def start_value(book):
    """What the book was worth the day it began: its first recorded value,
    or what was paid for the copied holdings plus the cash."""
    hist = book.get("history") or []
    return hist[0]["value"] if hist else book["start_cash"] + sum(p["cost"] for p in book.get("start_positions") or [])


def header(book, now):
    """The numbers at the top of every tab."""
    v = B.value(book)
    hist = book.get("history") or []
    today = W.et_time.day(W.et_time.to_eastern(now))
    before = [h for h in hist if W.et_time.day(W.et_time.to_eastern(B.parse(h["utc"]))) < today]
    prev = before[-1]["value"] if before else None
    start = start_value(book)
    base = B.baseline(book)
    spy = B.cached(B.BENCH)
    sd = book["started_utc"][:10]
    s0 = next((c for d, c in spy if d >= sd), None)
    return {"value": v, "cash": book["cash"], "stocks": len(book["positions"]), "started": sd,
            "today": r2(v - prev) if prev else None, "today_pct": B.pct(v - prev, prev) if prev else None,
            "since": B.pct(v - start, start), "baseline_since": B.pct(base - start, start),
            "spy_since": B.pct(spy[-1][1] - s0, s0) if spy and s0 else None}


def returns_of(closes):
    return [(closes[i][0], closes[i][1] / closes[i - 1][1] - 1) for i in range(1, len(closes)) if closes[i - 1][1]]


def series(shares, span=None):
    """A basket's daily value from cached closes: {symbol: shares} -> [(date, value)]
    on the days every stock has a close."""
    by = {s: dict(B.cached(s)) for s in shares}
    by = {s: d for s, d in by.items() if d}
    if not by:
        return []
    days = sorted(set.intersection(*(set(d) for d in by.values())))
    out = [(d, sum(shares[s] * by[s][d] for s in by)) for d in days]
    return out[-span:] if span else out


def vol(rets):
    if len(rets) < 20:
        return None
    xs = [r for _, r in rets]
    m = sum(xs) / len(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (len(xs) - 1)) * math.sqrt(TRADING_DAYS)


def drawdown(closes):
    peak, worst = None, 0.0
    for _, c in closes:
        peak = c if peak is None or c > peak else peak
        worst = min(worst, c / peak - 1)
    return worst if closes else None


def beta(rets, mkt):
    m = dict(mkt)
    pairs = [(r, m[d]) for d, r in rets if d in m]
    if len(pairs) < 20:
        return None
    ma = sum(b for _, b in pairs) / len(pairs)
    ra = sum(a for a, _ in pairs) / len(pairs)
    var = sum((b - ma) ** 2 for _, b in pairs)
    return sum((a - ra) * (b - ma) for a, b in pairs) / var if var else None


def risk_score(v, dd, b):
    """0-100: the average of swings against 60%, the worst fall against 50%
    and beta against 2, each capped at 1 - higher is riskier."""
    parts = [x for x in (v and min(v / 0.6, 1), dd is not None and min(abs(dd) / 0.5, 1), b is not None and min(max(b, 0) / 2, 1))
             if x is not None and x is not False]
    return round(100 * sum(parts) / len(parts)) if parts else None


# ------------------------------------------------------------------ analysis

def rated_rows(c, rating):
    """Warren's checklist rows with this rating, in his step order."""
    return [r for st in (c.get("steps") or {}).values() if isinstance(st, dict) for r in st.get("rows") or [] if r.get("rating") == rating]


def day_change(sym):
    """(% move, $ a share) between the last two daily closes, or (None, None)."""
    cl = B.cached(sym)
    if len(cl) < 2 or not cl[-2][1]:
        return None, None
    return B.pct(cl[-1][1] - cl[-2][1], cl[-2][1]), cl[-1][1] - cl[-2][1]


def daily(book):
    """{date: the day's last snapshot} - the book's value over time, as it was recorded."""
    by_day = {}
    for x in book.get("history") or []:
        by_day[x["utc"][:10]] = x
    return by_day


def perf_lines(book):
    """The book, the copy left alone and the S&P 500, % since the start, by day."""
    sd = book["started_utc"][:10]
    spy = dict(B.cached(B.BENCH))
    s0 = next((c for d, c in sorted(spy.items()) if d >= sd), None)
    start = start_value(book)
    return [{"date": d, "book": B.pct(x["value"] - start, start), "baseline": B.pct(x["baseline"] - start, start),
             "spy": B.pct(spy[d] - s0, s0) if s0 and d in spy else None} for d, x in sorted(daily(book).items())]


def _peers_median(c, key):
    return median([p.get(key) for p in c.get("peers") or [] if p.get("symbol") != c.get("symbol")])


def _row_rating(c, step, check_name):
    rows = (((c.get("steps") or {}).get(step) or {}).get("rows") or [])
    r = next((x for x in rows if x.get("check", "").startswith(check_name)), None)
    return r.get("rating") if r else None


def _cagr(years):
    v = [x for _, x in years or [] if x]
    if len(v) >= 2 and v[0] > 0 and v[-1] > 0:
        return ((v[-1] / v[0]) ** (1 / (len(v) - 1)) - 1) * 100
    return None


def _last_change(years):
    v = [x for _, x in years or [] if x]
    return (v[-1] / v[-2] - 1) * 100 if len(v) >= 2 and v[-2] else None


def metric(h, key):
    """(value, good) for one stock and one measure, or (None, None)."""
    s, c = h["symbol"], check_of(h["symbol"])
    n = c.get("numbers") or {}
    price = h["price"] or n.get("price")
    fv = B.fair_values(s)
    peer = lambda k, v: (v <= _peers_median(c, k)) if v is not None and _peers_median(c, k) is not None else None
    if key == "cash_gap":
        v = (price / fv["cash"] - 1) * 100 if fv["cash"] and price else None
        return v, v is not None and v <= 0
    if key == "target_gap":
        v = (price / fv["target"] - 1) * 100 if fv["target"] and price else None
        return v, v is not None and v <= 0
    if key in ("pe_forward", "ps", "ev_ebitda"):
        v = n.get(key)
        v = v if v is not None and v > 0 else None
        return v, peer(key, v)
    if key == "fcf_yield":
        v = n.get("fcf_yield")
        return v, v is not None and v >= 5
    if key == "sales_growth":
        v = _cagr(n.get("revenue_years"))
        return v, v is not None and v >= 5
    if key == "eps_growth":
        v = n.get("eps_growth")
        return v, v is not None and v >= 5
    if key == "eps_next":
        last = [x for _, x in n.get("eps_years") or [] if x]
        v = (n["eps_ntm"] / last[-1] - 1) * 100 if n.get("eps_ntm") and last and last[-1] > 0 else None
        return v, v is not None and v >= 5
    if key == "margin":
        v = n.get("margin_ttm")
        return v, (v >= _peers_median(c, "margin_ttm")) if v is not None and _peers_median(c, "margin_ttm") is not None else (v is not None and v > 0)
    if key == "margin_trend":
        m = [x for _, x in n.get("margin_years") or [] if x is not None]
        v = m[-1] - m[0] if len(m) >= 2 else None
        return v, v is not None and v >= 0
    if key == "fcf_margin":
        v = n["fcf_ttm"] / n["revenue_ttm"] * 100 if n.get("fcf_ttm") is not None and n.get("revenue_ttm") else None
        return v, v is not None and v > 0
    if key == "leverage":
        v = n.get("leverage")
        rating = _row_rating(c, "debt", "Leverage")
        return v, rating == "Green" if rating else None
    if key == "interest_cover":
        v = n.get("interest_cover")
        return v, v is not None and v > 8
    if key == "debt_change":
        v = (n["debt"] / n["debt_year_ago"] - 1) * 100 if n.get("debt") and n.get("debt_year_ago") else None
        return v, v is not None and v <= 5
    if key == "yield":
        v = n.get("yield") if n.get("yield") else None
        return v, v is not None and 2 <= v <= 5
    if key == "div_growth":
        v = _cagr(n.get("dps_years"))
        return v, v is not None and v >= 0
    if key == "paid_from_fcf":
        v = 100 / n["coverage"] if n.get("coverage") else None
        return v, v is not None and n["coverage"] >= 1.5
    if key == "dilution":
        v = _last_change(n.get("shares_years"))
        return v, v is not None and v <= 0
    raise KeyError(key)


# (title, [(tab, key, name, about, unit, better, line, line label)])
CHARTS = [
    ("Valuation", [
        ("Cash-flow value", "cash_gap", "Price against Warren's cash-flow value",
         "How far above or below Warren's 10-year free-cash-flow value each stock trades. Below 0% is cheaper than its cash says.", "%", "low", 0, "About right"),
        ("Analysts' target", "target_gap", "Price against the analysts' average target",
         "Below 0% means the price sits under what analysts expect in a year (Nasdaq).", "%", "low", 0, "At the target"),
        ("P/E", "pe_forward", "Price to next year's earnings",
         "What you pay for each $1 of the next 12 months' expected profit. Green: cheaper than its own rivals.", "x", "low", None, None),
        ("P/S", "ps", "Price to sales", "What you pay for each $1 of a year's sales - the fair test for companies not yet profitable. Green: cheaper than its rivals.", "x", "low", None, None),
        ("EV/EBITDA", "ev_ebitda", "Whole-company value to cash earnings", "Company value including debt, for each $1 of yearly earnings before interest, tax and wear. Green: cheaper than its rivals.", "x", "low", None, None),
        ("FCF yield", "fcf_yield", "Free-cash-flow yield", "A year's free cash flow as a share of the company's value. Warren's line is 5%.", "%", "high", 5, "Warren's line")]),
    ("Future growth", [
        ("Sales", "sales_growth", "Sales growth a year", "From the SEC filings, over the years they give. Warren's line is 5% a year.", "%", "high", 5, "Warren's line"),
        ("EPS", "eps_growth", "Earnings-per-share growth", "Profit per share over the past years - growth new shares can't water down.", "%", "high", 5, "Warren's line"),
        ("EPS next 12 months", "eps_next", "Expected earnings per share", "Nasdaq's forecast for the next 12 months against the last full year.", "%", "high", 5, "Warren's line")]),
    ("Past performance", [
        ("Profit margin", "margin", "Operating profit margin", "Profit from the business itself, per $1 of sales. Green: at or above its rivals.", "%", "high", None, None),
        ("Margin trend", "margin_trend", "Change in margin over the years shown", "Percentage points, first year to last. Above 0 means the business is getting more profitable.", "pts", "high", 0, "No change"),
        ("Free-cash margin", "fcf_margin", "Free cash flow per $1 of sales", "Cash left after running and building the business.", "%", "high", 0, "Break-even")]),
    ("Financial health", [
        ("Leverage", "leverage", "Net debt against a year's cash earnings", "Years of earnings it would take to repay its debt. Green: Warren's check passes it for its industry.", "x", "low", None, None),
        ("Interest cover", "interest_cover", "Interest cover", "How many times a year's operating profit pays its interest. Warren's line is 8x.", "x", "high", 8, "Warren's line"),
        ("Debt change", "debt_change", "Total debt against a year ago", "Warren's line: debt up no more than 5% in a year.", "%", "low", 5, "Warren's line")]),
    ("Dividends", [
        ("Yield", "yield", "Dividend yield", "A year's dividends as a share of today's price. Green: Warren's 2-5% range.", "%", "high", 2, "Warren's floor"),
        ("Growth", "div_growth", "Dividend growth a year", "Over the years the filings give. Below 0 means it was cut.", "%", "high", 0, "No change"),
        ("Paid from free cash", "paid_from_fcf", "Share of free cash flow paid out", "Warren's safety test: covered 1.5 times or more (under 67%).", "%", "low", 66.7, "Warren's line")]),
    ("Share dilution", [
        ("Last year", "dilution", "Change in share count, last year", "From the SEC filings. Above 0% means each share owns a little less of the company.", "%", "low", 0, "Unchanged")]),
]


def chart_specs(hs):
    out = []
    for title, tabs in CHARTS:
        ts = []
        for label, key, name, about, unit, better, line, line_label in tabs:
            pts, missing = [], []
            for h in hs:
                v, good = metric(h, key)
                if v is None:
                    missing.append(h["symbol"])
                else:
                    pts.append({"symbol": h["symbol"], "value": round(v, 2), "weight": h["weight"], "good": bool(good) if good is not None else None})
            wsum = sum(p["weight"] for p in pts)
            book = round(sum(p["value"] * p["weight"] for p in pts) / wsum, 2) if wsum else None
            ts.append({"label": label, "name": name, "about": about, "unit": unit, "better": better, "line": line,
                       "line_label": line_label, "book": book, "points": pts,
                       "note": (f"No figure for {', '.join(missing)}." if missing else "")})
        out.append({"title": title, "tabs": ts})
    return out


def scorecard(hs):
    stock_w = sum(h["weight"] for h in hs) or 1
    axes = []
    for key, label in STEPS:
        rows = []
        for h in hs:
            r = (((check_of(h["symbol"]).get("steps") or {}).get(key) or {}).get("rating"))
            if r in RATING:
                rows.append({"symbol": h["symbol"], "name": h["name"], "score": RATING[r], "rating": r, "weight": h["weight"]})
        w = sum(r["weight"] for r in rows)
        score = round(sum(r["score"] * r["weight"] for r in rows) / w, 1) if w else None
        rows.sort(key=lambda r: (-r["score"], -r["weight"]))
        axes.append({"key": key, "label": label, "score": score, "lift": [r for r in rows if r["score"] >= 3][:5],
                     "back": sorted([r for r in rows if r["score"] < 6], key=lambda r: (r["score"], -r["weight"]))[:5],
                     "covered": round(100 * w / stock_w)})
    return axes


def risk_block(book, hs):
    mkt = B.cached(B.BENCH)[-RISK_SPAN:]
    mret = returns_of(mkt)
    shares = {h["symbol"]: h["shares"] for h in hs}
    start = {p["symbol"]: p["shares"] for p in book.get("start_positions") or [] if p["shares"]}

    def basket(sh):
        s = series(sh, RISK_SPAN)
        rets = returns_of(s)
        v, dd, b = vol(rets), drawdown(s), beta(rets, mret)
        worst = min(rets, key=lambda x: x[1]) if rets else None
        return {"vol": r2(v and v * 100), "drawdown": r2(dd and dd * 100), "beta": r2(b), "score": risk_score(v, dd, b),
                "worst_day": worst and {"date": worst[0], "pct": round(worst[1] * 100, 2)}, "days": len(s)}

    per = []
    for h in hs:
        c = B.cached(h["symbol"])[-RISK_SPAN:]
        rets = returns_of(c)
        v, dd, b = vol(rets), drawdown(c), beta(rets, mret)
        per.append({"symbol": h["symbol"], "vol": r2(v and v * 100), "drawdown": r2(dd and dd * 100), "beta": r2(b)})
    mv, mdd = vol(mret), drawdown(mkt)
    top3 = round(sum(sorted((h["weight"] for h in hs), reverse=True)[:3]), 1)
    return {"book": basket(shares) if shares else None, "yours": basket(start) if start else None,
            "market": {"vol": r2(mv and mv * 100), "drawdown": r2(mdd and mdd * 100), "beta": 1.0, "score": risk_score(mv, mdd, 1.0)},
            "top3": top3, "top3_names": [h["symbol"] for h in hs[:3]], "per_stock": per,
            "how": "Score 0-100: the average of yearly swings against 60%, the worst fall from a high against 50%, and beta against 2 - each capped. From a year of Yahoo daily closes, today's shares held throughout."}


def correlation_block(hs):
    syms = [h["symbol"] for h in hs]
    closes = {s: B.cached(s)[-(CORR_SPAN + 1):] for s in syms}
    pairs, matrix = [], {}
    for i, a in enumerate(syms):
        for b in syms[:i]:
            c = B.correlation(closes[a], closes[b]) if closes[a] and closes[b] else None
            if c is not None:
                pairs.append({"a": b, "b": a, "c": c})
                matrix[f"{a}|{b}"] = c
    pairs.sort(key=lambda p: -p["c"])
    return {"symbols": syms, "matrix": matrix, "together": pairs[:5], "apart": pairs[::-1][:5]}


def analysis(book, now):
    hs = holdings_of(book)
    v = B.value(book)
    by = {}
    for h in hs:
        s = by.setdefault(h["sector"], {"name": h["sector"], "value": 0.0, "who": []})
        s["value"] += h["value"]
        s["who"].append(h["symbol"])
    sectors = sorted(by.values(), key=lambda s: -s["value"]) + [{"name": "Cash", "value": book["cash"], "who": ["paper cash"]}]
    for s in sectors:
        s["pct"] = B.pct(s["value"], v)
        s["value"] = round(s["value"], 2)
    stocks = [{"name": h["symbol"], "who": [h["name"]], "value": h["value"], "pct": h["weight"]} for h in hs] + \
             [{"name": "Cash", "who": ["paper cash"], "value": book["cash"], "pct": B.pct(book["cash"], v)}]
    return {"header": header(book, now), "scorecard": scorecard(hs), "charts": chart_specs(hs),
            "diversification": {"sector": sectors, "stock": stocks, "max_pct": B.MAX_PCT},
            "correlation": correlation_block(hs), "risk": risk_block(book, hs)}


# ------------------------------------------------------------------ valuations

def latest_news(sym):
    alerts = ((W.read_json(W.ALERTS, {}) or {}).get("alerts") or []) + ((W.read_json(B.BOOK_ALERTS, {}) or {}).get("alerts") or [])
    mine = sorted((a for a in alerts if a.get("symbol") == sym), key=lambda a: a.get("found_utc") or "", reverse=True)
    big = [a for a in mine if (a.get("importance") or 0) >= B.IMPORTANT]
    a = (big or mine or [None])[0]
    return a and {"title": a.get("title"), "importance": a.get("importance"), "label": W.IMPORTANCE.get(a.get("importance"), ""),
                  "found": a.get("found_utc"), "publisher": a.get("publisher"), "link": a.get("link")}


def valuations(book, now):
    hs = holdings_of(book)
    rows = []
    for h in hs:
        c = check_of(h["symbol"])
        when = c.get("when_utc")
        age = (now - B.parse(when)).days if when else None
        fv = B.fair_values(h["symbol"])
        closes = B.cached(h["symbol"])[-63:]
        rows.append({"symbol": h["symbol"], "name": h["name"], "price": h["price"], "shares": h["shares"], "value": h["value"],
                     "cost": h["cost"], "gain_pct": B.pct(h["value"] - h["cost"], h["cost"]), "fair": fv,
                     "target": B.target_of(h["symbol"]), "decision": c.get("decision"), "why": c.get("decision_why") or "",
                     "buy_line": B.lines_of(c)["buy"], "checked": (when or "")[:10], "age_days": age,
                     "stale": age is None or age > B.CHECK_FRESH_DAYS, "spark": closes, "news": latest_news(h["symbol"])})
    # the stocks' value a year back, today's shares held throughout; Warren's value as recorded each run
    shares = {h["symbol"]: h["shares"] for h in hs}
    value_line = series(shares)
    fair = {}
    for x in book.get("history") or []:
        if x.get("fair") is not None:
            fair[x["utc"][:10]] = x["fair"]
    return {"header": header(book, now), "rows": rows, "history": [{"date": d, "stocks": round(v, 2), "fair": fair.get(d)} for d, v in value_line],
            "fair_since": min(fair) if fair else None,
            "how": {"cash": "Ten years of free cash flow from the SEC filings, growing at the company's own sales growth (0-20%) and fading to 3%, discounted at 9% a year. None without positive free cash flow, and none for banks, lenders, brokers and insurers (SEC industry codes 6000-6499: their cash flow includes customers' money). Left out too when it comes to over 3 times the price or above the highest analyst target.",
                    "target": "The average 12-month price target of the analysts who gave one in the last 3 months, from TipRanks through Nasdaq, fetched once a day.",
                    "blend": "The average of whichever of the two a stock has."},
            "stale_days": B.CHECK_FRESH_DAYS}


# ------------------------------------------------------------------ dividends

def _month(d):
    return d[:7]


def _gap_days(divs):
    ds = [datetime.strptime(d, "%Y-%m-%d") for d, _ in divs]
    gaps = [(b - a).days for a, b in zip(ds, ds[1:])]
    return median(gaps) if gaps else None


def dividends(book, now):
    hs = holdings_of(book)
    today = now.strftime("%Y-%m-%d")
    year_ago = (now - timedelta(days=365)).strftime("%Y-%m-%d")
    payers, others, events = [], [], []
    for h in hs:
        divs = B.cached(h["symbol"], "divs")
        recent = [x for x in divs if x[0] > year_ago]
        if not recent:
            others.append({"symbol": h["symbol"], "name": h["name"]})
            continue
        gap = _gap_days(divs) or 91
        last_d, last_a = divs[-1]
        per_year = round(365 / gap)
        nxt = []
        d = datetime.strptime(last_d, "%Y-%m-%d")
        while len(nxt) < 2 * per_year:
            d += timedelta(days=gap)
            if d.strftime("%Y-%m-%d") > today:
                nxt.append((d.strftime("%Y-%m-%d"), last_a))
        n = nums(h["symbol"])
        c = check_of(h["symbol"])
        dps = [v for _, v in n.get("dps_years") or [] if v]
        checks = [("Free cash flow covers it 1.5 times or more", (n.get("coverage") or 0) >= 1.5),
                  ("Pays out under 60% of its profit", n.get("payout") is not None and n["payout"] < 60),
                  ("Never cut in the years the filings show", len(dps) >= 2 and all(b >= a - 1e-9 for a, b in zip(dps, dps[1:]))),
                  ("Raised over those years", len(dps) >= 2 and dps[-1] > dps[0]),
                  ("Yields 2-5%, Warren's range", n.get("yield") is not None and 2 <= n["yield"] <= 5),
                  ("Warren's debt step is Green", (((c.get("steps") or {}).get("debt") or {}).get("rating")) == "Green")]
        payers.append({"symbol": h["symbol"], "name": h["name"], "shares": h["shares"], "price": h["price"], "cost": h["cost"],
                       "value": h["value"], "per_year": per_year, "last": {"date": last_d, "amount": last_a},
                       "past": [{"date": d, "amount": a, "cash": round(a * h["shares"], 4)} for d, a in recent],
                       "next": [{"date": d, "amount": a, "cash": round(a * h["shares"], 4)} for d, a in nxt],
                       "next12": round(sum(a for d, a in nxt[:per_year]) * h["shares"], 2),
                       "last12": round(sum(a for _, a in recent) * h["shares"], 2),
                       "growth": r2(_cagr(n.get("dps_years"))), "yield": n.get("yield"),
                       "checks": [{"text": t, "ok": bool(ok)} for t, ok in checks], "score": sum(bool(ok) for _, ok in checks)})
        for d, a in recent:
            events.append({"date": d, "symbol": h["symbol"], "kind": "ex", "est": False, "cash": round(a * h["shares"], 2)})
        for d, a in nxt:
            events.append({"date": d, "symbol": h["symbol"], "kind": "ex", "est": True, "cash": round(a * h["shares"], 2)})
    for e in book.get("dividends") or []:
        events.append({"date": e["utc"][:10], "symbol": e["symbol"], "kind": "paid", "est": False, "cash": e["amount"]})
    next12 = round(sum(p["next12"] for p in payers), 2)
    last12 = round(sum(p["last12"] for p in payers), 2)
    stocks = sum(h["value"] for h in hs)
    cost = sum(h["cost"] for h in hs)
    return {"header": header(book, now), "payers": sorted(payers, key=lambda p: -p["next12"]), "others": others,
            "next12": next12, "last12": last12, "monthly": round(next12 / 12, 2),
            "yield": B.pct(next12, stocks), "yield_on_cost": B.pct(next12, cost),
            "received": round(sum(e["amount"] for e in book.get("dividends") or []), 2),
            "events": sorted(events, key=lambda e: e["date"]), "today": today,
            "note": "Ex-dividend dates and amounts are Yahoo's. Future dates are estimated from each company's usual timing and its last payment; Yahoo gives no pay dates, so the book is paid on the ex-dividend date."}


# ------------------------------------------------------------------ returns

def returns(book, now):
    hs = {h["symbol"]: h for h in holdings_of(book)}
    rows = {}

    def row(sym):
        return rows.setdefault(sym, {"symbol": sym, "name": (hs.get(sym) or {}).get("name") or check_of(sym).get("company") or sym,
                                     "invested": 0.0, "realized": 0.0, "dividends": 0.0, "tx": []})
    sd = book["started_utc"]
    for p in book.get("start_positions") or []:
        r = row(p["symbol"])
        r["invested"] += p["cost"]
        r["tx"].append({"kind": "Start", "utc": sd, "shares": p["shares"], "price": round(p["cost"] / p["shares"], 4) if p["shares"] else None,
                        "cash": None, "why": "Copied from your holdings"})
    for t in book.get("trades") or []:
        r = row(t["symbol"])
        if t["side"] == "buy":
            r["invested"] += t["notional"]
        else:
            r["realized"] += t.get("gain") or 0
        r["tx"].append({"kind": "Buy" if t["side"] == "buy" else "Sell", "utc": t["utc"], "shares": t["shares"], "price": t["price"],
                        "cash": -t["notional"] if t["side"] == "buy" else t["notional"], "why": t.get("why"), "decision": t.get("decision")})
    for e in book.get("dividends") or []:
        r = row(e["symbol"])
        r["dividends"] += e["amount"]
        r["tx"].append({"kind": "Dividend", "utc": e["utc"], "shares": e["shares"], "price": e["per_share"], "cash": e["amount"],
                        "why": f"ex-dividend {e['ex_date']}"})
    out = []
    for sym, r in rows.items():
        h = hs.get(sym)
        value, cost = (h["value"], h["cost"]) if h else (0.0, 0.0)
        unreal = value - cost
        total = unreal + r["realized"] + r["dividends"]
        r["tx"].sort(key=lambda t: t["utc"])
        out.append({"symbol": sym, "name": r["name"], "held": bool(h), "shares": h["shares"] if h else 0, "price": h["price"] if h else (B.mark_of(book, sym)),
                    "value": round(value, 2), "cost": round(cost, 2), "unrealized": round(unreal, 2), "realized": round(r["realized"], 2),
                    "dividends": round(r["dividends"], 2), "total": round(total, 2), "invested": round(r["invested"], 2),
                    "pct": B.pct(total, r["invested"]), "since": r["tx"][0]["utc"][:10] if r["tx"] else None, "tx": r["tx"]})
    out.sort(key=lambda r: (-r["held"], -r["value"], r["symbol"]))
    tot = {k: round(sum(r[k] for r in out), 2) for k in ("value", "cost", "unrealized", "realized", "dividends", "total", "invested")}
    tot["pct"] = B.pct(tot["total"], tot["invested"])
    start = start_value(book)
    return {"header": header(book, now), "rows": out, "total": tot, "lines": perf_lines(book),
            "vs_baseline": round(B.value(book) - B.baseline(book), 2), "start": round(start, 2),
            "start_cash": book["start_cash"]}


# ------------------------------------------------------------------ updates

CATEGORIES = ("Live news", "Panel meetings", "Panel trades", "Follow-ups", "Re-checks", "Dividends", "Risks", "New ideas")


def marks():
    return W.read_json(UPDATES, {}) or {}


def updates(book, now):
    items = []
    decisions = (W.read_json(B.DECISIONS, {}) or {}).get("decisions") or []
    by_alert = {a.get("id"): d for d in decisions for a in d.get("alerts") or []}
    cutoff = (now - timedelta(days=NEWS_DAYS)).isoformat()

    def panel(d):
        f = d.get("final") or d.get("round2") or {}
        votes = [v.get("vote") for v in f.values()]
        tally = ", ".join(f"{votes.count(v)} {v}" for v in ("buy", "hold", "sell") if votes.count(v))
        text = (f"{d.get('outcome', 'hold').capitalize()} - {tally}." if tally else d.get("note") or "")
        if d.get("trade"):
            t = d["trade"]
            text = f"{t['side'].capitalize()} {t['shares']:.4f} shares at ${t['price']:,.2f} (${t['notional']:,.2f}). " + text
        fu = d.get("follow_up")
        if fu:
            text += f" Looks again {fu['due']}."
        return text

    watched = set(B.watched(book))
    alerts = ((W.read_json(W.ALERTS, {}) or {}).get("alerts") or []) + ((W.read_json(B.BOOK_ALERTS, {}) or {}).get("alerts") or [])
    seen_ids = set()
    for a in alerts:
        if a.get("symbol") not in watched or (a.get("importance") or 0) < B.IMPORTANT or (a.get("found_utc") or "") < cutoff:
            continue
        key = f"news:{a['symbol']}:{a['id']}"
        if key in seen_ids:
            continue
        seen_ids.add(key)
        d = by_alert.get(a.get("id"))
        items.append({"id": key, "cat": "Live news", "symbol": a["symbol"], "utc": a.get("found_utc"), "title": a.get("title"),
                      "body": a.get("why") or "", "importance": a.get("importance"), "signal": a.get("signal"),
                      "act_tag": "Panel" if d else "Not met", "act": panel(d) if d else "No meeting yet - the panel meets on the next run.",
                      "link": a.get("link"), "source": a.get("publisher") or "News", "decision": d and d.get("id")})
    for d in decisions:
        if d.get("alerts") or (d.get("utc") or "") < cutoff:
            continue
        cat = "Panel trades" if d.get("trade") else "Panel meetings"
        kind = {"follow-up": "Follow-up meeting", "idea": "New idea", "news": "News"}.get(d.get("kind"), d.get("kind"))
        items.append({"id": f"meet:{d['id']}", "cat": cat, "symbol": d["symbol"], "utc": d["utc"],
                      "title": f"{kind}: the panel voted {d.get('outcome', 'hold')}", "body": (d.get("event") or "")[:400],
                      "act_tag": "Panel", "act": panel(d), "source": "Paper book panel", "decision": d["id"]})
    for t in book.get("trades") or []:
        if (t.get("utc") or "") < cutoff or any(i.get("decision") == t.get("decision") and i["cat"] == "Panel trades" for i in items):
            continue
        items.append({"id": f"trade:{t['utc']}:{t['symbol']}", "cat": "Panel trades", "symbol": t["symbol"], "utc": t["utc"],
                      "title": f"{'Bought' if t['side'] == 'buy' else 'Sold'} ${t['notional']:,.2f} of {t['symbol']}",
                      "body": t.get("why") or "", "act_tag": "Paper", "act": f"{t['shares']:.4f} shares at ${t['price']:,.2f}.",
                      "source": "Paper trade - no real money", "decision": t.get("decision")})
    for sym, f in (book.get("followups") or {}).items():
        due = f.get("due")
        if not due or due > (now + timedelta(days=3)).strftime("%Y-%m-%d"):
            continue
        waits = "; ".join(f"{B.ROLES[r][0]} - {w}" for r, w in (f.get("waiting") or {}).items())
        items.append({"id": f"follow:{sym}:{due}", "cat": "Follow-ups", "symbol": sym, "utc": f.get("set_utc"),
                      "title": f"The panel looks at {sym} again on {due}", "body": f.get("why") or "",
                      "act_tag": "Waiting for", "act": waits or "None of the members said.", "source": "Panel follow-up"})
    for sym in watched:
        c = check_of(sym)
        when = c.get("when_utc") or ""
        if when < cutoff:
            continue
        reds = rated_rows(c, "Red")
        if c.get("recheck"):
            items.append({"id": f"check:{sym}:{when}", "cat": "Re-checks", "symbol": sym, "utc": when,
                          "title": f"New report: Warren re-ran the checklist - {c.get('decision')}", "body": c.get("decision_why") or "",
                          "act_tag": "Red flags", "act": f"{len(reds)} Red" + (": " + "; ".join(f"{r['check']} {r['answer']}" for r in reds[:3]) if reds else ""),
                          "source": "SEC filing"})
        for r in reds[:3]:
            items.append({"id": f"risk:{sym}:{when}:{r['check']}", "cat": "Risks", "symbol": sym, "utc": when,
                          "title": f"{r['check']}: {r['answer']}", "body": r.get("why") or "", "act_tag": "Warren",
                          "act": f"Red in his {c.get('decision')} check.", "source": "Warren's check"})
    for e in book.get("dividends") or []:
        if (e.get("utc") or "") >= cutoff:
            items.append({"id": f"div:{e['symbol']}:{e['ex_date']}", "cat": "Dividends", "symbol": e["symbol"], "utc": e["utc"],
                          "title": f"Paid ${e['amount']:,.2f} in dividends", "body": f"${e['per_share']} a share on {e['shares']:.4f} shares, ex-dividend {e['ex_date']}.",
                          "act_tag": "Paper cash", "act": f"+${e['amount']:,.2f}", "source": "Yahoo dividend record"})
    for run in (W.read_json(B.IDEAS_LOG, {}) or {}).get("runs") or []:
        if (run.get("utc") or "") < cutoff:
            continue
        for x in run.get("picked") or run.get("ideas") or []:
            sym = x.get("symbol") if isinstance(x, dict) else x
            items.append({"id": f"idea:{run.get('utc')}:{sym}", "cat": "New ideas", "symbol": sym, "utc": run.get("utc"),
                          "title": f"Found by the idea search: {sym}", "body": (x.get("why") if isinstance(x, dict) else "") or "",
                          "act_tag": "Watchlist", "act": "Added to the watchlist; Warren checks it before any buy.", "source": "Opus web search, checked by Warren"})
    for i in items:   # the Deck takes only ids its POST route's pattern allows - a check named "Profit margin" has a space
        i["id"] = re.sub(r"[^\w:.\-+|]", "-", i["id"])[:160]
    m = marks()
    gone, read = set(m.get("gone") or []), set(m.get("read") or [])
    items = [i for i in items if i["id"] not in gone]
    for i in items:
        i["unread"] = i["id"] not in read
        h = (book.get("marks") or {}).get(i["symbol"])
        i["price"] = h
        i["day"] = day_change(i["symbol"])[0]
        i["name"] = check_of(i["symbol"]).get("company") or i["symbol"]
    items.sort(key=lambda i: i.get("utc") or "", reverse=True)
    return {"header": header(book, now), "items": items, "categories": list(CATEGORIES)}


def mark(ids=(), dismiss=False, all_read=False, now=None):
    m = marks()
    if all_read:
        book = B.load_book()
        ids = [i["id"] for i in updates(book, now or now_utc())["items"]] if book else []
    key = "gone" if dismiss else "read"
    m[key] = sorted(set(m.get(key) or []) | set(ids))[-3000:]
    W.write_json(UPDATES, m)
    return m


# ------------------------------------------------------------------ holdings

ANNUAL_AFTER_DAYS = 90        # a yearly rate from a few weeks is a guess, not a return


def snowflake_of(c):
    """A stock's six checklist steps scored out of 6 (Green 6, Yellow 3, Red 0)."""
    return [{"key": k, "label": label, "score": RATING.get(((c.get("steps") or {}).get(k) or {}).get("rating"))} for k, label in STEPS]


def book_summary(axes):
    """One plain line from the scorecard: where the book is strongest and weakest."""
    scored = [a for a in axes if a["score"] is not None]
    if not scored:
        return "No stock has a Warren check yet."
    top = max(a["score"] for a in scored)
    low = min(a["score"] for a in scored)
    best = [a["label"] for a in scored if a["score"] == top]
    worst = [a["label"] for a in scored if a["score"] == low]
    if top == low:
        return f"Even across Warren's steps, {top} of 6 on each."
    return f"Strongest on {' and '.join(best)} ({top}/6); weakest on {' and '.join(worst)} ({low}/6)."


def growth_used(n):
    """The yearly growth Warren's cash-flow value starts from: sales growth, held to 0-20%."""
    g = B.growth_rate(n)
    return None if g is None else round(100 * min(max(g, 0.0), B.MAX_GROWTH), 1)


def holdings(book, now):
    hs = holdings_of(book)
    ret = returns(book, now)
    by_ret = {r["symbol"]: r for r in ret["rows"]}
    items = updates(book, now)["items"]
    div = dividends(book, now)
    by_div = {p["symbol"]: p for p in div["payers"]}
    rows, greens, reds = [], 0, 0
    for h in hs:
        sym = h["symbol"]
        c = check_of(sym)
        n = c.get("numbers") or {}
        parts = B.fair_values(sym)
        fair = parts["blend"]
        day_pct, day_per_share = day_change(sym)
        r = by_ret.get(sym) or {}
        good, bad = rated_rows(c, "Green"), rated_rows(c, "Red")
        greens, reds = greens + len(good), reds + len(bad)
        rows.append({"symbol": sym, "name": h["name"], "sector": h["sector"], "price": h["price"], "shares": h["shares"],
                     "value": h["value"], "cost": h["cost"], "weight": h["weight"],
                     "avg_cost": round(h["cost"] / h["shares"], 4) if h["shares"] else None,
                     "fair": fair, "fair_parts": parts, "growth_used": growth_used(n), "fcf_ttm": n.get("fcf_ttm"), "fair_gap": B.pct(fair - h["price"], h["price"]) if fair and h["price"] else None,
                     "day_pct": day_pct, "day": r2(day_per_share * h["shares"]) if day_per_share is not None else None,
                     "total": r.get("total"), "total_pct": r.get("pct"), "unrealized": r.get("unrealized"),
                     "realized": r.get("realized"), "dividends": r.get("dividends"), "since": r.get("since"), "tx": r.get("tx") or [],
                     "snowflake": snowflake_of(c), "decision": c.get("decision"), "decision_why": c.get("decision_why") or "",
                     "checked": (c.get("when_utc") or "")[:10],
                     "market_cap": n.get("market_cap"), "ps": n.get("ps"), "pe_forward": n.get("pe_forward"),
                     "eps_growth": n.get("eps_growth"), "yield": n.get("yield"), "target": B.target_of(sym),
                     "rewards": [{"check": x["check"], "answer": x.get("answer") or ""} for x in good],
                     "risks": [{"check": x["check"], "answer": x.get("answer") or ""} for x in bad],
                     "est_dividends": (by_div.get(sym) or {}).get("next12"),
                     "updates": [i for i in items if i["symbol"] == sym], "notes": W.notes_of(sym)})
    v, start = B.value(book), start_value(book)
    days = (now - B.parse(book["started_utc"])).days
    axes = scorecard(hs)
    t = ret["total"]
    chart = [{"date": d, "value": x["value"], "stocks": x.get("stocks"), "parts": x.get("parts")} for d, x in sorted(daily(book).items())]
    return {"header": header(book, now), "rows": rows, "chart": chart, "lines": perf_lines(book), "put_in": round(start, 2),
            "total_return": t["total"], "total_return_pct": t["pct"], "days": days,   # the Returns tab's total gain, one figure
            "annual": round(((v / start) ** (365 / days) - 1) * 100, 1) if days >= ANNUAL_AFTER_DAYS and start else None,
            "annual_after": ANNUAL_AFTER_DAYS, "snowflake": axes, "summary": book_summary(axes),
            "rewards": greens, "risks": reds,
            "cards": {"unrealized": t["unrealized"], "unrealized_pct": B.pct(t["unrealized"], t["cost"]),
                      "realized": t["realized"], "dividends": t["dividends"], "cash": book["cash"], "cash_pct": B.pct(book["cash"], v),
                      "est_dividends": div["next12"], "est_yield": div["yield"]}}


TABS = {"holdings": holdings, "analysis": analysis, "valuations": valuations, "dividends": dividends, "returns": returns, "updates": updates}


def tab(name, now=None):
    book = B.load_book()
    if book is None:
        return {"started": False}
    return dict(TABS[name](book, now or now_utc()), started=True)


def main(argv):
    if not argv:
        print(__doc__)
        return 2
    cmd = argv[0]
    if cmd in TABS:
        print(json.dumps(tab(cmd)))
    elif cmd == "read":
        mark(argv[1:])
        print(json.dumps({"ok": True}))
    elif cmd == "readall":
        mark(all_read=True)
        print(json.dumps({"ok": True}))
    elif cmd == "dismiss":
        mark(argv[1:], dismiss=True)
        print(json.dumps({"ok": True}))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
