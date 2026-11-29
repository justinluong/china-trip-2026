# The group Google Sheet

The group plans the trip in a shared Google Sheet called "China 26". The app shows it as its own calendar, next to Justin's, with a toggle for each. The sheet is the contract: it decides what the group calendar says.

The app never reads the sheet live. That needs a connection, and the app has to work offline in China. Instead, someone takes a snapshot of the sheet and saves it in this repo. The snapshot is built into the app.

## Where snapshots live

- One file per snapshot: `data/sheets/YYYY-MM-DD-HHMM.json`, dated the day the sheet was read.
- The build uses only the newest file. The calendar is named after it, for example "Shared Google Sheet (updated 2026-11-28 09:34)", so everyone can see how fresh it is.
- Keep older files. They show how the plan changed and cost nothing.
- `data/` is public. Everything in a snapshot goes on the GitHub Pages site. Leave out anything personal, like phone numbers, passport details or booking codes.

## How to take a new snapshot

1. Read the sheet. With Claude, use the Google Drive connector on the sheet's file id: `1TuKz0I8KExRPRkwVv3SV-YIg3FAmcloNIA3ybJ81VaI`. Without Claude, use File → Download → .xlsx.
2. Copy the newest file in `data/sheets/` to a new file with today's date.
3. Update the date in the `calendar.name` ("Shared Google Sheet (updated YYYY-MM-DD HH:MM)", Sydney time, 24-hour) and `source` fields to today's date. Keep `calendar.id` as `"sheet"`. Keep `calendar.tag` as `"Shared sheet"`: it's the short label shown on every event box. People's on/off toggle is saved under that id.
4. Go through the sheet row by row and update the events, following the rules below.
5. Run `just build-private` and check it in `just dev-private`. The build fails if an event is malformed.
6. Publish with `just publish`, which publishes the public and encrypted copies together.

Claude can't be used inside China. During the trip, edit the JSON by hand, or wait until you're back online with a VPN and do it on the laptop.

## How the sheet maps to events

### Sheet1

Sheet1 has one row per day, in column A, and two groups of columns.

| Columns | Group | What they become |
|---|---|---|
| B: City | Fi & Lubs | All-day events titled "Fi & Lubs in Shenzhen". A travel day like "Shenzhen to Hong Kong" becomes its own one-day event, "Fi & Lubs: Shenzhen → Hong Kong". Consecutive days in the same city are merged into one event. |
| C: Transport | Fi & Lubs | Flights. "✈️ Dep 9:20am" becomes a flight that departs at 09:20 in the city they leave from. The sheet has no arrival times, so the flight shows as a departure only. |
| D: Activities | Fi & Lubs | Ideas, with `"who": "Fi & Lubs"`. |
| E: City | Everyone | Not shown. Justin's calendar already shows where everyone sleeps. If the sheet and Justin's bookings disagree, raise it with the group, don't silently pick one. |
| F: Accom, G: Transport | Everyone | Empty so far. When filled, a booked item with a time becomes a normal event. |
| H: Activities | Everyone | Ideas, with `"who": "Everyone"`. One cell often lists several things separated by commas. Split them into one idea each. |

### Activities tab

This tab holds a shortlist per city, with columns for area, link, rough cost, time needed, votes and must-do. It's empty so far. When it fills up, each row with a day assigned becomes an idea. Votes and cost go into the idea's notes.

### Taobao Haul Links tab

Not part of the calendar.

## Ideas: things with no time

Most of the sheet has no times. Every untimed item becomes an **idea**: `"kind": "idea"`, `"status": "idea"`.

- The app draws ideas hatched and dashed, labels them "Idea", and shows a tag saying "Idea · not locked in" with a note that the time is a suggestion. Nobody should mistake one for a plan.
- Each idea still gets a start and end time, so it sits in the calendar where it would most likely happen:
  - Meals at meal times: yum cha 09:30 to 11:00, dinner 19:00.
  - Markets and shopping in the late morning or afternoon.
  - Viewpoints at sunset. In December that's about 17:45 in Hong Kong and Guangzhou.
  - Bars and night markets from 20:00.
  - Clubs from 22:00, running past midnight.
  - The panda base at opening, 07:30, when the pandas are active.
- Fit ideas around booked things: check-out by 12:00, check-in from 14:00 or 15:00, flights and trains.
- If the sheet asks for something that clashes with a booking, still place it, and say so in the notes. For example, yum cha on 26 Dec clashes with the 09:55 flight.
- Every idea keeps the sheet's original wording in its notes, as "From the sheet: …", so nothing is lost in the rewording.
- When the group locks something in with a time, change it to a normal event: `"kind": "activity"`, `"status": "booked"`.

## Event format

```json
{"id": "idea-07", "kind": "idea", "status": "idea", "who": "Everyone",
 "title": "Victoria Peak: day, sunset and dark", "short": "Victoria Peak: day, sunset and dark",
 "start": "2026-12-20T16:30", "tz": "Asia/Hong_Kong", "end": "2026-12-20T19:00", "endTz": "Asia/Hong_Kong",
 "meta": ["Sunset is about 17:45 in late December.", "From the sheet: Victoria peak (day, sunset, dark)"]}
```

| Field | Meaning |
|---|---|
| `id` | Unique across the whole app. Keep an id when the event moves, so links to it keep working. |
| `kind` | `allday`, `flight`, `idea` or `activity`. |
| `who` | Who it's for: `Everyone`, `Fi & Lubs`, or a name. |
| `title` | Says what and where, in plain words. No bare codes. |
| `start`/`end` + `tz`/`endTz` | Wall-clock time in that city's time zone, such as `Asia/Shanghai`, `Asia/Hong_Kong` or `Asia/Taipei`. |
| `at` + `tz` | A single moment, like a departure. Use this instead of start and end. |
| `date` + `to` | All-day events. `to` is the day after the last day, the same as a hotel checkout date. |
| `meta` | Notes shown under the event. |

## Decisions and assumptions in the 2026-11-28 snapshot

- **Fi & Lubs' 17 Dec flight** ("Dep 9:20am") is assumed to leave Sydney, on Sydney time. The sheet doesn't say from where.
- **"LKW" on 20 Dec** is read as Lan Kwai Fong (LKF).
- **"Technology building" on 22 Dec** is kept as written. It may mean Huaqiangbei, the electronics markets.
- **The sheet's Everyone city column differs from Justin's bookings.** The sheet has Shanghai to 2 Jan and Beijing 3 to 4 Jan. Justin's calendar has Beijing 2 to 4 Jan. This needs settling with the group.
