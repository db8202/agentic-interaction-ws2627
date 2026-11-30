"""Steuert den Agent Loop, die Tools und die Zustimmung fuer Schreibaktionen."""

import json
import os
import sys
import time
import uuid
from pathlib import Path

from dotenv import load_dotenv

from agent.calendar import get_calendar_day
from agent.travel import get_weather, get_train_connections
from agent.appointments import create_appointment
from agent.model import SYSTEM_PROMPT, TOOLS, request_model
from agent.runlog import write_log


MAX_MODEL_STEPS = 6
MAX_TOOL_CALLS_PER_STEP = 5
MAX_TOTAL_TOOL_CALLS = 12

# Nur hier definieren wir, welche Werkzeuge eine Zustimmung benoetigen.
IRREVERSIBLE_TOOLS = {"create_appointment"}
ALLOWED_TOOLS = {
    "get_calendar_day", "get_weather", "get_train_connections", "create_appointment"
}


def elapsed_ms(start):
    """Berechnet die Dauer seit start in Millisekunden."""
    return round((time.perf_counter() - start) * 1000, 3)


def ask_approval(tool_name, arguments, run_id, model):
    """Zeigt den Plan und fragt einzeln vor einer irreversiblen Aktion."""
    plan = f"{tool_name}: {json.dumps(arguments, ensure_ascii=False)}"
    print(f"Plan: {plan}", file=sys.stderr)
    write_log(
        run_id=run_id, event="approval_request", tool=tool_name,
        args=arguments, model=model
    )

    if os.getenv("AUTO_APPROVE") == "1":
        approved = True
    else:
        print("Zustimmen? [j/N]: ", end="", file=sys.stderr, flush=True)
        try:
            answer = input().strip().lower()
        except EOFError:
            answer = ""
        approved = answer in ("j", "ja", "y", "yes")

    write_log(
        run_id=run_id,
        event="approval_granted" if approved else "approval_denied",
        tool=tool_name,
        args=arguments,
        model=model
    )
    return approved


