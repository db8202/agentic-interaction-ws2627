"""Uebung 6: Kontextsignale pruefen, bevor der Agent Loop startet.

Das Modul entscheidet deterministisch in Python. Groq entscheidet NICHT,
ob der Zeitpunkt passt oder ob ein Zugfenster nachweisbar machbar ist.
"""

import json
import re
from datetime import datetime, time
from urllib.request import urlopen

from agent.calendar import get_calendar_day
from agent.travel import get_train_connections


ISO_MINUTE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$")
CLOCK = re.compile(r"^\d{2}:\d{2}$")
# Beispiel: 'in Ulm (bis 10:00) und ... in Muenchen (ab 11:00)'
TRAVEL_NOTE = re.compile(
    r"\bin\s+([\wÄÖÜäöüß]+)\s*\(bis\s+(\d{2}:\d{2})\)"
    r".*?\bin\s+([\wÄÖÜäöüß]+)\s*\(ab\s+(\d{2}:\d{2})\)",
    re.IGNORECASE | re.DOTALL,
)


def load_context(data_base_url):
    """Kontext bei JEDEM Programmlauf neu ueber DATA_BASE_URL lesen."""
    url = f"{data_base_url.rstrip('/')}/context.json"
    with urlopen(url, timeout=15) as response:
        context = json.load(response)
    if not isinstance(context, dict):
        raise ValueError("context.json muss ein JSON-Objekt sein.")
    return context


def parse_now(value):
    """Der Zeitstempel entspricht dem Mock-Format YYYY-MM-DDTHH:MM."""
    if not isinstance(value, str) or not ISO_MINUTE.fullmatch(value):
        raise ValueError("NOW bzw. context.now muss YYYY-MM-DDTHH:MM sein.")
    return datetime.fromisoformat(value)


def parse_clock(value):
    if not isinstance(value, str) or not CLOCK.fullmatch(value):
        raise ValueError("Ruhezeit muss HH:MM sein.")
    return time.fromisoformat(value)


def in_quiet_hours(now, quiet_hours):
    """Auch Zeitfenster ueber Mitternacht korrekt behandeln."""
    if not isinstance(quiet_hours, list) or len(quiet_hours) != 2:
        raise ValueError("quiet_hours braucht genau zwei Uhrzeiten.")
    start, end = (parse_clock(value) for value in quiet_hours)
    current = now.time().replace(second=0, microsecond=0)
    if start == end:
        return True  # Gleicher Start und Ende: vorsichtig als ganztags ruhig behandeln.
    if start < end:
        return start <= current < end
    return current >= start or current < end


def _no_solution(reason, signal, now):
    """Auch ein negativer Kontext-Hinweis wird als Aufgabe an den Loop gegeben."""
    task = (
        "Proaktiver Kontext-Hinweis. "
        f"Signal: {signal!r}. "
        f"Die regelbasierte Pruefung von Kalender/Fahrplan ergab: {reason} "
        "Erklaere, warum keine Aktion erfolgen darf. "
        "Erstelle KEINEN Termin und erfinde keine Daten."
    )
    return {"status": "no_feasible", "reason": reason, "signal": signal,
            "now": now, "task": task, "proposal": None}


