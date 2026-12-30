#!/usr/bin/env python3
"""
The one command for testing a change. Runs only what the change needs,
tries a failed scenario once more, and prints only what did not pass.

    python3 tools/qa.py            changed files since gtk4-migration
    python3 tools/qa.py --plan     say what would run, run nothing
    python3 tools/qa.py full       every scenario
    python3 tools/qa.py tabs zoom  scenarios whose name has these
    python3 tools/qa.py --headless ...   containers and CI only (AGENTS.md)

PASS   nothing to do
FLAKY  failed, then passed in a new process: a bug to look into, exit 0
FAIL   failed twice, exit 1

The full log is _qa/last.log. No AI and no pip packages are needed.
"""

import argparse
import ast
import os
import re
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from flaky import read_run  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOGS = os.path.join(ROOT, "_qa")
EXERCISE = "tools/exercise.py"
BASE = "origin/gtk4-migration"

# Always run: if one of these breaks, Eolie can't be used
CRITICAL = ["startup", "load_page", "tabs", "back_forward",
            "address_bar_typing", "spaces_restore", "=download",
            "=bookmarks", "stats_session"]

# File name pattern -> parts of scenario names ("=x" is exactly x). The
# first match counts. A file that matches nothing runs the full suite.
AREAS = [
    (r"eolie/bookmark_xbel|eolie/dialog_import_bookmarks",
     ["bookmark", "import_"]),
    (r"eolie/.*bookmark|data/.*[Bb]ookmark", ["bookmark"]),
    (r"eolie/.*space|data/.*[Ss]pace", ["spaces", "session"]),
    (r"eolie/content_blocker", ["block", "phishing", "stats"]),
    (r"eolie/phishing|data/phishing|tools/phishing_list", ["phishing"]),
    (r"eolie/(css_|webview_night|application_night)", ["night"]),
    (r"eolie/(widget_uri|popover_uri|toolbar_title)|data/PopoverUri",
     ["address_bar", "uribar", "inline", "suggestions", "populars",
      "bookmark", "security_icon", "history"]),
    (r"eolie/widget_download_button\.py",
     ["download", "=sidebar_downloads", "=sidebar_footer"]),
    (r"eolie/(download_manager|popover_downloads)|data/.*[Dd]ownload",
     ["download"]),
    (r"eolie/widget_sidebar_footer\.py",
     ["sidebar", "=history_popover", "=history"]),
    (r"eolie/(pages_manager|sites_manager|menu_sites|menu_pages)",
     ["sidebar", "tab", "spaces", "overview"]),
    (r"eolie/(widget_find)", ["find"]),
    (r"eolie/(dialog_settings|settings_view|settings_search|container_settings|"
     r"dialog_search|dialog_modify_ua|search)|"
     r"data/.*[Ss]ettings",
     ["settings", "search", "user_agent", "stats"]),
    (r"eolie/(database_history|menu_history|dialog_clear|popover_history)",
     ["history", "=history_popover", "clear_data", "populars"]),
    (r"eolie/(totp|helper_totp|menu_code|webview_codes|dialog_totp|"
     r"qr_code)\.py|data/javascript/(CodeMenu|SetCode)\.js|data/jsqr/",
     ["passwords", "totp"]),
    (r"eolie/(.*[Cc]redentials|helper_passwords|menu_form)|"
     r"data/(PopoverCredentials|javascript/(Submit|SetForms|FormMenu))",
     ["passwords", "typing"]),
    (r"eolie/(popover_tls|webview_errors)", ["tls", "security_icon"]),
    (r"eolie/webview_signals_menu", ["context_menu", "save_", "new_tab"]),
    (r"eolie/(container_reading)|data/Readability", ["reader"]),
    (r"eolie/(container_responsive)", ["responding", "typing"]),
    (r"eolie/(container_expose)", ["overview"]),
    (r"eolie/(popover_javascript)", ["js_dialogs"]),
    (r"eolie/(telemetry)", ["telemetry", "crash_report"]),
    (r"eolie/(update_check|widget_update_notice)", ["update_", "about"]),
    (r"eolie/(menu_languages)", ["spell", "dictionary"]),
    (r"eolie/translations|po/", ["translations"]),
    (r"eolie/(menu_toolbar|toolbar_)", ["toolbar", "zoom", "fullscreen",
                                        "hide_sidebar", "=download"]),
]

