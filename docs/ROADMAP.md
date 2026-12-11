# Roadmap

Goal: make Eolie Revival a browser the owner can use every day on their Linux
desktop (Zorin OS 18 / Ubuntu 24.04, WebKitGTK 6.0).

Status as of 2026-12-10 (end of first tier-1 session): the GTK4/libadwaita/WebKit 6
port launches, browses and passes all 22 scenarios in `tools/exercise.py`.
Nothing has been clicked through by hand yet.

Keep this file current: tick items when they're done, and add what you find.
Status values: ✅ verified by hand · 🤖 passes its `tools/exercise.py` scenario,
not yet clicked by hand · ⚠️ partly works / warnings · ❌ broken · ❓ untested

## Feature status

| Feature | Status | Notes |
|---|---|---|
| Launch, open window, load sites | 🤖 | `startup`, `load_page`. Real app ran 90 s clean |
| Idle CPU | 🤖 | 0.1% after start-up settles (about:blank, 60 s, fresh profile). The first ~30 s after a *first* start cost ~15–35%: the content blocker downloads and compiles EasyList. Endless `grab_focus` loop fixed earlier. `Gtk.EntryCompletion` (deprecated) replaced; under the test harness its hidden TreeView kept the window repainting at 60 fps |
| Tabs: open / close / switch | 🤖 | `tabs`: closed tabs now leave the stack *and* the sidebar |
| `target=_blank` / `window.open` links | 🤖 | `new_tab_link`: new tab shares the opener's WebContext (`related-view`) |
| Back / forward + history menu | 🤖 | `back_forward` |
| History | 🤖 | `history`. URL-bar suggestions ❓ |
| Bookmarks: add / edit / remove | 🤖 | `bookmarks` (DB + edit widget). Import ❓ |
| Downloads (normal, private tab, re-download) | 🤖 | `download`, `private_download`, `redownload` |
| Open files / `mailto:` etc. in other apps | 🤖 | `external_link` (launches are recorded, not performed, in tests) |
| Clear browsing data dialog | 🤖 | `clear_data`: data verified gone from WebKit |
| Favicons | 🤖 | `favicon` |
| Cookies (store + persistent DB) | 🤖 | `cookies`. Cookie *policy* setting ❓ |
| Ad / phishing / popup blockers | 🤖 | `content_blockers`: filters compile. Not yet checked that ads are actually hidden on a real site |
| Password save / fill (libsecret) | ❓ | Test by hand: automated tests would touch the real keyring |
| Reader mode (Readability) | 🤖 | `reader_mode` |
| Night mode | 🤖 | `night_mode` |
| Find in page | 🤖 | `find_in_page` |
| Settings dialog | 🤖 | `settings_dialog` (opens). Individual settings ❓ |
| Fullscreen | 🤖 | `fullscreen` |
| Spell-check languages | 🤖 | `spell_languages`: lists Hunspell dictionaries. Underlining in pages ❓ |
| Audio / video playback | ⚠️ | GStreamer range-check warnings; not tested |
| Firefox Sync | ❌ | Abandoned dependencies (`pycrypto`, PyFxA). Plan: remove |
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
- [x] `Gtk.show_uri_on_window` removed: added `utils.open_uri` (`Gtk.UriLauncher`)
- [x] Back/forward history menu (`popover.forall`)
- [x] Spell-check language list (GtkSpell → Hunspell files)
- [x] `target=_blank` tabs used a bare WebContext (`related-view`)
- [x] Night mode / settings crash (`StyleContext.get_color`)
- [x] `SyntaxWarning` regexes, CSS parser warnings

Still to do:

- [ ] **Click through every 🤖 row by hand** with `python3 run_local.py` and mark ✅
- [ ] Passwords: save and fill a login by hand (real keyring)
- [x] Profile idle CPU: steady state 0.1%; the earlier 6–10% reading was first-start content-blocker work (2026-12-11)
- [ ] Check ad blocking on a real ad-heavy site
- [ ] Audio/video: YouTube, a podcast page; look at the GStreamer warnings
- [ ] Popover "non-top most parent" warnings
- [x] Remaining `hasattr(...)` guards in `context.py` replaced with direct WebKit 6 calls (2026-12-11)

