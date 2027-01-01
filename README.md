# Card Oracle data

Quarterly 5% categories for credit cards with rotating bonuses, as a small JSON file: [`rotating-categories.json`](rotating-categories.json).

It covers the Chase Freedom Flex and Discover it Cash Back. Each entry lists the sources it was checked against. Entries whose sources disagree go in `unresolved` instead of being published.

A scheduled job proposes updates around each quarter, and a GitHub Action validates them before they are published. Check your issuer's site before relying on this, and remember that both cards require activation.

Not affiliated with Chase or Discover.
