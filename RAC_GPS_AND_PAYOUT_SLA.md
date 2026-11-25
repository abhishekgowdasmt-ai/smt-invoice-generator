# RAC live GPS + 48-hour payout SLA

Built on the existing monorepo (website + `driver_app` + Flask/Postgres).
Does **not** use the Desktop demo Flutter shell.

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
4. **Trip complete settlement** — stores `driver_hours`, returns odometer km + GPS km + 48h pay hint
5. **Finance**
   - `GET /api/finance/payout-sla` — 48h pay-by board (overdue / due soon / pending / paid)
   - `POST /api/finance/payout-quote` — amount = rate × km or hours
   - Create payout accepts `rate_mode` + `rate`
6. **Driver app** — `geolocator`, GPS stream while trip active, location permissions
7. **Website**
   - Tracking tab: RAC live GPS table + trail panel
   - Finance tab: 48-hour payout SLA table + rate-based payout quote in modal

## How to verify locally

1. Run Flask against a disposable Postgres DB that already has the baseline schema (`gps_positions` included).
2. `cd driver_app && flutter pub get`
3. Start a duty → accept → start trip → allow location → confirm points on Tracking → RAC live GPS.
4. Complete trip → Finance → 48-hour payout SLA → Pay with km/hours rate.

## Not claimed
- Production DB migrate / deploy / GitHub push
- Perfect map tiles (trail is table + coordinate list; ETS SVG map remains demo)
- Background GPS when app is killed (foreground/stream while app open)
