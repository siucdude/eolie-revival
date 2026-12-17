# Bookmark manager

Date: 2026-12-17
Status: approved 2026-12-17

A bookmark library: a menu item, Ctrl+B, and a dialog where bookmarks can be
found, edited, exported, and (in the second phase) filed in folders. Tags stay
labels. A bookmarks toolbar is later work, recorded on `docs/ROADMAP.md`, and
is not part of this spec's implementation.

## Problem

Bookmarks are a tag list inside the address-bar popover (`PopoverUri`,
`data/PopoverUri.ui`). The app menu (`eolie/menu_application.py`) has no
Bookmarks item. The sidebar (F9) is open pages grouped by site
(`SitesManager`), not saved bookmarks.

`data/Shortcuts.ui` says Ctrl+B shows bookmarks. The accelerator is bound to
the same action as Ctrl+L (`win.shortcut::uri` in `eolie/application.py`),
which focuses the address bar and opens that popover on the bookmarks page
(`UriEntry.focus()` defaults to `"bookmarks"`).

Storage is flat tags, many per bookmark (`bookmarks`, `tags`,
`bookmarks_tags` in `eolie/database_bookmarks.py`). A `parents` table and
folder rows (a bookmark whose `uri` equals its `guid`) exist because Firefox
import writes them. The interface never shows that tree. Chrome, Brave, and
HTML import keep only the immediate folder name as a tag.

People coming from Firefox or Chrome look for a library: a menu item, search,
folders, and a place that stays open while they reorganize. The planned
floccus sync (`docs/ROADMAP.md`) uses XBEL, which is a folder tree. This
library stores that tree. Sync itself stays on the roadmap.

## Decision

Two phases. Phase 1 ships on its own.

1. **Library dialog.** App menu, a real Ctrl+B, search, the existing edit
   form, HTML export. The sidebar of the dialog is the tag list people
   already have (All, Popular, Recent, Unclassified, then tags).
2. **Folders.** One folder per bookmark, built on the `parents` table and
   the folder rows Firefox import already writes. Drag to move. Chrome and
   HTML import write the tree. Tags stay optional labels.

The address-bar popover keeps its Bookmarks page. The sites sidebar stays
the list of open pages. The star button in the address bar stays the way to
bookmark the current page.

## What stays

- SQLite file `bookmarks.db`. No new table. Bookmark schema version stays 2
  (`DatabaseUpgrade` for `Type.BOOKMARK`) unless an index is added; an index
  is not required for this work.
- Tags, many per bookmark. Popular, Recent, and Unclassified stay queries
  (`get_populars`, `get_recents`, `get_unclassified`).
- `BookmarkEditWidget`: title, address, tag chips, delete, popularity stars.
- Import dialog (`ImportBookmarksDialog`), including the browsers it already
  finds.
- Address-bar suggestions that match bookmarks (`get_match`, `search`).
- Folder rows already stored by Firefox import. A folder is a `bookmarks`
  row whose `uri` equals its `guid`. `get_ids_for_mtime` already excludes
  those rows. Lists of links in the new dialog use the same rule.

## Data model

A bookmark lives in one folder. The folder is the single `parents` row
(`bookmark_id`, `parent_guid`, `parent_name`). No row means Other Bookmarks:
`get_parent_guid` already returns `"unfiled"` in that case.

Three roots are fixed guids, already mapped in `__clean_guid`:

| Guid | Name in the dialog |
|---|---|
| `menu` | Bookmarks Menu |
| `toolbar` | Bookmarks Toolbar |
| `unfiled` | Other Bookmarks |

The three roots are sidebar entries even when no folder row exists for them.
`get_children(guid)` already returns child guids ordered by `position`.

The display name of a folder is the folder row's `title`. `parent_name` is
kept in step when a folder is renamed or a bookmark is moved (`set_parent`
writes it). Renaming a folder updates that row's title and every
`parents.parent_name` whose `parent_guid` is the folder.

New folders use the existing random guid (`get_random_string(12)`), with
`uri` set to that guid, then `set_parent` to the folder they were created in.

Bookmarks created before phase 2 have no parent row. They show under Other
Bookmarks. So does anything whose parent guid is `places` or unknown,
except the three roots themselves. Tags they already have stay tags. Folder
names that older Chrome or HTML imports stored as tags are left as tags.
There is no migration that guesses which tags used to be folders.

