#!/usr/bin/env python3
"""Medicine Schedule Reminder — organize medication schedules and
reminder notifications.

Architecture
------------
This module is the **service layer**: pure functions that own the data
and the rules (``load_medicines`` / ``save_medicines`` plus
``add_medicine``, ``log_dose``, ``todays_schedule`` and friends). They
raise :class:`MedicineError` on bad input or a missing medicine
instead of printing or exiting, so the command-line app and the Flask
web app (``app.py``) can both use them.

The ``cmd_*`` functions at the bottom are thin command-line wrappers:
they turn parsed arguments into service calls and print the results.
``app.py`` does the same for HTTP requests.

Medicines are stored in ``medicines.json`` next to this file. Standard
library only. Reminders are computed from the schedule: a dose is
"due" in the hour before its time, "overdue" once its time has passed
untaken, and "taken" once logged.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, time, timedelta

DATA_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "medicines.json")

# A dose counts as "due" this many minutes before its scheduled time,
# and "overdue" once its time has passed.
DUE_WINDOW_MINUTES = 60


class MedicineError(ValueError):
    """Raised when a medicine operation is invalid."""


# ---------------------------------------------------------------------------
# Persistence
# ---------------------------------------------------------------------------

def load_medicines() -> list[dict]:
    """Load all medicines from :data:`DATA_FILE`.

    Returns an empty list when the file does not exist yet, and also
    when it is corrupted (a warning is printed to stderr in that case).
    """
    if not os.path.exists(DATA_FILE):
        return []
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        try:
            data = json.load(f)
        except json.JSONDecodeError:
            print(f"Warning: {DATA_FILE} is corrupted; starting with an "
                  "empty list.", file=sys.stderr)
            return []
    return data if isinstance(data, list) else []


def save_medicines(medicines: list[dict]) -> None:
    """Persist ``medicines`` to :data:`DATA_FILE` as indented JSON."""
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(medicines, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# Pure helpers (no I/O)
# ---------------------------------------------------------------------------

def parse_date(value: str, name: str = "date") -> date:
    """Parse a ``YYYY-MM-DD`` string into a :class:`datetime.date`.

    Raises :class:`MedicineError` on bad input.
    """
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        raise MedicineError(f"invalid {name} {value!r}: expected YYYY-MM-DD")


def parse_time(value: str) -> time:
    """Parse an ``HH:MM`` string into a :class:`datetime.time`.

    Raises :class:`MedicineError` on bad input.
    """
    try:
        return datetime.strptime(value.strip(), "%H:%M").time()
    except ValueError:
        raise MedicineError(f"invalid time {value!r}: expected HH:MM "
                            "(24-hour, e.g. 08:30)")


def parse_times(values: list[str]) -> list[str]:
    """Parse and validate a list of ``HH:MM`` strings.

    Returns the times sorted and de-duplicated as ``"HH:MM"`` strings.
    Raises :class:`MedicineError` on an empty list or a bad time.
    """
    if not values:
        raise MedicineError("At least one dose time is required "
                            "(e.g. --time 08:00 --time 20:00).")
    parsed = sorted({parse_time(v) for v in values})
    return [t.strftime("%H:%M") for t in parsed]


def next_id(medicines: list[dict]) -> int:
    """Return the next free medicine id for ``medicines``."""
    return max((m["id"] for m in medicines), default=0) + 1


def find_medicine(medicines: list[dict], medicine_id: int) -> dict | None:
    """Return the medicine with ``medicine_id``, or ``None``."""
    for medicine in medicines:
        if medicine["id"] == medicine_id:
            return medicine
    return None


def is_active(medicine: dict, today: date | None = None) -> bool:
    """Return True when the medicine's course covers ``today``."""
    today = today or date.today()
    start = parse_date(medicine["start_date"])
    end = parse_date(medicine["end_date"]) if medicine.get("end_date") else None
    return start <= today and (end is None or today <= end)


