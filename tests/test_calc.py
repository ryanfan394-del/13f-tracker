"""
Run with:  python -m unittest discover tests

Two kinds of test: small made-up numbers that are easy to check in your head,
and real SEC filings (tests/real_filings) checked against the totals the funds reported.
"""
import contextlib, io, sys, tempfile, unittest, zipfile
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
import calc, update

FOLDER = Path(__file__).parent / "real_filings"
CIKS = {"pershing": "2026053", "appaloosa": "1656456", "third_point": "1040273", "tci": "1647251",
        "baupost": "1061768", "lone_pine": "1061165", "tiger": "1167483", "viking": "1103804"}


def h(cusip, value, amount, kind="shares"):
    return {"cusip": cusip, "name": cusip, "class": "COM", "kind": kind, "value": value, "amount": amount}

def book(*holdings):
    return {(x["cusip"], x["kind"]): x for x in holdings}

def filing(rows, filed="2024-02-14", form="13F-HR", amendment_type="", accession="1"):
    return {"rows": rows, "filed": filed, "form": form, "amendment_type": amendment_type, "accession": accession, "cik": "1"}

def status(rows, cusip):
    return next(r for r in rows if r["cusip"] == cusip)


class ReadingFilings(unittest.TestCase):
    def test_options_and_debt_are_not_shares(self):
        self.assertEqual(calc.kind_of("SH", "Put"), "put")
        self.assertEqual(calc.kind_of("PRN", ""), "debt")
        self.assertEqual(calc.kind_of("SH", None), "shares")

    def test_thousands_before_2023_dollars_after(self):
        self.assertEqual(calc.value_multiplier("2022-11-14", [h("A", 50, 1000)]), (1000, False))   # $50 a share
        self.assertEqual(calc.value_multiplier("2023-02-14", [h("A", 50_000, 1000)]), (1, False))

    def test_filer_who_got_the_units_wrong(self):
        self.assertEqual(calc.value_multiplier("2023-02-14", [h("A", 50, 1000)]), (1000, True))
        self.assertEqual(calc.value_multiplier("2022-11-14", [h("A", 50_000, 1000)]), (1, True))

    def test_new_holdings_amendment_adds(self):
        c = calc.combine_filings([filing([h("A", 100, 1)]), filing([h("B", 50, 1)], "2024-05-01", "13F-HR/A", "NEW HOLDINGS", "2")])
        self.assertEqual(calc.shares_total(c["holdings"]), 150)

    def test_restatement_replaces(self):
        c = calc.combine_filings([filing([h("A", 100, 1)]), filing([h("B", 50, 1)], "2024-05-01", "13F-HR/A", "RESTATEMENT", "2")])
        self.assertEqual(list(c["holdings"]), [("B", "shares")])

    def test_due_dates(self):
        """The February dates are the ones the SEC gives in its own 13F questions and answers."""
        due = {q: calc.due_date(q).isoformat() for q in ("2025Q4", "2026Q1", "2026Q2", "2026Q3", "2026Q4")}
        self.assertEqual(due, {"2025Q4": "2026-02-17", "2026Q1": "2026-05-15", "2026Q2": "2026-08-14",
                               "2026Q3": "2026-11-16", "2026Q4": "2027-02-16"})
        self.assertEqual(calc.update_steps("2026Q4"), {"quarter": "2026Q4", "ends": "2026-12-31", "due": "2027-02-16",
                                                       "file_closes": "2027-02-28", "first_check": "2027-03-05"})

    def test_dates(self):
        self.assertEqual(update.quarter_of(update.iso("30-SEP-2026")), "2026Q3")
        self.assertEqual(calc.previous_quarter("2026Q1"), "2025Q4")
        self.assertEqual(update.last_day_covered("01sep2026-30nov2026_form13f.zip"), "2026-11-30")
        self.assertEqual(update.last_day_covered("2016q4_form13f.zip"), "2016-12-31")


