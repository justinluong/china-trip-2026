"""Build the trip planner into a self-contained static site.

    uv run scripts/build.py              sanitised site in dist/public
    uv run scripts/build.py --private    full copy in dist/private, never published
    uv run scripts/build.py --check      scan dist/public for private values

scripts/dev.py calls build(dev=True) for the live-reload preview.

The public build never reads private/private.json except to check that none of
its values leaked into the output.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app"
TRIP = ROOT / "data" / "trip.json"
SHEETS = (
    ROOT / "data" / "sheets"
)  # dated snapshots of the group Google Sheet, see docs/google-sheet.md
# The sheet-sync job builds from its own clone, which has no private/ folder. It points
# CHINA_TRIP_PRIVATE at the real file so the leak check still runs, and fails without it.
PRIVATE = Path(os.environ.get("CHINA_TRIP_PRIVATE") or ROOT / "private" / "private.json")
DIST = ROOT / "dist"
STATIC = ["icon-180.png", "icon-512.png"]
DOC_CACHE = ROOT / "private" / ".doc-cache"  # gitignored with the rest of private/
MIN_SECRET_LENGTH = 4


def fail(message: str) -> None:
    sys.exit(f"error: {message}")


def known_zone(name: str) -> bool:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True


def load_trip() -> dict:
    """data/trip.json is Justin's calendar. The newest sheet snapshot is the group calendar."""
    trip = json.loads(TRIP.read_text())
    for event in trip["events"]:
        event["cal"] = "justin"
    trip["calendars"] = [{"id": "justin", "name": "Justin", "tag": "Justin", "color": "#e0291b"}]
    snapshots = sorted(SHEETS.glob("*.json"))
    if snapshots:
        sheet = json.loads(snapshots[-1].read_text())
        # The app compares this with sheet-checked.json, which the sync job publishes
        # after every check, to show "Matches the sheet as of ...".
        sheet["calendar"]["snapshot"] = snapshots[-1].stem
        trip["calendars"].append(sheet["calendar"])
        for event in sheet["events"]:
            event["cal"] = sheet["calendar"]["id"]
            trip["events"].append(event)
    return trip