def dose_status(scheduled: time, taken: bool,
                now: time | None = None) -> tuple[str, str]:
    """Return ``(label, badge)`` for one scheduled dose.

    Labels are ``"Taken"``, ``"Overdue"`` (time passed, not taken),
    ``"Due now"`` (within the hour before the time) or ``"Upcoming"``.
    """
    now = now or datetime.now().time()
    if taken:
        return "Taken", "green"
    due_start = (datetime.combine(date.today(), scheduled)
                 - timedelta(minutes=DUE_WINDOW_MINUTES)).time()
    if now >= scheduled:
        return "Overdue", "red"
    if now >= due_start:
        return "Due now", "amber"
    return "Upcoming", "gray"


def format_medicine(medicine: dict) -> str:
    """Render one medicine as a multi-line string for the CLI."""
    end = medicine.get("end_date") or "ongoing"
    return (
        f"[{medicine['id']}] {medicine['name']} — {medicine['dosage']}\n"
        f"    times: {', '.join(medicine['times'])} | "
        f"{medicine['start_date']} to {end}"
        f"{' | ' + medicine['notes'] if medicine.get('notes') else ''}"
    )


# ---------------------------------------------------------------------------
# Service operations
# ---------------------------------------------------------------------------

def add_medicine(name: str, dosage: str, times: list[str],
                 start_date: date | None = None,
                 end_date: date | None = None,
                 notes: str = "") -> dict:
    """Create a medicine schedule, persist it and return it.

    Raises :class:`MedicineError` when the name or dosage is blank,
    no dose time is given, or the end date is before the start date.
    """
    name = name.strip()
    if not name:
        raise MedicineError("Name is required.")
    dosage = dosage.strip()
    if not dosage:
        raise MedicineError("Dosage is required (e.g. '500 mg').")
    times = parse_times(times)
    start_date = start_date or date.today()
    if end_date is not None and end_date < start_date:
        raise MedicineError("End date cannot be before the start date.")
    medicines = load_medicines()
    medicine = {
        "id": next_id(medicines),
        "name": name,
        "dosage": dosage,
        "times": times,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat() if end_date else None,
        "notes": notes.strip(),
        "taken": {},  # {"YYYY-MM-DD": ["08:00", ...]}
    }
    medicines.append(medicine)
    save_medicines(medicines)
    return medicine


def list_medicines(active_only: bool = False,
                   today: date | None = None) -> list[dict]:
    """Return medicines, optionally only those active ``today``."""
    today = today or date.today()
    medicines = load_medicines()
    if active_only:
        medicines = [m for m in medicines if is_active(m, today)]
    return sorted(medicines, key=lambda m: m["name"].lower())


def todays_schedule(today: date | None = None,
                    now: time | None = None) -> list[dict]:
    """Return today's doses as rows with status labels.

    Each row is ``{"medicine_id", "name", "dosage", "time", "status",
    "badge", "taken"}`` sorted by scheduled time. Only medicines
    active today are included.
    """
    today = today or date.today()
    now = now or datetime.now().time()
    taken_today = today.isoformat()
    rows: list[dict] = []
    for medicine in list_medicines(active_only=True, today=today):
        taken_times = medicine.get("taken", {}).get(taken_today, [])
        for scheduled in medicine["times"]:
            taken = scheduled in taken_times
            label, badge = dose_status(parse_time(scheduled), taken, now)
            rows.append({"medicine_id": medicine["id"],
                         "name": medicine["name"],
                         "dosage": medicine["dosage"],
                         "time": scheduled, "status": label,
                         "badge": badge, "taken": taken})
    return sorted(rows, key=lambda r: r["time"])


def due_reminders(today: date | None = None,
                  now: time | None = None) -> list[dict]:
    """Return today's doses that need attention: due now or overdue."""
    return [row for row in todays_schedule(today, now)
            if row["status"] in ("Due now", "Overdue")]