class Changes(unittest.TestCase):
    def test_every_status(self):
        before = book(h("ADD", 100, 10), h("TRIM", 100, 10), h("SAME", 100, 1000), h("GONE", 100, 10))
        after = book(h("ADD", 200, 20), h("TRIM", 50, 5), h("SAME", 100, 1001), h("NEW", 100, 10))
        rows = calc.compare(before, after)
        got = {r["cusip"]: r["status"] for r in rows}
        self.assertEqual(got, {"ADD": "added", "TRIM": "trimmed", "SAME": "held", "GONE": "sold", "NEW": "new"})

    def test_price_rise_is_not_buying(self):
        rows = calc.compare(book(h("A", 100, 10)), book(h("A", 130, 10)))
        self.assertEqual(rows[0]["status"], "held")

    def test_nothing_is_new_without_an_earlier_quarter(self):
        self.assertEqual(calc.compare(None, book(h("A", 1, 1)))[0]["status"], "first")

    def test_buying_a_put_is_not_buying_the_stock(self):
        rows = calc.compare(book(h("A", 100, 10)), book(h("A", 100, 10), h("A", 500, 50, "put")))
        self.assertEqual({r["kind"]: r["status"] for r in rows}, {"shares": "held", "put": "new"})

    def test_turnover(self):
        # Sell all of A (100) and buy B (100) in a 100 portfolio: everything was replaced.
        rows = calc.compare(book(h("A", 100, 10)), book(h("B", 100, 10)))
        self.assertEqual(calc.turnover(rows, 100, 100), 1.0)


class Splits(unittest.TestCase):
    def test_ten_for_one(self):
        before, after = book(h("A", 1000, 10)), book(h("A", 1100, 100))
        splits = calc.find_splits([(before, after)])
        self.assertEqual(splits, {"A": 10})
        self.assertEqual(calc.compare(before, after, splits)[0]["status"], "held")

    def test_split_and_buying_together(self):
        # Fund 1 shows the split. Fund 2 also bought, so only 50% of its rise is real.
        one = (book(h("A", 1000, 10)), book(h("A", 1000, 100)))
        two = (book(h("A", 1000, 10)), book(h("A", 1500, 150)))
        row = calc.compare(*two, calc.find_splits([one, two]))[0]
        self.assertEqual((row["status"], row["change"]), ("added", 0.5))

    def test_reverse_split(self):
        self.assertEqual(calc.find_splits([(book(h("A", 100, 100)), book(h("A", 100, 10)))]), {"A": 0.1})

    def test_doubling_a_position_is_not_a_split(self):
        self.assertEqual(calc.find_splits([(book(h("A", 1000, 10)), book(h("A", 2000, 20)))]), {})

    def test_price_halving_is_not_a_split(self):
        self.assertEqual(calc.find_splits([(book(h("A", 1000, 10)), book(h("A", 500, 10)))]), {})


class Insights(unittest.TestCase):
    def test_quarters_held_stops_at_a_gap(self):
        q = {n: {"holdings": book(h("A", 1, 1))} for n in ("2023Q4", "2024Q2", "2024Q3")}
        self.assertEqual(calc.quarters_held("2024Q3", "A", q), 2)

    def test_unusual_needs_history(self):
        self.assertIsNone(calc.unusual_moves([], 100, [0.1], 7))

    def test_unusual_is_relative_to_the_fund(self):
        rows = calc.compare(book(h("A", 100, 10)), book(h("A", 100, 10), h("BIG", 20, 2), h("TINY", 2, 1)))
        self.assertEqual([r["cusip"] for r in calc.unusual_moves(rows, 122, [0.02] * 100, 8)], ["BIG"])

    def test_ranking_counts_funds_not_dollars(self):
        giant = calc.compare({}, book(h("GIANT", 10**12, 1)))
        small = calc.compare({}, book(h("POPULAR", 5, 1)))
        self.assertEqual(calc.group_rankings({"a": giant, "b": small, "c": small})["bought"][0]["cusip"], "POPULAR")

    def test_more_sellers_than_buyers_is_not_most_bought(self):
        base = book(h("A", 100, 10))
        buy, sell = calc.compare(base, book(h("A", 200, 20))), calc.compare(base, book(h("A", 50, 5)))
        ranking = calc.group_rankings({"a": buy, "b": sell, "c": sell})
        self.assertEqual((ranking["bought"], [s["cusip"] for s in ranking["sold"]]), ([], ["A"]))


