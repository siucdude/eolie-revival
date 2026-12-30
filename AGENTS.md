# AGENTS.md: Eolie Revival

Instructions for any AI coding agent working in this repo (Claude Code, Cursor,
Antigravity/agy, Grok, …) and for humans. Read this file fully before changing code.
If your tool did not load it automatically, read it now.

## What this is

A revival of **Eolie**, an abandoned GNOME web browser by Cédric Bellegarde
(GPL-3.0). It is written in Python with PyGObject. We are porting it from
GTK3/WebKit2 4.x to **GTK4 + libadwaita + WebKitGTK 6.0**. The goal is a
browser the owner can use every day on their Linux desktop.

- Working branch: **`gtk4-migration`**. All current work goes here or on feature
  branches from it. `master` is what testers clone and install (README): move it
  forward (fast-forward only) to `gtk4-migration` once the suite passes and the
  owner has tried the change by hand.
- Repo: `github.com/siucdude/eolie-revival`, **public** since 2026-12-11 (secret
  scanning and push protection on): no secrets,
  personal paths, or screenshots showing personal data (tabs, bookmarks,
  accounts) in commits. Security reports: `SECURITY.md`.
- Local path: `~/code/eolie-revival`. Keep it **out of** OneDrive/Insync and other
  cloud-sync folders, because cloud sync corrupts `.git`.

## Before you start work

Stats and crash reports are there so we learn what people use and ship that,
instead of guessing. Before spending time on a feature, a fix, or a release,
look at both:

- **https://stats.eolie.io** — versions in use, distros, desktops, GTK, WebKit,
  and which features are switched on. One opt-in ping per install per UTC day.
  There is no install id, no locale, and no deb-versus-Flatpak field. A distro
  name does not say which language someone wants, or whether they run the
  `.deb` or the Flatpak.
- **https://errors.eolie.io** — open Bugsink issues. A crash in a version people
  are running comes before a new feature.

Say what those numbers changed about the task. The sample is small. Do not
treat it as a download count.

Dashboard access lives in the stats host notes, not in this repo. Do not copy
passwords into the tree, a commit, or a chat.

