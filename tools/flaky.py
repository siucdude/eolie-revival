#!/usr/bin/env python3
"""
Find flaky scenarios: run tools/exercise.py several times and count, for
each scenario, how often it passed, failed, crashed or hung.

    python3 tools/flaky.py                      whole suite, 5 times
    python3 tools/flaky.py --runs 20 spaces tls only matching scenarios
    python3 tools/flaky.py --headless ...       real keys (containers, CI)
    python3 tools/flaky.py --merge a.json b.json   one table from several

A scenario that sometimes passes is FLAKY, one that never does is BROKEN.
A flaky scenario can be a real bug: "spaces_move_pin" failed now and then
because every restored page got an extra Back entry (note 80). Look for the
bug before making the test more patient.

Runs go one after the other: on a desktop, windows that cover each other
are not drawn, and focus moves between them, which fails scenarios that
are fine. Logs of runs that did not pass are kept in _flaky/.
Exit code: 0 when every scenario passed every time, 1 otherwise.
"""

import argparse
import collections
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
START = re.compile(r"^\[exercise\] -> (\S+)$")
RESULT = re.compile(r"^\[exercise\] (\S+) +(PASS|FAIL|ERROR|WARN|SKIP) ?(.*)$")


def read_run(output, code):
    """
        Results of one run. A run that died is charged to the scenario it
        was in, or to "(quit)" when all of them had finished.
        @param output as str
        @param code as int, exit code (negative or > 128: a signal)
        @return [(name, status, detail)]
    """
    results = []
    current = None
    for line in output.splitlines():
        match = START.match(line)
        if match:
            current = match.group(1)
            continue
        match = RESULT.match(line)
        if match:
            results.append(match.groups())
            current = None
    summary = "==== exercise summary" in output
    signal = -code if code < 0 else code - 128 if code > 128 else 0
    # Under --headless the exit code is mutter's, so look for Python's dump
    fatal = re.search(r"^Fatal Python error: (.*)$", output, re.M)
    if signal or fatal:
        results.append((current or "(quit)", "CRASH",
                        fatal.group(1) if fatal else "signal %d" % signal))
    elif "Timeout (" in output and not summary:
        results.append((current or "(quit)", "HANG", "no end in time"))
    elif not summary:
        results.append((current or "(start)", "CRASH",
                        "no summary, exit code %d" % code))
    return results


def verdict(counts):
    """
        @param counts as Counter of statuses
        @return str or None when there is nothing to report
    """
    bad = sum(n for status, n in counts.items()
              if status not in ("PASS", "SKIP"))
    if not bad:
        return None
    return "FLAKY" if counts["PASS"] else "BROKEN"


def report(runs):
    """
        Markdown table of what did not always pass
        @param runs as [[(name, status, detail)]]
        @return (str, bool): the text, True when all passed
    """
    counts = collections.defaultdict(collections.Counter)
    details = collections.defaultdict(collections.Counter)
    for results in runs:
        names = {name for name, status, detail in results}
        # Only a crash or hang names these. The other runs passed there.
        for name in ("(quit)", "(start)"):
            if name not in names:
                counts[name]["PASS"] += 1
        for name, status, detail in results:
            counts[name][status] += 1
            if status not in ("PASS", "SKIP"):
                details[name]["%s: %s" % (status, detail)] += 1
    rows = []
    for name, count in counts.items():
        found = verdict(count)
        if found:
            total = sum(count.values())
            what = "; ".join("%s (%dx)" % (text[:200], n) for text, n in
                             details[name].most_common(3))
            rows.append((total - count["PASS"], name, found, total, what))
    lines = ["### Flaky scenarios: %d runs, %d scenarios" % (
        len(runs), len([n for n in counts if not n.startswith("(")])), ""]
    if not rows:
        lines.append("Every scenario passed every time.")
        return "\n".join(lines), True
    lines += ["| Scenario | | Not passed | What happened |",
              "|---|---|---|---|"]
    for bad, name, found, total, what in sorted(rows, reverse=True):
        lines.append("| `%s` | %s | %d of %d | %s |" % (
            name, found, bad, total, what.replace("|", "\\|")))
    return "\n".join(lines), False


def main():
    parser = argparse.ArgumentParser(description="Find flaky scenarios")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--json", help="also write the results here")
    parser.add_argument("--merge", nargs="+", metavar="FILE",
                        help="do not run: report on these --json files")
    parser.add_argument("names", nargs="*", help="parts of scenario names")
    args = parser.parse_args()
    runs = []
    if args.merge:
        for path in args.merge:
            with open(path, encoding="utf-8") as handle:
                runs += json.load(handle)
    else:
        logs = os.path.join(ROOT, "_flaky")
        os.makedirs(logs, exist_ok=True)
        command = [sys.executable, os.path.join(ROOT, "tools", "exercise.py")]
        if args.headless:
            command.append("--headless")
        env = dict(os.environ, PYTHONFAULTHANDLER="1")
        # The table below is the summary, not one per run
        env.pop("GITHUB_STEP_SUMMARY", None)
        for index in range(1, args.runs + 1):
            done = subprocess.run(command + args.names, env=env, text=True,
                                  errors="replace", stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT)
            results = read_run(done.stdout, done.returncode)
            runs.append(results)
            bad = [r for r in results if r[1] not in ("PASS", "SKIP")]
            print("run %d of %d: %s" % (index, args.runs, ", ".join(
                "%s %s" % (r[1], r[0]) for r in bad) or "all passed"),
                flush=True)
            if bad:
                with open(os.path.join(logs, "run-%d.log" % index), "w",
                          encoding="utf-8") as handle:
                    handle.write(done.stdout)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as handle:
            json.dump(runs, handle)
    text, clean = report(runs)
    print("\n" + text)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(text + "\n")
    # No runs is not a pass
    sys.exit(0 if clean and runs else 1)


if __name__ == "__main__":
    main()
