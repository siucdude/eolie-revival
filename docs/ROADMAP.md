# Roadmap

Goal: make Eolie Revival a browser the owner can use every day on their Linux
desktop (Zorin OS 18 / Ubuntu 24.04, WebKitGTK 6.0). Also tested on Pop!_OS 26.04
(COSMIC desktop, GTK 4.22, WebKitGTK 2.52) since 2026-12-11.

Released: **0.13.5** (2026-12-29): security fixes only (clipboard, certificates, downloads, other apps, saved logins). **0.13.4** (2026-12-27): the new-version notice in the sidebar, a Flatpak without the home folder, crash reports asked about once. **0.13.3** (2026-12-27): a Flatpak crash on opening a page, the slow www.wikipedia.org. **0.13.2** (2026-12-27): the strip over a page, the bookmark library, store pictures. **0.13.1** (2026-12-26): the save-password question. **0.13.0** (2026-12-26): the sidebar button, floccus XBEL files, feature switches that take effect, night mode without a reload. Before that, **0.12.6** (2026-12-24), the Holiday Version. The user agent follows WebKitGTK (`user_agent`): Ubuntu only when that library says Ubuntu. Before that, **0.12.5** (2026-12-24), the Holiday Version. Upstream translations
(`translations`), an English dictionary (`bundled_dictionary`), start on Python
3.15 (Fedora 45), the NaN zoom fallback (`zoom`), and the first RPM and Arch
packages, with limited testing. Hand-try the first two on Monday 2026-12-28. Do
not mark them ✅ before that.