def medicine_stats(today: date | None = None,
                   now: time | None = None) -> dict[str, int]:
    """Return ``{"total", "active", "due", "overdue", "taken_today"}``."""
    today = today or date.today()
    schedule = todays_schedule(today, now)
    return {
        "total": len(load_medicines()),
        "active": len(list_medicines(active_only=True, today=today)),
        "due": sum(1 for r in schedule if r["status"] == "Due now"),
        "overdue": sum(1 for r in schedule if r["status"] == "Overdue"),
        "taken_today": sum(1 for r in schedule if r["taken"]),
    }


def adherence(medicine_id: int, days: int = 7,
              today: date | None = None) -> dict:
    """Return ``{"scheduled", "taken", "percent"}`` for the last days.

    Only days inside the medicine's course count as scheduled.
    Raises :class:`MedicineError` when the medicine is missing.
    """
    if days < 1 or days > 90:
        raise MedicineError("Days must be between 1 and 90.")
    today = today or date.today()
    medicine = find_medicine(load_medicines(), medicine_id)
    if medicine is None:
        raise MedicineError(f"No medicine with id {medicine_id}.")
    scheduled = taken = 0
    for offset in range(days):
        day = today - timedelta(days=offset)
        if not is_active(medicine, day):
            continue
        scheduled += len(medicine["times"])
        taken += len(medicine.get("taken", {}).get(day.isoformat(), []))
    return {"scheduled": scheduled, "taken": taken,
            "percent": round(100 * taken / scheduled) if scheduled else 100}


def log_dose(medicine_id: int, dose_time: str,
             on: date | None = None) -> dict:
    """Log a dose as taken. Raises if missing, off-schedule or duplicate."""
    on = on or date.today()
    medicines = load_medicines()
    medicine = find_medicine(medicines, medicine_id)
    if medicine is None:
        raise MedicineError(f"No medicine with id {medicine_id}.")
    dose_time = parse_time(dose_time).strftime("%H:%M")
    if dose_time not in medicine["times"]:
        raise MedicineError(
            f"{dose_time} is not a scheduled time for {medicine['name']!r} "
            f"(scheduled: {', '.join(medicine['times'])}).")
    day_key = on.isoformat()
    taken = medicine.setdefault("taken", {}).setdefault(day_key, [])
    if dose_time in taken:
        raise MedicineError(f"{medicine['name']!r} at {dose_time} is "
                            f"already logged for {on}.")
    taken.append(dose_time)
    taken.sort()
    save_medicines(medicines)
    return medicine


def unlog_dose(medicine_id: int, dose_time: str,
               on: date | None = None) -> dict:
    """Remove a logged dose. Raises if missing or not logged."""
    on = on or date.today()
    medicines = load_medicines()
    medicine = find_medicine(medicines, medicine_id)
    if medicine is None:
        raise MedicineError(f"No medicine with id {medicine_id}.")
    dose_time = parse_time(dose_time).strftime("%H:%M")
    taken = medicine.get("taken", {}).get(on.isoformat(), [])
    if dose_time not in taken:
        raise MedicineError(f"No logged dose of {medicine['name']!r} at "
                            f"{dose_time} on {on}.")
    taken.remove(dose_time)
    save_medicines(medicines)
    return medicine


def delete_medicine(medicine_id: int) -> dict:
    """Delete a medicine and return it. Raises if missing."""
    medicines = load_medicines()
    medicine = find_medicine(medicines, medicine_id)
    if medicine is None:
        raise MedicineError(f"No medicine with id {medicine_id}.")
    medicines.remove(medicine)
    save_medicines(medicines)
    return medicine


