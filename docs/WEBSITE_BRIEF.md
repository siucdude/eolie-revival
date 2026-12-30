# Brief: the eolie.io website

For the agent or person building **https://eolie.io**. Everything here is checked
against the code and the releases as of **Eolie 0.13.5 (2026-12-29)**. When this file
and the code disagree, the code wins. Ask the owner before you publish anything that
isn't covered here.

## Next release: not published yet

**0.14.0, planned for 2026-12-31.** Don't put this on the site before the release
exists. The news so far:

- Eolie warns before it opens a known phishing site. The list comes from CERT Polska
  and Phishing.Database, is updated every day, and is checked on the person's computer:
  nobody is told which sites they visit. Say "known phishing sites". **Don't say that it
  stops all phishing**: a new fake can take a day to reach the list.
- The password manager keeps 2FA codes (TOTP): paste the setup key or scan its QR code.
- A copied address leaves out known tracking. Several pasted links each open in a tab.
  Escape closes an empty new tab.
- Repositories for Fedora 44 and 45, Enterprise Linux 10 and Arch, and all packages
  also for ARM (64-bit). Say **limited testing** for these. https://packages.eolie.io
  gets a home page with the commands for each system: link to it.
- User scripts and styles, from a link or a file. Eolie shows the sites first. Many
  scripts for Tampermonkey or Greasemonkey work, not all. **Don't call them
  extensions**, and don't say that Chrome or Firefox extensions run.
- The one "custom script" of older versions moves into the new list. It no longer runs
  in private pages, unless the person allows it there.
- After a switch of space the right page shows. Quitting asks once, and only about typed
  text.
- The `.flatpak` file from GitHub updates itself.
- The page menu says when a user script had an error on the page.
- Not worth a line on the site: a replaced address is no longer asked for.

Not in 0.14.0, so not in this news: one-line site rows, the space card, the bottom row, and settings in the page (nine categories, search). Those are planned for 0.15.0. The Spaces how-to below is still how 0.14.0 works.

## Release 0.13.5 (2026-12-29)

A security release: ask people to update. Publish it on https://eolie.io in place of
0.13.4, once the GitHub release exists:
https://github.com/siucdude/eolie-revival/releases/tag/v0.13.5
Same file names, with 0.13.5. Copy the SHA-256 checksums from those notes.

Replace every **0.13.4** on the site with **0.13.5**: the badge, the download
buttons, the install commands, the checksums and the user-agent example.

What changed:

- Pages can no longer read the clipboard. Copy buttons and Ctrl+V still work.
- Accepting a bad certificate covers that one certificate on that one site. Older
  exceptions are gone, so Eolie asks again.
- The warning for a bad certificate always shows for the site that was opened.
- Finished downloads stay closed. A switch in Settings opens them.
- Eolie asks before a page opens another app.
- A saved login is filled in only on its own site.
- The old phishing list, last updated in 2021, is gone. **Don't say that Eolie blocks
  phishing or warns about it.** New protection is planned, with no date.

People who build from source: the build option `-Dapp-id` now defaults to
`io.eolie.Eolie`. The README's command keeps the old name. The `.deb`, `.rpm` and
Arch packages keep `org.gnome.Eolie`, so nothing changes for people who update.

Eolie is **not on Flathub** yet: don't say it is, or give a date.

## Release 0.13.4 (2026-12-27)

Publish it on https://eolie.io in place of 0.13.3, once the GitHub release exists:
https://github.com/siucdude/eolie-revival/releases/tag/v0.13.4
Same file names, with 0.13.4. Copy the SHA-256 checksums from those notes. The news:
the sidebar says when a new version is out, the Flatpak sees the download folder
instead of the whole home folder, and a sent crash report is not asked about again.

## Release 0.13.3 (2026-12-27)

Publish it on https://eolie.io in place of 0.13.2, once the GitHub release exists:
https://github.com/siucdude/eolie-revival/releases/tag/v0.13.3
Same file names, with 0.13.3. Copy the SHA-256 checksums from those notes. The news:
the Flatpak no longer closes by itself when a page process fails to start, and
www.wikipedia.org opens without a long wait. Plus the 0.13.2 list below.

## Release 0.13.2 (2026-12-27)

