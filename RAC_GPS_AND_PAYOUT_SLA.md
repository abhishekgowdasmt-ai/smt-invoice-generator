# RAC live GPS + 48-hour payout SLA

Built on the existing monorepo (website + `driver_app` + Flask/Postgres).
Does **not** use the Desktop demo Flutter shell.

Status update (2026-11-27): payout quote/create now uses GPS distance only when the trail passes quality checks. Missing/poor GPS blocks the km-rate quote; a manual amount requires a recorded reason. The SLA begins at `trip_sessions.ended_at`, runs for 48 elapsed hours, and is displayed in `Asia/Kolkata`. Mobile GPS is foreground-only and stores retry events locally. Migration 021 for event-ID idempotency is approved on the local disposable database, pending a restore-verified backup and operator login. All 16 Flutter tests passed, including four outbox tests. GPS on a physical handset remains unverified.

## What was completed

### Already existed
- `gps_positions` table, RLS, and “active session only” trigger (baseline schema)
- Driver accept / reject / start / complete with odometer readings
- Finance payouts

### New application wiring
1. **WhatsApp duty message** — date, time, place, cab only (`rac_api.py`, `operations_duty.py`)
2. **Auto booking ID** when Golden Ikon omits `BOOKING_ID` + Golden Ikon column aliases
3. **`operations_gps.py`**
   - `POST /api/driver/duties/<id>/gps` — driver posts live points
   - `GET /api/driver/duties/<id>/gps` — driver trail
   - `GET /api/operations/gps/live` — staff live board
   - `GET /api/operations/assignments/<id>/gps` — staff trail + GPS km / hours
4. **Trip complete settlement** — stores `driver_hours`, returns odometer readings for comparison plus a GPS quality summary; payout kilometers never fall back to odometer
5. **Finance**
   - `GET /api/finance/payout-sla` — 48h pay-by board (overdue / due soon / pending / paid)
   - `POST /api/finance/payout-quote` — amount = rate × km or hours
   - Rate payout is recalculated server-side from GPS km or recorded hours; manual exceptions need notes when GPS is poor/missing
6. **Driver app** — foreground `geolocator` stream while trip active, app-private durable queue, stable event IDs on retry
7. **Website**
   - Tracking tab: RAC live GPS table + trail panel
   - Finance tab: 48-hour payout SLA table + rate-based payout quote in modal

## How to verify locally

For a round trip, open Finance and select the completed booking. Explicit round-trip duty labels select manual review automatically. For an older booking with a generic duty label, select Round trip. Review the planned start and the ordered GPS points. If there are gaps, describe the evidence used. Confirm the review and enter the manual amount and reason. The server records the reviewing staff member, timestamp, amount and reason. Existing pending round trips require a review before payment. The server rejects both distance and hourly rate quotes on marked round trips.

1. Run Flask against a disposable Postgres DB that already has the baseline schema (`gps_positions` included).
2. Use the approved backup/restore/apply runner for 021 and 022 on `smt_revision8_test` before testing event-ID retry sync.
3. Run the focused Flutter outbox test and inspect GPS sync on an approved disposable setup.
4. Start a duty → accept → start trip → allow location → confirm points on Tracking → RAC live GPS.
5. Complete trip → Finance → 48-hour payout SLA → quote GPS km or hours; verify bad GPS requires a reasoned manual amount.

## Not claimed
- Production DB migrate / deploy / GitHub push
- Perfect map tiles (trail is table + coordinate list; ETS SVG map remains demo)
- Background GPS when app is killed (tracking is foreground-only)
- Physical Android device acceptance in this continuation
