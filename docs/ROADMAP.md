# Roadmap

Goal: make Eolie Revival a browser the owner can use every day on their Linux
desktop (Zorin OS 18 / Ubuntu 24.04, WebKitGTK 6.0).

Status as of 2026-12-10: the GTK4/libadwaita/WebKit 6 port **launches and browses**
(verified on WebKitGTK 2.52.6). Most features haven't been tested by hand since the port.

Keep this file current: tick items when they're done, and add what you find.
Status values: ✅ works (verified by hand) · ⚠️ partly works / warnings · ❌ broken · ❓ untested

## Feature status

| Feature | Status | Notes |
|---|---|---|
| Launch, open window, load sites | ✅ | 20 s smoke run clean |
| Tabs: open / close / switch | ❓ | Close path was ported (`unparent`) but needs testing |
| New-window / `target=_blank` links | ⚠️ | Opened manually from `create` handler (see MAINTAINER_NOTES Bug 1) |
| History, URL suggestions | ❓ | |
| Bookmarks: add / edit / import | ❓ | |
| Downloads | ⚠️ | Normal downloads untested; **re-download is ❌**: `popover_downloads.py:98` calls `WebContext.download_uri`, which WebKit 6 removed |
| Clear browsing data dialog | ❌ | `dialog_clear_data.py:115,163` reads `website-data-manager` from `WebContext`. It's on `NetworkSession` in WebKit 6 |
| Favicons | ❌ | `context.py:40` setup is skipped (method gone). Needs `WebsiteDataManager.set_favicons_enabled(True)` |
| Cookies policy | ⚠️ | `context.py` has a NetworkSession path. Verify |
| Ad / content blocker | ⚠️ | `WebKitUserContentFilterError: Unspecified error during lookup` at startup |
| Password save / fill (libsecret) | ❓ | |
| Reader mode (Readability) | ❓ | |
| Night mode | ❓ | Ported to `Adw.StyleManager` + CSS rewriting |
| Find in page | ❓ | |
| Settings dialog | ❓ | UI file heavily ported |
| Fullscreen | ❓ | |
| Audio / video playback | ⚠️ | GStreamer range-check warnings |
| Spellcheck | ❌ | GtkSpell 3 is GTK3-only. Needs WebKit's built-in spellchecking (`WebContext.set_spell_checking_enabled`) |
| Firefox Sync | ❌ | Abandoned dependencies (`pycrypto`, PyFxA). Plan: remove |
| ScrolledWindow assertions after ~60 s of browsing | ⚠️ | Likely stale widget refs in `container_stack.py` / `container_webview.py` |

## Tier 1: daily driver (est. 2–4 focused sessions)

- [ ] Audit every `WebKit.WebContext` usage and `hasattr(...)` guard against the
      WebKit 6 API, and move the data/session calls to `NetworkSession`
- [ ] Fix clear-data dialog (`dialog_clear_data.py`)
- [ ] Fix re-download (`popover_downloads.py`)
- [ ] Re-enable favicons
- [ ] Fix content-blocker rule loading for WebKit 6
- [ ] Hand-test every ❓ row above and update this table
- [ ] Chase the ScrolledWindow assertions
- [ ] Replace GtkSpell with WebKit built-in spellcheck
- [ ] Fix the `SyntaxWarning` regexes in `css_rule_*.py` (use raw strings)

## Tier 2: installable app (est. 1–2 sessions)

- [ ] Restore the meson build (GResource bundle, schemas, desktop file), or write a
      simple user-level installer (`~/.local/share/applications` + launcher script)
- [ ] Desktop entry + icon, so it can be set as the default browser
- [ ] Package: `.deb` and/or Flatpak (update `org.gnome.Eolie.json` to a current GNOME runtime)
- [ ] Separate the dev profile from the installed profile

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
