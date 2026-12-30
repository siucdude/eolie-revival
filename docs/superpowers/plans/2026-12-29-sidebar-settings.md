# New sidebar and settings page: implementation plan

> **For agentic workers:** implement this plan task by task, in order. Steps use
> checkbox (`- [ ]`) syntax: tick them in this file as you go. If your tool has
> superpowers:executing-plans, use it. Read `AGENTS.md` first.

**Goal:** The sidebar shows one line per site, a card for the space and a row with
history, downloads, closed pages and settings. Settings open in the page area, in
named categories, with a search.

**Architecture:** The sidebar stays `SitesManager`; its rows change, and two new
widgets go above and below the list. `SettingsDialog` becomes a widget, shown as a
third child of the container's stack, beside the pages and the overview. It is not
a web page and not in the list of sites. Its logic (keys, choosers, sub-pages)
stays; the layout and the search are new.

**Tech stack:** Python, GTK 4.14, libadwaita 1.5. No new dependency.

**Spec:** the decisions below and the clickable mockup
`2026-12-29-sidebar-settings-mockup.html` (open it in a browser; "Proposed", "In the
page"). Where they differ, this file wins.

**Where:** branch `feat/sidebar-settings`, worktree `~/code/eolie-revival-ui`. Start
after `feat/totp` and the small address bar features are on `gtk4-migration`, and
merge that branch in first: all of them change `window.py`, the Passwords page or
`tools/exercise.py`. Commit there. Don't push, merge, tag or release: the owner does
that after a hand test.

## Decisions

The owner, 2026-12-29, from the mockup: settings **in the page**, **one line per
site**, the **bottom row** as shown. The ideas come from the Heion browser. No code or
pictures of it are used.

1. **Rows:** icon, site name, number of pages, on one line. Speaker and close button
   at the end. The close button shows when the pointer is over the row, and does
   what a middle click does today (it asks before typed text is lost).
2. **Narrow sidebar (60 px and less):** icons only, as today. No close button. The
   bottom row becomes a column.
3. **Space card:** a square in the space's colour with its emoji or first letter,
   the name, the number of pages, and "+" for a new page in this space. A click on
   the rest opens today's menu of spaces. It replaces the colour bar at the edge.
4. **The space badge in the header** shows only while the sidebar is hidden, and as
   before only from the second space on.
5. **Colour:** the space's colour is on the card and on the mark of the current site.
   Buttons and switches keep the desktop's accent colour. (The mockup colours them
   too. That needs named colours per window, and is not worth it now.)
6. **Downloads** move from the header into the bottom row and are always there. With
   the sidebar hidden, or in fullscreen, the header button works as today.
7. **Closed pages** are today's "…" menu, with an icon that says so.
8. **Settings** take the place of the page. The sidebar stays. Opening settings again,
   Escape, Ctrl+W, a click on a site, a new page, another space, the overview or an
   address typed in the address bar leave it. The page behind is not reloaded.
9. **Categories:** General, Appearance, Start page, Tabs & Sidebar, Search, Privacy,
   Passwords, Websites, About. "Sync" and phishing protection get their place when
   they exist: nothing is shown that does not work yet.
10. **Not in this version:** split view, new-tab pictures, moving the rest of the
    header buttons.

## Global constraints

- GTK 4.14+, libadwaita 1.5+. Not `Adw.Sidebar` (1.9), `Adw.PreferencesPage.get_group`
  or `Adw.PreferencesGroup.get_row` (newer than 1.5). `Adw.NavigationView`,
  `Adw.NavigationSplitView` and `Adw.BreakpointBin` are fine.
- No GSettings key is renamed or removed. No new key is needed.
- The sidebar can be 50 px wide. No row may ask for more: the pane would grow and save
  the new width (see the note on the speaker button in `sites_manager_child.py`).
- Every visible text goes through `_()`. Reuse today's texts, which are translated.
- New files: `Copyright (c) 2026 ExColo <hello@eolie.io>` with the GPL header, and new
  `.ui` files in the `install_data()` list of `data/meson.build`.
- Code style, commit prefixes and "failing scenario first": `AGENTS.md`.
- Never run the app under `dbus-run-session` on the owner's desktop.

