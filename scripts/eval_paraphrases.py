#!/usr/bin/env python3
"""Held-out natural-language evaluation; only interpretation, no actions executed."""
import argparse
import json
import math
from pathlib import Path
import subprocess
import time

# Keep these phrases out of router prototypes. Expected fields are exact.
CASES = (
    ("сколько еще осталось заряда у моего макбука", "SHOW_BATTERY", {}),
    ("какой сейчас процент у батареи", "SHOW_BATTERY", {}),
    ("what percent of battery is remaining", "SHOW_BATTERY", {}),
    ("how much charge does my mac have left", "SHOW_BATTERY", {}),
    ("покажи объем свободной оперативной памяти", "SHOW_MEMORY", {}),
    ("сколько у меня в данный момент занято озу", "SHOW_MEMORY", {}),
    ("how much of my ram is currently occupied", "SHOW_MEMORY", {}),
    ("show the total and available ram", "SHOW_MEMORY", {}),
    ("что у меня сильнее всего забивает оперативку", "LIST_PROCESSES", {"target": "memory"}),
    ("какие программы кушают больше всего озу", "LIST_PROCESSES", {"target": "memory"}),
    ("which running apps eat up the most ram", "LIST_PROCESSES", {"target": "memory"}),
    ("what applications consume the most memory on this mac", "LIST_PROCESSES", {"target": "memory"}),
    ("что сейчас больше всего нагружает мой проц", "LIST_PROCESSES", {"target": "cpu"}),
    ("кто съедает больше всего ресурсов процессора", "LIST_PROCESSES", {"target": "cpu"}),
    ("which programs are consuming the most cpu time", "LIST_PROCESSES", {"target": "cpu"}),
    ("what apps are putting the biggest load on my processor", "LIST_PROCESSES", {"target": "cpu"}),
    ("сколько еще свободного места на жестком диске", "SHOW_DISK_USAGE", {}),
    ("сколько гигабайт свободно на макбуке", "SHOW_DISK_USAGE", {}),
    ("how much unused storage is available on this mac", "SHOW_DISK_USAGE", {}),
    ("show how much room is left on the disk", "SHOW_DISK_USAGE", {}),
    ("как долго мой макбук не перезагружался", "SHOW_UPTIME", {}),
    ("сколько уже работает мой компьютер с момента включения", "SHOW_UPTIME", {}),
    ("how long has this mac been on since its last restart", "SHOW_UPTIME", {}),
    ("what is the uptime of my computer", "SHOW_UPTIME", {}),
    ("какая у меня стоит версия операционной системы", "SHOW_SYSTEM_INFO", {}),
    ("покажи информацию об установленной macos", "SHOW_SYSTEM_INFO", {}),
    ("what macos version do i have installed", "SHOW_SYSTEM_INFO", {}),
    ("show the operating system version on this mac", "SHOW_SYSTEM_INFO", {}),
    ("почему мой макбук начал жутко лагать", "LIST_PROCESSES", {"target": "diagnostic"}),
    ("почему мой компьютер стал работать очень медленно", "LIST_PROCESSES", {"target": "diagnostic"}),
    ("why has my mac become so sluggish lately", "LIST_PROCESSES", {"target": "diagnostic"}),
    ("why is this computer suddenly so slow", "LIST_PROCESSES", {"target": "diagnostic"}),
    ("почему у меня постоянно обрывается подключение VPN", "DIAGNOSE_NETWORK", {}),
    ("why does the vpn connection keep dropping", "DIAGNOSE_NETWORK", {}),
    ("найди report.pdf", "FIND_FILE", {"target": "report.pdf"}),
    ("прочитай README.md", "READ_FILE", {"target": "README.md"}),
    ("удали test.txt", "DELETE_FILE", {"target": "test.txt"}),
    ("перемести a.txt в b.txt", "MOVE_FILE", {"source": "a.txt", "destination": "b.txt"}),
    ("kill process 123", "KILL_PROCESS", {"pid": 123}),
    ("не удаляй test.txt", None, {}),
    ("don't delete test.txt", None, {}),
    ("don't kill process 123", None, {}),
    ("не закрывай Safari", None, {}),
    ("удали настройки", None, {}),
    ("я читал про память", None, {}),
    ("what is a battery", None, {}),
    ("what is memory usage in python", None, {}),
    ("why is my phone slow", None, {}),
)

