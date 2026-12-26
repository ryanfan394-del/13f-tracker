"""
Run with:  python -m unittest discover tests

Two kinds of test: small made-up numbers that are easy to check in your head,
and real SEC filings (tests/real_filings) checked against the totals the funds reported.
"""
import contextlib, io, sys, tempfile, unittest, zipfile
from pathlib import Path
from unittest import mock
sys.path.insert(0, str(Path(__file__).parent.parent / "scripts"))
import build, calc, download, find_funds

FOLDER = Path(__file__).parent / "real_filings"
CIKS = {"pershing": "2026053", "appaloosa": "1656456", "third_point": "1040273", "tci": "1647251",
        "baupost": "1061768", "lone_pine": "1061165", "tiger": "1167483", "viking": "1103804"}


FUNDS = [{"id": name, "ciks": [cik]} for name, cik in CIKS.items()]
match = find_funds.matcher(FUNDS)


def h(cusip, value, amount, kind="shares"):
    return {"cusip": cusip, "name": cusip, "class": "COM", "kind": kind, "value": value, "amount": amount}

def book(*holdings):
    return {(x["cusip"], x["kind"]): x for x in holdings}

def filing(rows, filed="2024-02-14", form="13F-HR", amendment_type="", accession="1"):
    return {"rows": rows, "filed": filed, "form": form, "amendment_type": amendment_type, "accession": accession, "cik": "1"}

def status(rows, cusip):
    return next(r for r in rows if r["cusip"] == cusip)


def signs_from(pairs):
    signs = {}
    for before, after in pairs:
        calc.note_split_signs(before, after, signs)
    return signs


def find_splits(pairs):
    return calc.find_splits(signs_from(pairs))


def rank(*funds):
    tally = {}
    for rows in funds:
        calc.count_fund(tally, rows)
    return calc.rankings(tally)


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

    def test_other_funds_catch_a_wrong_unit(self):
        typical = {"A": 100, "B": 40, "C": 10}
        wrong = book(h("A", 1, 10), h("B", 2, 50), h("C", 3, 300))
        self.assertEqual(calc.scale_fix(wrong, typical), 1000)
        self.assertEqual(calc.scale_fix(book(h("A", 1000, 10), h("B", 2000, 50), h("C", 3000, 300)), typical), 1)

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
        self.assertEqual(download.quarter_of(download.iso("30-SEP-2026")), "2026Q3")
        self.assertEqual(calc.previous_quarter("2026Q1"), "2025Q4")
        self.assertEqual(download.last_day_covered("01sep2026-30nov2026_form13f.zip"), "2026-11-30")
        self.assertEqual(download.last_day_covered("2016q4_form13f.zip"), "2016-12-31")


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
        splits = find_splits([(before, after)])
        self.assertEqual(splits, {"A": 10})
        self.assertEqual(calc.compare(before, after, splits)[0]["status"], "held")

    def test_split_and_buying_together(self):
        # Fund 1 shows the split. Fund 2 also bought, so only 50% of its rise is real.
        one = (book(h("A", 1000, 10)), book(h("A", 1000, 100)))
        two = (book(h("A", 1000, 10)), book(h("A", 1500, 150)))
        row = calc.compare(*two, find_splits([one, two]))[0]
        self.assertEqual((row["status"], row["change"]), ("added", 0.5))

    def test_reverse_split(self):
        self.assertEqual(find_splits([(book(h("A", 100, 100)), book(h("A", 100, 10)))]), {"A": 0.1})

    def test_doubling_a_position_is_not_a_split(self):
        self.assertEqual(find_splits([(book(h("A", 1000, 10)), book(h("A", 2000, 20)))]), {})

    def test_one_lucky_fund_cannot_declare_a_split(self):
        # 1 fund doubled its shares as the price halved. The other 9 didn't change, so there was no split.
        lucky = (book(h("A", 1000, 10)), book(h("A", 1000, 20)))
        others = [(book(h("A", 1000, 10)), book(h("A", 500, 10)))] * 9
        self.assertEqual(find_splits([lucky]), {"A": 2})
        self.assertEqual(find_splits([lucky, *others]), {})

    def test_split_while_everyone_trades(self):
        """Amphenol, Q3 2026: a real 2-for-1, but hardly any fund stood still. Share changes are from the filings."""
        moves = [1.084, 7.239, 2.484, 2.278, 2.792, 5.204, 1.769, 1.824, 1.823, 2, 1.97]
        self.assertEqual(calc.split_in([(m, 84.3 / 176.32) for m in moves]), 2)

    def test_real_fall_that_funds_bought(self):
        """The price halved and funds bought 20 to 40% more. Nobody's shares doubled, so it isn't a split."""
        self.assertIsNone(calc.split_in([(m, 0.5) for m in (1.2, 1.4, 1.3, 0.9, 1, 1.25, 0.4, 1.1, 2)]))

    def test_switching_share_class_is_not_a_new_id(self):
        """Buying Alphabet C while still owning A is a real purchase."""
        a, c = h("02079K305", 100, 10), h("02079K107", 50, 5)
        rows = calc.compare(book(a), book(a, c))
        self.assertFalse(status(rows, "02079K107")["same_issuer"])
        self.assertEqual(rank(rows)["bought"], ["02079K107"])

    def test_price_halving_is_not_a_split(self):
        self.assertEqual(find_splits([(book(h("A", 1000, 10)), book(h("A", 500, 10)))]), {})


