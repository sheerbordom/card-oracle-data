import copy
import datetime as dt
import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from validate_benefits import validate  # noqa: E402

TODAY = dt.date(2027, 1, 1)


def make_term(**changes):
    term = {
        "amount": 300, "resets": "anniversary", "expires": "atReset", "fromSecondYear": False,
        "starts": None, "startsOnAnniversary": False, "ends": None, "endsOnAnniversary": False,
        "option": None, "condition": None,
    }
    term.update(changes)
    return term


def make_benefit(*terms, **changes):
    benefit = {
        "id": "travel-credit", "card": "Capital One Venture X", "name": "Travel credit",
        "unit": "USD", "unitValue": 1, "categories": ["Hotels"], "url": None,
        "terms": list(terms) or [make_term()],
        "sources": ["https://www.capitalone.com/a", "https://www.nerdwallet.com/b"],
    }
    benefit.update(changes)
    return benefit


def make_card(**changes):
    card = {"card": "Capital One Venture X", "annualFee": 395, "yearStartHelp": "The day you opened it.", "choice": None}
    card.update(changes)
    return card


def make_choice(**changes):
    choice = {
        "id": "switch", "title": "Your benefits", "detail": "They change on your anniversary.",
        "takesEffect": "2027-01-01", "defaultOption": "new",
        "options": [{"id": "new", "name": "New", "detail": "The new ones"}, {"id": "old", "name": "Old", "detail": "The old ones"}],
    }
    choice.update(changes)
    return choice


def make_feed(*benefits, **changes):
    feed = {"schemaVersion": 1, "updatedAt": "2027-01-01", "cards": [make_card()],
            "benefits": list(benefits) or [make_benefit()], "unresolved": []}
    feed.update(changes)
    return feed


class ValidateBenefitsTests(unittest.TestCase):
    def assertRejected(self, feed, text, published=None):
        errors = validate(feed, published, TODAY)
        self.assertTrue(any(text in e for e in errors), errors)

    def assertAccepted(self, feed, published=None):
        self.assertEqual(validate(feed, published, TODAY), [])

    def test_published_file_is_valid(self):
        data = json.loads((ROOT / "card-benefits.json").read_text())
        self.assertEqual(validate(data), [])
        self.assertEqual(validate(data, copy.deepcopy(data)), [])

    def test_good_feed(self):
        self.assertAccepted(make_feed(), make_feed())

    def test_bad_benefits(self):
        for changes, text in [
            ({"id": "Travel Credit"}, "bad id"),
            ({"card": "Mystery Card"}, "isn't in cards"),
            ({"unit": "bananas"}, "unit must be"),
            ({"unit": "miles"}, "unitValue"),
            ({"categories": ["Pets"]}, "unknown category"),
            ({"url": "http://a.com"}, "url must be"),
            ({"terms": []}, "at least one term"),
            ({"sources": ["https://www.nerdwallet.com/b", "https://thepointsguy.com/c"]}, "issuer's own site"),
            ({"sources": ["https://notcapitalone.com/a", "https://www.nerdwallet.com/b"]}, "issuer's own site"),
            ({"sources": ["https://www.capitalone.com/a", "https://travel.capitalone.com/b"]}, "second source"),
            ({"extra": 1}, "keys must be exactly"),
        ]:
            with self.subTest(changes=changes):
                self.assertRejected(make_feed(make_benefit(**changes)), text)

    def test_bad_terms(self):
        for changes, text in [
            ({"amount": 0}, "amount"),
            ({"amount": True}, "amount"),
            ({"resets": "weekly"}, "resets"),
            ({"expires": "someday"}, "expires"),
            ({"resets": "4YearsAfterUse"}, "needs expires never"),
            ({"starts": "Jan 1"}, "starts"),
            ({"endsOnAnniversary": True}, "needs the ends date"),
            ({"option": "legacy"}, "unknown option"),
            ({"condition": ""}, "condition"),
        ]:
            with self.subTest(changes=changes):
                self.assertRejected(make_feed(make_benefit(make_term(**changes))), text)

    def test_malformed_input_is_reported(self):
        for feed in ([], {}, make_feed(benefits=None), make_feed(benefits=[1]), make_feed(cards=[1]),
                     make_feed(make_benefit(1)), make_feed(unresolved=[1]), make_feed(cards=[make_card(choice=1)])):
            with self.subTest(feed=feed):
                self.assertNotEqual(validate(feed, make_feed(), TODAY), [])

    def test_terms_cannot_overlap(self):
        self.assertRejected(make_feed(make_benefit(make_term(), make_term(amount=400, starts="2027-06-01"))), "overlap")
        self.assertAccepted(make_feed(make_benefit(
            make_term(ends="2027-06-01"), make_term(amount=400, starts="2027-06-01"))))

    def test_options_have_their_own_terms(self):
        cards = [make_card(choice=make_choice())]
        self.assertAccepted(make_feed(make_benefit(make_term(option="new"), make_term(option="old")), cards=cards))
        self.assertRejected(make_feed(make_benefit(make_term(option="new"), make_term()), cards=cards), "overlap")
        self.assertRejected(make_feed(cards=[make_card(choice=make_choice(defaultOption="other"))]), "defaultOption")

    def test_cannot_rewrite_terms_in_effect(self):
        self.assertRejected(make_feed(make_benefit(make_term(amount=250))), "already in effect", make_feed())
        self.assertRejected(make_feed(make_benefit(id="other")), "was removed", make_feed())

    def test_change_is_an_end_and_a_new_term(self):
        changed = make_benefit(
            make_term(ends="2027-03-01", endsOnAnniversary=True),
            make_term(amount=250, starts="2027-03-01", startsOnAnniversary=True))
        self.assertAccepted(make_feed(changed), make_feed())

    def test_change_cannot_be_backdated(self):
        changed = make_benefit(make_term(ends="2026-06-01"), make_term(amount=250, starts="2026-06-01"))
        self.assertRejected(make_feed(changed), "far in the past", make_feed())
        self.assertRejected(make_feed(changed), "isn't in the past", make_feed())

    def test_ended_terms_stay_ended(self):
        published = make_feed(make_benefit(make_term(ends="2026-06-01")))
        self.assertRejected(make_feed(), "already ended", published)

    def test_upcoming_terms_can_be_corrected(self):
        def feed(amount):
            return make_feed(make_benefit(make_term(ends="2027-06-01"), make_term(amount=amount, starts="2027-06-01")))
        self.assertAccepted(feed(250), feed(200))

    def test_cannot_go_back_in_time(self):
        self.assertRejected(make_feed(updatedAt="2026-12-01"), "older than", make_feed())

    def test_cannot_remove_a_choice(self):
        self.assertRejected(make_feed(), "option was removed", make_feed(cards=[make_card(choice=make_choice())]))


if __name__ == "__main__":
    unittest.main()