## Review focus

Each one has its test in the task named.

1. A 50 px sidebar with a speaker, a download running and a count of 12 pages: nothing
   is cut off and the pane does not grow (tasks 1 and 3).
2. Ctrl+R, Ctrl+F, Ctrl+P, zoom, or the star while settings are open must not act on
   the hidden page (task 4).
3. Settings open in two windows, and a value changed in the menu or in the other
   window: both show the value as it is (task 5).
4. A long site name, or one with a port (`localhost:8080`): cut with "…", and the
   tooltip has all of it (task 1).
5. A search word that is only in the translation, or with other accents or capitals:
   found (task 6).

## Files

| File | What changes |
|---|---|
| `data/SitesManagerChild.ui`, `eolie/sites_manager_child.py` | One line per site, close button |
| `eolie/widget_space_switcher.py` | `SpaceSwitcher` becomes the content of the card |
| `eolie/widget_space_card.py` (new) | `SpaceCard`: switcher and "+" |
| `eolie/widget_download_button.py` (new) | `DownloadButton`: icon, progress, popover. Taken out of `toolbar_end.py` |
| `eolie/widget_sidebar_footer.py` (new) | `SidebarFooter`: the bottom row |
| `eolie/popover_history.py` (new) | `HistoryPopover` |
| `eolie/database_history.py`, `eolie/download_manager.py` | `get_recent()`; the Unity badge |
| `eolie/sites_manager.py` | Puts them together, tells them the width |
| `eolie/widget_space_badge.py`, `eolie/toolbar_end.py` | Only while the sidebar is hidden |
| `eolie/container_settings.py` (new) | `SettingsContainer` mixin: open and leave |
| `eolie/container_expose.py`, `eolie/container_stack.py`, `eolie/window.py`, `eolie/menu_application.py` | Leave settings, shortcuts |
| `eolie/settings_view.py` (from `eolie/dialog_settings.py`, `git mv`), `data/SettingsView.ui` (from `SettingsDialog.ui`) | The widget and its categories |
| `eolie/settings_search.py` (new) | The search, without GTK |
| `eolie/dialog_user_scripts.py` | Gets the view in place of the settings window |
| `data/application.css` | Looks |
| `tools/exercise.py` | Scenarios; the ones that open `SettingsDialog` |

---

### Task 1: One line per site

**Files:** `data/SitesManagerChild.ui`, `eolie/sites_manager_child.py`,
`data/application.css`; test in `tools/exercise.py`.

**Produces:** `SitesManagerChild.close_button -> Gtk.Button`; `show_label(show: bool)`
as today, which now also decides whether the close button may appear.

- [x] **Step 1:** scenario `s_sidebar_rows`. Open three pages on two sites, one of them
  `localhost` with a port, and set the pane to 220:
  - icon and name of a row overlap in height (one line), the name is right of the icon
  - the site with two pages shows `2`, the other shows no number
  - the tooltip has the whole address with the port
  - `close_button` is hidden, shown after the row's motion controller says "enter",
    hidden again after "leave". Clicking it closes all pages of the row, and
    `current()` is a page of the other site
  - with a page that has typed text, the click asks first (see
    `s_close_typing_page`)
  - at 50: no name, no close button, `container.get_position()` still 50 with the
    speaker visible and 12 pages in the row
- [x] **Step 2:** it fails.
- [x] **Step 3:** in the `.ui`, `netloc_label` goes to row 0, column 1, with
  `hexpand`; the `LabelIndicator` (attached in Python) to column 2. Keep the unread dot
  it draws. The close button goes into a `Gtk.Box` at the end of the overlay, beside
  the speaker. `__audio_hit()` becomes a check for both, so that a click on either does
  not also select the row. Both stay out of the measured width. Row height 40 px; the
  current row (`:visited`) gets a card background and a 4 px mark at the start edge.
- [x] **Step 4:** it passes, and `sites_sidebar`, `sidebar_reorder`, `sidebar_menu`,
  `tab_mute_tearoff`, `hide_sidebar`. Look at it with `EXERCISE_SHOTS`, light and dark.
- [x] **Step 5:** commit: `feat: one line per site in the sidebar`.

### Task 2: Space card

