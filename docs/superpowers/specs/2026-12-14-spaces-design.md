# Spaces: separate projects with separate logins

Status: design, 2026-12-14. Not started.

## Why

The user runs several projects at once (for example work and personal) and
wants them kept apart in one browser: only the pages of the project at hand
in view, and each project signed in to its own accounts (work Gmail in Work,
personal Gmail in Personal, both open at the same time, no signing out).
Their words: "separate but same": separate spaces, one browser.

Prior art they pointed at: Firefox tab groups. The design follows two open
source projects instead, for ideas only (no code: both are Firefox
internals): Zen Browser's Workspaces (sidebar switcher, emoji icon per
space, swipe to switch) and Firefox Multi-Account Containers (separate
logins per container, colour marker).

The user also asked for right-click on a sidebar icon to close it. That menu
exists but is broken (see "Sidebar right-click menu"); it is part of this
work because it gains a "Move to space" item.

## Goals

- Named spaces, each with a colour and an optional emoji icon.
- Each window shows one space at a time. The sidebar lists only that
  space's pages, and the page overview (Alt+E) only those too.
- Each space has its own login store: cookies, local storage, IndexedDB,
  service workers, HTTP cache. A site signed in in one space is signed out
  in another.
- Switch spaces from a switcher at the top of the sidebar and by keyboard.
  Switching is instant: other spaces' pages stay open in the background.
- New pages open in the space of the window they are opened from. Pages a
  page opens (links in new tabs, window.open) stay in that page's space.
- Move a page or a whole site to another space (it reopens there; see
  constraints).
- Remember everything across restarts: spaces, their order, which page is
  in which space, and which space each window was showing.
- Right-click a sidebar site icon: Close, Move to space, Move to window,
  Pin, (Modify user agent when developer extras are on).

## Non-goals (first version)

- Separate history, bookmarks, saved passwords or settings per space.
  These stay shared: typing in the address bar finds pages from any space.
  (Agreed with the user; separate history may come later.)
- "Always open this site in space X" (Multi-Account Containers' feature).
  Worth doing later; design so it can be added (a space lookup by netloc
  at the point a URI from outside is opened).
- Firefox Sync of spaces.
- Folding groups inside the sidebar (the user chose switching over
  folding).

## Anti-goals (a failure even if it works)

- Losing the user's existing logins. Today's login store must become the
  "Default" space's store, untouched.
- Changing anything for someone who never creates a second space: with
  one space the switcher is the only visible addition, and it may be
  small. (The header-bar badge appears only from the second space on.)
- Pages leaking between spaces: a page from Work showing in Personal's
  sidebar, or a Work page silently using Personal's logins.
- Losing pages or spaces on a crash or an older session file
  (session_states.bin written before spaces existed must still restore,
  all pages into Default).

## Constraints (from the code and WebKit)

- WebKit 6 fixes a page's login store (WebKit.NetworkSession) when the page
  is created; it cannot be changed. So a page moved to another space is
  re-created there (same URI, reloaded; back/forward history is carried
  over with the session state, as session restore already does). The user
  may need to sign in to that site in its new space. This is the point of
  separate logins, but the UI must not pretend the move is seamless:
  say once, in the move confirmation or a toast, that the page reloads
  with that space's logins.
- Today every normal page gets its own WebKit.WebContext
  (eolie/webview.py `WebView.new`) and shares
  `WebKit.NetworkSession.get_default()`. Private pages use
  `NetworkSession.new_ephemeral()` (`WebView.new_ephemeral`). Pages opened
  from a page use `related_view` and inherit its session: this keeps
  child pages in the parent's space for free.
- A space other than Default gets `WebKit.NetworkSession.new(data_dir,
  cache_dir)` under `EOLIE_DATA_PATH/spaces/<id>/` and
  `EOLIE_CACHE_PATH/spaces/<id>/`, created once per space and shared by
  all its pages (one session object per space, not per page). Its cookie
  manager gets the same setup as Default's in eolie/context.py (accept
  policy from settings, SQLite persistent storage at
  `COOKIES_PATH % (EOLIE_DATA_PATH, <id>)`; the existing
  `cookies_default.db` naming already allows this), and favicons enabled
  on its data manager.
