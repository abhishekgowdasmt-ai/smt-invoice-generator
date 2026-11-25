"""Live GPS ingestion and trail reads for active duty trips.

Uses existing public.gps_positions + trip_sessions (baseline schema).
Drivers may insert only while their session is active (RLS + trigger).
Staff may read trails for bookings in their branches.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

import dev_postgres as pg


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
        return float(value)
    except (TypeError, ValueError):
        return None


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
    if recorded_at:
        try:
            if isinstance(recorded_at, str):
                recorded = datetime.fromisoformat(recorded_at.replace("Z", "+00:00"))
            else:
                recorded = recorded_at
        except (TypeError, ValueError):
            return {"ok": False, "error": "invalid", "message": "recorded_at is not valid."}
    else:
        recorded = datetime.now(timezone.utc)

    def work(cur):
        import psycopg

        cur.execute("SAVEPOINT gps_write")
        try:
            cur.execute(
                """
                SELECT s.id::text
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
            cur.execute(
                """
                INSERT INTO gps_positions (
                    trip_session_id, recorded_at, latitude, longitude, accuracy_m
                )
                VALUES (%s::uuid, %s, %s, %s, %s)
                RETURNING id, recorded_at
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
                "latitude": lat,
                "longitude": lng,
                "accuracy_m": accuracy,
            },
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
        coords = [(p["latitude"], p["longitude"]) for p in points]
        gps_km = trail_distance_km(coords)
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
            "gps_km": gps_km,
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


def summarize_session_gps(cur, trip_session_id):
    """Internal helper used when closing a trip."""
    cur.execute(
        """
        SELECT latitude, longitude, recorded_at
        FROM gps_positions
        WHERE trip_session_id = %s::uuid
        ORDER BY recorded_at ASC
        """,
        (trip_session_id,),
    )
    rows = cur.fetchall()
    coords = [(_num(r[0]), _num(r[1])) for r in rows]
    return {
        "point_count": len(rows),
        "gps_km": trail_distance_km(coords),
        "first_at": _iso(rows[0][2]) if rows else None,
        "last_at": _iso(rows[-1][2]) if rows else None,
    }
