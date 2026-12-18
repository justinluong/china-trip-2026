"""Build the trip planner into a self-contained static site.

    uv run scripts/build.py              sanitised site in dist/public
    uv run scripts/build.py --private    full copy in dist/private, never published
    uv run scripts/build.py --check      scan dist/public for private values
    uv run scripts/build.py --vault      encrypted private copy in dist/vault, published at /private/
    uv run scripts/build.py --site       public + vault assembled in dist/site, ready to publish

scripts/dev.py calls build(dev=True) for the live-reload preview.

The public build never reads private/private.json except to check that none of
its values leaked into the output. The vault build encrypts a reduced copy of it, see
docs/encrypted-copy.md.
"""

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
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
PRIVATE_DIR = PRIVATE.parent
DOC_CACHE = PRIVATE_DIR / ".doc-cache"  # gitignored with the rest of private/
PASSPHRASE = PRIVATE_DIR / "vault-passphrase.txt"  # `just new-vault-passphrase` makes it
SALT = PRIVATE_DIR / "vault-salt.txt"  # made on first vault build; changing it asks phones again
VAULT_ITERATIONS = 600_000
# Rows that never go into the encrypted copy, even though it is encrypted.
VAULT_DROP_ROWS = re.compile(r"date of birth|email|\bpin\b", re.IGNORECASE)
# Text blacked out on page images: whole lines matching this, plus any word holding a dropped value.
REDACT_LINES = re.compile(r"date of birth|\bpin\b", re.IGNORECASE)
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
        for key in ("id", "kind", "title", "short", "who", "status", "blurb", "fromHotel"):
            if key in event and not isinstance(event[key], str):
                fail(f"event {event['id']} field {key!r} must be text")
        if "meta" in event and not (
            isinstance(event["meta"], list) and all(isinstance(m, str) for m in event["meta"])
        ):
            fail(f"event {event['id']} field 'meta' must be a list of text")
        if "area" in event and not isinstance(event["area"], bool):
            fail(f"event {event['id']} field 'area' must be true or false")
        validate_organising(event)
        for key in ("tz", "endTz"):
            if key in event and not known_zone(event[key]):
                fail(f"event {event['id']} uses unknown time zone {event[key]!r}")


def validate_organising(event: dict) -> None:
    """Group dinners and nights out: "organise" puts one in the Trip view's To organise list.

    organiser, people, peopleApprox, priority and optional are each left out when not known.
    Priority runs 1 (highest), 2 (also high), left out (normal), "low".
    """
    details = {"organiser", "people", "peopleApprox", "priority"} & event.keys()
    if details and event.get("organise") is not True:
        fail(f"event {event['id']} has {sorted(details)} but not 'organise': true")
    for key in ("organise", "peopleApprox", "optional"):
        if key in event and not isinstance(event[key], bool):
            fail(f"event {event['id']} field {key!r} must be true or false")
    organiser = event.get("organiser", "someone")
    if not isinstance(organiser, str) or not organiser.strip():
        fail(f"event {event['id']} field 'organiser' must be text")
    people = event.get("people", 1)
    if type(people) is not int or people < 1:
        fail(f"event {event['id']} field 'people' must be a whole number above 0")
    if "peopleApprox" in event and "people" not in event:
        fail(f"event {event['id']} has peopleApprox but no people")
    priority = event.get("priority", 1)
    if isinstance(priority, bool) or priority not in (1, 2, "low"):
        fail(f"event {event['id']} field 'priority' must be 1, 2 or \"low\"")
    if event.get("organise") and "start" not in event:
        fail(f"event {event['id']} has organise but no start time")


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
    scan_for_leaks(out)


def scan_for_leaks(out: Path, skip: frozenset[str] = frozenset()) -> None:
    if not PRIVATE.exists():
        if os.environ.get("CHINA_TRIP_PRIVATE"):
            fail(f"CHINA_TRIP_PRIVATE is set but {PRIVATE} does not exist")
        print("check: no private/private.json, nothing to scan for")
        return
    values = secrets(json.loads(PRIVATE.read_text()))
    leaks = []
    for path in sorted(out.rglob("*")):
        if not path.is_file() or path.name in skip:
            continue
        text = path.read_bytes().decode("utf-8", errors="ignore")
        leaks += [(path.name, value) for value in values if value in text]
    if leaks:
        for name, value in leaks:
            print(f"LEAK in {name}: {value[:3]}… ({len(value)} chars)")
        fail(f"private values found in {out.relative_to(ROOT)}. Do not publish.")
    print(f"check: {out.relative_to(ROOT)} is clean ({len(values)} private values scanned)")


