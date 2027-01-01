#!/usr/bin/env python3
"""Validate card-benefits.json.

usage: validate_benefits.py CANDIDATE [--against PUBLISHED]

With --against, also refuses a candidate that removes a benefit or rewrites terms
that are already in effect. Those can only be given an end date, because the app
works out what people used in the past from them.
"""
import argparse
import datetime as dt
import json
import re
import sys
from urllib.parse import urlparse

from validate import CATEGORIES, is_number, parse_date

# The cards the app knows, and the sites where their issuers publish terms.
ISSUER_SITES = {
    "Capital One Venture X": {"capitalone.com"},
    "Bilt Palladium": {"bilt.com", "biltrewards.com"},
}
UNIT_VALUES = {"USD": (1, 1), "miles": (0.005, 0.02), "points": (0.005, 0.02)}
RESETS = {"monthly", "quarterly", "halfYearly", "yearly", "anniversary", "4YearsAfterUse"}
EXPIRES = {"atReset", "after12Months", "never"}
TOP_KEYS = {"schemaVersion", "updatedAt", "cards", "benefits", "unresolved"}
CARD_KEYS = {"card", "annualFee", "yearStartHelp", "choice"}
CHOICE_KEYS = {"id", "title", "detail", "takesEffect", "defaultOption", "options"}
BENEFIT_KEYS = {"id", "card", "name", "unit", "unitValue", "categories", "url", "terms", "sources"}
TERM_KEYS = {
    "amount", "resets", "expires", "fromSecondYear", "starts", "startsOnAnniversary",
    "ends", "endsOnAnniversary", "option", "condition",
}
# How late a change can be picked up, since the job runs once a month.
GRACE = dt.timedelta(days=45)


def is_text(value, low, high):
    return isinstance(value, str) and low <= len(value.strip()) <= high


