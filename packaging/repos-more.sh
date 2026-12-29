# shellcheck shell=bash
# The part of publish-repos.sh for RPM, Arch and ARM, and the home page. It is
# only used with EOLIE_REPOS_MORE=1, so that nothing of it is published before
# it is announced.
#
# GitHub builds these packages, so same-files.py and add_flatpak_arm() compare
# them with the .deb and the Flatpak that were built on this computer before
# they are signed.
#
# Needs: sudo apt install createrepo-c rpm pacman-package-manager makepkg \
#            libarchive-tools
#   dist/eolie-VERSION-1.fc45.noarch.rpm and the like   Packages workflow
#   dist/eolie-VERSION-1-any.pkg.tar.zst                Packages workflow
#   dist/eolie-aarch64-repo.tar                         Flatpak and snap workflow
packages=${EOLIE_PACKAGES_DIR:-dist}
rpm=$dir/rpm
arch=$dir/arch

check_tools() {
    local tool
    for tool in createrepo_c rpm rpmsign repo-add bsdtar; do
        command -v "$tool" >/dev/null || fail "no $tool: see packaging/repos-more.sh"
    done
}

sign_file() {
    rm -f "$1.$2"
    gpg --batch --yes --local-user "$EOLIE_REPOS_KEY!" --digest-algo SHA256 \
        ${3:+"$3"} --detach-sign --output "$1.$2" "$1"
}

# fc45 -> fedora-45, el10 -> el-10
rpm_folder() {
    local system=${1%.noarch.rpm}
    system=${system##*.}
    case "$system" in
    fc[0-9]*) echo "fedora-${system#fc}" ;;
    el[0-9]*) echo "el-${system#el}" ;;
    *) fail "for which system is $1?" ;;
    esac
}

rpm_header() { rpm -qp --nosignature --qf '%{SHA256HEADER}' "$1"; }

add_rpm() {
    local file name folder
    for file in "$@"; do
        name=$(basename "$file")
        folder=$rpm/$(rpm_folder "$name")
        mkdir -p "$folder"
        if [ -e "$folder/$name" ]; then
            # Without the signature, which is new every time
            [ "$(rpm_header "$file")" = "$(rpm_header "$folder/$name")" ] ||
                fail "$name is already published with other contents. Use a new version."
        else
            cp "$file" "$folder/new"
            rpmsign --define "_gpg_name $EOLIE_REPOS_KEY" --addsign "$folder/new" >/dev/null
            mv "$folder/new" "$folder/$name"
        fi
        # The older lists stay for somebody who is updating right now
        createrepo_c --quiet --retain-old-md 3 "$folder"
        sign_file "$folder/repodata/repomd.xml" asc --armor
    done
}

add_arch() {
    local file=$1 name list
    name=$(basename "$file")
    mkdir -p "$arch"
    if [ -e "$arch/$name" ]; then
        cmp -s "$file" "$arch/$name" ||
            fail "$name is already published with other contents. Use a new version."
    else
        cp "$file" "$arch/$name"
        sign_file "$arch/$name" sig
    fi
    repo-add --quiet "$arch/eolie.db.tar.gz" "$arch/$name"
    for list in db files; do
        # repo-add makes a link, and a link is not uploaded
        rm -f "$arch/eolie.$list" "$arch/eolie.$list.tar.gz.old"
        cp "$arch/eolie.$list.tar.gz" "$arch/eolie.$list"
        sign_file "$arch/eolie.$list" sig
    done
}

# What is in a Flatpak. metadata names the processor, and is compared by itself.
# manifest.json tells with which SDK it was built, and nothing reads it.
flatpak_files() {
    ostree --repo="$1" ls -R -C "$2" |
        awk '$NF != "/metadata" && $NF != "/files/manifest.json" &&
            $NF !~ /^\/files\/share\/app-info\/xmls\// && $1 !~ /^d/' |
        sort -k6
}

# What stores show. Some builds leave out the list of translated languages
# (seen on GitHub, x86, 2026-12-29; cause unknown), so it does not count.
flatpak_store_text() {
    ostree --repo="$1" cat "$2" "/files/share/app-info/xmls/$app.xml.gz" |
        gunzip | sed 's/></>\n</g' | grep -vE '^ *</?lang(uages)?[ >/]'
}

