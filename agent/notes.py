"""Exercise 7: Zwei ausschliesslich lesende Notes-Tools ueber DATA_BASE_URL.

Die echten Mock-Endpunkte lauten notes/index.json und notes/{id}.md.
Es werden keine lokalen Notes geschrieben oder veraendert.
"""

import json
import re
from urllib.error import HTTPError
from urllib.request import urlopen

_ID = re.compile(r"[A-Za-z0-9_-]+\Z")


def _get(url):
    try:
        with urlopen(url, timeout=15) as response:
            return response.read().decode("utf-8-sig")
    except HTTPError as error:
        if error.code == 404:
            return None
        raise


def _notes_from_index(data):
    """Index-Schemata tolerant lesen, ohne echte Nutzdaten zu erfinden."""
    if isinstance(data, list):
        return data
    if not isinstance(data, dict):
        raise ValueError("Notizindex muss ein Objekt oder eine Liste sein.")
    for key in ("notes", "items", "entries"):
        if isinstance(data.get(key), list):
            return data[key]
    raise ValueError("Der Notizindex enthaelt keine Notizliste.")


def list_notes(data_base_url):
    """Tool 1: Holt Notizliste als JSON ueber HTTP-GET; 404 ist no_data."""
    if not isinstance(data_base_url, str) or not data_base_url.strip():
        raise ValueError("DATA_BASE_URL fehlt.")
    content = _get(f"{data_base_url.rstrip('/')}/notes/index.json")
    if content is None:
        return {"status": "no_data", "notes": [], "reason": "Notizindex nicht vorhanden."}
    notes = _notes_from_index(json.loads(content))
    return {"status": "ok", "notes": notes}


def get_note(note_id, data_base_url):
    """Tool 2: Holt eine Markdown-Notiz ueber HTTP-GET, niemals schreibend.

    Erwartet die ID aus list_notes. Als Bedienhilfe wird ein exakter Titel
    ebenfalls in der Indexliste nachgeschlagen (keine freie fuzzy Suche).
    """
    if not isinstance(note_id, str) or not note_id.strip():
        raise ValueError("note_id muss ein nichtleerer String sein.")
    requested = note_id.strip()
    resolved = requested
    title = requested
    if not _ID.fullmatch(requested):
        index = list_notes(data_base_url)
        if index["status"] != "ok":
            return {"status": "no_data", "reason": "Notizindex nicht verfuegbar."}
        matches = [item for item in index["notes"] if isinstance(item, dict)
                   and str(item.get("title", item.get("name", ""))).casefold() == requested.casefold()]
        if len(matches) != 1:
            return {"status": "no_data", "reason": "Notiztitel nicht eindeutig gefunden."}
        resolved = str(matches[0].get("id", ""))
        title = str(matches[0].get("title", matches[0].get("name", requested)))
    if not _ID.fullmatch(resolved):
        raise ValueError("Ungueltige Notiz-ID: nur Buchstaben, Ziffern, _ und -.")
    content = _get(f"{data_base_url.rstrip('/')}/notes/{resolved}.md")
    if content is None:
        return {"status": "no_data", "id": resolved, "reason": "Notiz nicht vorhanden."}
    return {"status": "ok", "id": resolved, "title": title, "content": content}