A URI belongs to one bookmark. The star button already looks up `get_id`
and edits that row. Import skips an existing URI. **New bookmark** with a
URI that already exists opens the existing row in the editor instead of
inserting another. Editing a bookmark's address to a URI some other
bookmark already has is refused: the address field shows the error, and
both rows stay as they are.

Deleting a bookmark uses `remove()`, which already deletes the bookmark, its
tag links, and its parent row. The three roots cannot be deleted. Deleting
any other folder removes that folder row and moves its children to the
folder's parent (`set_parent`). Children of a folder that itself had no
parent land in Other Bookmarks. Bookmarks inside are not deleted. Confirm
with `Adw.AlertDialog`: title "Delete folder?", body names the folder and
says the bookmarks move to the parent. Buttons: Cancel, Delete.

## Phase 1: the library

### Open it

- App menu: item **Bookmarks**, directly under **New private page**, mnemonic
  `_Bookmarks`. The menu is built per window, so the item calls
  `win.shortcut::bookmarks` on that window.
- Ctrl+B: take `<Control>b` off `win.shortcut::uri`. Add
  `win.shortcut::bookmarks` with accelerator `<Control>b`. The handler opens
  the dialog for that window. `data/Shortcuts.ui` already labels Ctrl+B
  "Show bookmarks"; the binding then matches the label.
- Ctrl+L stays `win.shortcut::uri`. It focuses the address bar and selects
  the current URI when it is http, https, or file. It does not open the
  library and it does not open the popover. `UriEntry.focus()` with no
  child does only that. `focus("history")`, `focus("search")`, and
  `focus("bookmarks")` still open the popover on that page.
- The star button still adds or edits the current page through
  `BookmarkEditWidget` in its popover. Phase 1 does not add a folder row
  to that form.
- A private window opens the same library (bookmarks are not per-tab). A
  bookmark opened from a private window loads in that window.

One dialog per window. Opening Bookmarks again presents the dialog that is
already open.

### Dialog

`Adw.Dialog`, built in code the way `ImportBookmarksDialog` is, in a new
`eolie/dialog_bookmarks.py`. `Adw.NavigationSplitView` for the sidebar and
the list (libadwaita 1.4; Ubuntu 24.04 has 1.5). Content size about 720 by
560. Title "Bookmarks".

Sidebar, top to bottom:

- All bookmarks
- Popular
- Recent
- Unclassified
- then one row per tag, sorted with the same order as the popover
  (`PopoverUri.__sort_tags`)

Selecting a row fills the list. All bookmarks is every link (folder rows
excluded). The other three call the existing queries. A tag calls
`get_bookmarks(tag_id)`.

The list pane:

- A search entry, placeholder "Search bookmarks". A non-empty query searches
  title and URI across the whole library via `DatabaseBookmarks.search`,
  with a limit of 200, and ignores the sidebar selection until the query is
  cleared. Clearing the query shows the sidebar selection again.
- One row per bookmark: favicon from `Art` when one is already cached,
  otherwise `user-bookmarks-symbolic`; title; URI in a dim label. Building
  the list does not fetch favicons.
- Activate (click or Enter) opens the URI in the current tab and closes the
  dialog. Ctrl+click and middle-click open a new tab and leave the dialog
  open, matching `Row.open_item` (button 1 this tab, button 2 or 3 a new
  tab).
- A count label, the same idea as the popover's `"%s bookmarks"`.

Header bar end:

- **Import** opens the existing `ImportBookmarksDialog`. When it finishes,
  the dialog reloads the current sidebar row.
- **Export** writes Netscape bookmark HTML (below) through `Gtk.FileDialog`.
- **Edit** and **Delete** act on the selected row. Delete confirms with
  `Adw.AlertDialog` ("Delete bookmark?" plus the title). Edit pushes
  `BookmarkEditWidget` onto a `Gtk.Stack` in the list pane, with the back
  button the widget already has (`back_enabled=True`). Saving title, URI,
  or tags refreshes the row. Delete inside the editor pops the stack and
  removes the row.

Empty library: the list pane shows a short line ("No bookmarks yet") and
the Import button. The sidebar still shows All, Popular, Recent, and
Unclassified.

