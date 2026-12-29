#!/bin/bash
# Test the apt and Flatpak repositories of publish-repos.sh with a throwaway
# key and a local web server: install, update, and refuse what was changed.
# Run build-deb.sh and build-flatpak.sh first. Your own key, Flatpak apps and
# apt settings are not touched.
#
#   packaging/test-repos.sh             apt without installing (any computer)
#   packaging/test-repos.sh IMAGE...    also install in these Docker images
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
server=
clean() {
    [ -z "$server" ] || kill "$server" 2>/dev/null || true
    gpgconf --kill all 2>/dev/null || true
    chmod -R u+w "$work"
    rm -rf "$work"
}
trap clean EXIT
ok() { echo "ok      $*"; }
bad() { echo "FAILED  $*" >&2; exit 1; }
# Quiet, unless it fails
quiet() { "$@" >"$work/log" 2>&1 || { cat "$work/log" >&2; bad "$*"; }; }

version=$(sed -n "s/^  version: '\(.*\)',$/\1/p" meson.build)
deb=$PWD/dist/eolie_${version}_all.deb
export GNUPGHOME=$work/gnupg
mkdir -m 700 "$GNUPGHOME"
gpg --batch --quiet --passphrase '' --quick-generate-key \
    "Eolie test <test@eolie.invalid>" ed25519 sign never
EOLIE_REPOS_KEY=$(gpg --list-keys --with-colons | sed -n 's/^fpr:*\([^:]*\):$/\1/p')
port=$(python3 -c 'import socket; s = socket.socket(); s.bind(("", 0)); print(s.getsockname()[1])')
# RPM, Arch and ARM: test-more-repos.sh
export EOLIE_REPOS_KEY EOLIE_REPOS_TEST=1 EOLIE_REPOS_MORE=
export EOLIE_REPOS_DIR=$work/local EOLIE_REPOS_URL=http://127.0.0.1:$port
export EOLIE_REPOS_TARGET=$work/www/ EOLIE_REPOS_SSH=ssh
export EOLIE_BUNDLE=$work/eolie.flatpak
mkdir "$work/www"
python3 -m http.server "$port" --directory "$work/www" >/dev/null 2>&1 &
server=$!
publish() {
    packaging/publish-repos.sh add >"$work/log" 2>&1 &&
        packaging/publish-repos.sh upload >>"$work/log" 2>&1 ||
        { cat "$work/log" >&2; bad "publish"; }
}

# An older release: this package under a lower number
dpkg-deb -R "$deb" "$work/old"
sed -i 's/^Version: .*/Version: 0.0.1/' "$work/old/DEBIAN/control"
quiet dpkg-deb --root-owner-group --build "$work/old" "$work/eolie_0.0.1_all.deb"
cp -r .flatpak-builder/build "$work/build"
echo old >"$work/build/files/share/eolie-old"
quiet ostree init --repo="$work/built" --mode=archive-z2
quiet ostree --repo="$work/built" pull-local .flatpak-builder/repo \
    runtime/io.eolie.Eolie.Locale/x86_64/master
quiet flatpak build-export --timestamp=2026-01-01T00:00:00Z "$work/built" \
    "$work/build" master
EOLIE_FLATPAK_REPO=$work/built EOLIE_DEB=$work/eolie_0.0.1_all.deb publish
ok "publish"

# --- apt, in a folder of its own ---
mkdir -p "$work"/apt/{lists/partial,cache/archives/partial,sources}
: >"$work/apt/status"
my_apt() {
    apt-get -qq -o Dir::Etc::sourcelist=/dev/null -o Dir::State="$work/apt" \
        -o Dir::Etc::sourceparts="$work/apt/sources" \
        -o Dir::State::status="$work/apt/status" -o Dir::Cache="$work/apt/cache" \
        -o APT::Update::Error-Mode=any "$@"
}
candidate() {
    apt-cache -o Dir::Etc::sourcelist=/dev/null -o Dir::State="$work/apt" \
        -o Dir::Etc::sourceparts="$work/apt/sources" \
        -o Dir::State::status="$work/apt/status" -o Dir::Cache="$work/apt/cache" \
        madison eolie | awk '{print $3}' | sort -u | paste -sd' '
}
curl -fsS "$EOLIE_REPOS_URL/eolie.sources" -o "$work/apt/sources/eolie.sources"
my_apt update
[ "$(candidate)" = 0.0.1 ] || bad "apt: found '$(candidate)', not 0.0.1"
ok "apt: reads the repository and accepts the key"

# --- Flatpak, in a folder of its own ---
export FLATPAK_USER_DIR=$work/apps
mkdir "$FLATPAK_USER_DIR"
flatpak install --user --noninteractive --no-deps --no-related \
    --from "$EOLIE_REPOS_URL/eolie.flatpakref" >"$work/log" 2>&1 ||
    { cat "$work/log" >&2; bad "Flatpak: install"; }
commit() { flatpak info --user --show-commit io.eolie.Eolie; }
first=$(commit)
flatpak remote-ls --user --all eolie --columns=ref | grep -q Eolie.Locale ||
    bad "Flatpak: no translations in the repository"
ok "Flatpak: installs from eolie.flatpakref, translations are there"

# --- the single file from GitHub, in another folder ---
bundle_flatpak() { FLATPAK_USER_DIR=$work/bundle-apps flatpak "$@"; }
bundle_commit() { bundle_flatpak info --user --show-commit io.eolie.Eolie; }
mkdir "$work/bundle-apps"
cp "$EOLIE_BUNDLE" "$work/old.flatpak"
quiet bundle_flatpak install --user --noninteractive --no-deps --no-related \
    "$work/old.flatpak"
[ "$(bundle_commit)" = "$first" ] || bad "Flatpak file: not the same release"
ok "Flatpak file: installs"

