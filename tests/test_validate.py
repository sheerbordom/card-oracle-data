import copy
import datetime as dt
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from validate import validate  # noqa: E402

TODAY = dt.date(2027, 1, 1)


def make_entry(**changes):
    entry = {
        "card": "Chase Freedom Flex", "year": 2027, "quarter": 1,
        "bonusPercent": 5, "spendCap": 1500,
        "activationOpens": "2026-12-15", "activationDeadline": None,
        "bonuses": [{"label": "Grocery Stores", "category": "Groceries"}],
        "sources": ["https://chase.com/a", "https://www.nerdwallet.com/b"],
    }
    entry.update(changes)
    return entry


def make_feed(*entries, **changes):
    feed = {"schemaVersion": 1, "updatedAt": "2027-01-01",
            "quarters": list(entries) or [make_entry()], "unresolved": []}
    feed.update(changes)
    return feed


class ValidateTests(unittest.TestCase):
    def assertRejected(self, feed, text, published=None):
        errors = validate(feed, published, TODAY)
        self.assertTrue(any(text in e for e in errors), errors)

    def test_published_file_is_valid(self):
        data = json.loads((ROOT / "rotating-categories.json").read_text())
        self.assertEqual(validate(data), [])

    def test_good_feed(self):
        self.assertEqual(validate(make_feed(), make_feed(), TODAY), [])

    def test_bad_entries(self):
        for changes, text in [
            ({"card": "Mystery Card"}, "unknown card"),
            ({"quarter": 5}, "bad quarter"),
            ({"quarter": True}, "bad quarter"),
            ({"year": 2035}, "bad year"),
            ({"bonusPercent": 50}, "bonusPercent"),
            ({"spendCap": 0}, "spendCap"),
            ({"activationOpens": "Dec 15"}, "activationOpens"),
            ({"bonuses": []}, "bonuses"),
            ({"bonuses": [{"label": "Pets", "category": "Pets"}]}, "unknown category"),
            ({"sources": ["https://www.chase.com/a", "https://chase.com/b"]}, "two different sites"),
            ({"sources": ["http://a.com", "https://b.com"]}, "bad source"),
            ({"extra": 1}, "keys must be exactly"),
        ]:
            with self.subTest(changes=changes):
                self.assertRejected(make_feed(make_entry(**changes)), text)

    def test_duplicates_and_empty(self):
        self.assertRejected(make_feed(make_entry(), make_entry()), "duplicate")
        self.assertRejected(make_feed(quarters=[]), "non-empty")

    def test_cannot_drop_current_or_future_quarter(self):
        published = make_feed(make_entry(), make_entry(quarter=2))
        self.assertRejected(make_feed(make_entry()), "was removed", published)

    def test_can_drop_past_quarter(self):
        published = make_feed(make_entry(year=2026, quarter=4), make_entry())
        self.assertEqual(validate(make_feed(), published, TODAY), [])

    def test_cannot_go_back_in_time(self):
        older = copy.deepcopy(make_feed(updatedAt="2026-12-01"))
        self.assertRejected(older, "older than", make_feed())

    def test_unresolved(self):
        item = {"card": "Discover it Cash Back", "year": 2027, "quarter": 2, "reason": "Sources disagree"}
        self.assertEqual(validate(make_feed(unresolved=[item]), None, TODAY), [])
        clash = dict(item, card="Chase Freedom Flex", quarter=1)
        self.assertRejected(make_feed(unresolved=[clash]), "also published")


if __name__ == "__main__":
    unittest.main()
