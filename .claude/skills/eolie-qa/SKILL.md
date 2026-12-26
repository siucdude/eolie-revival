---
name: eolie-qa
description: Use when testing, verifying or releasing any change to Eolie Revival, when CI or a scenario fails or is flaky, or before saying that something works, is fixed or is ready to merge.
---

# Eolie QA

Plain code does the testing. Do not write throwaway test loops or grep full
logs: `tools/qa.py` picks the scenarios, retries, and prints only failures.

## Which level

| Situation | Command |
|---|---|
| Changed something | `python3 tools/qa.py` |
| Unsure what that runs | `python3 tools/qa.py --plan` |
| Shared code, before the pull request | `python3 tools/qa.py full` |
| One feature, again | `python3 tools/qa.py zoom =tabs` (`=` is the exact name) |
| Pull request is open | `tools/ci-report.sh` (add a run id for an older run) |
| "Sometimes fails" | `python3 tools/flaky.py --runs 10 <name>`, or `gh workflow run flaky.yml --ref <branch> -f scenarios="<name>"` |
| Release | "Releases and packages" in `AGENTS.md`, plus the last nightly run's summary and pictures |

Only text changed: nothing to run.

## Reading the result

- **FAIL**: failed twice. Read that scenario's part of `_qa/last.log`.
- **FLAKY**: failed, then passed. Treat it as a bug. Two "flaky" scenarios were
  real: a wrong Back list (note 80) and a missing phishing list (note 83).
  Do not add waiting time before you know the cause.
- **SKIP** on a desktop: needs real keys or a real pointer. CI runs these. Say
  so when you report.
- `(quit)`: every scenario ended, then the app crashed while closing.

Report what ran, what failed, and what was not tested. "CI is green" is not
"tried by hand".

## A bug

1. Write a scenario in `tools/exercise.py` that fails, and see it fail.
2. Fix. See it pass.
3. `python3 tools/qa.py`.
4. Add a row to `MAINTAINER_NOTES.md` section 4: symptom, cause, fix.

New `eolie/` file: add it to `AREAS` in `tools/qa.py`, or each change to it runs
the full suite.

## Traps

| Trap | Do this |
|---|---|
| `--headless` on a desktop unmounts the document portal | Containers and CI only |
| Several desktop runs at once steal focus, and covered windows are not drawn: false failures | One run at a time |
| The test windows open on the owner's screen | Say so before a full run |
| Fails only in CI on 26.04 | The container has no settings daemon (font DPI 0, note 82) and no GPU. Push a temporary branch that prints the state after each scenario |
| `flatpak uninstall --delete-data io.eolie.Eolie` | Deletes the owner's real profile. Use `packaging/check-flatpak.sh` |
| Fixed waits | `wait_for(condition, seconds)` |
| A test that depends on another site | Serve it from the local test site |