def main():
    run_id = str(uuid.uuid4())
    run_start = time.perf_counter()
    task = " ".join(sys.argv[1:]).strip()
    model = None

    try:
        # CONDITION wird NUR in Python ausgewertet, nicht im System-Prompt.
        project_dir = Path(__file__).resolve().parent.parent
        load_dotenv(project_dir / ".env", override=False)
        condition = os.getenv("CONDITION")

        # Jeder Logeintrag enthaelt die Bedingung (siehe runlog.py).
        write_log(
            run_id=run_id, event="user_task",
            args={"task": task}, duration_ms=elapsed_ms(run_start)
        )
        if condition not in ("preview", "direct"):
            raise ValueError("CONDITION muss preview oder direct sein.")
        if not task:
            raise ValueError("Bitte eine Frage eingeben.")

        model = os.getenv("MODEL")
        api_key = os.getenv("OPENAI_API_KEY")
        base_url = os.getenv("OPENAI_BASE_URL")
        data_url = os.getenv("DATA_BASE_URL")
        if not all([model, api_key, base_url, data_url]):
            raise ValueError("Konfiguration unvollstaendig.")

        max_steps = int(os.getenv("AGENT_MAX_STEPS", str(MAX_MODEL_STEPS)))
        if not 1 <= max_steps <= 20:
            raise ValueError("AGENT_MAX_STEPS muss zwischen 1 und 20 liegen.")

        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": task}
        ]
        calendar_cache = {}
        total_tool_calls = 0

        # AEUSSERE SCHLEIFE: Jeder Durchlauf ist eine neue Modellentscheidung.
        for step in range(1, max_steps + 1):
            write_log(
                run_id=run_id, event="model_request",
                args={
                    "step": step, "messages": messages,
                    "tools": TOOLS, "tool_choice": "auto"
                },
                model=model
            )
            model_start = time.perf_counter()
            response = request_model(messages)
            model_duration = elapsed_ms(model_start)

            if not response.choices:
                raise RuntimeError("Groq hat keine Antwortmoeglichkeit geliefert.")

            choice = response.choices[0]
            message = choice.message
            tool_calls = message.tool_calls or []
            write_log(
                run_id=run_id, event="model_response",
                args={
                    "step": step,
                    "finish_reason": choice.finish_reason,
                    "tool_count": len(tool_calls)
                },
                model=model, duration_ms=model_duration
            )

            if choice.finish_reason == "length":
                raise RuntimeError("Modellantwort wurde wegen Laengenlimit abgeschnitten.")

            # Keine Tools mehr: nur eine regulaere, nicht leere Antwort akzeptieren.
            if not tool_calls:
                if choice.finish_reason != "stop":
                    raise RuntimeError(
                        f"Modell nicht regulaer beendet: {choice.finish_reason}"
                    )
                answer = message.content
                if not isinstance(answer, str) or not answer.strip():
                    raise RuntimeError("Keine finale Antwort vom Modell erhalten.")
                write_log(
                    run_id=run_id, event="final",
                    args={"step": step, "answer": answer},
                    model=model, duration_ms=model_duration
                )
                print(answer)
                return 0

            # Schutzgrenzen VOR der Ausfuehrung kontrollieren.
            if step == max_steps:
                raise RuntimeError(
                    f"Schrittlimit erreicht ({max_steps} Modellaufrufe): "
                    "Es werden noch Tools angefordert."
                )
            if len(tool_calls) > MAX_TOOL_CALLS_PER_STEP:
                raise RuntimeError("Zu viele Tool-Aufrufe in einem Modellschritt.")

            for call in tool_calls:
                if (
                    not isinstance(call.id, str)
                    or not call.id
                    or call.function is None
                ):
                    raise RuntimeError("Unvollstaendige Tool-Anforderung von Groq.")

            ids = [call.id for call in tool_calls]
            if len(ids) != len(set(ids)):
                raise RuntimeError("Doppelte Tool-Call-IDs von Groq erhalten.")
            if total_tool_calls + len(tool_calls) > MAX_TOTAL_TOOL_CALLS:
                raise RuntimeError("Gesamtlimit fuer Tool-Aufrufe erreicht.")
            total_tool_calls += len(tool_calls)

            # Zuerst die Modellnachricht mit allen Tool-Anforderungen speichern.
            messages.append({
                "role": "assistant",
                "content": message.content,
                "tool_calls": [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.function.name,
                            "arguments": call.function.arguments
                        }
                    }
                    for call in tool_calls
                ]
            })

            # INNERE SCHLEIFE: Jede Werkzeuganforderung einzeln bearbeiten.
            for call in tool_calls:
                tool_name = call.function.name
                raw_args = call.function.arguments

                try:
                    arguments = json.loads(raw_args)
                except (ValueError, TypeError):
                    arguments = None

                log_args = (
                    arguments if isinstance(arguments, dict)
                    else {"raw_arguments": raw_args}
                )
                write_log(
                    run_id=run_id, event="tool_call", tool=tool_name,
                    args=log_args, model=model, duration_ms=model_duration
                )
                tool_start = time.perf_counter()

                try:
                    if tool_name not in ALLOWED_TOOLS:
                        raise ValueError(f"Unbekanntes Tool: {tool_name}")
                    if not isinstance(arguments, dict):
                        raise ValueError("Tool-Argumente sind kein JSON-Objekt.")
                    if not isinstance(arguments.get("date"), str):
                        raise ValueError("Datum fehlt oder ist kein String.")

                    day = arguments["date"]

                    # ZUSTIMMUNG: Nur in Preview und nur fuer irreversible Tools.
                    approved = True
                    if tool_name in IRREVERSIBLE_TOOLS and condition == "preview":
                        approved = ask_approval(tool_name, arguments, run_id, model)

                    if not approved:
                        result = {
                            "status": "denied",
                            "message": "Aktion wurde nicht genehmigt."
                        }
                        source = "approval"

                    elif tool_name == "get_calendar_day":
                        if day in calendar_cache:
                            result = calendar_cache[day]
                            source = "cache"
                        else:
                            result = get_calendar_day(day, data_url)
                            if isinstance(result, dict) and result.get("status") != "error":
                                calendar_cache[day] = result
                            source = "api"

                    elif tool_name == "get_weather":
                        city = arguments.get("city")
                        if not isinstance(city, str):
                            raise ValueError("Stadt fehlt oder ist kein String.")
                        result = get_weather(city, day, data_url)
                        source = "api"

                    elif tool_name == "get_train_connections":
                        to_city = arguments.get("to_city")
                        from_city = arguments.get("from_city")
                        if not isinstance(to_city, str):
                            raise ValueError("Zielort fehlt oder ist kein String.")
                        if from_city is not None and not isinstance(from_city, str):
                            raise ValueError("Startort muss ein String sein.")
                        result = get_train_connections(from_city, to_city, day, data_url)
                        source = "api"

                    elif tool_name == "create_appointment":
                        result = create_appointment(
                            day,
                            arguments.get("start"),
                            arguments.get("end"),
                            arguments.get("title")
                        )
                        source = "local"

                    if not isinstance(result, dict):
                        raise ValueError("Tool lieferte kein JSON-Objekt.")
                    ok = result.get("status") != "error"
                    if not ok:
                        source = "error"

                except Exception as error:
                    # Einzelne Tool-Fehler beenden NICHT sofort den Agent Loop.
                    result = {
                        "status": "error",
                        "type": type(error).__name__,
                        "message": str(error)
                    }
                    ok = False
                    source = "error"

                # Bericht ERST NACH der Bearbeitung; bei Direct nie vorher fragen.
                if tool_name in IRREVERSIBLE_TOOLS:
                    if result.get("status") == "ok":
                        appointment = result.get("appointment", {})
                        print(
                            "Bericht: Termin erstellt: "
                            f"{appointment.get('date')} "
                            f"{appointment.get('start')}-{appointment.get('end')} "
                            f"{appointment.get('title')}",
                            file=sys.stderr
                        )
                    elif result.get("status") == "denied":
                        print("Bericht: Aktion nicht genehmigt.", file=sys.stderr)
                    else:
                        print(f"Bericht: Aktion fehlgeschlagen: {result}", file=sys.stderr)

                write_log(
                    run_id=run_id, event="tool_result", tool=tool_name,
                    args={"result": result, "source": source},
                    ok=ok, model=model, duration_ms=elapsed_ms(tool_start)
                )
                messages.append({
                    "role": "tool",
                    "tool_call_id": call.id,
                    "content": json.dumps(result, ensure_ascii=False)
                })

            # Naechster Durchlauf: Groq erhaelt alle neuen Tool-Ergebnisse.

        raise RuntimeError("Schrittlimit ohne finale Antwort erreicht.")

    except Exception as error:
        # Endgueltiger Fehler: Log + Exit-Code 1.
        try:
            write_log(
                run_id=run_id, event="error",
                args={"type": type(error).__name__, "message": str(error)},
                ok=False, model=model, duration_ms=elapsed_ms(run_start)
            )
        except Exception as log_error:
            print(f"Auch Logging fehlgeschlagen: {log_error}", file=sys.stderr)
        print(f"Fehler: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())