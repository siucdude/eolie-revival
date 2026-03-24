# Eolie Browser: Revival Technical Report (March 2026)

This document summarizes the changes made to the abandoned Eolie browser to make it functional on modern Linux systems (specifically Zorin OS 18 / Ubuntu 24.04).

## 1. Project Status
- **Baseline:** Eolie (GTK3 version), originally developed for WebKit2 4.0 and LibSoup 2.4.
- **Current State:** Functional "Portable" mode. Runs directly from the source tree without requiring `meson` or `ninja` installation.
- **Platform:** Tested on Zorin OS 18 (Python 3.12, WebKit2 4.1, LibSoup 3.0).

## 2. Core Changes & Modernization

### Dependency Migration
- **WebKit2 4.1:** Updated `gi.require_version` calls across the project to use `4.1`, as `4.0` is no longer standard on modern distributions.
- **LibSoup 3.0:** Migrated from Soup 2.4 to 3.0. This required rewriting network request logic in:
    - `eolie/helper_task.py`
    - `eolie/css_stylesheet.py`
  *(Note: Used `Soup.Message.new("GET", uri)` and `session.send_async` / `session.send` instead of the legacy `session.request` API).*

### "Unbundled" Execution (Bypassing GResource)
Eolie originally compiled UI, CSS, and JS files into a binary `.gresource` file. Since build tools were unavailable in the target environment, the code was patched to load these files directly from the `data/` directory:
- Created `get_resource_path()` in `eolie/utils.py` to map internal resource URIs to local filesystem paths.
- Replaced `builder.add_from_resource()` with `builder.add_from_file()`.
- Replaced `Gio.File.new_for_uri("resource://...")` with `Gio.File.new_for_path()`.
- Implemented `run_javascript_from_gresource()` in `eolie/webview.py` to read JS files from disk before execution.

### Compatibility Patches
- **Optional GtkSpell:** Made `GtkSpell` (spellcheck) optional. The browser will no longer crash if the library is missing.
- **Python 3.12 Syntax:** Fixed several regex string escape sequences that triggered `SyntaxWarning` in Python 3.12.
- **GSettings Schemas:** Created a local compilation path. The launcher now looks in `data/glib-2.0/schemas/` for settings definitions.
- **Content Blocker Fixes:** Resolved attribute errors in `AdContentBlocker` and `PhishingContentBlocker` (missing `DEFAULT` attributes) that caused silent crashes.

## 3. How to Run
Use the custom launcher:
```bash
python3 run_local.py
```
This launcher automatically sets up `PYTHONPATH`, `XDG_DATA_DIRS`, and `GSETTINGS_SCHEMA_DIR` to ensure the app finds its assets.

## 4. Known Issues & Technical Debt (For Team Review)
1. **Content Blocker Lookup Errors:** The logs show `WebKitUserContentFilterError: Unspecified error during lookup. (1)`. This indicates the ad-block JSON rules might need format updates for WebKit2 4.1.
2. **GStreamer Warnings:** There are range-check failures in the media pipeline. Audio/Video playback needs testing.
3. **Firefox Sync:** Currently disabled/missing dependencies (`PyFxA`).
4. **UI Toolkit:** The app is still GTK3. GNOME has moved to GTK4/Libadwaita. A full port would be a major undertaking.

## 5. Next Steps for Production
- [ ] Audit all network code for Soup 3 compatibility (only the critical crashes were fixed).
- [ ] Implement a proper Flatpak manifest for one-click installation.
- [ ] Refactor regex strings to raw strings (`r""`) to eliminate Python 3.12 warnings.
- [ ] Fix the Content Blocker rule compilation logic.