# Dev builds drop the offline cache and reload when the server says the build changed.
DEV_SNIPPET = """<script>
if ("serviceWorker" in navigator) navigator.serviceWorker.getRegistrations()
  .then((regs) => regs.forEach((r) => r.unregister()));
new EventSource("/__events").onmessage = () => location.reload();
</script>
"""


def render_pages(src: Path, stem: str) -> list[Path]:
    """Render a PDF's pages to JPEG once, cached in private/.doc-cache until the PDF changes."""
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
    return sorted(cache.glob("p-*.jpg"))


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
                rendered = render_pages(src, stem)
                shutil.copy(src, out / "docs" / f"{stem}.pdf")
                pages = []
                for page in rendered:
                    name = f"docs/{stem}-{page.stem.split('-')[-1]}.jpg"
                    shutil.copy(page, out / name)
                    pages.append(name)
                docs.append({"label": label, "pdf": f"docs/{stem}.pdf", "pages": pages})
                served += [f"docs/{stem}.pdf", *pages]
            if docs:
                entry["docs"] = docs
    return served


def vault_secrets(private: dict) -> set[str]:
    """Values of the rows the vault drops (date of birth, email, PINs). Must never be in it."""
    found: set[str] = set()

    def walk(node: object) -> None:
        if isinstance(node, dict):
            rows = node.get("rows")
            if isinstance(rows, list):
                found.update(v for k, v in rows if VAULT_DROP_ROWS.search(k) and len(v) >= 4)
            for child in node.values():
                walk(child)

    walk(private)
    return found


def redact(src: Path, pages: list[Path], secrets: set[str]) -> tuple[list[bytes], int]:
    """Black out date-of-birth and PIN text on each page image. Returns JPEG bytes and box count.

    Uses the PDF's own text positions (pdftotext -bbox-layout), scaled to the image.
    """
    from html.parser import HTMLParser

    from PIL import Image, ImageDraw

    class Boxes(HTMLParser):
        def __init__(self) -> None:
            super().__init__()
            self.pages: list[tuple[float, list[list[tuple[str, tuple[float, ...]]]]]] = []
            self.word: tuple[float, ...] | None = None

        def handle_starttag(self, tag: str, attrs: list) -> None:
            a = dict(attrs)
            if tag == "page":
                self.pages.append((float(a["width"]), []))
            elif tag == "line":
                self.pages[-1][1].append([])
            elif tag == "word":
                self.word = tuple(float(a[k]) for k in ("xmin", "ymin", "xmax", "ymax"))

        def handle_data(self, data: str) -> None:
            if self.word is not None:
                self.pages[-1][1][-1].append((data, self.word))
                self.word = None

    xml = subprocess.run(
        ["pdftotext", "-bbox-layout", str(src), "-"], capture_output=True, text=True, check=True
    ).stdout
    parser = Boxes()
    parser.feed(xml)
    out, count = [], 0
    for i, page in enumerate(pages):
        img = Image.open(page).convert("RGB")
        draw = ImageDraw.Draw(img)
        if i < len(parser.pages):
            width, lines = parser.pages[i]
            scale = img.width / width
            for line in lines:
                text = " ".join(w for w, _ in line)
                hits = (
                    [b for _, b in line]
                    if REDACT_LINES.search(text)
                    else [
                        b for w, b in line if any(x in w or w in x for x in secrets if len(w) >= 4)
                    ]
                )
                for x0, y0, x1, y1 in hits:
                    draw.rectangle(
                        [x0 * scale - 3, y0 * scale - 2, x1 * scale + 3, y1 * scale + 2],
                        fill="black",
                    )
                    count += 1
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=72)
        out.append(buf.getvalue())
    return out, count


def vault_key() -> tuple[bytes, bytes]:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

    if not PASSPHRASE.exists() or not PASSPHRASE.read_text().strip():
        fail(f"no passphrase in {PASSPHRASE}. Run: just new-vault-passphrase")
    if not SALT.exists():
        SALT.write_text(os.urandom(16).hex() + "\n")
    salt = bytes.fromhex(SALT.read_text().strip())
    pw = unicodedata.normalize("NFC", PASSPHRASE.read_text().strip()).encode()
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=VAULT_ITERATIONS)
    return kdf.derive(pw), salt


