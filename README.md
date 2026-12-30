# Selenic Chronicle reader

The public web page for Selenic Chronicle, a reader for VIGOR's research notes on the Voynich manuscript. It's a single static `index.html` served by GitHub Pages. It has no build step.

Free folio previews are part of the page. Everything else comes from the Selenic Chronicle API (`selenic-chronicle-api`, private), whose address is `SELENIC_API_BASE` near the top of the page's script:

| Feature | API |
| --- | --- |
| Sign in with an emailed link | `POST /api/v1/auth/request-link`, `POST /api/v1/auth/session` |
| Subscription status | `GET /api/v1/entitlements/me` |
| Subscriber notes for each folio | `GET /api/v1/content/folios/{id}/notes` |
| Subscribe (Paddle Checkout) and Manage subscription | `GET /api/v1/billing/config`, `POST /api/v1/billing/portal` |
| The Hand (`hand.html`, approved contributors only; not linked from other pages) | `/api/v1/hand…` |
| Download my data and Delete account | `GET /api/v1/account/export`, `POST /api/v1/account/delete` |

**Paid content must never be added to this page or this repository.** The page is public, and so is its git history.

## Editing

- Open `index.html` in a browser to preview it. Without the API, signing in falls back to the free tier.
- `terms.html`, `privacy.html`, `refunds.html` and `prize.html` (Voynich Decipherment Prize rules) are the legal pages. They're linked from the page footer and are required for Paddle's website approval.
- `prize/YYYY-MM.json` are the monthly prize records. Never edit a published one: add the next, with the previous file's SHA-256 inside it, and list it on `prize.html`. The checks compare them.
- `accessibility.html` is the accessibility statement. Keep it true: update it when a problem is fixed or found.
- `robots.txt` and `sitemap.xml` guide search engines. Add a new public page to the sitemap and give it a canonical link to its `africabusinessagent-prog.github.io` address.
- The page loads Paddle.js only when the API reports billing is configured.
- `africabusinessagent-prog.github.io` and `selenic-chronicle-web` hold identical copies of this site. Make each change in both until one is retired.

## Checks

Every pull request and every push to `main` runs `ci/check_site.py` (`.github/workflows/site-checks.yml`). It fails if:

- the paid subscriber notes, or the `proFindings` and `proOverview` keys that once held them, appear in a page;
- an inline script has a syntax error;
- a script looks up an element id the page doesn't have, or an id is used twice;
- a local link, image or `#anchor` points at nothing;
- the API base URL isn't https.
- any file in the repo looks like part of the private engine or a secret: reader or other code outside `ci/`, Chart 43 data, LockT/VGL1/VCT material, models, databases, archives or keys. These belong only in the private repos and on the server.

Run it locally with `python3 ci/check_site.py .` (needs Python 3 and Node.js). On pushes to `main`, the workflow also warns if the pages differ from the twin repo's `main`.