Before that: **0.12.4** (2026-12-23), the Holiday Edition. Fixes EOLIE-2:
Accept Risk and Proceed on a certificate warning crashed, and Eolie now
allows that certificate on the page's network session (`accept_tls`). A crash report is saved
and shown on the next start, and sent only if you submit it (`crash_report`).
A page that stops responding shows a bar and can still be closed; that fix
landed after 0.12.3 and ships here. **0.12.3** (2026-12-21) renamed the Flatpak
to `io.eolie.Eolie`. Before that, **0.12.2** (2026-12-21), a bugfix. A full bookmarks bar no longer
forces the window wider than the screen; the rest sit on the chevron. Before
that, **0.12.1** (2026-12-21), a bugfix. The bookmark star's editor
takes typing and its Delete works (error report EOLIE-1), choosing a folder no
longer leaves the popover stuck open, the library selects on a click, and
right-click menus open, edit or delete a bookmark in the library and on the bar.
The idle address bar no longer shows a ghosted "Search". Tried by hand the same
day. Before that, **0.12.0** (2026-12-20). A bookmarks toolbar, a quieter address bar,
per-tab mute and dragging a tab into a new window, restore-after-a-kill (off
by default), opt-in usage statistics, and an update notice in About. Exercise
verified the same day. Not clicked through by hand. Before that, **0.11.2**
(2026-12-18): a bookmark library, and opening a finished download or its folder.
**0.11.1** (2026-12-14), a bugfix. Choosing a space colour shows a check
on that swatch. Tried by hand the same day. Before that, **0.11.0** (2026-12-14),
a feature release: Spaces keep work and personal apart, each with its own logins.
Before that, **0.10.0** (2026-12-11), the first
release of the revival, then **0.10.1** (tagline under the name in About); **0.10.2**
(2026-12-12): popular-pages start page no longer blank (issue #1). `.deb` and Flatpak
attached to the GitHub releases.
Build steps are in `AGENTS.md` → "Releases and packages". Also in 0.10.x: TLS details from
`Gio.TlsCertificate` (pyOpenSSL dropped), `Eolie/<version>` in the user agent,
eolie.io as website, ExColo as maintainer, COSMIC validated (app icon needs one
full logout after the first install).

Earlier (2026-12-11, evening, Pop!_OS 26.04 / COSMIC): full `tools/exercise.py` suite
passes on the real COSMIC desktop (51 pass, 3 keyboard scenarios skip: COSMIC has no
mutter for `--headless`), with no GTK warnings. Fixed that session: installed app
crashed at start on non-GNOME desktops (night-light schema), cleared history still
suggested in the address bar, Settings sub-pages laid out side by side with two back
buttons. Firefox Sync removed. See "Open from the 2026-12-11 session" below.

Status as of 2026-12-20: the GTK4/libadwaita/WebKit 6 port launches and browses.
Spaces (named projects, each with its own logins) are in `tools/exercise.py`
along with the rest of the suite. Nothing in this list has been clicked through
by hand yet unless a row says ✅.

Keep this file current: tick items when they're done, and add what you find.
Status values: ✅ verified by hand · 🤖 passes its `tools/exercise.py` scenario,
not yet clicked by hand · ⚠️ partly works / warnings · ❌ broken · ❓ untested · ➖ removed

## Next, in this order (2026-12-30)

1. Release 0.14.0 on 2026-12-31: what is under "Planned for 0.14.0", the three
   address bar features, the Spaces page and the single quit question, and the
   repositories for RPM, Arch and ARM.
2. 0.15.0: the new sidebar and settings page, and bookmark sync over WebDAV. Then the
   texts added since 0.9.101 in more languages.
3. March 2027: read what the new WebKitGTK does for extensions.

A crash in a version people are running goes before all of it. Flathub waits for its
reviewer (see Tier 2).

## 2027 proposal (for review, not decided)

Written 2026-12-24, after the Holiday Version (0.12.6) and the first wave of
press. This is a proposal for the owner to mark up over the holidays. Nothing
below is scheduled until that review.

Where things stand: the GTK 4 port browses, Spaces and bookmarks are in, and
packages exist for Debian-family, Fedora, EL 10, Arch and Flatpak. Almost
every feature is still 🤖, not clicked through by hand. The press is ahead of
the daily-use list.

What the articles actually say. Two pieces were written from the project, and
the rest repeat them:

- [OMG! Ubuntu](https://www.omgubuntu.co.uk/2026/12/eolie-web-browser-is-back-from-the-dead-thanks-to-ai),
  Joey Sneddon, 23 December. He tried it briefly, called it functional, and
  told readers the README already says not to make it a default. The headline
  is the AI port. He notes Firefox Sync is gone, and that Flathub still
  carries the 2021 build.
- [Linuxiac](https://linuxiac.com/eolie-web-browser-for-gnome-returns-after-five-years/),
  Bobby Borisov, 23 December. The calmer write-up: GTK 4, Spaces, still in
  testing. This is the one copied into Chinese.
- The same day, an OpenNet-style note was rewritten across Russian, German,
  Spanish and Chinese tech sites (ProHoster, PCNews, Playground, TGLand,
  unixforum, and others). Those pieces add the gaps: no WebExtensions and no
  date for them, Flathub still on 0.9.101, and (in the copies that predate
  0.12.5) no dictionaries in the Flatpak.
- LXer carried the OMG piece and had no comments. A large Linux account on X
  posted the 0.12 summary on 24 December. GitHub has one issue, closed in
  0.10.2. There is no review thread of feature requests yet.

The sample on the day of 0.12.6 was 35 opt-in pings: Fedora 6, CachyOS 1,
openSUSE Leap 1, no Enterprise Linux (`docs/PACKAGING.md`). Small, and enough
to put Fedora and Arch packaging in the first quarter.

The plan below follows that. The first quarter makes the browser the articles
described actually installable and honest. The half year adds the two things
people will miss once they stay: bookmarks that travel, and a way to run
one's own scripts. The year waits on WebKit for real extensions, and keeps
the packages current. It does not try to become Firefox.

### Stays out of all three

Decided already, and the articles do not change them:

- Firefox Sync. Mozilla closed the old login. The replacement is floccus
  bookmarks, below.
- A WebExtensions runtime of our own. GNOME Web's partial one stalled.
- Widevine, so Netflix, Disney+ and Spotify web stay out.
- Client hints. WebKit does not send `Sec-CH-UA`. Checked 2026-12-24.
- macOS, Windows, and a phone.
- An assistant inside the browser. The OMG headline is already "thanks to
  AI". A year of ordinary reliability answers that better than a chatbot.

### Three months, through 31 March 2027

Make it a browser a person can install and keep, and stop the 2021 Flatpak
being what "Eolie" means in the software store.

1. Review this proposal, then do the hand pass that is already booked.
   Dictionary and translations on Monday 28 December (done). After that, the rest
   of the 🤖 list: passwords on the real keyring, ads on a real site,
   YouTube and a podcast, the address-bar suggestions under Wayland, the
   Privacy pages, Enter / Ctrl+F / Alt+E on COSMIC, zoom after changing
   site, and whether sidebar thumbnails show on Pop!_OS 26.04. A failure
   jumps the queue. No new feature while that list is open.
2. Flathub, by the owner, by hand, now being prepared. The
   articles all say the new browser is a GitHub file and the store still
   has 0.9.101. That is the distribution bug. Agents do not write the
   Flathub manifest or the submission text.
3. Try the Fedora RPM and the Arch package on a real desktop. CI only shows
   that they start. If that try is clean, publish COPR and the AUR. Those
   need the owner's accounts. openSUSE Build Service comes after those two,
   because one Leap ping is not a queue of its own.
4. Put the known limits on eolie.io in one short place the next article can
   link: no WebExtensions yet, no Firefox Sync, no Widevine, no client
   hints, spell-check dictionaries come from the system plus the English
   pair we ship. The site already says the browser is in testing. Keep
   that sentence until the hand pass is done.
5. Write the floccus study (lock file, id numbering, encryption) and do not
   read or write a WebDAV file until that note exists.
6. Read the March 2027 WebKitGTK stable notes for a real extension runner.
   Record what they say. Do not start an extension UI on a maybe.

### Six months, through 30 June 2027

Only if the March list is done. These are the gaps the articles name that
we can actually close.

1. Bookmark sync, floccus XBEL on WebDAV. Bookmarks only. History stays on
   the machine. Open tabs wait until this has been used for real.
2. A user-scripts manager: several scripts and styles, each with a site
   match, each able to be switched off. WebKitGTK 2.52 can inject those.
   This is the extension-shaped feature for 2027 if the engine still cannot
   run a Chrome or Firefox package.
3. Translate the strings added since upstream 0.9.101 that a person sees on
   first start, in Settings, and in bookmarks. The 27 old catalogs already
   ship. The press is in more languages than the new UI.
4. The GNOME Shell search provider is still GTK 3. Port it, or remove it
   from the tree. Do not leave it as a promise.
5. Default browser on GNOME, and a written note of what COSMIC does when
   you ask it to use Eolie.
6. If March's WebKitGTK did not grow an extension runner, say so again in
   this file and on the site.

### One year, through 31 December 2027

A maintained browser with a release every time something breaks, not a
second rewrite.

1. The September 2027 WebKitGTK release is the extension decision. If it
   can run a package, build the install, list and permissions UI around
   that API. If it cannot, user scripts remain the answer through the end
   of the year.
2. Open-tab sync only after bookmark sync has survived a season of real
   use. History sync stays unplanned.
3. Every release stays on the `.deb`, the Flatpak, Flathub, COPR and the
   AUR. The articles turned packaging into the product. A release that
   updates GitHub and leaves the stores behind is how people stay on
   0.9.101.
4. The work queue is the owner's daily use and the crash reports people
   choose to send. A new idea waits behind a crash in a version people
   are running.

## Feature status

| Feature | Status | Notes |
|---|---|---|
| Launch, open window, load sites | 🤖 | `startup`, `load_page`. Real app ran 90 s clean |
| Idle CPU | 🤖 | 0.1% after start-up settles (about:blank, 60 s, fresh profile). The first ~30 s after a *first* start cost ~15–35%: the content blocker downloads and compiles EasyList. Endless `grab_focus` loop fixed earlier. `Gtk.EntryCompletion` (deprecated) replaced; under the test harness its hidden TreeView kept the window repainting at 60 fps |
| Tabs: open / close / switch | 🤖 | `tabs`: closed tabs now leave the stack *and* the sidebar |
| `target=_blank` / `window.open` links | 🤖 | `new_tab_link`: new tab shares the opener's WebContext (`related-view`) |
| Back / forward + history menu | 🤖 | `back_forward` |
| History | 🤖 | `history`. `stats_suggestions`: with search suggestions on, the stubbed suggestions are listed. Off, they are not. History rows can still show. Typing in the address bar by hand ❓ |
| Bookmarks: add / edit / remove | ✅ | `bookmarks` (DB + edit widget), `bookmark_star`, `bookmark_star_toolbar`, `bookmark_library_edit`. Star, folder choice, library and bar edit/delete tried by hand 2026-12-21. Import ❓ |
| Bookmarks toolbar | 🤖 | `bookmark_toolbar`. The `toolbar` folder, with an overflow menu and a setting to hide the bar. A full bar used to set the window's minimum width; 0.12.2 keeps that width small and moves the rest onto the chevron |
| Tab mute and tear-off | 🤖 | `tab_mute_tearoff`. Speaker mutes that tab. A drag that ends off the sidebar opens a new window |
| Clipboard kept from pages | ✅ | `page_clipboard`. Copy buttons and Ctrl+V work, a page cannot read it |
| Certificate exceptions | ✅ | `accept_tls`, `accept_tls_one_certificate`, `accept_tls_not_by_page`, `accept_tls_after_another`. One certificate, one site and port |
| Downloads stay closed | ✅ | `download_stays_closed`. Opening them is a switch in Settings, off |
| Question before another app | ✅ | `external_app`, `external_link` |
| Idle address bar | 🤖 | `uribar_layout`, `address_bar_click`, `security_icon`. The row shows the site until you type |
| Copy a page address without tracking | ✅ | `copy_without_tracking`, tried by hand 2026-12-29. Copying the whole address drops known tracking parameters. The page stays on the original address. A partial selection is copied unchanged |
| Paste several links | ✅ | `paste_links`, tried by hand 2026-12-29. Several addresses pasted into the bar, or confirmed with Enter, each open in their own tab. One address is only inserted. An empty new tab is reused for the first. Words with spaces stay a search |
| Escape closes an empty new tab | ✅ | `escape_empty_tab`, tried by hand 2026-12-29. The first Escape clears typed text. A second Escape closes the empty tab when another tab is open. The only tab, and a tab that already has a page, stay open. Find, the page overview, and open suggestions do not close it |
| Restore after a kill | 🤖 | `session_crash`, `stats_session`. Settings → Startup, off by default. Off, a saved file is not opened. On, the saved page loads |
| Page not responding | ✅ | `page_not_responding`, tried by hand 2026-12-21. A stuck page gets a bar with Stop page, then a Reload page. A stuck tab or window still closes. Reported 2026-12-21 on a 2013 MacBook Air (Haswell), where WebKit's page process spins at start: that cause is still open |
| Opt-in telemetry | 🤖 | `telemetry`, `crash_report`. Off until turned on. No pages, titles, searches, or install id. A crash report is saved and asked on the next start; Don't send leaves the file |
| Update check | 🤖 | `update_check`. About links a newer GitHub release. Nothing is downloaded |
| Downloads (normal, private tab, re-download) | 🤖 | `download`, `private_download`, `redownload`. Opening a finished file and the folder button: `downloads_popover` (FileLauncher; the OpenURI portal refuses `file:`) |
| Open files / `mailto:` etc. in other apps | 🤖 | `external_link` (launches are recorded, not performed, in tests) |
| Clear browsing data dialog | 🤖 | `clear_data`: chooser is the window's space, or All spaces. Clearing one space leaves the other's cookies |
| Spaces | 🤖 | `s_spaces_store`, `s_spaces_logins`, `s_spaces_old_session`, `s_spaces_restore`, `s_spaces_switch`, `s_spaces_ui`, `s_spaces_move_pin`. One space per window; separate cookies; move a page; pin per space. A restored window shows the space it was saved on. Create one from the arrow button at the top of the sidebar, or right-click a site → Move to space → New space… (that also moves the site). Creating a space that way was tried by hand on 2026-12-14. The colour picker marks the selected colour with a check; that was tried by hand the same day. The rest of this row is scenario-only. Spaces shipped in 0.11.0, the colour mark in 0.11.1. The stats flag is on only when more than one space exists (`stats_spaces`); the Default space cannot be deleted |
| Favicons | 🤖 | `favicon` |
| Cookies (store + persistent DB) | 🤖 | `cookies`. Cookie *policy* setting ❓ |
| Ad / popup blockers | 🤖 | `content_blockers` compiles the lists. `stats_ads`, `stats_popups` turn each one on and off against a local page (an image, a third-party `window.open`, a listed page). JavaScript blocking is off by default: `stats_scripts` (a third-party script stops, a same-site script runs). Ads on a real site are still a hand check |
| Password save / fill (libsecret) | ✅ | `stats_passwords`, `passwords_offer`, `passwords_fill`: asks to save after a login, also with a password only or without a new page. Not when the login failed or is already saved. The real keyring is still a hand check. Not done: filling a form that the page adds later |
| Reader mode (Readability) | 🤖 | `reader_mode` |
| Night mode | 🤖 | `night_mode` darkens the window. `stats_night`: a page opened while it is on gets the dark background, and turning it off loads a page without that background. `night_mode_keeps_text`: the page on screen changes colour in place, and typed text stays. `night_mode_shared_css`: the next page keeps or drops the last one's stylesheet correctly |
| Find in page | 🤖 | `find_in_page` |
| Settings dialog | 🤖 | `settings_dialog` (opens). 0.14.0 still opens that dialog. The page that replaces it is planned for 0.15.0 and is not in that release |
| Zoom | 🤖 | `zoom`: in/out/default, saved per site, menu label after changing site (NaN on 26.04, #61) |
| Fullscreen | 🤖 | `fullscreen` |
| Spell-check languages | 🤖 | `spell_languages`: lists Hunspell dictionaries. `stats_spell`: the WebKit flag follows the setting, and an installed dictionary is selected (a `C` locale uses `en_US`). Underlining in pages ❓ |
| Audio / video playback | ⚠️ | GStreamer range-check warnings; not tested |
| Client hints | ❌ | A site said: "Client hints aren’t available in this browser. The results above use the UA string." WebKitGTK does not send them. See Hard limits |
| Firefox Sync | ➖ | Removed 2026-12-11 (Mozilla login changes, abandoned `pycrypto`/PyFxA). Replaced by planned floccus bookmark sync |
| Popover warnings | ⚠️ | `Tried to map a grabbing popup with a non-top most parent` when the app opens a popover by itself (download notice, reader button) while another popup is open. Cosmetic so far. Also: the address-bar suggestions popover is a grabbing popup, so Wayland only shows it after real keyboard input; scripted typing gets it dismissed. Check by hand that typing in the address bar shows suggestions and keeps your text |

## Tier 1: daily driver

Done in session 1 (2026-12-10), each fix with a scenario in `tools/exercise.py`:

- [x] Endless `GLib.idle_add(webview.grab_focus)` loop (GTK4 `grab_focus()` returns True)
- [x] Closing tabs (unparent-vs-remove, `Overlay.remove_overlay`, `run_dispose`), plus the same bug in every list/flowbox row removal
- [x] Favicons (enable on the NetworkSession, convert `Gdk.Texture`)
- [x] `get_icon_name()[0]` GTK3 pattern (download cancel/retry, site sync icon)
- [x] Downloads: `set_destination` needs a path; re-download via `NetworkSession`; missing `button_image`
- [x] Private-tab downloads bypassed the download manager; per-tab handler leak
- [x] Clear-data dialog (`NetworkSession` data manager)
- [x] Ad blocker never compiled (dead better.fyi list aborted EasyList; shared mutable default list)
- [x] Content-blocker noise (empty lists, first-run NOT_FOUND)
- [x] Fresh profile skipped pinned/startup pages
- [x] `Gtk.show_uri_on_window` removed: added `utils.open_uri` (`Gtk.FileLauncher` for local files, `Gtk.UriLauncher` otherwise)
- [x] Back/forward history menu (`popover.forall`)
- [x] Spell-check language list (GtkSpell → Hunspell files)
- [x] `target=_blank` tabs used a bare WebContext (`related-view`)
- [x] Night mode / settings crash (`StyleContext.get_color`)
- [x] `SyntaxWarning` regexes, CSS parser warnings

Still to do:

- [x] ✅ **Language dictionary**: Eolie ships `en_US` (SCOWL, see `data/hunspell/COPYING`). Enchant already sees a system dictionary of the same code. Otherwise the pair is linked into Enchant's user directory. The Flatpak has `host-os`, so host dictionaries under `/run/host/usr/share` are linked the same way. Tried by hand 2026-12-28
- [x] ✅ **Translations**: upstream catalogs (27 languages) are in `po/` and installed. A string still in the app translates. Strings added since 0.9.101 stay English. The new sidebar and settings strings are not in the template either, because nothing in the tree updates `po/`. Tried by hand 2026-12-28
- [x] **Hand checks**: the owner reported them all passing on 2026-12-28. A row that still
      says 🤖 was not named one by one
- [x] ✅ Passwords: save and fill a login by hand (real keyring)
- [x] Profile idle CPU: steady state 0.1%; the earlier 6–10% reading was first-start content-blocker work (2026-12-11)
- [x] ✅ Check ad blocking on a real ad-heavy site
- [x] ✅ Audio/video: YouTube, a podcast page; look at the GStreamer warnings
- [ ] Popover "non-top most parent" warnings
- [x] Remaining `hasattr(...)` guards in `context.py` replaced with direct WebKit 6 calls (2026-12-11)

Open from CI (2026-12-15):

- [ ] Zoom after changing site (#61): on Pop!_OS 26.04 by hand, open a site, go to another
      site in the same tab, open the main menu (shows 100 %), zoom in/out
- [ ] Ubuntu 26.04 container only: `WebKitSnapshotError` while taking page thumbnails
      (`save_as_image` / `spaces_move_pin` log it; no GPU there, may be the container).
      Check on Pop!_OS 26.04 whether sidebar thumbnails appear
- [ ] Ubuntu 26.04 container: `fullscreen` failed once (address bar 0% wide), passed in
      the other runs. Make the 26.04 job blocking once it has been reliably green
- [ ] The test profile's start page is https://search.brave.com (from the default settings),
      so scenarios touch the internet. Point the test profile's home page at the local
      test site
- [x] Segfault (exit 139) after all scenarios passed: mutter's, not Eolie's
      (2026-12-28, `MAINTAINER_NOTES.md` #100)
- [ ] The start page can replace an address opened just as the start page arrives. Seen on
      a few GitHub machines only, cause unknown (`MAINTAINER_NOTES.md` #99)

Open from the 2026-12-11 session (Pop!_OS 26.04, COSMIC):

- [x] **App icon missing on COSMIC** (installed to `~/.local`): owner confirmed the icon
      shows after a full session restart, with the stock `meson install` (named icon,
      no `index.theme`, no installer change). The journal showed the earlier
      "re-login" never restarted COSMIC; its first restart was after the reinstall.
      Cause: the first install created `~/.local/share/icons` while COSMIC was
      running, and COSMIC reads icon folders at session start. README tells testers
      to log out fully once
- [x] **Settings → General → Downloads**: "Folder" squeezed to one letter per line by a
      long folder path on the button (owner's screenshot). Button now shows the folder
      name, the row subtitle the full path
- [x] ✅ Settings → Privacy → Passwords / Navigation data: fixed layout, clicked through by hand
- [x] ✅ Keyboard scenarios on COSMIC by hand (they skip there): Enter in the address bar,
      Ctrl+F then F3, Alt+E
- [ ] `tools/gtk4_audit.py` on GTK 4.22: section 4 now lists `GtkShortcutsWindow` &
      co. (deprecated in newer GTK; `AdwShortcutsDialog` replaces it, present in
      libadwaita 1.9 on Pop!_OS 26.04 but not in Ubuntu 24.04's 1.5: needs a fallback) and
      `Calendar.select_day()`. Section 1 flags `UserContentFilterError.quark()`: a
      false positive (it exists), teach the audit

## GTK4 completion (from `tools/gtk4_audit.py`, 2026-12-11)

The first port left GTK3 code that only fails when its feature is used, often
behind `try/except: pass`, or unhooked event handlers (the feature silently does
nothing). Run `python3 tools/gtk4_audit.py` to see what is left.

**A. Broken now (user-visible)** — done 2026-12-11; each has a `tools/exercise.py` scenario
- [x] Address bar: could not type (popover grabbed focus; resized while mapped)
- [x] Self-opening popovers grabbed focus (geolocation, JS dialogs, credentials, TLS, download notice)
- [x] Clicking a row in the address-bar popover did nothing (GTK3 EventBox handler unhooked)
- [x] Images: `Gdk.cairo_surface_create_from_pixbuf` removed; "Save page as image" passed a WebKit 6 texture to a pixbuf call
- [x] File upload on web pages (`run-file-chooser` → `Gtk.FileDialog`)
- [x] Settings fonts (`FontButton` → `FontDialogButton`)
- [x] History calendar (`Calendar.get_date()` is a `GLib.DateTime`; selecting today emits nothing)
- [x] Downloads popover (`size-allocate` crash, "open folder" button unhooked)
- [x] Sidebar drag-and-drop reordering (`DragSource`/`DropTarget`; never worked upstream either)
- [x] Search engines page: bang key check, save on leave (GTK4 emits no `destroy` on removal)
- [x] Search engines configuration layout: GTK4 grid had lost its cell positions, so the list and the form overlapped
- [x] Default user agent is WebKitGTK's standard string (no `Eolie/` token). Presets: Firefox 161, Chrome 159 reduced UA, Safari 27
- [x] Default search engine and home page are Brave Search (`https://search.brave.com`)
- [x] Toolbar Back/Forward: a click does `go_back` / `go_forward` (`Gtk.Button` emits `clicked`; the old gesture never saw it)
- [x] Sites sidebar stays visible when `sidebar-position` is 0 (GTK 4.22 on Pop!_OS collapsed it)
- [x] Settings sub-pages (search engines, notifications, clear data, passwords) used a missing `Gtk.Stack` → `AdwPreferencesWindow` subpages; back buttons had lost their ids
- [x] Right-click menu and address-bar icon handlers had GTK3 signatures (TypeError on every use)
- [x] Password popover Save/Cancel had no ids (did nothing)
- [x] Page menu: Spell checking and Scripts submenus could not open (private `GtkModelButton` + `menu-name`) → `Gio.Menu` with custom widgets
- [x] Find bar: controller bound only on map (crash / stale after page switch)
- [x] Geolocation "remember": called a `show_indicator()` that never existed (upstream bug)
- [x] Silent `except: pass` handlers reviewed (left: optional Unity launcher, legacy password entries)
- [x] About dialog: `Adw.AboutDialog`, revival credits, GitHub links, Troubleshooting info for bug reports
- [x] `tools/gtk4_audit.py` sections 1–3 and 6–8 report 0 (unknown methods/signals, .ui load, unhooked handlers, missing builder ids, handler arity)

**B. Deprecated in GTK4, removed in GTK5** — done 2026-12-11 (audit section 4 reports nothing)
- [x] `get_style_context().add_class/remove_class/has_class` (94 places) → `add_css_class` etc.
- [x] `get_allocated_width/height` → `get_width/height`; StyleContext border/padding/margin lookups
      gone with the address-bar overlay layout (it never ran: `notify::width` does not exist)
- [x] `FileChooserDialog` / `FileChooserNative` → `Gtk.FileDialog` (settings, bookmarks import, save page)
- [x] `FontButton` → `FontDialogButton`; `ComboBoxText` → `DropDown` (settings, page popover)
- [x] `Gtk.Dialog` → `Adw.AlertDialog` (quit/close confirmations) and `Adw.Dialog`
      (user agent, bookmarks import)
- [x] TreeView/ListStore in the user-agent dialog → libadwaita rows; presets updated (were 2017 versions)
- [x] `EntryCompletion` for bookmark tags → own suggestion popover
- [x] Private `GtkModelButton` in the page menu → `Gio.Menu` model
- Kept on purpose: `Gtk.StyleContext.add_provider_for_display` (not deprecated)

Found on the way (also fixed): history retention mixed up enum numbers (upstream bug:
"Forever" deleted history older than a year on quit, "Do not keep" kept everything);
per-site user agent applied only after navigating away; Shift+click "open in popover"
crashed; Chrome bookmarks path was wrong (Brave and Snap Firefox import added);
bookmark `add()` with tags could deadlock.

## Tier 2: installable app (est. 1–2 sessions)

- [x] Meson build restored for GTK4 (2026-12-11): installs launcher, Python package,
      UI/CSS/JS as plain files (`share/eolie-app`, no GResource), schema, desktop
      entry, metainfo, icons; `meson test` validates desktop/appdata/schema.
      Installed to `~/.local` and smoke-tested with a throwaway profile
- [x] Desktop entry + icon (`MimeType` http/https/html, absolute `Exec`, `StartupWMClass`)
- [ ] Set as default browser and use it daily (`xdg-settings set default-web-browser org.gnome.Eolie.desktop`)
- [x] Separate the dev profile from the installed profile: `run_local.py` uses
      `~/.local/share/eolie-dev` and WebKit dir `org.gnome.Eolie.Local`; GSettings
      and libsecret passwords are still shared
- [x] Packages (0.10.0, 2026-12-11): `packaging/build-deb.sh` (`dist/eolie_<v>_all.deb`)
      and `packaging/build-flatpak.sh` (GNOME 51 manifest in `packaging/flatpak/`)
- [ ] Current-distro packages beyond the `.deb`: 🤖 RPM spec (Fedora, EL 10) and
      Arch `PKGBUILD`, built, installed and started by CI (2026-12-24). Left:
      a try by hand, then COPR and AUR. See `docs/PACKAGING.md`
- [x] ✅ Language dictionary: see "Still to do" (Hunspell, including the Flatpak). Tried by hand 2026-12-28
- [x] 🤖 Flatpak renamed `io.eolie.Eolie` (2026-12-21): meson `-Dapp-id`, the `.deb`
      stays `org.gnome.Eolie`. Old bundle → new bundle profile copy tested by hand
      on the real Flatpaks (README "Upgrading")
- [ ] Flathub (owner, by hand): submitted 2026-12-27, reopened by a reviewer 2026-12-28, their
      test build succeeded, waiting for the review. See Flathub's AI policy in
      `AGENTS.md`. Agents may prepare app code, metainfo and docs only
- [x] Website eolie.io (owner): install instructions; the About dialog, metainfo and
      GitHub link to it
- [x] ✅ Translations: see "Still to do". Tried by hand 2026-12-28
- [ ] GNOME Shell search provider (`search-provider/eolie-sp`) still GTK3: port or drop

## Bookmarks

Spec: `docs/superpowers/specs/2026-12-17-bookmark-manager-design.md`

- [x] Bookmark manager, phase 1: Bookmarks in the app menu, Ctrl+B opens a
      library dialog (search, edit, HTML export). Tags stay the sidebar
- [x] Bookmark manager, phase 2: folders (one per bookmark), drag to move,
      Chrome and HTML import keep the tree. Tags stay labels
- [x] **Bookmarks toolbar** 🤖: a bar under the header of the `toolbar` folder's
      links and folders, with an overflow chevron and a setting to hide it
      (`eolie/toolbar_bookmarks.py`, scenario `bookmark_toolbar`)
- [x] ✅ Right-click on a library row or a toolbar link: Open in New Tab, Edit,
      Delete. In the library a click selects and a double-click opens
      (`bookmark_library_menu`, `bookmark_toolbar_menu`)

## Next: hide the sites sidebar

- [x] ✅ **Hide the left sites column** so the page can use the width. The header
      has a panel button at the far left (a window with a column). It stays
      when the column is hidden, and the tooltip says Hide sidebar or Show
      sidebar. F9 is the same switch. The page used to receive that key, so
      it did nothing until the next start. With the column hidden, the tab
      list goes with it. The overview and Ctrl+Tab still switch tabs
      (`hide_sidebar`). Tried by hand 2026-12-25.

## Done in 0.13.4: show a new version in the sidebar

Asked for by the owner on 2026-12-27, after Anytype's notice in its sidebar.
Before, only the About window told of a newer release, and few people open it.

- [x] "Version X.Y.Z is available" at the top of the sites sidebar, above the
  space name. It uses the daily check we had, so there is no extra request. ✅
- [x] A click opens the release notes in a new page. Nothing is downloaded or
  installed by Eolie. ✅
- [x] It can be closed, and stays closed until the next version. The narrow
  sidebar has no room for a close button: there the click closes it too. ✅
- [x] With the sidebar hidden, a dot on the sidebar button instead. ✅
- [x] No notice in Snap Store and Flathub copies, in About neither: the store
  updates those, and may get a version later than GitHub. ✅

## Planned for 0.14.0

- [x] ✅ **2FA codes in the password manager** (TOTP), tried by hand 2026-12-30. Paste the setup key or scan its
  QR code. A code is filled on a click, only on the login's own site, and the key
  stays in the system keyring.
- [x] ✅ **New phishing protection**, tried by hand 2026-12-30, in place of the 2021
  list removed in 0.13.5: a
  list that is updated daily and checked on the computer, and a warning page
  (`phishing_builder`, `phishing_list`, `phishing_update`, `phishing_warning`,
  `phishing_setting`). Settings says how old the list is.
- [ ] **Before 0.14.0:** run `tools/phishing_list.py` every day on
  packages.eolie.io (`docs/PACKAGING.md`). Without it Eolie has no list.
- [ ] **User scripts**: on `gtk4-migration`, not in 0.13.5. Needs a review by a
  person first.

## Planned for 0.15.0

Not in 0.14.0. Not tried by hand. 🤖 means the scenarios named on that line passed on this desktop. `sidebar_menu` and `spaces_ui` skip here (real pointer). `spaces_switch` skips here (real keyboard). Nobody has clicked through it.

- [x] 🤖 **One line per site** (`sidebar_rows`, and `sites_sidebar`, `sidebar_reorder`, `tab_mute_tearoff`, `hide_sidebar`). Icon, name and page count on one line. The close button follows the pointer and is absent at 50 px. A long name is cut, and the tooltip keeps the port.
- [x] 🤖 **Space card** (`space_card`, with `spaces_last_page`, `spaces_move_pin`). Colour, name, page count and "+" for a new page in this space. Narrow: the square and "+" only. The header badge stays hidden while the sidebar is shown, and still only from the second space.
- [x] 🤖 **Bottom row** (`sidebar_footer`, `sidebar_downloads`, `history_popover`, `download`, `downloads_popover`, `private_download`). History, downloads, closed pages and settings. Downloads leave the header while the sidebar is shown, and the header button returns when it is hidden. At 50 px the row is a column.
- [x] 🤖 **Settings in the page** (`settings_in_page`, `settings_dialog`). The gear, the menu and Ctrl+, open `SettingsView` where the page was. The sidebar stays. Escape, Ctrl+W, a site, a new page, another space, the overview or an address leave it, and the page behind is not reloaded.
- [x] 🤖 **Nine categories** (`settings_categories`, `settings_live`, `settings_fonts`, `settings_dropdowns`, `settings_subpages`, `settings_page`, `settings_choosers`). General, Appearance, Start page, Tabs & Sidebar, Search, Privacy, Passwords, Websites, About. No Sync row. Phishing stays under Tracking. Below 600 px the list is its own page, with a back button. A switch moved from the menu, F9 or another window follows in both.
- [x] 🤖 **Find a setting** (`settings_search`, `settings_search_page`). Every word must match, in any order. A click or Enter opens that category and marks the row. "zzz" says nothing was found.

## Later

- [ ] **Copy a link without the tracking**. Strip the known tracking parameters when copying the page address.
- [ ] **Open a pasted list of links**. Pasting several addresses in the address bar opens each in its own tab.
- [ ] **Widen the icon column on hover**. The narrow sites column grows while the pointer is over it, and shrinks when the pointer leaves. Part of hiding the column: the tabs stay one move away.
- [ ] **Two pages at once**. Put the page you are reading beside another, and open a link in that second page so the first one stays put.
- [ ] **Peek a link**. A short preview of a link without leaving the page.
- [ ] **Archive idle tabs**. Tabs that have sat unused leave the column, and can be brought back.
- [ ] **Escape closes an empty new tab**.

## Then: bookmark sync

- [x] Default user agent carries `Eolie/<version>` (owner's choice, 0.10.0), so
      sites can count Eolie. The rest of the string is the WebKitGTK this
      process links (`define.py` `default_user_agent()`, scenario `user_agent`).
      Telemetry is a separate opt-in

- [x] **Telemetry server** (owner's own server): PHP + MySQL pings at
      `https://stats.eolie.io/v1/ping` and Bugsink at `https://errors.eolie.io`.
      Live 2026-12-20. The ping contract is kept with the stats server.
- [x] 🤖 **Opt-in telemetry in Eolie**: one Settings switch, off by default, asked
      once on first start (`telemetry`). One ping a day: version, distro, desktop,
      GTK/WebKit versions and feature on/off. No install id, URLs, titles, searches
      or IPs. Any answer other than 200 is not retried that day. Crash reports use
      `sentry-sdk` with the contract's scrubbing
- [x] 🤖 **Update check**: once a day, a release build asks GitHub for the latest
      release and About shows a link when that release is newer. A development
      build does not ask. Nothing is downloaded or installed (`update_check`)
- [x] 🤖 **Ask before a crash report**: the scrubber stays. The report is written
      in the profile and is not uploaded just because reporting is on. On the
      next start Eolie shows it. Send submits it. Don't send leaves the file
      and does not ask again (`crash_report`)
- [x] 🤖 **Bookmark file, floccus XBEL** (scenario `bookmark_xbel`): the library
      imports and exports floccus' XBEL file. Each bookmark and folder keeps a
      stable integer id, tags sit in floccus' metadata, and a write takes the
      lock file floccus uses. A lock younger than 15 minutes blocks the write.
      An encrypted file is left untouched. This is the file on disk. It does
      not upload anywhere yet
- [ ] **Bookmark sync over WebDAV**: read and write that XBEL file on WebDAV
      (the owner's server or Nextcloud), including the passphrase floccus uses
      for an encrypted file, so bookmarks can move with the floccus add-on and
      phones. Open tabs later; history not planned

## Extensions

- [x] ✅ **User scripts** (2026-12-28): several scripts and styles, each with its own sites and
      switch, from a link, a file or written in Eolie. Settings → User scripts, and "Scripts on
      this page" in the page menu. Design:
      `docs/superpowers/specs/2026-12-28-user-scripts-design.md`. Scenarios `user_script_header`
      and `user_scripts_*`. Not `WebKit.WebExtensionMatchPattern`: it refuses every pattern on
      2.52.6 and 2.54.4. Tried by hand 2026-12-28
- [ ] **User scripts, step 2**: contact with other sites (`GM_xmlhttpRequest`), only those the
      script lists with `@connect`, shown before adding, without the person's logins. 38 of the
      92 popular scripts surveyed ask for it. Needs its own approval
- [ ] **Watch WebKitGTK for real WebExtensions**: 2.52 and 2.54 have `WebKit.WebExtension`, but
      its constructor returns NULL for a valid package (checked 2026-12-28; the feature is
      off in normal builds). 2.56 adds a context, still no controller to
      run one yet (Igalia is porting Safari's engine). Check each release (March,
      September); when it lands, build the install/list/permissions UI around it. Don't
      write our own WebExtensions runtime: GNOME Web's partial one stalled
- [ ] Maybe later: Eolie plugins in Python (sidebar panels, toolbar buttons)

## Tier 3: polish (est. 1–3 weeks, part-time)

- [x] Remove Firefox Sync code and its dependencies (2026-12-11). Found on the way: clearing
      history left the pages in address-bar suggestions; only the sync code cleaned them up
- [x] Session restore and crash recovery 🤖: a normal quit already reopened
      the pages. With Restore session on, open pages are also written about a
      second after a load, a new tab, or a closed tab, so a kill keeps them
      (scenario `session_crash`)
- [x] 🤖 Per-tab mute, and dragging a site out to a new window (`tab_mute_tearoff`). A speaker on the site row and on the overview card mutes that tab. The site's Allow audio switch is unchanged. A drag that ends off the sidebar opens that row's pages in a new window
- [x] 🤖 Idle address bar is a row: the site lock, the URI, and the end buttons. The entry shows only while typing (`uribar_layout`, `address_bar_click`, `security_icon`)
- [x] ✅ **Copy a link without tracking** (`copy_without_tracking`): copying the whole page address drops known tracking parameters. Loading the page keeps them. A partial selection is copied as it stands
- [x] ✅ **Paste several links** (`paste_links`): pasting several addresses, or confirming them with Enter, opens each in its own tab. One address is inserted. An empty new tab is used for the first. Words with spaces stay a search
- [x] ✅ **Escape closes an empty new tab** (`escape_empty_tab`): typed text is cleared first. A second Escape closes the tab when another is open. The only tab stays open, and so does a tab that already has a page. Find, the page overview, and open suggestions do not close it
- [ ] Media and WebRTC testing (video calls)
- [x] Automated tests in CI (2026-12-15): `.github/workflows/ci.yml` runs compile,
      `meson test`, the GTK4 audit and every `tools/exercise.py` scenario headless (real keys
      and pointer) on each push, in `ubuntu:24.04` and `ubuntu:26.04` (experimental)
      containers. Same run locally: `tools/ci-docker.sh`. First find: NaN zoom on 26.04
      (MAINTAINER_NOTES #61)
- [ ] Rebrand (name, app id, icon), if wanted
- [ ] Update `README.md` / translations

## Other platforms (macOS, Windows): not planned, assessed 2026-12-11

Eolie is a Linux app for as long as it is built on WebKitGTK. GTK 4 and libadwaita
themselves run on macOS and Windows, but **WebKitGTK only supports Linux** (and
BSD), and Eolie calls its API in almost every module. WebKit's own Windows port has
no GTK API and isn't meant for apps to embed (it serves Playwright and the
PlayStation SDK). So a Mac or Windows Eolie would be a new front end, not a port:

- **Prerequisite for either:** split the code into a toolkit-free core (bookmarks,
  history and settings databases, content-blocking rules, search engines, sync,
  telemetry) and a Linux front end. Useful on Linux too (tests, sync).
- **macOS (possible, large):** a native front end (Swift/AppKit, or Python with
  PyObjC) on Apple's own WebKit (`WKWebView`), reusing the core. Fits "not Chromium",
  since Safari's engine is native there. Estimate: months, plus an Apple Developer
  account for signing and notarisation.
- **Windows (hardest):** the practical engine is Microsoft's WebView2, which is
  Chromium (Edge). That contradicts "free from Chromium". WebKit on Windows has no
  embedding API yet. Watch WebKit's Windows port; revisit if it gains one.
- **Today, without new code:** Windows 11 runs the Linux build through WSL (Linux GUI
  apps). Fine for curious users, not a product.

## Hard limits (WebKitGTK engine, not fixable here)

- No Widevine DRM, so Netflix, Disney+ and Spotify web won't play
- Chrome/Firefox (WebExtensions) extensions: not yet. WebKitGTK is adding support
  (see Extensions above), so this limit should go away
- Some Google/Microsoft web apps degrade on non-Chromium/Firefox engines
- User-Agent client hints. A site reported: "Client hints aren’t available in this browser. The results above use the UA string." That fallback is what WebKit leaves the site. WebKitGTK 2.52 sends no `Sec-CH-UA` headers. `navigator.userAgentData` is an internal feature (`NavigatorUserAgentDataJavaScriptAPI`), off by default, and the page only gets it for a site quirk (`digits.t-mobile.com` in 2.52). Turning the feature on does not expose it anywhere else, and the requests still carry no hint headers. Checked 2026-12-24 on WebKitGTK 2.52.6. Leave it until WebKit ships the headers as a stable feature. Do not fake the JavaScript object
