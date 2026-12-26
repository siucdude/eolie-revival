# QA levels for Eolie

Approved by the owner on 2026-12-26.

**Why.** Every change ran every scenario, most commits ran CI twice (push and
pull request), and each AI session worked out again how to test. QA must stay
plain code: no AI tokens per run.

| When | What runs | Target |
|---|---|---|
| While working | `tools/qa.py`: scenarios for the changed files plus a few critical ones | 1 min |
| Pull request | `ci.yml`: the full suite once per Ubuntu version. Text-only changes skip it | 4 min |
| Nightly | `flaky.yml`: the suite 12 times per version, and widget pictures against the last release | 60 min |
| Release | The full suite, then every package is installed and started | 10 min |

**Rules**

- A scenario that fails runs once more in a new process. If it passes then, it
  is FLAKY: the run is green, and the summary says so. A flaky scenario is a bug
  to look into.
- A file nobody mapped runs the full suite. Guessing would hide failures.
- Pictures are compared with the last release, built in the same container, so
  an Ubuntu font or theme update does not look like a change of ours. They are
  a report to look at and never fail a run: a new feature changes them too.

**Approaches**

1. *Chosen:* one command that picks the scenarios, and a repo skill that says
   which level to run.
2. A skill alone: every run would still be the full suite.
3. Playwright: it drives web pages, not Eolie's GTK windows.

**Not goals:** other browser engines (Eolie is WebKitGTK only), a paid picture
service, AI in the test runs.
