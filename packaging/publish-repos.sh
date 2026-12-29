#!/bin/bash
# The signed apt and Flatpak repositories on https://packages.eolie.io.
#
#   packaging/publish-repos.sh add      put this release in the local copy, sign,
#                                       and make the .flatpak file for GitHub
#   packaging/publish-repos.sh upload   send the local copy to the web server
#
# Run "add" after packaging/build-deb.sh and packaging/build-flatpak.sh. The
# signing key is only on the maintainer's computer: the web server and GitHub
# never have it, so neither can make an update that users would accept. For the
# same reason the local copy is the original, and nothing is ever read back from
# the server and signed.
#
# Settings, from the environment or ~/.config/eolie/repos.conf (not in git):
#   EOLIE_REPOS_KEY     fingerprint of the signing key
#   EOLIE_REPOS_TARGET  rsync target, USER@HOST:DIRECTORY
#   EOLIE_REPOS_SSH     ssh command for rsync (default: ssh)
#   EOLIE_REPOS_DIR     local copy (default: ~/.local/share/eolie-repos)
#   EOLIE_REPOS_URL     public address (default: https://packages.eolie.io)
#   EOLIE_FLATPAK_REPO  what build-flatpak.sh made (default: .flatpak-builder/repo)
#   EOLIE_REPOS_MORE    RPM, Arch, ARM and the home page too, see
#                       repos-more.sh. On since 0.14.0. Empty: apt and Flatpak
#                       for x86_64 only.
#   EOLIE_BUNDLE        the .flatpak file (default: dist/eolie-VERSION.flatpak)
set -euo pipefail
cd "$(dirname "$0")/.."
fail() { echo "publish-repos.sh: $*" >&2; exit 1; }

