#!/bin/bash
# Sheet sync: launchd runs this every 3 hours. See docs/sheet-sync.md.
#   1. download the group sheet and turn it into text
#   2. stop if the text is the same as last successful run
#   3. hard-reset a separate clone to origin/main
#   4. a locked-down headless Claude (Sonnet) writes data/sheets/<new>.json
#   5. plain scripts check it: only that file changed, valid JSON, build + leak check
#   6. commit, push main, publish gh-pages; record the hash only after all that works
# Any failure: log it, show a macOS notification, publish nothing.
# Usage: sheet-sync.sh [--force]   (--force skips the "unchanged" check)
set -uo pipefail

SHEET_ID="1TuKz0I8KExRPRkwVv3SV-YIg3FAmcloNIA3ybJ81VaI"
REMOTE="https://github.com/justinluong/china-trip-2026.git"
SOURCE_REPO="$HOME/dev/china-trip-2026"
export CHINA_TRIP_PRIVATE="$SOURCE_REPO/private/private.json"
STATE="$HOME/Library/Application Support/china-trip-sync"
WORK="$STATE/repo"
LOG_DIR="$HOME/Library/Logs/china-trip-sync"
LOG="$LOG_DIR/sync.log"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export TZ="Australia/Sydney"

FORCE=0
[ "${1:-}" = "--force" ] && FORCE=1
mkdir -p "$STATE/runs" "$LOG_DIR"

log() { echo "$(date '+%F %T') $*" >> "$LOG"; }
fail() {
  log "FAILED: $*"
  osascript -e "display notification \"$*\" with title \"China trip sheet sync failed\" subtitle \"Nothing was published. Log: ~/Library/Logs/china-trip-sync\"" >/dev/null 2>&1
  exit 1
}

# After every successful check, publish sheet-checked.json next to the site, so the app can
# say "Matches the sheet as of <time>" even when nothing changed. Only this one file is
# pushed to gh-pages; the site itself is untouched. just publish carries it over.
mark_checked() {
  local snap pages="$STATE/pages"
  snap=$(basename "$(ls -1 "$WORK"/data/sheets/*.json | sort | tail -1)" .json)
  printf '{"checked":"%s","snapshot":"%s"}\n' "$NICE" "$snap" > "$STATE/sheet-checked.json"
  if [ ! -d "$pages/.git" ]; then
    git clone -q --depth 1 -b gh-pages "$REMOTE" "$pages" || fail "couldn't clone gh-pages for the checked time"
  fi
  ( cd "$pages" && git fetch -q --depth 1 origin gh-pages && git reset -q --hard origin/gh-pages \
    && cp "$STATE/sheet-checked.json" sheet-checked.json && git add sheet-checked.json \
    && { git diff --cached --quiet || git -c user.name="China trip sheet sync" -c user.email="sheet-sync@localhost" \
         commit -q -m "Sheet checked $NICE"; } \
    && git push -q origin HEAD:gh-pages ) 2> "$STATE/pages-push.err" \
    || fail "couldn't publish the checked time: $(tail -1 "$STATE/pages-push.err")"
}

# One run at a time.
LOCK="$STATE/lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  if [ -n "$(find "$LOCK" -maxdepth 0 -mmin +60 2>/dev/null)" ]; then rm -rf "$LOCK"; mkdir "$LOCK" || exit 0
  else log "another run is in progress, skipping"; exit 0; fi
fi
trap 'rm -rf "$LOCK"' EXIT