# No scenario can notice these
NO_SCENARIOS = re.compile(
    r"\.(md|txt)$|^docs/|^\.github/|^\.claude/|^packaging/|^snap/|"
    r"^\.gitignore$|^LICENSE|^data/.*(appdata|metainfo|desktop)|"
    r"^tools/(?!exercise)|^meson")


def git(*args):
    """
        @return str, "" when git fails
    """
    done = subprocess.run(["git", "-C", ROOT] + list(args), text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return done.stdout if done.returncode == 0 else ""


def scenario_names(source):
    """
        @param source as str, exercise.py
        @return [str], in the order they run
    """
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and \
                getattr(node.targets[0], "id", "") == "SCENARIOS":
            return [item.id[2:] for item in node.value.elts]
    raise SystemExit("no SCENARIOS list in " + EXERCISE)


def functions(source):
    """
        @return {str: str}: every scenario's code, and "" for all the rest
    """
    parts = {"": ""}
    tree = ast.parse(source)
    for node in tree.body:
        name = getattr(node, "name", "")
        if name.startswith("s_"):
            parts[name[2:]] = ast.dump(node)
        elif not (isinstance(node, ast.Assign) and
                  getattr(node.targets[0], "id", "") == "SCENARIOS"):
            parts[""] += ast.dump(node)
    return parts


def matches(pattern, name):
    return name == pattern[1:] if pattern.startswith("=") else pattern in name


def pick(files, base, names, source):
    """
        What a change needs
        @param files as [str], changed files
        @param base as str, commit they changed from
        @param names as [str], all scenarios
        @param source as str, exercise.py now
        @return ([str] scenarios, [str] reasons), all when unsure
    """
    wanted, reasons = set(), []
    for path in files:
        if path == EXERCISE:
            old = git("show", "%s:%s" % (base, path))
            before, after = functions(old or "pass"), functions(source)
            if before[""] != after[""]:
                reasons.append("%s: shared code, everything" % path)
                return list(names), reasons
            changed = {n for n in after if after[n] != before.get(n)}
            wanted |= changed
            reasons.append("%s: %d changed scenarios" % (path, len(changed)))
            continue
        if NO_SCENARIOS.search(path):
            continue
        for pattern, areas in AREAS:
            if re.match(pattern, path):
                wanted |= {n for n in names
                           if any(matches(a, n) for a in areas)}
                reasons.append("%s: %s" % (path, " ".join(areas)))
                break
        else:
            reasons.append("%s: used everywhere, everything" % path)
            return list(names), reasons
    if not reasons:
        return [], ["no change that a scenario can notice"]
    wanted |= {n for n in names if any(matches(c, n) for c in CRITICAL)}
    return [n for n in names if n in wanted], reasons


def run(names, everything, headless, log):
    """
        @param names as [str], scenarios to run
        @return ({name: (status, detail)}, [str] errors outside scenarios)
    """
    command = [sys.executable, os.path.join(ROOT, EXERCISE)]
    if headless:
        command.append("--headless")
    if not everything:
        command += ["=" + name for name in names]
    env = dict(os.environ, PYTHONFAULTHANDLER="1")
    # This script writes the summary, once, after the second try
    env.pop("GITHUB_STEP_SUMMARY", None)
    # On a desktop, 180 s is short for the full suite
    env.setdefault("EXERCISE_TIMEOUT", "600")
    done = subprocess.run(command, env=env, text=True, errors="replace",
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    log.write("$ %s\n%s\nexit code %d\n" % (
        " ".join(command), done.stdout, done.returncode))
    log.flush()
    results = {name: (status, detail)
               for name, status, detail in read_run(done.stdout,
                                                    done.returncode)}
    ended = "(quit)" in results or "==== exercise summary" in done.stdout
    for name in names:
        if name not in results:
            results[name] = ("NOT RUN", "no result from it" if ended else
                             "the app died before it")
    bad = any(s not in ("PASS", "SKIP") for s, d in results.values())
    if done.returncode and not bad:
        lines = [l.strip() for l in done.stdout.splitlines()
                 if l.startswith("  - ")]
        results["(outside)"] = ("ERROR", "; ".join(lines) or
                                "exit code %d" % done.returncode)
    return results


def static_checks():
    """
        @return bool
    """
    print("compile", end=" ", flush=True)
    done = subprocess.run([sys.executable, "-m", "compileall", "-q", "eolie",
                           "tools", "run_local.py"], cwd=ROOT, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    print("ok" if done.returncode == 0 else "FAILED\n" + done.stdout)
    if done.returncode:
        return False
    if not os.environ.get("WAYLAND_DISPLAY") and \
            not os.environ.get("DISPLAY"):
        print("GTK4 audit skipped: no display")
        return True
    print("GTK4 audit", end=" ", flush=True)
    done = subprocess.run([sys.executable, "-W", "ignore",
                           "tools/gtk4_audit.py"], cwd=ROOT, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    clean = done.returncode == 0
    print("ok" if clean else "FAILED: python3 tools/gtk4_audit.py")
    return clean


def summary(flaky, failed, skipped, total, seconds):
    """
        @return str, Markdown
    """
    lines = ["### Scenarios: %d run in %d s, %d failed, %d flaky, "
             "%d skipped" % (total, seconds, len(failed), len(flaky),
                             len(skipped))]
    if failed or flaky:
        lines += ["", "| Scenario | | What happened |", "|---|---|---|"]
        for word, rows in (("FAIL", failed), ("FLAKY", flaky)):
            lines += ["| `%s` | %s | %s |" % (
                name, word, detail.replace("|", "\\|")[:300])
                for name, detail in rows]
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(
        description="Test a change: only what it needs, only failures shown")
    parser.add_argument("names", nargs="*",
                        help='"full", or parts of scenario names')
    parser.add_argument("--plan", action="store_true")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--no-static", action="store_true",
                        help="scenarios only")
    parser.add_argument("--base", default=BASE)
    args = parser.parse_args()

    with open(os.path.join(ROOT, EXERCISE), encoding="utf-8") as handle:
        source = handle.read()
    names = scenario_names(source)
    if args.names == ["full"]:
        chosen, reasons = names, ["full suite"]
    elif args.names:
        chosen = [n for n in names
                  if any(matches(w, n) for w in args.names)]
        reasons = ["asked for: " + " ".join(args.names)]
        if not chosen:
            print("no scenario matches " + " ".join(args.names))
            sys.exit(2)
    else:
        base = git("merge-base", args.base, "HEAD").strip()
        if not base:
            print("can't compare with %s: running everything" % args.base)
            chosen, reasons = names, ["no base commit"]
        else:
            files = git("diff", "--name-only", base).split("\n") + git(
                "ls-files", "--others", "--exclude-standard").split("\n")
            chosen, reasons = pick(sorted(set(filter(None, files))), base,
                                   names, source)
    for reason in reasons:
        print("  " + reason)
    print("%d of %d scenarios" % (len(chosen), len(names)))
    if args.plan:
        print(" ".join(chosen))
        return
    good = args.no_static or static_checks()
    if not chosen:
        sys.exit(0 if good else 1)

    started = time.time()
    os.makedirs(LOGS, exist_ok=True)
    flaky, failed = [], []
    with open(os.path.join(LOGS, "last.log"), "w", encoding="utf-8") as log:
        everything = len(chosen) == len(names)
        results = run(chosen, everything, args.headless, log)
        bad = {n: r for n, r in results.items()
               if r[0] not in ("PASS", "SKIP")}
        if bad:
            print("trying again: " + " ".join(bad), flush=True)
            again = [n for n in names if n in bad]
            # A crash while quitting has no scenario: start and quit again
            second = run(again or ["startup"], False, args.headless, log)
            for name, (status, detail) in bad.items():
                text = "%s: %s" % (status, detail)
                now = second.get(name, ("PASS", ""))
                if now[0] in ("PASS", "SKIP"):
                    # One that never had its turn did nothing wrong
                    if status != "NOT RUN":
                        flaky.append((name, text))
                else:
                    failed.append((name, text))
            known = set(bad)
            failed += [(n, "%s: %s" % r) for n, r in second.items()
                       if r[0] not in ("PASS", "SKIP") and n not in known]
    skipped = [n for n, r in results.items() if r[0] == "SKIP"]
    text = summary(flaky, failed, skipped, len(chosen),
                   time.time() - started)
    print("\n" + text)
    if skipped:
        print("\nSkipped, they need real keys or a real pointer (CI runs "
              "them): " + " ".join(skipped))
    if failed or flaky:
        print("\nLog: " + os.path.join("_qa", "last.log"))
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(text + "\n")
    sys.exit(0 if good and not failed else 1)


if __name__ == "__main__":
    main()
