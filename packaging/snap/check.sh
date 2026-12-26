#!/bin/sh
# Check the installed Eolie snap, from inside its sandbox: settings and
# passwords survive a restart, and the video decoders are there. All three
# were broken in the 0.13.0 snap, which started without any error.
# It uses entries of its own and removes them.
#   packaging/snap/check.sh
set -eu
cd "$(dirname "$0")"
common=$HOME/snap/eolie/common
mkdir -p "$common"
cp check.py "$common/eolie-check.py"
trap 'rm -f "$common/eolie-check.py"' EXIT
snap list eolie | tail -n 1
# The desktop's own profile may not exist in the snap (Pop!_OS COSMIC)
echo "python3 $common/eolie-check.py write && python3 $common/eolie-check.py read" |
    DCONF_PROFILE=/usr/share/dconf/profile/not-there snap run --shell eolie.eolie
