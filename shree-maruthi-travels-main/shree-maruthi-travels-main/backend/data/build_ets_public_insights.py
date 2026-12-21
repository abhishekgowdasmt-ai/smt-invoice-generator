"""Build public ETS insights from the three corporate Excel workbooks.

Sources (git repo root):
  - GOLDEN ICON TRAVELS PAYMENT DETAILS(1).xlsx  -> Amazon BTP / WTC package ETS
  - TCS COMPANY BILLING.xlsx                     -> TCS km-based ETS
  - PAREXEL MAY.xlsx                             -> PAREXEL trip-based ETS

The public JSON keeps aggregates only: no driver names, registrations,
diesel advances, TDS, EMI, penalties, or per-vehicle payables.
"""
from __future__ import annotations

import json
import os
import re
from collections import Counter, defaultdict
from datetime import datetime

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
OUT_JSON = os.path.join(HERE, "ets_public_insights.json")

AMAZON_FILE = os.path.join(REPO_ROOT, "GOLDEN ICON TRAVELS PAYMENT DETAILS(1).xlsx")
TCS_FILE = os.path.join(REPO_ROOT, "TCS COMPANY BILLING.xlsx")
PAREXEL_FILE = os.path.join(REPO_ROOT, "PAREXEL MAY.xlsx")

