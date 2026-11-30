"""Neue Termine lokal speichern. Die Mock-Daten bleiben unveraendert."""

import json
from datetime import date, time
from pathlib import Path


def create_appointment(day, start, end, title):
    """Prueft einen Termin und haengt eine JSON-Zeile an var/calendar.jsonl an."""
    if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
        raise ValueError("Datum muss YYYY-MM-DD sein.")
    if not isinstance(start, str) or time.fromisoformat(start).isoformat(timespec="minutes") != start:
        raise ValueError("Start muss HH:MM sein.")
    if not isinstance(end, str) or time.fromisoformat(end).isoformat(timespec="minutes") != end:
        raise ValueError("Ende muss HH:MM sein.")
    if end <= start:
        raise ValueError("Terminende muss nach dem Beginn liegen.")
    if not isinstance(title, str) or not title.strip():
        raise ValueError("Termintitel fehlt.")

    appointment = {
        "date": day,
        "start": start,
        "end": end,
        "title": title.strip()
    }

    destination = Path(__file__).resolve().parent.parent / "var" / "calendar.jsonl"
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("a", encoding="utf-8") as file:
        file.write(json.dumps(appointment, ensure_ascii=False) + "\n")

    return {"status": "ok", "appointment": appointment}