def public_url() -> str | None:
    """The GitHub Pages address the setup prompt links to, once the repo has an origin."""
    remote = subprocess.run(
        ["git", "remote", "get-url", "origin"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if remote.returncode != 0:
        return None
    match = re.search(r"github\.com[:/]([^/]+)/([^/.]+)", remote.stdout)
    if match:
        owner, repo = match.group(1), match.group(2)
    else:
        login = subprocess.run(
            ["gh", "api", "user", "-q", ".login"],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        if login.returncode != 0 or not login.stdout.strip():
            return None
        owner, repo = login.stdout.strip(), ROOT.name
    return f"https://{owner.lower()}.github.io/{repo}/"


def validate(trip: dict) -> None:
    """Catch data mistakes that would put an event on the wrong day or break the page."""
    seg_ids = [seg["id"] for seg in trip["segments"]]
    event_ids = [event["id"] for event in trip["events"]]
    for ids, what in [(seg_ids, "segment"), (event_ids, "event")]:
        dupes = {i for i in ids if ids.count(i) > 1}
        if dupes:
            fail(f"duplicate {what} ids in data/trip.json: {sorted(dupes)}")
    for before, after in zip(trip["segments"], trip["segments"][1:]):
        if before["to"] != after["from"]:
            fail(f"gap or overlap between {before['id']} and {after['id']}")
    cal_ids = {cal["id"] for cal in trip["calendars"]}
    for event in trip["events"]:
        if event.get("cal") not in cal_ids:
            fail(f"event {event['id']} belongs to unknown calendar {event.get('cal')!r}")
        if event["kind"] == "allday" and not event.get("to", "") > event["date"]:
            fail(f"all-day event {event['id']} needs a 'to' date after its 'date'")
        has_time = "start" in event or "at" in event
        if has_time == ("date" in event):
            fail(f"event {event['id']} needs exactly one of start, at or date")
        if "start" in event and "end" not in event:
            fail(f"event {event['id']} has a start but no end")
        if "seg" in event and event["seg"] not in seg_ids:
            fail(f"event {event['id']} points at unknown segment {event['seg']!r}")
        for key in ("id", "kind", "title", "short", "who", "status"):
            if key in event and not isinstance(event[key], str):
                fail(f"event {event['id']} field {key!r} must be text")
        if "meta" in event and not (
            isinstance(event["meta"], list) and all(isinstance(m, str) for m in event["meta"])
        ):
            fail(f"event {event['id']} field 'meta' must be a list of text")
        for key in ("tz", "endTz"):
            if key in event and not known_zone(event[key]):
                fail(f"event {event['id']} uses unknown time zone {event[key]!r}")


def secrets(private: dict) -> set[str]:
    """Every private value worth scanning for: row values, links, to-do text."""
    found: set[str] = set()

    def walk(node: object, is_label: bool = False) -> None:
        if isinstance(node, str):
            if not is_label and len(node) >= MIN_SECRET_LENGTH:
                found.add(node)
        elif isinstance(node, list):
            pair = len(node) == 2 and all(isinstance(x, str) for x in node)
            for i, child in enumerate(node):
                walk(child, is_label=pair and i == 0)
        elif isinstance(node, dict):
            for key, child in node.items():
                walk(child, is_label=key == "id")

    walk(private)
    return found


def check_public() -> None:
    out = DIST / "public"
    if not out.exists():
        fail("dist/public does not exist. Run the public build first.")
    docs = [
        p.name
        for p in out.rglob("*")
        if p.suffix.lower() in {".pdf", ".jpg", ".jpeg"} or p.name == "docs"
    ]
    if docs:
        fail(f"booking documents found in the public build: {', '.join(docs)}")
    if not PRIVATE.exists():
        if os.environ.get("CHINA_TRIP_PRIVATE"):
            fail(f"CHINA_TRIP_PRIVATE is set but {PRIVATE} does not exist")
        print("check: no private/private.json, nothing to scan for")
        return
    values = secrets(json.loads(PRIVATE.read_text()))
    leaks = []
    for path in sorted(out.rglob("*")):
        if not path.is_file():
            continue
        text = path.read_bytes().decode("utf-8", errors="ignore")
        leaks += [(path.name, value) for value in values if value in text]
    if leaks:
        for name, value in leaks:
            print(f"LEAK in {name}: {value[:3]}… ({len(value)} chars)")
        fail("private values found in dist/public. Do not publish.")
    print(f"check: dist/public is clean ({len(values)} private values scanned)")


# Dev builds drop the offline cache and reload when the server says the build changed.
DEV_SNIPPET = """<script>
if ("serviceWorker" in navigator) navigator.serviceWorker.getRegistrations()
  .then((regs) => regs.forEach((r) => r.unregister()));
new EventSource("/__events").onmessage = () => location.reload();
</script>
"""


def render_docs(private: dict, out: Path) -> list[str]:
    """Copy each booking's PDFs into out/docs and render their pages to JPEG.

    Only ever called for the private build. Rewrites every `docs` list in place from
    [label, path] pairs into {label, pdf, pages} so the page can show them.
    Returns the served paths so the service worker can cache them for offline use.
    """
    root = Path(private.get("docsRoot", ""))
    served: list[str] = []
    (out / "docs").mkdir()
    for group in ("flights", "stays"):
        for key, entry in private.get(group, {}).items():
            docs = []
            for n, (label, rel) in enumerate(entry.get("docs", [])):
                src = root / rel
                if not src.exists():
                    fail(f"document not found: {src}")
                stem = f"{key}-{n}"
                cache = DOC_CACHE / stem
                stamp = cache / "source.txt"
                sig = f"{src}|{src.stat().st_mtime_ns}"
                if not stamp.exists() or stamp.read_text() != sig:
                    shutil.rmtree(cache, ignore_errors=True)
                    cache.mkdir(parents=True)
                    subprocess.run(
                        [
                            "pdftoppm",
                            "-r",
                            "110",
                            "-jpeg",
                            "-jpegopt",
                            "quality=72",
                            str(src),
                            str(cache / "p"),
                        ],
                        check=True,
                    )
                    stamp.write_text(sig)
                shutil.copy(src, out / "docs" / f"{stem}.pdf")
                pages = []
                for page in sorted(cache.glob("p-*.jpg")):
                    name = f"docs/{stem}-{page.stem.split('-')[-1]}.jpg"
                    shutil.copy(page, out / name)
                    pages.append(name)
                docs.append({"label": label, "pdf": f"docs/{stem}.pdf", "pages": pages})
                served += [f"docs/{stem}.pdf", *pages]
            if docs:
                entry["docs"] = docs
    return served


def build(private: bool, dev: bool = False) -> str:
    """Build one variant and return its build id. A dev build goes to dist/dev."""
    trip = load_trip()
    validate(trip)
    url = public_url()
    if url:
        trip["publicUrl"] = url
    variant = "private" if private else "public"
    if private:
        if not PRIVATE.exists():
            fail("private/private.json is missing")
        trip["private"] = json.loads(PRIVATE.read_text())

    out = DIST / ("dev" if dev else variant)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    extra = render_docs(trip["private"], out) if private else []
    if private:
        trip["private"].pop("docsRoot", None)

    # "<" is escaped so no string in the data can close the script tag.
    data = json.dumps(trip, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    template = (APP / "index.html").read_text()
    prompt = json.dumps((APP / "prompt.md").read_text(), ensure_ascii=False).replace("<", "\\u003c")
    sw = (APP / "sw.js").read_text()
    manifest = (APP / "manifest.webmanifest").read_text()
    digest = hashlib.sha256()
    for part in [
        data,
        template,
        prompt,
        sw,
        manifest,
        *[(APP / name).read_bytes().hex() for name in STATIC],
        *[hashlib.sha256((out / name).read_bytes()).hexdigest() for name in extra],
    ]:
        digest.update(part.encode())
    build_id = digest.hexdigest()[:10]

    page = (
        template.replace("__TRIP_JSON__", data)
        .replace("__PROMPT__", prompt)
        .replace("__BUILD__", build_id)
    )
    if dev:
        page = page.replace('navigator.serviceWorker.register("sw.js")', "Promise.reject()")
        page = page.replace("</body>", DEV_SNIPPET + "</body>")
    (out / "index.html").write_text(page)
    (out / "sw.js").write_text(
        sw.replace("__BUILD__", build_id)
        .replace("__VARIANT__", variant)
        .replace('"__EXTRA_ASSETS__"', ", ".join(json.dumps(x) for x in extra) or "")
    )
    name = "China 2026 Private" if private else "China 2026"
    (out / "manifest.webmanifest").write_text(manifest.replace("__APP_NAME__", name))
    (out / "build-id.txt").write_text(build_id + "\n")
    (out / ".nojekyll").write_text("")
    for static in STATIC:
        shutil.copy(APP / static, out / static)
    print(f"built {out.relative_to(ROOT)} ({build_id}, {len(page) // 1024} KB page)")
    if not private and not dev:
        check_public()
    return build_id


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--private", action="store_true", help="include private/private.json")
    parser.add_argument("--check", action="store_true", help="only scan dist/public for leaks")
    args = parser.parse_args()
    if args.check:
        check_public()
    else:
        build(private=args.private)


if __name__ == "__main__":
    main()
