"""Live GPS ingestion and trail reads for active duty trips.

Uses existing public.gps_positions + trip_sessions (baseline schema).
Drivers may insert only while their session is active (RLS + trigger).
Staff may read trails for bookings in their branches.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta, timezone

import dev_postgres as pg


# These limits intentionally err on the side of requiring a documented manual
# payout. They are operational defaults and should be reviewed against real
# device traces before an owner deploys the payout workflow.
GPS_MAX_ACCURACY_M = 100.0
GPS_MAX_GAP_SECONDS = 15 * 60
GPS_MAX_SPEED_KMH = 160.0
GPS_START_TIME_TOLERANCE = timedelta(minutes=2)
GPS_FUTURE_TIME_TOLERANCE = timedelta(minutes=5)


def _iso(value):
    if value is None:
        return None
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _num(value):
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _parse_coord(value, label, lo, hi):
    number = _num(value)
    if number is None:
        return None, "%s is required." % label
    if number < lo or number > hi:
        return None, "%s is out of range." % label
    return number, None


def haversine_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in kilometres."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = (
        math.sin(dphi / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    )
    return 2 * r * math.asin(math.sqrt(a))


def trail_distance_km(points):
    """Sum consecutive haversine segments. points: [(lat, lon), ...]."""
    total = 0.0
    for i in range(1, len(points)):
        a = points[i - 1]
        b = points[i]
        if None in (a[0], a[1], b[0], b[1]):
            continue
        total += haversine_km(a[0], a[1], b[0], b[1])
    return round(total, 2)


def _as_datetime(value):
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def gps_timestamp_issue(recorded_at, started_at, now=None):
    recorded_utc = _as_datetime(recorded_at)
    started_utc = _as_datetime(started_at)
    now_utc = _as_datetime(now or datetime.now(timezone.utc))
    if recorded_utc is None or started_utc is None:
        return "GPS timestamp is missing or invalid."
    if recorded_utc < started_utc - GPS_START_TIME_TOLERANCE:
        return "GPS timestamp is before the active trip began."
    if recorded_utc > now_utc + GPS_FUTURE_TIME_TOLERANCE:
        return "GPS timestamp is too far in the future."
    return None


def assess_gps_trail(points, *, started_at=None, ended_at=None):
    """Return payable GPS distance and quality findings for ordered samples.

    A kilometre-rate quote is allowed only when every sample has a usable
    accuracy value, timestamps increase without long gaps, and no segment
    implies implausible road speed. Odometer distance is never substituted.
    """
    points = list(points or [])
    coords = [(_num(p.get("latitude")), _num(p.get("longitude"))) for p in points]
    gps_km = trail_distance_km(coords)
    issues = []
    if len(points) == 0:
        issues.append("GPS trail is missing.")
    elif len(points) < 2:
        issues.append("At least 2 GPS points are required for a kilometre quote.")

    if points:
        first = _as_datetime(points[0].get("recorded_at"))
        last = _as_datetime(points[-1].get("recorded_at"))
        start, end = _as_datetime(started_at), _as_datetime(ended_at)
        gap = timedelta(seconds=GPS_MAX_GAP_SECONDS)
        if start and first and (first < start - GPS_START_TIME_TOLERANCE or first > start + gap):
            issues.append("GPS coverage does not match the trip start.")
        if end and last and (last < end - gap or last > end + GPS_FUTURE_TIME_TOLERANCE):
            issues.append("GPS coverage does not match trip completion.")

    for index, point in enumerate(points):
        accuracy = _num(point.get("accuracy_m"))
        if accuracy is None:
            issues.append("GPS accuracy is missing for point %d." % (index + 1))
        elif accuracy < 0:
            issues.append("GPS accuracy is invalid for point %d." % (index + 1))
        elif accuracy > GPS_MAX_ACCURACY_M:
            issues.append(
                "GPS accuracy exceeds %.0f m at point %d."
                % (GPS_MAX_ACCURACY_M, index + 1)
            )

    for index in range(1, len(points)):
        previous = points[index - 1]
        current = points[index]
        previous_at = _as_datetime(previous.get("recorded_at"))
        current_at = _as_datetime(current.get("recorded_at"))
        if previous_at is None or current_at is None:
            issues.append("GPS timestamp is missing or invalid near point %d." % (index + 1))
            continue
        elapsed = (current_at - previous_at).total_seconds()
        if elapsed <= 0:
            issues.append("GPS timestamps do not increase near point %d." % (index + 1))
            continue
        if elapsed > GPS_MAX_GAP_SECONDS:
            issues.append("GPS gap exceeds 15 minutes near point %d." % (index + 1))
        lat1, lon1 = coords[index - 1]
        lat2, lon2 = coords[index]
        if None not in (lat1, lon1, lat2, lon2):
            speed_kmh = haversine_km(lat1, lon1, lat2, lon2) / (elapsed / 3600.0)
            if speed_kmh > GPS_MAX_SPEED_KMH:
                issues.append("GPS segment exceeds %.0f km/h near point %d." % (GPS_MAX_SPEED_KMH, index + 1))

    # Keep the API response concise if several points repeat the same problem.
    issues = list(dict.fromkeys(issues))
    return {
        "gps_km": gps_km,
        "point_count": len(points),
        "quality_status": "good" if not issues else ("missing" if not points else "low_quality"),
        "quality_issues": issues,
    }


def _driver_work(user_id, work):
    done = pg.authorized_transaction(user_id, work)
    if not done or done.get("role") != "driver":
        return None
    return done.get("result")


def _actor_work(user_id, work):
    return pg._actor_work(user_id, work)


def append_driver_location(user_id, assignment_id, payload=None):
    """Driver posts a GPS sample for their active trip session."""
    assignment_id = pg._parse_uuid(assignment_id)
    if assignment_id is None:
        return {"ok": False, "error": "not_found", "message": "Duty was not found."}
    payload = payload if isinstance(payload, dict) else {}
    lat, lat_err = _parse_coord(payload.get("latitude"), "Latitude", -90, 90)
    if lat_err:
        return {"ok": False, "error": "invalid", "message": lat_err}
    lng, lng_err = _parse_coord(payload.get("longitude"), "Longitude", -180, 180)
    if lng_err:
        return {"ok": False, "error": "invalid", "message": lng_err}
    accuracy = _num(payload.get("accuracy_m"))
    if accuracy is not None and accuracy < 0:
        return {"ok": False, "error": "invalid", "message": "Accuracy cannot be negative."}
    recorded_at = payload.get("recorded_at")
    if recorded_at not in (None, ""):
        try:
            if isinstance(recorded_at, str):
                recorded = datetime.fromisoformat(recorded_at.replace("Z", "+00:00"))
            else:
                recorded = recorded_at
        except (TypeError, ValueError):
            return {"ok": False, "error": "invalid", "message": "recorded_at is not valid."}
    else:
        recorded = datetime.now(timezone.utc)
    if not isinstance(recorded, datetime):
        return {"ok": False, "error": "invalid", "message": "recorded_at is not valid."}
    if recorded.tzinfo is None:
        recorded = recorded.replace(tzinfo=timezone.utc)
    else:
        recorded = recorded.astimezone(timezone.utc)
    client_event_id_value = payload.get("client_event_id")
    client_event_id = None
    if client_event_id_value not in (None, ""):
        client_event_id = pg._parse_uuid(client_event_id_value)
        if client_event_id is None:
            return {"ok": False, "error": "invalid", "message": "client_event_id is not valid."}

    def work(cur):
        import psycopg

        cur.execute("SAVEPOINT gps_write")
        try:
            cur.execute(
                """
                SELECT s.id::text, s.started_at
                FROM trip_sessions s
                JOIN booking_assignments a ON a.id = s.assignment_id
                WHERE a.id = %s::uuid
                  AND a.driver_id = current_driver_id()
                  AND s.driver_id = current_driver_id()
                  AND s.status = 'active'
                FOR UPDATE OF s
                """,
                (assignment_id,),
            )
            session = cur.fetchone()
            if session is None:
                cur.execute("RELEASE SAVEPOINT gps_write")
                return {
                    "ok": False,
                    "error": "conflict",
                    "message": "Start the trip before sending GPS.",
                }
            timestamp_error = gps_timestamp_issue(recorded, session[1])
            if timestamp_error:
                cur.execute("RELEASE SAVEPOINT gps_write")
                return {"ok": False, "error": "invalid", "message": timestamp_error}
            duplicate = False
            if client_event_id:
                cur.execute(
                    """
                    SELECT EXISTS (
                        SELECT 1
                        FROM pg_attribute a
                        JOIN pg_class c ON c.oid = a.attrelid
                        JOIN pg_namespace n ON n.oid = c.relnamespace
                        WHERE n.nspname = 'public' AND c.relname = 'gps_positions'
                          AND a.attname = 'client_event_id'
                          AND a.attnum > 0 AND NOT a.attisdropped
                    )
                    """
                )
                if not cur.fetchone()[0]:
                    cur.execute("RELEASE SAVEPOINT gps_write")
                    return {
                        "ok": False,
                        "error": "gps_idempotency_unavailable",
                        "message": "GPS sync is waiting for the server's event-ID migration.",
                    }
                cur.execute(
                    """
                    INSERT INTO gps_positions (
                        trip_session_id, recorded_at, latitude, longitude, accuracy_m,
                        client_event_id
                    )
                    VALUES (%s::uuid, %s, %s, %s, %s, %s::uuid)
                    ON CONFLICT (trip_session_id, client_event_id)
                        WHERE client_event_id IS NOT NULL DO NOTHING
                    RETURNING id, recorded_at, latitude, longitude, accuracy_m
                    """,
                    (session[0], recorded, lat, lng, accuracy, client_event_id),
                )
                row = cur.fetchone()
                if row is None:
                    duplicate = True
                    cur.execute(
                        """
                        SELECT id, recorded_at, latitude, longitude, accuracy_m
                        FROM gps_positions
                        WHERE trip_session_id = %s::uuid AND client_event_id = %s::uuid
                        """,
                        (session[0], client_event_id),
                    )
                    row = cur.fetchone()
            else:
                cur.execute(
                    """
                    INSERT INTO gps_positions (
                        trip_session_id, recorded_at, latitude, longitude, accuracy_m
                    )
                    VALUES (%s::uuid, %s, %s, %s, %s)
                    RETURNING id, recorded_at, latitude, longitude, accuracy_m
                    """,
                    (session[0], recorded, lat, lng, accuracy),
                )
                row = cur.fetchone()
        except psycopg.Error as exc:
            cur.execute("ROLLBACK TO SAVEPOINT gps_write")
            cur.execute("RELEASE SAVEPOINT gps_write")
            message = getattr(getattr(exc, "diag", None), "message_primary", None) or str(exc)
            if "active" in (message or "").lower():
                return {
                    "ok": False,
                    "error": "conflict",
                    "message": "GPS is stored only while the trip is active.",
                }
            return {
                "ok": False,
                "error": "invalid",
                "message": "GPS point could not be saved.",
            }
        cur.execute("RELEASE SAVEPOINT gps_write")
        return {
            "ok": True,
            "point": {
                "id": row[0],
                "trip_session_id": session[0],
                "recorded_at": _iso(row[1]),
                "latitude": _num(row[2]),
                "longitude": _num(row[3]),
                "accuracy_m": _num(row[4]),
            },
            "duplicate": duplicate,
        }

    return _driver_work(user_id, work)


def list_assignment_trail(user_id, assignment_id):
    """Staff or driver: ordered GPS trail + distance summary for one duty."""
    assignment_id = pg._parse_uuid(assignment_id)
    if assignment_id is None:
        return {"ok": False, "error": "not_found", "message": "Duty was not found."}

    def work(cur):
        cur.execute(
            """
            SELECT s.id::text, s.status, s.started_at, s.ended_at,
                   a.id::text, b.id::text, b.source_booking_id, b.planned_start,
                   b.trip_date::text, b.pickup_time::text, b.cab_type,
                   d.display_name
            FROM trip_sessions s
            JOIN booking_assignments a ON a.id = s.assignment_id
            JOIN bookings b ON b.id = a.booking_id
            LEFT JOIN drivers d ON d.id = a.driver_id
            WHERE a.id = %s::uuid
            ORDER BY s.started_at DESC
            LIMIT 1
            """,
            (assignment_id,),
        )
        session = cur.fetchone()
        if session is None:
            return {"ok": False, "error": "not_found", "message": "No trip session for this duty."}
        cur.execute(
            """
            SELECT recorded_at, latitude, longitude, accuracy_m
            FROM gps_positions
            WHERE trip_session_id = %s::uuid
            ORDER BY recorded_at ASC
            """,
            (session[0],),
        )
        rows = cur.fetchall()
        points = [
            {
                "recorded_at": _iso(r[0]),
                "latitude": _num(r[1]),
                "longitude": _num(r[2]),
                "accuracy_m": _num(r[3]),
            }
            for r in rows
        ]
        gps_quality = assess_gps_trail(points, started_at=session[2], ended_at=session[3])
        hours = None
        if session[2] and session[3]:
            seconds = (session[3] - session[2]).total_seconds()
            if seconds >= 0:
                hours = round(seconds / 3600.0, 2)
        elif session[2] and session[1] == "active":
            seconds = (datetime.now(timezone.utc) - session[2]).total_seconds()
            if seconds >= 0:
                hours = round(seconds / 3600.0, 2)
        return {
            "ok": True,
            "assignment_id": session[4],
            "booking_id": session[5],
            "booking_reference": session[6] or session[5],
            "planned_start": session[7],
            "trip_date": session[8],
            "pickup_time": session[9],
            "cab_type": session[10],
            "driver_name": session[11],
            "trip_session": {
                "id": session[0],
                "status": session[1],
                "started_at": _iso(session[2]),
                "ended_at": _iso(session[3]),
            },
            "points": points,
            "point_count": len(points),
            "gps_km": gps_quality["gps_km"],
            "gps_quality_status": gps_quality["quality_status"],
            "gps_quality_issues": gps_quality["quality_issues"],
            "driver_hours": hours,
            "live": session[1] == "active",
        }

    # Drivers and staff both use authorized_transaction via actor helpers.
    done = pg.authorized_transaction(user_id, work)
    if not done:
        return None
    return done.get("result")


def list_live_positions(user_id):
    """Staff: latest GPS point for every active duty session in scope."""

    def work(cur):
        cur.execute(
            """
            SELECT DISTINCT ON (s.id)
                   s.id::text, s.started_at,
                   a.id::text, b.id::text, b.source_booking_id, b.planned_start,
                   b.trip_date::text, b.pickup_time::text, b.cab_type,
                   d.display_name,
                   g.recorded_at, g.latitude, g.longitude, g.accuracy_m
            FROM trip_sessions s
            JOIN booking_assignments a ON a.id = s.assignment_id
            JOIN bookings b ON b.id = a.booking_id
            LEFT JOIN drivers d ON d.id = a.driver_id
            LEFT JOIN gps_positions g ON g.trip_session_id = s.id
            WHERE s.status = 'active'
              AND s.session_origin = 'duty'
            ORDER BY s.id, g.recorded_at DESC NULLS LAST
            """
        )
        items = []
        for r in cur.fetchall():
            items.append(
                {
                    "trip_session_id": r[0],
                    "started_at": _iso(r[1]),
                    "assignment_id": r[2],
                    "booking_id": r[3],
                    "booking_reference": r[4] or r[3],
                    "planned_start": r[5],
                    "trip_date": r[6],
                    "pickup_time": r[7],
                    "cab_type": r[8],
                    "driver_name": r[9],
                    "last_point": None
                    if r[10] is None
                    else {
                        "recorded_at": _iso(r[10]),
                        "latitude": _num(r[11]),
                        "longitude": _num(r[12]),
                        "accuracy_m": _num(r[13]),
                    },
                }
            )
        return {"ok": True, "live_trips": items, "count": len(items)}

    return _actor_work(user_id, work)


def summarize_session_gps(cur, trip_session_id, started_at, ended_at):
    """Internal helper used when closing a trip."""
    cur.execute(
        """
        SELECT latitude, longitude, recorded_at, accuracy_m
        FROM gps_positions
        WHERE trip_session_id = %s::uuid
        ORDER BY recorded_at ASC
        """,
        (trip_session_id,),
    )
    rows = cur.fetchall()
    summary = assess_gps_trail([
        {
            "latitude": _num(r[0]),
            "longitude": _num(r[1]),
            "recorded_at": r[2],
            "accuracy_m": _num(r[3]),
        }
        for r in rows
    ], started_at=started_at, ended_at=ended_at)
    return {
        **summary,
        "first_at": _iso(rows[0][2]) if rows else None,
        "last_at": _iso(rows[-1][2]) if rows else None,
    }


def summarize_booking_gps(cur, booking_id):
    """Return the most recent closed duty trail for a booking, if present."""
    cur.execute(
        """
        SELECT s.id::text, s.started_at, s.ended_at
        FROM trip_sessions s
        JOIN booking_assignments a ON a.id = s.assignment_id
        WHERE a.booking_id = %s::uuid
          AND a.status = 'completed' AND s.session_origin = 'duty'
          AND s.status = 'closed'
        ORDER BY s.ended_at DESC NULLS LAST, s.started_at DESC
        LIMIT 1
        """,
        (booking_id,),
    )
    session = cur.fetchone()
    if session is None:
        return assess_gps_trail([])
    return summarize_session_gps(cur, *session)
