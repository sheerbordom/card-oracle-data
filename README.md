# Card Oracle data

Published credit card terms, as two small JSON files that the Card Oracle app downloads.

- [`rotating-categories.json`](rotating-categories.json): quarterly 5% categories of the Chase Freedom Flex and Discover it Cash Back. Both cards require activation.
- [`card-benefits.json`](card-benefits.json): credits and yearly rewards of the Capital One Venture X and Bilt Palladium, with the dates their terms change.

Each entry lists the sources it was checked against. Anything the sources disagree about goes in `unresolved` instead of being published.

Scheduled jobs propose updates, and a GitHub Action validates them before they are published. The files hold only what issuers publish, nothing about any cardholder. Check your issuer's site before relying on them.

Not affiliated with Chase, Discover, Capital One or Bilt.