class RealFilings(unittest.TestCase):
    """Numbers here were read from the original filings on sec.gov."""
    @classmethod
    def setUpClass(cls):
        cls.filings = update.read_folder(FOLDER, set(CIKS.values()))
        pick = lambda cik, q: calc.combine_filings([f for f in cls.filings if f["cik"] == cik and f["quarter"] == q])
        for fund, cik in CIKS.items():
            setattr(cls, fund, {q: pick(cik, q) for q in ("2026Q2", "2026Q3")})

    def test_rows_match_reported_totals_exactly(self):
        self.assertEqual(len(self.filings), 17)
        for f in self.filings:
            self.assertEqual(sum(r["value"] for r in f["rows"]), f["total"], f["accession"])

    def test_pershing_q3(self):
        self.assertEqual(len(self.pershing["2026Q3"]["holdings"]), 16)      # 17 lines, Howard Hughes is on two
        self.assertEqual(self.pershing["2026Q3"]["holdings"][("44267T102", "shares")]["amount"], 27_852_064)

    def test_pershing_q2_amendment_is_added(self):
        self.assertEqual(calc.shares_total(self.pershing["2026Q2"]["holdings"]), 19_465_692_772 + 6_055_759_509)

    def test_appaloosa_puts_are_kept_out_of_its_size(self):
        self.assertEqual(calc.shares_total(self.appaloosa["2026Q2"]["holdings"]), 7_725_383_349 - 241_615_600 - 12_509_750)

    def test_pershing_changes(self):
        rows = calc.compare(self.pershing["2026Q2"]["holdings"], self.pershing["2026Q3"]["holdings"])
        self.assertEqual(sorted(r["name"] for r in rows if r["status"] == "new"), ["ALCON AG", "INTERCONTINENTAL EXCHANGE IN"])
        self.assertEqual([r["name"] for r in rows if r["status"] == "sold"], ["HERTZ GLOBAL HLDGS INC"])
        self.assertEqual(status(rows, "71531U102")["status"], "held")       # own stock isn't a Q3 purchase
        self.assertAlmostEqual(status(rows, "594918104")["change"], 4_064_779 / 6_206_730 - 1)

    def test_baupost_still_reports_in_thousands(self):
        """Found in the real filing: Baupost wrote 5,045,853 in November 2026, meaning $5.05 billion."""
        q3 = self.baupost["2026Q3"]
        self.assertEqual(calc.shares_total(q3["holdings"]), 5_045_853_000)
        self.assertIn("in thousands instead of dollars", q3["notes"][0])

    def test_funds_agree_on_prices(self):
        """Eight separate filings, one market. The only gap is Appaloosa's SpaceX, 5% below the others."""
        for q, expected in (("2026Q2", []), ("2026Q3", [("84615Q103", "appaloosa")])):
            prices = calc.implied_prices({f: getattr(self, f)[q]["holdings"] for f in CIKS})
            self.assertGreater(sum(len(p) > 1 for p in prices.values()), 30)
            self.assertEqual([(d["cusip"], d["fund"]) for d in calc.price_disagreements(prices)], expected)

    def test_id_change_is_marked(self):
        """Damora Therapeutics got a new CUSIP, so it looks sold and bought at once."""
        rows = calc.compare(self.viking["2026Q2"]["holdings"], self.viking["2026Q3"]["holdings"])
        damora = [r for r in rows if r["name"] == "DAMORA THERAPEUTICS INC"]
        self.assertEqual(sorted((r["status"], r["same_issuer"]) for r in damora), [("new", True), ("sold", True)])

    def test_mastec_is_flagged_for_a_human(self):
        """The price halved and Third Point bought. It looked like a split, but the company had none."""
        pair = [(self.third_point["2026Q2"]["holdings"], self.third_point["2026Q3"]["holdings"])]
        self.assertEqual(calc.find_splits(pair), {})
        self.assertEqual(calc.possible_missed_splits(pair, {}), {"576323109": 2})

    def test_download_reads_the_same_filings_from_a_zip(self):
        """Runs the real download step, with the SEC swapped for a zip of the filings above."""
        packed = io.BytesIO()
        with zipfile.ZipFile(packed, "w") as z:
            for table in FOLDER.glob("*.tsv"):
                z.write(table, f"01sep2026-30nov2026/{table.name}")
        page = b'<a href="/files/x/01sep2026-30nov2026_form13f.zip">new</a> <a href="/files/x/2013q2_form13f.zip">too old</a>'
        asked = []
        def fake_fetch(url, contact):
            asked.append(url)
            return packed.getvalue() if url.endswith(".zip") else page
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(update, "fetch", fake_fetch), \
                mock.patch.object(update, "FILINGS", Path(folder)), \
                mock.patch.object(update, "CHECKED", Path(folder) / "checked" / "c.json"), contextlib.redirect_stdout(io.StringIO()):
            funds = [{"ciks": [c]} for c in CIKS.values()]
            update.download(funds, "a@b.c")
            update.download(funds, "a@b.c")
            saved = update.load(Path(folder) / "01sep2026-30nov2026.json")
        self.assertEqual(saved["filings"], self.filings)
        self.assertEqual(sum(u.endswith(".zip") for u in asked), 1)          # not the 2013 file, and not twice


if __name__ == "__main__":
    unittest.main()