## GTK4 completion (from `tools/gtk4_audit.py`, 2026-12-11)

The first port left GTK3 code that only fails when its feature is used, often
behind `try/except: pass`, or unhooked event handlers (the feature silently does
nothing). Run `python3 tools/gtk4_audit.py` to see what is left.

**A. Broken now (user-visible)**
- [x] Address bar: could not type (popover grabbed focus; resized while mapped)
- [x] Self-opening popovers grabbed focus (geolocation, JS dialogs, credentials, TLS, download notice)
- [ ] Clicking a row in the address-bar popover (suggestion/history/bookmark) does nothing: GTK3 EventBox handler unhooked
- [ ] Images: `Gdk.cairo_surface_create_from_pixbuf` removed (start-page thumbnails, favicons, rounded icons)
- [ ] File upload on web pages: GTK3 FileChooser API in `run-file-chooser`
- [ ] Settings fonts: `FontButton.get_font_name()` gone
- [ ] History calendar: `Calendar.select_month()` gone
- [ ] Downloads popover: `size-allocate` signal (crash), "open" button unhooked
- [ ] Tab drag-and-drop in the sidebar: 5 GTK3 DnD handlers unhooked
- [ ] Search-engine dialog: bang key handler unhooked
- [ ] Sidebar button-press handler unhooked; bookmark editor flowbox resize unhooked
- [ ] Geolocation "remember": calls a `show_indicator()` that never existed (upstream bug)
- [ ] Scripts menu: per-site trust toggle / global switch from upstream `ScriptsMenu.ui` lost?
- [ ] Review the 12 `except ...: pass` handlers (they hid most of the above)
- [ ] About dialog: libadwaita `Adw.AboutDialog`, revival credits, GitHub links

**B. Deprecated in GTK4, removed in GTK5 (works today)**
- [ ] `get_style_context().add_class/remove_class/has_class` (~100 places) → `add_css_class` etc.
- [ ] `Gtk.StyleContext.add_provider_for_display` → `Gtk.style_context_add_provider_for_display`
- [ ] `get_allocated_width/height` → `get_width/height`; StyleContext margin/padding lookups
- [ ] `FileChooserDialog` / `FileChooserNative` → `Gtk.FileDialog`
- [ ] `FontButton` (.ui) → `FontDialogButton`; `ComboBoxText` (.ui, popover_webview) → `DropDown`
- [ ] `Gtk.Dialog` (.ui: import bookmarks, modify UA, quit) → `Adw.Dialog`/`Adw.AlertDialog`
- [ ] TreeView/ListStore in the user-agent dialog → `ListBox`/`ListView`
- [ ] `EntryCompletion` for bookmark tags → own popover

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
- [ ] Package: `.deb` and/or Flatpak (update `org.gnome.Eolie.json` to a current GNOME runtime)
- [ ] Translations: `po/` was never imported (git-ignored); bring back from upstream
- [ ] GNOME Shell search provider (`search-provider/eolie-sp`) still GTK3: port or drop

## Tier 3: polish (est. 1–3 weeks, part-time)

- [ ] Remove Firefox Sync code and its dependencies
- [ ] Session restore and crash recovery
- [ ] Media and WebRTC testing (video calls)
- [ ] Basic automated tests (at least: app starts, opens a page, opens/closes a tab)
- [ ] Rebrand (name, app id, icon), if wanted
- [ ] Update `README.md` / translations

## Hard limits (WebKitGTK engine, not fixable here)

- No Widevine DRM, so Netflix, Disney+ and Spotify web won't play
- No Chrome/Firefox (WebExtensions) extensions
- Some Google/Microsoft web apps degrade on non-Chromium/Firefox engines