def update_medicine(medicine_id: int, name: str | None = None,
                    dosage: str | None = None,
                    times: list[str] | None = None,
                    start_date: date | None = None,
                    end_date: date | None = None,
                    clear_end: bool = False,
                    notes: str | None = None) -> tuple[dict, list[str]]:
    """Update a medicine's fields and return ``(medicine, changed)``.

    Raises :class:`MedicineError` when the medicine is missing,
    nothing changes, or a value is invalid.
    """
    medicines = load_medicines()
    medicine = find_medicine(medicines, medicine_id)
    if medicine is None:
        raise MedicineError(f"No medicine with id {medicine_id}.")
    changed: list[str] = []
    if name is not None:
        name = name.strip()
        if not name:
            raise MedicineError("Name is required.")
        medicine["name"] = name
        changed.append("name")
    if dosage is not None:
        dosage = dosage.strip()
        if not dosage:
            raise MedicineError("Dosage is required.")
        medicine["dosage"] = dosage
        changed.append("dosage")
    if times is not None:
        medicine["times"] = parse_times(times)
        changed.append("times")
    new_start = start_date or parse_date(medicine["start_date"])
    new_end = medicine.get("end_date")
    if end_date is not None:
        new_end = end_date.isoformat()
    if clear_end:
        new_end = None
    if start_date is not None:
        medicine["start_date"] = start_date.isoformat()
        changed.append("start date")
    if end_date is not None or clear_end:
        medicine["end_date"] = new_end
        changed.append("end date" if end_date is not None
                       else "end date cleared")
    if new_end is not None and parse_date(new_end) < new_start:
        raise MedicineError("End date cannot be before the start date.")
    if notes is not None:
        medicine["notes"] = notes.strip()
        changed.append("notes")
    if not changed:
        raise MedicineError("Nothing to change — pass --name, --dosage, "
                            "--time, --start, --end, --clear-end or --notes.")
    save_medicines(medicines)
    return medicine, changed


# ---------------------------------------------------------------------------
# Command-line wrappers
# ---------------------------------------------------------------------------

def cmd_add(args: argparse.Namespace) -> int:
    """Add a medicine from parsed CLI arguments."""
    try:
        medicine = add_medicine(args.name, args.dosage, args.time,
                                args.start, args.end, args.notes)
    except MedicineError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Added medicine [{medicine['id']}] {medicine['name']!r} "
          f"({medicine['dosage']}, {', '.join(medicine['times'])})")
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    """List medicines from parsed CLI arguments."""
    medicines = list_medicines(active_only=args.active)
    if not medicines:
        print("No medicines found.")
        return 0
    for medicine in medicines:
        print(format_medicine(medicine))
    return 0


def cmd_take(args: argparse.Namespace) -> int:
    """Log a dose as taken from parsed CLI arguments."""
    try:
        medicine = log_dose(args.id, args.time, args.date)
    except MedicineError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Logged {medicine['name']!r} at {args.time}.")
    return 0


def cmd_untake(args: argparse.Namespace) -> int:
    """Remove a logged dose from parsed CLI arguments."""
    try:
        medicine = unlog_dose(args.id, args.time, args.date)
    except MedicineError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Removed the logged dose of {medicine['name']!r} at {args.time}.")
    return 0


def cmd_due(args: argparse.Namespace) -> int:
    """Show due and overdue doses from parsed CLI arguments."""
    schedule = todays_schedule()
    if not schedule:
        print("No doses scheduled for today.")
        return 0
    for row in schedule:
        mark = "✓" if row["taken"] else "•"
        print(f"{mark} {row['time']} — {row['name']} ({row['dosage']}) — "
              f"{row['status']}")
    due = due_reminders()
    if due:
        print(f"\n{len(due)} dose(s) need attention.")
    return 0


def cmd_delete(args: argparse.Namespace) -> int:
    """Delete a medicine from parsed CLI arguments."""
    try:
        medicine = delete_medicine(args.id)
    except MedicineError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Deleted medicine [{medicine['id']}] {medicine['name']!r}.")
    return 0