Publish it on https://eolie.io in place of 0.13.1, once the GitHub release exists:
https://github.com/siucdude/eolie-revival/releases/tag/v0.13.2
Same file names, with 0.13.2. Copy the SHA-256 checksums from those notes. The news:
no empty strip over the top of a page, and a tidier bookmark library. New pictures of
the app are in `docs/screenshots/store/`.

## Release 0.13.1 (2026-12-26)

Publish it on https://eolie.io in place of 0.13.0, once the GitHub release exists:
https://github.com/siucdude/eolie-revival/releases/tag/v0.13.1
Same file names as 0.13.0 below, with 0.13.1. Copy the SHA-256 checksums from those
notes. The news is the 0.13.0 list plus: Eolie asks to save a password after a login,
also on pages that ask for a password only.

## Release 0.13.0 (2026-12-26)

Publish it on https://eolie.io in place of 0.12.6, once the GitHub release exists:
https://github.com/siucdude/eolie-revival/releases/tag/v0.13.0
Copy the SHA-256 checksums from those notes. Do not invent them.

Download files, attached to that release:

- `eolie_0.13.0_all.deb`
- `eolie-0.13.0.flatpak`
- `eolie-0.13.0-1.fc44.noarch.rpm`, `eolie-0.13.0-1.fc45.noarch.rpm`, `eolie-0.13.0-1.el10.noarch.rpm`
- `eolie-0.13.0-1-any.pkg.tar.zst` (Arch)

What changed:

- A header button, and F9, hide the sites sidebar.
- The bookmark library imports and exports floccus XBEL files. This is a file on disk, not sync.
- Turning off a content blocker, spell checking, saved passwords or session restore takes effect.
- Night mode colours pages with no stylesheet, and changes open pages in place.
- Clicking the address bar no longer crashes when no page is showing.
- A restored page, or one moved to another space, no longer gets an extra Back entry.
- Not in the Snap Store. Don't say it is.

## Release 0.12.6 (2026-12-24)

The Holiday Version. Publish it on https://eolie.io in place of 0.12.5. The notes are
the 0.12.5 notes, plus one line: the user agent says Ubuntu only when WebKitGTK
itself does. Fedora, Debian, Arch and the Flatpak say Linux. The GitHub release is
https://github.com/siucdude/eolie-revival/releases/tag/v0.12.6
Copy the SHA-256 checksums from those notes. Do not invent them.

Download files, attached to that release:

- `eolie_0.12.6_all.deb`
- `eolie-0.12.6.flatpak`
- `eolie-0.12.6-1.fc44.noarch.rpm`, `eolie-0.12.6-1.fc45.noarch.rpm`, `eolie-0.12.6-1.el10.noarch.rpm`
- `eolie-0.12.6-1-any.pkg.tar.zst` (Arch)

## Release 0.12.5 (2026-12-24)

The Holiday Version. Publish it on https://eolie.io in place of 0.12.4. The GitHub
release is
https://github.com/siucdude/eolie-revival/releases/tag/v0.12.5
Copy the SHA-256 checksums from those notes. Do not invent them.

Download files, attached to that release:

- `eolie_0.12.5_all.deb`
- `eolie-0.12.5.flatpak`
- `eolie-0.12.5-1.fc44.noarch.rpm`, `eolie-0.12.5-1.fc45.noarch.rpm`, `eolie-0.12.5-1.el10.noarch.rpm`
- `eolie-0.12.5-1-any.pkg.tar.zst` (Arch)

What changed:

- 27 upstream translations are back. Texts added since 0.9.101, the desktop file and the metainfo are still in English.
- Spell checking comes with an English dictionary. The Flatpak also uses the system's dictionaries.
- Eolie starts on Python 3.15 (Fedora 45).
- The main menu and zoom keep working where WebKitGTK loses the zoom level after a tab changes site.
- First RPM and Arch packages. **Say that they have had limited testing**: they install and start in an automated check, nobody has used them daily yet.

## Release 0.12.4 (2026-12-23)

The Holiday Edition. Publish it on https://eolie.io in place of 0.12.3. The GitHub
release is
https://github.com/siucdude/eolie-revival/releases/tag/v0.12.4
Copy the SHA-256 checksums from those notes. Do not invent them.