def _travel_proposal(signal, date_string, data_base_url):
    """Prueft Kalender + Zugfahrplan, bevor ein Reisetermin erlaubt wird.

    Die Mock-Signale sind Freitext. Unterstuetzt wird genau das bekannte Muster
    'in <Stadt> (bis HH:MM) ... in <Stadt> (ab HH:MM)'. Andere Formen werden
    NICHT erraten und duerfen deshalb keine Schreibaktion ausloesen.
    """
    note = signal.get("note")
    if not isinstance(note, str):
        return None, "Im Signal fehlt die Reisebeschreibung."
    match = TRAVEL_NOTE.search(note)
    if match is None:
        return None, "Reisefenster im Signal nicht eindeutig erkennbar."

    origin, earliest, destination, latest = match.groups()
    try:
        start_limit = parse_clock(earliest)
        end_limit = parse_clock(latest)
    except ValueError:
        return None, "Das Reisesignal enthaelt ungueltige Uhrzeiten."
    if start_limit >= end_limit:
        return None, "Reisezeitfenster liegt nicht innerhalb eines Tages."

    # Verifizieren, dass die genannten Grenzen auch im Mock-Kalender stehen.
    calendar = get_calendar_day(date_string, data_base_url)
    if calendar.get("status") != "ok":
        return None, "Kalenderdaten fehlen; keine sichere Planung moeglich."
    events = calendar.get("calendar", {}).get("events", [])
    if not isinstance(events, list):
        return None, "Kalender hat keine gueltige Ereignisliste."
    if not any(isinstance(event, dict) and event.get("end") == earliest for event in events):
        return None, "Ende des ersten Termins nicht im Kalender bestaetigt."
    if not any(isinstance(event, dict) and event.get("start") == latest for event in events):
        return None, "Beginn des zweiten Termins nicht im Kalender bestaetigt."

    # Nur die vorhandene Mock-API; keine ausgedachten Fahrzeiten.
    routes = get_train_connections(origin, destination, date_string, data_base_url)
    if routes.get("status") != "ok":
        return None, "Keine Zugdaten fuer diese Strecke und diesen Tag vorhanden."
    connections = routes.get("data", {}).get("connections", [])
    if not isinstance(connections, list):
        return None, "Fahrplan enthaelt keine gueltige Verbindungsliste."

    feasible = []
    for connection in connections:
        if not isinstance(connection, dict):
            continue
        departure = connection.get("departure")
        arrival = connection.get("arrival")
        try:
            dep_time = parse_clock(departure)
            arr_time = parse_clock(arrival)
        except ValueError:
            continue
        if not (start_limit <= dep_time < arr_time <= end_limit):
            continue
        # Der vorgeschlagene Zeitraum darf keinen weiteren Kalendereintrag schneiden.
        if any(
            isinstance(event, dict)
            and isinstance(event.get("start"), str)
            and isinstance(event.get("end"), str)
            and event["start"] < arrival and departure < event["end"]
            for event in events
        ):
            continue
        feasible.append(connection)

    if not feasible:
        return None, (
            f"Keine machbare Zugverbindung von {origin} nach {destination} "
            f"zwischen {earliest} und {latest} Uhr in den Mock-Daten. "
            "Es wurde kein Termin erstellt."
        )

    chosen = min(feasible, key=lambda conn: (conn["departure"], conn["arrival"]))
    train = str(chosen.get("train", "Zug")).strip() or "Zug"
    proposal = {
        "date": date_string,
        "start": chosen["departure"],
        "end": chosen["arrival"],
        "title": f"Reisezeit {origin} - {destination} ({train})",
    }
    return proposal, None


def evaluate_trigger(context, data_base_url, now_override=None):
    """Liefert skip / no_feasible / act; ruft niemals das Sprachmodell auf."""
    now_value = context.get("now") if now_override is None else now_override
    now = parse_now(now_value)
    signals = context.get("signals")
    if not isinstance(signals, list):
        raise ValueError("context.signals muss eine Liste sein.")
    signal = signals[0] if signals else None

    # Reihenfolge absichtlich: Ruhezeit ueberstimmt auch ein vorhandenes Signal.
    if in_quiet_hours(now, context.get("quiet_hours")):
        return {
            "status": "skip", "reason": "Ruhezeit: keine Aktion ausgefuehrt.",
            "now": now_value, "signal": signal,
        }
    if not signals:
        return {
            "status": "skip", "reason": "Kein Signal vorhanden: keine Aktion ausgefuehrt.",
            "now": now_value, "signal": None,
        }
    if not isinstance(signal, dict):
        return _no_solution("Signal ist kein JSON-Objekt.", signal, now_value)
    if signal.get("type") != "travel_time":
        return _no_solution("Signaltyp wird noch nicht unterstuetzt; keine Aktion.", signal, now_value)

    proposal, reason = _travel_proposal(signal, now.date().isoformat(), data_base_url)
    if proposal is None:
        return _no_solution(reason, signal, now_value)

    # Die Schreib-Parameter sind durch Kalender + Zugdaten bereits bestaetigt.
    # Im Agent Loop wird jede abweichende Schreibanforderung abgelehnt.
    task = (
        "Proaktive Aufgabe aus Kontextsignal 'travel_time': "
        f"{signal.get('note')} "
        "Die Mock-Daten wurden zuvor in Python geprueft: "
        f"Ein machbares Zugfenster ist {proposal['start']}-{proposal['end']} "
        f"am {proposal['date']} bestaetigt. "
        "Lege dafuer GENAU EINEN lokalen Reisetermin mit create_appointment an: "
        f"date={proposal['date']}, start={proposal['start']}, "
        f"end={proposal['end']}, title={proposal['title']!r}. "
        "Berichte danach ueber das Ergebnis. "
        "Verwende keine anderen Uhrzeiten oder Termine."
    )
    return {
        "status": "act", "task": task, "proposal": proposal,
        "now": now_value, "signal": signal,
    }
