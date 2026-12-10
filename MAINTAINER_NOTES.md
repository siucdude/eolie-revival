# Eolie Browser: Revival Technical Report (March 2026)

This document summarizes the changes made to the abandoned Eolie browser to make it functional on modern Linux systems (specifically Zorin OS 18 / Ubuntu 24.04).

## 1. Project Status
- **Baseline:** Eolie (GTK3 version), originally developed for WebKit2 4.0 and LibSoup 2.4.
- **Current State:** GTK4 port. Runs directly from the source tree without requiring `meson` or `ninja` installation.
- **Platform:** Tested on Zorin OS 18 / Ubuntu 24.04 (Python 3.12, WebKit 6.0, libadwaita 1.5, LibSoup 3.0).

## 2. How to Run
Use the custom launcher:
```bash
python3 run_local.py
```
This launcher automatically sets up `PYTHONPATH`, `XDG_DATA_DIRS`, and `GSETTINGS_SCHEMA_DIR` to ensure the app finds its assets.

## 3. Core Changes & Modernization

### Phase 1: Dependency Migration
- **GTK 3.0 → 4.0** across all files
- **libhandy → libadwaita**: `gi.require_version('Adw', '1')`, `Adw.init()`, `Handy.*` → `Adw.*`
- **WebKit2 4.1 → WebKit 6.0**: updated `gi.require_version` across project; removed NPAPI/plugin APIs
- **LibSoup 3.0**: already modern, no additional changes needed

### Phase 2: GDK / Window API
- `Gdk.Screen.get_default()` → `Gdk.Display.get_default()`
- `get_monitor_at_window()` → `get_monitors().get_item(0)`
- `add_provider_for_screen()` → `add_provider_for_display()`
- `window-state-event` → `notify::fullscreened` + `notify::maximized`
- `configure-event` → `notify::default-width` + `notify::default-height`
- `get_size()` → `(get_width(), get_height())`
- `get_toplevel()` → `get_root()` everywhere

### Phase 2B: Removed GTK3-only widget classes
- `Gtk.EventBox` and `Gtk.Bin` removed — replaced with `Gtk.Box`
- `Gtk.Menu` / `Gtk.MenuItem` removed — `menu_move_to.py` ported to `Gtk.Grid`
- `widget.add()` → `widget.append()` / `widget.set_child()`
- `Gtk.Widget.forall()` removed → added `widget_forall(widget, callback)` helper in `utils.py` using `get_first_child()` / `get_next_sibling()` recursion

### Phase 3: WebKit 6.0 API removals
- `ProcessModel.MULTIPLE_SECONDARY_PROCESSES` removed → entire `set_process_model()` call removed
- `get_plugins()` / NPAPI removed → call and callback removed
- `SearchBar.set_show_close_button()` removed → call removed

### Phase 3B: Adw.HeaderBar is a final GObject type
- Cannot subclass `Adw.HeaderBar` in Python (GObject final type)
- `Toolbar` (`toolbar.py`) refactored: inherits `Gtk.Box`, contains internal `Adw.HeaderBar`
- Delegation methods added for `pack_start()`, `pack_end()`, `set_title_widget()`

### Phase 4: Drawing / measurement vfuncs
- `do_draw(cr)` → `do_snapshot(snapshot)` with `Graphene.Rect` + `snapshot.append_cairo()`
- `do_get_preferred_width()` → `do_measure(orientation, for_size)` returning 4-tuple
- `Gdk.Color` → `Gdk.RGBA` + `cr.set_source_rgba()`
- Clamped measure results: `max(0, min_size + margin)` to prevent negative widths

### Phase 4B: WebKit 6.0 snapshot API
- `get_snapshot()` result is `Gdk.Texture`, not a Cairo surface
- Fix: `Gdk.Texture` → PNG bytes → `GdkPixbuf.PixbufLoader` → Cairo surface

### Phase 5: Night mode / CSS
- `Gtk.Settings.set_property("gtk-application-prefer-dark-theme")` removed
- Replaced with `Adw.StyleManager.get_default().set_color_scheme(FORCE_DARK / DEFAULT)`
- CSS: `@theme_*` variables → `@window_bg_color`, `@window_fg_color`, `@accent_bg_color`, `@accent_fg_color`
- CSS: `-gtk-gradient` → `linear-gradient`