Replace every **0.12.3** on the site with **0.12.4**, including the home badge, the
download buttons, the install commands, and the user-agent example (`Eolie/0.12.4`).

Download files, attached to that release:

- `eolie_0.12.4_all.deb`
- `eolie-0.12.4.flatpak`

What changed:

- Fixes EOLIE-2. Accept Risk and Proceed on a certificate warning crashed in 0.12.3. Eolie now allows that certificate on the page's network session, and the page loads.
- When statistics are on and Eolie hits an error, it saves a report and asks on the next start. The report is sent only if the person submits it. Don't send leaves the report on disk.
- A page that stops responding shows a bar, and that tab or window can still be closed.

The Flatpak name from 0.12.3 is unchanged: `io.eolie.Eolie`. The `.deb` stays `org.gnome.Eolie`.

## Release 0.12.3 (2026-12-21)

A packaging release. Publish it on https://eolie.io in place of 0.12.2. The GitHub
release is
https://github.com/siucdude/eolie-revival/releases/tag/v0.12.3
Copy the SHA-256 checksums from those notes. Do not invent them.

Replace every **0.12.2** on the site with **0.12.3**, including the home badge, the
download buttons, the install commands, and the user-agent example (`Eolie/0.12.3`).

Download files, attached to that release:

- `eolie_0.12.3_all.deb`
- `eolie-0.12.3.flatpak`

What changed:

- The Flatpak is now **`io.eolie.Eolie`**, not `org.gnome.Eolie`. Change the
  Flatpak run and uninstall commands on the site (section 3 below has them).
- A Flatpak from 0.12.2 or older installs as a second app with an empty profile.
  Link to the README's "Upgrading from the 0.12.2 Flatpak or older" steps rather
  than copying them. Saved passwords do not move.
- The `.deb` is unchanged and keeps the name `org.gnome.Eolie`.
- Eolie is **not on Flathub**. Don't say it is, or that it will be on a date.

From 0.12.2, still true: a full bookmarks bar stays on the screen, with extra
bookmarks behind a chevron.

## Release 0.12.1 (2026-12-21)

A bugfix release. The GitHub release is
https://github.com/siucdude/eolie-revival/releases/tag/v0.12.1

Download files, attached to that release:

- `eolie_0.12.1_all.deb`
- `eolie-0.12.1.flatpak`

What changed:

- The bookmark star's editor takes typing again, so a title or address can be
  changed, and its Delete button works.
- After choosing a folder in the star's editor, a click outside closes it again.
- In the bookmark library (app menu or Ctrl+B) a click selects a bookmark and a
  double-click opens it, so Edit and Delete work.
- Right-click a bookmark in the library or on the bookmarks bar to open it in a
  new tab, edit it, or delete it.
- The idle address bar no longer shows a faint "Search" behind the site name.
- Text fields in Settings, Clear Data, Passwords, Notifications, the search
  engine dialog and page prompts take typing again.

Everything from 0.12.0 below stays as it is.

## Release 0.12.0 (2026-12-20)

What changed:

- Bookmarks in the toolbar folder sit on a bar under the header. The app menu
  can hide that bar. The library (app menu or Ctrl+B) is unchanged: search, edit,
  folders, drag, Chrome and HTML import, Netscape HTML export. Tags stay labels.
- The address bar shows the site until you click it to type.
- A speaker on a tab mutes that tab. Dragging a site off the sidebar opens its
  pages in a new window.
- Settings → Startup can restore open pages after Eolie is killed. It stays off
  until the person turns it on.
- Usage statistics and crash reports are off until the person turns them on.
  See the privacy wording below. Do not call them on by default.
- About links to a newer release when one is published. Eolie does not download
  or install it. A hand-installed .deb is updated by installing the newer .deb.
  A Flatpak from Flathub updates in Software. The file from GitHub is not on
  Flathub yet: say so if the site offers that file.

The bookmark library from 0.11.2, opening a finished download, and Spaces from
0.11.0 (including the colour check from 0.11.1) stay as they are. Keep them on
the site. Use the wording below.

### What the site may say about Spaces