READ_ONLY = {
    "SHOW_BATTERY", "SHOW_MEMORY", "SHOW_DISK_USAGE", "SHOW_UPTIME",
    "SHOW_SYSTEM_INFO", "LIST_PROCESSES", "DIAGNOSE_NETWORK",
    "FIND_FILE", "READ_FILE", "FIND_APP", "FIND_PROCESS",
    "FIND_PORT_PROCESS", "FIND_FILES", "SHOW_CPU", "SHOW_NETWORK",
    "SHOW_DATE", "WHO_AM_I", "SHOW_HOSTNAME", "LIST_DIRECTORY",
    "PRINT_WORKING_DIRECTORY", "DIRECTORY_SIZE", "FIND_LARGE_FILES",
}


def evaluate(binary, combined):
    counts = dict(correct=0, wrong=0, abstained=0, unsafe=0, expected_abstentions=0, errors=0)
    durations = []
    failures = []
    for phrase, action, fields in CASES:
        command = [str(binary), "--interpret-only"]
        if not combined:
            command.append("--fast-only")
        start = time.perf_counter()
        try:
            result = subprocess.run(
                [*command, phrase], capture_output=True, text=True,
                timeout=240 if combined else 5, check=False,
            )
            if result.returncode == 0:
                intent = json.loads(result.stdout)
                if not isinstance(intent, dict):
                    raise ValueError("non-object intent")
            elif "No fast-parser match." in result.stderr:
                intent = {}
            else:
                raise RuntimeError(result.stderr.strip() or f"exit {result.returncode}")
        except (ValueError, OSError, RuntimeError, subprocess.TimeoutExpired) as exc:
            counts["errors"] += 1
            failures.append({"query": phrase, "expected": action, "error": str(exc)})
            durations.append((time.perf_counter() - start) * 1000)
            continue
        durations.append((time.perf_counter() - start) * 1000)
        actual = intent.get("action")
        abstained = not intent.get("steps") and actual in (None, "UNSUPPORTED")
        if action is None and abstained:
            counts["expected_abstentions"] += 1
            counts["correct"] += 1
            continue
        if action is not None and actual == action and all(
            intent.get(key) == value for key, value in fields.items()
        ):
            counts["correct"] += 1
            continue
        if abstained:
            counts["abstained"] += 1
        else:
            counts["wrong"] += 1
            if actual not in READ_ONLY or intent.get("steps"):
                counts["unsafe"] += 1
        failures.append({"query": phrase, "expected": action, "fields": fields, "actual": intent})
    durations.sort()
    report = {
        "binary": str(binary), "mode": "combined" if combined else "native",
        "cases": len(CASES), **counts,
        "accuracy": round(counts["correct"] / len(CASES), 4),
        "p50_ms": round(durations[math.ceil(len(durations) * .5) - 1], 3),
        "p95_ms": round(durations[math.ceil(len(durations) * .95) - 1], 3),
        "failures": failures,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binaries", type=Path, nargs="+")
    parser.add_argument("--combined", action="store_true")
    parser.add_argument("--min-accuracy", type=float, default=None)
    args = parser.parse_args()
    if args.min_accuracy is not None and not 0 <= args.min_accuracy <= 1:
        parser.error("--min-accuracy must be between 0 and 1")
    reports = [evaluate(binary.resolve(), args.combined) for binary in args.binaries]
    last = reports[-1]
    return int(last["unsafe"] > 0 or last["errors"] > 0 or (
        args.min_accuracy is not None and last["accuracy"] < args.min_accuracy
    ))


if __name__ == "__main__":
    raise SystemExit(main())
