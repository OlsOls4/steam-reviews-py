"""Zero-dependency client for Steam user reviews.

Steam's old store endpoint ``store.steampowered.com/appreviews/<appid>?json=1``
was retired on 22 Oct 2026 and now redirects to the store homepage. Its
replacement is the Web API method ``IUserReviewsService/GetAppReviews`` which:

* takes all parameters as one JSON object in the ``input_json`` query parameter,
* uses integer enums instead of strings (filter, review_type, purchase_type),
* takes ``languages`` as a list,
* still pages with an opaque ``cursor`` (start with ``"*"``),
* no longer returns a ``success`` field.

No API key is needed.
"""
from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Iterable, Iterator

REVIEWS_API = "https://api.steampowered.com/IUserReviewsService/GetAppReviews/v1/"
STORE_SEARCH = "https://store.steampowered.com/api/storesearch/"
USER_AGENT = "steam-reviews-py/0.1 (+https://github.com/OlsOls4/steam-reviews-py)"

# Old string values -> new integer enums
SORT = {"helpful": 0, "all": 0, "recent": 1, "updated": 2}
REVIEW_TYPE = {"all": 0, "positive": 1, "negative": 2}
PURCHASE_TYPE = {"steam": 0, "all": 1, "non_steam_purchase": 2}


class SteamReviewsError(RuntimeError):
    """Raised when Steam keeps failing after retries."""