class Insights(unittest.TestCase):
    def test_streaks_grow_and_drop_what_was_sold(self):
        one = calc.next_streaks({}, book(h("A", 1, 1), h("B", 1, 1)))
        self.assertEqual(calc.next_streaks(one, book(h("A", 1, 1), h("C", 1, 1), h("C", 9, 9, "put"))), {"A": 2, "C": 1})

    def test_unusual_needs_history(self):
        self.assertIsNone(calc.unusual_moves([], 100, [0.1], 7))

    def test_unusual_is_relative_to_the_fund(self):
        rows = calc.compare(book(h("A", 100, 10)), book(h("A", 100, 10), h("BIG", 20, 2), h("TINY", 2, 1)))
        self.assertEqual([r["cusip"] for r in calc.unusual_moves(rows, 122, [0.02] * 100, 8)], ["BIG"])

    def test_ranking_counts_funds_not_dollars(self):
        giant = calc.compare({}, book(h("GIANT", 10**12, 1)))
        small = calc.compare({}, book(h("POPULAR", 5, 1)))
        self.assertEqual(rank(giant, small, small)["bought"][0], "POPULAR")

    def test_more_sellers_than_buyers_is_not_most_bought(self):
        base = book(h("A", 100, 10))
        buy, sell = calc.compare(base, book(h("A", 200, 20))), calc.compare(base, book(h("A", 50, 5)))
        ranking = rank(buy, sell, sell)
        self.assertEqual((ranking["bought"], ranking["sold"]), ([], ["A"]))

    def test_net_bought(self):
        """Was $100, sold $50 of A and bought $30 of B: $20 net selling, over an average size of $90."""
        before, after = book(h("A", 100, 10)), book(h("A", 50, 5), h("B", 30, 3))
        self.assertAlmostEqual(calc.net_bought(calc.compare(before, after), 100, 80), -20 / 90)

    def test_styles(self):
        self.assertEqual(calc.style_of(12, [0.2, 0.9, 0.2, 0.3]), "stock-picker")
        self.assertEqual(calc.style_of(12, [0.7, 0.9, 0.2, 0.8]), "trading-heavy")
        self.assertEqual(calc.style_of(12, [0.9]), "stock-picker")          # one quarter isn't enough
        self.assertEqual(calc.style_of(900, []), "trading-heavy")


def adviser_file(funds, advisers, ciks=()):
    """A made-up month of Form ADV data, laid out like the SEC's."""
    packed = io.BytesIO()
    with zipfile.ZipFile(packed, "w") as z:
        def table(name, header, rows):
            z.writestr(f"{name}_20260301_20260331.csv", "\n".join([header, *(",".join(f'"{c}"' for c in r) for r in rows)]))
        table("IA_Schedule_D_7B1", "FilingID,Fund Name,Fund Type,Gross Asset Value,Feeder Fund", funds)
        table("IA_ADV_Base_A", "FilingID,DateSubmitted,1A,1B1,1E1,5F2c,1F1-City,1F1-State,1F1-Country", advisers)
        table("IA_1D3_CIK", "FilingID,CIK Number", ciks)
    return packed.getvalue()