def cmd_edit(args: argparse.Namespace) -> int:
    """Edit a medicine from parsed CLI arguments."""
    try:
        medicine, changed = update_medicine(
            args.id, name=args.name, dosage=args.dosage,
            times=args.time or None, start_date=args.start,
            end_date=args.end, clear_end=args.clear_end, notes=args.notes)
    except MedicineError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Updated medicine [{medicine['id']}]: {', '.join(changed)}.")
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    """Show medicine statistics from parsed CLI arguments."""
    stats = medicine_stats()
    print(f"Medicines: {stats['total']} ({stats['active']} active) | "
          f"taken today: {stats['taken_today']} | due now: {stats['due']} | "
          f"overdue: {stats['overdue']}")
    for medicine in load_medicines():
        result = adherence(medicine["id"], args.days)
        print(f"  [{medicine['id']}] {medicine['name']}: "
              f"{result['taken']}/{result['scheduled']} doses in the last "
              f"{args.days} days ({result['percent']}%)")
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Build the command-line argument parser."""
    parser = argparse.ArgumentParser(
        prog="medicine.py",
        description="Medicine Schedule Reminder — medication schedules "
                    "and reminder notifications.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_add = sub.add_parser("add", help="Add a new medicine schedule.")
    p_add.add_argument("name", help="Medicine name.")
    p_add.add_argument("dosage", help="Dosage, e.g. '500 mg'.")
    p_add.add_argument("--time", action="append", required=True,
                       help="Dose time as HH:MM (repeat for each dose).")
    p_add.add_argument("--start", type=parse_date, default=None,
                       help="Start date as YYYY-MM-DD (default: today).")
    p_add.add_argument("--end", type=parse_date, default=None,
                       help="End date as YYYY-MM-DD (optional).")
    p_add.add_argument("--notes", default="",
                       help="Optional notes, e.g. 'take with food'.")
    p_add.set_defaults(func=cmd_add)

    p_list = sub.add_parser("list", help="List medicines.")
    p_list.add_argument("--active", action="store_true",
                        help="Only medicines active today.")
    p_list.set_defaults(func=cmd_list)

    p_take = sub.add_parser("take", help="Log a dose as taken.")
    p_take.add_argument("id", type=int, help="Medicine id.")
    p_take.add_argument("time", help="Dose time as HH:MM.")
    p_take.add_argument("--date", type=parse_date, default=None,
                        help="Date as YYYY-MM-DD (default: today).")
    p_take.set_defaults(func=cmd_take)

    p_untake = sub.add_parser("untake", help="Remove a logged dose.")
    p_untake.add_argument("id", type=int, help="Medicine id.")
    p_untake.add_argument("time", help="Dose time as HH:MM.")
    p_untake.add_argument("--date", type=parse_date, default=None,
                          help="Date as YYYY-MM-DD (default: today).")
    p_untake.set_defaults(func=cmd_untake)

    p_due = sub.add_parser("due", help="Show today's schedule and reminders.")
    p_due.set_defaults(func=cmd_due)

    p_delete = sub.add_parser("delete", help="Delete a medicine.")
    p_delete.add_argument("id", type=int, help="Medicine id.")
    p_delete.set_defaults(func=cmd_delete)

    p_edit = sub.add_parser("edit", help="Edit a medicine.")
    p_edit.add_argument("id", type=int, help="Medicine id.")
    p_edit.add_argument("--name", help="New name.")
    p_edit.add_argument("--dosage", help="New dosage.")
    p_edit.add_argument("--time", action="append",
                        help="New dose times as HH:MM (replaces all).")
    p_edit.add_argument("--start", type=parse_date, help="New start date.")
    p_edit.add_argument("--end", type=parse_date, help="New end date.")
    p_edit.add_argument("--clear-end", action="store_true",
                        help="Remove the end date (ongoing course).")
    p_edit.add_argument("--notes", help="New notes.")
    p_edit.set_defaults(func=cmd_edit)

    p_stats = sub.add_parser("stats", help="Show adherence statistics.")
    p_stats.add_argument("--days", type=int, default=7,
                         help="Days to look back (default: 7).")
    p_stats.set_defaults(func=cmd_stats)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Entry point for the command-line app."""
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
