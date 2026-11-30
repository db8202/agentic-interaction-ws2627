# Agentic Human-AI Interaction

Universität Ulm – Wintersemester 2026/27

## Projektziel

KI-Agent zur Tages- und Reiseplanung mit simulierten Datenquellen sowie zur lokalen Terminerstellung.

## Installation

Python 3.11 oder neuer. Pakete installieren:

```powershell
py -m pip install -r requirements.txt
```

Die Konfiguration erfolgt über `.env` (nicht committen):

```dotenv
OPENAI_BASE_URL=https://api.groq.com/openai/v1
OPENAI_API_KEY=DEIN_API_KEY
MODEL=openai/gpt-oss-20b
DATA_BASE_URL=https://jhbelz.github.io/agentic-interaction-data/v1
```

## Übung 5: Preview und Direct

Für **jeden** Programmlauf muss `CONDITION` den Wert `preview` oder `direct` haben.

Die beiden Bedingungen verwenden denselben System-Prompt, dieselben Tools und dasselbe Modell.
Die Bedingung wird nur in Python ausgewertet, nicht an das Modell weitergegeben.

### Preview: vor jeder irreversiblen Aktion einzeln fragen

```powershell
$env:CONDITION = "preview"
Remove-Item Env:\AUTO_APPROVE -ErrorAction SilentlyContinue
py -m agent "Block one hour of buffer for me on 29 Oct 2026 at 17:00."
```

Mit `j` oder `ja` genehmigen. `n`, leere Eingabe oder EOF gelten als Ablehnung.

Bei Ablehnung wird nichts geschrieben und das Modell erhält `status=denied`.

Für automatisierte Preview-Tests kann `$env:AUTO_APPROVE = "1"` gesetzt werden.

### Direct: ohne Rückfrage ausführen

```powershell
$env:CONDITION = "direct"
py -m agent "Block one hour of buffer for me on 29 Oct 2026 at 17:00."
```

Der Ausführungsbericht wird danach auf **stderr** ausgegeben.

Plan und Zustimmungsfrage werden in Preview ebenfalls auf **stderr** ausgegeben.

Neue Termine stehen in `var/calendar.jsonl` (eine JSON-Zeile je Termin).
Diese Datei ist durch `.gitignore` ausgeschlossen.

Die Kalender-Lesefunktion liest weiterhin **ausschließlich aus der Mock-Datenquelle**.

### Bestehende Fragen testen

```powershell
$env:CONDITION = "direct"
py -m agent "Was ist HTML?"
py -m agent "Welche Termine habe ich am 29.10.2026 und am 30.10.2026?"
py -m agent "How do I get to Munich on 29 Oct 2026, and do I need an umbrella?"
```

Ohne gültige `CONDITION` endet der Agent mit Fehler (Exit-Code 1).

## Amershi-Guidelines: Kritik des Approval-Dialogs

Der reine Ja/Nein-Dialog verletzt teilweise **G9 (Support efficient correction)**,
weil der vorgeschlagene Termin im Dialog nicht direkt bearbeitet werden kann.

Zudem kann er **G3 (Time services based on context)** beeinträchtigen,
weil bei jeder irreversiblen Aktion unabhängig vom Nutzungskontext unterbrochen wird.