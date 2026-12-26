"""
Turn the saved filings into the small files the website reads. All the maths is in calc.py.

With 600 funds and 40 quarters there are about 9 million holdings, too many to keep in memory. So:

  Step 1  sort the filings into one pile per quarter
  Step 2  one QUARTER at a time: fix units, find splits, check prices between funds
  Step 3  one FUND at a time: work out what changed, and write that fund's files
  Step 4  one STOCK at a time: write who owns it

To keep downloads small, the site's files use lists instead of labels. site/js/common.js says what each place means.
"""
import json, shutil, tempfile
from collections import Counter
from datetime import date
from pathlib import Path
from statistics import median
import re

import calc
from download import CHECKED, FILINGS, FOUND, ROOT, YEARS, load, read_folder, save, unpack
from find_funds import matcher

SITE_DATA, SAMPLE = ROOT / "site" / "data", ROOT / "tests" / "real_filings"
KINDS = ("shares", "put", "call", "debt")
STATUSES = ("first", "new", "added", "trimmed", "sold", "held")
STATES = ("active", "small", "stopped", "waiting")
FIRST_STOCKS = 500        # how many stocks the search loads before it needs the full list
HISTORY_INSIDE = 60       # a stock with more owners than this keeps its history in a second file

KEEP_UPPER = {"GE", "ATI", "BCE", "UBS", "TIC", "API", "SK", "CVS", "CME", "ASML", "MSCI", "ETF", "ADR", "USA", "AI", "AG", "SA", "NV", "LP", "LLC", "PLC", "AT&T", "IBM", "II", "III"}
SHORT = {"MTRS", "MKTS", "FGHT", "CMNTYS", "HLTH", "SVCS", "RLTY", "PPTY", "LTD", "MFG", "HLDNGS", "HLDG", "HLDGS", "TECHN", "MATLS", "MGMT", "GRP", "INTL", "ENTMT", "RUBR", "FDS", "TR"}


def tidy(name):
    """'AMAZON COM INC' -> 'Amazon Com Inc'. Only the capitals change, never the words."""
    def word(w):
        bare = w.strip(".,").upper()
        if "&" in bare or bare in KEEP_UPPER or (bare not in SHORT and not re.search("[AEIOUY]", bare)):
            return w.upper()
        return w.capitalize()
    return " ".join(word(w) for w in name.split())


def rounded(n, places=4):
    return None if n is None else round(n, places)


def lines(path):
    if path.exists():
        with path.open() as f:
            for line in f:
                yield json.loads(line)


class Piles:
    """Sorts records into many files on disk, so they don't have to fit in memory."""
    def __init__(self, folder):
        self.folder, self.waiting, self.count = folder, {}, 0
        folder.mkdir(parents=True)

    def add(self, pile, record):
        self.waiting.setdefault(pile, []).append(json.dumps(record, separators=(",", ":")))
        self.count += 1
        if self.count % 20000 == 0:
            self.flush()

    def flush(self):
        for pile, records in self.waiting.items():
            with (self.folder / pile).open("a") as f:
                f.write("\n".join(records) + "\n")
        self.waiting = {}


def saved_filings():
    """Every saved filing, one SEC file at a time. Before the first download, the real filings used by the tests."""
    files = sorted(FILINGS.glob("*.json.gz"))
    if not files:
        yield from read_folder(SAMPLE, matcher(load(ROOT / "funds.json")))
    for path in files:
        yield from unpack(load(path)["filings"])


def is_sample():
    return not any(FILINGS.glob("*.json.gz"))


def tracked_funds():
    """The funds found in the SEC's adviser filings, or just the ones checked by hand if we haven't looked yet."""
    found = load(FOUND)
    return found["funds"] if found else load(ROOT / "funds.json")


def build():
    if SITE_DATA.exists():
        shutil.rmtree(SITE_DATA)
    with tempfile.TemporaryDirectory() as folder:
        Builder(tracked_funds(), Path(folder)).run()


