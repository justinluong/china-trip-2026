# China Trip 2026

An offline trip planner for the December 2026 China trip. One static page that
installs to a phone's home screen and runs with no connection. Nobody can use
Claude during the trip, so everything must work without a server or an API.

## Two builds

- `dist/public` is the sanitised site for friends. It is the only thing published.
- `dist/private` adds a Bookings tab from `private/private.json`. It never leaves this Mac
  unless Justin decides how to get it onto his phone.

## Privacy rules

- Booking numbers, PINs, PNRs, ticket numbers, full names, costs and email addresses go in
  `private/private.json` only. That folder is gitignored.
- `data/trip.json` is committed and published. Treat every word in it as public.
- The repo is public on GitHub. Never commit anything from `private/`.
- Publishing goes through `just publish`, which builds BOTH copies (public at /, encrypted private copy at /private/), runs the leak check and the vault decrypt check, and pushes them together. Always publish both unless Justin says otherwise. See docs/encrypted-copy.md.
  Do not push `dist/` by hand.

## Saved state

- Picks, ticks and notes live in the phone's localStorage and IndexedDB, keyed by the ids in
  `data/trip.json`.
- Do not rename an existing `id` once people have installed the app. Their picks would vanish.
  Add new ids instead.
- State is tied to the site address. Changing the host or path loses everyone's picks.

## Constraints

- No external requests: no web fonts, CDNs or analytics. Many are blocked in mainland China.
- Keep the app a single HTML file plus the service worker, manifest and icons.
- The source of truth for bookings is the Obsidian vault, in
  `01 Projects/China Trip 2026/Bookings`. Update `data/trip.json` and `private/private.json`
  when a booking changes there.

## Justfile conventions

- Recipe names start with a verb.
- Recipes are grouped with `[group('name')]`.

## Group Google Sheet

The group's shared sheet is a second calendar, built from dated snapshots in `data/sheets/`. Read `docs/google-sheet.md` before taking a new snapshot or changing how sheet rows become events. Untimed sheet items are ideas: placed at a likely time and clearly marked "not locked in".

## Personal calendars

Each friend can add one calendar of their own, written by their chatbot and carried in a link (`#cal=`, format `CHINA26 v1`). Read `docs/calendar-format.md` before changing `app/prompt.md` or the parser (`parseCal` in `app/index.html`). They must change together, and old links must keep working.