# --- the new release ---
for image in "$@"; do
    name=eolie-repo-$(echo "$image" | tr -c 'a-z0-9\n' -)
    docker run -d --rm --network host --name "$name" "$image" sleep 1200 >/dev/null
    docker exec -e DEBIAN_FRONTEND=noninteractive "$name" sh -ec "
        apt-get update -qq
        apt-get install -y -qq curl ca-certificates >/dev/null 2>&1
        curl -fsSo /etc/apt/sources.list.d/eolie.sources $EOLIE_REPOS_URL/eolie.sources
        apt-get update -qq
        apt-get install -y -qq eolie >/dev/null 2>&1
        dpkg-query -W -f '\${Version}' eolie" >"$work/log" 2>&1 ||
        { cat "$work/log"; bad "$image: install"; }
    [ "$(tail -n 1 "$work/log")" = 0.0.1 ] || { cat "$work/log"; bad "$image: version"; }
    ok "$image: apt install eolie"
done
publish
my_apt update
[ "$(candidate)" = "0.0.1 $version" ] || bad "apt: found '$(candidate)' after the update"
(cd "$work" && my_apt download "eolie=$version")
cmp "$work/eolie_${version}_all.deb" "$deb" || bad "apt: another file"
ok "apt: sees $version and downloads it"
quiet flatpak update --user --noninteractive --no-deps --no-related io.eolie.Eolie
[ "$(commit)" != "$first" ] || bad "Flatpak: no update"
ok "Flatpak: updates"
quiet bundle_flatpak update --user --noninteractive --no-deps io.eolie.Eolie
[ "$(bundle_commit)" = "$(commit)" ] || bad "Flatpak file: no update"
ok "Flatpak file: updates from the repository"
for image in "$@"; do
    name=eolie-repo-$(echo "$image" | tr -c 'a-z0-9\n' -)
    docker exec -e DEBIAN_FRONTEND=noninteractive "$name" sh -ec "
        apt-get update -qq; apt-get upgrade -y -qq >/dev/null 2>&1
        dpkg-query -W -f '\${Version}' eolie" >"$work/log" 2>&1 || true
    [ "$(tail -n 1 "$work/log")" = "$version" ] ||
        { cat "$work/log"; bad "$image: update"; }
    ok "$image: apt upgrade brings $version"
    docker rm -f "$name" >/dev/null
done

# --- a server that somebody broke into ---
www=$work/www
cp -r "$www" "$work/good"
restore() { rm -rf "$www"; cp -r "$work/good" "$www"; rm -rf "$work"/apt/lists/*; mkdir "$work/apt/lists/partial"; }

echo changed >>"$www/apt/pool/eolie_${version}_all.deb"
rm -rf "$work"/apt/cache/* "$work/eolie_${version}_all.deb"
mkdir -p "$work/apt/cache/archives/partial"
if (cd "$work" && my_apt download "eolie=$version") >/dev/null 2>&1; then
    bad "apt took a changed package"
fi
ok "apt: refuses a changed package"
restore
sed -i 's/^Origin: Eolie/Origin: Other/' "$www/apt/dists/stable/InRelease"
if my_apt update >/dev/null 2>&1; then bad "apt took a changed list"; fi
ok "apt: refuses a changed list"
restore
other=$work/other
mkdir -m 700 "$other"
GNUPGHOME=$other gpg --batch --quiet --passphrase '' --quick-generate-key \
    "Somebody else <else@eolie.invalid>" ed25519 sign never
GNUPGHOME=$other gpg --batch --yes --clearsign \
    --output "$www/apt/dists/stable/InRelease" "$www/apt/dists/stable/Release"
if my_apt update >/dev/null 2>&1; then bad "apt took another key"; fi
ok "apt: refuses a list signed with another key"
restore
# The same new Flatpak release twice: signed by somebody else, then by us. So it
# is the key that decides, and not something else about the release.
flatpak_release() {
    GNUPGHOME=$1 flatpak build-commit-from --src-repo=.flatpak-builder/repo \
        --force --subject="$3" --gpg-sign="$2" --gpg-homedir="$1" "$www/flatpak" \
        app/io.eolie.Eolie/x86_64/master >"$work/log" 2>&1 &&
        GNUPGHOME=$1 flatpak build-update-repo --gpg-sign="$2" \
            --gpg-homedir="$1" "$www/flatpak" >>"$work/log" 2>&1 ||
        { cat "$work/log" >&2; bad "Flatpak: could not make the release"; }
}
flatpak_update() {
    flatpak update --user --noninteractive --no-deps --no-related \
        io.eolie.Eolie >"$work/log" 2>&1 || true
    bundle_flatpak update --user --noninteractive --no-deps --no-related \
        io.eolie.Eolie >>"$work/log" 2>&1 || true
}
otherkey=$(GNUPGHOME=$other gpg --list-keys --with-colons | sed -n 's/^fpr:*\([^:]*\):$/\1/p')
second=$(commit)
flatpak_release "$other" "$otherkey" other
flatpak_update
[ "$(commit)" = "$second" ] || bad "Flatpak took a release signed with another key"
[ "$(bundle_commit)" = "$second" ] ||
    bad "Flatpak file: took a release signed with another key"
restore
flatpak_release "$GNUPGHOME" "$EOLIE_REPOS_KEY" ours
flatpak_update
[ "$(commit)" != "$second" ] ||
    { cat "$work/log" >&2; bad "Flatpak: refused our own key too, so this proves nothing"; }
[ "$(bundle_commit)" = "$(commit)" ] ||
    { cat "$work/log" >&2; bad "Flatpak file: refused our own key too"; }
ok "Flatpak: refuses a release signed with another key, takes ours (both ways)"
echo "All good"
