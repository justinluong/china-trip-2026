# The encrypted private copy

Justin's bookings and booking documents are published, encrypted, at `/private/` on the same GitHub Pages site as the public copy. His phone unlocks it once with a passphrase and keeps working offline after that.

- Public copy: https://justinluong.github.io/china-trip-2026/
- Encrypted copy: https://justinluong.github.io/china-trip-2026/private/

The local private build (`just build-private`, `just dev-private`) is unchanged. It still has everything, including the PDFs, and is never published.

## Publishing

`just publish` builds and publishes both copies in one push. It's the default. Publish only one copy if Justin explicitly asks for that.

In order, it:

1. builds the public copy into `dist/public` and scans it for every private value
2. builds the encrypted copy into `dist/vault`, scans everything except `vault.bin` for private values, then decrypts `vault.bin` to check that it opens and holds none of the dropped values
3. assembles `dist/site`, with public at `/` and the encrypted copy at `/private/`, and carries over the sheet sync's `sheet-checked.json`
4. force-pushes `dist/site` to `gh-pages`

`just publish-public` is an alias for `just publish`, kept so nothing that calls the old name breaks. The sheet sync job calls `just publish`, so every automatic sheet update refreshes both copies.

## What's in it and what isn't

The encrypted copy is the public app plus one file, `vault.bin`. It holds:

- every booking row from `private/private.json`, except **date of birth, email and Trip.com PIN rows**, which are dropped
- the document page images, rendered from the PDFs, with **date-of-birth lines and PIN boxes blacked out**. Redaction uses the PDF's own text positions (`pdftotext -bbox-layout`), so it covers the text wherever it sits on the page.

**No PDFs.** The Trip.com PDFs contain hidden "manage booking" links with live access tokens that would let anyone change or cancel the bookings. The images can't carry links.

The rules live at the top of `scripts/build.py`: `VAULT_DROP_ROWS` and `REDACT_LINES`. A privacy audit on 29 Nov 2026 found nothing else seriously sensitive. The passport number is already masked by Trip.com, and there are no card details or other travellers' details.

## How the encryption works

- `vault.bin` is `CT26V1`, then a 12-byte random IV, then AES-256-GCM ciphertext.
- The key is PBKDF2-SHA256 of the passphrase, 600,000 iterations, with a random salt in `private/vault-salt.txt`. The salt and iteration count are in the page, as `VAULT`.
- On the phone, the derived key, not the passphrase, is stored in IndexedDB as a non-extractable CryptoKey. Home-screen web apps are exempt from Safari's 7-day storage wipe, so it stays until Justin taps **Lock** or deletes the app.
- Every publish re-encrypts with a fresh IV but the same passphrase and salt, so phones keep their key across updates.
- Changing the passphrase or deleting the salt makes each phone ask once more.

## The passphrase

- It lives in `private/vault-passphrase.txt`, which is gitignored. `just new-vault-passphrase` makes one: six random dictionary words.
- `just copy-vault-passphrase` copies it to the clipboard. With Universal Clipboard it pastes straight into the iPhone.
- Never print it, commit it, or put it in a tool call or chat. To test unlocking, build with a throwaway passphrase: copy `private/` to a scratch folder with a test passphrase file, and set `CHINA_TRIP_PRIVATE` to it.

## Installing on the iPhone

1. Open the encrypted copy's address in Safari.
2. Share → Add to Home Screen. It installs as "China 2026 Private", separate from the public app.
3. Open it **from the home screen** and enter the passphrase there. The home-screen app has its own storage, so unlocking in Safari doesn't carry over.
4. Open it once while online after each publish to pick up updates. It works offline otherwise.
