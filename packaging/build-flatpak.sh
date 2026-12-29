#!/bin/sh
# Build dist/eolie-<version>.flatpak, a single-file bundle.
# Needs: flatpak, and (once) the builder and SDK from Flathub:
#   flatpak install --user flathub org.flatpak.Builder org.gnome.Sdk//51
# Install the bundle with: flatpak install --user dist/eolie-<version>.flatpak
set -eu
cd "$(dirname "$0")/.."
version=$(sed -n "s/^  version: '\(.*\)',$/\1/p" meson.build)
work=.flatpak-builder
# The usual one keeps its short name
arch=$(flatpak --default-arch)
bundle=dist/eolie-$version.flatpak
[ "$arch" = x86_64 ] || bundle=dist/eolie-$version-$arch.flatpak
mkdir -p dist "$work"
# The builder app keeps its own XDG_DATA_HOME: point it at the user's real
# installation, where the SDK is. No document portal needed for a build.
flatpak run --no-documents-portal \
    --env=FLATPAK_USER_DIR="$HOME/.local/share/flatpak" \
    --command=flatpak-builder org.flatpak.Builder \
    --user --force-clean --disable-rofiles-fuse \
    --state-dir="$work/state" --repo="$work/repo" \
    "$work/build" packaging/flatpak/io.eolie.Eolie.json
flatpak build-bundle \
    --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo \
    "$work/repo" "$bundle" io.eolie.Eolie
echo "Built $bundle"