### Phase 6: Event system (GTK3 signals → GTK4 controllers)
- `button-press-event` → `Gtk.GestureClick` (add via `add_controller()`)
- `key-press-event` → `Gtk.EventControllerKey`
- `scroll-event` → `Gtk.EventControllerScroll(BOTH_AXES)`
- `enter-notify-event` / `leave-notify-event` → `Gtk.EventControllerMotion`
- `Gtk.GestureMultiPress.new(widget)` → `Gtk.GestureClick.new()` + `widget.add_controller()`
- `Gtk.GestureLongPress.new(widget)` → `Gtk.GestureLongPress.new()` + `widget.add_controller()`

### Phase 6B: ScrolledWindow / Viewport
- GTK4 `Gtk.ScrolledWindow` no longer auto-wraps children in a `Gtk.Viewport`
- `pages_manager_list.py`: explicitly wrap `ListBox` in `Gtk.Viewport.new(None, None)` before `set_child()`

### Phase 7: Dialogs, Popovers, Clipboard
- `dialog.run()` / `GLib.MainLoop` blocking patterns removed → `dialog.present()` + response callback
- `Gtk.Clipboard` → `Gdk.Display.get_clipboard()` async
- `popover.destroy()` on parented widgets → `popover.unparent()`
- `Gtk.Popover.new(child)` → `Gtk.Popover.new()` + `set_parent(child)`
- `Gtk.ComboBoxText` → `Gtk.DropDown` with `Gtk.StringList` model (in `popover_uri.py`)
- `AboutDialog` response signal removed (GTK4 auto-closes)

### Phase 7B: UI Files (26 files)
- GTK version requirements updated to `4.0`
- `libhandy` → `libadwaita`, `Hdy*` → `Adw*` widgets
- `GtkFileChooserButton` → `GtkButton` (2 instances) with async `FileChooserDialog`
- `GtkButtonBox` → `GtkBox` (5 files)
- `GtkAlignment` removed

### Phase 8: "Unbundled" Execution (Bypassing GResource)
Eolie originally compiled UI, CSS, and JS files into a binary `.gresource` file. Since build tools were unavailable in the target environment, the code was patched to load these files directly from the `data/` directory:
- Created `get_resource_path()` in `eolie/utils.py` to map internal resource URIs to local filesystem paths.
- Replaced `builder.add_from_resource()` with `builder.add_from_file()`.
- Replaced `Gio.File.new_for_uri("resource://...")` with `Gio.File.new_for_path()`.
- Implemented `run_javascript_from_gresource()` in `eolie/webview.py` to read JS files from disk.

## 4. Runtime Bug Fixes (Post-Launch)

### Bug 1: WebCore::WindowFeatures IOT crash (libstdc++ assertion SIGILL)
**Symptom:** `Assertion 'this->_M_is_engaged()' failed` → `IOT instruction (core dumped)` at startup
**Root cause:** WebKit 2.50 bug — after the `create` signal handler returns a `WebKitWebView`, WebKit C++ unconditionally dereferences `optional<WindowFeatures>` (via `operator*`) even when the optional is `nullopt`. Ubuntu 24.04 ships libstdc++13 with `_GLIBCXX_ASSERTIONS` enabled, turning this into SIGILL. Python `try/except` cannot catch a C++ abort.
**File:** `eolie/webview.py` — `__on_create()`
**First attempt (incomplete):** Replaced `get_window_properties()` check with `navigation_action.is_user_gesture()` in `__on_ready_to_show()` — did not fix the crash because the assertion fires after `create` returns, before `ready-to-show` ever fires.
**Final fix:** `__on_create` now returns `None` instead of a `WebKitWebView`. When `None` is returned, WebKit skips the `optional<WindowFeatures>` dereference entirely. The URI is opened manually as a new tab using `webview.load_uri()` + `container.add_webview()` directly in `__on_create`. The `__on_ready_to_show` handler is removed (no longer needed).
**Also removed:** `settings.set_property("enable-offline-web-application-cache", True)` — deprecated in WebKit 6.0, does nothing but emits a GLib WARNING at every startup.

### Bug 2: RecursionError in query-tooltip handlers
**Symptom:** `RecursionError: maximum recursion depth exceeded` at launch (sites sidebar)
**Root cause:** `__on_query_tooltip` called `widget.set_tooltip_markup(text)` inside the handler, which re-fires the `query-tooltip` signal causing infinite recursion.
**Files:** `eolie/sites_manager_child.py`, `eolie/dialog_credentials.py`, `eolie/popover_uri_row.py`
**Fix:** Use `tooltip.set_markup(text)` (the `Gtk.Tooltip` parameter object) and return `True`/`False` from the handler instead of calling `set_tooltip_markup()` on the widget.

