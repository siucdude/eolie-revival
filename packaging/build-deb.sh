#!/bin/sh
# Build dist/eolie_<version>_all.deb for Ubuntu 24.04+ / Debian 13+ and
# derivatives (Zorin OS, Linux Mint, Pop!_OS). Needs meson and dpkg-deb.
# Install it with: sudo apt install ./dist/eolie_<version>_all.deb
set -eu
cd "$(dirname "$0")/.."
version=$(sed -n "s/^  version: '\(.*\)',$/\1/p" meson.build)
maintainer=${DEB_MAINTAINER:-"ExColo <hello@eolie.io>"}
build=dist/deb-build
root=dist/deb-root
rm -rf "$build" "$root"
mkdir -p dist
meson setup "$build" --prefix=/usr --buildtype=plain \
    -Dapp-id=org.gnome.Eolie >/dev/null
# DESTDIR: meson skips the icon cache / schema post-install steps, dpkg
# triggers (glib, hicolor icons, desktop database) run them on install
DESTDIR="$PWD/$root" meson install -C "$build" >/dev/null
find "$root" -name __pycache__ -type d -prune -exec rm -rf {} +

pydir=$(cd "$root" && find usr/lib -maxdepth 3 -type d -name eolie | head -n 1)
[ -n "$pydir" ] || { echo "eolie Python package not found in $root" >&2; exit 1; }

doc="$root/usr/share/doc/eolie"
mkdir -p "$doc"
{ cat <<COPYRIGHT
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: Eolie
Source: https://github.com/siucdude/eolie-revival

Files: *
Copyright: 2016-2021 Cédric Bellegarde
           2025-2026 Eolie revival contributors, ExColo
License: GPL-3.0-or-later
 On Debian systems, the full text of the GNU General Public License
 version 3 can be found in /usr/share/common-licenses/GPL-3.

Files: usr/share/eolie-app/hunspell/*
Copyright: Kevin Atkinson and others, see below
License: SCOWL
COPYRIGHT
    # An empty line is " ." in this format
    sed 's/^[[:space:]]*$/./; s/^/ /' data/hunspell/COPYING
    printf '\n'
    cat <<'JSQR'
Files: usr/share/eolie-app/jsqr/*
Copyright: {yyyy} {name of copyright owner}
License: Apache-2.0
JSQR
    sed 's/^[[:space:]]*$/./; s/^/ /' data/jsqr/LICENSE
} > "$doc/copyright"
printf 'eolie (%s) unstable; urgency=medium\n\n  * Release %s, see https://github.com/siucdude/eolie-revival/releases\n\n -- %s  %s\n' \
    "$version" "$version" "$maintainer" "$(date -R)" | gzip -9n > "$doc/changelog.gz"

mkdir -p "$root/DEBIAN"
cat > "$root/DEBIAN/control" <<CONTROL
Package: eolie
Version: $version
Architecture: all
Maintainer: $maintainer
Installed-Size: $(du -sk "$root/usr" | cut -f1)
Depends: python3 (>= 3.10), python3-gi (>= 3.42), python3-gi-cairo, python3-cairo,
 python3-bs4, gir1.2-gtk-4.0 (>= 4.14), gir1.2-adw-1 (>= 1.5), gir1.2-webkit-6.0,
 gir1.2-soup-3.0, gir1.2-secret-1, gir1.2-graphene-1.0
Recommends: python3-sentry-sdk, gstreamer1.0-plugins-good, gstreamer1.0-libav
Section: web
Priority: optional
Homepage: https://eolie.io
Description: Web browser for GNOME (GTK 4, libadwaita, WebKitGTK)
 Eolie is a web browser built on WebKitGTK. This revival, maintained by
 ExColo, ports it to GTK 4, libadwaita and WebKitGTK 6.0.
CONTROL
# Byte-compile on install, clean up on removal (no dh_python3 here)
cat > "$root/DEBIAN/postinst" <<POSTINST
#!/bin/sh
set -e
if [ "\$1" = configure ]; then
    python3 -m compileall -q /$pydir >/dev/null || true
fi
POSTINST
cat > "$root/DEBIAN/prerm" <<PRERM
#!/bin/sh
set -e
find /$pydir -name __pycache__ -type d -prune -exec rm -rf {} + 2>/dev/null || true
PRERM
chmod 0755 "$root/DEBIAN/postinst" "$root/DEBIAN/prerm"

dpkg-deb --root-owner-group -Zxz --build "$root" "dist/eolie_${version}_all.deb" >/dev/null
echo "Built dist/eolie_${version}_all.deb"
