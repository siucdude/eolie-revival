#!/bin/sh
# The checks CI runs, in order. Meant for a throwaway Ubuntu container:
# GitHub Actions (.github/workflows/ci.yml) or tools/ci-docker.sh locally.
#
#   tools/ci.sh deps    install the packages (root, apt)
#   tools/ci.sh static  compile, meson validation (seconds)
#   tools/ci.sh audit   tools/gtk4_audit.py (needs a display: headless mutter)
#   tools/ci.sh suite [scenario...]
#                       tools/qa.py --headless: every scenario, or these
#   tools/ci.sh flaky [scenario...]
#                       tools/flaky.py: repeat them FLAKY_RUNS times (3)
#   tools/ci.sh         static, audit and suite; each runs even if an earlier one failed
#
# Don't run "suite" on your own desktop session: exercise.py --headless
# starts dbus-run-session, which has unmounted the document portal before
# (AGENTS.md). Use tools/ci-docker.sh instead.
set -eu
cd "$(dirname "$0")/.."

PACKAGES="python3 python3-gi python3-gi-cairo python3-cairo python3-bs4 python3-sentry-sdk
  gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-webkit-6.0 gir1.2-soup-3.0
  gir1.2-secret-1 gir1.2-graphene-1.0 libglib2.0-bin
  meson ninja-build desktop-file-utils appstream
  mutter dbus pipewire
  libgl1-mesa-dri fonts-dejavu-core fonts-cantarell
  hunspell-en-us iso-codes ca-certificates"

deps() {
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -q
    # shellcheck disable=SC2086
    apt-get install -y -q --no-install-recommends $PACKAGES
}

static() {
    echo "== compile"
    python3 -m compileall -q eolie tools run_local.py
    echo "== meson: desktop, appdata, schema"
    rm -rf _ci_build
    meson setup _ci_build --prefix=/tmp/eolie-ci-prefix >/dev/null
    meson test -C _ci_build --print-errorlogs
}

session() {
    # A container has no session: give mutter and GTK what a login gives
    : "${XDG_RUNTIME_DIR:=/tmp/xdg-runtime-$(id -u)}"
    export XDG_RUNTIME_DIR
    mkdir -p "$XDG_RUNTIME_DIR"
    chmod 700 "$XDG_RUNTIME_DIR"
    # Docker's seccomp profile blocks the user namespaces WebKit's bubblewrap
    # sandbox needs. Only the local test site is loaded, so run unsandboxed.
    export WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS=1
    # Software rendering; no GPU in CI
    export LIBGL_ALWAYS_SOFTWARE=1 GSK_RENDERER="${GSK_RENDERER:-cairo}"
    # A crash prints the Python stack of every thread
    export PYTHONFAULTHANDLER=1
}

audit() {
    session
    # Loads every .ui file, so it needs a display too
    echo "== GTK4 audit (sections 1-3, 6-9 must be 0)"
    dbus-run-session -- mutter --headless --wayland --no-x11 \
        --virtual-monitor 1280x800 -- \
        python3 -W ignore::DeprecationWarning tools/gtk4_audit.py
}

suite() {
    session
    # Whole-run hang guard (exercise.py's default 180 s is for a fast desktop)
    export EXERCISE_TIMEOUT="${EXERCISE_TIMEOUT:-900}"
    export EXERCISE_SHOTS="${EXERCISE_SHOTS:-$PWD/_ci_shots}"
    mkdir -p "$EXERCISE_SHOTS"
    # Mutter's ScreenCast (exercise.py click(): real pointer) needs PipeWire
    pipewire >/dev/null 2>&1 &
    pw=$!
    trap 'kill $pw 2>/dev/null' EXIT
    echo "== qa.py"
    # Tries a failed scenario once more and reports it as FLAKY
    [ $# -gt 0 ] || set -- full
    python3 tools/qa.py --headless --no-static "$@" || {
        # The log is the only trace of a failure in a container
        cat _qa/last.log
        return 1
    }
}

flaky() {
    session
    export EXERCISE_TIMEOUT="${EXERCISE_TIMEOUT:-900}"
    mkdir -p _flaky
    pipewire >/dev/null 2>&1 &
    pw=$!
    trap 'kill $pw 2>/dev/null' EXIT
    # Scenario names from the workflow's input are split on spaces here
    # shellcheck disable=SC2086
    python3 tools/flaky.py --headless --runs "${FLAKY_RUNS:-3}" \
        --json _flaky/results.json -- ${FLAKY_SCENARIOS:-} "$@"
}

all() {
    # Run every check even when an earlier one fails; fail at the end
    failed=""
    for step in static audit suite; do
        # its own process: set -e is off inside "cmd || ..."
        sh tools/ci.sh "$step" || failed="$failed $step"
    done
    if [ -n "$failed" ]; then
        echo "== FAILED:$failed"
        return 1
    fi
    echo "== all checks passed"
}

case "${1:-all}" in
    deps) deps ;;
    static) static ;;
    audit) audit ;;
    suite) shift; suite "$@" ;;
    flaky) shift; flaky "$@" ;;
    all) all ;;
    *) echo "usage: $0 [deps|static|audit|suite [scenario...]|flaky [scenario...]|all]" >&2
       exit 2 ;;
esac