# KA plates with optional dashes/spaces and extra month notes after the number.
REG_RE = re.compile(
    r"KA[\s\-]*\d{1,2}[\s\-]*[A-Z]{0,3}[\s\-]*\d{3,4}",
    re.I,
)
# Longer names first so JANUARY is not read as JAN, and MARUTHI is never a month.
MONTH_WORDS = (
    ("JANAVARY", 1),
    ("JANUARY", 1),
    ("FEBRUARY", 2),
    ("SEPTEMBER", 9),
    ("SPETEMBER", 9),
    ("OCTOBER", 10),
    ("NOVEMBER", 11),
    ("DECEMBER", 12),
    ("AUGUST", 8),
    ("AUGEST", 8),
    ("MARCH", 3),
    ("APRIL", 4),
    ("APREL", 4),
    ("JUNE", 6),
    ("JULY", 7),
    ("JAN", 1),
    ("FEB", 2),
    ("MAR", 3),
    ("APR", 4),
    ("MAY", 5),
    ("JUN", 6),
    ("JUL", 7),
    ("AUG", 8),
    ("SEP", 9),
    ("SPE", 9),
    ("OCT", 10),
    ("NOV", 11),
    ("DEC", 12),
)
MONTH_SHORT = {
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
AMAZON_2026_START = "JANAVARY"


def clean(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).replace("\xa0", " ").strip()


def as_number(value):
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    text = str(value).replace(",", "").strip()
    if not text:
        return None
    matches = re.findall(r"-?\d+(?:\.\d+)?", text)
    if not matches:
        return None
    return float(matches[-1])


def norm_reg(text):
    match = REG_RE.search(clean(text).upper())
    if not match:
        return ""
    return re.sub(r"[^A-Z0-9]", "", match.group(0).upper())


def month_from_text(text):
    up = clean(text).upper()
    for word, month in MONTH_WORDS:
        if re.search(r"(^|[^A-Z])" + word + r"([^A-Z]|$)", up):
            return month
    return None


def year_from_text(text):
    """Read a year from a label. Bare 26 is a package-day count, not a year."""
    up = clean(text).upper()
    if "2026" in up:
        return 2026
    if "2025" in up:
        return 2025
    if re.search(
        r"(JAN(?:UARY|AVARY)?|FEB(?:RUARY)?|MAR(?:CH)?|APR(?:IL)?|APREL|MAY|JUN(?:E)?|JUL(?:Y)?|AUG(?:UST|EST)?|SEP(?:TEMBER)?|SPE(?:TEMBER)?|OCT(?:OBER)?|NOV(?:EMBER)?|DEC(?:EMBER)?)\s*26\b",
        up,
    ):
        return 2026
    return None


def amazon_sheet_period(sheet_name, seen_2026):
    up = clean(sheet_name).upper()
    month = month_from_text(up)
    year = 2026 if seen_2026 or "2026" in up or "26" in up else 2025
    if up == AMAZON_2026_START:
        year = 2026
    return year, month


def campus_from_text(text):
    up = clean(text).upper()
    if "WTC" in up:
        return "Amazon WTC"
    if "BTP" in up:
        return "Amazon BTP"
    if "AMEZON" in up or "AMAZON" in up:
        return "Amazon"
    return ""


def package_class(label, amount):
    text = clean(label).upper()
    if "ERTIGA" in text:
        return "Ertiga"
    if "SUV" in text or "INNOVA" in text:
        return "SUV / Innova"
    if "SEDAN" in text:
        return "Sedan"
    cost = as_number(amount) or 0
    if 85000 <= cost <= 89000:
        return "SUV / Innova"
    if 65000 <= cost <= 69000:
        return "Ertiga"
    if 45000 <= cost <= 64000:
        return "Sedan"
    return "Other"


def right_number(raw, row, col, span=4):
    cols = raw.shape[1]
    for cc in range(col + 1, min(cols, col + span + 1)):
        value = as_number(raw.iat[row, cc])
        if value is not None:
            return value
    return None


def month_label(year, month):
    if not month:
        return ""
    return "%s %s" % (MONTH_SHORT[month], str(year)[2:])


def next_block_stop(raw, start_row, col, max_rows=22):
    rows = raw.shape[0]
    stop = min(rows, start_row + max_rows)
    for rr in range(start_row + 1, stop):
        if norm_reg(raw.iat[rr, col]):
            return rr
        # A new campus header in this column usually starts the next block.
        label = clean(raw.iat[rr, col]).upper()
        if rr > start_row + 3 and ("AMEZON" in label or "AMAZON" in label or label.startswith("SHREE MARUTHI")):
            return rr
    return stop


def parse_amazon(path):
    xl = pd.ExcelFile(path)
    records = []
    seen_2026 = False
    for sheet in xl.sheet_names:
        up = clean(sheet).upper()
        if up == AMAZON_2026_START:
            seen_2026 = True
        year, month = amazon_sheet_period(sheet, seen_2026)
        raw = pd.read_excel(xl, sheet_name=sheet, header=None)
        rows, cols = raw.shape
        sheet_campus = ""
        sheet_year = year
        for r in range(min(rows, 6)):
            for c in range(cols):
                text = clean(raw.iat[r, c])
                sheet_campus = sheet_campus or campus_from_text(text)
        for r in range(rows):
            for c in range(cols):
                reg = norm_reg(raw.iat[r, c])
                if not reg:
                    continue
                stop = next_block_stop(raw, r, c)
                campus = campus_from_text(raw.iat[r, c]) or sheet_campus or "Amazon"
                klass = "Other"
                package_cost = None
                package_days = 0.0
                working_days = None
                extra_sedan_days = 0.0
                package_amount = 0.0
                rec_year = year
                for rr in range(r + 1, stop):
                    label = clean(raw.iat[rr, c])
                    up_label = label.upper()
                    value = right_number(raw, rr, c)
                    found_campus = campus_from_text(label)
                    if found_campus:
                        campus = found_campus
                    # Sheet order is the month/year source. Copied labels such as
                    # DECEMBER-2025 on the January 2026 sheet must not move the duty.
                    if up_label.startswith("PACKAGE COST"):
                        klass = package_class(label, value)
                        package_cost = value
                    elif found_campus and value and klass == "Other":
                        klass = package_class(label, value)
                        package_cost = value
                    if up_label.startswith("PACKAGE DAYS"):
                        package_days = value or 0.0
                    if "DAYS WORKING" in up_label:
                        days = value or 0.0
                        if working_days is None:
                            working_days = days
                        else:
                            extra_sedan_days += days
                    if up_label.startswith("TOTAL PACKAGE AMOUNT") and package_amount == 0:
                        package_amount = value or 0.0
                working_days = float(working_days or 0.0)
                if working_days <= 0 and package_amount <= 0:
                    continue
                if klass == "Other" and package_cost:
                    klass = package_class("", package_cost)
                records.append(
                    {
                        "year": rec_year or year,
                        "month": month or 0,
                        "campus": campus,
                        "vehicle": reg,
                        "cab_class": klass,
                        "working_days": working_days,
                        "package_days": package_days,
                        "extra_sedan_days": extra_sedan_days,
                    }
                )
    # One package per vehicle/campus/month.
    unique = {}
    for row in records:
        key = (row["year"], row["month"], row["vehicle"], row["campus"])
        prev = unique.get(key)
        if prev is None or row["working_days"] >= prev["working_days"]:
            unique[key] = row
    return list(unique.values())


def parse_tcs(path):
    xl = pd.ExcelFile(path)
    records = []
    for sheet in xl.sheet_names:
        year, month = 2026, month_from_text(sheet)
        raw = pd.read_excel(xl, sheet_name=sheet, header=None)
        rows, cols = raw.shape
        for r in range(rows):
            for c in range(cols):
                if "TCS" in clean(raw.iat[r, c]).upper():
                    year = year_from_text(raw.iat[r, c]) or year
                    month = month_from_text(raw.iat[r, c]) or month
        for r in range(rows):
            for c in range(cols):
                reg = norm_reg(raw.iat[r, c])
                if not reg:
                    continue
                km = 0.0
                days = 0.0
                rate = 15.0
                stop = next_block_stop(raw, r, c, max_rows=16)
                for rr in range(r + 1, stop):
                    label = clean(raw.iat[rr, c]).upper()
                    value = right_number(raw, rr, c, span=5) or 0.0
                    if "KM COST" in label:
                        rate = value or rate
                    elif "WORKING DAYS" in label:
                        days = value
                    elif "KM DRIVEN" in label:
                        km = value
                if km <= 0 and days <= 0:
                    continue
                records.append(
                    {
                        "year": year,
                        "month": month or 0,
                        "vehicle": reg,
                        "km": km,
                        "working_days": days,
                        "rate": rate or 15.0,
                    }
                )
    unique = {}
    for row in records:
        key = (row["year"], row["month"], row["vehicle"])
        unique[key] = row
    return list(unique.values())


def escort_count(label, amount):
    text = clean(label)
    match = re.search(r"/\s*0*(\d+)", text)
    if match:
        return float(match.group(1))
    value = as_number(amount) or 0.0
    if value:
        return round(value / 325.0)
    return 0.0


def parse_parexel(path):
    xl = pd.ExcelFile(path)
    records = []
    for sheet in xl.sheet_names:
        year, month = 2026, month_from_text(sheet)
        raw = pd.read_excel(xl, sheet_name=sheet, header=None)
        rows, cols = raw.shape
        # Sheet name is the reliable month. Headers say MARUTHI, which is not March.
        month = month_from_text(sheet) or month
        for r in range(min(rows, 2)):
            for c in range(cols):
                text = clean(raw.iat[r, c])
                if "PAREXEL" in text.upper():
                    year = year_from_text(text) or year
        for r in range(rows):
            for c in range(cols):
                reg = norm_reg(raw.iat[r, c])
                if not reg:
                    continue
                trips = 0.0
                escort = 0.0
                days = 0.0
                stop = next_block_stop(raw, r, c, max_rows=16)
                for rr in range(r + 1, stop):
                    label = clean(raw.iat[rr, c]).upper()
                    value = right_number(raw, rr, c, span=3) or 0.0
                    if "DAYS WORKING" in label:
                        days = value
                    elif "NO. OF TRIPS" in label or "NO OF TRIPS" in label:
                        trips = value
                    elif label.startswith("ESCORT"):
                        escort = escort_count(raw.iat[rr, c], value)
                if trips <= 0:
                    continue
                records.append(
                    {
                        "year": year,
                        "month": month or 0,
                        "vehicle": reg,
                        "trips": trips,
                        "escort_trips": escort,
                        "working_days": days,
                    }
                )
    # Keep every billed block. The same plate can appear twice in one month.
    return records


def bar_rows(rows, value_key):
    peak = max((row[value_key] for row in rows), default=1) or 1
    out = []
    for row in rows:
        item = dict(row)
        value = int(item.get(value_key) or 0)
        item["bar_pct"] = max(4, int(round(100.0 * value / peak))) if value else 0
        out.append(item)
    return out


def build(amazon, tcs, parexel):
    amazon_vehicles = {row["vehicle"] for row in amazon}
    amazon_2026 = [row for row in amazon if row["year"] == 2026]
    amazon_2025 = [row for row in amazon if row["year"] == 2025]
    amazon_months = sorted({(row["year"], row["month"]) for row in amazon if row["month"]})
    amazon_months_2026 = sorted({(row["year"], row["month"]) for row in amazon_2026 if row["month"]})
    campus_counts = Counter(row["campus"] for row in amazon if row["campus"] != "Amazon")
    class_counts = Counter(row["cab_class"] for row in amazon)
    working_days = sum(row["working_days"] for row in amazon)
    working_days_2026 = sum(row["working_days"] for row in amazon_2026)
    extra_sedan_days = sum(row["extra_sedan_days"] for row in amazon)
    vehicle_months = len(amazon)

    by_month = defaultdict(lambda: {"packages": 0, "vehicles": set(), "working_days": 0.0})
    for row in amazon:
        key = (row["year"], row["month"])
        by_month[key]["packages"] += 1
        by_month[key]["vehicles"].add(row["vehicle"])
        by_month[key]["working_days"] += row["working_days"]

    amazon_monthly = []
    for year, month in amazon_months:
        bucket = by_month[(year, month)]
        amazon_monthly.append(
            {
                "label": month_label(year, month),
                "year": year,
                "month": month,
                "packages": bucket["packages"],
                "vehicles": len(bucket["vehicles"]),
                "working_days": int(round(bucket["working_days"])),
            }
        )
    amazon_monthly_2026 = [row for row in amazon_monthly if row["year"] == 2026]
    peak_amazon = max(amazon_monthly_2026, key=lambda row: row["vehicles"], default=None)

    tcs_km = sum(row["km"] for row in tcs)
    tcs_days = sum(row["working_days"] for row in tcs)
    tcs_vehicles = {row["vehicle"] for row in tcs}
    tcs_months = sorted({(row["year"], row["month"]) for row in tcs if row["month"]})
    tcs_by = defaultdict(lambda: {"km": 0.0, "days": 0.0, "vehicles": set()})
    for row in tcs:
        key = (row["year"], row["month"])
        tcs_by[key]["km"] += row["km"]
        tcs_by[key]["days"] += row["working_days"]
        tcs_by[key]["vehicles"].add(row["vehicle"])
    tcs_monthly = []
    for year, month in tcs_months:
        bucket = tcs_by[(year, month)]
        tcs_monthly.append(
            {
                "label": month_label(year, month),
                "km": int(round(bucket["km"])),
                "working_days": int(round(bucket["days"])),
                "vehicles": len(bucket["vehicles"]),
            }
        )

    parexel_trips = sum(row["trips"] for row in parexel)
    parexel_escort = sum(row["escort_trips"] for row in parexel)
    parexel_vehicles = {row["vehicle"] for row in parexel}
    parexel_months = sorted({(row["year"], row["month"]) for row in parexel if row["month"]})
    p_by = defaultdict(lambda: {"trips": 0.0, "escort": 0.0, "vehicles": set()})
    for row in parexel:
        key = (row["year"], row["month"])
        p_by[key]["trips"] += row["trips"]
        p_by[key]["escort"] += row["escort_trips"]
        p_by[key]["vehicles"].add(row["vehicle"])
    parexel_monthly = []
    for year, month in parexel_months:
        bucket = p_by[(year, month)]
        parexel_monthly.append(
            {
                "label": month_label(year, month),
                "trips": int(round(bucket["trips"])),
                "escort_trips": int(round(bucket["escort"])),
                "vehicles": len(bucket["vehicles"]),
            }
        )
    peak_parexel = max(parexel_monthly, key=lambda row: row["trips"], default=None)

    class_total = sum(class_counts.values()) or 1
    cab_mix = [
        {"name": name, "count": count, "pct": int(round(100.0 * count / class_total))}
        for name, count in class_counts.most_common()
        if name != "Other"
    ]
    campus_total = sum(campus_counts.values()) or 1
    campuses = [
        {"name": name, "count": count, "pct": int(round(100.0 * count / campus_total))}
        for name, count in campus_counts.most_common()
    ]

    clients = [
        {
            "name": "Amazon",
            "model": "Monthly package",
            "campuses": "BTP and WTC",
            "detail": "Campus cars on a fixed monthly package, counted by days the vehicle actually ran.",
            "metric": vehicle_months,
            "metric_label": "vehicle-months delivered",
        },
        {
            "name": "PAREXEL",
            "model": "Per trip",
            "campuses": "Employee trips",
            "detail": "Trip billing for staff movement, with escort trips when the roster needs them.",
            "metric": int(round(parexel_trips)),
            "metric_label": "trips completed",
        },
        {
            "name": "TCS",
            "model": "Per kilometre",
            "campuses": "X-Press duties",
            "detail": "Corporate km billing at a fixed ₹15 per kilometre on the logged duties.",
            "metric": int(round(tcs_km)),
            "metric_label": "kilometres logged",
        },
    ]

    first_month = month_label(*amazon_months[0]) if amazon_months else ""
    last_month = month_label(*amazon_months[-1]) if amazon_months else ""

    return {
        "period_label": "%s – %s" % (first_month, last_month) if first_month else "2025–2026",
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "sources": [
            "Amazon campus ETS workbook",
            "PAREXEL trip workbook",
            "TCS km billing workbook",
        ],
        "totals": {
            "corporate_accounts": 3,
            "amazon_vehicle_months": vehicle_months,
            "amazon_vehicle_months_2025": len(amazon_2025),
            "amazon_vehicle_months_2026": len(amazon_2026),
            "amazon_vehicles": len(amazon_vehicles),
            "amazon_working_days": int(round(working_days)),
            "amazon_working_days_2026": int(round(working_days_2026)),
            "amazon_extra_sedan_days": int(round(extra_sedan_days)),
            "amazon_months": len(amazon_months),
            "amazon_months_2026": len(amazon_months_2026),
            "amazon_peak_month": peak_amazon["label"] if peak_amazon else "",
            "amazon_peak_vehicles": peak_amazon["vehicles"] if peak_amazon else 0,
            "parexel_trips": int(round(parexel_trips)),
            "parexel_escort_trips": int(round(parexel_escort)),
            "parexel_vehicles": len(parexel_vehicles),
            "parexel_months": len(parexel_months),
            "parexel_peak_month": peak_parexel["label"] if peak_parexel else "",
            "parexel_peak_trips": peak_parexel["trips"] if peak_parexel else 0,
            "tcs_km": int(round(tcs_km)),
            "tcs_working_days": int(round(tcs_days)),
            "tcs_vehicles": len(tcs_vehicles),
            "tcs_months": len(tcs_months),
            "tcs_rate_inr": 15,
            "ets_vehicles": len(amazon_vehicles | tcs_vehicles | parexel_vehicles),
        },
        "amazon_monthly": bar_rows(amazon_monthly, "vehicles"),
        "amazon_monthly_2026": bar_rows(amazon_monthly_2026, "vehicles"),
        "amazon_cab_mix": cab_mix,
        "amazon_campuses": campuses,
        "parexel_monthly": bar_rows(parexel_monthly, "trips"),
        "tcs_monthly": tcs_monthly,
        "clients": clients,
        "public_blurb": {
            "headline": "Corporate ETS already running",
            "summary": (
                "These figures come from SMT employee-transport workbooks: Amazon campus packages, "
                "PAREXEL trip duties, and TCS kilometre billing. Aggregates only."
            ),
        },
    }


def main():
    for path in (AMAZON_FILE, TCS_FILE, PAREXEL_FILE):
        if not os.path.isfile(path):
            raise SystemExit("Missing workbook: %s" % path)
    amazon = parse_amazon(AMAZON_FILE)
    tcs = parse_tcs(TCS_FILE)
    parexel = parse_parexel(PAREXEL_FILE)
    insights = build(amazon, tcs, parexel)
    with open(OUT_JSON, "w", encoding="utf-8") as handle:
        json.dump(insights, handle, indent=2)
    print(
        "amazon_packages=%s vehicles=%s days=%s parexel_trips=%s tcs_km=%s wrote=%s"
        % (
            insights["totals"]["amazon_vehicle_months"],
            insights["totals"]["ets_vehicles"],
            insights["totals"]["amazon_working_days"],
            insights["totals"]["parexel_trips"],
            insights["totals"]["tcs_km"],
            OUT_JSON,
        )
    )
    print("amazon_monthly_2026", insights["amazon_monthly_2026"])
    print("parexel_monthly", insights["parexel_monthly"])
    print("tcs_monthly", insights["tcs_monthly"])
    print("cab_mix", insights["amazon_cab_mix"])
    print("campuses", insights["amazon_campuses"])
    return OUT_JSON


if __name__ == "__main__":
    main()
