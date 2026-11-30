"""Anweisungen, Werkzeugbeschreibungen und Groq-Anbindung."""

import os
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI


# Der System-Prompt ist in beiden Bedingungen IDENTISCH.
# CONDITION wird hier absichtlich nicht erwaehnt.
SYSTEM_PROMPT = (
    "Du bist ein hilfreicher KI-Assistent. "
    "Beantworte allgemeine Fragen direkt ohne Werkzeug. "
    "Fuer Kalenderfragen verwende get_calendar_day. "
    "Fuer Wetterfragen verwende get_weather, fuer Zugfragen get_train_connections. "
    "Wenn eine Frage Wetter und Zugverbindungen braucht, verwende beide Tools. "
    "Nutze die Kuerzel ulm und muenchen (auch fuer Munich/Muenchen). "
    "Fehlt bei Zugfragen der Startort, lasse from_city weg: Das Tool liest context.json. "
    "Nenne den angenommenen Startort in der Antwort. "
    "Erfinde keine Termine, Wetterwerte, Zuege oder Abfahrtszeiten. "
    "Bei status no_data liegen keine Daten vor; das beweist nicht, dass nichts stattfindet. "
    "Wenn mehrere Kalendertage gefragt sind, rufe jeden benoetigten Tag ab. "
    "Falls ein Datum unklar ist, frage danach. "
    "Zum Anlegen eines Termins nutze create_appointment mit date, start, end und title. "
    "Wenn ein Tool status denied meldet, fordere dieselbe abgelehnte Aktion nicht erneut an. "
    "Benenne bei Tool-Fehlern fehlende Informationen und arbeite wenn moeglich weiter. "
    "Wenn alle benoetigten Informationen vorliegen, gib eine abschliessende Antwort."
)


# Die Tool-Beschreibungen informieren Groq ueber erlaubte Funktionen.
# Die tatsaechliche Ausfuehrung findet spaeter in __main__.py statt.
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_calendar_day",
            "description": "Liest Kalendertermine eines Tages aus den Mock-Daten.",
            "parameters": {
                "type": "object",
                "properties": {
                    "date": {"type": "string", "description": "Datum YYYY-MM-DD"}
                },
                "required": ["date"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "Liest Wetterdaten fuer eine Stadt und einen Tag (z.B. ulm, muenchen).",
            "parameters": {
                "type": "object",
                "properties": {
                    "city": {"type": "string", "description": "Stadt, z.B. muenchen"},
                    "date": {"type": "string", "description": "Datum YYYY-MM-DD"}
                },
                "required": ["city", "date"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "get_train_connections",
            "description": (
                "Liest Zugverbindungen zwischen zwei Staedten. "
                "Wenn kein Startort genannt ist, from_city weglassen: "
                "Der Wohnort kommt aus context.json."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "from_city": {"type": "string", "description": "Optionaler Startort"},
                    "to_city": {"type": "string", "description": "Zielort, z.B. muenchen"},
                    "date": {"type": "string", "description": "Datum YYYY-MM-DD"}
                },
                "required": ["to_city", "date"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "create_appointment",
            "description": "Erstellt einen lokalen Kalendertermin mit Datum, Beginn, Ende und Titel.",
            "parameters": {
                "type": "object",
                "properties": {
                    "date": {"type": "string", "description": "Datum YYYY-MM-DD"},
                    "start": {"type": "string", "description": "Beginn HH:MM"},
                    "end": {"type": "string", "description": "Ende HH:MM"},
                    "title": {"type": "string", "description": "Termintitel"}
                },
                "required": ["date", "start", "end", "title"]
            }
        }
    }
]


def request_model(messages):
    """Sendet einen Modellaufruf an Groq und liefert dessen Antwort zurueck."""
    project_dir = Path(__file__).resolve().parent.parent
    load_dotenv(project_dir / ".env", override=False)
    base_url = os.getenv("OPENAI_BASE_URL")
    api_key = os.getenv("OPENAI_API_KEY")
    model = os.getenv("MODEL")
    if not all([base_url, api_key, model]):
        raise ValueError("Modellkonfiguration unvollstaendig.")

    client = OpenAI(api_key=api_key, base_url=base_url, timeout=25.0, max_retries=1)
    return client.chat.completions.create(
        model=model,
        messages=messages,
        tools=TOOLS,
        tool_choice="auto"
    )