**Files:** create `eolie/widget_space_card.py`; modify `eolie/widget_space_switcher.py`,
`eolie/sites_manager.py`, `eolie/widget_space_badge.py`, `data/application.css`.

**Produces:** `class SpaceCard(Gtk.Box)` with `__init__(self, window)`,
`set_compact(self, compact: bool)`, `update(self)`, `set_count(self, count: int)`,
and `new_page_button -> Gtk.Button`. `Container.update_page_count()` calls
`sites_manager.set_page_count(count)`, which calls `set_count`.

- [x] **Step 1:** scenario `s_space_card`:
  - name, number of pages of this space only, and the class `space-cN` of its colour
  - "+" opens the start page as a new page in the window's space, and the count goes up
  - switching to a second space changes name, number and colour, and the current row's
    mark has that colour
  - compact: the square and "+" under it, no name, 50 px wide
  - the header badge: hidden with the sidebar shown; after `show-sidebar` is set to
    false, visible with two spaces and still hidden with one
  - update `s_spaces_ui`: the colour bar is gone, and the badge follows the rule above
- [x] **Step 2:** it fails.
- [x] **Step 3:** write it. The colour class goes on `SitesManager` itself; the square
  and the row mark take it from there in the CSS. The letter on
  the square is black for `space-c0` to `space-c3` (white has a contrast of only 2.2 to
  3.8 there) and white for `space-c4` to `space-c7` (4.7 or more).
  `SpaceBadge` listens to `changed::show-sidebar`. In fullscreen the sidebar is hidden
  too, so the badge shows there: use `sites_manager`'s `notify::visible`, which covers both.
- [x] **Step 4:** it passes, and every `spaces` scenario. **Step 5:** commit:
  `feat: a card for the space, with its pages and a new-page button`.

### Task 3: Bottom row

**Files:** create `eolie/widget_download_button.py`, `eolie/widget_sidebar_footer.py`,
`eolie/popover_history.py`; modify `eolie/toolbar_end.py`, `eolie/popover_downloads.py`,
`eolie/sites_manager.py`, `eolie/database_history.py`, `eolie/download_manager.py`.

**Consumes:** nothing from tasks 1 and 2.

**Produces:**
- `class DownloadButton(Gtk.Overlay)`, `__init__(self, window)`, `button ->
  Gtk.ToggleButton`. It has the `ProgressBar`, the timer, `show_download(download)`
  and `_on_download_button_toggled` that `ToolbarEnd` has today.
- `class SidebarFooter(Gtk.Box)`, `__init__(self, window)`, `set_compact(compact:
  bool)`, and the properties `history_button`, `download_button`, `closed_button`,
  `settings_button`.
- `class HistoryPopover(Gtk.Popover)`, `__init__(self, window)`.

Tooltips: "History", "Downloads", "Closed pages", "Preferences".

- [x] **Step 1:** scenarios:
  - `s_sidebar_footer`: four buttons in a row; compact: in a column, 50 px wide, and the
    site list still scrolls in a window 400 px high. "Closed pages" opens
    `App().pages_menu` after a page was closed. The settings button activates
    `win.shortcut` with `settings`.
  - `s_sidebar_downloads`: the button is there without any download. During one, the
    progress shows on it and the "Downloading" notice points at it. Clearing the list
    leaves the button. With the sidebar hidden, the header's button shows during a
    download and not after clearing, as today. Never both at once.
  - `s_history_popover`: the ten newest different addresses, newest first, with title and
    site. A click loads the page in the current tab, a middle click in a new one.
    "All history" does what Ctrl+H does. Private pages are not in it. Empty history: "No
    history yet".
- [x] **Step 2:** they fail.
- [x] **Step 3:** write them. One `DownloadButton` in the footer, one in `ToolbarEnd`;
  `App().download_manager` tells both. `App().update_unity_badge()` must be called once
  per tick, not twice: move it out of the button into `DownloadManager`. The "Clear"
  button of the popover hides only the header's. History comes from a
  new `DatabaseHistory.get_recent(self, limit: int) -> [(int, str, str)]` (id, title,
  uri), by last visit: `search()` sorts by the length of the address.
