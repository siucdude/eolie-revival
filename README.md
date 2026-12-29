<div align="center">

<img src="data/icons/hicolor/scalable/apps/org.gnome.Eolie.svg" width="128" alt="Eolie icon">

# Eolie

**The web, on a lighter breeze.**

The classic GNOME browser, revived for GTK 4, libadwaita and WebKitGTK 6.0.
[eolie.io](https://eolie.io)

![License: GPL-3.0](https://img.shields.io/badge/license-GPL--3.0-blue)
![GTK 4](https://img.shields.io/badge/GTK-4-4a86cf)
![libadwaita](https://img.shields.io/badge/libadwaita-1.5%2B-3584e4)
![WebKitGTK 6.0](https://img.shields.io/badge/WebKitGTK-6.0-62a0ea)
![Platform: Linux](https://img.shields.io/badge/platform-Linux-lightgrey)
![Status: testing](https://img.shields.io/badge/status-testing-orange)

<img src="docs/screenshots/store/1-browsing.png" alt="Eolie with the sites sidebar, the bookmarks bar and a Wikipedia article" width="860">

<img src="docs/screenshots/store/2-spaces.png" alt="A space for work, with its own name, colour and sites" width="425">
<img src="docs/screenshots/store/3-bookmarks.png" alt="The bookmark library, with folders and search" width="425">

</div>

---

> [!NOTE]
> **Eolie Revival is in testing.** It works for everyday browsing, but bugs are
> still being found and fixed. Keep your usual browser as the default for now, and
> please [report anything odd](#-reporting-bugs).

## ✨ Features

- **Clean, native design.** Built with GTK 4 and libadwaita, so it fits right in on GNOME and other modern Linux desktops.
- **Spaces.** Keep work and personal apart, each with its own logins.
- **Fast, modern engine.** WebKitGTK 6.0, the same engine family as GNOME Web and Safari.
- **Sites sidebar and page overview.** Keep pages grouped by site; see all open pages at a glance (<kbd>Alt</kbd>+<kbd>E</kbd>).
- **Ad and popup blocking.** Built-in content blocking, adjustable per site.
- **Per-site control.** Choose per site whether to allow scripts, images, media and popups, or set a custom user agent.
- **User scripts and styles.** Change how a site looks or works. Add one from a link or a file: Eolie first shows which sites it can read and change. Many scripts written for Tampermonkey or Greasemonkey work. Those that need to contact other sites do not yet. Chrome and Firefox extensions do not run.
- **Reader mode and night mode.** Comfortable reading, day or night.
- **Private browsing.** Private pages keep no history, cookies or cache (<kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>P</kbd>).
- **Bookmarks.** Open the library from the app menu or with Ctrl+B. Folders, tags, and import from Firefox, Chrome, Brave, Chromium, Vivaldi, Edge or an HTML file (in the Flatpak: an HTML file, since it can't read other browsers). The toolbar folder also sits on a bar under the header. Right-click a bookmark to edit or delete it.
- **Address bar.** Shows the site until you click it to type.
- **Tabs.** Mute one tab from its speaker icon, or drag a site off the sidebar into a new window. Settings can also reopen pages that were open if Eolie is killed. That stays off until you turn it on.
- **Optional statistics.** Off until you turn them on. A release build also notices when a newer version is published and links to it from About. Nothing is downloaded for you.
- **Password manager.** Saved in your system keyring, and filled in only on the site it was saved for. It can keep 2FA codes too.
- **Phishing warnings.** Eolie warns before it opens a known fake site. The list is updated every day and checked on your computer, so nobody is told which sites you visit.
- **Careful by default.** Pages can't read your clipboard. Eolie asks before a page opens another app, and leaves finished downloads closed unless you change that in Settings. If you accept a bad certificate, that covers only that certificate on that site.
- **Downloads, history calendar, spell checking, find in page** and more.

## 🐧 Requirements

A Linux desktop with **GTK 4.14+, libadwaita 1.5+ and WebKitGTK 6.0**:

| Distribution | Status |
|---|---|
| Ubuntu 24.04+, Zorin OS 18 | ✅ Tested |
| Pop!_OS 26.04 (COSMIC desktop) | ✅ Tested: install, app icon in the dock and app library, full feature test suite |
| Linux Mint 22, Pop!_OS 24.04, Debian 13 | Should work |
| Fedora 44 and 45, Enterprise Linux 10, Arch Linux | New packages, limited testing: they install and start in an automated check, not yet tried by hand |
| Debian 12, Ubuntu 22.04 and older | ❌ Too old (libadwaita lacks what Eolie needs) |

## 📦 Installation

Every system below has a repository, so new versions come with your system's
normal updates. The packages work on Intel, AMD and ARM computers (64-bit). The
same files are on the
[latest release](https://github.com/siucdude/eolie-revival/releases/latest).

### Ubuntu, Debian, Zorin OS, Linux Mint, Pop!_OS: `apt`

```bash
sudo curl -fsSo /etc/apt/sources.list.d/eolie.sources https://packages.eolie.io/eolie.sources
sudo apt update
sudo apt install eolie
```

If `curl` is missing: `sudo apt install curl`. If you installed the `.deb` file
before, run the same three commands once. Your tabs, bookmarks and settings stay.

To remove Eolie: `sudo apt remove eolie`, and the repository:
`sudo rm /etc/apt/sources.list.d/eolie.sources`.

**Without the repository**, download the `.deb` file from the release. It does not
update by itself:

```bash
sudo apt install ./eolie_0.14.0_all.deb
```

Use `apt`, not `dpkg -i`. `dpkg` does not download dependencies, so the install
can stop half-way and leave Eolie unpacked. If that already happened, finish it
with `sudo apt install -f`.

### Fedora 44 and 45: `dnf` (new, limited testing)

```bash
sudo curl -fsSo /etc/yum.repos.d/eolie.repo https://packages.eolie.io/eolie-fedora.repo
sudo dnf install eolie
```

### Enterprise Linux 10: `dnf` (new, limited testing)

RHEL, AlmaLinux and Rocky Linux. Turn on
[EPEL](https://docs.fedoraproject.org/en-US/epel/) and the CRB repository first.

```bash
sudo curl -fsSo /etc/yum.repos.d/eolie.repo https://packages.eolie.io/eolie-el10.repo
sudo dnf install eolie
```

The first time, dnf shows the fingerprint of the signing key and asks if it is
right. Compare it with the one on [packages.eolie.io](https://packages.eolie.io).

### Arch Linux, Manjaro, EndeavourOS, CachyOS (new, limited testing)

The commands are on [packages.eolie.io](https://packages.eolie.io). They put
Eolie's repository before the others, because Arch has an older package with the
same name (0.9.101), and pacman takes the first it finds.

Please [report](https://github.com/siucdude/eolie-revival/issues) what works and
what doesn't with these new packages.

### Any distribution: Flatpak

```bash
flatpak install --user https://packages.eolie.io/eolie.flatpakref
flatpak run io.eolie.Eolie
```

New versions come with `flatpak update`, or with your desktop's app store. The GNOME runtime comes from Flathub, which must be set up
([flathub.org/setup](https://flathub.org/setup)). Spell checking comes with
English and also uses the dictionaries installed on your system.

The Flatpak sees your download folder and the files you pick, not the rest of your
home folder.

The `.flatpak` file on the release page updates the same way, from the release after 0.13.4 on.

**If you installed the `.flatpak` file of 0.13.4 or older**, it does not update by
itself. Quit Eolie and switch to the repository once:

```bash
flatpak uninstall --user io.eolie.Eolie
flatpak install --user https://packages.eolie.io/eolie.flatpakref
```

Your tabs, bookmarks, settings and passwords stay. Don't add `--delete-data`, and
answer No if you are asked to delete the app's data.

**Upgrading from the 0.12.2 Flatpak or older.** The Flatpak was renamed from
`org.gnome.Eolie` to `io.eolie.Eolie`, so the new one installs as a second app
with an empty profile. To keep your bookmarks, history, open pages, logins to
sites and settings, quit Eolie and run this **before you open the new version
for the first time**:

```bash
flatpak kill org.gnome.Eolie
mkdir -p ~/.var/app/io.eolie.Eolie
cp -a ~/.var/app/org.gnome.Eolie/. ~/.var/app/io.eolie.Eolie/
cd ~/.var/app/io.eolie.Eolie
rm -rf data/keyrings
mv data/org.gnome.Eolie data/io.eolie.Eolie
[ ! -d cache/org.gnome.Eolie ] || mv cache/org.gnome.Eolie cache/io.eolie.Eolie
cd
```

`flatpak kill` says the app is not running if it is already closed; that is fine.
If you already opened the new version, quit it and delete its empty profile
first with `rm -rf ~/.var/app/io.eolie.Eolie`. Passwords saved in the old
Flatpak don't come across: the desktop locks them to the old name. Save them
again as you sign in. When everything is there, remove the old app with
`flatpak uninstall --user --delete-data org.gnome.Eolie`. The `.deb` keeps the
name `org.gnome.Eolie` and is not affected.

### Signatures

The packages in both repositories are signed, and your system refuses one that was
changed. The key is [`eolie-packages.asc`](packaging/eolie-packages.asc), with the
fingerprint `0F2B B397 BD77 8F8E BE17  3AEC 8EC5 C966 DC25 E5BA`.

### From source

Builds the latest code and installs it for your user only, in `~/.local`. No root is
needed except to install the dependencies.

#### 1. Install the dependencies

**Ubuntu, Debian, Zorin OS, Linux Mint, Pop!_OS**

```bash
sudo apt install git meson ninja-build libglib2.0-bin \
  python3-gi python3-gi-cairo python3-cairo python3-bs4 \
  gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-webkit-6.0 gir1.2-soup-3.0 \
  gir1.2-secret-1 gir1.2-graphene-1.0
```

<details>
<summary><b>Fedora</b> (not tested yet)</summary>

```bash
sudo dnf install git meson ninja-build python3-gobject python3-cairo \
  python3-beautifulsoup4 \
  gtk4 libadwaita webkitgtk6.0 libsoup3 libsecret
```

</details>

<details>
<summary><b>Arch Linux</b> (not tested yet)</summary>

```bash
sudo pacman -S git meson ninja python-gobject python-cairo \
  python-beautifulsoup4 gtk4 libadwaita webkitgtk-6.0 libsoup3 libsecret
```

</details>

#### 2. Download, build and install

```bash
git clone https://github.com/siucdude/eolie-revival.git
cd eolie-revival
meson setup _build --prefix=$HOME/.local -Dapp-id=org.gnome.Eolie
meson install -C _build
```

That's it: **Eolie** now appears in your app menu. If it doesn't show up straight away,
log out and back in. You can also start it from a terminal with `~/.local/bin/eolie`.

> [!NOTE]
> **COSMIC (Pop!_OS):** on a first install, Eolie's icon can be missing from the dock and
> app library until you log out completely or restart. Locking the screen isn't
> enough. COSMIC looks for icon folders when your session starts, and the first install
> may create `~/.local/share/icons`. You only need to do this once.

> [!TIP]
> If `meson setup` stops with an error mentioning `gi.require_version`, one of the
> `gir1.2-…` packages from step 1 is missing.

#### Update

```bash
cd eolie-revival
git pull
meson install -C _build
```

Then quit Eolie completely (close all its windows) and start it again.

#### Uninstall

```bash
cd eolie-revival
ninja -C _build uninstall
```

Your browsing data (history, bookmarks, cookies) stays in `~/.local/share/eolie`.
Delete that folder too if you want it gone.

### Try it without installing

```bash
cd eolie-revival
python3 run_local.py
```

This runs straight from the source folder with a separate test profile, so it never
touches an installed Eolie's data.

## ⌨️ Keyboard shortcuts

| Action | Shortcut |
|---|---|
| Go to address bar | <kbd>Ctrl</kbd>+<kbd>L</kbd> |
| New page / private page | <kbd>Ctrl</kbd>+<kbd>T</kbd> / <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>P</kbd> |
| Close page / reopen last closed | <kbd>Ctrl</kbd>+<kbd>W</kbd> / <kbd>Ctrl</kbd>+<kbd>Shift</kbd>+<kbd>T</kbd> |
| View all pages | <kbd>Alt</kbd>+<kbd>E</kbd> |
| Show or hide the sidebar | <kbd>F9</kbd> |
| Find in page / next match | <kbd>Ctrl</kbd>+<kbd>F</kbd> / <kbd>F3</kbd> |
| History | <kbd>Ctrl</kbd>+<kbd>H</kbd> |
| Reload | <kbd>Ctrl</kbd>+<kbd>R</kbd> or <kbd>F5</kbd> |
| Zoom in / out / reset | <kbd>Ctrl</kbd>+<kbd>+</kbd> / <kbd>Ctrl</kbd>+<kbd>-</kbd> / <kbd>Ctrl</kbd>+<kbd>0</kbd> |
| Fullscreen | <kbd>F11</kbd> |
| Settings | <kbd>Ctrl</kbd>+<kbd>,</kbd> |

The full list is in the main menu under **Keyboard Shortcuts**.

## 🐞 Reporting bugs

Open an issue at <https://github.com/siucdude/eolie-revival/issues> and include:

1. What you did, what you expected, and what happened instead.
2. Your system details: in Eolie, open the main menu → **About** → **Troubleshooting** →
   **Debugging Information** → **Copy Text**, and paste it into the issue.

If Eolie crashes or misbehaves, start it from a terminal with `~/.local/bin/eolie` and
include what the terminal prints.

Security problems: please email <hello@eolie.io> instead of opening an issue (see
[SECURITY.md](SECURITY.md)).

## 💙 Support

Eolie is free software. If you'd like to give something back, please consider a
donation to the [Linux Foundation](https://www.linuxfoundation.org/about/donate).

## 🛠️ Contributing

Contributions are welcome, from humans and AI assistants alike. Start with:

- [AGENTS.md](AGENTS.md): setup, architecture, GTK 4 / WebKit 6 porting rules and the test suite
- [docs/ROADMAP.md](docs/ROADMAP.md): feature status and task list
- [MAINTAINER_NOTES.md](MAINTAINER_NOTES.md): technical log of the port and the bugs fixed

## 📜 Credits and license

Eolie was created by **Cédric Bellegarde**
([original project](https://gitlab.gnome.org/World/eolie)).
Revival and GTK 4 port by **[siucdude](https://github.com/siucdude)**, maintained by
**ExColo** ([eolie.io](https://eolie.io), <hello@eolie.io>).

Licensed under the [GNU General Public License v3.0 or later](COPYING).
