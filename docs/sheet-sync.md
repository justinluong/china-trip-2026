# Sheet sync: keeping the shared page up to date

**Status: built and installed (28 Nov 2026).** The contract tests in step 5 are still to come; until then the build's validation and leak check are the gate.

A launchd job on Justin's MacBook checks the group's Google Sheet every 3 hours. When the sheet has changed, it writes a new snapshot, rebuilds the public site and publishes it. Nobody has to remember to do it, and nobody needs Claude open.

It's modelled on the other automations on this laptop: the mac-audit daily scan and the storage sweep. A cheap check runs first, and a locked-down headless Claude starts only when something actually changed.

## What runs, in order

```
launchd (every 3 h)
  └─ scripts/sheet-sync.sh
       1. download the sheet          curl, no login
       3. refresh the work copy       clean checkout of origin/main
       2. fingerprint it              same as last time? log and stop
       4. write the new snapshot      claude -p, locked down
       5. build and check             validate, contract tests, leak check
       6. commit and publish          push main, publish gh-pages
       └─ on any failure: log, macOS notification, publish nothing
```

### 1. Download the sheet

Anyone with the link can view the sheet, so its export URL works without logging in:

```
https://docs.google.com/spreadsheets/d/1TuKz0I8KExRPRkwVv3SV-YIg3FAmcloNIA3ybJ81VaI/export?format=xlsx
```

The .xlsx export holds every tab in one download.

If the sheet is ever made private, this step fails. The job then sends a notification instead of publishing anything stale. To fix it, share the sheet by link again, or switch this step to an authenticated fetch.

### 2. Fingerprint it

`scripts/sheet_to_text.py` reads every tab's cell values, writes them out as plain text, and hashes that text. It runs from the work copy, so step 3 happens first in practice. It doesn't hash the .xlsx file itself, because Google stamps each export with a new timestamp, so the file changes even when the sheet hasn't.

If the hash matches the last successful run, the job logs "no change" and stops. That's almost every run, and it costs nothing.

### 3. Refresh the work copy

The job never builds from `~/dev/china-trip-2026`, where Justin may have half-finished changes. Instead it keeps its own clone, in `~/Library/Application Support/china-trip-sync/repo`. On every run it hard-resets that clone to `origin/main`.

So the only things a sync run can publish are the code already on `main` and a new data file.

### 4. Write the new snapshot

Turning the sheet into calendar events takes judgement: splitting cells into separate ideas and picking sensible times. So this step uses `claude -p`, locked down the same way mac-audit's scheduled run is:

