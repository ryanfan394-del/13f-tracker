"""
The one command to run.

  python scripts/update.py --contact you@example.com                download new filings, then build the site
  python scripts/update.py --contact you@example.com --find-funds   first look up every $1 billion hedge fund
  python scripts/update.py --build-only                             rebuild without downloading

The site ends up in public/. To see it:  python -m http.server -d public
"""
import argparse, os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import build, download, publish


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--contact", default=os.environ.get("SEC_CONTACT_EMAIL", ""))
    p.add_argument("--find-funds", action="store_true")
    p.add_argument("--build-only", action="store_true")
    a = p.parse_args()
    if not a.build_only:
        if "@" not in a.contact:
            sys.exit("The SEC asks for a contact email. Add --contact you@example.com, or set SEC_CONTACT_EMAIL.")
        if a.find_funds or download.list_is_old():
            try:
                download.find_funds(a.contact, download.load(download.ROOT / "funds.json"))
            except SystemExit as problem:
                if a.find_funds:
                    raise
                print(f"Kept last year's fund list: {problem}")     # new filings matter more than new funds
        download.filings(build.tracked_funds(), a.contact)
        download.tickers(build.stocks_by_owners())
    build.build()
    publish.publish()


if __name__ == "__main__":
    main()
