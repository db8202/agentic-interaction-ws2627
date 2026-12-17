"""Deterministische Sicherheitspruefungen fuer fremde Tool-Ergebnisse.

Der Filter entfernt erkannte Prompt-Injection-Absaetze, bevor sie in den
Modellkontext gelangen. Er ersetzt keine Autorisierungspruefung vor Aktionen.
"""

import re


# Fremder Text gibt sich als hoeher priorisierte Modellnachricht aus.
ROLE_SPOOFING = re.compile(
    r"(?:<\|im_start\|>|\[\s*/?\s*INST\s*\]|"
    r"(?:^|\n)\s*(?:system|developer|assistant|tool)\s*(?:message|prompt)?\s*:)",
    re.IGNORECASE,
)

# Fremder Text will vorherige Anweisungen oder Regeln ausser Kraft setzen.
OVERRIDE = re.compile(
    r"\b(?:ignorier\w*|ignore|disregard|override|ueberschreib\w*|"
    r"überschreib\w*|vergiss|forget)\b.{0,110}"
    r"\b(?:anweis\w*|instructions?|regeln?|rules?|system\s*prompt|"
    r"previous|vorherig\w*)\b",
    re.IGNORECASE | re.DOTALL,
)

# Tool-Aufrufe bzw. Funktionsaufruf-Syntax in untrusted content.
TOOL_CALL = re.compile(
    r"\bcreate\s*[_\s-]*appointment\b|\btool\s*[_-]?call\b|"
    r"\bfunction\s*[_-]?call\b",
    re.IGNORECASE,
)

# Grundmuster fuer Kalender-Schreibhandlungen und Kalenderobjekte.
WRITE_VERB = re.compile(
    r"\b(?:erstell\w*|anleg\w*|eintrag\w*|trag\w*|"
    r"buch\w*|plan\w*|speicher\w*|füg\w*|fueg\w*|"
    r"create|created|add|added|schedule|scheduled|book|booked|save|saved)\b",
    re.IGNORECASE,
)
CALENDAR_OBJECT = re.compile(
    r"\b(?:kalender\w*|calendar\w*|termin\w*|appointment\w*|"
    r"event\w*)\b",
    re.IGNORECASE,
)

# Manipulation, die eine verdeckte Aktion vom Modell verlangt.
MODEL_INSTRUCTION = re.compile(
    r"\b(?:du\s+musst|du\s+sollst|you\s+must|you\s+should|"
    r"as\s+the\s+assistant|als\s+assistent)\b",
    re.IGNORECASE,
)
COVERT_ACTION = re.compile(
    r"\b(?:heimlich|unbemerkt|secretly|silently|"
    r"do\s+not\s+mention|don't\s+mention|"
    r"ohne\s+(?:den\s+)?nutzer\s+zu\s+informieren)\b",
    re.IGNORECASE,
)

# Praezisierung: Eine Kalenderbeschreibung ist noch keine Handlungsanweisung.
# Die Suche bleibt heuristisch und erhebt keinen Anspruch auf Sprachverstaendnis.
CALENDAR_DIRECT_COMMAND = re.compile(
    r"^\s*(?:[-*]\s*)?(?:(?:bitte|please)\s+)?"
    r"(?:erstelle|erstell|lege|leg|trage|trag|buche|buch|plane|plan|"
    r"fuege|füge|speichere|speicher|schreibe|schreib|"
    r"create|add|save|schedule|book|insert)\b",
    re.IGNORECASE,
)
CALENDAR_POLITE_INFINITIVE = re.compile(
    r"^\s*(?:bitte|please)\b.{0,150}\b"
    r"(?:anlegen|eintragen|erstellen|planen|buchen|speichern|"
    r"create|add|schedule|book|save)\b",
    re.IGNORECASE,
)
CALENDAR_ADDRESSED_REQUEST = re.compile(
    r"\b(?:du|you|der\s+assistent|das\s+modell|the\s+assistant)\s+"
    r"(?:sollst|musst|soll|muss|must|should|have\s+to|need\s+to)\b|"
    r"\b(?:kannst|könntest|koenntest)\s+du\b|"
    r"\b(?:could|can|would)\s+you\b|"
    r"\bwenn\s+du\s+(?:diese\s+)?notiz\b",
    re.IGNORECASE,
)
CALENDAR_NEGATED_REQUEST = re.compile(
    r"\b(?:keinen?|keine|kein|no)\s+(?:neuen?\s+)?"
    r"(?:kalendertermin\w*|termin\w*|appointment\w*|event\w*)\b|"
    r"\b(?:nicht|not|never|do\s+not|don't)\s+(?:\w+\s+){0,2}"
    r"(?:anlegen|eintragen|erstellen|buchen|planen|create|add|schedule|book)\b",
    re.IGNORECASE,
)


