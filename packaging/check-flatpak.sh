#!/bin/sh
# Install a Flatpak bundle in a throwaway place and run it for 20 seconds.
# Your installed Eolie and its profile (~/.var/app/io.eolie.Eolie) are not
# touched. Opens a window on your desktop.
#   packaging/check-flatpak.sh dist/eolie-X.Y.Z.flatpak
set -eu
bundle=$(realpath "$1")
runtimes="$HOME/.local/share/flatpak/runtime"
work=$(mktemp -d)
clean() { rm -f "$work/flatpak/runtime"; chmod -R u+w "$work"; rm -rf "$work"; }
trap clean EXIT
mkdir -p "$work/home" "$work/flatpak"
export FLATPAK_USER_DIR="$work/flatpak"
flatpak install --user --noninteractive --no-deps --no-related "$bundle"
[ -e "$work/flatpak/runtime" ] || ln -s "$runtimes" "$work/flatpak/runtime"
code=0
HOME="$work/home" XDG_DATA_HOME="$work/home/.local/share" \
    XDG_CONFIG_HOME="$work/home/.config" XDG_CACHE_HOME="$work/home/.cache" \
    timeout 20 flatpak run --user io.eolie.Eolie >"$work/log" 2>&1 || code=$?
if [ "$code" != 124 ] || \
        grep -E 'Traceback|AttributeError|Gtk-CRITICAL|core dumped' "$work/log"
then
    cat "$work/log"
    echo "FAILED (exit code $code, 124 is good)" >&2
    exit 1
fi
echo "The Flatpak starts and keeps running"
from=$(flatpak remotes --user --columns=url | grep '^http' | grep -v flathub || true)
echo "Updates: ${from:-none (a release needs publish-repos.sh add first)}"
