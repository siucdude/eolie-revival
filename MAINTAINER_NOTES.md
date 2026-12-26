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

### Session 2026-12-10: tier-1 fixes (each reproduced by a `tools/exercise.py` scenario first)

| # | Symptom | Root cause | Fix |
|---|---|---|---|
| 8 | 100% CPU after each page load; app died at ~65 s with `Error flushing display` | `GLib.idle_add(webview.grab_focus)`: GTK4 `grab_focus()` returns True, so the idle source re-ran forever (~23k calls/2 s), one more per load | `container_webview.py`: run once (`lambda: … and False`) |
| 9 | Closed tabs stayed in the tab list and sidebar; `gtk_widget_is_ancestor` criticals | Port replaced `destroy()` with bare `unparent()`. ListBox/FlowBox keep stale children, and `destroy` listeners never fired. `Stack.remove` called non-existent `Overlay.remove`; `remove_webview` used undefined `count` | `close_webview`: `Stack.remove` + `run_dispose()`; `remove_overlay`; new `utils.remove_widget()` for all row/child removals |
| 10 | No favicons | WebKit 6 favicons off by default; `get_favicon()` returns `Gdk.Texture` | Enable on session `WebsiteDataManager`; `utils.texture_to_surface()` |
| 11 | Download cancel/retry and site-sync icon checks never matched | `get_icon_name()[0]` (GTK3 tuple) compares one letter in GTK4; `RowDownload.ui` lost `button_image` | Compare the string; use `button.get/set_icon_name` |
| 12 | Downloads saved nothing | `set_destination()` needs an absolute path in WebKit 6 (got a `file://` URI) | `GLib.filename_from_uri`; consumers treat `get_destination()` as a path |
| 13 | Re-download crashed | `WebContext.download_uri` removed | `NetworkSession.get_default().download_uri` |
| 14 | Private-tab downloads ignored the download folder/list; handler leak per tab | `download-started` only connected on the default session, once per tab | Connect once per session (`WeakSet`), ephemeral session passed in |
| 15 | Clear-data dialog crashed | `website-data-manager` moved to `NetworkSession` | Use the session's data manager |
| 16 | Ad blocker never active | `better.fyi` list now redirects to HTML; its JSON error aborted saving EasyList. Mutable default `rules=[]` duplicated rules every refresh | Drop dead list, per-list error handling, `rules=None` |
| 17 | `Empty extension` / lookup errors at every start | Empty rule lists can't compile; NOT_FOUND on first load is normal | Skip empty lists; log NOT_FOUND as info and build |
| 18 | Fresh profile: no pinned/startup pages, ERROR logged | Missing `session_states.bin` raised inside the restore `try` | Treat missing file as no saved windows |
| 19 | `mailto:`/external links, "open file/folder", donation buttons did nothing | `Gtk.show_uri_on_window`, `Gtk.get_current_event_time` removed | `utils.open_uri()` on `Gtk.UriLauncher` |
| 20 | Back/forward history menu crashed | `popover.forall` (removed) | `widget_forall` |
| 21 | Spell-check language list empty | GtkSpell 3 can't load with GTK4 (error swallowed) | List Hunspell dictionaries, names from iso-codes |
| 22 | `target=_blank` tabs had no `internal:`/`populars:` schemes or spell settings | `hasattr(related, 'get_web_context')` is False on WebKit 6, so a bare default context | `WebKit.WebView(related_view=related)` |
| 23 | Night mode / settings dialog raised TypeError | `StyleContext.get_color(state)` removed | `Widget.get_color()` |
| 24 | `SyntaxWarning`s, CSS parser warnings | Non-raw regexes; missing `;` | Raw strings (verified same parse tree); add `;` |
| 25 | Sites treat Eolie as an unknown browser | Default agent was WebKit's string plus `Eolie/605.1.15` (`set_user_agent_with_application_details`). GNOME Web tried branding and reverted it | `set_user_agent(None)` keeps WebKitGTK's standard agent. Per-site presets updated to Firefox 161, Chrome 159 (reduced UA), Safari 27 |
| 26 | Settings → Search engines: list and form drawn on top of each other | GTK4 `GtkGrid` children lost their `left-attach`/`top-attach` when `<packing>` was dropped | Restored `<layout>` column/row on `DialogSearchEngine.ui` |
| 27 | Toolbar Back/Forward do nothing | Clicks were handled only by `GesturesHelper`'s release. A `Gtk.Button` claims that sequence in its own capture-phase click gesture and emits `clicked`, which nothing listened to | Connect `clicked` to `backward()` / `forward()`. Long-press claims the sequence so it still only opens the history menu |
| 28 | Sites sidebar missing on Pop!_OS 26 / GTK 4.22 (Brave homepage still loads) | `sidebar-position` defaulted to 0. Older GTK treated 0 as unset; 4.22 allocates a 0-wide pane, and the first `notify::position` saved that 0 | Open at least 50px, apply the width on map, and don't persist a collapsed position |
| 29 | Installed Eolie won't start on Pop!_OS 26.04 (COSMIC): `GLib-GIO-ERROR: Settings schema 'org.gnome.settings-daemon.plugins.color' is not installed`. `run_local.py` works | Night mode reads GNOME's night-light schema. Only GNOME ships it; meson installs the bundled copy for Flatpak only, and `run_local.py` hid the bug by reading it from `data/`. `Gio.Settings.new()` on a missing schema aborts in C, so the `try/except` never ran | `application_night.py`: `Gio.SettingsSchemaSource.lookup()` first; no auto night mode without it |
| 30 | After "clear history from…" (history popover) or retention at quit, the cleared sites were still suggested in the address bar | `clear_from()`/`clear_to()` only deleted visit times (`history_atime`); `history.search()` reads the `history` table. Only the Firefox Sync code path deleted the leftover rows, and it never ran | `database_history.py`: both delete pages with no visit left. Found while removing Firefox Sync |
| 31 | Settings → Passwords, Navigation data and Notifications sub-pages: header, list and Remove button side by side in a narrow strip; two back buttons on every sub-page (incl. Search engines) | Same trap as #26: their top-level `GtkGrid` children lost the GTK3 `<packing>` rows, so GTK4 put all in row 0. An `AdwHeaderBar` inside a navigation sub-page adds libadwaita's own back button, which also skips Eolie's back handler (search engines save there) | `<layout>` rows (header 0, search 1, content 2, Remove 3); `show-back-button=False` on the four sub-page header bars; sub-page boxes vertical ("natural size must be >= min size" warnings); clear-data label `width-chars` so its min height stays sane. `settings_subpages` checks one back arrow and a full-width header |
| 32 | Settings → Downloads: "Folder" squeezed to one letter per line (owner's screenshot, COSMIC) | The chooser button was labelled with the full path and cannot shrink; a long cloud-synced folder path took the whole row | `dialog_settings.py` `__show_chosen_file()`: button = icon + folder/file name (`Adw.ButtonContent`, `can-shrink`), full path as the row's one-line subtitle (markup-escaped) and tooltip. Same for the user script chooser. `settings_subpages` uses a long path and checks the button's share of the row |
| 33 | App icon missing in COSMIC's dock and app library after the first install (Pop!_OS 26.04) | Not an installer bug. The first install created `~/.local/share/icons`; COSMIC reads icon folders when its session starts. The "re-login" during testing had not restarted COSMIC (journal: no `cosmic-session.target` restart until later). Ruled out first: icon files, `icon-theme.cache`, desktop entry, `index.theme` in the user hicolor dir | None in code. Log out fully or restart once (README note). Confirmed by the owner after a restart with the stock install |
| 34 | TLS popover would show a Python error instead of the certificate in the Flatpak (no pyOpenSSL there) | Certificate details were read with pyOpenSSL (`crypto.load_certificate`) | `popover_tls.py` `certificate_info()`: `Gio.TlsCertificate` subject/issuer DN (`dn_value()` handles escaped commas) and `get_not_valid_after()`; debug log in `webview_navigation.py` too. pyOpenSSL and the unused python-dateutil dropped from the dependencies. Scenario `tls_certificate_info` |
| 35 | (Decision, not a bug) default user agent | Owner wants Eolie counted in site statistics before opt-in telemetry exists; this reverses #25's plain WebKit agent | `define.py` `default_user_agent(App().version)`: `Mozilla/5.0 (X11; Ubuntu; Linux x86_64) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/60.5 Eolie/<version> Safari/605.1.15`, also for search suggestions. If a site rejects it, use the per-site presets. `run_local.py` reads the version from `meson.build`. Scenario `user_agent` checks the exact string |
| 36 | About dialog showed "ExColo" under the name, where the owner wanted the tagline (owner's screenshot, 0.10.0) | `Adw.AboutDialog` shows `developer-name` under the application name | `menu_application.py`: developer name = tagline, ExColo in the comments, credits and copyright. `about` scenario checks it and shoots the dialog. Released as 0.10.1 |
| 37 | Blank start page (light-blue background, nothing else) on a laptop that had used an older Eolie: dconf still held `start-page='popular_history'`, so the new `search` default never applied (issue #1, Ubuntu 26.10) | `__on_populars_scheme()` skipped every site without a thumbnail, and `webview_artwork.py` saves thumbnails only for bookmarked pages: visited sites never showed. No message for an empty list either. Titles and URIs went into the HTML unescaped | `context.py`: a site without a thumbnail gets a tile with its favicon (`.placeholder` in `start.html`); an empty list shows a short message; titles, URIs and the close button's arguments are escaped (`html.escape`, `json.dumps`), file paths go through `GLib.filename_to_uri`. A saved `start-page` is not reset on upgrade: it can't be told apart from a choice. Scenario `populars` |
| 38 | Right-click on a sidebar site icon logged an error and showed no menu | `SitesMenu` / `MoveToMenu` are `Gtk.Grid`s and call `append`, which GTK 4 Grid does not have. The page-thumbnail middle-click menu had the same shape, and its handler was called as `(x, y, event)` while it treated the first argument as a widget | Both menus are `Gio.Menu` models shown in `Gtk.PopoverMenu`. `tools/exercise.py` `click()` drives a real pointer through Mutter RemoteDesktop plus a ScreenCast stream |
| 39 | After "Move to window", closing that page logged `TypeError: nothing connected` | The old window's destroy handler stayed connected. Dispose ran it after the site list had already disconnected its signals | `remove_webview` drops that container's destroy handler. A second disconnect in the sites sidebar is ignored |
| 40 | No obvious way to create a space. Right-click → Move to space opened an empty submenu | The only "New space…" item lived in the sidebar switcher, which with one space is a flat "D" and no arrow (the header badge stays hidden until a second space exists). Move to space listed other spaces only | The switcher always shows a menu arrow and a tooltip. Move to space ends with New space…, and saving that dialog moves the right-clicked pages into the new space |
| 41 | New/Edit space: picking a colour worked, but every swatch looked the same, so you could not see which one was selected | The swatch classes set `background-color` at user CSS priority, which covers the theme's checked style. Nothing else marked the active toggle | `dialog_space.py`: the active swatch shows `object-select-symbolic`. `application.css`: a white-and-black inset ring on `button.space-swatch:checked`, and a white check with a black outline so it reads on every palette colour. `s_spaces_ui` checks the mark moves |
| 42 | Downloads popover: clicking a finished download does nothing, and the folder button does not open the download folder (reported on a friend's machine; reproduced on Pop!_OS 26.04 / COSMIC) | `utils.open_uri()` always used `Gtk.UriLauncher`. GTK 4.18+ sends that through the OpenURI portal when the portal is available, including outside a sandbox. Portal v5 `SchemeSupported("file")` is false, so `can_launch` is false and the launch fails. The same call is the row click, the folder button, "open when done", and "save page as image" | `utils.open_uri()`: a path or `file:` URI uses `Gtk.FileLauncher` (OpenFile, which does open a folder). `mailto:` and `https:` stay on `Gtk.UriLauncher`. Scenario `downloads_popover` |
| 43 | Netscape HTML import drops every bookmark after one that has a description | `html.parser` does not close a Netscape `<DD>`, so the rest of that list becomes children of the description. The folder walk only looked at direct `DT`/`DL`/`P` children, and a folder's `<DL>` inside that `<DD>` was not seen, so the heading was treated as a tag and the links were skipped. The old importer used `findAll("dt")`, which still found them | `database_bookmarks.py`: a `<DD>` is walked like the list it swallowed, and an `<H3>` folder is recognized when its `<DL>` is inside that `<DD>`. Scenario `bookmark_import_tree` |
| 44 | Editing a bookmark to an address that already exists closes the editor and the error never appears | The refusal ran in `__on_unmap`, which is also when Back, a sidebar click, or the star popover leaves the editor. The error style was applied to a widget that was already going away. The title was saved and the old address kept | `widget_bookmark_edit.py` `commit()`: the address is checked while the editor is mapped (leaving the field, Back, or the sidebar). A collision marks the field and stays on the editor. Scenario `bookmark_library_edit` |
| 45 | Killing Eolie drops every page opened since the last clean quit | `session_states.bin` was written only from `quit()`. SIGKILL and a crash never call it. Restore session was already the switch, and it defaulted off | `Application.schedule_save_state()` writes the same file about a second after a load finishes, a tab is added or closed, or a window closes. Quit still writes immediately. Scenario `session_crash` |
| 46 | A playing tab could not be muted on its own, and Allow audio muted whichever page was on screen. Dragging a site only reordered it | `update_sound_policy()` called `set_is_muted` on the visible webview. The speaker replaced the favicon and was not a button. A drag released on no target was ignored | Mute applies to that webview. Allow audio still covers every open page of the site. A tab mute sits on top of it and is not saved. The speaker is a button on the site row and the overview card, shown while the page is audible or the tab is muted. Releasing the row on no target moves its pages to a new window; Escape does not. Scenario `tab_mute_tearoff` |
| 47 | A kill during the session save wiped the pages that save exists to keep | `session_states.bin` was opened with `"wb"`, which truncates the last good file before `dump()` finishes. A partial file then makes restore skip pins and startup pages | Write a temp file in the same directory, `fsync`, then `os.replace`. A failed write leaves the previous file |
| 48 | Dragging the only site out could destroy its window inside the drag, and putting the row back opened a new window | `remove_webview` closes an empty window immediately, while GTK still has the drag handler on that row. A release on the dragged row is `NO_TARGET` | That close waits until the drag handler has returned. A release on the same row stays put. The speaker is an overlay, so it does not widen the 50px rail |
| 49 | Idle address bar shows a ghosted "Search" through the URL (0.12.0, owner's screenshot) | The `Gtk.Entry` stays mapped under `.location-row` so popovers can parent to it. The row's background was `alpha(@headerbar_fg_color, 0.08)`, and the covered entry still had its placeholder and primary icon. User CSS forces the entry text to the header-bar foreground, so the prompt showed through, offset from the URI label | While covered, clear the placeholder and primary icon; restore both from the lock button when the entry is uncovered. `__set_primary_icon` does not paint the entry icon while covered. The row background is `mix(@headerbar_bg_color, @headerbar_fg_color, 0.08)`. The lock click reads the lock button's icon, so a covered save-password prompt still opens. `s_uribar_layout` |
| 50 | Star popover and library editor looked dead: typing did not change the title or address, the popover stayed until something closed it, and its Delete did nothing (0.12.0, owner) | GTK4 `can-focus=False` on a container keeps the container **and every child** from taking the keyboard. GTK3 meant only the container itself, and Glade set it on every container, so the editor's entries could never be focused: keys went to the page. Same trap in the search-engine dialog, the JavaScript prompt, the images popover, the Clear Data / Passwords / Notifications search, and Settings' spin buttons and custom start page. Delete checked for a `Gtk.Popover` parent and got `GtkPopoverContent`, then raised `AttributeError` | `data/*.ui`: `can-focus=False` removed from every container that holds a text field. `widget_bookmark_edit.py`: Delete goes back to the list in a `Gtk.Stack`, otherwise pops down the `Gtk.Popover` ancestor. `tools/gtk4_audit.py` section 10 flags a text field under a `can-focus=False` container. Scenarios `bookmark_star`, `bookmark_library_edit` |
| 51 | After choosing a folder in the star's popover, a click outside no longer closed it; only switching to another app did (owner, COSMIC) | The folder `Gtk.DropDown` opens its list as a second grabbing popup inside the popover. After a pick, COSMIC does not give the grab back to the popover, so it gets no "click outside" | `widget_bookmark_edit.py`: the folder button unfolds the folder list inline (`Gtk.Revealer` + `Gtk.ListBox`), so no second popup opens. Scenario `bookmark_star_toolbar` |
| 52 | Bookmark library: Edit and Delete never worked by hand, and a toolbar bookmark could not be deleted (owner) | GTK4 `Gtk.ListBox` activates a row on a single click. In the library that opened the link and closed the dialog, so no row could be selected, and right-click opened a tab. The bookmarks bar had no menu at all. Scenarios selected rows from code, so they passed | `dialog_bookmarks.py`: a click selects, a double-click or Enter opens, right-click shows Open in New Tab, Edit, Delete (`library.*` actions). `toolbar_bookmarks.py`: right-click on a link shows the same (`win.bookmark-*`); Delete asks first. Scenarios `bookmark_library_menu`, `bookmark_toolbar_menu` |
| 53 | Bookmarks bar runs off the screen with a few dozen bookmarks, and the window cannot be resized back onto the screen (owner, 0.12.1, 35+ bookmarks) | `BookmarksBar` is a `Gtk.Box`. GTK 4 sizes a box through its layout manager and does not call `do_measure` or `do_size_allocate`, so the chevron code never ran. The bar's minimum width was the sum of every bookmark (about 7,000 px for 40 of them on this machine) and `Adw.ToolbarView` uses that as the window's minimum. `bookmark_toolbar` called `refit()` itself, so it passed | `toolbar_bookmarks.py`: drop the box layout, report a one-chevron minimum, and place the children that fit. `window.py` clamps a restored size to the largest monitor, so a width saved while the bar was broken opens on the screen again. `bookmark_toolbar` checks the minimum and that a real allocation uses the chevron |
| 55 | A page that hangs freezes Eolie: nothing loads, and the window won't close (2013 MacBook Air, Haswell, Zorin OS 18, Flatpak 0.12.1; WebKit's page process at 100% on one thread from the start) | Closing a window asks every page `document.activeElement.tagName` and waited for each answer, with no timeout, so a stuck page blocked it forever. WebKit's `is-web-process-responsive` only turns false after it delivers real input (a click, a key), so a page that hangs untouched is never flagged and Eolie had no notice for it anyway | `container_responsive.py`: the window asks its visible page `0` every 3 s in a separate script world; no answer in 5 s (or WebKit's flag) = stuck: a bar "This page isn't responding" with Stop page (`terminate_web_process()`), then a "Page stopped" page with Reload (`webview_errors.py`, reason `TERMINATED_BY_API`). `try_close_webview` stops a stuck tab's process and closes it at once; window close stops and skips stuck pages and gives each other page 1 s to answer (then stops it). A closed stuck page's process otherwise kept spinning: WebKit's website data fetch asks every page process, so the Clear data dialog stayed empty (and the owner's daughter had two leftover WebKit processes). A snapshot the page could not answer is a warning, not an error. Scenario `page_not_responding`. The spinning on that MacBook itself is not explained yet |
| 54 | The Flatpak could not go on Flathub as `org.gnome.Eolie`, and `flatpak run` of it only opened a window in the owner's running `.deb` Eolie | `org.gnome.` is reserved on Flathub for GNOME's registered apps, and both packages registered the same D-Bus name. `meson.build` hard-coded the id, and the code named the icon, desktop file and Flatpak `TMPDIR` after it | meson option `app-id` (default `org.gnome.Eolie`; Flatpak `io.eolie.Eolie`): desktop file, metainfo (with `provides`/`replaces` the old id), icons and `APPID` follow it; `Application(..., base_id)` gives `App().base_id` for the window and About icon, Unity desktop id and Flatpak `TMPDIR`. Manifest renamed `packaging/flatpak/io.eolie.Eolie.json`. Tested: both meson variants, bundle registers `io.eolie.Eolie`, 0.12.2 bundle profile copied to the new id keeps history and settings |
| 56 | Accept Risk and Proceed on a certificate warning crashes (Bugsink EOLIE-2, 0.12.3, three events on 2026-12-23) | `Context.__on_accept_scheme` called `WebContext.allow_tls_certificate_for_host`. WebKit 6 moved TLS exceptions to `NetworkSession` | `context.py`: `view.get_network_session().allow_tls_certificate_for_host` with the certificate the page kept. A non-default space uses that page's session. Scenario `accept_tls` |
| 57 | A crash report was uploaded as soon as statistics were on | `before_send` returned the scrubbed event, and sentry-sdk sent it | `telemetry.py`: the hook still scrubs, writes `crash-reports/<id>.json` in the profile, and returns nothing. The next start shows one pending report. Send uploads that saved event. Don't send marks it refused and leaves the file. A failed send stays pending. The exercise app never sends. Scenario `crash_report` |
| 58 | Spell checking is on, but a Flatpak has no words to check with | Enchant 2 looks in `~/.config/enchant/hunspell` and `<system data dir>/hunspell`. The GNOME runtime's data dir is empty, and a missing host path bind-mounted over `/usr/share/hunspell` can stop the app from starting | `data/hunspell`: SCOWL `en_US` (`.dic`, `.aff`, `COPYING`). `menu_languages.py` links a pair Enchant cannot already see, the host's before ours, and replaces a dead link left by an older install. The Flatpak uses `host-os:ro`, and dictionaries under `/run/host/usr/share` are linked the same way. A dictionary Enchant already searches wins, and a link made here is removed once it does. Scenario `bundled_dictionary` |
| 59 | The interface was English only | `po/` was git-ignored and never imported, and `run_local.py` pointed gettext at `subprojects/po` | Upstream catalogs (27 languages, GPL-3.0-or-later, from gitlab.gnome.org/gnumdk/eolie-po) are in `po/`. `eolie/translations.py` writes the MO files, keeps `msgctxt`, and also installs `zh_Hans`/`zh_Hant` as `zh_CN`/`zh_SG` and `zh_TW`/`zh_HK`. `bind_translations()` binds both Python's gettext and the C library's: `Gtk.Builder` uses the second, so without it every `.ui` string stays English. Meson installs them and `run_local.py` compiles `po/locale`. Strings added since 0.9.101 stay English. Scenario `translations` |
| 60 | Eolie does not start on Python 3.15 (Fedora 45): `Database error` | `sqlite3.connect()` takes only the path as a positional argument since 3.15; the timeout was the second one | `database_history.py`, `database_bookmarks.py`, `database_settings.py`: `timeout=600.0`. Found by the Fedora 45 job in `packages.yml`, which starts the installed package |
| 61 | Ubuntu 26.04 (GTK 4.22, WebKitGTK 2.52.6): after a tab changed site, the main menu did not open (`ValueError: cannot convert float NaN to integer`); Zoom in/out raised the same. Found by CI's 26.04 job, not by hand | `WebView.get_zoom_level()` returns NaN after a cross-site navigation, even right after `set_zoom_level(1.0)`. Eolie never sets NaN; same WebKit version on 24.04 (GTK 4.14) reports 1.0. Also upstream: `zoom_in/out` compared `urlparse().netloc` with "http", which is never true | `webview.py` `get_zoom_percent()`: the zoom level when finite, else the site's saved zoom, else the window's. Used by `menu_toolbar.py`, `zoom_in/out`, `container_reading.py`. Scenario `s_zoom` |
| 62 | A site with a bad certificate sometimes showed "Failed to load this web page" without Accept Risk and Proceed (6 of 40 loads) | WebKit reports some refused certificates as `load-failed` with `Gio.IOErrorEnum.CANCELLED` and never emits `load-failed-with-tls-errors`. Stop and a new navigation give `WebKit.NetworkError.CANCELLED` (302) instead | `webview_errors.py` | Load the page again on that error, at most 4 times in a row. `s_accept_tls` loads 20 bad certificates |
| 63 | Every install, including the Flatpak, the RPM and the Arch package, told sites it was Ubuntu | `default_user_agent()` hardcoded `X11; Ubuntu; Linux x86_64`. Ubuntu's WebKit is built with `USER_AGENT_BRANDING=Ubuntu` (confirmed on Pop!_OS 26.04). Debian's packaging adds that flag only for Ubuntu (`dpkg-vendor --derives-from Ubuntu`), and Debian left branding off on purpose. Fedora removed its branding in 2022. The GNOME runtime's WebKit is unbranded. Guessing from os-release would still call a Debian install Ubuntu, and would rewrite the CPU WebKit already reports | `define.py`: read `WebKit.Settings.get_user_agent()` once and insert `Eolie/<version>` before `Safari/`. The parenthesis stays the library's. Scenario `user_agent` |
| 64 | Save passwords offered a login while the setting was off | `add_credentials` never read `remember-passwords` | Return before any keyring lookup. `stats_passwords` checks the offer only. The Save click still writes the real keyring, so that stays a hand check |
| 65 | The spell-checking switch did nothing after startup | The WebKit flag was set once, from the setting at startup | `context.py` follows `changed::enable-spell-check`. `stats_spell`. Underlining on a page is still a hand check |
| 66 | With Restore session off, a later start could open the saved pages. A restore with no window also raised `UnboundLocalError` | `__restore_state` always read `session_states.bin`. `window` was only assigned inside the loop that walks that file | Read the file only while `remember-session` is on. `window` starts as `active_window`, and startup pages are skipped when there is still no window. `stats_session`. `spaces_old_session` and `spaces_restore` turn the setting on, because that is when a file is opened |
| 67 | A login never finished, or WebKit crashed, on the submit alert | `dialog.close()` inside the `script-dialog` handler crashes this WebKit. Leaving the dialog open means `alert()` never returns, so the form never navigates | `webview_signals_js.py`: ref the dialog, close it on the next idle, then unref. `stats_passwords`, `js_dialogs` |
| 68 | Turning a content blocker off left the old rules matching. A cancelled filter save was logged as an error and put the old list back | Each rebuild added another filter and removal dropped only the newest. `Gio.IOErrorEnum.CANCELLED` scheduled `update()` | `__publish_filter` replaces the previous filter. A cancelled load or save returns. `__apply_content_filters` clears every filter, then adds the ones that are on. `stats_ads`, `stats_popups` |
| 69 | Night mode left a page with no stylesheet on the light background. A content rule for the next page did not apply to that page | The dark sheet was added only after GetCSS found a stylesheet, and these pages have none. The next document uses the filters and the sheet that are already on the view when `stop_loading()` runs | `night_mode()` puts the `#353535` sheet on and reloads http(s) bypassing the page cache. `load_uri` applies the enabled filters and that sheet before `stop_loading()`, for the address about to load. `stats_night`, `stats_ads`, `stats_scripts`, `stats_phishing` |
| 70 | Clear data listed nothing after the suite had stopped a hung page | Night mode reloads every http page, including one showing "Page stopped". The hung script ran again, and website-data fetch waits on that process | A page we replaced with an error document is not reloaded when night mode toggles. The address-bar reload still loads it. `page_not_responding` watches that the title stays "Page stopped" and the process stays responsive. It does not require `is_loading()` to clear: on the Ubuntu 24.04 runner that flag stays true for more than 10 s after the title is already set (WebKit 2.52.6, same build as 26.04, where the load does finish). `clear_data` Superseded by note 77: night mode no longer reloads anything |
| 71 | Spell checking is on, and WebKit's language list is empty (CI, both Ubuntu images: `stats_spell`) | The locale is `C` / `C.UTF-8`. `update_spell_checking` gave WebKit that code. It is not a Hunspell dictionary (`hunspell-en-us` and the bundled `en_US` are), so the list stays empty and nothing is underlined | `default_spell_languages()`: the locale when that dictionary is installed, otherwise one for the same language, otherwise `en_US`, otherwise the first installed dictionary. A site that saved its own list is left alone. The language menu checks the same default. `stats_spell` |
| 72 | F9 did nothing while a page was open, then worked on the next start. There was no button for it | The F9 accelerator runs after the focused widget. The page takes the key, so the column never moves. A second press, once one does land, puts the column back, and it looks like the key is dead. The only other control was the application menu | F9 is handled on the window before the page sees it, and it is no longer an accelerator, so one press cannot be counted twice. The header's first button is the panel icon (`sidebar-show-symbolic`). It hides the column and gives that width to the page, and it stays so the column can come back. The menu check follows the same setting. Fullscreen keeps the column hidden, including when the button turns the setting on, and leaving fullscreen applies that setting. The fullscreen header drops its settings handler when it is discarded. Holding F9 toggles once, on release. Scenario `hide_sidebar`. Tried by hand 2026-12-25: the button and F9 both hide the column and bring it back |
| 73 | A floccus XBEL file needs integer ids, a lock beside the file, and tags in floccus' own metadata. `id="NaN"` makes floccus duplicate folders. An encrypted file is not XML, and replacing it with plain XBEL would wipe it | Floccus writes `<bookmark href id>` and `<folder id>`. Tags are `<info><metadata owner="https://floccus.org"><tag>`. The lock body is `<html><body>I am a lock file</body></html>` and a lock younger than 15 minutes means a sync is in progress. Ids are a separate space from Eolie's guids, because a guid is also a folder's address | Bookmark schema 3 adds `bookmarks.sync_id` and `bookmark_sync` for the three roots (`database_upgrade.py`, fresh `CREATE` too). `bookmark_xbel.py` parses and writes the file and refuses `<!ENTITY`. Export takes the lock, writes `path.temp`, then replaces the file. A fresh lock or a non-XBEL file blocks that write. Import updates matching rows and does not delete local bookmarks the file omits. A folder titled Mobile Bookmarks under Other Bookmarks is written at the top level, where floccus puts phone bookmarks. Scenario `bookmark_xbel` |
| 74 | Clicking the address bar crashes when no page is showing (Bugsink EOLIE-3, eolie@0.12.6, one event on 2026-12-25) | `UriEntry.focus()` reads `container.webview.uri`. That page is `None` after the showing page is removed and before the next one is shown. The click is queued with `GLib.idle_add`, so it runs in that gap. Closing the suggestions that click opens then called `grab_focus()` on the same missing page. The keyboard path already returned when there was no page | `widget_uri_entry.py`: `focus()` focuses the entry and skips the URI when there is no page. Closing the suggestions moves focus off the covered entry, puts the search placeholder back, and Escape, Return and typing no longer touch the missing page. Scenario `address_bar_no_page` |
| 75 | Strict snap reached the window, then died with `IOT instruction (core dumped)` while building the ad filter (Pop!_OS, webkitgtk-6-gnome-2404 2.55.2). The `.deb` on the same machine (WebKitGTK 2.52.6) compiles that list | `ContentBlocker._save_rules` runs on a worker and calls `UserContentFilterStore.save` there. 2.55 checks `css-display-none` selectors on the calling thread (`isValidCSSSelector`) and aborts off the main thread. One such rule is enough. The same 45,962-rule EasyList compiles on the main thread (about 3 s) | `content_blocker.py`: `save()` hops to the main thread. The worker still builds the JSON |
| 76 | Snap toolbar buttons had no icon (new tab, tabs, lock, fullscreen, sidebar) | The desktop portal asks for the Cosmic icon theme. That theme is not in the snap. `gtk-4.0/settings.ini` does not override the portal. Icons that exist in hicolor still drew | `application.py`: inside a snap, if those icons are missing, set `gtk-icon-theme-name` to Adwaita. Adwaita ships with gnome-46-2404. The desktop theme is not changed |
| 77 | Switching night mode reloaded every open page and threw away typed text. With automatic night mode that happens by itself at sunset | Note 69 added a reload because the page on screen was thought not to change. It does: WebKit applies a user stylesheet added or removed on a page that is already open | `webview_night_mode.py`: no reload, and the error-page flag that guarded it is gone. GetCSS.js keeps watching after night mode is off, so `populated` adds nothing then. Each page gets its own time at COMMITTED: the page being left still reports stylesheets after STARTED, and they coloured the next page. `reset()` goes with it, or a page sharing the last one's stylesheet stays light. Scenarios `night_mode_keeps_text`, `night_mode_shared_css` |
| 78 | XBEL: a control character in a title made a file no reader opens. Exporting 2,000 bookmarks froze the window for 3 s. A file that is not XBEL was refused without a word | ElementTree writes characters XML 1.0 does not allow. Each new id was its own commit | `bookmark_xbel.py` drops those characters, `export_xbel` stores all ids in one commit before it writes the file, and the import shows a message. Closing a save dialog no longer logs a warning (`Gtk.DialogError.DISMISSED`, not a `Gio.IOErrorEnum`). Scenario `bookmark_xbel_limits` |
| 79 | A download fails with `TypeError: Argument 0 does not allow None` | `GLib.get_user_special_dir()` returns None when the desktop sets no download folder | `download_manager.default_download_dir()` falls back to `~/Downloads` and creates it. Scenario `download_no_folder` |

## 5. Known Issues & Technical Debt
1. **Idle CPU 6–10%** on the start page after fix #8. No Python callback is looping; profile GTK rendering / CSS animations / the `populars:` page.
2. **Popover warnings** — `Tried to map a grabbing popup with a non-top most parent` when the app opens a popover itself (download notice, reader button) while another popup is open.
3. **GStreamer Warnings** — Range-check failures in media pipeline. Audio/Video playback needs testing.
4. **Firefox Sync** — Removed in 0.10.0. Mozilla's login no longer works with it.
5. **Passwords** — `stats_passwords` checks that the offer follows the setting. Clicking Save still writes the real keyring, so that part is a hand check.
6. **Remaining `hasattr` guards** in `context.py` (sandbox, cookie fallback) should become direct WebKit 6 calls.
7. **CodeQL, reviewed 2026-12-25 and left.** Alerts 1 and 2 are the same `ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)` in `s_accept_tls` (`tools/exercise.py`), used for two localhost sockets. The context does not set a minimum of TLS 1.2. OpenSSL security level 2 refuses TLS 1.0 and 1.1, the server is `127.0.0.1` only, and this file is not installed. Alert 3 is `_fixRelativeUris` in vendored `data/Readability.js`: it drops a link only when the address starts with `javascript:`. Current Mozilla Readability has the same check. `vbscript:` does nothing in WebKit. A `data:` link in reader mode is forwarded to the main tab, and that link came from the page already open. Do not fork Readability for this. If it is touched later, refuse `javascript:` and `data:` in the reader click handler.

## 6. Optional Dependencies (non-fatal)
- Firefox Sync's Python libraries (`PyFxA`, `pycrypto`, `requests_hawk`) are not used. Sync was removed in 0.10.0.
- `GtkSpell` — spellcheck (optional, gracefully skipped)
