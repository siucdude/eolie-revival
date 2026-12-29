# Packaging beyond the .deb

Saved 2026-12-24, started the same day: the RPM spec and the `PKGBUILD` exist
and CI builds, installs and starts both. 0.12.5 is the first GitHub release with
them, marked as limited testing. Publishing them (COPR, AUR) needs the
owner's accounts and has not happened. Do not package old releases.

Usage on 2026-12-24 (35 pings, a small sample): Fedora 6, CachyOS 1, openSUSE
Leap 1, no Enterprise Linux. So Fedora is first and Arch second.

| File | What it does |
|---|---|
| `packaging/rpm/eolie.spec` | Fedora 44, 45 and EL 10 |
| `packaging/arch/PKGBUILD` | Arch and its derivatives |
| `packaging/build-package.sh` | In a throwaway container: builds, installs with dnf or pacman, starts the browser for 20 s |
| `.github/workflows/packages.yml` | Runs that script per distribution on a packaging pull request and on a `v*` tag. Packages are kept as artifacts |

The floor stays GTK 4.14+, libadwaita 1.5+, WebKitGTK 2.50+ (the 6.0 API),
libsoup 3, Python 3.10+. Ubuntu 22.04, Debian 12, RHEL 9 and their clones are
out: their libadwaita is below 1.5. Flatpak is how those machines run Eolie,
and we already ship one.

## What we ship today

| Artifact | Covers |
|---|---|
| `packaging/build-deb.sh` → `dist/eolie_<v>_all.deb` | Debian 13, Ubuntu 24.04+, Mint 22, Pop!_OS, Zorin OS 18 |
| `packaging/build-flatpak.sh` → `dist/eolie-<v>.flatpak` | Any current Linux that can install Flatpak (GNOME 51 runtime) |
| Meson install from source | Fedora and Arch dependency lists are already in the README, untested |

Eolie is pure Python. A new package is a Meson install plus that distro's
dependency names. There is no compiled extension.

## Snap Store

Not submitted. The name `eolie` was free on 2026-12-26. A draft recipe and
the commands the owner runs (register, build, upload to edge, ask for the
`io.eolie.Eolie` dbus name) are in `snap/snapcraft.yaml` and `packaging/snap/SUBMISSION.md`. Strict confinement. WebKit comes from the `webkitgtk-6-gnome-2404` content snap, not from Ubuntu's packages.
The `.deb` stays the package for Debian-family desktops until that snap
has been installed and has opened a page.

## Target set

Four artifacts. That is the set worth maintaining.

