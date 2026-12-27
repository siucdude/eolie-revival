#!/bin/sh
# Run a command inside a headless desktop on a GitHub machine (not in a
# container: Flatpak and snapd need the real system). Installs what it needs.
#   packaging/ci-desktop.sh COMMAND...
set -eu
[ -n "${CI:-}" ] || { echo "For CI only" >&2; exit 2; }
if ! command -v mutter >/dev/null; then
    sudo apt-get update -q
    sudo apt-get install -y -q --no-install-recommends mutter dbus-user-session \
        libgl1-mesa-dri gnome-keyring xdg-desktop-portal xdg-desktop-portal-gtk
fi
# The user's own systemd and bus: snapd refuses to start an app without them
sudo loginctl enable-linger "$(id -un)"
XDG_RUNTIME_DIR=/run/user/$(id -u)
DBUS_SESSION_BUS_ADDRESS=unix:path=$XDG_RUNTIME_DIR/bus
export XDG_RUNTIME_DIR DBUS_SESSION_BUS_ADDRESS
export XDG_CURRENT_DESKTOP=GNOME XDG_SESSION_TYPE=wayland LANG=C.UTF-8
export LIBGL_ALWAYS_SOFTWARE=1 GSK_RENDERER=cairo
for _ in 1 2 3 4 5 6 7 8 9 10; do
    [ -S "$XDG_RUNTIME_DIR/bus" ] && break
    sleep 1
done
systemctl --user start dbus.socket
# An open keyring, for the portal that locks a package's passwords
printf '\n' | gnome-keyring-daemon --unlock --components=secrets >/dev/null 2>&1 || true
code=$(mktemp)
echo 1 >"$code"
# shellcheck disable=SC2016
CODE=$code mutter --headless --wayland --no-x11 --virtual-monitor 1280x800 -- \
    sh -c 'dbus-update-activation-environment --systemd \
        WAYLAND_DISPLAY XDG_CURRENT_DESKTOP XDG_SESSION_TYPE
    "$@" && echo 0 >"$CODE"' sh "$@" || true
exit "$(cat "$code")"
