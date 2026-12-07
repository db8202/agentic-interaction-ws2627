"""JSONL-Log mit CONDITION und Herkunft (user oder trigger)."""

import json
import os
from datetime import datetime
from pathlib import Path

# Ein CLI-Aufruf startet nur einen Programmlauf. Deshalb reicht
# hier ein einfacher Metadatenzustand fuer alle Log-Zeilen dieses Laufs.
_RUN_ORIGIN = "user"
_RUN_SIGNAL = None


def set_run_context(origin, signal=None):
    """Herkunft fuer ALLE folgenden Log-Eintraege dieses Laufs festlegen."""
    global _RUN_ORIGIN, _RUN_SIGNAL
    if origin not in ("user", "trigger"):
        raise ValueError("Unbekannte Log-Herkunft.")
    _RUN_ORIGIN = origin
    _RUN_SIGNAL = signal


def write_log(run_id, event, tool=None, args=None, ok=True, model=None, duration_ms=0):
    log_dir = Path(__file__).resolve().parent.parent / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)

    entry = {
        "ts": datetime.now().astimezone().isoformat(),
        "run_id": run_id,
        "condition": os.getenv("CONDITION"),
        "origin": _RUN_ORIGIN,
        "signal": _RUN_SIGNAL,
        "event": event,
        "tool": tool,
        "args": args if args is not None else {},
        "ok": ok,
        "model": model,
        "duration_ms": duration_ms,
    }
    log_file = log_dir / f"{run_id}.jsonl"
    with log_file.open("a", encoding="utf-8") as file:
        file.write(json.dumps(entry, ensure_ascii=False) + "\n")
