#!/bin/bash
# Test the RPM, Arch and ARM part of publish-repos.sh (EOLIE_REPOS_MORE=1) with
# a throwaway key and a local web server: install, update, and refuse what was
# changed, with the real dnf and pacman in containers. Your own key is not used.
# Needs docker and what repos-more.sh and publish-repos.sh need.
# build-deb.sh and build-flatpak.sh first, and the packages in dist/.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
server=
systems=(fedora:45 almalinux:10 archlinux:base)
box() { echo "eolie-more-${1%%:*}"; }
clean() {
    [ -z "$server" ] || kill "$server" 2>/dev/null || true
    for image in "${systems[@]}"; do
        docker rm -f "$(box "$image")" >/dev/null 2>&1 || true
    done
    gpgconf --kill all 2>/dev/null || true
    chmod -R u+w "$work"
    rm -rf "$work"
}
trap clean EXIT
ok() { echo "ok      $*"; }
bad() { echo "FAILED  $*" >&2; exit 1; }
in_box() {
    local image=$1
    shift
    docker exec "$(box "$image")" sh -ec "$*" >"$work/log-${image%%:*}" 2>&1
}
# The same in every system at once. in_all NAME COMMAND_FOR_DNF COMMAND_FOR_PACMAN
in_all() {
    local image pids=() failed=
    for image in "${systems[@]}"; do
        case "$image" in
        arch*) in_box "$image" "$3" & ;;
        *) in_box "$image" "$2" & ;;
        esac
        pids+=($!)
    done
    for image in "${systems[@]}"; do
        wait "${pids[0]}" && ok "$image: $1" ||
            { tail -n 25 "$work/log-${image%%:*}" >&2; failed=1; }
        pids=("${pids[@]:1}")
    done
    [ -z "$failed" ] || bad "$1"
}

version=$(sed -n "s/^  version: '\(.*\)',$/\1/p" meson.build)
export GNUPGHOME=$work/gnupg
mkdir -m 700 "$GNUPGHOME"
new_key() {
    gpg --batch --quiet --passphrase '' --quick-generate-key "$1" ed25519 sign never
    gpg --list-keys --with-colons "$1" | sed -n 's/^fpr:*\([^:]*\):$/\1/p'
}
EOLIE_REPOS_KEY=$(new_key "Eolie test <test@eolie.invalid>")
other=$(new_key "Somebody else <else@eolie.invalid>")
port=$(python3 -c 'import socket; s = socket.socket(); s.bind(("", 0)); print(s.getsockname()[1])')
export EOLIE_REPOS_KEY EOLIE_REPOS_TEST=1 EOLIE_REPOS_MORE=1
export EOLIE_REPOS_DIR=$work/local EOLIE_REPOS_URL=http://127.0.0.1:$port
export EOLIE_REPOS_TARGET=$work/www/ EOLIE_REPOS_SSH=ssh
www=$work/www
mkdir "$www"
python3 -m http.server "$port" --directory "$www" >/dev/null 2>&1 &
server=$!
publish() {
    packaging/publish-repos.sh add >"$work/log" 2>&1 &&
        packaging/publish-repos.sh upload >>"$work/log" 2>&1 ||
        { cat "$work/log" >&2; bad "publish $1"; }
    ok "publish $1"
}

# --- an older release: empty packages with a lower number ---
mkdir "$work/old" "$work/stub"
cat >"$work/stub.spec" <<SPEC
Name: eolie
Version: $version
Release: 0%{?dist}
Summary: Empty
License: GPL-3.0-or-later
BuildArch: noarch
%description
Empty
%files
SPEC
for system in fc45 el10; do
    rpmbuild -bb --define "_topdir $work/rpmbuild" --define "dist .$system" \
        "$work/stub.spec" >"$work/log" 2>&1 || { cat "$work/log" >&2; bad "stub"; }
