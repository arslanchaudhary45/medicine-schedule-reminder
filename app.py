#!/usr/bin/env python3
"""Medicine Schedule Reminder — web UI (Flask).

Thin routes only: each handler parses and validates its HTTP input,
calls one service function from :mod:`medicine`, then renders a page
or redirects. All rules (validation, dose statuses, adherence) live
in ``medicine.py``; nothing about medicines is decided here.

Run it with:

    pip install -r requirements.txt
    python app.py

Then open http://127.0.0.1:5000 in your browser.
Set the PORT environment variable to use a different port.
The command-line app still works exactly as before:
python3 medicine.py --help
"""

import os
import sys
from datetime import date, datetime

from flask import (
    Flask,
    flash,
    redirect,
    render_template,
    request,
    url_for,
)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import medicine

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-key")

APP_NAME = "Medicine Schedule Reminder"
APP_TAGLINE = "Medication schedules and reminder notifications"


def parse_date_field(value: str | None) -> date | None:
    """Parse a ``YYYY-MM-DD`` form value; ``None`` when blank.

    Raises :class:`medicine.MedicineError` on a malformed date.
    """
    value = (value or "").strip()
    if not value:
        return None
    return medicine.parse_date(value)


def parse_times_field(values: list[str]) -> list[str]:
    """Parse the dose-time fields from a form (ignoring blanks)."""
    return [v for v in (v.strip() for v in values) if v]


@app.context_processor
def inject_globals() -> dict:
    """Make the app name and tagline available to every template."""
    return {"app_name": APP_NAME, "app_tagline": APP_TAGLINE}


@app.route("/")
def index() -> str:
    """Dashboard: stats, today's schedule with reminders, add form, list."""
    try:
        stats = medicine.medicine_stats()
        schedule = medicine.todays_schedule()
        medicines = medicine.list_medicines()
        adherence = {m["id"]: medicine.adherence(m["id"], 7)
                     for m in medicines}
    except medicine.MedicineError as exc:
        flash(str(exc), "error")
        stats = {"total": 0, "active": 0, "due": 0, "overdue": 0,
                 "taken_today": 0}
        schedule, medicines, adherence = [], [], {}
    return render_template("index.html", stats=stats, schedule=schedule,
                           medicines=medicines, adherence=adherence,
                           today=date.today().isoformat(),
                           now=datetime.now().strftime("%H:%M"))


@app.route("/add", methods=["POST"])
def add() -> str:
    """Add a medicine from the dashboard form, then go back."""
    try:
        start = parse_date_field(request.form.get("start"))
        end = parse_date_field(request.form.get("end"))
        times = parse_times_field(request.form.getlist("time"))
        m = medicine.add_medicine(request.form.get("name", ""),
                                  request.form.get("dosage", ""),
                                  times, start, end,
                                  request.form.get("notes", ""))
    except medicine.MedicineError as exc:
        flash(str(exc), "error")
        return redirect(url_for("index"))
    flash(f"Added medicine [{m['id']}] {m['name']!r}.", "success")
    return redirect(url_for("index"))


@app.route("/take/<int:medicine_id>/<dose_time>", methods=["POST"])
def take(medicine_id: int, dose_time: str) -> str:
    """Log a dose as taken, then go back to the dashboard."""
    try:
        m = medicine.log_dose(medicine_id, dose_time)
    except medicine.MedicineError as exc:
        flash(str(exc), "error")
        return redirect(url_for("index"))
    flash(f"Logged {m['name']!r} at {dose_time}.", "success")
    return redirect(url_for("index"))


@app.route("/untake/<int:medicine_id>/<dose_time>", methods=["POST"])
def untake(medicine_id: int, dose_time: str) -> str:
    """Remove a logged dose, then go back to the dashboard."""
    try:
        m = medicine.unlog_dose(medicine_id, dose_time)
    except medicine.MedicineError as exc:
        flash(str(exc), "error")
        return redirect(url_for("index"))
    flash(f"Removed the logged dose of {m['name']!r} at {dose_time}.",
          "success")
    return redirect(url_for("index"))


@app.route("/delete/<int:medicine_id>", methods=["POST"])
def delete(medicine_id: int) -> str:
    """Delete a medicine, then go back to the list."""
    try:
        m = medicine.delete_medicine(medicine_id)
    except medicine.MedicineError as exc:
        flash(str(exc), "error")
        return redirect(url_for("index"))
    flash(f"Deleted medicine [{m['id']}] {m['name']!r}.", "success")
    return redirect(url_for("index"))


@app.route("/edit/<int:medicine_id>")
def edit_form(medicine_id: int) -> str:
    """Show the edit form for one medicine."""
    m = medicine.find_medicine(medicine.load_medicines(), medicine_id)
    if m is None:
        flash(f"No medicine with id {medicine_id}.", "error")
        return redirect(url_for("index"))
    return render_template("edit.html", medicine=m)


@app.route("/edit/<int:medicine_id>", methods=["POST"])
def edit(medicine_id: int) -> str:
    """Save an edited medicine, then go back to the list."""
    current = medicine.find_medicine(medicine.load_medicines(), medicine_id)
    if current is None:
        flash(f"No medicine with id {medicine_id}.", "error")
        return redirect(url_for("index"))
    try:
        start = parse_date_field(request.form.get("start"))
        end = parse_date_field(request.form.get("end"))
        times = parse_times_field(request.form.getlist("time"))
        name = request.form.get("name", "").strip()
        dosage = request.form.get("dosage", "").strip()
        notes = request.form.get("notes", "")
        m, changed = medicine.update_medicine(
            medicine_id,
            name=None if name == current.get("name") else name,
            dosage=None if dosage == current.get("dosage") else dosage,
            times=None if times == current.get("times") else times,
            start_date=start if start and start.isoformat()
            != current.get("start_date") else None,
            end_date=end if end and end.isoformat()
            != current.get("end_date") else None,
            clear_end=not end and bool(current.get("end_date")),
            notes=None if notes.strip() == (current.get("notes") or "")
            else notes)
    except medicine.MedicineError as exc:
        flash(str(exc), "error")
        return redirect(url_for("edit_form", medicine_id=medicine_id))
    flash(f"Updated medicine [{m['id']}]: {', '.join(changed)}.", "success")
    return redirect(url_for("index"))


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="127.0.0.1", port=port)
