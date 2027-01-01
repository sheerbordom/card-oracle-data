#!/usr/bin/env python3
"""Print the Venture X page's fine print, which is in its scripts and not in the visible text.

usage: curl -sL -A "Mozilla/5.0" https://www.capitalone.com/credit-cards/venture-x/ | footnotes.py
"""
import html
import re
import sys

KEYWORDS = re.compile(r"travel credit|anniversary|global entry|tsa pre|every (4|four) years|experience credit", re.I)


def footnotes(page):
    """The distinct rich-text blocks in the page's data that mention a credit."""
    found = []
    for raw in re.findall(r'"value":"((?:[^"\\]|\\.)*)"', page):
        text = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m.group(1), 16)), raw).replace('\\"', '"')
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", text))).strip()
        # Templates for other cards contain placeholders
        if len(text) > 80 and "${" not in text and KEYWORDS.search(text) and text not in found:
            found.append(text)
    return found


if __name__ == "__main__":
    notes = footnotes(sys.stdin.read())
    print("\n\n".join(notes) if notes else "NO FOOTNOTES FOUND. The page has changed, so read its source another way.")
    sys.exit(0 if notes else 1)