- [x] **Step 4:** they pass, and `download`, `downloads_popover`, `private_download`,
  `history`, `fullscreen`. **Step 5:** commit:
  `feat: history, downloads, closed pages and settings below the sites`.

### Task 4: Settings in the page

**Files:** create `eolie/container_settings.py`; rename `eolie/dialog_settings.py` to
`eolie/settings_view.py` and `data/SettingsDialog.ui` to `data/SettingsView.ui`; modify
`eolie/container.py`, `eolie/container_expose.py`, `eolie/window.py`,
`eolie/menu_application.py`, `eolie/dialog_user_scripts.py`, `data/meson.build`.

**Produces:**
- `class SettingsView(Adw.Bin)`, `__init__(self, window)`, `show_category(self, name:
  str, key: str = "")`, `push_subpage(self, page: Adw.NavigationPage)`,
  `pop_subpage(self) -> bool`. Category names: `general`, `appearance`, `start`, `tabs`,
  `search`, `privacy`, `passwords`, `websites`, `about`.
- `Container.show_settings(self, category: str = "", key: str = "")`,
  `Container.leave_settings(self)`, `Container.in_settings -> bool`.

- [x] **Step 1:** scenario `s_settings_in_page`:
  - the menu item, Ctrl+, and the gear open it: `in_settings`, the sidebar visible, no
    new window in `App().get_windows()`, no new row in the sidebar, page count unchanged
  - the address bar shows "Settings" and no lock, star or reader icon
  - each way of decision 8 leaves it, and the page behind has not loaded again (count
    `load-changed` STARTED) and has its scroll position
  - Escape: a sub-page goes back first, then the search is cleared, then settings close
  - Ctrl+W closes settings, not the page. Ctrl+F goes to the settings search. Ctrl+R,
    Ctrl+P, Ctrl+Shift+S, Ctrl+Shift+C, back, forward and the zoom keys do nothing to the page
  - closing and opening again ten times leaves one `SettingsView` (weak references)
  - a page that asks for something meanwhile (JS dialog, permission): its dialog does
    not appear over the settings before they are left
- [x] **Step 2:** it fails.
- [x] **Step 3:** first the move alone: `git mv`, class and names, one `Adw.NavigationView`
  in place of the window's sub-pages, the two `AdwPreferencesPage` still as they are.
  Remove `Adw.PreferencesWindow`, its Escape controller and its size. The view is made
  when it is opened and disposed of when it is left, as the dialog was.
  `ExposeContainer` adds it to its stack as `settings`. All leaving goes through
  `leave_settings()`, called from `set_visible_webview()`, `set_expose(True)` and
  `load_uri()`. In `Window.__on_shortcut_action`, one test at the top handles
  `in_settings`: a table of the names that are allowed, and what `close_page`, `find`
  and `settings` do instead.
- [x] **Step 4:** scenarios that open the dialog use a helper `_open_settings()` that
  returns `(view, root)`, and `_leave_settings()` in place of `root.close()`. It passes,
  and all `settings`, `user_scripts`, `telemetry`, `passwords`, `clear_data` and
  `search_engines` scenarios. **Step 5:** commit: `feat: settings open in the page area`.

### Task 5: Categories

**Files:** `data/SettingsView.ui`, `eolie/settings_view.py`.

**Consumes:** `show_category()` from task 4.

Widgets keep their ids. Only their place changes:

| Category | Group: settings |
|---|---|
| General | Startup: Restore session, Ask before quitting. Downloads: Folder, Automatically open downloaded files |
| Appearance | Pages: Auto switch to night mode, Default zoom level. Fonts: Use system fonts, the three fonts, Minimum font size |
| Start page | New pages: Start page, its custom address, Shown bookmarks |
| Tabs & Sidebar | Sidebar: Show the sidebar (`show-sidebar`), Show site names (width over 60). Toolbar: Bookmarks toolbar. Spaces: one row per space, a click opens `SpaceDialog`, and "New space…" |
| Search | Search engines, Suggestions |
| Privacy | Tracking: do not track, Accept cookies. Stored data: Navigation data, Clear personal data. Help improve Eolie, with its text |
| Passwords | Remember passwords, Saved passwords with their 2FA codes |
| Websites | Pages: Autoplay videos, Notifications. For the curious: User scripts, Developer tools |
| About | Version, Release notes, Report a problem, and the update notice's link when there is one |