class Builder:
    def __init__(self, funds, work):
        self.funds, self.work = {f["id"]: f for f in funds}, work
        self.known = load(ROOT / "tickers.json", {})
        self.manual = load(ROOT / "splits.json", {"confirmed": [], "rejected": []})
        self.profiles, self.reviewed = load(ROOT / "profiles.json", {}), load(ROOT / "notes.json", [])
        self.names, self.classes, self.owners, self.warnings, self.splits, self.gaps = {}, {}, {}, [], {}, []
        self.compared = self.gap_count = self.filing_count = self.exact = 0
        self.sources, self.tallies, self.reported, self.listing, self.typical = {}, {}, {}, [], {}

    def run(self):
        quarters = self.step_1_sort()
        self.quarters, self.newest = quarters, quarters[-1]
        for q in quarters:
            self.step_2_quarter(q)
        self.by_fund.flush()
        self.finish_names()
        self.by_stock = Piles(self.work / "stocks")
        for fund in self.funds.values():
            self.step_3_fund(fund)
        self.by_stock.flush()
        # Biggest first. A fund's place in this list is the number every other file uses for it.
        self.listing.sort(key=lambda f: (STATES.index(f["status"]), -(f["value"] or 0), f["name"]))
        self.number = {f["id"]: i for i, f in enumerate(self.listing)}
        self.step_4_stocks()
        self.write_lists()

    # ---------- step 1 ----------

    def step_1_sort(self):
        piles, match, seen = Piles(self.work / "quarters"), matcher(list(self.funds.values())), set()
        for f in saved_filings():
            fund = match(f["cik"], f["crd"], f["filer"])
            if not fund or f["accession"] in seen:
                continue
            seen.add(f["accession"])
            piles.add(f["quarter"], {**f, "fund": fund})
        piles.flush()
        found = sorted(p.name for p in piles.folder.iterdir())
        if not found:
            raise SystemExit("No filings to build from.")
        # Late filings for very old quarters turn up now and then. Keep ten years and one quarter to compare with.
        first = f"{int(found[-1][:4]) - YEARS}{found[-1][4:]}"
        return [q for q in found if q >= first]

    # ---------- step 2 ----------

    def step_2_quarter(self, q):
        by_filer, sources = {}, []
        for f in lines(self.work / "quarters" / q):
            by_filer.setdefault(f["fund"], {}).setdefault(f["cik"], []).append(f)
        books = {}
        for fund, filers in by_filer.items():
            options = {cik: c for cik, fs in filers.items() if (c := calc.combine_filings(fs))}
            if not options:
                continue
            # If a fund's old and new filer IDs both reported, use one of them, never both.
            listed = [c for c in self.funds[fund]["ciks"] if c in options] if fund in self.profiles else []
            cik = listed[0] if listed else max(options, key=lambda c: calc.shares_total(options[c]["holdings"]))
            books[fund] = options[cik]
            for f in filers[cik]:
                total, scale = sum(r["value"] for r in f["rows"]), calc.value_multiplier(f["filed"], f["rows"])
                exact = None if not f["total"] else total == f["total"]
                if f["total"] and abs(total / f["total"] - 1) > 0.001:
                    self.warnings.append([q, f"{self.funds[fund]['name']}, {q}: the rows add up to {total:,}, but the filing's own total is {f['total']:,}."])
                sources.append([fund, f["form"], f["filed"], (f["total"] or total) * scale[0], exact, scale[1], f["cik"], f["accession"]])
                self.exact += bool(exact)
        self.sources[q] = sources
        self.filing_count += len(sources)

        # The same stock has one price, whoever owns it.
        prices = {}
        for fund, b in books.items():
            calc.note_prices(prices, fund, b["holdings"])
        typical = {c: median(p.values()) for c, p in prices.items() if len(p) > 2}
        for fund, b in books.items():
            if (fix := calc.scale_fix(b["holdings"], typical)) != 1:
                for h in b["holdings"].values():
                    h["value"] = round(h["value"] * fix)
                b["notes"].append("Values were 1,000 times different from other funds' prices for the same stocks, so they were corrected.")
                calc.note_prices(prices, fund, b["holdings"])
        gaps = calc.price_disagreements(prices)
        self.compared += sum(len(p) for p in prices.values() if len(p) > 1)
        self.gap_count += len(gaps)
        self.gaps = [{**g, "quarter": q} for g in gaps] + (self.gaps if len(self.gaps) < 200 else [])
        self.typical[q] = {c: median(p.values()) for c, p in prices.items()}

        before, signs = getattr(self, "last_books", {}) if getattr(self, "last_q", None) == calc.previous_quarter(q) else {}, {}
        for fund, b in books.items():
            if fund in before:
                calc.note_split_signs(before[fund]["holdings"], b["holdings"], signs)
        found = {c: k for c, k in calc.find_splits(signs).items() if [q, c] not in self.manual["rejected"]}
        found.update({c: k for mq, c, k in self.manual["confirmed"] if mq == q})
        self.splits[q], self.last_books, self.last_q = found, books, q
        for c, k in calc.possible_missed_splits(signs, found).items():
            if not any(n["cusip"] == c and n["quarter"] == q for n in self.reviewed) and [q, c] not in self.manual["rejected"]:
                self.warnings.append([q, c, k])

        # Funds spell company names differently, so use the most common spelling in the newest quarter.
        spelled, kinds = {}, {}
        for b in books.values():
            for (cusip, _), h in b["holdings"].items():
                spelled.setdefault(cusip, Counter())[f"{h['name']} {h['class']}" if "ETF" in h["class"].upper() else h["name"]] += 1
                kinds.setdefault(cusip, Counter())[h["class"]] += 1
        self.names.update({c: tidy(n.most_common(1)[0][0]) for c, n in spelled.items()})
        self.classes.update({c: n.most_common(1)[0][0] for c, n in kinds.items()})
        owners = Counter(c for b in books.values() for c, kind in b["holdings"] if kind == "shares")
        for c, n in owners.items():
            self.owners[c] = max(self.owners.get(c, 0), n)

        if not hasattr(self, "by_fund"):
            self.by_fund = Piles(self.work / "funds")
        for fund, b in books.items():
            self.by_fund.add(fund, [q, {**b, "holdings": list(b["holdings"].values())}])

    def finish_names(self):
        # Two share classes of one company, like Alphabet A and C, need telling apart. Mistyped IDs also repeat
        # a name, so the main stock only gets a label when its twin has at least a tenth as many owners.
        twins = {}
        for c, n in self.names.items():
            twins.setdefault(n, []).append(c)
        for name, cusips in twins.items():
            most = max(self.owners.get(c, 0) for c in cusips)
            real = [c for c in cusips if self.owners.get(c, 0) >= most / 10]
            for c in cusips:
                if len(cusips) > 1 and not real == [c]:
                    self.names[c] = f"{name} ({self.classes[c]})"

    # ---------- step 3 ----------

    def step_3_fund(self, fund):
        quarters = {q: {**b, "holdings": {(h["cusip"], h["kind"]): h for h in b["holdings"]}} for q, b in lines(self.work / "funds" / fund["id"])}
        for q, b in list(quarters.items()):
            if not b["holdings"]:
                del quarters[q]
        if not quarters and fund["id"] not in self.profiles:
            return                                  # passes the $1 billion rule but files no 13F
        history, every, past_sizes, past_quarters, streaks, last = [], {}, [], 0, {}, None
        for q in sorted(quarters):
            now, before = quarters[q], quarters.get(calc.previous_quarter(q))
            rows = calc.compare(before and before["holdings"], now["holdings"], self.splits[q])
            value, value_before = calc.shares_total(now["holdings"]), calc.shares_total(before["holdings"]) if before else 0
            moves = [r for r in rows if r["kind"] == "shares" and r["status"] in ("new", "added", "trimmed", "sold")]
            unusual = calc.unusual_moves(rows, value, past_sizes, past_quarters)
            if before and value:
                past_sizes += [abs(r["trade"] or 0) / value for r in moves]
                past_quarters += 1
            streaks = calc.next_streaks(streaks if before else {}, now["holdings"])
            count = lambda status: sum(r["status"] == status for r in moves)
            history.append({
                "quarter": q, "filed": now["filed"], "value": value,
                "positions": sum(k == "shares" for _, k in now["holdings"]),
                "options": sum(r["value"] for r in rows if r["kind"] in ("put", "call")),
                "top10": rounded(calc.top_share(now["holdings"])),
                "turnover": rounded(calc.turnover(rows, value_before, value)) if before else None,
                "net": rounded(calc.net_bought(rows, value_before, value)) if before else None,
                "new": count("new"), "added": count("added"), "trimmed": count("trimmed"), "sold": count("sold"),
                "compared": bool(before), "notes": now["notes"], "unusual": None if unusual is None else [r["cusip"] for r in unusual],
                "accession": now["accession"], "cik": now["cik"]})
            for r in rows:
                r["held"] = streaks.get(r["cusip"], 0) if r["kind"] == "shares" and r["status"] != "sold" else 0
            every[q] = rows

        latest = history[-1] if history else None
        style = calc.style_of(latest["positions"], [h["turnover"] for h in history[-4:] if h["turnover"] is not None]) if latest else None
        status = self.status(fund, latest)
        self.count_group(fund["id"], style, every)
        self.write_fund(fund, status, style, history, every)
        self.listing.append({"id": fund["id"], "name": fund["name"], "who": fund["manager"] or fund.get("place", ""), "style": style, "status": status,
                             "assets": fund.get("assets"), **{k: latest and latest[k] for k in ("quarter", "value", "positions", "top10", "turnover", "net")}})

    def status(self, fund, latest):
        if not latest:
            return "waiting"
        if latest["quarter"] != self.newest:
            return "stopped"
        return "active" if fund.get("assets", latest["value"]) >= calc.BILLION else "small"

    def count_group(self, fund_id, style, every):
        """Add this fund to the group totals, and set aside what it did with each stock for step 4."""
        for q, rows in every.items():
            for group in ("all", *(["pickers"] if style == "stock-picker" else [])):
                calc.count_fund(self.tallies.setdefault((q, group), {}), rows)
                r = self.reported.setdefault((q, group), [0, 0])
                r[0] += 1
                r[1] += any(x["status"] != "first" for x in rows)
            at = self.quarters.index(q)
            for r in rows:
                if r["kind"] == "shares":
                    self.by_stock.add(r["cusip"][:2], [r["cusip"], fund_id, at, STATUSES.index(r["status"]), rounded(r["change"]),
                                                       rounded(r["weight"], 5), r["value"], r["amount"], r["held"]])

    def write_fund(self, fund, status, style, history, every):
        """
        One main file with the newest quarter in it, so the page needs a single download, then one file per older quarter.
        Stocks are numbered inside each fund, newest quarter first, and named once.
        """
        place = {}
        for q in sorted(every, reverse=True):
            for r in every[q]:
                place.setdefault(r["cusip"], len(place))
        def short_row(r):
            own = r["cusip"] in fund["own_stock"]
            row = [place[r["cusip"]], KINDS.index(r["kind"]), STATUSES.index(r["status"]), r["amount"],
                   -r["trade"] if r["status"] == "sold" else r["value"], round(r["before"]), r["held"], own + 2 * r["same_issuer"]]
            while not row[-1]:
                row.pop()                           # zeros at the end can be left out
            return row
        stocks = [[c, self.names[c], self.known.get(c), self.classes[c]] for c in place]
        newest = max(every) if every else None
        first = len({r["cusip"] for r in every[newest]}) if newest else 0
        for h in history:
            h["unusual"] = h["unusual"] and [place[c] for c in h["unusual"]]
        folder = SITE_DATA / "funds"
        save(folder / f"{fund['id']}.json", {
            **{k: fund.get(k) for k in ("id", "name", "manager", "place", "crd", "assets", "hedge_funds", "adv_filed")},
            "status": status, "style": style, "history": history, "profile": self.profiles.get(fund["id"]),
            "notes": [n for n in self.reviewed if fund["id"] in n["funds"]],
            "stocks": stocks[:first], "more": len(stocks) > first, "rows": [short_row(r) for r in every[newest]] if newest else []})
        if len(stocks) > first:
            save(folder / fund["id"] / "names.json", stocks[first:])
        for q, rows in every.items():
            if q != newest:
                save(folder / fund["id"] / f"{q}.json", [short_row(r) for r in rows])

    # ---------- step 4 ----------

    def step_4_stocks(self):
        self.search, last = [], len(self.quarters) - 1
        for pile in sorted((self.work / "stocks").iterdir()):
            stocks = {}
            for cusip, *record in lines(pile):
                stocks.setdefault(cusip, []).append(record)
            for cusip, records in stocks.items():
                info = {"cusip": cusip, "name": self.names[cusip], "ticker": self.known.get(cusip)}
                now, history, totals = [], {}, {}
                for fund, at, status, change, weight, value, amount, held in records:
                    n = self.number[fund]
                    history.setdefault(n, []).append([at, round((weight or 0) * 10000), status, change and round(change, 2)])
                    if at == last:
                        now.append([n, status, change, weight, value, amount, held])
                for at in sorted({r[1] for r in records}):
                    t = self.tallies[(self.quarters[at], "all")][cusip]
                    price = self.typical[self.quarters[at]].get(cusip)
                    totals[at] = [at, t["owners"], t["buyers"], t["sellers"], t["value"], rounded(price, 2)]
                now.sort(key=lambda r: -(r[3] or 0))
                inside = len(history) <= HISTORY_INSIDE
                save(SITE_DATA / "stocks" / f"{cusip}.json", {
                    **info, "class": self.classes[cusip], "notes": [n for n in self.reviewed if n["cusip"] == cusip],
                    "totals": list(totals.values()), "now": now, "history": history if inside else None})
                if not inside:
                    save(SITE_DATA / "stocks" / f"{cusip}-history.json", history)
                t = totals.get(last, [last, 0, 0, 0, 0, None])
                self.search.append([cusip, info["name"], info["ticker"], *t[1:5]])

    # ---------- lists the pages share ----------

    def write_lists(self):
        fund_row = lambda f: [f["id"], f["name"], f["who"], int(f["style"] == "trading-heavy"), STATES.index(f["status"]),
                              f["quarter"], f["value"], f["positions"], f["top10"], f["turnover"], f["net"], f["assets"]]
        save(SITE_DATA / "funds.json", [fund_row(f) for f in self.listing])
        self.search.sort(key=lambda s: (-s[3], -s[6], s[1]))
        save(SITE_DATA / "stocks.json", {"total": len(self.search), "stocks": self.search[:FIRST_STOCKS]})
        save(SITE_DATA / "stocks-rest.json", self.search[FIRST_STOCKS:])

        tracked = {"all": sum(f["status"] != "waiting" for f in self.listing), "pickers": sum(f["style"] == "stock-picker" for f in self.listing)}
        for q in self.quarters:
            out, handed_out = {}, {n["cusip"] for n in self.reviewed if n.get("spin_off") and n["quarter"] == q}
            for group in ("pickers", "all"):
                tally = self.tallies.get((q, group), {})
                reported, compared = self.reported.get((q, group), [0, 0])
                out[group] = {**{name: [[c, self.names[c], self.known.get(c), *(tally[c][k] for k in ("buyers", "sellers", "owners", "new"))] for c in chosen]
                                 for name, chosen in calc.rankings(tally, handed_out).items()},
                              "reported": reported, "compared": compared, "tracked": tracked[group]}
            save(SITE_DATA / "quarters" / f"{q}.json", out)
            save(SITE_DATA / "sources" / f"{q}.json", sorted(([self.number[s[0]], *s[1:]] for s in self.sources[q] if s[0] in self.number), key=lambda s: s[0]))
        # The home page's picture: every fund that reported this quarter and has an earlier one to compare with.
        latest = load(SITE_DATA / "quarters" / f"{self.newest}.json")
        save(SITE_DATA / "home.json", {**latest["pickers"], "everyone": latest["all"]["reported"], "funds": [
            [self.number[f["id"]], f["id"], f["name"], f["value"], f["net"], int(f["style"] == "trading-heavy")]
            for f in self.listing if f["quarter"] == self.newest and f["net"] is not None and f["status"] == "active"]})

        found = load(FOUND)
        warnings = [w[1] if len(w) == 2 else f"{self.names[w[1]]}, {w[0]}: the price moved like a {w[2]}-for-1 split, but no split was confirmed."
                    for w in sorted(self.warnings, key=lambda w: w[0], reverse=True)]
        save(SITE_DATA / "sources.json", {
            "filings": self.filing_count, "exact": self.exact, "compared": self.compared, "gap_count": self.gap_count,
            "gaps": [{"name": self.names[g["cusip"]], "cusip": g["cusip"], "fund": self.number.get(g["fund"]), "quarter": g["quarter"],
                      "price": rounded(g["price"], 2), "typical": rounded(g["typical"], 2)} for g in self.gaps[:20]],
            "splits": [[q, c, self.names[c], k] for q in reversed(self.quarters) for c, k in self.splits[q].items()][:200],
            "split_count": sum(len(s) for s in self.splits.values()), "warnings": warnings[:60], "warning_count": len(warnings),
            "profiles": self.profiles, "notes": self.reviewed, "collected": "2026-12-25",
            "rule": found and {"date": found["date"], "advisers": found["advisers"], "months": found["months"], "passed": sum("crd" in f for f in found["funds"]),
                               "with_filings": sum("crd" in self.funds[f["id"]] and f["status"] != "waiting" for f in self.listing)}})

        upcoming, q = [], self.newest
        for _ in range(8):
            q = calc.next_quarter(q)
            upcoming.append(calc.update_steps(q))
        states = Counter(f["status"] for f in self.listing)
        save(SITE_DATA / "meta.json", {
            "built": date.today().isoformat(), "checked": (load(CHECKED) or {}).get("date"), "sample": is_sample(), "quarters": self.quarters,
            "upcoming": upcoming, "active": states["active"], "tracked": tracked["all"], "stocks": len(self.search),
            "waiting": [f["name"] for f in self.listing if f["status"] == "waiting"]})
        print(f"Built {len(self.quarters)} quarters, {len(self.search):,} stocks, {tracked['all']} funds ({states['active']} at $1 billion or more)")
        for w in warnings[:20]:
            print("  Check:", w)


def stocks_by_owners():
    """Every stock ID in the saved filings, most widely owned first. Used to decide which tickers to look up first."""
    owners = Counter()
    for f in saved_filings():
        owners.update({r["cusip"] for r in f["rows"]})
    return [c for c, _ in owners.most_common()]
