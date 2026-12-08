#!/usr/bin/env python3
"""Measure CLI startup + native intent parsing, without executing actions."""
import argparse
import json
import math
from pathlib import Path
import statistics
import subprocess
import time

CASES = (
    ("which process uses the most memory", "LIST_PROCESSES", "memory"),
    ("найди что жрёт больше памяти", "LIST_PROCESSES", "memory"),
    ("кто сжирает озу", "LIST_PROCESSES", "memory"),
    ("какие процессы отъедают память", "LIST_PROCESSES", "memory"),
    ("почему постоянно отваливается VPN", "DIAGNOSE_NETWORK", None),
    ("why does my VPN keep disconnecting", "DIAGNOSE_NETWORK", None),
    ("почему мак тормозит", "LIST_PROCESSES", "diagnostic"),
    (". найди что жрёт больше памяти", "LIST_PROCESSES", "memory"),
)


def run(binary, phrase):
    start = time.perf_counter_ns()
    result = subprocess.run(
        [str(binary), "--fast-only", "--interpret-only", phrase],
        capture_output=True, text=True, timeout=5, check=False,
    )
    elapsed = (time.perf_counter_ns() - start) / 1e6
    try:
        intent = json.loads(result.stdout)
    except ValueError:
        intent = None
    if result.returncode or not isinstance(intent, dict):
        intent = {}
    return elapsed, intent


def evaluate(binary, repeats):
    coverage = 0
    all_times = []
    for phrase, action, target in CASES:
        times = []
        correct = True
        for _ in range(repeats):
            elapsed, intent = run(binary, phrase)
            correct &= intent.get("action") == action and (
                target is None or intent.get("target") == target
            )
            times.append(elapsed)
        coverage += int(correct)
        all_times.extend(times)
        p95 = sorted(times)[math.ceil(len(times) * .95) - 1]
        print(f"{'PASS' if correct else 'MISS':4} p50={statistics.median(times):7.2f} ms "
              f"p95={p95:7.2f} ms  {phrase}")
    print(f"Coverage: {coverage}/{len(CASES)}")
    return coverage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("binaries", nargs="+", type=Path)
    parser.add_argument("--repeats", type=int, default=30)
    parser.add_argument("--require-last-pass", action="store_true")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    coverage = 0
    for binary in args.binaries:
        print(f"\n{binary}")
        coverage = evaluate(binary.resolve(), args.repeats)
    return int(args.require_last_pass and coverage != len(CASES))


if __name__ == "__main__":
    raise SystemExit(main())