- Code that reaches the login store through
  `NetworkSession.get_default()` must use the page's or the current
  space's session instead: eolie/context.py (cookie setup, download
  routing already per session), eolie/dialog_clear_data.py,
  eolie/popover_downloads.py (re-download), plus anything else the
  builder finds (grep `get_default()`, `get_cookie_manager`,
  `get_website_data_manager`).
- Session restore pickles `WindowStateStruct` / `WebViewStateStruct`
  (eolie/window_state.py, eolie/webview_state.py) into
  `EOLIE_DATA_PATH/session_states.bin`. New fields must default when an
  old pickle lacks them.
- Development runs use `EOLIE_PROFILE=eolie-dev`; tests run in a temp
  profile via tools/exercise.py and must never touch the real profile or
  keyring.
- GTK 4 / libadwaita patterns already used in the app (Adw dialogs,
  Gtk.PopoverMenu, Gio actions). Key controllers on entries need the
  CAPTURE phase (see AGENTS.md "GTK4 traps").

## Approaches considered

1. **Spaces inside the window (chosen).** A switcher in the sidebar; each
   page is tagged with its space; the sidebar and overview filter by the
   window's current space; each space has its own NetworkSession. Matches
   "separate but same" exactly. Most work: session restore, sidebar,
   overview, menus and every default-session user change.
2. **Each space is its own window.** A named, coloured window with its own
   session; reuses "Move to window". Much less code, but switching is
   Alt+Tab and windows are easy to confuse. Not the one-place switching
   the user chose.
3. **Each space is a separate Eolie profile.** Two launchers, separate
   profile folders (EOLIE_PROFILE already exists). Almost no code and
   total separation, but no switching or moving between spaces, and
   history/bookmarks would be split too, which the user does not want.

The user picked 1.

## Design

### Data

