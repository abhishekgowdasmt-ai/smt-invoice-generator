"""Build public website insights from RAC XL 2026 JAN–NOV workbook.

Writes rac_public_insights.json next to this script. Safe for the public site:
no employee names, phones, or booking IDs — only aggregated counts.
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter, defaultdict
from datetime import datetime

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_XLSX = os.path.abspath(
    os.path.join(
        HERE,
        "..",
        "..",
        "..",
        "..",
        "..",
        "RAC XL 2026 JAN TO NOV 2026.xlsx",
    )
)
OUT_JSON = os.path.join(HERE, "rac_public_insights.json")

COLMAP = {
    "SL NO": "sl_no",
    "BOOKING ID": "booking_id",
    "DATE": "trip_date",
    "NAME": "driver_name",
    "CAB REG NO": "vehicle",
    "MOBIL NO": "mobile",
    "MOBILE NO": "mobile",
    "MOBILE": "mobile",
    "PLAND START": "start_area",
    "PLANNED START": "start_area",
    "END LOACTION": "route",
    "END LOCATION": "route",
    "PLAND END": "route",
    "PICKUP TIME": "pickup",
    "END TIME": "end",
    "TOTAL HRS SMT": "hours",
    "CAB TYPE": "cab_type",
    "EMP NAME": "employee",
    "START KM": "start_km",
    "END KM": "end_km",
    "SMT TOTAL KM": "km",
    "DUTY TYPE": "duty_type",
    "TOLL": "toll",
    "PARKING": "parking",
    "AMOUNT": "amount",
}

MONTH_HINT = {
    "JAN": 1,
    "FEB": 2,
    "MARCH": 3,
    "APRIL": 4,
    "MAY": 5,
    "JUNE": 6,
    "JULY": 7,
    "AUGUST": 8,
    "SEP": 9,
    "OCT": 10,
    "NOV": 11,
    "DEC": 12,
}
MONTH_NAMES = {
    1: "Jan",
    2: "Feb",
    3: "Mar",
    4: "Apr",
    5: "May",
    6: "Jun",
    7: "Jul",
    8: "Aug",
    9: "Sep",
    10: "Oct",
    11: "Nov",
    12: "Dec",
}


def norm(col):
    return re.sub(r"\s+", " ", str(col or "").strip().upper())


def clean(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return str(value).replace("\xa0", " ").strip()


def num(value, default=0.0):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return default
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    matches = re.findall(r"-?\d+(?:\.\d+)?", str(value).replace(",", ""))
    return float(matches[-1]) if matches else default


def sheet_month(name):
    up = str(name or "").upper()
    for key, month in MONTH_HINT.items():
        if key in up:
            return month
    return None


def cab_bucket(text):
    value = clean(text).upper()
    if not value:
        return "Other"
    # Guard against shifted columns (time/km values landing in CAB TYPE).
    if re.search(r"\d{1,2}:\d{2}", value) or re.fullmatch(r"[\d.]+", value):
        return "Other"
    if "CRYST" in value or "INNOVA" in value:
        return "Innova / Crysta"
    if "ERTIGA" in value or "ERTGA" in value:
        return "Ertiga"
    if "EV" in value or "TIGOR" in value or "BYD" in value:
        return "Electric"
    if "SEDAN" in value or "DZIRE" in value:
        return "Sedan"
    if "SUV" in value:
        return "SUV"
    if "URBANIA" in value or "BUS" in value:
        return "Shuttle / Bus"
    return "Other"


def duty_bucket(text):
    value = clean(text).upper().replace(" ", "")
    if "AIRPORT" in value:
        return "Airport"
    if "12HRS" in value or "12HR" in value:
        return "12-hour duty"
    if "8HRS" in value or "8HR" in value:
        return "8-hour duty"
    if "LOCAL" in value:
        return "Local"
    if not value:
        return "Other"
    return "Other"


def area_key(text):
    value = clean(text).upper()
    value = re.sub(r"[^A-Z0-9 ]", " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    aliases = [
        ("WHITE FIELD", "Whitefield"),
        ("WHITEFIELD", "Whitefield"),
        ("ELECTRONIC CITY", "Electronic City"),
        ("E CITY", "Electronic City"),
        ("MANYATA", "Manyata"),
        ("HEBBAL", "Hebbal"),
        ("BAGALUR", "Bagalur"),
        ("AIRPORT", "Airport"),
        ("TERMINAL", "Airport"),
        ("KORAMANGALA", "Koramangala"),
        ("KORMANGALA", "Koramangala"),
        ("SARJAPUR", "Sarjapur"),
        ("YELAHANKA", "Yelahanka"),
        ("NAGAVARA", "Nagavara"),
        ("NAAGAVARA", "Nagavara"),
        ("OUTER RING", "Outer Ring Road"),
        ("JP NAGAR", "JP Nagar"),
        ("RAJAJI", "Rajaji Nagar"),
        ("KADUGODI", "Kadugodi"),
        ("ATTIBELE", "Attibele"),
        ("ANEKAL", "Anekal"),
        ("HARLUR", "Harlur"),
        ("HOODI", "Hoodi"),
        ("YESHWANTH", "Yeshwanthpur"),
        ("BELLANDUR", "Bellandur"),
        ("KATTIGENAHALLI", "Kattigenahalli"),
        ("KATTIGEHALLI", "Kattigenahalli"),
        ("MAHADEV", "Mahadevapura"),
        ("MAHADAV", "Mahadevapura"),
    ]
    for needle, label in aliases:
        if needle in value:
            return label
    parts = value.split()
    if not parts:
        return "Other"
    return " ".join(parts[:2]).title()


def is_header_row(values):
    cells = [norm(x) for x in values]
    return "BOOKING ID" in cells and ("DATE" in cells or "NAME" in cells)


def parse_workbook(path):
    rows = []
    xl = pd.ExcelFile(path)
    for sheet in xl.sheet_names:
        raw = pd.read_excel(xl, sheet_name=sheet, header=None)
        header_idxs = [i for i in range(len(raw)) if is_header_row(list(raw.iloc[i].values))]
        if not header_idxs:
            continue
        month = sheet_month(sheet)
        for hi, header_i in enumerate(header_idxs):
            headers = [norm(x) for x in list(raw.iloc[header_i].values)]
            end = header_idxs[hi + 1] if hi + 1 < len(header_idxs) else len(raw)
            for i in range(header_i + 1, end):
                rec = list(raw.iloc[i].values)
                data = {}
                for col, header in enumerate(headers):
                    key = COLMAP.get(header)
                    if key and col < len(rec):
                        data[key] = rec[col]
                booking_id = clean(data.get("booking_id"))
                amount = num(data.get("amount"))
                km = num(data.get("km"))
                driver = clean(data.get("driver_name"))
                vehicle = re.sub(r"[^A-Z0-9]", "", clean(data.get("vehicle")).upper())
                if not booking_id and amount == 0 and km == 0 and not driver:
                    continue
                if norm(data.get("booking_id")) == "BOOKING ID":
                    continue
                rows.append(
                    {
                        "sheet_month": month,
                        "driver": driver,
                        "vehicle": vehicle,
                        "start_area": area_key(data.get("start_area")),
                        "cab_type": cab_bucket(data.get("cab_type")),
                        "duty_type": duty_bucket(data.get("duty_type")),
                        "km": max(0.0, km),
                        "amount": max(0.0, amount),
                    }
                )
    return rows


def build_insights(rows, source_name):
    by_month = defaultdict(
        lambda: {"trips": 0, "km": 0.0, "amount": 0.0, "drivers": set(), "vehicles": set()}
    )
    cab_counts = Counter()
    duty_counts = Counter()
    area_counts = Counter()
    drivers = set()
    vehicles = set()
    total_km = 0.0
    total_amt = 0.0

    for row in rows:
        month = row["sheet_month"] or 0
        bucket = by_month[month]
        bucket["trips"] += 1
        bucket["km"] += row["km"]
        bucket["amount"] += row["amount"]
        if row["driver"]:
            key = row["driver"].upper()
            bucket["drivers"].add(key)
            drivers.add(key)
        if row["vehicle"]:
            bucket["vehicles"].add(row["vehicle"])
            vehicles.add(row["vehicle"])
        cab_counts[row["cab_type"]] += 1
        duty_counts[row["duty_type"]] += 1
        if row["start_area"] != "Other":
            area_counts[row["start_area"]] += 1
        total_km += row["km"]
        total_amt += row["amount"]

    months = []
    for month in range(1, 12):
        bucket = by_month[month]
        months.append(
            {
                "month": MONTH_NAMES[month],
                "month_num": month,
                "trips": bucket["trips"],
                "km": int(round(bucket["km"])),
                "amount": int(round(bucket["amount"])),
                "drivers": len(bucket["drivers"]),
                "vehicles": len(bucket["vehicles"]),
            }
        )

    trip_count = len(rows)
    peak = max(months, key=lambda item: item["trips"]) if months else None

    def top_n(counter, limit=8):
        return [{"name": name, "count": count} for name, count in counter.most_common(limit)]

    return {
        "source": os.path.basename(source_name),
        "period_label": "Jan–Nov 2026",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "totals": {
            "trips": trip_count,
            "km": int(round(total_km)),
            "revenue_inr": int(round(total_amt)),
            "drivers": len(drivers),
            "vehicles": len(vehicles),
            "avg_km_per_trip": round(total_km / trip_count, 1) if trip_count else 0,
            "avg_amount_per_trip": int(round(total_amt / trip_count)) if trip_count else 0,
            "peak_month": peak["month"] if peak else "",
            "peak_month_trips": peak["trips"] if peak else 0,
        },
        "monthly": months,
        "cab_mix": top_n(cab_counts, 6),
        "duty_mix": top_n(duty_counts, 6),
        "top_start_areas": top_n(area_counts, 8),
        "public_blurb": {
            "headline": "Eleven months of Bengaluru duties, measured",
            "summary": (
                "Figures below come from SMT duty sheets for January through November 2026: "
                "completed trips, kilometres run, cab mix, and the corridors we start from most often."
            ),
        },
    }


def main(xlsx_path=None):
    path = xlsx_path or os.environ.get("SMT_RAC_XL_PATH") or DEFAULT_XLSX
    if not os.path.isfile(path):
        raise SystemExit("RAC workbook not found: %s" % path)
    rows = parse_workbook(path)
    insights = build_insights(rows, path)
    with open(OUT_JSON, "w", encoding="utf-8") as handle:
        json.dump(insights, handle, indent=2)
    print("trips=%s km=%s wrote=%s" % (insights["totals"]["trips"], insights["totals"]["km"], OUT_JSON))
    return OUT_JSON


if __name__ == "__main__":
    main()