conf=${XDG_CONFIG_HOME:-$HOME/.config}/eolie/repos.conf
# shellcheck source=/dev/null
[ -z "${EOLIE_REPOS_KEY:-}" ] && [ -f "$conf" ] && . "$conf"
url=${EOLIE_REPOS_URL:-https://packages.eolie.io}
dir=${EOLIE_REPOS_DIR:-$HOME/.local/share/eolie-repos}
built=${EOLIE_FLATPAK_REPO:-.flatpak-builder/repo}
app=io.eolie.Eolie
apt=$dir/apt
flatpak=$dir/flatpak
dist=$apt/dists/stable
more=${EOLIE_REPOS_MORE-1}

# shellcheck source=packaging/repos-more.sh
[ -z "$more" ] || . packaging/repos-more.sh

export_key() { gpg --batch --armor --export "$EOLIE_REPOS_KEY"; }

add_deb() {
    local deb=$1 name packages arch hash
    name=$(basename "$deb")
    mkdir -p "$apt/pool"
    # The server tells browsers and proxies to keep a pool file for a year
    if [ -e "$apt/pool/$name" ] && ! cmp -s "$deb" "$apt/pool/$name"; then
        fail "$name is already published with other contents. Use a new version."
    fi
    cp "$deb" "$apt/pool/$name"
    packages=$(mktemp)
    (cd "$apt" && apt-ftparchive packages pool) >"$packages"
    # One package for every processor. i386 is there because apt complains on
    # systems that also have it switched on (Steam, Wine).
    for arch in amd64 arm64 i386; do
        mkdir -p "$dist/main/binary-$arch/by-hash/SHA256"
        cp "$packages" "$dist/main/binary-$arch/Packages"
        gzip -9nk -f "$dist/main/binary-$arch/Packages"
        # By name, a download during an upload can mix old and new
        for file in Packages Packages.gz; do
            hash=$(sha256sum "$dist/main/binary-$arch/$file" | cut -d' ' -f1)
            cp "$dist/main/binary-$arch/$file" \
                "$dist/main/binary-$arch/by-hash/SHA256/$hash"
        done
    done
    rm -f "$packages" "$dist/Release" "$dist/InRelease" "$dist/Release.gpg"
    # by-hash is left out: the list names the files as they are called
    local release
    release=$(mktemp)
    (cd "$dist" && {
        cat <<RELEASE
Origin: Eolie
Label: Eolie
Suite: stable
Codename: stable
Date: $(LC_ALL=C date -u '+%a, %d %b %Y %H:%M:%S UTC')
Architectures: amd64 arm64 i386
Components: main
Description: Eolie web browser
Acquire-By-Hash: yes
SHA256:
RELEASE
        find main -type f -not -path '*/by-hash/*' | sort | while read -r file; do
            echo " $(sha256sum "$file" | cut -d' ' -f1) $(stat -c %s "$file") $file"
        done
    }) >"$release"
    mv "$release" "$dist/Release"
    gpg --batch --yes --local-user "$EOLIE_REPOS_KEY!" --digest-algo SHA256 \
        --clearsign --output "$dist/InRelease" "$dist/Release"
    gpg --batch --yes --local-user "$EOLIE_REPOS_KEY!" --digest-algo SHA256 \
        --armor --detach-sign --output "$dist/Release.gpg" "$dist/Release"
}

add_flatpak() {
    local refs home=${GNUPGHOME:-$HOME/.gnupg}
    [ -d "$flatpak/objects" ] || ostree init --repo="$flatpak" --mode=archive-z2
    # The app and its translations. A single-file bundle has no translations.
    mapfile -t refs < <(ostree --repo="$built" refs | grep -E "/$app(\.[A-Za-z]+)?/x86_64/" | grep -v Debug)
    [ ${#refs[@]} -ge 2 ] || fail "expected the app and its translations in $built"
    flatpak build-commit-from --src-repo="$built" --no-update-summary \
        --gpg-sign="$EOLIE_REPOS_KEY" --gpg-homedir="$home" "$flatpak" "${refs[@]}"
    flatpak build-update-repo --title=Eolie --generate-static-deltas \
        --homepage=https://eolie.io --comment="Eolie web browser" \
        --gpg-sign="$EOLIE_REPOS_KEY" --gpg-homedir="$home" "$flatpak"
}

# The single file from the signed release, with the address and the key inside:
# who installs it gets updates like everybody else. build-flatpak.sh can't do
# this: Flatpak refuses a file that carries a key and an unsigned release.
make_bundle() {
    local bundle=$1 key
    key=$(mktemp)
    gpg --batch --export "$EOLIE_REPOS_KEY" >"$key"
    flatpak build-bundle --repo-url="$url/flatpak" --gpg-keys="$key" \
        --runtime-repo=https://dl.flathub.org/repo/flathub.flatpakrepo \
        "$flatpak" "$bundle.new" "$app" master
    mv "$bundle.new" "$bundle"
    rm -f "$key"
}

add_descriptions() {
    local key
    key=$(gpg --batch --export "$EOLIE_REPOS_KEY" | base64 --wrap=0)
    export_key >"$dir/eolie-packages.asc"
    {
        printf 'Types: deb\nURIs: %s/apt\nSuites: stable\nComponents: main\nSigned-By:\n' "$url"
        sed 's/^$/./; s/^/ /' "$dir/eolie-packages.asc"
    } >"$dir/eolie.sources"
    cat >"$dir/eolie.flatpakref" <<REF
[Flatpak Ref]
Title=Eolie
Name=$app
Branch=master
IsRuntime=false
Url=$url/flatpak
SuggestRemoteName=eolie
Homepage=https://eolie.io
RuntimeRepo=https://dl.flathub.org/repo/flathub.flatpakrepo
GPGKey=$key
REF
}

add() {
    local version deb bundle found
    version=$(sed -n "s/^  version: '\(.*\)',$/\1/p" meson.build)
    deb=${EOLIE_DEB:-dist/eolie_${version}_all.deb}
    bundle=${EOLIE_BUNDLE:-dist/eolie-${version}.flatpak}
    [ -f "$deb" ] || fail "no $deb: run packaging/build-deb.sh"
    [ -d "$built" ] || fail "no $built: run packaging/build-flatpak.sh"
    # Both have to be the release, not a build of some other day
    found=$(dpkg-deb -f "$deb" Version)
    [ "$found" = "$version" ] || [ -n "${EOLIE_DEB:-}" ] ||
        fail "$deb is $found, not $version"
    found=$(ostree --repo="$built" cat "app/$app/x86_64/master" \
        "/files/share/metainfo/$app.metainfo.xml" |
        sed -n 's/.*<release version="\([^"]*\)".*/\1/p' | head -n 1)
    [ "$found" = "$version" ] || fail "the Flatpak in $built is $found, not $version"
    # The key that users already have
    if [ -f packaging/eolie-packages.asc ] && [ -z "${EOLIE_REPOS_TEST:-}" ]; then
        gpg --batch --show-keys --with-colons packaging/eolie-packages.asc |
            grep -q "^fpr:.*:$EOLIE_REPOS_KEY:" ||
            fail "this is not the key in packaging/eolie-packages.asc"
    fi
    mkdir -p "$dir"
    [ -z "$more" ] || add_more_first "$version" "$deb"
    add_deb "$deb"
    add_flatpak
    add_descriptions
    [ -z "$more" ] || add_more
    make_bundle "$bundle"
    echo "$bundle now gets updates from $url"
    echo "Eolie $version is in $dir, signed. Next: $0 upload"
}

upload() {
    [ -n "${EOLIE_REPOS_TARGET:-}" ] || fail "EOLIE_REPOS_TARGET is not set"
    [ -f "$dist/InRelease" ] && [ -f "$flatpak/summary.sig" ] ||
        fail "nothing in $dir: run $0 add"
    gpg --batch --verify "$dist/InRelease" 2>/dev/null || fail "bad signature"
    send() {
        rsync -rt --omit-dir-times --chmod=D755,F644 \
            -e "${EOLIE_REPOS_SSH:-ssh}" "$@"
    }
    mkdir -p "$flatpak/deltas" "$flatpak/delta-indexes" "$flatpak/summaries"
    # What the lists point to goes first and the lists last, so somebody who
    # updates right now gets the old release or the new one, never half of it.
    # Nothing is deleted: old files are small, and may be in use.
    (cd "$dir"
        send --relative --ignore-existing apt/pool flatpak/objects \
            flatpak/deltas "$EOLIE_REPOS_TARGET"
        send --relative flatpak/config flatpak/refs flatpak/summaries \
            flatpak/delta-indexes apt/dists/stable/main "$EOLIE_REPOS_TARGET"
        [ -z "$more" ] || upload_more
        send --relative apt/dists/stable/Release apt/dists/stable/Release.gpg \
            apt/dists/stable/InRelease "$EOLIE_REPOS_TARGET"
        send --relative flatpak/summary* "$EOLIE_REPOS_TARGET"
        send eolie-packages.asc eolie.sources eolie.flatpakref "$EOLIE_REPOS_TARGET")
    for file in apt/dists/stable/InRelease flatpak/summary eolie.sources \
            eolie.flatpakref ${more:+eolie-fedora.repo eolie-el10.repo \
            index.html arch/eolie.db}; do
        curl -fsS "$url/$file" | cmp -s - "$dir/$file" ||
            fail "$url/$file is not what was uploaded"
    done
    echo "Published on $url"
}

[ -n "${EOLIE_REPOS_KEY:-}" ] || fail "EOLIE_REPOS_KEY is not set (see the top of $0)"
case "${1:-}" in
add) add ;;
upload) upload ;;
*) sed -n '2,7s/^# \{0,1\}//p' "$0" >&2; exit 2 ;;
esac