STAMP=$(date +%Y-%m-%d-%H%M)
NICE=$(date '+%Y-%m-%d %H:%M')
RUN="$STATE/runs/$STAMP"
mkdir -p "$RUN"
ls -1dt "$STATE"/runs/* 2>/dev/null | tail -n +31 | xargs rm -rf 2>/dev/null  # keep the last 30 runs

# --- 1. download ------------------------------------------------------------------------
curl -sSfL --max-time 60 -o "$RUN/sheet.xlsx" \
  "https://docs.google.com/spreadsheets/d/$SHEET_ID/export?format=xlsx" \
  || fail "couldn't download the sheet (is it still shared by link?)"

# --- 3 first, so the converter below comes from main --------------------------------------
if [ ! -d "$WORK/.git" ]; then
  git clone -q "$REMOTE" "$WORK" || fail "couldn't clone the repo"
fi
cd "$WORK" || fail "work copy missing"
git fetch -q origin main || fail "couldn't fetch origin/main"
git reset -q --hard origin/main && git clean -qfd || fail "couldn't reset the work copy"

uv run -q scripts/sheet_to_text.py "$RUN/sheet.xlsx" > "$RUN/sheet.txt" 2> "$RUN/convert.err" \
  || fail "couldn't read the downloaded sheet"

# --- 2. fingerprint -----------------------------------------------------------------------
HASH=$(shasum -a 256 "$RUN/sheet.txt" | cut -d' ' -f1)
LAST=$(cat "$STATE/last-hash" 2>/dev/null || true)
if [ "$FORCE" -eq 0 ] && [ "$HASH" = "$LAST" ]; then
  rm -rf "$RUN"
  mark_checked
  log "no change"
  exit 0
fi

# --- 4. headless Claude writes the snapshot -------------------------------------------------
PREV=$(ls -1 data/sheets/*.json | sort | tail -1)
NEW="data/sheets/$STAMP.json"
[ -e "$NEW" ] && fail "$NEW already exists"

SCHEMA='{"type":"object","additionalProperties":false,"required":["changed","summary","notes"],"properties":{"changed":{"type":"boolean"},"summary":{"type":"string"},"notes":{"type":"string"}}}'
PROMPT="Sheet text: $RUN/sheet.txt
Previous snapshot: $PREV
Write the new snapshot to: $NEW
calendar.name: Shared Google Sheet (updated $NICE)
source: Google Sheet \"China 26\", all tabs, read $NICE Sydney time
Read docs/google-sheet.md, the previous snapshot, data/trip.json and the sheet text, then do the job."

claude -p "$PROMPT" \
  --append-system-prompt "$(cat scripts/sheet-sync-prompt.md)" \
  --restricted --strict-mcp-config --tools "Read,Write" \
  --add-dir "$RUN" \
  --allowedTools "Read" "Write(./data/sheets/**)" "Edit(./data/sheets/**)" \
  --permission-mode dontAsk --permission-prompts none --no-session-persistence \
  --model sonnet --max-budget-usd 1 \
  --output-format json --json-schema "$SCHEMA" > "$RUN/claude.json" 2> "$RUN/claude.err" &
CPID=$!
# Detached from stdout so a finished run doesn't wait 15 min for the timer (just run-sheet-sync pipes into tail).
( sleep 900; kill "$CPID" 2>/dev/null ) > /dev/null 2>&1 &
WPID=$!
wait "$CPID"; RC=$?
pkill -P "$WPID" 2>/dev/null; kill "$WPID" 2>/dev/null

CHANGED=$(plutil -extract structured_output.changed raw -o - "$RUN/claude.json" 2>/dev/null || true)
SUMMARY=$(plutil -extract structured_output.summary raw -o - "$RUN/claude.json" 2>/dev/null | head -1 | cut -c1-100)
NOTES=$(plutil -extract structured_output.notes raw -o - "$RUN/claude.json" 2>/dev/null || true)
[ -n "$NOTES" ] && printf '%s\n' "$NOTES" > "$RUN/notes.txt"
[ -n "$CHANGED" ] || fail "Claude returned no result (exit $RC), see $RUN/claude.err"

# --- 5. plain checks decide whether anything ships ------------------------------------------
STRAY=$(git status --porcelain | grep -v "^?? $NEW\$" || true)
[ -z "$STRAY" ] || fail "the Claude run touched files other than $NEW: $(echo $STRAY)"

if [ "$CHANGED" != "true" ]; then
  [ -e "$NEW" ] && fail "Claude said nothing changed but wrote $NEW"
  echo "$HASH" > "$STATE/last-hash"
  mark_checked
  log "sheet changed but not the calendar: $SUMMARY"
  exit 0
fi
[ -e "$NEW" ] || fail "Claude said it wrote $NEW but the file isn't there"

python3 - "$NEW" "Shared Google Sheet (updated $NICE)" <<'PY' || fail "the new snapshot failed its checks, see the log"
import json, sys
d = json.load(open(sys.argv[1]))
c = d["calendar"]
assert c["id"] == "sheet" and c["tag"] == "Shared sheet", "calendar id or tag changed"
assert c["name"] == sys.argv[2], "calendar name is wrong"
ids = [e["id"] for e in d["events"]]
assert len(ids) == len(set(ids)), "duplicate event ids"
assert len(ids) > 0, "no events"
PY

uv run -q scripts/build.py > "$RUN/build.log" 2>&1 || fail "build or leak check failed: $(tail -1 "$RUN/build.log")"

# --- 6. commit, push, publish ----------------------------------------------------------------
git add "$NEW"
git -c user.name="China trip sheet sync" -c user.email="sheet-sync@localhost" \
  commit -q -m "Sheet sync $NICE: ${SUMMARY:-sheet updated}" || fail "couldn't commit"
git push -q origin HEAD:main 2> "$RUN/push.err" || fail "couldn't push main: $(tail -1 "$RUN/push.err")"
just publish > "$RUN/publish.log" 2>&1 || fail "couldn't publish: $(tail -1 "$RUN/publish.log")"

echo "$HASH" > "$STATE/last-hash"
mark_checked
log "published $NEW: $SUMMARY${NOTES:+ (notes: $RUN/notes.txt)}"
if [ -n "$NOTES" ]; then
  osascript -e "display notification \"$(echo "$SUMMARY" | tr -d '"')\" with title \"China trip sheet synced\" subtitle \"Has notes for you: just show-sheet-sync-log\"" >/dev/null 2>&1
fi
exit 0