If `AGENTS.local.md` exists (git-ignored, the owner's machines), read it too: it
says where the owner's task list is and how to update it.

## Docs map

| File | What it holds |
|---|---|
| `AGENTS.md` (this) | How to work in the repo: setup, run, architecture, rules |
| `docs/ROADMAP.md` | What's left to do, feature status checklist. **Update it as you finish work.** |
| `tools/exercise.py` | Automated feature scenarios against the real app (see "Run") |
| `.github/workflows/flaky.yml`, `tools/flaky.py` | Repeats the scenarios and lists the ones that do not always pass (see "CI") |
| `.github/workflows/sandboxed.yml`, `tools/package_pages.py` | The Flatpak and the snap: build, install, open pages (see "CI") |
| `.github/workflows/ci.yml`, `tools/ci*.sh` | CI on every push, the same run locally in Docker, a short failure report (see "CI") |
| `MAINTAINER_NOTES.md` | Technical log of the GTK4 port: every API change made and every runtime bug fixed, with root causes |
| `packaging/` | `.deb` and Flatpak build scripts, the Flatpak manifest, the RPM spec and the Arch `PKGBUILD` (see "Releases") |
| `docs/PACKAGING.md` | RPM (Fedora, EL 10) and Arch packages: what exists, which distros, what is left |
| `docs/WEBSITE_BRIEF.md` | Brief for whoever builds eolie.io: facts, wording, install steps, assets |
| `.claude/skills/eolie-qa/SKILL.md` | How to test a change: the level, reading results, known traps |
| `docs/superpowers/plans/2026-03-28-gtk4-migration.md` | The original GTK4 migration plan |
| `docs/superpowers/specs/2026-12-14-spaces-design.md` | Spaces design. The site-facing summary is in `docs/WEBSITE_BRIEF.md` |
| `CLAUDE.md`, `GEMINI.md` | Thin pointers to this file for tools that look for those names |

## Environment

Target: Zorin OS 18 / Ubuntu 24.04 base, Python 3.12, GTK 4.14+, libadwaita 1.5+,
WebKitGTK 2.50+ (WebKit 6.0 API), libsoup 3.

```bash
sudo apt install python3-gi python3-gi-cairo python3-cairo python3-bs4 \
  gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-webkit-6.0 gir1.2-soup-3.0 \
  gir1.2-secret-1 gir1.2-graphene-1.0 libglib2.0-bin
```

No pip installs are needed to run. `requirements.txt` lists the same three Python
libraries for anyone using a venv. TLS certificate details come from
`Gio.TlsCertificate` (pyOpenSSL dropped 2026-12-11, for the Flatpak). Firefox Sync was removed (2026-12-11): Mozilla's
login keeps changing (GNOME Web disabled theirs in 2024) and the code relied on
abandoned libraries. Bookmark sync is planned via floccus' XBEL format instead
(`docs/ROADMAP.md`).

## Run

```bash
python3 run_local.py
```

- Runs straight from the source tree: no meson/ninja build, no install.
- `run_local.py` sets `XDG_DATA_DIRS` and `GSETTINGS_SCHEMA_DIR`, and compiles
  `data/glib-2.0/schemas/gschemas.compiled` if it's missing or stale (it is git-ignored).
- The app id is `org.gnome.Eolie.Local`. Its profile is **`~/.local/share/eolie-dev`**
  (bookmarks/history SQLite, cookies, session) plus WebKit data in
  `~/.local/share/org.gnome.Eolie.Local`. It never touches the installed browser's
  profile (`~/.local/share/eolie` + `~/.local/share/org.gnome.Eolie`). Settings
  (GSettings `org.gnome.Eolie`) and saved passwords (libsecret) are still shared.

### Install (the real browser)

```bash
meson setup _build --prefix=$HOME/.local -Dapp-id=org.gnome.Eolie   # once
meson install -C _build                        # after pulling changes
meson test -C _build                           # validates desktop/appdata/schema files
ninja -C _build uninstall                      # remove (profile is kept)
```

Installs `~/.local/bin/eolie`, the Python package in
`~/.local/lib/python3/dist-packages/eolie`, UI/CSS/JS in `~/.local/share/eolie-app`
(**not** `share/eolie`: that is the profile dir), the schema, desktop entry,
metainfo and icons. The meson option `-Dapp-id` defaults to `io.eolie.Eolie` (Flatpak,
snap) and names the desktop file, metainfo, icons and D-Bus name. The `.deb`, RPM, Arch
and source installs pass `org.gnome.Eolie`: WebKit's site data folder has that name, so
without it they would start without their site data. An existing `_build` keeps its id.
A build with another id than `org.gnome.Eolie` adds `provides`/`replaces` for it. Source
file names and the GSettings schema id stay `org.gnome.Eolie`. The installed copy does not change
when you edit the source: reinstall to update it. Needs `meson` and `ninja-build`
(no -dev packages: configure only checks the GI typelibs). Translations from
`po/` are installed as gettext catalogs; `eolie/translations.py` compiles them,
so the build does not need the gettext package. The desktop file and metainfo
are still installed in English. The GNOME Shell search provider
(`-Dsearch-provider=enabled`, still GTK3) is not installed yet.

### Releases and packages

Current release: **0.14.0** (2026-12-31). Phishing warnings, 2FA codes, user scripts, address bar features, and repositories for RPM, Arch and ARM. **0.13.5** (2026-12-29), security fixes on top of 0.13.4. **0.13.4** (2026-12-27). The sidebar tells of a new version, the Flatpak no longer sees the home folder, a sent crash report is marked as sent. **0.13.3** (2026-12-27). Fixes a Flatpak crash on opening a page, and the slow www.wikipedia.org. **0.13.2** (2026-12-27). No empty strip over a page, tidier bookmark library, new store pictures. **0.13.1** (2026-12-26). Eolie asks to save a password again. **0.13.0** (2026-12-26). A sidebar button, floccus XBEL bookmark files, feature switches that take effect, and night mode without a reload. **0.12.6** (2026-12-24), the Holiday Version. The user agent says Ubuntu only when the linked WebKitGTK does. Fedora, Debian, Arch and the Flatpak say Linux. **0.12.5** (2026-12-24), the Holiday Version. Upstream translations, an English dictionary, start on Python 3.15 (Fedora 45), NaN zoom, and the first RPM and Arch packages (limited testing). **0.12.4** (2026-12-23), the Holiday Edition. Fixes EOLIE-2: Accept Risk and Proceed on a certificate warning uses the page's network session. A crash report is saved and sent only if you submit it on the next start. **0.12.3** (2026-12-21): the Flatpak is renamed `io.eolie.Eolie` (the .deb stays `org.gnome.Eolie`); README "Upgrading" moves an old Flatpak profile. **0.12.2** (same day): a full bookmarks bar no longer forces the window wider than the screen; bookmarks that do not fit move onto the chevron. **0.12.1** (2026-12-21): bookmark fixes. The star's editor takes typing and its Delete works, choosing a folder no longer leaves the popover stuck, the library selects on a click, and right-click menus edit or delete a bookmark in the library and on the bar. Also no ghosted "Search" in the idle address bar. **0.12.0** (2026-12-20): a bookmarks toolbar, a quieter address bar, per-tab mute and tear-off, restore-after-a-kill (off by default), opt-in usage statistics and crash reports, and an update notice in About. **0.11.2** (2026-12-18) added a bookmark library and opening a finished download. **0.11.1** (2026-12-14) fixed the space colour check. **0.11.0** (same day) added Spaces. Versions continue upstream's numbering:
upstream ended at 0.9.101, so never go back to 0.9.x (dpkg/Flatpak/AppStream compare
parts as numbers, and 0.9.0.1 < 0.9.101). Releases are tagged `vX.Y.Z` on `master`.

1. Bump `version:` in `meson.build`, `Version:` and `%changelog` in
   `packaging/rpm/eolie.spec`, and `pkgver` in `packaging/arch/PKGBUILD` (set its
   `sha256sums` to `SKIP`, and to the tag tarball's after the tag is pushed), add a `<release>` (newest first) to
   `data/org.gnome.Eolie.appdata.xml.in`, update the file names in `README.md`.
2. Full suite + smoke test, commit, fast-forward `master` and `gtk4-migration`.
3. `git tag -a vX.Y.Z` **before** building: a build from the tag reports the plain
   version; otherwise it is `X.Y.Z+<commit>[-dirty]` (About dialog, user agent).
4. `packaging/build-deb.sh` → `dist/eolie_X.Y.Z_all.deb` (needs only meson and
   dpkg-deb; maintainer `ExColo <hello@eolie.io>`, override with `DEB_MAINTAINER`).
   Check it without root: `apt-get install --simulate ./dist/eolie_X.Y.Z_all.deb`.
   The install command for people is `sudo apt install ./eolie_X.Y.Z_all.deb`.
   `dpkg -i` does not download dependencies, so it can leave the package
   unpacked; `sudo apt install -f` finishes that.
5. `packaging/build-flatpak.sh` → `dist/eolie-X.Y.Z.flatpak`, app id `io.eolie.Eolie`
   (GNOME 51 runtime). The builder runs sandboxed and can't read `/tmp`: build from
   a checkout under `~/code`. Once:
   `flatpak install --user flathub org.flatpak.Builder org.gnome.Sdk//51`. The script
   runs the builder app with `FLATPAK_USER_DIR` (it otherwise looks in its own data
   dir and reports the SDK "not installed") and `--no-documents-portal`.
6. Push the tag. GitHub builds from it the RPMs and the Arch package ("Packages") and
   the ARM Flatpak (`eolie-aarch64-repo`, "Flatpak and snap"): `gh run download` them
   into `dist/`. The next step needs them.
7. `packaging/publish-repos.sh add` signs all repositories on this
   computer, and replaces `dist/eolie-X.Y.Z.flatpak` with one made from the signed
   release: it carries the repository's address and key, so it updates itself.
   `packaging/check-flatpak.sh` must then say `Updates: https://packages.eolie.io/…`.
   **Owner only**: it asks for the passphrase of the signing key, which is on the
   owner's computer and an offline backup, never on the server or GitHub. Settings:
   `~/.config/eolie/repos.conf` (the script's header lists them). The public key is
   `packaging/eolie-packages.asc`. Never replace it: every installed copy trusts
   that key. `packaging/test-repos.sh` tests it all with a throwaway key.
8. `gh release create vX.Y.Z` with the
   `.deb`, `.flatpak`, `.rpm` and `.pkg.tar.zst` files and
   SHA-256 checksums in the notes. A fixed release gets a new version, never
   replaced files: apt won't reinstall the same version.
9. `packaging/publish-repos.sh upload` (owner only) sends the repositories to
   https://packages.eolie.io.

Testing the Flatpak: `packaging/check-flatpak.sh dist/eolie-X.Y.Z.flatpak` runs it
from a throwaway place. Never use `flatpak uninstall --delete-data` on
`io.eolie.Eolie`: the owner has it installed, with a real profile. Inside the sandbox
`~/.var/app` shows only the app's own folder, and libsecret stores passwords in
`data/keyrings` with a key the Secret portal keeps per app id: a renamed Flatpak
can't move its own profile or read the old passwords (README "Upgrading" steps).

RPM, Arch and ARM repositories are part of every release since 0.14.0
(`docs/PACKAGING.md`).

**Flathub (owner only):** Flathub's generative AI policy
(docs.flathub.org/docs/for-app-authors/requirements#generative-ai-policy) bans
AI-written or AI-assisted Flathub manifests, even disclosed, and AI-written
submission PRs, commit messages, descriptions, comments and review replies. Agents
must not write or edit the Flathub manifest or that text, nor hand over manifest
snippets, permission lists or hashes. `packaging/flatpak/` builds the GitHub
release only and must not be copied into the Flathub submission. App code,
metainfo and docs are fine, and the owner discloses them.

**Don't start the app under `dbus-run-session` on the owner's desktop**: on
2026-12-11 the owner's `/run/user/1000/doc` document-portal mount was gone right
after such a run (on 2026-12-12 also after a `--headless` suite run on another laptop), which stops every Flatpak app from starting
(`bwrap: Can't find source path /run/user/1000/doc/...`). Fix:
`systemctl --user restart xdg-document-portal.service` (ask the owner first).
On a desktop, run headless checks with `tools/ci-docker.sh` instead (see "CI").

Branding (owner's decisions, 0.10.x): tagline **"The web, on a lighter breeze."**
(shown under the name in About: `Adw.AboutDialog` developer-name), maintained by
**ExColo**, website **https://eolie.io**, contact **hello@eolie.io**. GitHub
stays the source and issue tracker. Cédric Bellegarde stays credited as original
author. Default user agent is this process's WebKitGTK agent plus
`Eolie/<version>` (`define.py` `default_user_agent()`), so sites can count
Eolie. Ubuntu shows up only when that WebKit was built with Ubuntu branding.
Debian, Fedora, Arch and the Flatpak's runtime say `Linux`, and the CPU
token is the one WebKit already reports. Opt-in telemetry is separate and stays off until the person turns it on.

### Testing: which level, when

One command, no AI tokens, only failures printed. The skill
`.claude/skills/eolie-qa/SKILL.md` has the steps and the known traps: read it
before testing, whatever tool you are.

| When | Run |
|---|---|
| After every change | `python3 tools/qa.py` (scenarios for the changed files, about 1 min) |
| Before a pull request that touches shared code | `python3 tools/qa.py full` (about 3 min) |
| Pull request | CI runs the full suite on both Ubuntu versions. Read `tools/ci-report.sh` |
| Every night | `flaky.yml`: 12 runs per version, and pictures against the last release |
| Release | Full suite, `packages.yml` on the tag, `packaging/check-flatpak.sh dist/*.flatpak`, and `packaging/snap/check.sh` with the snap installed |

A new `eolie/` file runs the full suite until it is in `AREAS` in `tools/qa.py`.

### Smoke test (the app as a person starts it)

```bash
timeout 20 python3 run_local.py; echo "exit $?"
```

`exit 124` means it ran for 20 s and was killed by timeout. That's **good**. Any
Python traceback, `AttributeError`, `Gtk-CRITICAL`, or a core dump is a failure.

### Feature scenarios: `tools/exercise.py`

```bash
python3 tools/exercise.py              # all scenarios (~2-3 min; needs a display)
python3 tools/exercise.py tabs download # only scenarios whose name contains these
EXERCISE_VERBOSE=1 python3 tools/exercise.py busy   # show idle callback counts
EXERCISE_SHOTS=/tmp/shots python3 tools/exercise.py uribar  # shot(widget, name) PNGs
python3 tools/exercise.py --headless   # private headless mutter, real key presses (CI, containers)
python3 tools/gtk4_audit.py            # GTK3 leftovers; sections 1-4 and 6-10 must report 0
```

On a desktop, use `tools/ci-docker.sh` (see "CI" below) for `--headless`: it runs
the same thing in a container, away from your session bus and document portal.

`--headless` runs everything inside `dbus-run-session mutter --headless`; nothing
appears on screen, and `keys("text", Gdk.KEY_Return)` sends **real** key presses
through mutter's RemoteDesktop. `click()` is the pointer helper: it moves a real
pointer through Mutter RemoteDesktop and a ScreenCast stream. Use `--headless`
for anything keyboard- or pointer-related: emitting `key-pressed` on a controller
skips the widgets that see the key first (Gtk.Text eats Enter, arrows), which hid
a dead address bar. Without `--headless`, real-key and real-pointer scenarios
report SKIP.

Non-GNOME desktops (e.g. Pop!_OS 26.04 / COSMIC) usually have no `mutter`: run
without `--headless`. Test windows then open on the real desktop for ~3 minutes
(throwaway profile, don't type into them), and the 3 real-key scenarios SKIP.
That run uses the real compositor, so it catches desktop-specific bugs; it also
showed fixed waits are fragile there (poll with `wait_for` instead).

For layout bugs, look before guessing: `EXERCISE_SHOTS=<dir>` saves PNGs of the
widgets scenarios pass to `shot()` (only the widget, not the screen).
`settings_subpages` shoots the General page and every sub-page.

Desktop differences found so far:
- Only GNOME ships `org.gnome.settings-daemon.*` schemas. `Gio.Settings.new()` on
  a missing schema **aborts the process** (C-level, try/except can't catch it):
  look it up with `Gio.SettingsSchemaSource.get_default().lookup(id, True)` first.
  `run_local.py` hides this (it adds `data/glib-2.0/schemas`, which carries a copy).
- COSMIC reads icon folders at session start. If the first install created
  `~/.local/share/icons`, the app icon is missing until a full logout or restart
  (not a lock/unlock). Check `journalctl --user -b | grep cosmic-session.target` before
  concluding a re-login didn't help.

GTK3 → GTK4 traps found in this port (audit section 9 compares the `.ui` files
with upstream's, from `~/code/eolie-archive/eolie-master.zip`):
- A `.ui` widget without `visible` was **hidden** in GTK3 and is **shown** in GTK4.
  Code written for GTK3 then reads "visible" wrongly (JS prompt entry).
- Key controllers on entries need `Gtk.PropagationPhase.CAPTURE` (GTK3
  `key-press-event` ran before the entry's own handling).
- `Gtk.Switch.set_state()` only lights the track; use `set_active()`.
- `can-focus=False` on a container blocks the keyboard for **all its children**
  in GTK4 (GTK3: only the container). Glade put it on every container, which
  left text fields that ignore typing. Audit section 10 catches it.
- `Gtk.Window.get_default_size()` is the *unmaximized* size, not the current one.
- WebKit 6 script dialogs handled asynchronously need `dialog.close()`.

Harness rules learned the hard way: dialogs' buttons map after the dialog itself
(click only mapped buttons; `close_dialog()` waits for `closed`); `load()` waits
for that load's `FINISHED` (Eolie focuses the page right after); popovers opened
without real input need `set_autohide(False)` in tests (Wayland drops the grab). Answer an
`Adw.AlertDialog` with `_answer()`, which presses its button: on libadwaita 1.5
(Ubuntu 24.04) an emitted `response` leaves it open, and it then takes the
keyboard from every later scenario. A flaky scenario can be a real bug: rerun it
in several CI jobs before calling it timing (note 62 was found that way).

It starts the real app under its own app id, with a **throwaway profile** (temp
XDG dirs), in-memory GSettings and a local HTTP test site. It never touches
`~/.local/share/eolie` or opens real apps (`Gtk.UriLauncher` and
`Gtk.FileLauncher` launches are only recorded). It drives features through
the app's own code. A scenario fails on a
failed check, any Python exception, any Eolie `ERROR` log line, or a GLib
callback re-running >50 times in 2 idle seconds. Exit code 0 means all clean.
A hang dumps every thread's stack after `EXERCISE_TIMEOUT` seconds (default 180).

### CI: GitHub Actions and `tools/ci-docker.sh`

Exit code 139 after every scenario passed is mutter's crash, not Eolie's (note 100): a crash
of Eolie gives exit 1 and "Mutter terminated with a failure".

Every pull request, and every push to `gtk4-migration`, runs
`.github/workflows/ci.yml`: compile + `meson test`, the GTK4 audit, and every
scenario with `--headless` (real keys and pointer, nothing skips), in clean
`ubuntu:24.04` and `ubuntu:26.04` containers, as a normal user. Both must pass.
A change to only text files skips it. A branch with no pull request has no CI. A
scenario that fails and then passes is listed as FLAKY and does not fail the
run. The run's
summary page lists only what did not pass; widget screenshots are in its
`screenshots-*` artifact. `tools/ci-report.sh [run-id]` prints only what did not
pass in each job (latest run of the current branch by default): read that, not
the full logs (`gh run view --log` prints nothing with Ubuntu's gh 2.45).

```bash
tools/ci-docker.sh                       # what CI runs, locally (~3 min; first run builds an image)
tools/ci-docker.sh suite address_bar     # only some scenarios
tools/ci-docker.sh static                # compile + meson validation only (seconds)
CI_IMAGE=ubuntu:26.04 tools/ci-docker.sh # newer GTK/WebKit (Pop!_OS 26.04-like)
docker rmi eolie-ci:ubuntu-24.04         # after changing the package list in tools/ci.sh
```

**Nightly:** `.github/workflows/flaky.yml` runs every scenario 12 times on both
Ubuntu versions and lists the ones that do not always pass on the run's summary
page. It also compares pictures of Eolie's widgets with the last release: look
at them before a release, they never fail the run. By hand:

```bash
gh workflow run flaky.yml -f scenarios="spaces tls" -f runs=5
python3 tools/flaky.py --runs 10 spaces   # on your desktop, one run at a time
```

Look for a bug before making a flaky scenario more patient: `spaces_move_pin`
was one (note 80). Do not run several desktop runs at once: covered windows are
not drawn, and dialogs then never open or close.

`tools/ci.sh` holds the steps and the package list; both the workflow and
`ci-docker.sh` call it, so they cannot drift apart. The containers have no GPU
(software rendering), no GNOME settings-daemon schemas (like COSMIC), and WebKit
runs unsandboxed (Docker blocks bubblewrap's namespaces; only the local test
site is loaded). They are slower than a desktop: wait with `wait_for()`, never
fixed sleeps.

`.github/workflows/sandboxed.yml` builds the Flatpak and the snap, installs them
and opens pages in the real app (`tools/package_pages.py`), because both bring a
WebKitGTK that the Ubuntu runs never see. 10 pages when the packaging changes and
on a release tag, 100 every night. The snap's WebKitGTK and GNOME come from other
snaps that update by themselves, so a nightly run can fail without a change here:
the run's summary lists their versions. It also runs `packaging/snap/check.sh`
(settings, passwords, video decoders). Nothing is uploaded to a store.

Workflow for a bug: **add or extend a scenario that fails first**, then fix,
then rerun the whole suite. The scenarios call code, not real mouse clicks, so
still click the touched feature by hand in `python3 run_local.py` before calling
it done (`docs/ROADMAP.md` uses 🤖 vs ✅ for exactly this).

## Architecture (eolie/, ~110 modules, ~22k lines)

| Area | Files | Notes |
|---|---|---|
| App entry/singleton | `application.py`, `define.py` (`App()`), `settings.py` | `Application(Gtk.Application)`; `App()` returns the global instance everywhere |
| Windows | `window.py`, `window_state.py` | `Window(Adw.ApplicationWindow)` |
| Per-window content | `container*.py` | `Container(Gtk.Paned)`: webview stack, sidebar, overlay, expose (tab overview), reading mode. `SettingsContainer` (`container_settings.py`) shows `SettingsView` in the expose stack, beside the pages and the overview, not a dialog |
| Web views | `webview.py` + `webview_*.py` mixins | `WebViewMeta` combines navigation, signals, JS, menus, artwork, errors, credentials, night mode, state |
| WebKit session | `context.py` | URI schemes (`internal:`, `populars:`), cookies, downloads, favicons |
| Spaces | `spaces.py` | Named projects, one shown per window. Each space has its own `WebKit.NetworkSession` (cookies, storage, cache). Default (`"default"`) stays on `NetworkSession.get_default()` and `cookies_default.db`. Other spaces store data in `EOLIE_DATA_PATH/spaces/<id>` and cache in `EOLIE_CACHE_PATH/spaces/<id>`. History and bookmarks stay shared. Reach a session with `App().spaces.network_session(window.space)` or `webview.get_network_session()`, not `NetworkSession.get_default()`, except for the Default space. Scenarios: `s_spaces_store`, `s_spaces_logins`, `s_spaces_old_session`, `s_spaces_restore`, `s_spaces_switch`, `s_spaces_ui`, `s_spaces_move_pin`, and the space half of `s_clear_data`. |
| Content blocking | `content_blocker*.py` | Ads/images/media/popups/scripts via WebKit `UserContentFilterStore` |
| Phishing | `phishing.py`, `tools/phishing_list.py` | A list from packages.eolie.io, once a day, checked on this computer. The script makes it on the server. The exercise app never downloads |
| Telemetry | `telemetry.py` | Opt-in daily ping. Crash reports are saved and shown on the next start, and sent only if the person submits them. The exercise app never sends. Off until the person turns it on |
| Update check | `update_check.py` | Once a day, a release build asks GitHub for the latest release. About links a newer tag. Exercise and `+commit` versions do not ask. Nothing is downloaded |
| Storage | `database_*.py`, `sqlcursor.py`, `helper_passwords.py` | SQLite (bookmarks/history/settings), libsecret for passwords |
| Sidebar | `sites_manager.py`, `sites_manager_child.py`, `widget_space_card.py`, `widget_space_switcher.py`, `widget_sidebar_footer.py`, `widget_download_button.py`, `popover_history.py`, `widget_space_badge.py` | `SitesManager` column: update notice, `SpaceCard` (the switcher and "+"), one row per site, `SidebarFooter` (history, downloads, closed pages, settings). `SpaceBadge` in the header only while the sidebar is hidden |
| Settings | `settings_view.py`, `container_settings.py`, `settings_search.py`, `data/SettingsView.ui` | `SettingsView` is the expose stack's `settings` child, beside the pages and the overview. Nine categories and a search (`SettingEntry`, `find_settings` in `settings_search.py`). Created when settings open and disposed when they close. Not `SettingsDialog` |
| UI | `toolbar*.py`, `popover_*.py`, `dialog_*.py`, `menu_*.py`, `widget_*.py`, `pages_manager_*.py`, `sites_manager*.py` | Many load GtkBuilder `.ui` files from `data/` |
| User scripts | `user_script.py` (header, site rules), `user_scripts.py` (list, `user_scripts.db`), `webview_user_scripts.py` + `data/javascript/UserScript.js` (on the page), `user_script_install.py` (the question, downloads), `dialog_user_scripts.py`, `menu_user_scripts.py` | A page gets the scripts in `decide-policy`, before it is loaded. Python answers only what a script's `@grant` names. Never call them extensions. Notes 96, 97 |
| Night mode CSS | `css_*.py`, `webview_night_mode.py` | A small CSS parser that rewrites page colours |
| Assets | `data/*.ui`, `data/*.css`, `data/javascript/*.js`, `data/Readability*.js` | Loaded **from disk**, not GResource (see below) |

### Resources load from disk, not GResource

The original app compiled `data/` into a `.gresource`. That step is bypassed:

- `utils.get_resource_path("/org/gnome/Eolie/Foo.ui")` maps to `<data dir>/Foo.ui`:
  `data/` for source runs, the launcher's pkgdatadir (`share/eolie-app`) when
  installed (`Application.__init__` calls `utils.set_data_dir()`). Never build
  paths relative to `__file__` for data files.
- `builder.add_from_file(get_resource_path(...))`, not `add_from_resource`
- `webview.run_javascript_from_gresource()` reads JS from `data/`

New UI or JS files go in `data/`, are referenced the same way, **and must be
added to the `install_data()` list in `data/meson.build`**, or the installed app
won't find them.

## GTK4 / WebKit 6 porting rules (the bugs we keep hitting)

When you touch old code, convert these. `MAINTAINER_NOTES.md` has the full list
and the reasoning behind each.

- `widget.destroy()` exists **only on `Gtk.Window`**. To remove any other widget
  use **`utils.remove_widget(widget)`** or the container's own `remove()`.
  **Never bare `unparent()` on a ListBox/FlowBox/Box/Stack/Overlay child**: the
  container keeps returning the stale child (closed tabs stayed in the sidebar).
  `unparent()` is only right for popovers. To also fire `destroy` listeners
  (GTK3 destroy semantics), remove the widget, then call `widget.run_dispose()`
  (see `close_webview`).
- **`GLib.idle_add`/`timeout_add` re-run a callback while it returns a truthy
  value.** Many GTK4 methods now return bool (`grab_focus()` → True), so
  `GLib.idle_add(widget.grab_focus)` loops forever. Wrap them:
  `GLib.idle_add(lambda: widget.grab_focus() and False)`. `remove_widget`
  returns False and is safe to schedule.
- `Gtk.Widget.forall()` is gone. Use `utils.widget_forall(widget, cb)`.
- `Gtk.Image.get_icon_name()` returns a `str`, not GTK3's `(name, size)`, so
  `get_icon_name()[0]` silently compares one letter. Buttons carry their own
  `icon-name` (`button.get/set_icon_name`).
- `Gtk.Overlay` children: `remove_overlay()`, there is no `Overlay.remove()`.
- `Gtk.show_uri_on_window`, `Gtk.get_current_event_time` are gone. Use
  `utils.open_uri(window, uri_or_path)`. A local path or `file:` URI goes
  through `Gtk.FileLauncher`. `Gtk.UriLauncher` uses the OpenURI portal,
  which refuses the `file` scheme, so a download or its folder never opens.
  `mailto:` and `https:` stay on `Gtk.UriLauncher`.
- `StyleContext.get_color(state)` is gone. Use `widget.get_color()` (GTK 4.10+).
- GTK CSS wants a `;` before `}`, or it logs a theme parser warning.
- `get_toplevel()` → `get_root()`. `add()` → `append()` / `set_child()`.
- GTK3 event signals (`button-press-event`, `key-press-event`, …) → event
  controllers (`Gtk.GestureClick`, `Gtk.EventControllerKey`, …) via `add_controller()`.
- No blocking `dialog.run()`. Use `present()` plus a response callback.
- `Gtk.Popover.new()` + `set_parent()`. Dispose of popovers with `unparent()`.
- `ScrolledWindow` doesn't auto-wrap in a `Viewport`. Wrap non-scrollable children explicitly.
- `query-tooltip` handlers must set text on the `Gtk.Tooltip` argument and return
  a bool, never call `set_tooltip_*` (that causes infinite recursion).
- `Adw.HeaderBar` is final, so it can't be subclassed. Wrap it (see `toolbar.py`).
- **WebKit 6:** most `WebKit.WebContext` data APIs moved to `WebKit.NetworkSession`:
  website data manager, cookie manager, `download_uri`, TLS policy, proxy.
  `WebContext.get_default()` plus those calls is a bug. Get the session from the
  webview (`webview.get_network_session()`) or from the window's space
  (`App().spaces.network_session(window.space)`). `NetworkSession.get_default()`
  is only the Default space. A non-default space has its own session.
- **WebKit 6:** downloads: `download-started` is on `NetworkSession` (and private
  tabs have their *own* ephemeral session: connect per session, see `context.py`).
  `Download.set_destination()` takes an **absolute path**, and `get_destination()`
  returns a path, not a `file://` URI.
- **WebKit 6:** `get_favicon()` and snapshots return a `Gdk.Texture`. Convert with
  `utils.texture_to_surface()` before drawing with cairo. Favicons are **off** by
  default: enabled on the session's `WebsiteDataManager` in `context.py`.
- **WebKit 6:** a view related to another (new tab from a link) is created with
  `WebKit.WebView(related_view=related)`. It shares the WebContext (Eolie's URI
  schemes, spell settings) and network session. `webview.get_context()`, not
  `get_web_context()`.
- **WebKit 6:** content filters: compiling an empty rule list fails ("Empty
  extension"), and `NOT_FOUND` on first load is normal (the filter gets built).
- **WebKit 6:** `is-web-process-responsive` turns false only after WebKit delivers
  real input (click, key) to a stuck page. A script call doesn't start that check,
  so a page that hangs untouched stays "responsive". Eolie's own check is
  `container.webview_stuck(webview)` (`container_responsive.py`). Never wait for a
  page's script answer without a timeout.
- **WebKit 6:** `run_javascript` is gone. `webview.py` provides a compatibility
  `run_javascript()` wrapper over `evaluate_javascript`: use it, don't add new direct calls.
- **WebKit 6:** the `create` signal handler must return `None` and open the tab
  manually (see Bug 1 in `MAINTAINER_NOTES.md`). Returning a WebView aborts the process.
- Guards like `if hasattr(context, "...")` often hide a feature that silently
  does nothing on WebKit 6. Treat them as TODOs, not fixes.
- GTK3-only libs (`GtkSpell 3.0`, `Unity 7.0`) can't load next to GTK4. GtkSpell
  is removed: spell-check languages come from Hunspell files (`menu_languages.py`),
  and WebKit does the checking. `Unity` is still behind a try/except.
- A bare `except: pass` around ported code usually hides an API that no longer
  exists. Replace it with a real check, or let the scenario suite catch it.

Before writing code against an API, check the current GTK4 / libadwaita /
WebKitGTK 6 docs (docs.gtk.org, gnome.pages.gitlab.gnome.org/libadwaita,
webkitgtk.org/reference/webkitgtk/stable). Don't trust memories of GTK3 or WebKit2.

## Code style

- Follow the existing style: 4 spaces, docstrings with `@param … as type` /
  `@return`, private members as `self.__name`, mixins for webview behaviour.
- Use raw strings for regexes (`r"..."`).
- Keep changes focused. Don't reformat files you aren't otherwise changing.
- Log with `eolie.logger.Logger`, not `print`.

## Git workflow

- Branch from `gtk4-migration`: `fix/<thing>` or `feat/<thing>`. Merge back when
  the smoke test passes and the feature works by hand.
- Small commits with conventional prefixes (`fix:`, `feat:`, `docs:`, `refactor:`).
  Push often: GitHub is the backup.
- After fixing a runtime bug, add a short entry to `MAINTAINER_NOTES.md` §4
  (symptom, root cause, file, fix). After finishing a roadmap item, tick it in `docs/ROADMAP.md`.
- Merge pull requests locally (`git merge --no-ff`, then push). GitHub's merge button
  and `gh pr merge` write the account's own address into the merge commit.
- Commit email is **hello@eolie.io** (the history was rewritten to it on 2026-12-11
  before going public). Set it per clone: `git config user.email hello@eolie.io`.
  Never commit with a personal address.

## Working with several AI tools

- **One agent edits a working tree at a time.** Two agents writing the same files
  at once (for example Cursor and Claude Code both in `~/code/eolie-revival`)
  overwrite each other. To run in parallel, give each agent its own git worktree
  and branch:
  `git worktree add ../eolie-revival-<task> -b fix/<task> gtk4-migration`.
- Commit or stash before handing the repo to another tool, so each tool starts from a clean tree.
- Research-only tools (web search, docs lookup) can run any time. Paste their
  conclusions into an issue, `docs/ROADMAP.md`, or the prompt, not into code directly.
- Every tool follows this file. If you learn something every agent should know,
  add it **here**, not in a tool-specific file.
- Never commit secrets, `~/.local/share/eolie` data, or `.claude/settings.local.json`.