- **Prompt:** `docs/google-sheet.md` is the instruction set. The inputs are the sheet as plain text and the previous snapshot.
- **Tools:** `Read` and `Write` only. `Write` is limited to `data/sheets/` in the work copy.
- **No access to anything else:** `--strict-mcp-config` with no MCP servers, so no connectors, no web, no shell.
- **Model:** Sonnet (`--model sonnet`).
- **Limits:** `--permission-mode dontAsk`, `--no-session-persistence`, a budget cap of $1, and a 15-minute timeout.
- **Output:** a JSON result: `changed`, a one-line `summary` for the commit message, and `notes` for Justin (clashes, cells it couldn't read). Notes trigger a notification and show in `just show-sheet-sync-log`.
- If only parts of the sheet that don't affect the calendar changed, such as the Taobao tab, it writes nothing. The job records the new hash and stops.

It writes `data/sheets/YYYY-MM-DD-HHMM.json`, Sydney time, since the sheet can change more than once a day. The calendar is named "Shared Google Sheet (updated YYYY-MM-DD HH:MM)". It keeps every event id that still refers to the same thing.

### 5. Build and check

Plain scripts, not Claude, decide whether anything ships. In order:

0. `git status` must show exactly one new file, the snapshot. Anything else fails the run. A small check confirms the calendar id, tag and name, and that event ids are unique.
1. `scripts/build.py` validates the data. Malformed events, unknown calendars and bad dates fail the build.
2. **The contract tests run** (see below). Every saved friend link must still open to the same calendar. *Not built yet.*
3. The public build runs its leak check against `private/private.json`. The work copy has no `private/` folder, so the job sets `CHINA_TRIP_PRIVATE` to the real one in `~/dev/china-trip-2026/private/`. With that variable set, a missing file fails the check instead of skipping it.

Any failure stops the run before anything is pushed.

### 6. Commit and publish

The job commits the new snapshot to `main` as "China trip sheet sync", with a message like "Sheet sync 2026-12-03: 2 ideas added, Beijing dates changed", and pushes. Then it runs the same publish step as `just publish-public`, pushing the built site to `gh-pages`.

It records the new hash only after the push succeeds. If the push fails, the next run tries again.

## "Matches the sheet as of ..."

Every successful check, including "no change", writes `sheet-checked.json` (check time and the snapshot it matched, Sydney time) and pushes just that file to `gh-pages`. The site itself isn't rebuilt, and no Claude runs. The app fetches the file when online, keeps it for offline use, and shows the time under "Shared Google Sheet". If the file names a newer snapshot than the app holds, it says to reload. `just publish-public` copies the latest file in, so a manual publish doesn't wipe it. A failed check leaves the old time in place, so a stale time means the job has stopped.

## Not breaking friends' links

Friends' calendars live in their links and on their phones, not in this repo. So a bad code change could break every friend's calendar at once, and nobody would know until they opened the app. Three things prevent that.

1. **The sync job only changes data.** It publishes the code that's already on `main`, never new code.
2. **The contract tests gate every publish.**
   - A set of saved sample links in `tests/links/` covers the prompt's example, an overnight flight with `+1 SYD`, a hotel with no times, unicode titles, a bad line, and a link mangled the way chat apps mangle them.
   - Each comes with the calendar it must produce.
   - The test runs the app's real link reader, which lives in its own file so Node can load it, and fails on any difference.
   - Both the sync job and `just publish-public` run it.
3. **The format is versioned.**
   - `CHINA26 v1`, the `#cal=` link, and the phone storage key `china-trip-2026-my-calendar` are frozen.
   - A future change becomes `CHINA26 v2`, and the app reads it alongside v1, never instead of it.
   - When a new case comes up, add a new test link. Never edit an existing one to make a change pass.

## Files

| Path | What it is |
|---|---|
| `scripts/sheet-sync.sh` | The runner launchd calls |
| `scripts/sheet-sync-prompt.md` | Extra instructions for the headless Claude run, on top of `docs/google-sheet.md` |
| `scripts/sheet_to_text.py` | Turns the .xlsx export into the text that's hashed and read |
| `launchd/local.china-trip.sheet-sync.plist` | Template for the launchd job |
| `~/Library/LaunchAgents/local.china-trip.sheet-sync.plist` | The installed job |
| `~/Library/Application Support/china-trip-sync/` | The installed runner, the work copy, last hash, and the last 30 run folders (sheet, Claude output, build log) |
| `~/Library/Logs/china-trip-sync/sync.log` | One line per run |
| `tests/links/` | Contract test links and their expected calendars (not built yet) |

## Day to day

| Task | Command |
|---|---|
| Install or update the job | `just install-sheet-sync` |
| Run it now | `just run-sheet-sync` |
| See recent runs | `just show-sheet-sync-log` |
| Pause it | `just pause-sheet-sync` |
| Resume it | `just resume-sheet-sync` |
| Remove it | `just uninstall-sheet-sync` |

Install copies `scripts/sheet-sync.sh` into the job's folder, so the job never runs a half-edited script from `~/dev`. After changing the script, push it and run `just install-sheet-sync` again.

Sync commits land on `origin/main`, so pull before working in `~/dev/china-trip-2026`.

The job runs only while the MacBook is on and logged in. A run missed while the lid is shut happens the next time the Mac wakes.

## During the trip

The job keeps running on the MacBook at home only if the MacBook stays on at home. If it travels in a backpack, the job runs whenever it's awake and online.

The headless Claude step needs a connection that reaches Anthropic. From inside China that means a working VPN. Claude can't be used in China, so before leaving, decide whether to pause the job for the trip or leave it on a Mac that stays in Sydney.
