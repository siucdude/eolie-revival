#!/bin/sh
# Build the RPM, Arch or .deb package from this checkout, install it, and start
# the installed browser once. Run it as root in a throwaway container:
#
#   packaging/build-package.sh          Fedora, EL 10, Arch or Ubuntu, by the system
#
# .github/workflows/packages.yml runs it for each distribution. The package
# is left in dist/.
set -eu
cd "$(dirname "$0")/.."
top=$PWD
version=$(sed -n "s/^  version: '\(.*\)',$/\1/p" meson.build)
name=eolie-revival-$version
# shellcheck source=/dev/null
. /etc/os-release
family=" $ID ${ID_LIKE:-} "
mkdir -p dist

for recipe in "packaging/rpm/eolie.spec:Version: *" "packaging/arch/PKGBUILD:pkgver="; do
    file=${recipe%%:*}
    found=$(sed -n "s/^${recipe#*:}//p" "$file")
    [ "$found" = "$version" ] || {
        echo "$file is at $found, meson.build at $version" >&2; exit 1; }
done

source_tarball() {
    git -c safe.directory="$top" archive --prefix="$name/" \
        -o "$1/$name.tar.gz" HEAD
}

build_rpm() {
    case "$family" in
    *" rhel "*)
        dnf install -y -q dnf-plugins-core epel-release
        dnf config-manager --set-enabled crb ;;
    esac
    dnf install -y -q git-core rpm-build
    rpmdir=$(mktemp -d)
    mkdir "$rpmdir/SOURCES"
    source_tarball "$rpmdir/SOURCES"
    dnf builddep -y -q packaging/rpm/eolie.spec
    rpmbuild -bb --define "_topdir $rpmdir" packaging/rpm/eolie.spec
    cp "$rpmdir"/RPMS/noarch/*.rpm dist/
    dnf install -y -q "$rpmdir"/RPMS/noarch/*.rpm
    dnf install -y -q mutter dbus-daemon mesa-dri-drivers
}

build_arch() {
    pacman -Syu --noconfirm --needed base-devel git
    useradd --create-home builder
    echo 'builder ALL=(ALL) NOPASSWD: ALL' > /etc/sudoers.d/builder
    cp packaging/arch/PKGBUILD /home/builder/
    source_tarball /home/builder
    chown -R builder /home/builder
    # The checksum is the released tarball's; this one is from the checkout
    (cd /home/builder && runuser -u builder -- \
        makepkg --syncdeps --noconfirm --skipchecksums)
    cp /home/builder/eolie-*.pkg.tar.zst dist/
    pacman -U --noconfirm /home/builder/eolie-*.pkg.tar.zst
    pacman -S --noconfirm --needed mutter mesa
}

build_deb() {
    export DEBIAN_FRONTEND=noninteractive
    apt-get update -q
    apt-get install -y -q --no-install-recommends meson ninja-build \
        python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-webkit-6.0 \
        gir1.2-soup-3.0 gir1.2-secret-1 gir1.2-graphene-1.0 \
        libglib2.0-bin desktop-file-utils appstream
    packaging/build-deb.sh
    apt-get install -y -q ./dist/eolie_*_all.deb
    apt-get install -y -q --no-install-recommends mutter dbus libgl1-mesa-dri
}

# The installed browser, 20 seconds, as a normal user on a headless mutter
start_installed() {
    useradd --create-home tester
    log=$(mktemp)
    chmod 666 "$log"
    # Docker blocks the namespaces WebKit's sandbox needs. Only the start
    # page is opened.
    # shellcheck disable=SC2016
    (cd /home/tester && runuser -u tester -- env HOME=/home/tester \
        XDG_RUNTIME_DIR=/home/tester/run LANG=C.UTF-8 \
        WEBKIT_DISABLE_SANDBOX_THIS_IS_DANGEROUS=1 \
        LIBGL_ALWAYS_SOFTWARE=1 GSK_RENDERER=cairo LOG="$log" sh -c '
        mkdir -m 700 "$XDG_RUNTIME_DIR"
        dbus-run-session -- mutter --headless --wayland --no-x11 \
            --virtual-monitor 1280x800 -- sh -c \
            "timeout 20 eolie >\"$LOG\" 2>&1; echo \"eolie exit \$?\" >>\"$LOG\""
        ') || true
    cat "$log"
    # 124: still running when timeout stopped it
    grep -q '^eolie exit 124$' "$log" || {
        echo "Eolie did not keep running" >&2; exit 1; }
    if grep -E 'Traceback|AttributeError|Gtk-CRITICAL|core dumped' "$log"; then
        echo "Eolie started with errors" >&2; exit 1
    fi
}

case "$family" in
*" fedora "*|*" rhel "*) build_rpm ;;
*" arch "*) build_arch ;;
*" debian "*|*" ubuntu "*) build_deb ;;
*) echo "No recipe for $ID" >&2; exit 2 ;;
esac
start_installed
echo "== built and started:"
ls dist