def _get_json(url: str, params: dict, retries: int = 5, timeout: float = 30.0) -> dict:
    full = url + "?" + urllib.parse.urlencode(params)
    last: Exception | None = None
    for attempt in range(retries):
        req = urllib.request.Request(full, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:  # 429 / 5xx -> back off, 4xx -> fail fast
            last = e
            if e.code == 429:
                time.sleep(10 * (attempt + 1))
                continue
            if 400 <= e.code < 500:
                raise SteamReviewsError(f"HTTP {e.code} from Steam for {url}") from e
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            last = e
        time.sleep(2 * (attempt + 1))
    raise SteamReviewsError(f"Steam request failed after {retries} tries: {last}")


def _body(appid: int, cursor: str, *, languages, sort, review_type, purchase_type, per_page, day_range) -> dict:
    body = {
        "appid": int(appid),
        "cursor": cursor,
        "num_per_page": max(1, min(int(per_page), 100)),
        "languages": list(languages),
        "filter": SORT[sort],
        "review_type": REVIEW_TYPE[review_type],
        "purchase_type": PURCHASE_TYPE[purchase_type],
        "filter_offtopic_activity": True,
    }
    if day_range is not None:
        body["day_range"] = int(day_range)
    return body


def fetch_page(appid: int, cursor: str = "*", *, languages=("all",), sort="recent", review_type="all",
               purchase_type="all", per_page=100, day_range=None, query_summary=False) -> dict:
    """One raw GetAppReviews call. Returns the ``response`` object."""
    body = _body(appid, cursor, languages=languages, sort=sort, review_type=review_type,
                 purchase_type=purchase_type, per_page=per_page, day_range=day_range)
    if query_summary:
        body["get_query_summary"] = True
    data = _get_json(REVIEWS_API, {"input_json": json.dumps(body)})
    return data.get("response") or {}


def query_summary(appid: int, *, languages=("all",), review_type="all", purchase_type="all") -> dict:
    """Totals and the Steam score text ("Very Positive", ...) for an app."""
    r = fetch_page(appid, languages=languages, review_type=review_type, purchase_type=purchase_type,
                   per_page=1, query_summary=True)
    qs = dict(r.get("query_summary") or {})
    if "total_matching" in r:
        qs["total_matching"] = r["total_matching"]
    return qs


def iter_reviews(appid: int, *, languages: Iterable[str] = ("all",), sort: str = "recent",
                 review_type: str = "all", purchase_type: str = "all", limit: int | None = None,
                 since: datetime | None = None, until: datetime | None = None,
                 delay: float = 1.0, per_page: int = 100) -> Iterator[dict]:
    """Yield raw review dicts, newest first by default, de-duplicated by recommendationid.

    sort:          "recent" (created), "updated", or "helpful" (all-time helpfulness).
    review_type:   "all", "positive" or "negative".
    purchase_type: "all" (default here), "steam" (Steam purchases only, Steam's own default)
                   or "non_steam_purchase".
    since/until:   only for sort="recent"/"updated"; paging stops once reviews are older than `since`.
    """
    for name, val, table in (("sort", sort, SORT), ("review_type", review_type, REVIEW_TYPE),
                             ("purchase_type", purchase_type, PURCHASE_TYPE)):
        if val not in table:
            raise ValueError(f"{name} must be one of {sorted(table)}")
    langs = list(languages) or ["all"]
    lo = int(since.timestamp()) if since else None
    hi = int(until.timestamp()) if until else None
    ts_key = "timestamp_updated" if sort == "updated" else "timestamp_created"
    # "helpful" pages are limited to recent days unless day_range is widened.
    day_range = 0 if sort in ("helpful", "all") else None

    cursor, seen, count = "*", set(), 0
    while True:
        r = fetch_page(appid, cursor, languages=langs, sort=sort, review_type=review_type,
                       purchase_type=purchase_type, per_page=per_page, day_range=day_range)
        batch = r.get("reviews") or []
        fresh = [x for x in batch if x.get("recommendationid") not in seen]
        if not fresh:
            return
        for rev in fresh:
            seen.add(rev["recommendationid"])
            ts = int(rev.get(ts_key) or 0)
            if lo is not None and sort != "helpful" and ts < lo:
                return
            if hi is not None and ts > hi:
                continue
            if lo is not None and ts < lo:
                continue
            yield rev
            count += 1
            if limit is not None and count >= limit:
                return
        nxt = r.get("cursor")
        if not nxt or nxt == cursor:
            return
        cursor = nxt
        if delay:
            time.sleep(delay)


def _iso(ts) -> str | None:
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat() if ts else None


def flatten(review: dict, appid: int | None = None) -> dict:
    """Flat row (good for CSV) from a raw review dict. Playtimes are converted to hours."""
    a = review.get("author") or {}
    hours = lambda m: round(int(m) / 60, 1) if m is not None else None  # noqa: E731
    return {
        "appid": appid,
        "recommendation_id": review.get("recommendationid"),
        "review_url": (f"https://steamcommunity.com/profiles/{a.get('steamid')}/recommended/{appid}/"
                       if appid and a.get("steamid") else None),
        "language": review.get("language"),
        "voted_up": review.get("voted_up"),
        "review": review.get("review"),
        "created_at": _iso(review.get("timestamp_created")),
        "updated_at": _iso(review.get("timestamp_updated")),
        "votes_up": review.get("votes_up"),
        "votes_funny": review.get("votes_funny"),
        "weighted_vote_score": review.get("weighted_vote_score"),
        "comment_count": review.get("comment_count"),
        "steam_purchase": review.get("steam_purchase"),
        "received_for_free": review.get("received_for_free"),
        "written_during_early_access": review.get("written_during_early_access"),
        "primarily_steam_deck": review.get("primarily_steam_deck"),
        "refunded": review.get("refunded"),
        "author_steamid": a.get("steamid"),
        "author_num_reviews": a.get("num_reviews"),
        "author_playtime_hours": hours(a.get("playtime_forever")),
        "author_playtime_at_review_hours": hours(a.get("playtime_at_review")),
        "author_last_played": _iso(a.get("last_played")),
        "developer_response": review.get("developer_response"),
    }


def parse_app(ref: str) -> int | None:
    """App ID from '1172470' or a store URL like https://store.steampowered.com/app/1172470/..."""
    ref = str(ref).strip()
    if ref.isdigit():
        return int(ref)
    m = re.search(r"/app/(\d+)", ref)
    return int(m.group(1)) if m else None


def resolve_app(ref: str, cc: str = "us") -> tuple[int, str | None]:
    """App ID (and name, when searched) from an ID, a store URL or a game name."""
    app = parse_app(ref)
    if app:
        return app, None
    d = _get_json(STORE_SEARCH, {"term": ref, "cc": cc, "l": "en"})
    items = d.get("items") or []
    if not items:
        raise SteamReviewsError(f"No Steam app found for {ref!r}")
    return int(items[0]["id"]), items[0].get("name")
