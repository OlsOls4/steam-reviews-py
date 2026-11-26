# steam-reviews-py

**Download Steam user reviews in Python using Valve's current API, `IUserReviewsService/GetAppReviews`.**
No dependencies, no API key, cursor paging, every language, CSV/JSONL output.

> **Why this exists:** on **22 Oct 2026** Steam retired the store endpoint most scripts and Stack Overflow answers use,
> `https://store.steampowered.com/appreviews/<appid>?json=1`. It now answers `302` to the store homepage, so old code
> silently gets HTML or nothing. This library talks to the replacement Web API method instead.

## Install

```bash
pip install git+https://github.com/OlsOls4/steam-reviews-py
```
Python 3.10+, standard library only. Or just copy `steam_reviews/client.py` into your project.

## Command line

```bash
# newest 500 English reviews of Apex Legends -> CSV
steam-reviews 1172470 -l english -n 500 -o apex.csv

# a game name or store URL works too; negative reviews since a date, all languages
steam-reviews "Hades II" --type negative --since 2026-10-01 -f jsonl -o hades2_negative.jsonl

# just the score summary ("Very Positive", totals)
steam-reviews https://store.steampowered.com/app/570/Dota_2/ --summary
```
Options: `-l/--language` (repeatable, Steam codes such as `english`, `schinese`, `russian`, `brazilian`; default `all`),
`--sort recent|updated|helpful`, `--type all|positive|negative`, `--purchase all|steam|non_steam_purchase`,
`-n/--limit`, `--since/--until YYYY-MM-DD`, `-f csv|jsonl|raw`, `-o file`.
(`python -m steam_reviews ...` works without installing.)

## Library

```python
from steam_reviews import iter_reviews, flatten, query_summary

for review in iter_reviews(1172470, languages=["english"], review_type="negative", limit=200):
    row = flatten(review, appid=1172470)   # flat dict: text, voted_up, dates (UTC ISO), playtime hours, ...
    print(row["created_at"], row["voted_up"], row["review"][:80])

print(query_summary(1172470))  # {'review_score_desc': 'Mixed', 'total_positive': ..., 'total_reviews': ...}
```
`iter_reviews` de-duplicates by `recommendationid`, stops when the cursor repeats or a page has nothing new,
backs off on HTTP 429, and waits 1 s between pages by default (`delay=`).

## Migrating from `/appreviews`

| Old `store.steampowered.com/appreviews/<appid>` | New `api.steampowered.com/IUserReviewsService/GetAppReviews/v1/` |
|---|---|
| Query-string params (`?json=1&filter=recent&language=english`) | One JSON object in `input_json=` |
| `filter=all/recent/updated` | `filter`: `0` = helpful, `1` = recent, `2` = updated |
| `review_type=all/positive/negative` | `review_type`: `0` / `1` / `2` |
| `purchase_type=all/steam/non_steam_purchase` | `purchase_type`: `1` / `0` / `2` (default is Steam purchases only, so pass `1` for all) |
| `language=english` | `languages: ["english"]` (a list; `["all"]` for every language) |
| `num_per_page` max 100, `cursor=*` | Same |
| `success: 1` in the response | Gone: check the HTTP status, read `response.reviews` / `response.cursor` |
| `query_summary` on the first page | Ask for it with `get_query_summary: true` |

Raw request, if you don't want the library:
```python
import json, requests
body = {"appid": 1172470, "cursor": "*", "num_per_page": 100, "languages": ["all"],
        "filter": 1, "review_type": 0, "purchase_type": 1}
r = requests.get("https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/",
                 params={"input_json": json.dumps(body)}, timeout=30).json()["response"]
reviews, next_cursor = r["reviews"], r["cursor"]
```
Valve's docs: https://partner.steamgames.com/doc/webapi/IUserReviewsService

## Need it hosted, scheduled or at scale?

This library is the do-it-yourself path. If you'd rather not run and babysit it, the same logic runs as a hosted
**[Steam Reviews Scraper on Apify](https://apify.com/olsols4/steam-reviews-game-data)**: many games per run,
every language, keyword / playtime / date filters, a game-summary row (price, genres, Metacritic), scheduling,
webhooks, exports to CSV/Excel/Google Sheets, and use from n8n, Make, Zapier or AI agents via MCP
(`https://mcp.apify.com?tools=olsols4/steam-reviews-game-data`). Pay per use, no subscription.

## Tests

```bash
python -m unittest discover -s tests -v              # offline
STEAM_LIVE=1 python -m unittest discover -s tests -v # also hits the real API
```

## Licence

MIT. Not affiliated with Valve. Respect Steam's [Web API terms](https://steamcommunity.com/dev/apiterms) and keep request rates modest.