The popover's Bookmarks page is unchanged in this phase, including its
import button and its edit stack.

### Export (phase 1)

`DatabaseBookmarks.export_html(path)` writes a Netscape bookmark file:

```html
<!DOCTYPE NETSCAPE-BOOKMARK-FILE-1>
<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">
<TITLE>Bookmarks</TITLE>
<H1>Bookmarks</H1>
<DL><p>
  <DT><A HREF="..." TAGS="one,two">Title</A>
</DL><p>
```

One `<A>` per link. Folder rows are omitted. Tags are comma-separated in
`TAGS`. Titles and URIs are escaped.

Phase 1 also fixes re-import of that attribute. `import_html` today does
`tags = [a.get("tags")]`, so `"one,two"` becomes a single tag. Split on
commas, drop empty pieces, and keep the current behaviour when the
attribute is missing (the surrounding heading's name is the tag). Nested
`<DL>` folders are still flattened in phase 1. Phase 2 replaces that walk.

## Phase 2: folders

The dialog sidebar becomes the folder tree. Tags move to a filter and stay
labels.

### Sidebar and list

The sidebar shows folders only:

- All bookmarks
- Bookmarks Menu, Bookmarks Toolbar, Other Bookmarks, and nested folders
  under them
- A separator, then **Tags**

Choosing a tag lists every link with that tag, in every folder, and clears
the folder selection. Choosing a folder clears the tag filter and fills the
list with that folder's direct children from `get_children`: subfolders
first, then links, each group ordered by `position`. Activating a subfolder
in the list selects it in the sidebar. All bookmarks lists every link and
does not list folder rows.

Search is unchanged: a non-empty query searches the whole library and
ignores both the folder and the tag filter until it is cleared.

### Organize

Header bar, in addition to Import and Export:

- **New bookmark** in the selected folder. Other Bookmarks is the folder
  when All or a tag is selected. The editor opens immediately.
- **New folder** inside the selected folder, with the same fallback to Other
  Bookmarks. Title is "New folder", and that title is selected for rename.

Drag uses `Gtk.DragSource` and `Gtk.DropTarget`, the same pair as the sites
sidebar reorder.

- Drop a link or a folder onto a folder: `set_parent` to that folder, append
  at the end (`set_position`).
- Reorder within a folder: rewrite `position` on the siblings.
- A folder cannot be dropped onto itself or onto its own descendant.

The star button's editor gains a folder row: a `Gtk.DropDown` of folders,
indented by depth. An existing bookmark shows its current folder. A new
bookmark defaults to Other Bookmarks. There is no GSetting for a last-used
folder.

Export writes the tree: each folder is an `<H3>` plus a nested `<DL>`,
links are `<A>` with `TAGS` still set. Roots become three top-level
headings (Bookmarks Menu, Bookmarks Toolbar, Other Bookmarks).

### Import writes the tree

Importers create folder rows and parent links. They do not also copy the
folder name into tags.

- **Firefox.** Already writes parent guids and folder rows (`type=2` →
  `uri == guid`). Stop the fallback that sets `tags = [parent_name]` when
  a bookmark has no Firefox tags. Real Firefox tags still import.
- **Chromium-family** (`import_chromium`). Walk `roots` instead of
  flattening. `bookmark_bar` children are parented to `toolbar`. `other`
  children are parented to `unfiled`. `synced` becomes a folder under
  `unfiled`, titled from the JSON node's name, or "Mobile bookmarks" when
  the name is empty. Each JSON folder becomes a folder row. Each URL
  becomes a link under that folder, position preserved. Nested folders
  stay nested.
- **HTML** (`import_html`). An `<H3>` starts a folder, a nested `<DL>` is
  its children, an `<A>` is a link. `TAGS` is split on commas, as in
  phase 1. A file with no nesting still imports: links land in Other
  Bookmarks, and a missing `TAGS` attribute still uses the heading name
  as a tag so older files keep their labels.

Existing databases are not rewritten. A Chrome import done before phase 2
stays a tag list under Other Bookmarks.

## Later: bookmarks toolbar

Not implemented from this spec. The `toolbar` folder is the source, so
phase 2 already gives it a place to live (Chrome's bookmark bar imports
into it, and the user can drag links onto Bookmarks Toolbar).

When it is built, separately:

- A horizontal bar under the header, hidden when `get_children("toolbar")`
  is empty.
- One button per direct child that is a link: cached favicon and title.
  A click opens it in the current tab. Extra children go behind an overflow
  chevron.
- A setting to show or hide the bar.
- Folders on the bar open a menu of their children. Nested folders can wait
  if the first version only shows links.

## Out of scope

- Floccus / XBEL sync, lock file, and encryption. The guid, parent guid,
  position, title, and URI stored here are the fields that sync will need.
  Tags are not written into that file by this work.
- A bookmarks toolbar (above).
- Replacing the address-bar popover's Bookmarks page.
- Putting bookmarks in the sites sidebar.
- Popularity stars as a column in the library. They stay on the edit form.
- Remembering a default folder.
- Deleting a folder and the bookmarks inside it in one action.
- Bookmark descriptions, keywords, or separators.

## Tests

Add scenarios in `tools/exercise.py`. They use the throwaway profile. Extend
`s_bookmarks` only where the editor behaviour changes; otherwise add new
scenarios.

Phase 1:

- Calling the window shortcut handler opens the dialog, and opening it
  again presents the same dialog.
- A bookmark added through `BookmarkEditWidget` shows up under All and
  under its tag, and search by title and by URI finds it.
- Delete removes it (`get_id` is `None`).
- `export_html` writes a file `import_html` reads back, including two tags
  on one bookmark (comma-separated `TAGS`).
- Headless: Ctrl+B opens the dialog. Ctrl+L focuses the address bar and
  does not open the dialog.

Phase 2:

- A nested Chromium JSON fixture (a folder inside `bookmark_bar`, a link
  inside that folder) imports as a folder under `toolbar` and a link under
  that folder. The folder name is not a tag. The link's URI is found by
  `get_id`. The folder row is not listed as a link.
- `import_html` of a nested `<H3>` / `<DL>` builds the same shape.
- Moving a bookmark with `set_parent` changes `get_parent_guid`.
- Deleting a folder moves its link to the parent and removes the folder row.
  The three roots have no delete action.
- Editing a bookmark's address to a URI another bookmark already has leaves
  both rows unchanged.
- `s_import_bookmarks` still sees the Brave URL imported. Add folder
  assertions in the new scenario rather than overloading that one.

Run the bookmark scenarios, then the whole suite. Smoke test with
`python3 run_local.py` after each phase: open the menu item, search, edit
a tag, export, and in phase 2 import a nested HTML file and drag a bookmark
onto a folder.

## Files

| File | Change |
|---|---|
| `eolie/dialog_bookmarks.py` | New dialog |
| `eolie/menu_application.py` | Bookmarks item |
| `eolie/application.py` | Move Ctrl+B onto `win.shortcut::bookmarks` |
| `eolie/window.py` | Shortcut handler opens the dialog |
| `eolie/widget_uri_entry.py` | Ctrl+L focuses the entry without forcing the bookmarks page |
| `eolie/database_bookmarks.py` | `export_html`; phase 2 folder helpers, rename, import walks |
| `eolie/widget_bookmark_edit.py` | Phase 2 folder dropdown |
| `tools/exercise.py` | Scenarios above |
| `data/meson.build` | Only if a `.ui` file is added. Prefer building the dialog in code |
| `README.md` | One line when phase 1 ships: the library exists, tags remain |
| `docs/ROADMAP.md` | Tick the phase when it ships |

Log with `eolie.logger.Logger`. New strings go through `gettext`.

## Risks

- Firefox import currently stores folders as bookmarks with `uri == guid`.
  Any list that forgets to exclude those rows will show guids as links.
  The dialog's link queries exclude them. The popover's tag lists can still
  show a folder if one was tagged; phase 2 import stops tagging folders,
  and the dialog never treats `uri == guid` as a link.
- `parent_name` can drift from the folder title if a caller renames a
  folder through `set_title` alone. The dialog renames through one helper
  that updates both. Other callers are unchanged.
- Export of a large library is synchronous SQLite on the main thread, same
  as import today. Acceptable for this work. A library of several thousand
  rows is still one query.
- Ctrl+L's current behaviour (opening the bookmarks popover) changes. The
  shortcut window already calls that key "Enter location".
