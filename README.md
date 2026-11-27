# China Trip 2026

Offline trip planner for the China trip, 12 December 2026 to 2 January 2027.

It is one static page. Open it once, add it to the home screen, and it works with
no connection. Picks, ticks and notes are saved on the phone.

## Use

```sh
just install          # one-time: dev tools
just serve-public     # preview the sanitised site at http://localhost:8026
just serve-private    # preview the full copy with booking details
just publish-public   # push the sanitised site to GitHub Pages
```

First publish:

```sh
just create-github-repo
just publish-public
just enable-github-pages
just show-site-url
```

## Layout

| Path | What it is |
|---|---|
| `data/trip.json` | The itinerary. Public. |
| `private/private.json` | Booking references and PINs. Gitignored. |
| `app/` | The page, service worker, manifest and icons. |
| `scripts/build.py` | Inlines the data into the page and checks the public build for leaks. |
| `dist/` | Build output. Gitignored. |

## On the phone

1. Open the site in Safari.
2. Tap Share, then Add to Home Screen.
3. Open it from the home screen once while online.
4. Make picks in the installed copy. Safari and the installed copy keep separate saved state.

Back up from My plan with "Copy full backup". Paste the code into Notes. Paste it back
in to restore. "Copy my plan to share" makes a code friends can paste into their copy.