- [x] **Step 1:** scenarios:
  - `s_settings_categories`: every id of the old file is there once, and in the category
    of this table; clicking each category shows it, with its name as the heading.
    `show_category("privacy")` opens there. The last category is not remembered.
    Below 600 px the list is a page of its own with a back button.
  - `s_settings_live`: two windows with settings open. Changing the sidebar, bookmarks
    toolbar, night mode or default zoom from the menu, F9 or the other window changes
    the switch in both, and no value is written twice.
- [x] **Step 2:** they fail.
- [x] **Step 3:** an `Adw.NavigationSplitView` in an `Adw.BreakpointBin` (collapsed below
  600 px), a `Gtk.ListBox` with `navigation-sidebar`, and one `Adw.PreferencesPage` per
  category in a `Gtk.Stack`. Switches follow `changed::KEY`; disconnect when the view is
  left. "Show site names" sets the pane to 220 or 50 through a new
  `Container.set_sidebar_wide(wide: bool)`.
- [x] **Step 4:** they pass, and all `settings` scenarios.
  `python3 tools/gtk4_audit.py` reports 0 (section 10: text fields that ignore typing).
  **Step 5:** commit: `feat: settings in nine categories`.

### Task 6: Find a setting

**Files:** create `eolie/settings_search.py`; modify `eolie/settings_view.py`.

**Produces:** `class SettingEntry` with `title`, `subtitle`, `category`, `group`,
`words`, `key` (all `str`); `find_settings(entries: [SettingEntry], text: str) ->
[SettingEntry]`.

- [x] **Step 1:** scenarios:
  - `s_settings_search`, without GTK: all words must match, in any order, in title,
    subtitle, group, category or extra words. Capitals and accents don't matter
    (`utils.noaccents`). A match in the title comes first. Empty text: nothing.
  - `s_settings_search_page`: "history" lists "Navigation data" and "Clear personal
    data" with their category. A click, or arrow down and Enter, opens the category,
    scrolls the row into view and marks it for a moment. "zzz" says "Nothing found".
    Typing goes on in the field while the list changes. With French texts (see
    `s_translations`), a French word finds the same setting.
- [x] **Step 2:** they fail.
- [x] **Step 3:** entries are read from the rows of the built page, so a new row is found
  without more work. Extra words are a table in `settings_view.py`, translated: dark,
  theme (night mode); homepage, new tab (start page); bigger, text size (zoom);
  history, delete (stored data); cookies; extensions (user scripts); 2FA, authenticator
  (passwords); download folder. Never the contents: no saved login, site or script name
  in the search.
- [x] **Step 4:** they pass. **Step 5:** commit: `feat: find a setting by name`.

### Task 7: Finish

- [ ] The whole suite, once per 4 scenarios at a time at most; `tools/ci-docker.sh`, or
  GitHub's run after the owner allows the push. Smoke test: exit 124.
  The desktop suite ran four scenarios at a time, and the headless pointer run is still
  waiting because Docker is not installed and the branch has not been pushed.
- [x] Pictures with `EXERCISE_SHOTS`: sidebar wide and narrow, each category, light and
  dark, a right-to-left language. Compare with the mockup.
- [x] `docs/ROADMAP.md`, `docs/WEBSITE_BRIEF.md` (texts about spaces and settings),
  `AGENTS.md` (architecture table), `MAINTAINER_NOTES.md` for each bug found.
- [x] New texts into the translation template, the way `po/` is updated today.
- [x] Don't take new store screenshots before the owner has tried it.

## Hand test for the owner

1. Drag the edge of the sidebar to narrow and back. Names, card and bottom row follow.
2. Close a site with the button on its row. Bring it back with the arrow in the bottom row.
3. Start a download. Watch the bottom row, then hide the sidebar and look at the header.
4. Switch the space from the card. Colour, name and number change. "+" opens a page there.
5. Open settings from the gear. Look for "dark". Change it. Click a site: the page is as
   you left it.
6. Press Escape in settings, and Ctrl+W: only the settings go.
7. The same with the narrow sidebar, in dark, and in a small window.
