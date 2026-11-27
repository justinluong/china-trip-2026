# Personal calendars: the CHINA26 v1 format

Anyone on the trip can add one calendar of their own to the app. They don't edit it in the app. Their chatbot of choice (ChatGPT, Claude or any other) writes it for them, and hands it back as a link.

## How it works

1. In the app, they tap **Create your own calendar** and copy the prompt, which comes from `app/prompt.md`.
2. They paste it into a chatbot and tell it their plans. If the chatbot has email or file connectors, it can look up their bookings itself.
3. The chatbot writes the calendar in the format below, percent-encodes it, and puts it after `#cal=` in a link to the public site: `https://<owner>.github.io/china-trip-2026/#cal=CHINA26%20v1%0Aname%3A%20Alex%0A...`.
4. Opening the link adds the calendar. The app reads it from the hash, saves the plain text in `localStorage` under `china-trip-2026-my-calendar`, asks the browser to keep that storage, and replaces the hash with a normal view.
5. The home-screen app has its own storage, separate from Safari. So in the installed app, they tap **Create your own calendar** and paste the link, or the plain text. Both work.

Design decisions:

- **Everything is in the link.** There's no server or account. The part after `#` is never sent to GitHub, so their plans stay between them and whoever they share the link with.
- **One personal calendar per phone.** A new link or paste replaces the old one completely. So the chatbot must always output the whole calendar, never just the changes.
- **The chat is the master copy.** To change something, they go back to the same chat and get a new link. The phone's copy is a cache. If it's lost, they reopen the link.
- **Which calendars start switched on.** With no personal calendar, the public copy shows only the shared sheet, and Justin's private copy shows only his calendar. Adding or replacing a personal calendar switches on only theirs, so opening their link always lands on their own calendar. Removing it goes back to the default. Manual toggles are saved as the list of shown ids under `china-trip-2026-shown-calendars-v2`. Unknown ids are ignored, and an empty result falls back to the defaults.
- **Shared calendars aren't in the link.** Justin's calendar and the shared sheet are built into the site.
- Only the private copy has booking documents. Personal calendars never carry files.

## The format

Plain text, one item per line, fields separated by ` | `. The first line must be `CHINA26 v1`. A `name:` line labels the calendar and its tag.

```
CHINA26 v1
name: Alex
F | 2026-12-16 | 21:30 SYD | 05:40+1 CN | Sydney → Shenzhen | China Southern CZ302; Terminal 1
H | 2026-12-17 | 2026-12-20 | Atour Hotel Shenzhen | 14:00 | 12:00 | 深圳罗湖水贝IBC亚朵酒店
E | 2026-12-18 | 19:00 | 21:00 | Dinner with cousins | Address on WeChat
I | 2026-12-19 | 10:00 | 12:00 | Dafen Oil Painting Village |
A | 2026-12-21 | 2026-12-23 | Alex in Guangzhou |
```

| Type | Meaning | Fields | Shown as |
|---|---|---|---|
| `H` | Hotel stay | check-in date, check-out date, name, check-in time, check-out time, notes | An all-day bar with the house icon for each night, plus a check-in and a check-out. A missing time shows as 15:00 or 12:00, labelled "usual time, not confirmed". |
| `F` | Flight, train or other travel | date, departs, arrives, from → to, notes | A timed block with ✈ |
| `E` | Booked or locked-in event | date, start, end, title, notes | A normal timed block |
| `I` | Idea, not booked | date, start, end, title, notes | Hatched and dashed, tagged "Idea · not locked in" |
| `A` | All-day item | first date, last date (inclusive), title, notes | An all-day bar |

- Dates are `YYYY-MM-DD`.
- Times are `HH:MM`, optionally followed by `+1` (next day) and a place code. With no code, `CN` is assumed.
- `notes` is optional. Separate several with `;`.
- Empty fields keep their separators.

### Place codes

| Code | Time zone | Covers |
|---|---|---|
| `CN` | `Asia/Shanghai` | Mainland China. Also fine for Hong Kong, Macau and Taiwan, which use the same clock. |
| `HK` | `Asia/Hong_Kong` | Hong Kong |
| `TW` | `Asia/Taipei` | Taiwan |
| `SYD` | `Australia/Sydney` | Sydney |
| `TYO` | `Asia/Tokyo` | Tokyo |

The prompt only teaches `CN`, `SYD` and `TYO`, to keep things simple for the chatbot. The app also accepts `HK` and `TW`.

## Errors

The app parses line by line (`parseCal` in `app/index.html`). Bad lines are skipped and listed, with line numbers, in the Create dialog. If no line is usable, nothing changes and the previous calendar stays. Common errors:

- a missing `CHINA26 v1` first line
- a time like `25:00`
- an end before the start without `+1`
- an unknown type letter

## Changing the format

- `app/prompt.md` teaches the format to the chatbot, and `parseCal` in `app/index.html` reads it. Change both together, and update this doc.
- Keep old links working. Add fields at the end of a line, or new type letters. Don't change what existing fields mean. For a breaking change, use `CHINA26 v2`, and keep reading v1.
- The prompt's `{{APP_URL}}` is filled with `publicUrl`, which the build derives from the `origin` git remote. `{{TRIP_SUMMARY}}` is filled with the city list. Both happen when the prompt is copied.

## Compact form

The reader trims spaces around every field, and treats missing fields at the end of a line as empty. So `H|2026-12-17|2026-12-20|Atour Hotel Shenzhen` is the same as `H | 2026-12-17 | 2026-12-20 | Atour Hotel Shenzhen |  |  | `. The prompt asks chatbots to use the compact form in links, because it makes them much shorter. Both forms are part of v1 and must keep working.
