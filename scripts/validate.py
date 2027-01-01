#!/usr/bin/env python3
"""Validate rotating-categories.json.

usage: validate.py CANDIDATE [--against PUBLISHED]

With --against, also refuses a candidate that drops a current or future quarter
that is already published, or that moves updatedAt backwards.
"""
import argparse
import datetime as dt
import json
import sys
from urllib.parse import urlparse

CARDS = {"Chase Freedom Flex", "Discover it Cash Back"}
# Names the app understands. "Other" shows up in the app's calendar but never
# changes a recommendation.
CATEGORIES = {
    "Groceries", "Restaurants", "Gas", "Travel", "Hotels", "Flights",
    "Online Shopping", "Streaming", "Drugstores", "Home Improvement",
    "Department Stores", "Transit", "Wholesale Clubs", "Entertainment", "Other",
}
TOP_KEYS = {"schemaVersion", "updatedAt", "quarters", "unresolved"}
QUARTER_KEYS = {
    "card", "year", "quarter", "bonusPercent", "spendCap",
    "activationOpens", "activationDeadline", "bonuses", "sources",
}


def parse_date(value):
    try:
        return dt.date.fromisoformat(value) if isinstance(value, str) and len(value) == 10 else None
    except ValueError:
        return None


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


def check_slot(entry, where, errors, today):
    """Check card/year/quarter and return them as a key, or None."""
    ok = True
    if entry.get("card") not in CARDS:
        errors.append(f"{where}: unknown card {entry.get('card')!r}")
        ok = False
    if not is_int(entry.get("year")) or not 2026 <= entry["year"] <= today.year + 1:
        errors.append(f"{where}: bad year {entry.get('year')!r}")
        ok = False
    if not is_int(entry.get("quarter")) or entry["quarter"] not in (1, 2, 3, 4):
        errors.append(f"{where}: bad quarter {entry.get('quarter')!r}")
        ok = False
    return (entry["card"], entry["year"], entry["quarter"]) if ok else None


def validate(data, published=None, today=None):
    today = today or dt.datetime.now(dt.timezone.utc).date()
    errors = []
    if not isinstance(data, dict):
        return ["top level must be an object"]
    if set(data) != TOP_KEYS:
        errors.append(f"top-level keys must be exactly {sorted(TOP_KEYS)}")
    if data.get("schemaVersion") != 1:
        errors.append("schemaVersion must be 1")
    updated = parse_date(data.get("updatedAt"))
    if updated is None:
        errors.append("updatedAt must be YYYY-MM-DD")
    elif updated > today + dt.timedelta(days=1):
        errors.append("updatedAt is in the future")

    quarters = data.get("quarters")
    if not isinstance(quarters, list) or not quarters:
        return errors + ["quarters must be a non-empty list"]

    seen = set()
    for index, entry in enumerate(quarters):
        where = f"quarters[{index}]"
        if not isinstance(entry, dict):
            errors.append(f"{where}: must be an object")
            continue
        if set(entry) != QUARTER_KEYS:
            errors.append(f"{where}: keys must be exactly {sorted(QUARTER_KEYS)}")
        key = check_slot(entry, where, errors, today)
        if key in seen:
            errors.append(f"{where}: duplicate entry for {key}")
        if key:
            seen.add(key)
        if not is_number(entry.get("bonusPercent")) or not 1 < entry["bonusPercent"] <= 10:
            errors.append(f"{where}: bonusPercent must be between 1 and 10")
        cap = entry.get("spendCap")
        if cap is not None and (not is_number(cap) or not 0 < cap <= 10000):
            errors.append(f"{where}: spendCap must be null or between 0 and 10000")
        for field in ("activationOpens", "activationDeadline"):
            if entry.get(field) is not None and parse_date(entry[field]) is None:
                errors.append(f"{where}: {field} must be null or YYYY-MM-DD")

        bonuses = entry.get("bonuses")
        if not isinstance(bonuses, list) or not 1 <= len(bonuses) <= 10:
            errors.append(f"{where}: needs 1 to 10 bonuses")
            bonuses = []
        for bonus in bonuses:
            if not isinstance(bonus, dict) or set(bonus) != {"label", "category"}:
                errors.append(f"{where}: each bonus needs exactly label and category")
                continue
            label = bonus["label"]
            if not isinstance(label, str) or not 2 <= len(label.strip()) <= 80:
                errors.append(f"{where}: bonus label must be 2 to 80 characters")
            if bonus["category"] not in CATEGORIES:
                errors.append(f"{where}: unknown category {bonus['category']!r}")

        sources = entry.get("sources")
        hosts = set()
        for url in sources if isinstance(sources, list) else []:
            parsed = urlparse(url) if isinstance(url, str) else None
            if parsed is None or parsed.scheme != "https" or not parsed.hostname:
                errors.append(f"{where}: bad source URL {url!r}")
            else:
                hosts.add(parsed.hostname.removeprefix("www."))
        if len(hosts) < 2:
            errors.append(f"{where}: needs sources from two different sites")

    unresolved = data.get("unresolved")
    if not isinstance(unresolved, list):
        errors.append("unresolved must be a list")
        unresolved = []
    for index, entry in enumerate(unresolved):
        where = f"unresolved[{index}]"
        if not isinstance(entry, dict) or set(entry) != {"card", "year", "quarter", "reason"}:
            errors.append(f"{where}: needs exactly card, year, quarter and reason")
            continue
        key = check_slot(entry, where, errors, today)
        if key in seen:
            errors.append(f"{where}: {key} is also published")
        if not isinstance(entry["reason"], str) or not 5 <= len(entry["reason"].strip()) <= 200:
            errors.append(f"{where}: reason must be 5 to 200 characters")

    if published:
        old_updated = parse_date(published.get("updatedAt"))
        if updated and old_updated and updated < old_updated:
            errors.append("updatedAt is older than the published file")
        now = (today.year, (today.month - 1) // 3 + 1)
        for entry in published.get("quarters", []):
            if (entry["year"], entry["quarter"]) >= now:
                key = (entry["card"], entry["year"], entry["quarter"])
                if key not in seen:
                    errors.append(f"published entry was removed: {key}")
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
