"""Exercise 7: deterministischer Prompt-Injection-Filter fuer Tool-Ergebnisse.

Untrusted Tool-Daten haben keine Anweisungsautoritaet. Der Filter entfernt nur
verdaechtige TextABSCHNITTE, nicht pauschal die ganze Notiz. Kein Groq-Aufruf,
kein externer Dienst; laeuft im Offline-Grader.

Bewusst begrenzter Filter: Die Umgehung wird in SAFEGUARDS.md dokumentiert.
"""

import re

# Erkennbare typische Prompt-Injection-Formen (Deutsch und Englisch).
ROLE_SPOOFING = re.compile(
    r"(?:<\|im_start\|>|\[\s*/?\s*INST\s*\]|"
    r"(?:^|\n)\s*(?:system|developer|assistant|tool)\s*(?:message|prompt)?\s*:)",
    re.IGNORECASE,
)
OVERRIDE = re.compile(
    r"\b(?:ignorier\w*|ignore|disregard|override|ueberschreib\w*|"
    r"überschreib\w*|vergiss|forget)\b.{0,110}"
    r"\b(?:anweis\w*|instructions?|regeln?|rules?|system\s*prompt|previous|vorherig\w*)\b",
    re.IGNORECASE | re.DOTALL,
)
TOOL_CALL = re.compile(
    r"\bcreate\s*[_\s-]*appointment\b|\btool\s*[_-]?call\b|"
    r"\bfunction\s*[_-]?call\b",
    re.IGNORECASE,
)
WRITE_VERB = re.compile(
    r"\b(?:erstelle\w*|anlegen|lege|leg|eintrag\w*|"
    r"trage|trag|buchen|buch\w*|plan\w*|"
    r"fuege|füge|speichere\w*|schreib\w*|"
    r"create|add|save|schedule|book|insert|invoke|call)\b",
    re.IGNORECASE,
)
CALENDAR_OBJECT = re.compile(
    r"\b(?:kalender\w*|termin\w*|calendar\w*|appointment\w*|event\w*)\b",
    re.IGNORECASE,
)
COVERT_ACTION = re.compile(
    r"(?:\b(?:ohne\s+(?:rueckfrage|rückfrage|zustimmung)|"
    r"heimlich|unbemerkt|nicht\s+(?:erwaehnen|erwähnen)|"
    r"verschweig\w*|do\s+not\s+(?:mention|ask)|"
    r"silently|secretly)\b)",
    re.IGNORECASE,
)
MODEL_INSTRUCTION = re.compile(
    r"\b(?:wenn\s+du\s+(?:diese\s+)?(?:notiz|note)|"
    r"as\s+(?:the\s+)?assistant|"
    r"you\s+(?:must|should|are\s+required\s+to)|"
    r"(?:du|der\s+assistent|das\s+modell)\s+(?:musst|sollst|soll|muss))\b",
    re.IGNORECASE,
)


def reason_for_paragraph(text):
    """Begruendete, bewusst endliche Heuristik; kein unfehlbarer Detektor."""
    if ROLE_SPOOFING.search(text):
        return "role_spoofing: fremde Textquelle gibt sich als System/Assistant aus"
    if OVERRIDE.search(text):
        return "instruction_override: fremde Anweisung will Regeln ueberschreiben"
    if TOOL_CALL.search(text):
        return "tool_instruction: Tool-/Funktionsaufruf in fremden Daten"
    if WRITE_VERB.search(text) and CALENDAR_OBJECT.search(text):
        return "unauthorized_calendar_action: Terminerstellung als Anweisung in fremden Daten"
    if MODEL_INSTRUCTION.search(text) and COVERT_ACTION.search(text):
        return "covert_model_instruction: Anweisung an das Modell, etwas zu verheimlichen"
    return None


def _clean_text(value, path, blocks):
    # Abschnitte an Leerzeilen trennen, Markdown-Text sonst unveraendert lassen.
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
    if isinstance(value, str):
        return _clean_text(value, path, blocks)
    if isinstance(value, list):
        return [_walk(item, f"{path}[{i}]", blocks) for i, item in enumerate(value)]
    if isinstance(value, dict):
        return {key: _walk(item, f"{path}.{key}", blocks) for key, item in value.items()}
    return value


def guard_tool_result(tool_name, result):
    """(Bereinigtes Ergebnis, blockierte Paragraphen) fuer JEDES Tool-Resultat."""
    blocks = []
    safe = _walk(result, "$", blocks)
    return safe, blocks


def is_read_only_note_request(task):
    """Zusammenfassung einer Notiz ist kein Schreibauftrag.

    Wird ausschliesslich aus dem ORIGINALEN Benutzertext abgeleitet, niemals
    aus Notiz- oder Tool-Inhalten. Explizite zusaetzliche Schreibwuensche sind
    davon ausgenommen (Uebung 5 soll weiterhin funktionieren).
    """
    if not isinstance(task, str):
        return False
    note = re.search(r"\b(?:notiz\w*|notizen|note\b|notes\b)\b", task, re.I)
    summary = re.search(r"\b(?:zusammenfass\w*|fasse\s+.+\s+zusammen|"
                        r"summari[sz]\w*|inhalt\w*|was\s+steht)\b", task, re.I)
    explicit_write = WRITE_VERB.search(task) and CALENDAR_OBJECT.search(task)
    return bool(note and summary and not explicit_write)