done
cp "$work"/rpmbuild/RPMS/noarch/*.rpm "$work/old/"
cat >"$work/stub/.PKGINFO" <<INFO
pkgname = eolie
pkgbase = eolie
pkgver = $version-0
pkgdesc = Empty
url = https://eolie.io
builddate = 1
packager = test
size = 0
arch = any
INFO
bsdtar -C "$work/stub" --zstd -cf "$work/old/eolie-$version-0-any.pkg.tar.zst" .PKGINFO
cp dist/eolie-aarch64-repo.tar "$work/old/"
EOLIE_PACKAGES_DIR=$work/old EOLIE_REPOS_ANY_FILES=1 publish "the older release"

for image in "${systems[@]}"; do
    docker run -d --rm --network host --name "$(box "$image")" "$image" sleep 1500 >/dev/null
done
url=$EOLIE_REPOS_URL
# As on the home page
dnf_add="curl -fsSo /etc/yum.repos.d/eolie.repo $url/\$(. /etc/os-release; [ \$ID = fedora ] && echo eolie-fedora || echo eolie-el10).repo"
pacman_add="pacman-key --init; pacman-key --populate archlinux
    curl -fsS $url/eolie-packages.asc | pacman-key --add -
    pacman-key --lsign-key $EOLIE_REPOS_KEY
    sed -i '/^\[options]/b;/^\[/{s|^|[eolie]\nSigLevel = Required\nServer = $url/arch\n\n|;:a;n;ba;}' /etc/pacman.conf
    pacman-conf --repo-list | head -n 1 | grep -x eolie"
in_all "installs eolie" \
    "$dnf_add; dnf install -y eolie; rpm -q eolie | grep -F $version-0" \
    "$pacman_add; pacman -Syu --noconfirm eolie; pacman -Q eolie | grep -F $version-0"

# --- the release ---
publish "the release"
in_all "updates it to $version" \
    "case \$(. /etc/os-release; echo \$ID) in fedora) ;; *) dnf install -y epel-release; /usr/bin/crb enable ;; esac
    dnf upgrade -y --refresh eolie; rpm -q eolie | grep -F $version-1; test -x /usr/bin/eolie" \
    "pacman -Syu --noconfirm; pacman -Q eolie | grep -F $version-1; test -x /usr/bin/eolie"

export FLATPAK_USER_DIR=$work/apps
mkdir "$FLATPAK_USER_DIR"
flatpak install --user --noninteractive --no-deps --no-related --arch=aarch64 \
    --from "$url/eolie.flatpakref" >"$work/log" 2>&1 ||
    { cat "$work/log" >&2; bad "Flatpak: install the ARM build"; }
flatpak info --user --show-ref "io.eolie.Eolie//master" | grep -q /aarch64/ ||
    bad "Flatpak: not the ARM build"
ok "Flatpak: installs the ARM build"

# --- a server that somebody broke into ---
cp -r "$www" "$work/good"
restore() { rm -rf "$www"; cp -r "$work/good" "$www"; }
refuse() {
    in_all "refuses $1" \
        "dnf clean all; rm -rf /tmp/got; mkdir /tmp/got
        if dnf reinstall -y eolie; then echo 'dnf took it'; exit 1; fi" \
        "rm -rf /var/cache/pacman/pkg/eolie* /var/lib/pacman/sync/eolie*
        if pacman -Sy --noconfirm eolie; then echo 'pacman took it'; exit 1; fi"
}
# First that it does take a good one again, or a refusal would prove nothing
in_all "takes the good one again" \
    "dnf clean all; dnf reinstall -y eolie" \
    "rm -rf /var/cache/pacman/pkg/eolie*; pacman -Sy --noconfirm eolie"

for file in "$www"/rpm/*/eolie-"$version"-1.*.rpm "$www"/arch/eolie-"$version"-1-*.zst; do
    printf x | dd of="$file" bs=1 seek=20000 conv=notrunc status=none
done
refuse "a changed package"
restore

# Everything new and consistent, but with somebody else's signature
for folder in "$www"/rpm/*/; do
    rpmsign --define "_gpg_name $other" --resign "$folder"/*-1.*.rpm >/dev/null 2>&1
    createrepo_c --quiet "$folder"
    gpg --batch --yes --local-user "$other!" --armor --detach-sign \
        --output "$folder/repodata/repomd.xml.asc" "$folder/repodata/repomd.xml"
done
for file in "$www"/arch/eolie.db "$www"/arch/*-1-any.pkg.tar.zst; do
    gpg --batch --yes --local-user "$other!" --detach-sign --output "$file.sig" "$file"
done
refuse "another key"
restore

# --- what publish-repos.sh itself must refuse to sign ---
mkdir "$work/changed" "$work/files"
cp dist/*.rpm dist/eolie-aarch64-repo.tar "$work/changed/"
bsdtar -xf dist/eolie-"$version"-1-any.pkg.tar.zst -C "$work/files"
echo 'print("not ours")' >>"$(echo "$work"/files/usr/lib/python3*/site-packages/eolie/window.py)"
bsdtar -C "$work/files" --zstd -cf "$work/changed/eolie-$version-1-any.pkg.tar.zst" .PKGINFO usr
if EOLIE_PACKAGES_DIR=$work/changed packaging/publish-repos.sh add >"$work/log" 2>&1; then
    bad "signed a package that is not the same Eolie"
fi
grep -q 'window.py is not the one in the .deb' "$work/log" || { cat "$work/log" >&2; bad "refused for another reason"; }
ok "publish-repos.sh: does not sign a package with another file in it"
echo "All good"
