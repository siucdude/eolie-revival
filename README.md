# Eolie Revival

A revival of [Eolie](https://gitlab.gnome.org/World/eolie), the lightweight GNOME
web browser by Cédric Bellegarde, ported to **GTK 4, libadwaita and WebKitGTK 6.0**
so it runs on current Linux desktops.

> **Status: testing.** It works for everyday browsing, but bugs are still being
> found and fixed. Please keep your usual browser as the default for now, and
> report anything odd (see [Reporting bugs](#reporting-bugs)).

## What you need

A Linux desktop with **GTK 4.14+, libadwaita 1.5+ and WebKitGTK 6.0**, for example:

- Ubuntu 24.04 or newer, Zorin OS 18 (tested), Linux Mint 22, Pop!_OS 24.04
- Debian 13, Fedora 40+, Arch (should work, not tested yet)

Debian 12 and Ubuntu 22.04 are too old: their libadwaita lacks what Eolie needs.

## Install

### 1. Install the dependencies

**Ubuntu, Debian, Zorin OS, Linux Mint, Pop!_OS**

```bash
sudo apt install git meson ninja-build libglib2.0-bin \
  python3-gi python3-gi-cairo python3-cairo python3-dateutil python3-bs4 python3-openssl \
  gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-webkit-6.0 gir1.2-soup-3.0 \
  gir1.2-secret-1 gir1.2-graphene-1.0
```

**Fedora** (not tested yet)

```bash
sudo dnf install git meson ninja-build python3-gobject python3-cairo \
  python3-dateutil python3-beautifulsoup4 python3-pyOpenSSL \
  gtk4 libadwaita webkitgtk6.0 libsoup3 libsecret
```

**Arch** (not tested yet)

```bash
sudo pacman -S git meson ninja python-gobject python-cairo python-dateutil \
  python-beautifulsoup4 python-pyopenssl gtk4 libadwaita webkitgtk-6.0 libsoup3 libsecret
```

### 2. Download, build and install (no root needed)

```bash
git clone https://github.com/siucdude/eolie-revival.git
cd eolie-revival
meson setup _build --prefix=$HOME/.local
meson install -C _build
```

This installs Eolie for your user only, in `~/.local`. **Eolie** then appears in your
app menu (log out and back in if it doesn't show up straight away). You can also start
it from a terminal with `~/.local/bin/eolie`.

If `meson setup` stops with an error mentioning `gi.require_version`, one of the
`gir1.2-…` packages from step 1 is missing.

## Update to the latest version

```bash
cd eolie-revival
git pull
meson install -C _build
```

Then quit Eolie completely (close all its windows) and start it again.

## Uninstall

```bash
cd eolie-revival
ninja -C _build uninstall
```

Your browsing data (history, bookmarks, cookies) stays in `~/.local/share/eolie`;
delete that folder too if you want it gone.

## Try it without installing

```bash
cd eolie-revival
python3 run_local.py
```

This runs straight from the source folder with a separate test profile, so it never
touches an installed Eolie's data.

## Reporting bugs

Open an issue at <https://github.com/siucdude/eolie-revival/issues> and include:

- what you did, what you expected, and what happened instead
- your system details: in Eolie, open the main menu → **About** → **Troubleshooting**
  → **Debugging Information** → **Copy Text**, and paste it into the issue

If Eolie crashes or misbehaves, start it from a terminal with `~/.local/bin/eolie`
and include what the terminal prints.

## Support

Eolie is free software. If you'd like to give something back, please consider a
donation to the [Linux Foundation](https://www.linuxfoundation.org/about/donate).

## For contributors (human or AI)

- [AGENTS.md](AGENTS.md): setup, architecture, GTK 4 / WebKit 6 porting rules, tests. **Start here.**
- [docs/ROADMAP.md](docs/ROADMAP.md): feature status and task list
- [MAINTAINER_NOTES.md](MAINTAINER_NOTES.md): technical log of the port and the bugs fixed

## Credits and license

Original Eolie by Cédric Bellegarde. Revival and GTK 4 port by
[siucdude](https://github.com/siucdude).

GPL-3.0-or-later (see `COPYING`).