- A space: id (stable, never reused; Default's id is `default`), name,
  colour (from a fixed palette of about 8 that read on light and dark),
  optional emoji, position in the list.
- Spaces are listed in creation order; no reordering in the first version
  (keep the position field so it can be added). *(Designer's call.)*
- Spaces are stored app-wide in `EOLIE_DATA_PATH/spaces.json` (small, human
  readable, written atomically). Default always exists, cannot be deleted,
  can be renamed and recoloured.
- Each page (WebView) knows its space id. Private pages also carry the
  space they were opened in (for the sidebar), but keep their ephemeral
  session; they are never saved, as today.
- `WebViewStateStruct` gains `space` (default `"default"`);
  `WindowStateStruct` gains `space` (the space the window was showing,
  default `"default"`). Restoring a page whose space no longer exists puts
  it in Default.
- Pinned sites are pinned per space: the same site may be pinned in
  several spaces (work Gmail in Work and personal Gmail in Personal is the
  case this feature exists for). Today `pinned` is one flag per site in the
  `settings` table (eolie/database_settings.py, `get_pinned_netlocs()`);
  pins move to a (site, space) table with a migration in
  eolie/database_upgrade.py that puts existing pins in Default. Session
  restore's "skip a pinned site already restored" matches on site and
  space. The "Pinned site" toggle acts on the current space. *(Designer's
  call, from the goal.)*

### Look and behaviour

```
┌────────────┐
│ 💼 Work  ▾ │  space switcher: emoji, name, space colour
├────────────┤
│ [G]  2     │  the window's current space's sites only,
│ [J]        │  grouped by site as today
│ [D]        │
│            │
│   ...      │
└────────────┘
 ▲ thin bar in the space colour along the sidebar edge
```

- Space badge in the header bar, just left of the address bar: the
  space's emoji (or its first letter) on its colour, e.g. `[💼]`. Shown
  only when more than one space exists; always visible, sidebar or not,
  so the user knows which logins they are using. Clicking it opens the
  same space menu as the switcher. *(User's choice: badge.)*
- When the sidebar is narrow (labels hidden, below 60 px) the switcher
  shows the emoji only, or the first letter when the space has no emoji.
  The button always shows a menu arrow and a tooltip ("Click to switch
  or create a space"). With one space that button is the only create
  control: the header badge and the colour bar stay hidden until a
  second space exists.
- Switcher click opens a menu: the list of spaces (current one checked),
  then "New space…", "Edit space…", "Delete space…".
- New/Edit space: an Adw dialog with name entry, colour picker (palette
  swatches), optional emoji (Gtk.EmojiChooser). The chosen swatch shows a
  check and an inset ring. The swatch colour itself does not change,
  because that colour is the button background and would hide a normal
  checked style.
- Delete space: confirmation dialog naming how many pages it will close
  and saying its logins will be deleted; closes its pages (in every
  window) and removes its session folders. Default cannot be deleted.
- Switching: the sidebar and overview show the new space; the window shows
  that space's most recently used page, or a new start page if the space
  has none. Pages of the space left keep running (audio keeps playing; the
  existing audio indicator lives on the sidebar row, so switching back
  shows it).
- Keyboard: Ctrl+Alt+Page Down / Page Up for next / previous space
  (builder: check these are free in application.py's accels and on GNOME;
  pick something close if not). Add both to the Shortcuts window.
- Touchpad: a horizontal two-finger swipe on the sidebar switches spaces
  (Zen's idea). Nice to have; drop it if it fights the sidebar's own
  scrolling or drag-to-reorder.
- Windows: spaces are app-wide; each window has its own current space; two
  windows may show the same space. A new window (Ctrl+N) starts in the
  space of the window it was opened from. "Move to window" keeps the
  page's space and switches the target window's view to it only if that
  window has no pages yet; otherwise the page goes to that window, in its
  own space, out of view, and a toast says so.
- Address bar: shared history and bookmarks. Opening a result opens it in
  the current space.
- Links from other apps (eolie invoked with a URI): open in the active
  window's current space.
- Private pages: open in the current space's sidebar, still private.

### Sidebar right-click menu

Today right-click on a sidebar icon raises
`'SitesMenu' object has no attribute 'append'` (eolie/menu_sites.py builds
on Gtk.Grid, which has no `append` in GTK 4) and no menu appears; found
with real pointer input on 2026-12-14. Middle-click (close site) and
left-click (switch, or a list of the site's pages when it has several)
work.

Rebuild it on the app's usual GTK 4 menu pattern (Gtk.PopoverMenu from a
Gio.Menu, as eolie/menu_toolbar.py does) with: the site's pages (switch
to one), Close site, Move to space ▸ (the other spaces, then
"New space…"), Move to window ▸
(existing eolie/menu_move_to.py, which has the same Gtk.Grid `append`
bug and must be fixed too), Pinned site (toggle), Modify user agent
(developer extras only). Close is the first action after the page list.
The per-page close buttons in the left-click page list stay.

### Testing

- Scenarios in tools/exercise.py, run with `--headless`. Right-click and
  clicks in the sidebar must be tested with real pointer input: add a
  pointer helper next to `keys()` that drives
  org.gnome.Mutter.RemoteDesktop together with a ScreenCast stream of the
  virtual monitor (NotifyPointerMotionAbsolute takes the stream path and
  signature `(sdd)`; the stream comes from ScreenCast.CreateSession with
  `remote-desktop-session-id` set to the RemoteDesktop session's
  `SessionId`, then RecordMonitor on the virtual monitor `Meta-0`, before
  the RemoteDesktop session is started; buttons are evdev codes
  272/273/274; the first event of a new session is dropped, so prime it).
  A throwaway prototype proved this works (2026-12-14); it is not in the
  repo, rewrite it properly.
- Must cover: right-click menu opens and Close closes the site; creating,
  renaming, deleting a space; sidebar shows only the current space;
  switching by switcher and by keyboard; a cookie set in one space is not
  sent in another (local test server echoes cookies); moving a page
  carries it to the other space's session; restart restores spaces,
  membership and each window's space; an old session_states.bin without
  spaces restores into Default; deleting a space removes its folders.
- Existing 54 scenarios keep passing; the GTK 4 audit stays at 0.

## Left to the builder

- Module layout (a `spaces.py` manager on the Application is the obvious
  shape), the exact palette, widget for the switcher (menu button vs.
  dropdown), and how the sidebar filter is implemented.
- How the current space is threaded through page creation
  (`add_webview_for_uri`, `WebView.new`, session restore).
- The wording of dialogs and toasts (short, plain; translatable).
- Whether the clear-data dialog acts on the current space or offers a
  choice; at minimum it must not silently clear only Default.