def build_vault() -> None:
    """The encrypted private copy: the public app plus vault.bin. See docs/encrypted-copy.md."""
    import base64

    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    if not PRIVATE.exists():
        fail(f"{PRIVATE} is missing")
    private = json.loads(PRIVATE.read_text())
    secrets_ = vault_secrets(private)
    root = Path(private.pop("docsRoot", ""))

    def strip_rows(node: object) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("rows"), list):
                node["rows"] = [row for row in node["rows"] if not VAULT_DROP_ROWS.search(row[0])]
            for child in node.values():
                strip_rows(child)

    strip_rows(private)
    blobs: dict[str, list[int]] = {}
    images = bytearray()
    boxes = 0
    for group in ("flights", "stays"):
        for key, entry in private.get(group, {}).items():
            docs = []
            for n, (label, rel) in enumerate(entry.get("docs", [])):
                src = root / rel
                if not src.exists():
                    fail(f"document not found: {src}")
                stem = f"{key}-{n}"
                jpegs, count = redact(src, render_pages(src, stem), secrets_)
                boxes += count
                names = []
                for p, data in enumerate(jpegs, 1):
                    name = f"docs/{stem}-{p}.jpg"
                    blobs[name] = [len(images), len(data)]
                    images += data
                    names.append(name)
                docs.append({"label": label, "pages": names})
            if docs:
                entry["docs"] = docs
    meta = json.dumps({"private": private, "blobs": blobs}, ensure_ascii=False).encode()
    # Scan the booking data only: blobs holds page names and byte offsets, where a short
    # number like a PIN can turn up by chance.
    scanned = json.dumps(private, ensure_ascii=False).encode()
    leaked = [v for v in secrets_ if v.encode() in scanned]
    if leaked:
        fail(f"{len(leaked)} dropped values still in the vault data. Not building.")
    plain = len(meta).to_bytes(4, "big") + meta + bytes(images)
    key, salt = vault_key()
    iv = os.urandom(12)
    sealed = b"CT26V1" + iv + AESGCM(key).encrypt(iv, plain, None)
    vault = {"salt": base64.b64encode(salt).decode(), "iter": VAULT_ITERATIONS}
    build(private=False, out_name="vault", vault=vault, vault_bin=sealed)
    print(f"vault: {len(blobs)} pages, {boxes} redaction boxes, {len(sealed) // 1024} KB encrypted")


def check_vault() -> None:
    """dist/vault: no plaintext private values outside vault.bin, and vault.bin opens."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    out = DIST / "vault"
    scan_for_leaks(out, skip=frozenset({"vault.bin"}))
    sealed = (out / "vault.bin").read_bytes()
    if sealed[:6] != b"CT26V1":
        fail("vault.bin has the wrong header")
    plain = AESGCM(vault_key()[0]).decrypt(sealed[6:18], sealed[18:], None)
    meta = plain[4 : 4 + int.from_bytes(plain[:4], "big")]
    scanned = json.dumps(json.loads(meta)["private"], ensure_ascii=False).encode()
    if any(v.encode() in scanned for v in vault_secrets(json.loads(PRIVATE.read_text()))):
        fail("vault.bin holds a dropped value")
    print("check: dist/vault is clean and vault.bin decrypts")


def build_site() -> None:
    """Public site at the root, encrypted copy at /private/: what gets published."""
    build(private=False)
    build_vault()
    check_vault()
    site = DIST / "site"
    shutil.rmtree(site, ignore_errors=True)
    shutil.copytree(DIST / "public", site)
    shutil.copytree(DIST / "vault", site / "private")
    print(f"built {site.relative_to(ROOT)}: public at /, encrypted copy at /private/")


def build(
    private: bool,
    dev: bool = False,
    out_name: str | None = None,
    vault: dict | None = None,
    vault_bin: bytes | None = None,
) -> str:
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

    if vault:
        variant = "vault"
    out = DIST / (out_name or ("dev" if dev else variant))
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    extra = render_docs(trip["private"], out) if private else []
    if vault_bin:
        (out / "vault.bin").write_bytes(vault_bin)
        extra = ["vault.bin"]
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
        .replace("__VAULT__", json.dumps(vault) if vault else "null")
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
    name = "China 2026 Private" if private or vault else "China 2026"
    (out / "manifest.webmanifest").write_text(manifest.replace("__APP_NAME__", name))
    (out / "build-id.txt").write_text(build_id + "\n")
    (out / ".nojekyll").write_text("")
    for static in STATIC:
        shutil.copy(APP / static, out / static)
    print(f"built {out.relative_to(ROOT)} ({build_id}, {len(page) // 1024} KB page)")
    if not private and not dev and not vault:
        check_public()
    return build_id


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--private", action="store_true", help="include private/private.json")
    parser.add_argument("--check", action="store_true", help="only scan dist/public for leaks")
    parser.add_argument("--vault", action="store_true", help="encrypted private copy in dist/vault")
    parser.add_argument("--site", action="store_true", help="public + vault in dist/site")
    args = parser.parse_args()
    if args.check:
        check_public()
    elif args.vault:
        build_vault()
        check_vault()
    elif args.site:
        build_site()
    else:
        build(private=args.private)


if __name__ == "__main__":
    main()