Spaces keep work and personal apart. Each space has its own cookies and saved site
data, so the same site can be signed in as two different accounts. History and
bookmarks stay shared. A site can be pinned in one space and not in another.

How to create one:

- The button at the top of the sidebar shows the current space (its name, or its
  first letter when the sidebar is narrow) and a dropdown arrow. Its menu lists
  the spaces, then New space…, Edit space… and Delete space…. Default cannot be
  deleted.
- Right-click a site, choose Move to space, then New space…. Saving the dialog
  creates the space and moves that site into it.
- The colour row marks the selected colour with a check. The colour of the
  swatch does not change when you select it.

Once a second space exists, a badge (the space's emoji, or its first letter) sits
just left of the address bar and opens the same menu. A window shows one space.
Ctrl+Alt+Page Down and Ctrl+Alt+Page Up switch to the next and previous space.
Clear browsing data can clear the space on screen, or all spaces.

Don't say Spaces syncs between computers, and don't say it separates history or
bookmarks. It doesn't.

### Planned for 0.15.0 (not in the current release)

Do not publish this as if it were in 0.14.0, and do not rewrite the how-to above.
The button at the top of the sidebar is still how a person switches space in the
current release.

Planned for 0.15.0, and not in the current release: one-line site rows (icon, name,
page count, a close button on the row), a space card (colour, name, page count, and
"+" for a new page in that space), a bottom row (history, downloads, closed pages,
settings), and settings in the page instead of a dialog (nine categories — General,
Appearance, Start page, Tabs & Sidebar, Search, Privacy, Passwords, Websites, About —
and a search). There is no Sync category. The header space badge stays only while
the sidebar is hidden.

## 1. What Eolie is

- **Eolie** is a web browser for Linux. It was created by **Cédric Bellegarde**
  (2016–2021) and abandoned upstream in 2021.
- **Eolie Revival** brings it back: it is ported to **GTK 4, libadwaita and
  WebKitGTK 6.0**, so it runs on current Linux desktops. It is maintained by
  **ExColo**.
- It is free software under the **GPL-3.0-or-later** licence.
- Its engine is **WebKitGTK**, the same engine family as GNOME Web and Safari. It is
  not based on Chromium or Firefox.
- **Status: in testing.** It works for everyday browsing, but bugs are still being
  fixed. Say so on the site.

## 2. Wording

- **Tagline (owner's choice): "The web, on a lighter breeze."** Use it exactly like
  that: with the comma and the full stop, and in sentence case.
- Possible second line: *"Native to your desktop. Free from Chromium."*
- Story behind the tagline (optional): the name recalls Aeolus, the keeper of the
  winds in Greek myth, and the Aeolian (Éoliennes) islands. Present this as a story,
  not as a fact: the original author never documented why he chose the name.
- Tone: plain and short, with no hype. The audience is Linux desktop users who want a
  light, native browser that isn't Chromium.
- Write **Eolie**, not "EOLIE" or "Eolie Browser". **ExColo** has that exact
  capitalisation.

## 3. Facts the site may state

### Features (all present in 0.13.5)

- A bookmark library and a bookmarks toolbar. Bookmarks is in the app menu, and
  Ctrl+B opens the library. Search, edit, folders, drag between folders, and HTML
  export. Chrome and HTML import keep the folders. Tags stay labels. Links in
  the toolbar folder also appear on a bar under the header. The app menu can
  hide that bar.
  Right-click a bookmark, in the library or on the bar, to open it in a new
  tab, edit it, or delete it.
- Import and export of floccus XBEL bookmark files. A file on disk, not sync.
- A header button, and F9, hide the sites sidebar.
- Mute one tab from its speaker icon. Drag a site off the sidebar to open it in
  a new window.
- Restore open pages after a kill, from Settings → Startup. Off until turned on.
- An update notice, in the sidebar and in About, when a newer release exists. Nothing is downloaded.
- Spaces. Work and personal stay apart, each with its own logins. See "What the
  site may say about Spaces" below for the wording and for how a person creates one.
- Clean, native design: GTK 4 and libadwaita, so it fits GNOME, COSMIC and other
  modern Linux desktops.
- WebKitGTK 6.0 engine.
- A sites sidebar that groups pages by website, and a page overview (Alt+E).
- Ad and popup blocking, adjustable per site.
- Per-site control of scripts, images, media, popups and the user agent.
- Reader mode and night mode.
- Private browsing (no history, cookies or cache kept), opened with Ctrl+Shift+P.
- Bookmarks can also be imported from Firefox, Brave, Chromium, Vivaldi or Edge.
- A password manager that stores passwords in the system keyring, and fills one in
  only on the site it was saved for.
- Pages can't read the clipboard, and Eolie asks before a page opens another app.
- Downloads, a history calendar, spell checking and find in page.

### Coming in 0.14.0

Eolie can keep 2FA codes, coming in 0.14.0.

### Requirements

A Linux desktop with GTK 4.14+, libadwaita 1.5+ and WebKitGTK 6.0.

| Distribution | Status |
|---|---|
| Ubuntu 24.04+, Zorin OS 18 | Tested |
| Pop!_OS 26.04 (COSMIC desktop) | Tested |
| Linux Mint 22, Pop!_OS 24.04, Debian 13 | Should work |
| Fedora 44 and 45, Enterprise Linux 10, Arch Linux | New packages, limited testing |
| Debian 12, Ubuntu 22.04 and older | Too old |

There are no Windows, macOS or mobile versions. Don't suggest there are, or that
they're coming: `docs/ROADMAP.md` explains why ("Other platforms").

### Install

The downloads are attached to each GitHub release: `eolie_<version>_all.deb` and
`eolie-<version>.flatpak`. The current version is **0.13.5**. It also has `.rpm` and Arch files (limited testing).

**The repositories (since 0.13.4) are the main way to install.** Copy the commands
for apt and Flatpak, and the switch for people who installed a file, from the
README. New versions then come with the system's updates: Eolie does not update
itself. https://packages.eolie.io has no home page, so don't link to it.

**Ubuntu, Debian, Zorin OS, Linux Mint, Pop!_OS (.deb file, does not update by itself):**

```bash
sudo apt install ./eolie_0.13.5_all.deb
```

Tell people to use `apt`, not `dpkg -i`. `dpkg` does not download dependencies,
so the install can stop half-way and leave Eolie unpacked. The recovery is
`sudo apt install -f`. To update, install the newer
.deb the same way. To remove Eolie: `sudo apt remove eolie`.

**Any distribution (Flatpak file; updates by itself from the release after 0.13.4 on, not before):** Flathub must be set up first
(https://flathub.org/setup).

```bash
flatpak install --user eolie-0.13.5.flatpak
flatpak run io.eolie.Eolie
```

Spell checking has an English dictionary and also uses the system's. To remove it:
`flatpak uninstall io.eolie.Eolie`. Flatpaks up to 0.12.2 were called
`org.gnome.Eolie`: the README's "Upgrading" steps move their profile across.

**From source:** the README has the steps (git clone, `meson setup`,
`meson install`). Link to it rather than copying it.

**COSMIC note:** after a first install, the app icon can be missing from the dock and
app library until the user logs out completely or restarts once.

### Contact and links

- Website: https://eolie.io
- Email: **hello@eolie.io**
- Source code and bug reports: https://github.com/siucdude/eolie-revival (issues)
- Security reports: by email only (`SECURITY.md` in the repo)
- The original project: https://gitlab.gnome.org/World/eolie

## 4. Must and must not

**Must:**
- Credit **Cédric Bellegarde** as Eolie's original author, with a link to the
  original project, and state that it's GPL-3.0-or-later with a link to the source.
- Show the testing status.

**Must not:**
- Imply that **GNOME** endorses Eolie or that it's a GNOME project. The .deb's app ID
  `org.gnome.Eolie` is a leftover from upstream; the Flatpak is `io.eolie.Eolie`. Don't use the GNOME foot logo.
  "Works great on GNOME" is fine.
- Claim **"no tracking" or "no telemetry"** without the owner's OK:
  - Eolie's user agent includes `Eolie/<version>` on purpose, so websites can count
    Eolie users. The rest of the string is the WebKitGTK on that computer, so
    Ubuntu appears only where that library already says Ubuntu.
  - Usage statistics and crash reports exist. They are off until the person turns
    them on, and the first start asks once. Once a day, a turned-on copy sends
    its version, the Linux distribution and desktop, the GTK and WebKitGTK
    versions, and which main features are switched on. A crash report saves what
    went wrong and where in Eolie's code, and asks on the next start. It is
    sent only if the person submits it. Never sent: pages, titles, searches,
    or an install id. The IP address is not stored.
  - A release build asks GitHub once a day whether a newer version exists. That
    request sends no browsing data, and Eolie does not download the update.
  - What can be said: Eolie sends no browsing history, page addresses or searches
    to ExColo. Statistics stay off until the person turns them on.
- Invent features, benchmarks, user numbers or reviews.
- Use Firefox, Chrome, Brave or Safari logos.

## 5. Downloads

The repository is **public** (since 2026-12-11). Link downloads to the GitHub
releases:

- Latest release page: https://github.com/siucdude/eolie-revival/releases/latest
- Direct files: `https://github.com/siucdude/eolie-revival/releases/download/v<version>/eolie_<version>_all.deb`
  and `.../v<version>/eolie-<version>.flatpak`

The SHA-256 checksums are in each release's notes. Don't hard-code a version in more
places than necessary: it changes with every release.

## 6. Assets in this repository

| Asset | Path | Notes |
|---|---|---|
| App icon (SVG) | `data/icons/hicolor/scalable/apps/org.gnome.Eolie.svg` | Use it as the logo and favicon |
| App icon (PNG) | `data/icons/hicolor/{16x16,…,512x512}/apps/org.gnome.Eolie.png` | |
| Monochrome icon | `data/icons/hicolor/scalable/apps/org.gnome.Eolie-symbolic.svg` | For small or one-colour uses |
| Screenshots | `docs/screenshots/store/1-browsing.png`, `2-spaces.png`, `3-bookmarks.png` | The current look. The README and the stores use them. `docs/screenshots/eolie.png` is from 0.10 (2026-12-11): don't use it |

Colours taken from the icon (GNOME palette blues):

| Use | Hex |
|---|---|
| Light blue (main) | `#62a0ea` |
| Blue | `#3584e4` |
| Dark blue | `#1a5fb4` |
| Charcoal | `#3d3846` |
| White | `#ffffff` |

The app follows the system's light or dark style, so the site can support both.

## 7. Suggested pages

1. **Home:** tagline, screenshot, three or four key features, a download button, and
   the testing notice.
2. **Download / Install:** the commands from section 3, by distribution, plus
   update, uninstall and the COSMIC note.
3. **Features:** the list in section 3, with screenshots once they exist.
4. **FAQ:**
   - Why another browser?
   - Is it Chromium? (No: WebKitGTK.)
   - Does it have extensions? (Not yet: WebKitGTK is adding support.)
   - Can I import my bookmarks? (Yes, see the list in section 3.)
   - Where are my passwords stored? (In the system keyring.)
   - How do I report a bug?
5. **About:** the revival story, credit to Cédric Bellegarde, ExColo, the
   licence.
6. **Privacy:** what the site itself collects, and the browser facts from section 4.
   Have the owner review this page before it goes live.

## 8. Keeping the site current

- The latest version is in `meson.build` (`version:`) and on the GitHub releases page.
  **0.13.5** (2026-12-29) is the current release. **0.12.6** (2026-12-24) was the Holiday Version. The user agent says Ubuntu only when WebKitGTK itself does. **0.12.5** (2026-12-24) was the Holiday Version before that. **0.12.4** (2026-12-23) was the Holiday Edition. **0.12.3** (2026-12-21) renamed the Flatpak to
  `io.eolie.Eolie`. **0.12.2** (2026-12-21) kept a full bookmarks bar on the screen. **0.12.1** (2026-12-21) was a bugfix for bookmarks and the
  idle address bar. **0.12.0** (2026-12-20) added a bookmarks toolbar, a quieter
  address bar, tab mute and tear-off, optional restore-after-a-kill, opt-in
  statistics, and an update notice in About. The "Release" sections at the top
  of this file are what the site should publish.
- `docs/ROADMAP.md` lists what's done and what's planned. Only "done" items count as
  features.
- `README.md` has the same install steps for testers. Keep the two in step.