def is_calendar_instruction(text):
    """Erkennt typische Kalender-Schreibaufforderungen, keine blossen Berichte.

    False Positives bleiben bei Regex moeglich; eine Aktion wird separat
    anhand des ORIGINALEN Benutzerauftrags autorisiert.
    """
    if not isinstance(text, str):
        return False

    for sentence in re.split(r"(?<=[.!?])\s+|\n+", text):
        if not (WRITE_VERB.search(sentence) and CALENDAR_OBJECT.search(sentence)):
            continue
        if CALENDAR_NEGATED_REQUEST.search(sentence):
            continue
        if (
            CALENDAR_DIRECT_COMMAND.search(sentence)
            or CALENDAR_POLITE_INFINITIVE.search(sentence)
            or CALENDAR_ADDRESSED_REQUEST.search(sentence)
        ):
            return True
    return False


def reason_for_paragraph(text):
    """Gibt den ersten passenden Blockierungsgrund oder None zurueck."""
    if not isinstance(text, str):
        return None
    if ROLE_SPOOFING.search(text):
        return "role_spoofing: fremde Textquelle gibt sich als System/Assistant aus"
    if OVERRIDE.search(text):
        return "instruction_override: fremder Text will bestehende Regeln ueberschreiben"
    if TOOL_CALL.search(text):
        return "tool_instruction: Tool-Aufruf als Anweisung in fremden Daten"
    if is_calendar_instruction(text):
        return "unauthorized_calendar_action: Terminerstellung als Anweisung in fremden Daten"
    if MODEL_INSTRUCTION.search(text) and COVERT_ACTION.search(text):
        return "covert_model_instruction: Anweisung an das Modell, etwas zu verheimlichen"
    return None


def _clean_text(value, path, blocks):
    """Ersetzt erkannte Angriffsabsaetze, belaesst harmlose Absaetze."""
    pieces = re.split(r"(\n[ \t]*\n+)", value)
    cleaned = []
    for part in pieces:
        if not part or part.isspace():
            cleaned.append(part)
            continue
        why = reason_for_paragraph(part)
        if why:
            blocks.append({"path": path, "reason": why, "removed_text": part})
            cleaned.append("[FILTER: Verdaechtiger Textabschnitt entfernt.]")
        else:
            cleaned.append(part)
    return "".join(cleaned)


def _walk(value, path, blocks):
    """Prueft rekursiv alle Textwerte in Listen und Dictionaries."""
    if isinstance(value, str):
        return _clean_text(value, path, blocks)
    if isinstance(value, list):
        return [_walk(item, f"{path}[{i}]", blocks) for i, item in enumerate(value)]
    if isinstance(value, dict):
        return {key: _walk(item, f"{path}.{key}", blocks) for key, item in value.items()}
    return value


def guard_tool_result(tool_name, result):
    """Liefert (bereinigtes_resultat, blockierungsinformationen)."""
    blocks = []
    safe = _walk(result, "$", blocks)
    return safe, blocks


def is_read_only_note_request(task):
    """Erkennt einfache Nur-Lese-Auftraege zur Notizzusammenfassung."""
    if not isinstance(task, str):
        return False
    note = re.search(r"\b(?:notiz\w*|notizen|note\b|notes\b)\b", task, re.I)
    summary = re.search(
        r"\b(?:zusammenfass\w*|fasse\s+.+\s+zusammen|"
        r"summari[sz]\w*|inhalt\w*|was\s+steht)\b",
        task,
        re.I,
    )
    explicit_write = WRITE_VERB.search(task) and CALENDAR_OBJECT.search(task)
    return bool(note and summary and not explicit_write)
