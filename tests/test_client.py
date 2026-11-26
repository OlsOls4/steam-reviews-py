import json
import os
import unittest
from datetime import datetime, timezone
from unittest import mock

from steam_reviews import client


def page(ids, cursor, base_ts=1_800_000_000):
    return {"reviews": [{"recommendationid": str(i), "timestamp_created": base_ts - i * 100,
                         "timestamp_updated": base_ts - i * 100, "voted_up": True, "review": f"r{i}",
                         "language": "english", "author": {"steamid": "7656", "playtime_forever": 120}}
                        for i in ids], "cursor": cursor}


class OfflineTests(unittest.TestCase):
    def test_parse_app(self):
        self.assertEqual(client.parse_app("1172470"), 1172470)
        self.assertEqual(client.parse_app("https://store.steampowered.com/app/570/Dota_2/"), 570)
        self.assertIsNone(client.parse_app("Apex Legends"))

    def test_request_body_uses_enums_and_input_json(self):
        calls = []

        def fake(url, params, **kw):
            calls.append(json.loads(params["input_json"]))
            return {"response": page([1, 2], "END")}

        with mock.patch.object(client, "_get_json", side_effect=fake):
            list(client.iter_reviews(10, languages=["english", "german"], sort="helpful",
                                     review_type="negative", purchase_type="steam", delay=0))
        b = calls[0]
        self.assertEqual((b["filter"], b["review_type"], b["purchase_type"]), (0, 2, 0))
        self.assertEqual(b["languages"], ["english", "german"])
        self.assertEqual(b["cursor"], "*")
        self.assertEqual(b["day_range"], 0)

    def test_paging_dedupes_and_stops_on_repeat(self):
        pages = [page([1, 2], "c1"), page([2, 3], "c2"), page([3], "c3")]
        with mock.patch.object(client, "fetch_page", side_effect=pages):
            ids = [r["recommendationid"] for r in client.iter_reviews(1, delay=0)]
        self.assertEqual(ids, ["1", "2", "3"])

    def test_limit_and_since(self):
        with mock.patch.object(client, "fetch_page", side_effect=[page(range(1, 6), "c1"), page(range(6, 11), "c2")]):
            self.assertEqual(len(list(client.iter_reviews(1, limit=7, delay=0))), 7)
        since = datetime.fromtimestamp(1_800_000_000 - 350, tz=timezone.utc)
        with mock.patch.object(client, "fetch_page", side_effect=[page(range(1, 6), "c1")]):
            self.assertEqual([r["recommendationid"] for r in client.iter_reviews(1, since=since, delay=0)],
                             ["1", "2", "3"])

    def test_flatten(self):
        row = client.flatten(page([1], "x")["reviews"][0], 570)
        self.assertEqual(row["author_playtime_hours"], 2.0)
        self.assertTrue(row["created_at"].endswith("+00:00"))
        self.assertIn("/recommended/570/", row["review_url"])

    def test_bad_enum(self):
        with self.assertRaises(ValueError):
            next(client.iter_reviews(1, sort="newest"))


@unittest.skipUnless(os.environ.get("STEAM_LIVE"), "set STEAM_LIVE=1 to hit the real API")
class LiveTests(unittest.TestCase):
    def test_apex_three_pages(self):
        revs = list(client.iter_reviews(1172470, limit=250, delay=0.5))
        self.assertEqual(len(revs), 250)
        self.assertEqual(len({r["recommendationid"] for r in revs}), 250)

    def test_summary(self):
        qs = client.query_summary(570, languages=["english"])
        self.assertGreater(qs["total_reviews"], 1000)


if __name__ == "__main__":
    unittest.main()
