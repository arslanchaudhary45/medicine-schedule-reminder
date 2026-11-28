# Medicine Schedule Reminder

Organize medication schedules and provide reminder notifications.
Medicines are stored in `medicines.json` next to the code. Use it
from the command line or from the web app below. Demo data (two
sample medicines with today's doses) is shipped in `medicines.json`
so the schedule is not empty on first run.

## Setup

```bash
cd medicine-schedule-reminder
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Web app

```bash
pip install -r requirements.txt
python app.py
```

Then open http://127.0.0.1:5000 in your browser. The web app covers
every CLI feature: add, list, edit and delete medicines, today's
schedule with due/overdue reminders, marking doses taken (and
undoing), and 7-day adherence per medicine. A dose is "Due now" in
the hour before its time and "Overdue" once its time has passed
untaken. Set the `PORT` environment variable to run on a different
port.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

The tests in `tests/` cover the service layer in `medicine.py`:
adding medicines, dose-time parsing, dose statuses, today's
schedule and due reminders, logging/unlogging doses, adherence,
stats, editing, deleting, validation errors and corrupted data files.

## Architecture

- `medicine.py` — the service layer: medicine rules, dose statuses,
  adherence math, validation and storage (typed functions,
  `MedicineError` on bad input). The `cmd_*` functions at the bottom
  are thin command-line wrappers around it.
- `app.py` — the Flask web UI: thin routes that validate HTTP input
  and call the service. No medicine rules live in the routes.
- `templates/` + `static/` — the web pages and the shared design
  system (same layout, colors and components as the other projects).
- `medicines.json` — the data file (created on first use).

## Command line

```bash
cd medicine-schedule-reminder
python3 medicine.py --help
```

## Commands

### Add a medicine

```bash
python3 medicine.py add "Paracetamol" "500 mg" --time 08:00 --time 20:00
python3 medicine.py add "Vitamin D" "1000 IU" --time 09:00 --start 2026-11-27 --end 2026-12-27 --notes "Take with food"
```

Options: `--time HH:MM` (repeat for each daily dose, at least one),
`--start YYYY-MM-DD` (default today), `--end YYYY-MM-DD` (optional),
`--notes TEXT`.

### List medicines

```bash
python3 medicine.py list
python3 medicine.py list --active
```

### Show today's schedule and reminders

```bash
python3 medicine.py due
```

### Log a dose as taken

```bash
python3 medicine.py take 1 08:00
python3 medicine.py untake 1 08:00
```

### Edit a medicine

```bash
python3 medicine.py edit 1 --dosage "250 mg" --time 09:00 --time 21:00
python3 medicine.py edit 1 --clear-end
```

### Show adherence statistics

```bash
python3 medicine.py stats
python3 medicine.py stats --days 30
```

### Delete a medicine

```bash
python3 medicine.py delete 2
```

## Data

Medicines are saved in `medicines.json` in this folder. Each medicine
has an id, name, dosage, a list of daily dose times (HH:MM), a start
date, an optional end date, notes, and a log of taken doses keyed by
date.
