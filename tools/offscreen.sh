#!/bin/bash
# Copyright (c) 2026 ExColo <hello@eolie.io>
# License: GPL-3.0-or-later
#
# Feature scenarios on a desktop that somebody is using: nothing shows on the
# screen, and the desktop always comes first. Each scenario gets its own app
# and its own virtual display (GTK's broadwayd).
#
#   tools/offscreen.sh                  every scenario (about 8 minutes)
#   tools/offscreen.sh spaces_ui menu   these, by their exact names
#
# At most two run at a time, with at most half of the processor, and only
# time that no other program wants. A second run waits for the first, from
# any worktree. Eight at a time took the panel of a desktop down (2026-12-30):
# do not go around this script to be faster.
#
# Scenarios that need real keys or a real pointer skip. fullscreen,
# hide_sidebar and settings_subpages fail here and pass in CI: broadwayd has
# no window manager.
set -u
cd "$(dirname "$0")/.." || exit 1
JOBS=2
export OFFSCREEN_OUT="${OFFSCREEN_OUT:-${XDG_CACHE_HOME:-$HOME/.cache}/eolie-offscreen}"

if [ "${1:-}" = --one ]; then
    # One scenario, started by the part below
    name=$2
    slot=$OFFSCREEN_SLOT
    run=$(mktemp -d "$XDG_RUNTIME_DIR/eolie-offscreen.XXXXXX") || exit 1
    # The throwaway profile goes here and is removed too. Left in /tmp, 2,000
    # of them filled a memory-backed /tmp (2026-12-30).
    work=$(mktemp -d "${TMPDIR:-/tmp}/eolie-offscreen.XXXXXX") || exit 1
    export TMPDIR=$work
    trap 'kill $display 2> /dev/null; rm -rf "$run" "$work"' EXIT
    # No session bus: this must not reach the person's own desktop. No system
    # bus: WebKit asks there for threads that go before everything else.
    export XDG_RUNTIME_DIR=$run
    export DBUS_SESSION_BUS_ADDRESS=unix:path=/nonexistent
    export DBUS_SYSTEM_BUS_ADDRESS=unix:path=/nonexistent
    unset DISPLAY WAYLAND_DISPLAY
    gtk4-broadwayd --address 127.0.0.1 --port $((18400 + slot)) \
        ":$((140 + slot))" > /dev/null 2>&1 &
    display=$!
    sleep 1
    log=$OFFSCREEN_OUT/$name.log
    GDK_BACKEND=broadway BROADWAY_DISPLAY=":$((140 + slot))" \
        GSK_RENDERER=cairo LIBGL_ALWAYS_SOFTWARE=1 \
        WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS=1 EXERCISE_TIMEOUT=110 \
        timeout -k 5 120 python3 tools/exercise.py "=$name" > "$log" 2>&1
    grep -aE "^\[exercise\] $name +(PASS|WARN|SKIP|FAIL|ERROR)" "$log" |
        tail -1 | cut -c1-200 | grep . || echo "[exercise] $name NO RESULT, see $log"
    exit 0
fi

command -v gtk4-broadwayd > /dev/null || {
    echo "gtk4-broadwayd is missing: sudo apt install libgtk-4-bin"; exit 2; }
if [ -z "${OFFSCREEN_LIMITED:-}" ]; then
    export OFFSCREEN_LIMITED=1
    exec 9> "$XDG_RUNTIME_DIR/eolie-offscreen.lock"
    flock -n 9 || { echo "Another run is going: waiting for it"; flock 9; }
    half=$(($(nproc) * 50))
    systemd-run --user --scope --quiet --collect -p CPUQuota=$half% \
        -p CPUWeight=idle -p MemoryMax=8G -p MemorySwapMax=0 \
        nice -n 19 "$0" "$@"
    exit $?
fi

mkdir -p "$OFFSCREEN_OUT"
if [ $# -gt 0 ]; then
    names=("$@")
else
    mapfile -t names < <(sed -n '/^SCENARIOS/,/^ *\]/p' tools/exercise.py |
        grep -oE '\bs_[a-z0-9_]+' | sed 's/^s_//' | awk '!seen[$0]++')
fi
printf '%s\n' "${names[@]}" |
    xargs -P $JOBS -I{} --process-slot-var=OFFSCREEN_SLOT "$0" --one {} |
    tee "$OFFSCREEN_OUT/summary.txt"
# Other programs come first here, so a time limit can run out. What failed
# runs once more, alone. One that passes then is named: it can be a real bug.
mapfile -t failed < <(grep -E ' (FAIL|ERROR) |NO RESULT' \
    "$OFFSCREEN_OUT/summary.txt" | awk '{print $2}')
bad=()
late=()
for name in "${failed[@]}"; do
    [ -f "$OFFSCREEN_OUT/$name.log" ] &&
        mv "$OFFSCREEN_OUT/$name.log" "$OFFSCREEN_OUT/$name.first.log"
    if OFFSCREEN_SLOT=0 "$0" --one "$name" | grep -qE ' (PASS|WARN|SKIP) '; then
        late+=("$name")
    else
        bad+=("$name")
    fi
done
echo "== ${#names[@]} scenarios, ${#bad[@]} failed twice: ${bad[*]:-none}"
echo "== passed only the second time: ${late[*]:-none}"
[ ${#bad[@]} = 0 ]