class FindingFunds(unittest.TestCase):
    def read(self, *months):
        advisers = {}
        for m in months:
            find_funds.read_month(m, advisers)
        return advisers

    def test_the_rule(self):
        """Counts hedge funds only, skips feeders, and leaves out a bank that mostly manages other money."""
        month = adviser_file(
            [["1", "Main", "Hedge Fund", "900000000", "N"], ["1", "Second", "Hedge Fund", "200000000.00", "N"],
             ["2", "Main", "Hedge Fund", "900000000", "N"], ["2", "Feeder", "Hedge Fund", "900000000", "Y"], ["2", "VC", "Venture Capital Fund", "9000000000", "N"],
             ["3", "Side fund", "Hedge Fund", "5000000000", "N"]],
            [["1", "3/28/2026 9:00:00 AM", "ALPHA CAPITAL, L.P.", "ALPHA CAPITAL", "101", "1500000000", "NEW YORK", "NY", "United States"],
             ["2", "3/28/2026 9:00:00 AM", "BETA LLC", "BETA", "102", "9900000000", "BOSTON", "MA", "United States"],
             ["3", "3/28/2026 9:00:00 AM", "BIG BANK NA", "BIG BANK", "103", "900000000000", "NEW YORK", "NY", "United States"]], [["1", "0001234567"]])
        funds = find_funds.make_list(self.read(month), [])
        self.assertEqual([(f["id"], f["assets"], f["ciks"], f["place"]) for f in funds], [("alpha-capital", 1_100_000_000, ["1234567"], "New York, NY")])

    def test_newer_filing_wins_but_a_shrunk_fund_stays(self):
        def month(day, assets):
            return adviser_file([["1", "Main", "Hedge Fund", assets, "N"]], [["1", day, "ALPHA LP", "ALPHA", "101", assets, "X", "NY", ""]])
        for order in ((month("3/1/2025", "2000000000"), month("3/1/2026", "500000000")), (month("3/1/2026", "500000000"), month("3/1/2025", "2000000000"))):
            self.assertEqual([f["assets"] for f in find_funds.make_list(self.read(*order), [])], [500_000_000])

    def test_list_renews_itself_yearly(self):
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(download, "FOUND", Path(folder) / "f.json"):
            self.assertFalse(download.list_is_old())            # no list yet: someone has to start the first one
            for day, old in (("2020-01-01", True), (download.date.today().isoformat(), False)):
                download.save(download.FOUND, {"date": day, "funds": []})
                self.assertEqual(download.list_is_old(), old)

    def test_matching(self):
        match = find_funds.matcher([{"id": "a", "ciks": ["11"], "crd": "7", "legal": "Alpha Capital, L.P."}, {"id": "b", "ciks": ["22"], "name_contains": "BETA"}])
        self.assertEqual([match("11", "", "x"), match("99", "000007", "x"), match("99", "", "ALPHA CAPITAL INC"), match("99", "", "ALPHA CAPITAL PARTNERS LP")], ["a", "a", "a", None])
        self.assertEqual([match("22", "", "Beta LLC"), match("22", "", "SOMEONE ELSE")], ["b", None])


class RealFilings(unittest.TestCase):
    """Numbers here were read from the original filings on sec.gov."""
    @classmethod
    def setUpClass(cls):
        cls.filings = download.read_folder(FOLDER, match)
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
            prices = {}
            for f in CIKS:
                calc.note_prices(prices, f, getattr(self, f)[q]["holdings"])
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
        self.assertEqual(find_splits(pair), {})
        self.assertEqual(calc.possible_missed_splits(signs_from(pair), {}), {"576323109": 2})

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
        with tempfile.TemporaryDirectory() as folder, mock.patch.object(download, "fetch", fake_fetch), \
                mock.patch.object(download, "FILINGS", Path(folder)), \
                mock.patch.object(download, "CHECKED", Path(folder) / "checked" / "c.json"), contextlib.redirect_stdout(io.StringIO()):
            download.filings(FUNDS, "a@b.c")
            download.filings(FUNDS, "a@b.c")
            saved = download.load(Path(folder) / "01sep2026-30nov2026.json.gz")
        self.assertEqual(download.unpack(saved["filings"]), self.filings)
        self.assertEqual(sum(u.endswith(".zip") for u in asked), 1)          # not the 2013 file, and not twice


if __name__ == "__main__":
    unittest.main()