# The ARM build of the app and its translations, next to the one from here
add_flatpak_arm() {
    local tar=$1 home=${GNUPGHOME:-$HOME/.gnupg} work ref other
    # A stopped run leaves its folder
    rm -rf "$dir"/arm.??????
    work=$(mktemp -d "$dir/arm.XXXXXX")
    tar -C "$work" -xf "$tar"
    for ref in "app/$app/aarch64/master" "runtime/$app.Locale/aarch64/master"; do
        other=${ref/aarch64/x86_64}
        diff <(flatpak_files "$built" "$other") \
            <(flatpak_files "$work/repo" "$ref") >&2 ||
            fail "the ARM build of $ref is not the same Eolie"
        if [ "$ref" = "app/$app/aarch64/master" ]; then
            diff <(flatpak_store_text "$built" "$other") \
                <(flatpak_store_text "$work/repo" "$ref") >&2 ||
                fail "the ARM build of $ref has another description"
        fi
        # Not flatpak permissions of its own either
        diff <(ostree --repo="$built" cat "$other" /metadata | sed 's/x86_64/ARCH/g') \
            <(ostree --repo="$work/repo" cat "$ref" /metadata | sed 's/aarch64/ARCH/g') >&2 ||
            fail "the ARM build of $ref has other permissions"
    done
    flatpak build-commit-from --src-repo="$work/repo" --no-update-summary \
        --gpg-sign="$EOLIE_REPOS_KEY" --gpg-homedir="$home" "$flatpak" \
        "app/$app/aarch64/master" "runtime/$app.Locale/aarch64/master"
    rm -rf "$work"
}

add_more_descriptions() {
    local system file fingerprint
    for system in 'eolie-fedora fedora-$releasever' 'eolie-el10 el-10'; do
        file=${system%% *}
        # A new Fedora without an Eolie yet must not stop the other updates
        cat >"$dir/$file.repo" <<REPO
[eolie]
name=Eolie
baseurl=$url/rpm/${system#* }
enabled=1
gpgcheck=1
repo_gpgcheck=1
gpgkey=$url/eolie-packages.asc
skip_if_unavailable=1
REPO
    done
    fingerprint=$(echo "$EOLIE_REPOS_KEY" | sed 's/..../& /g; s/ $//')
    sed "s|@URL@|$url|g; s|@KEY@|$EOLIE_REPOS_KEY|g; s|@FINGERPRINT@|$fingerprint|g" \
        packaging/repos-index.html >"$dir/index.html"
}

# Before add_flatpak(), which writes the list of all Flatpaks
add_more_first() {
    local version=$1 deb=$2 tar=${EOLIE_FLATPAK_ARM:-$packages/eolie-aarch64-repo.tar}
    check_tools
    shopt -s nullglob
    rpms=("$packages/eolie-$version"-*.noarch.rpm)
    pkgs=("$packages/eolie-$version"-*-any.pkg.tar.zst)
    shopt -u nullglob
    [ ${#rpms[@]} -gt 0 ] || fail "no RPM of $version in $packages"
    [ ${#pkgs[@]} = 1 ] || fail "expected one Arch package of $version in $packages"
    [ -f "$tar" ] || fail "no $tar"
    # Only test-more-repos.sh may add its empty first release
    if [ -z "${EOLIE_REPOS_TEST:-}" ] || [ -z "${EOLIE_REPOS_ANY_FILES:-}" ]; then
        packaging/same-files.py "$deb" "${rpms[@]}" "${pkgs[@]}" ||
            fail "a package is not the same Eolie as $deb"
    fi
    mkdir -p "$dir"
    [ -d "$flatpak/objects" ] || ostree init --repo="$flatpak" --mode=archive-z2
    add_flatpak_arm "$tar"
}

add_more() {
    add_rpm "${rpms[@]}"
    add_arch "${pkgs[0]}"
    add_more_descriptions
}

# From inside $dir, with send() of upload(). Packages first, then the lists.
upload_more() {
    send --relative --ignore-existing rpm/*/*.rpm arch/*.pkg.tar.zst \
        arch/*.pkg.tar.zst.sig "$EOLIE_REPOS_TARGET"
    send --relative --exclude='repomd.xml*' rpm/*/repodata "$EOLIE_REPOS_TARGET"
    send --relative rpm/*/repodata/repomd.xml* arch/eolie.* "$EOLIE_REPOS_TARGET"
    send eolie-fedora.repo eolie-el10.repo index.html "$EOLIE_REPOS_TARGET"
}
