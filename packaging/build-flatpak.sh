#!/bin/sh
# Build dist/eolie-<version>.flatpak, a single-file bundle.
# Needs: flatpak, and (once) the builder and SDK from Flathub:
#   flatpak install --user flathub org.flatpak.Builder org.gnome.Sdk//51
# Install the bundle with: flatpak install --user dist/eolie-<version>.flatpak
set -eu
cd "$(dirname "$0")/.."
version=$(sed -n "s/^  version: '\(.*\)',$/\1/p" meson.build)
work=.flatpak-builder
mkdir -p dist "$work"
flatpak run --command=flatpak-builder org.flatpak.Builder \
    --user --force-clean --disable-rofiles-fuse \
    --install-deps-from=flathub \
    --state-dir="$work/state" --repo="$work/repo" \
    "$work/build" packaging/flatpak/org.gnome.Eolie.json
flatpak build-bundle \
    --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo \
    "$work/repo" "dist/eolie-$version.flatpak" org.gnome.Eolie
echo "Built dist/eolie-$version.flatpak"
