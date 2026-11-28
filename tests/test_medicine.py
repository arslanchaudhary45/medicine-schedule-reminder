"""Unit tests for the Medicine Schedule Reminder service layer (medicine.py).

Run from the project folder with:

    pip install -r requirements-dev.txt
    pytest

Tests use a temporary data file (``medicine.DATA_FILE`` is pointed at
``tmp_path``), so they never touch the real ``medicines.json``.
"""

from __future__ import annotations

import json
from datetime import date, time, timedelta

import pytest

import medicine


@pytest.fixture(autouse=True)
def isolated_data_file(tmp_path, monkeypatch):
    """Point the service at a fresh temporary data file per test."""
    monkeypatch.setattr(medicine, "DATA_FILE",
                        str(tmp_path / "medicines.json"))


def test_add_medicine_defaults():
    """A new medicine gets an id, today's start date and no end date."""
    m = medicine.add_medicine("Paracetamol", "500 mg", ["08:00", "20:00"])
    assert m["id"] == 1
    assert m["name"] == "Paracetamol"
    assert m["times"] == ["08:00", "20:00"]
    assert m["start_date"] == date.today().isoformat()
    assert m["end_date"] is None
    assert m["taken"] == {}


def test_parse_times_sorts_and_dedupes():
    """Dose times are sorted and de-duplicated."""
    assert medicine.parse_times(["20:00", "08:00", "08:00"]) == [
        "08:00", "20:00"]
    with pytest.raises(medicine.MedicineError, match="invalid time"):
        medicine.parse_times(["25:00"])
    with pytest.raises(medicine.MedicineError, match="At least one"):
        medicine.parse_times([])


def test_add_medicine_rejects_bad_input():
    """Blank name/dosage and an end before the start are errors."""
    with pytest.raises(medicine.MedicineError, match="Name is required"):
        medicine.add_medicine("   ", "500 mg", ["08:00"])
    with pytest.raises(medicine.MedicineError, match="Dosage is required"):
        medicine.add_medicine("X", "  ", ["08:00"])
    with pytest.raises(medicine.MedicineError, match="before the start"):
        medicine.add_medicine("X", "1", ["08:00"],
                              start_date=date(2026, 11, 27),
                              end_date=date(2026, 11, 20))


def test_dose_status_labels():
    """Dose statuses cover taken, overdue, due now and upcoming."""
    assert medicine.dose_status(time(8, 0), True, time(9, 0)) == (
        "Taken", "green")
    assert medicine.dose_status(time(8, 0), False, time(9, 0)) == (
        "Overdue", "red")
    assert medicine.dose_status(time(8, 0), False, time(7, 30)) == (
        "Due now", "amber")
    assert medicine.dose_status(time(8, 0), False, time(6, 0)) == (
        "Upcoming", "gray")


def test_todays_schedule_and_due_reminders():
    """Today's schedule lists doses in time order with statuses."""
    today = date(2026, 11, 27)
    medicine.add_medicine("A", "1 tablet", ["08:00", "20:00"])
    medicine.add_medicine("B", "2 tablets", ["12:00"])
    schedule = medicine.todays_schedule(today, time(7, 30))
    assert [r["time"] for r in schedule] == ["08:00", "12:00", "20:00"]
    assert schedule[0]["status"] == "Due now"
    assert schedule[1]["status"] == "Upcoming"
    assert [r["time"] for r in medicine.due_reminders(today, time(7, 30))] == [
        "08:00"]
    # A finished course is excluded.
    medicine.add_medicine("Old", "1", ["09:00"],
                          start_date=date(2026, 11, 1),
                          end_date=date(2026, 11, 10))
    assert len(medicine.todays_schedule(today, time(7, 30))) == 3


def test_log_and_unlog_dose():
    """Logging a dose works; duplicates, off-schedule times fail."""
    medicine.add_medicine("A", "1 tablet", ["08:00", "20:00"])
    medicine.log_dose(1, "08:00")
    with pytest.raises(medicine.MedicineError, match="already logged"):
        medicine.log_dose(1, "08:00")
    with pytest.raises(medicine.MedicineError, match="not a scheduled time"):
        medicine.log_dose(1, "09:00")
    with pytest.raises(medicine.MedicineError, match="No medicine with id 9"):
        medicine.log_dose(9, "08:00")
    medicine.unlog_dose(1, "08:00")
    assert medicine.load_medicines()[0]["taken"] == {
        date.today().isoformat(): []}
    with pytest.raises(medicine.MedicineError, match="No logged dose"):
        medicine.unlog_dose(1, "08:00")


def test_adherence_counts():
    """Adherence counts scheduled vs taken doses over the last days."""
    today = date(2026, 11, 27)
    medicine.add_medicine("A", "1", ["08:00", "20:00"],
                          start_date=today - timedelta(days=2))
    medicine.log_dose(1, "08:00", today)
    medicine.log_dose(1, "20:00", today - timedelta(days=1))
    result = medicine.adherence(1, 3, today)
    assert result == {"scheduled": 6, "taken": 2, "percent": 33}
    with pytest.raises(medicine.MedicineError, match="No medicine"):
        medicine.adherence(9)
    with pytest.raises(medicine.MedicineError, match="Days must be"):
        medicine.adherence(1, 0)


def test_medicine_stats():
    """Stats count totals, active, due, overdue and taken today."""
    today = date(2026, 11, 27)
    medicine.add_medicine("A", "1", ["08:00", "20:00"])
    medicine.log_dose(1, "08:00", today)
    stats = medicine.medicine_stats(today, time(21, 0))
    assert stats["total"] == 1 and stats["active"] == 1
    assert stats["taken_today"] == 1 and stats["overdue"] == 1
    assert stats["due"] == 0


def test_delete_and_update():
    """Delete removes; update changes only given fields."""
    medicine.add_medicine("Old", "1", ["08:00"])
    m, changed = medicine.update_medicine(1, name="New", dosage="2 tablets",
                                          times=["09:00", "21:00"])
    assert m["name"] == "New" and m["times"] == ["09:00", "21:00"]
    assert changed == ["name", "dosage", "times"]
    deleted = medicine.delete_medicine(1)
    assert deleted["name"] == "New"
    assert medicine.load_medicines() == []
    with pytest.raises(medicine.MedicineError, match="No medicine with id 1"):
        medicine.delete_medicine(1)
    medicine.add_medicine("Same", "1", ["08:00"])
    with pytest.raises(medicine.MedicineError, match="Nothing to change"):
        medicine.update_medicine(1)


def test_parse_date_valid_and_invalid():
    """Valid dates parse; anything else raises MedicineError."""
    assert medicine.parse_date("2026-11-27") == date(2026, 11, 27)
    with pytest.raises(medicine.MedicineError, match="expected YYYY-MM-DD"):
        medicine.parse_date("27/11/2026")


def test_load_medicines_survives_corrupted_file(tmp_path, monkeypatch):
    """A corrupted medicines.json starts empty instead of crashing."""
    bad_file = tmp_path / "medicines.json"
    bad_file.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(medicine, "DATA_FILE", str(bad_file))
    assert medicine.load_medicines() == []


def test_save_and_load_round_trip():
    """Saved medicines load back exactly."""
    medicine.add_medicine("Round trip", "1", ["08:00"], notes="test")
    stored = json.loads(open(medicine.DATA_FILE, encoding="utf-8").read())
    assert stored[0]["notes"] == "test"
    assert medicine.load_medicines()[0]["name"] == "Round trip"