### Bug 3: `WebViewMeta` has no attribute `destroy`
**Symptom:** `AttributeError: 'WebViewMeta' object has no attribute 'destroy'` when closing tabs
**Root cause:** `Gtk.Widget.destroy()` was removed in GTK4. WebView is not a `Gtk.Window`, so it has no `destroy()`.
**Files:** `eolie/container_stack.py`, `eolie/container_reading.py`
**Fix:** `webview.stop_loading()` + `webview.unparent()` instead of `webview.destroy()`

### Bug 4: `Gtk.Widget.destroy()` on non-toplevel widgets (global sweep)
**Root cause:** All widget `.destroy()` calls on non-window widgets crash in GTK4. `destroy()` only exists on `Gtk.Window` subclasses.
**Files fixed:**
- `window.py` — fullscreen toolbar/revealer: `GLib.idle_add(self.__fullscreen_revealer.unparent)`
- `popover_webview.py` — popup webview cleanup: `stop_loading()` + `stack.remove()`
- `webview_signals_menu.py` — preview webview + `get_toplevel()` → `get_root()`
- `widget_uri_entry.py` — `get_toplevel()` → `get_root()`
- `pages_manager_box.py`, `sites_manager.py` — FlowBox/ListBox children: `unparent()`
- `pages_manager_generic.py`, `container_notification.py` — non-window self: `unparent()`
- `widget_bookmark_edit.py`, `popover_uri_row.py`, `popover_uri.py` — `unparent()`
- `popover_downloads.py` — `listbox.remove(row)`
- `dialog_notifications.py`, `dialog_clear_data.py`, `dialog_search_engine.py` — `listbox.remove(row)`
- `dialog_settings.py` — stack child: `widget.unparent()`

### Bug 5: `forall()` AttributeError
**Symptom:** `AttributeError: 'SitesManagerChild' object has no attribute 'forall'`
**Root cause:** `Gtk.Widget.forall()` was removed in GTK4.
**Fix:** Added `widget_forall(widget, callback)` helper in `utils.py`; patched `sites_manager.py`, `sites_manager_child.py`, `pages_manager_generic.py`.

### Bug 6: ScrolledWindow assertion (Viewport wrapping)
**Symptom:** GTK assertion warnings about ScrolledWindow child type
**Root cause:** GTK4 `Gtk.ScrolledWindow` no longer auto-wraps plain widgets in a `Gtk.Viewport`; the ListBox must be explicitly wrapped.
**File:** `eolie/pages_manager_list.py`
**Fix:** `self.__viewport = Gtk.Viewport.new(None, None); self.__viewport.set_child(self.__listbox); self.set_child(self.__viewport)`

### Bug 7: GtkLabel negative minimum width warning
**Root cause:** `do_measure()` passed negative parent sizes through, producing invalid geometry.
**File:** `eolie/widget_label_indicator.py`
**Fix:** `max(0, min_size + self.__margin)`, `max(0, nat_size + self.__margin)`

## 5. Known Issues & Technical Debt
1. **ScrolledWindow assertions during navigation** — Some GTK assertions still appear ~60s after launch during page navigation/switching. Likely stale widget references in `container_stack.py` or `container_webview.py` after webview removal. Needs deeper investigation.
2. **Content Blocker Lookup Errors** — Logs show `WebKitUserContentFilterError: Unspecified error during lookup. (1)`. The ad-block JSON rules may need format updates for WebKit 6.0.
3. **GStreamer Warnings** — Range-check failures in media pipeline. Audio/Video playback needs testing.
4. **Firefox Sync** — Disabled; missing optional dependencies (`PyFxA`, `pycrypto`, `requests_hawk`).
5. **Offline Web App Cache** — `webkit_settings_set_enable_offline_web_application_cache is deprecated and does nothing` — harmless warning; can be removed.

## 6. Optional Dependencies (non-fatal)
- `PyFxA`, `pycrypto`, `requests_hawk` — Firefox Sync (disabled, non-fatal)
- `GtkSpell` — spellcheck (optional, gracefully skipped)
