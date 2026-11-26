"""Command line: python -m steam_reviews <appid | store URL | game name> [options]"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from datetime import datetime, timezone

from . import client


def _date(s: str) -> datetime:
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="steam-reviews", description="Download Steam user reviews (no API key).")
    p.add_argument("app", help="App ID, store URL or game name, e.g. 1172470 or 'Apex Legends'")
    p.add_argument("-l", "--language", action="append", dest="languages",
                   help="Steam language code (english, schinese, russian, ...). Repeatable. Default: all")
    p.add_argument("--sort", default="recent", choices=["recent", "updated", "helpful"])
    p.add_argument("--type", dest="review_type", default="all", choices=["all", "positive", "negative"])
    p.add_argument("--purchase", default="all", choices=["all", "steam", "non_steam_purchase"])
    p.add_argument("-n", "--limit", type=int, default=None, help="Stop after N reviews")
    p.add_argument("--since", type=_date, help="YYYY-MM-DD (UTC), only reviews on/after this date")
    p.add_argument("--until", type=_date, help="YYYY-MM-DD (UTC), only reviews before the end of this date")
    p.add_argument("-f", "--format", default="csv", choices=["csv", "jsonl", "raw"],
                   help="csv/jsonl = flat rows; raw = Steam's JSON objects, one per line")
    p.add_argument("-o", "--output", default="-", help="File to write (default: stdout)")
    p.add_argument("--summary", action="store_true", help="Only print the review score summary as JSON")
    args = p.parse_args(argv)

    appid, name = client.resolve_app(args.app)
    langs = args.languages or ["all"]
    if name:
        print(f"Resolved {args.app!r} -> {name} ({appid})", file=sys.stderr)

    if args.summary:
        print(json.dumps({"appid": appid, **client.query_summary(appid, languages=langs,
                         review_type=args.review_type, purchase_type=args.purchase)}, indent=2))
        return 0

    until = args.until.replace(hour=23, minute=59, second=59) if args.until else None
    out = sys.stdout if args.output == "-" else open(args.output, "w", newline="", encoding="utf-8")
    n = 0
    try:
        writer = None
        for rev in client.iter_reviews(appid, languages=langs, sort=args.sort, review_type=args.review_type,
                                       purchase_type=args.purchase, limit=args.limit,
                                       since=args.since, until=until):
            if args.format == "raw":
                out.write(json.dumps(rev, ensure_ascii=False) + "\n")
            else:
                row = client.flatten(rev, appid)
                if args.format == "jsonl":
                    out.write(json.dumps(row, ensure_ascii=False) + "\n")
                else:
                    row["developer_response"] = row["developer_response"] or ""
                    if writer is None:
                        writer = csv.DictWriter(out, fieldnames=list(row))
                        writer.writeheader()
                    writer.writerow(row)
            n += 1
    finally:
        if out is not sys.stdout:
            out.close()
    print(f"{n} reviews written", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