def is_id(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", value) is not None


def is_url(value):
    parsed = urlparse(value) if isinstance(value, str) else None
    return parsed is not None and parsed.scheme == "https" and bool(parsed.hostname)


def on_site(url, sites):
    host = urlparse(url).hostname
    return any(host == site or host.endswith("." + site) for site in sites)


def as_list(value, where, errors):
    if isinstance(value, list):
        return value
    errors.append(f"{where} must be a list")
    return []


def check_choice(choice, where, errors):
    """Check a card's choice and return its option IDs."""
    if choice is None:
        return set()
    if not isinstance(choice, dict) or set(choice) != CHOICE_KEYS:
        errors.append(f"{where}: choice must be null or have exactly {sorted(CHOICE_KEYS)}")
        return set()
    if not is_id(choice["id"]):
        errors.append(f"{where}: bad choice id {choice['id']!r}")
    if not is_text(choice["title"], 3, 40) or not is_text(choice["detail"], 10, 300):
        errors.append(f"{where}: choice needs a title (3 to 40) and detail (10 to 300 characters)")
    if parse_date(choice["takesEffect"]) is None:
        errors.append(f"{where}: takesEffect must be YYYY-MM-DD")
    options = []
    for option in as_list(choice["options"], f"{where}: options", errors):
        if not isinstance(option, dict) or set(option) != {"id", "name", "detail"}:
            errors.append(f"{where}: each option needs exactly id, name and detail")
            continue
        if not is_id(option["id"]) or not is_text(option["name"], 2, 40) or not is_text(option["detail"], 5, 200):
            errors.append(f"{where}: bad option {option['id']!r}")
            continue
        options.append(option["id"])
    if len(options) < 2 or len(options) != len(set(options)):
        errors.append(f"{where}: a choice needs at least 2 different options")
    if choice["defaultOption"] not in options:
        errors.append(f"{where}: defaultOption isn't one of the options")
    return set(options)


def check_term(term, where, unit, options, errors):
    if not isinstance(term, dict) or set(term) != TERM_KEYS:
        errors.append(f"{where}: keys must be exactly {sorted(TERM_KEYS)}")
        return False
    before = len(errors)
    limit = 2000 if unit == "USD" else 200000
    if not is_number(term["amount"]) or not 0 < term["amount"] <= limit:
        errors.append(f"{where}: amount must be between 0 and {limit}")
    if term["resets"] not in RESETS:
        errors.append(f"{where}: resets must be one of {sorted(RESETS)}")
    if term["expires"] not in EXPIRES:
        errors.append(f"{where}: expires must be one of {sorted(EXPIRES)}")
    if term["resets"] == "4YearsAfterUse" and term["expires"] != "never":
        errors.append(f"{where}: 4YearsAfterUse needs expires never")
    for field in ("fromSecondYear", "startsOnAnniversary", "endsOnAnniversary"):
        if not isinstance(term[field], bool):
            errors.append(f"{where}: {field} must be true or false")
    for field in ("starts", "ends"):
        if term[field] is not None and parse_date(term[field]) is None:
            errors.append(f"{where}: {field} must be null or YYYY-MM-DD")
        if term[field] is None and term[f"{field}OnAnniversary"] is True:
            errors.append(f"{where}: {field}OnAnniversary needs the {field} date")
    if term["option"] is not None and term["option"] not in options:
        errors.append(f"{where}: unknown option {term['option']!r}")
    if term["condition"] is not None and not is_text(term["condition"], 3, 120):
        errors.append(f"{where}: condition must be null or 3 to 120 characters")
    return len(errors) == before


def check_timeline(terms, options, where, errors):
    """For each option, at most one term can apply at a time."""
    for option in options or {None}:
        track = [t for t in terms if t["option"] in (None, option)]
        track.sort(key=lambda t: t["starts"] or "")
        for earlier, later in zip(track, track[1:]):
            # The dates only compare if both follow the anniversary, or neither does
            if earlier["ends"] is None or later["starts"] is None or later["starts"] < earlier["ends"] \
                    or later["startsOnAnniversary"] != earlier["endsOnAnniversary"]:
                errors.append(f"{where}: terms overlap" + (f" for option {option!r}" if option else ""))


def check_history(new, old, where, errors, today):
    """Terms in effect can only be given an end, and new terms can't start in the past."""
    def identity(term):
        return json.dumps({k: v for k, v in term.items() if k not in ("ends", "endsOnAnniversary")}, sort_keys=True)

    def has_started(term):
        return term["starts"] is None or parse_date(term["starts"]) <= today

    def is_recent(value):
        return parse_date(value) >= today - GRACE

    if new["card"] != old["card"] or new["unit"] != old["unit"]:
        errors.append(f"{where}: card and unit can't change")
    candidates = {identity(t): t for t in new["terms"]}
    for term in filter(has_started, old["terms"]):
        match = candidates.get(identity(term))
        if match is None:
            errors.append(f"{where}: terms already in effect were changed or removed")
            continue
        old_end = (term["ends"], term["endsOnAnniversary"])
        new_end = (match["ends"], match["endsOnAnniversary"])
        if new_end != old_end:
            if term["ends"] and not is_recent(term["ends"]):
                errors.append(f"{where}: terms that already ended can't get another end date")
            elif match["ends"] and not is_recent(match["ends"]):
                errors.append(f"{where}: an end date can't be set that far in the past")
    known = {identity(t) for t in old["terms"]}
    for term in new["terms"]:
        if identity(term) not in known and (term["starts"] is None or not is_recent(term["starts"])):
            errors.append(f"{where}: new terms need a start date that isn't in the past")


def validate(data, published=None, today=None):
    today = today or dt.datetime.now(dt.timezone.utc).date()
    errors = []
    if not isinstance(data, dict):
        return ["top level must be an object"]
    if set(data) != TOP_KEYS:
        return [f"top-level keys must be exactly {sorted(TOP_KEYS)}"]
    if data["schemaVersion"] != 1:
        errors.append("schemaVersion must be 1")
    updated = parse_date(data["updatedAt"])
    if updated is None:
        errors.append("updatedAt must be YYYY-MM-DD")
    elif updated > today + dt.timedelta(days=1):
        errors.append("updatedAt is in the future")

    options = {}
    for index, card in enumerate(as_list(data["cards"], "cards", errors)):
        where = f"cards[{index}]"
        if not isinstance(card, dict) or set(card) != CARD_KEYS:
            errors.append(f"{where}: keys must be exactly {sorted(CARD_KEYS)}")
            continue
        if card["card"] not in ISSUER_SITES:
            errors.append(f"{where}: unknown card {card['card']!r}")
            continue
        if card["card"] in options:
            errors.append(f"{where}: duplicate card")
        if not is_number(card["annualFee"]) or not 0 <= card["annualFee"] <= 1500:
            errors.append(f"{where}: annualFee must be between 0 and 1500")
        if not is_text(card["yearStartHelp"], 10, 250):
            errors.append(f"{where}: yearStartHelp must be 10 to 250 characters")
        options[card["card"]] = check_choice(card["choice"], where, errors)

    valid = {}
    benefits = as_list(data["benefits"], "benefits", errors)
    if not benefits:
        errors.append("benefits must not be empty")
    for index, benefit in enumerate(benefits):
        where = f"benefits[{index}]"
        if not isinstance(benefit, dict) or set(benefit) != BENEFIT_KEYS:
            errors.append(f"{where}: keys must be exactly {sorted(BENEFIT_KEYS)}")
            continue
        before = len(errors)
        if not is_id(benefit["id"]):
            errors.append(f"{where}: bad id {benefit['id']!r}")
            continue
        where = benefit["id"]
        if where in valid:
            errors.append(f"{where}: duplicate id")
        card = benefit["card"]
        if card not in options:
            errors.append(f"{where}: {card!r} isn't in cards")
            continue
        if not is_text(benefit["name"], 2, 40):
            errors.append(f"{where}: name must be 2 to 40 characters")
        low, high = UNIT_VALUES.get(benefit["unit"], (None, None))
        if low is None:
            errors.append(f"{where}: unit must be one of {sorted(UNIT_VALUES)}")
        elif not is_number(benefit["unitValue"]) or not low <= benefit["unitValue"] <= high:
            errors.append(f"{where}: unitValue must be between {low} and {high}")
        for category in as_list(benefit["categories"], f"{where}: categories", errors):
            if category not in CATEGORIES - {"Other"}:
                errors.append(f"{where}: unknown category {category!r}")
        if benefit["url"] is not None and not is_url(benefit["url"]):
            errors.append(f"{where}: url must be null or https")

        terms = as_list(benefit["terms"], f"{where}: terms", errors)
        if not terms:
            errors.append(f"{where}: needs at least one term")
        checked = [check_term(t, f"{where} terms[{i}]", benefit["unit"], options[card], errors) for i, t in enumerate(terms)]
        if all(checked):
            check_timeline(terms, options[card], where, errors)

        sources = as_list(benefit["sources"], f"{where}: sources", errors)
        for url in sources:
            if not is_url(url):
                errors.append(f"{where}: bad source URL {url!r}")
        sources = [url for url in sources if is_url(url)]
        if not any(on_site(url, ISSUER_SITES[card]) for url in sources):
            errors.append(f"{where}: needs a source on the issuer's own site")
        if all(on_site(url, ISSUER_SITES[card]) for url in sources):
            errors.append(f"{where}: needs a second source on another site")
        if len(errors) == before:
            valid[where] = benefit

    for index, entry in enumerate(as_list(data["unresolved"], "unresolved", errors)):
        where = f"unresolved[{index}]"
        if not isinstance(entry, dict) or set(entry) != {"card", "name", "reason"}:
            errors.append(f"{where}: needs exactly card, name and reason")
        elif entry["card"] not in ISSUER_SITES or not is_text(entry["name"], 2, 40) or not is_text(entry["reason"], 5, 200):
            errors.append(f"{where}: bad card, name (2 to 40) or reason (5 to 200 characters)")

    if published:
        old_updated = parse_date(published.get("updatedAt"))
        if updated and old_updated and updated < old_updated:
            errors.append("updatedAt is older than the published file")
        ids = {b.get("id") for b in benefits if isinstance(b, dict)}
        for card in published["cards"]:
            if card["card"] not in options:
                errors.append(f"published card was removed: {card['card']}")
            elif card["choice"] and not {o["id"] for o in card["choice"]["options"]} <= options[card["card"]]:
                errors.append(f"{card['card']}: a published choice or option was removed")
        for old in published["benefits"]:
            if old["id"] not in ids:
                errors.append(f"published benefit was removed: {old['id']}")
            elif old["id"] in valid:
                check_history(valid[old["id"]], old, old["id"], errors, today)
    return errors


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate")
    parser.add_argument("--against")
    args = parser.parse_args()
    try:
        with open(args.candidate, encoding="utf-8") as handle:
            data = json.load(handle)
        published = None
        if args.against:
            with open(args.against, encoding="utf-8") as handle:
                published = json.load(handle)
    except (OSError, ValueError) as error:
        print(f"ERROR {error}")
        return 1
    errors = validate(data, published)
    for error in errors:
        print(f"ERROR {error}")
    print("INVALID" if errors else "OK")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