| Current system | Library stack (checked 2026-12-24) | What to ship |
|---|---|---|
| Debian-family, as above | Meets the floor | The `.deb` |
| Any current Linux with Flatpak | GNOME 51 runtime | The Flatpak |
| Fedora 44 and 45 (current on 2026-12-24) | `webkitgtk6.0` is 2.50+ | One RPM spec, rebuilt per release in [COPR](https://copr.fedorainfracloud.org/) |
| RHEL 10, Alma 10, Rocky 10 | libadwaita 1.6, `webkitgtk6.0` in EPEL 10 | The same spec, EL 10 chroot in COPR |
| openSUSE Tumbleweed | Current GNOME stack | Same spec on the openSUSE Build Service. Package names differ |
| Arch, Manjaro, EndeavourOS | Always current | Our repository. Arch's `extra` has the old Eolie, so not the AUR (see below) |
| Alpine, Void, Gentoo, NixOS | Current can build from Meson | Leave to those distros |
| FreeBSD | GTK 4 is current. Ports `webkit2-gtk_60` is still 2.46.6 | Nothing until ports reach 2.50 |
| OpenBSD `-current` | `webkitgtk60` is 2.52+ | A port in their tree, only if someone there asks |

Fedora runtime names, already in the README: `python3-gobject`,
`python3-cairo`, `python3-beautifulsoup4`, `gtk4`, `libadwaita`,
`webkitgtk6.0`, `libsoup3`, `libsecret`, `python3-sentry-sdk`.

## The RPM catch

Debian installs into `/usr/lib/python3/dist-packages`, so one `.deb` fits every
current Debian-family release. Fedora installs into
`/usr/lib/python3.13/site-packages` (3.14 on the next Fedora). Meson writes
that path into the `eolie` launcher (`PYTHON_DIR` in `meson.build`). An RPM
built on the Ubuntu machine installs on exactly one Fedora Python.

Build the RPM inside COPR, once per current Fedora and once for EL 10. People
then `dnf copr enable` and `dnf install eolie`. Do not attach a single noarch
RPM built on Ubuntu to the GitHub release and call it done for Fedora. The CI
artifacts are built on each Fedora, so those can go on a release, one file per
Fedora version.

## Our own repositories for RPM, Arch and ARM (built, not published)

Since 2026-12-29 `packaging/publish-repos.sh` can also fill `packages.eolie.io`
with RPMs, the Arch package, the ARM Flatpak and a home page. It does so only with
`EOLIE_REPOS_MORE=1` (from the environment or `~/.config/eolie/repos.conf`). Without
it, everything is as before. **Leave it off until the owner announces it.**

| System | Address | Checked by |
|---|---|---|
| Fedora 44, 45 | `rpm/fedora-$releasever`, set up with `eolie-fedora.repo` | dnf: signed list, signed package |
| Enterprise Linux 10 | `rpm/el-10`, set up with `eolie-el10.repo` | the same |
| Arch and its derivatives, also on ARM | `arch` | pacman: signed list, signed package |
| Flatpak on ARM | the same `eolie.flatpakref` | as on x86_64 |

GitHub builds these packages and the owner's key signs them. So `add` first
compares them with the `.deb` and the Flatpak built on the owner's computer
(`same-files.py`, `add_flatpak_arm()`): another file, a changed file, an install
script or other sandbox permissions stop it. Byte-compiled `.pyc` files in the RPM
can't be compared, as each Python version makes its own. For those we trust GitHub.

`packaging/test-more-repos.sh` installs, updates and tries changed packages and a
wrong key with the real dnf and pacman. The "Flatpak and snap" workflow runs it.

ARM: the `.deb`, the RPMs and the Arch package are the same file for every
processor. CI runs the whole feature suite on ARM Ubuntu 24.04 and 26.04, and
installs and starts the RPMs and the `.deb` there. Not covered: Arch on ARM (no
official image) and a real ARM computer.

Arch still has the original Eolie, 0.9.101 with GTK 3, in its `extra` repository
(2026-12-29). Pacman installs and updates a package from the first repository that
has it, whatever the version, so `[eolie]` must stand before the others in
`/etc/pacman.conf`. The commands on the home page do that. The AUR does not take a
package that is in Arch's own repositories: ask the maintainer of the Arch package
to move to this Eolie instead.

For a release, once it is on:

1. Once: `sudo apt install createrepo-c rpm pacman-package-manager makepkg libarchive-tools`
2. After pushing the tag, get GitHub's packages into `dist/`: the RPMs and the Arch
   package from "Packages", `eolie-aarch64-repo` from "Flatpak and snap", both of the
   run for the tag. The local `.deb` and Flatpak must be built from the same tag.
3. `packaging/publish-repos.sh add`, then `upload`, as before.

A new Fedora needs its RPM in the same week: `skip_if_unavailable` lets the other
updates of that system go on, but Eolie gets none until then.

## Still to do

0. Before switching the new repositories on: try each on a real desktop, and the
   ARM packages on a real ARM computer.
1. Try both by hand on a real desktop. CI only shows that the browser starts.
   Until then the README says "limited testing".
2. Owner: a Fedora account for COPR, and an AUR account.
3. Add the COPR build to the release steps in `AGENTS.md`.
4. openSUSE Tumbleweed is an extra half day on the Build Service after the
   Fedora spec exists.
5. Skip apk, xbps, ebuild, nix, and BSD ports. Their packagers can take the
   Meson project. FreeBSD's packaged WebKitGTK 6.0 is below 2.50.

Flathub stays owner-only: the owner submits it by hand. See `AGENTS.md`.
This note is about GitHub release artifacts and COPR, not the Flathub listing.

## The phishing list

Eolie 0.14.0 downloads `https://packages.eolie.io/phishing/phishing-1.list` once a
day (3 MB, or nothing when it has not changed). `tools/phishing_list.py` makes it from
CERT Polska and Phishing.Database. It needs Python 3 and no other package.

Every day, on a computer that is always on:

    python3 phishing_list.py /path/to/phishing

- The folder is served as it is, over https, without a redirect. `If-Modified-Since`
  must work, which it does for plain files on Apache and nginx.
  Copy the files with their dates (`rsync -t`), or everybody downloads all of it daily.
- `README.txt` beside the list has the licence of Phishing.Database. Keep it there.
- When a source is down or the result looks wrong, the script stops with an error and
  the last list stays. Have cron send that error to somebody. After a week, Eolie says
  in Settings that its list is out of date.
- A good site in the list: take it up with the source, or add a rule to `choose()`.
- The list is not signed. Somebody who takes over the server could hide a fake site or
  warn about a good one, but not run anything.
