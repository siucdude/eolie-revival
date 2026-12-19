# Bookmark manager implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a bookmark library (menu item, Ctrl+B, dialog) and then folders, while tags stay labels.

**Architecture:** `DatabaseBookmarks` keeps the current tables. Phase 1 adds export, exact URI checks, and an `Adw.Dialog` that reads tags. Phase 2 uses the existing `parents` rows and `uri == guid` folder rows for the tree, and teaches the importers to write that tree. The address-bar popover's Bookmarks page stays.

**Tech Stack:** Python 3.12, PyGObject, GTK 4, libadwaita 1.5 (`Adw.Dialog`, `Adw.NavigationSplitView`, `Adw.ToolbarView`, `Adw.NavigationPage`, `Adw.AlertDialog`), WebKitGTK 6, SQLite. Tests are scenarios in `tools/exercise.py`, not pytest.

**Spec:** `docs/superpowers/specs/2026-12-17-bookmark-manager-design.md`

## Global Constraints

- Ubuntu 24.04 floor is libadwaita 1.5. `Adw.NavigationSplitView` and `Adw.ToolbarView` need 1.4. `Adw.Dialog.set_content_width` needs 1.5. Do not use `Adw.ShortcutsDialog`.
- No new SQL table. Bookmark schema version stays 2. Do not add a `DatabaseUpgrade` entry.
- A folder is a `bookmarks` row whose `uri` equals its `guid`. Link queries exclude those rows.
- One parent per bookmark, the single `parents` row. No parent row means Other Bookmarks (`unfiled`).
- Root guids, already produced by `DatabaseBookmarks.__clean_guid`: `menu`, `toolbar`, `unfiled`. Display names: "Bookmarks Menu", "Bookmarks Toolbar", "Other Bookmarks". Translate at display time. Store `parent_name` as the English display name for roots.
- Do not convert existing tags into folders. Chrome and HTML imports done before phase 2 stay tags.
- Do not remove the address-bar popover Bookmarks page. Do not put bookmarks in `SitesManager`.
- The bookmarks toolbar is not this plan. It landed later in
  `eolie/toolbar_bookmarks.py`. Do not rebuild it from this plan.
- New user-visible strings go through `gettext` (`from gettext import gettext as _`).
- Log with `eolie.logger.Logger`, not `print`.
- `GLib.idle_add` callbacks must return a falsy value. `grab_focus()` returns True.
- Dialog content size 720 by 560. Search uses `DatabaseBookmarks.search` with limit 200.
- Tests run in `tools/exercise.py` against the throwaway profile. Do not touch `~/.local/share/eolie`.
- The working tree already has unrelated edits. Each commit stages only the files listed in that task.
- Commit email is `hello@eolie.io`. Prefixes: `feat:`, `fix:`, `docs:`.

## File structure

| File | Responsibility |
|---|---|
| `eolie/database_bookmarks.py` | Exact URI lookup, export, folder create/rename/delete/move, import walks |
| `eolie/dialog_bookmarks.py` | The library dialog only. Created in task 2 |
| `eolie/widget_bookmark_edit.py` | Save path refuses a colliding URI. Phase 2 adds the folder dropdown |
| `eolie/menu_application.py` | Bookmarks menu item |
| `eolie/application.py` | Ctrl+B accelerator |
| `eolie/window.py` | Shortcut handler and one dialog per window |
| `eolie/widget_uri_entry.py` | Ctrl+L focuses the entry and does not open the popover |
| `tools/exercise.py` | One scenario per task, registered in `SCENARIOS` |
| `README.md`, `docs/ROADMAP.md` | Updated when a phase ships |

`get_bookmarks` returns `(rowid, uri, title)`. `search` returns `(rowid, title, uri)`. New list methods match `get_bookmarks`: `(rowid, uri, title)`.

---

### Task 1: Export HTML and exact URI ownership

**Files:**
- Modify: `eolie/database_bookmarks.py` (`import_html` around the `tags =` lines, `set_uri` at line 599, new methods after `search`)
- Modify: `tools/exercise.py` (new `s_bookmark_export`, add it to `SCENARIOS` next to `s_bookmarks`)

**Interfaces:**
- Consumes: `add`, `get_tags`, `get_all_tags`, `remove`, `import_html`
- Produces:
  - `DatabaseBookmarks.get_exact_id(uri: str) -> int | None` — rowid whose stored `uri` equals `uri.rstrip("/")`, or `None`
  - `DatabaseBookmarks.set_uri(bookmark_id: int, uri: str) -> bool` — `False` when another row already has that exact URI; the row is unchanged. `True` after a write
  - `DatabaseBookmarks.export_html(path: str) -> None` — Netscape file, one `<A>` per link, folder rows omitted, `TAGS` comma-separated

- [ ] **Step 1: Write the failing scenario**

Add `s_bookmark_export` and append it to `SCENARIOS` immediately after `s_bookmarks`.

```python
def s_bookmark_export():
    # Netscape export round-trips tags. A second bookmark cannot take
    # an address that is already stored.
    import os
    uri = "https://export.example/page"
    other = "https://export.example/other"
    first = App().bookmarks.add("Export me", uri, None, ["one", "two"])
    second = App().bookmarks.add("Other", other, None, [])
    path = os.path.join(TMP, "bookmarks.html")
    try:
        App().bookmarks.export_html(path)
        text = open(path, encoding="utf-8").read()
        check("<!DOCTYPE NETSCAPE-BOOKMARK-FILE-1>" in text,
              "not a Netscape bookmark file")
        check('HREF="https://export.example/page"' in text, "uri missing")
        check(">Export me</A>" in text, "title missing")
        check('TAGS="one,two"' in text or 'TAGS="two,one"' in text,
              "tags missing: %s" % text)
        check("Export me" in text and text.count("<A ") == 2,
              "folder rows or missing links in %s" % text)
        App().bookmarks.remove(first)
        App().bookmarks.remove(second)
        App().bookmarks.import_html(path)
        restored = App().bookmarks.get_exact_id(uri)
        check(restored, "re-import missed the bookmark")
        check(sorted(App().bookmarks.get_tags(restored)) == ["one", "two"],
              "tags came back as %s" % App().bookmarks.get_tags(restored))
        kept = App().bookmarks.add("Keep", other, None, [])
        check(App().bookmarks.set_uri(kept, uri) is False,
              "set_uri overwrote another bookmark's address")
        check(App().bookmarks.get_uri(kept) == other, "uri changed on refusal")
        check(App().bookmarks.get_exact_id(uri) != kept, "rows merged")
    finally:
        for item in (uri, other):
            row = App().bookmarks.get_exact_id(item)
            if row:
                App().bookmarks.remove(row)
```

`get_exact_id` is required because `get_id` matches with `LIKE` on netloc and path, so it is the wrong check for "this exact address is taken".

- [ ] **Step 2: Run the scenario and see it fail**

Run: `python3 tools/exercise.py bookmark_export`

Expected: FAIL, `export_html` missing (`AttributeError`).

- [ ] **Step 3: Implement**

At the top of `database_bookmarks.py` add `from html import escape`.

In `import_html`, replace the tag assignment:

```python
                        raw = a.get("tags")
                        if raw is None:
                            tags = [parent_name] if parent_name else []
                        else:
                            tags = [part.strip() for part in raw.split(",")
                                    if part.strip()]
```

Change `set_uri` so a collision does not write:

```python
    def set_uri(self, bookmark_id, uri):
        """
            Set bookmark uri
            @param bookmark id as int
            @param uri as str
            @return bool, False when another bookmark has this uri
        """
        uri = uri.rstrip("/")
        other = self.get_exact_id(uri)
        if other is not None and other != bookmark_id:
            return False
        with SqlCursor(self, True) as sql:
            sql.execute("UPDATE bookmarks\
                         SET uri=?\
                         WHERE rowid=?", (uri, bookmark_id,))
        return True
```

Add after `search`:

```python
    def get_exact_id(self, uri):
        """
            Row whose uri column equals uri, slash stripped
            @param uri as str
            @return int or None
        """
        if not uri:
            return None
        with SqlCursor(self) as sql:
            result = sql.execute("SELECT rowid FROM bookmarks\
                                  WHERE uri=?", (uri.rstrip("/"),))
            row = result.fetchone()
            if row is None:
                return None
            return row[0]

    def export_html(self, path):
        """
            Write a Netscape bookmark file of every link
            @param path as str
        """
        lines = [
            "<!DOCTYPE NETSCAPE-BOOKMARK-FILE-1>",
            '<META HTTP-EQUIV="Content-Type" '
            'CONTENT="text/html; charset=UTF-8">',
            "<TITLE>Bookmarks</TITLE>",
            "<H1>Bookmarks</H1>",
            "<DL><p>",
        ]
        for (bookmark_id, uri, title) in self.get_bookmarks(None):
            if uri == self.get_guid(bookmark_id):
                continue
            tags = ",".join(self.get_tags(bookmark_id))
            attrs = ' HREF="%s"' % escape(uri, quote=True)
            if tags:
                attrs += ' TAGS="%s"' % escape(tags, quote=True)
            lines.append("<DT><A%s>%s</A>" % (attrs, escape(title)))
        lines.append("</DL><p>")
        f = Gio.File.new_for_path(path)
        f.replace_contents("\n".join(lines).encode("utf-8"),
                           None, False,
                           Gio.FileCreateFlags.NONE, None)
```

`get_bookmarks(None)` includes folder rows; the `uri == guid` skip drops them. `get_bookmarks` order is `(rowid, uri, title)` even though its docstring says otherwise. Follow the SQL, not the docstring.

- [ ] **Step 4: Run the scenario**

Run: `python3 tools/exercise.py bookmark_export`

Expected: PASS. Then `python3 tools/exercise.py import_bookmarks` still passes (heading-as-tag when `TAGS` is absent).

- [ ] **Step 5: Commit**

```bash
git add eolie/database_bookmarks.py tools/exercise.py
git commit -m "feat: export bookmarks as Netscape HTML"
```

---

### Task 2: Library dialog lists bookmarks

**Files:**
- Create: `eolie/dialog_bookmarks.py`
- Modify: `tools/exercise.py` (`s_bookmark_library`)

**Interfaces:**
- Consumes: `get_bookmarks`, `get_populars`, `get_recents`, `get_unclassified`, `get_all_tags`, `search`, `get_guid`
- Produces:
  - `BookmarksDialog(window)` with public `dialog` (`Adw.Dialog`), `sidebar` (`Gtk.ListBox`), `bookmark_list` (`Gtk.ListBox`), `search_entry` (`Gtk.SearchEntry`), `count_label` (`Gtk.Label`), `empty_label` (`Gtk.Label`)
  - `BookmarksDialog.show()` presents `dialog` on the window
  - `BookmarksDialog.listed_uris() -> [str]` URIs of link rows currently in `bookmark_list`
  - `BookmarksDialog.open_link(row, button: int) -> None` — button 1 loads the current tab and closes the dialog; button 2 or 3 opens a foreground tab and leaves the dialog open
  - Sidebar row attribute `key`: `"all"`, `"popular"`, `"recent"`, `"unclassified"`, or `("tag", tag_id)`
  - Link row attribute `bookmark_id` (int) and `uri` (str)

- [ ] **Step 1: Write the failing scenario**

```python
def s_bookmark_library():
    # The library lists every link, filters by tag, and searches title
    # and address across the whole set. Folder rows (uri == guid) stay out.
    from eolie.dialog_bookmarks import BookmarksDialog
    link = App().bookmarks.add("Library page",
                               "https://library.example/a", None, ["Reads"])
    folder = App().bookmarks.add("Not a link", "folder-guid-1",
                                 "folder-guid-1", [])
    other = App().bookmarks.add("Other page",
                                "https://library.example/b", None, [])
    dialog = BookmarksDialog(window())
    dialog.show()
    try:
        check(wait_for(lambda: dialog.dialog.get_mapped(), 5),
              "library did not open")
        check(dialog.dialog.get_title() == "Bookmarks", "title")
        check(sorted(dialog.listed_uris()) == [
            "https://library.example/a", "https://library.example/b"],
              "all-bookmarks list: %s" % dialog.listed_uris())
        reads = [row for row in _rows(dialog.sidebar)
                 if row.key == ("tag", App().bookmarks.get_tag_id("Reads"))]
        check(reads, "Reads tag missing from the sidebar")
        dialog.sidebar.select_row(reads[0])
        check(dialog.listed_uris() == ["https://library.example/a"],
              "tag filter: %s" % dialog.listed_uris())
        dialog.search_entry.set_text("other")
        check(wait_for(lambda: dialog.listed_uris() == [
            "https://library.example/b"], 2),
              "search ignored the sidebar: %s" % dialog.listed_uris())
        dialog.search_entry.set_text("")
        check(wait_for(lambda: dialog.listed_uris() == [
            "https://library.example/a"], 2),
              "clearing search did not restore the tag")
        App().bookmarks.remove(link)
        App().bookmarks.remove(other)
        fresh = BookmarksDialog(window())
        fresh.show()
        check(wait_for(lambda: fresh.empty_label.get_visible(), 2),
              "empty library has no message")
        close_dialog(fresh.dialog)
    finally:
        close_dialog(dialog.dialog)
        for row in (link, folder, other):
            if App().bookmarks.get_uri(row):
                App().bookmarks.remove(row)
```

Add a helper next to `walk_widgets` if `_rows` does not exist:

```python
def _rows(listbox):
    rows = []
    row = listbox.get_row_at_index(0)
    i = 0
    while row is not None:
        rows.append(row)
        i += 1
        row = listbox.get_row_at_index(i)
    return rows
```

Register `s_bookmark_library` after `s_bookmark_export`.

- [ ] **Step 2: Run it**

Run: `python3 tools/exercise.py bookmark_library`

Expected: FAIL, cannot import `BookmarksDialog`.

- [ ] **Step 3: Implement the dialog**

`eolie/dialog_bookmarks.py`:

```python
from gi.repository import Gtk, Adw, GLib
from gettext import gettext as _
from eolie.define import App


class SidebarRow(Gtk.ListBoxRow):
    def __init__(self, key, title):
        super().__init__()
        self.key = key
        label = Gtk.Label.new(title)
        label.set_halign(Gtk.Align.START)
        label.set_margin_start(6)
        label.set_margin_end(6)
        label.set_margin_top(4)
        label.set_margin_bottom(4)
        self.set_child(label)


class LinkRow(Gtk.ListBoxRow):
    def __init__(self, bookmark_id, uri, title):
        super().__init__()
        self.bookmark_id = bookmark_id
        self.uri = uri
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        box.set_margin_start(6)
        box.set_margin_end(6)
        box.set_margin_top(4)
        box.set_margin_bottom(4)
        name = Gtk.Label.new(title)
        name.set_halign(Gtk.Align.START)
        name.set_ellipsize(PangoEllipsizeMode.END)  # import Pango from gi.repository
        address = Gtk.Label.new(uri)
        address.add_css_class("dim-label")
        address.set_halign(Gtk.Align.START)
        address.set_ellipsize(PangoEllipsizeMode.END)
        box.append(name)
        box.append(address)
        self.set_child(box)


class BookmarksDialog:
    def __init__(self, window):
        self._window = window
        self.dialog = Adw.Dialog.new()
        self.dialog.set_title(_("Bookmarks"))
        self.dialog.set_content_width(720)
        self.dialog.set_content_height(560)
        self.sidebar = Gtk.ListBox.new()
        self.sidebar.add_css_class("navigation-sidebar")
        self.sidebar.connect("row-selected", self._on_sidebar_selected)
        side_scroll = Gtk.ScrolledWindow()
        side_scroll.set_child(self.sidebar)
        side_scroll.set_min_content_width(200)
        self.bookmark_list = Gtk.ListBox.new()
        self.bookmark_list.connect("row-activated", self._on_row_activated)
        self.search_entry = Gtk.SearchEntry.new()
        self.search_entry.set_placeholder_text(_("Search bookmarks"))
        self.search_entry.connect("search-changed", self._on_search_changed)
        self.count_label = Gtk.Label.new("")
        self.count_label.add_css_class("dim-label")
        self.count_label.set_halign(Gtk.Align.END)
        self.empty_label = Gtk.Label.new(_("No bookmarks yet"))
        self.empty_label.set_visible(False)
        list_scroll = Gtk.ScrolledWindow()
        list_scroll.set_vexpand(True)
        list_scroll.set_child(self.bookmark_list)
        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        content.set_margin_start(12)
        content.set_margin_end(12)
        content.set_margin_top(12)
        content.set_margin_bottom(12)
        content.append(self.search_entry)
        content.append(list_scroll)
        content.append(self.empty_label)
        content.append(self.count_label)
        split = Adw.NavigationSplitView.new()
        split.set_sidebar(Adw.NavigationPage.new(side_scroll, _("Bookmarks")))
        split.set_content(Adw.NavigationPage.new(content, _("Bookmarks")))
        split.set_show_content(True)
        toolbar = Adw.ToolbarView.new()
        toolbar.add_top_bar(Adw.HeaderBar.new())
        toolbar.set_content(split)
        self.dialog.set_child(toolbar)
        self._fill_sidebar()

    def show(self):
        self.dialog.present(self._window)

    def listed_uris(self):
        uris = []
        i = 0
        row = self.bookmark_list.get_row_at_index(i)
        while row is not None:
            uris.append(row.uri)
            i += 1
            row = self.bookmark_list.get_row_at_index(i)
        return uris

    def _fill_sidebar(self):
        for key, title in (
                ("all", _("All bookmarks")),
                ("popular", _("Popular")),
                ("recent", _("Recent")),
                ("unclassified", _("Unclassified"))):
            self.sidebar.append(SidebarRow(key, title))
        for (tag_id, title) in App().bookmarks.get_all_tags():
            self.sidebar.append(SidebarRow(("tag", tag_id), title))
        self.sidebar.select_row(self.sidebar.get_row_at_index(0))

    def _links_for(self, key):
        db = App().bookmarks
        if key == "all":
            rows = []
            for (bookmark_id, uri, title) in db.get_bookmarks(None):
                if uri == db.get_guid(bookmark_id):
                    continue
                rows.append((bookmark_id, uri, title))
            return rows
        if key == "popular":
            return db.get_populars(50)
        if key == "recent":
            return db.get_recents()
        if key == "unclassified":
            return db.get_unclassified()
        return db.get_bookmarks(key[1])

    def _show_rows(self, rows):
        while (child := self.bookmark_list.get_row_at_index(0)) is not None:
            self.bookmark_list.remove(child)
        for (bookmark_id, uri, title) in rows:
            self.bookmark_list.append(LinkRow(bookmark_id, uri, title))
        self.count_label.set_text(_("%s bookmarks") % len(rows))
        self.empty_label.set_visible(len(rows) == 0)
        self.bookmark_list.set_visible(len(rows) != 0)

    def _on_sidebar_selected(self, box, row):
        if row is None or self.search_entry.get_text():
            return
        self._show_rows(self._links_for(row.key))

    def _on_search_changed(self, entry):
        text = entry.get_text().strip()
        if not text:
            selected = self.sidebar.get_selected_row()
            if selected is not None:
                self._show_rows(self._links_for(selected.key))
            return
        rows = []
        for (bookmark_id, title, uri) in App().bookmarks.search(text, 200):
            rows.append((bookmark_id, uri, title))
        self._show_rows(rows)

    def _on_row_activated(self, box, row):
        self._window.container.load_uri(row.uri)
        self.dialog.close()
```

Favicon, cached file only, no download. `Art.get_favicon_path` is what `popover_uri_row.py` already calls. In `LinkRow`, put a `Gtk.Image` at the start of a horizontal box, then the vertical title/URI box:

```python
image = Gtk.Image.new()
path = App().art.get_favicon_path(uri)
if path is not None:
    image.set_from_file(path)
else:
    image.set_from_icon_name("user-bookmarks-symbolic")
```

Ctrl+click and middle-click go through one method the gesture and the tests share:

```python
def open_link(self, row, button):
    """
        button 1 loads row.uri in the current tab and closes the dialog.
        button 2 or 3 opens a new foreground tab and leaves the dialog up.
    """
    if button == 1:
        self._window.container.load_uri(row.uri)
        self.dialog.close()
        return
    from eolie.define import LoadingType
    self._window.container.add_webview_for_uri(
        row.uri, LoadingType.FOREGROUND)
```

`Gtk.GestureClick` on `LinkRow`, `set_button(0)`, `released` calls `open_link(row, gesture.get_current_button())`. `_on_row_activated` calls `open_link(row, 1)`.

Add this to `s_bookmark_library` before the empty-library block, while `dialog` is still mapped and both links exist:

```python
        before = len(webviews())
        link_row = [r for r in _rows(dialog.bookmark_list)
                    if r.uri == "https://library.example/a"][0]
        dialog.open_link(link_row, 3)
        check(len(webviews()) == before + 1, "middle click did not open a tab")
        check(dialog.dialog.get_mapped(), "middle click closed the library")
```

- [ ] **Step 4: Run it**

Run: `python3 tools/exercise.py bookmark_library`

Expected: PASS. `python3 tools/exercise.py bookmark_export` still passes.

- [ ] **Step 5: Commit**

```bash
git add eolie/dialog_bookmarks.py tools/exercise.py
git commit -m "feat: bookmark library dialog lists and searches bookmarks"
```

---

### Task 3: Edit, delete, import, and export from the dialog

**Files:**
- Modify: `eolie/dialog_bookmarks.py`
- Modify: `eolie/widget_bookmark_edit.py` (`__on_unmap`)
- Modify: `tools/exercise.py` (`s_bookmark_library_edit`)

**Interfaces:**
- Consumes: `BookmarksDialog`, `BookmarkEditWidget`, `set_uri` returning bool, `export_html`, `ImportBookmarksDialog`
- Produces:
  - Header buttons `import_button`, `export_button`, `edit_button`, `delete_button` on the dialog
  - `BookmarksDialog.export_to(path: str)` calls `App().bookmarks.export_html`
  - `BookmarksDialog.reload()` refills the sidebar and the current list
  - Colliding URI: `set_uri` is not called, `uri_entry` gains CSS class `error` and tooltip "A bookmark with this address already exists"

- [ ] **Step 1: Write the failing scenario**

```python
def s_bookmark_library_edit():
    from eolie.dialog_bookmarks import BookmarksDialog
    uri = "https://edit.example/a"
    taken = "https://edit.example/taken"
    bookmark_id = App().bookmarks.add("Editable", uri, None, ["Keep"])
    taken_id = App().bookmarks.add("Taken", taken, None, [])
    dialog = BookmarksDialog(window())
    dialog.show()
    path = os.path.join(TMP, "from-dialog.html")
    try:
        check(wait_for(lambda: dialog.dialog.get_mapped(), 5), "no dialog")
        row = dialog.bookmark_list.get_row_at_index(0)
        while row is not None and row.bookmark_id != bookmark_id:
            row = row.get_next_sibling()
        dialog.bookmark_list.select_row(row)
        dialog.edit_button.emit("clicked")
        editor = wait_for(lambda: _editor(dialog), 3)
        check(editor, "edit did not show the bookmark editor")
        editor._BookmarkEditWidget__title_entry.set_text("Renamed")
        editor._BookmarkEditWidget__uri_entry.set_text(taken)
        editor.unmap()
        check(App().bookmarks.get_title(bookmark_id) == "Renamed",
              "title not saved")
        check(App().bookmarks.get_uri(bookmark_id) == uri,
              "colliding address was saved")
        check("error" in editor._BookmarkEditWidget__uri_entry.get_css_classes(),
              "colliding address shows no error")
        dialog.export_to(path)
        check("Renamed" in open(path, encoding="utf-8").read(),
              "export_to did not write the file")
        dialog.delete_button.emit("clicked")
        alert = wait_for(lambda: _alert(dialog.dialog), 3)
        check(alert, "delete did not ask")
        confirm = [b for b in walk_widgets(alert)
                   if isinstance(b, Gtk.Button) and
                   b.get_label() in ("Delete", "_Delete")][0]
        confirm.emit("clicked")
        check(wait_for(lambda: App().bookmarks.get_exact_id(uri) is None, 3),
              "bookmark not deleted")
    finally:
        close_dialog(dialog.dialog)
        for row_id in (bookmark_id, taken_id):
            if App().bookmarks.get_uri(row_id):
                App().bookmarks.remove(row_id)
```

`_editor` walks `dialog.dialog` for a `BookmarkEditWidget`. `_alert` walks for an `Adw.AlertDialog` that is mapped. `Adw.AlertDialog` responses are `Gtk.Button` only when built that way; if the confirm control is `Adw.ButtonRow` or the response id, call `alert.response("delete")` is not public. Build the alert with `add_response("cancel", _("Cancel"))` and `add_response("delete", _("Delete"))`, then in the test choose the delete response by emitting the dialog's response:

```python
alert.emit("response", "delete")
```

Use that in the scenario instead of hunting for a button label. `Adw.AlertDialog` signal is `response` with a string response id (libadwaita 1.5).

Register the scenario after `s_bookmark_library`.

- [ ] **Step 2: Run it**

Run: `python3 tools/exercise.py bookmark_library_edit`

Expected: FAIL, no `edit_button`.

- [ ] **Step 3: Implement**

Header bar, packed at the end, in this order: Import, Export, Edit, Delete. Edit and Delete are insensitive until a `LinkRow` is selected. `bookmark_list` connects `row-selected` to that.

Edit replaces the list content with a `Gtk.Stack` (`self.stack`) whose pages are `"list"` (the current vertical box) and `"edit"`. Push `BookmarkEditWidget(bookmark_id, True)`. The editor's back button calls `hide` then `remove_widget` and its parent `set_visible_child_name("bookmarks")` when the parent is not a popover (`widget_bookmark_edit.py` `_on_del_clicked`). Name the stack page `"bookmarks"` for the list so that existing back/delete code works, and `"edit"` is not required. Put the stack as the navigation page content. On `row-selected` of the editor being removed, call `reload()`.

`reload()` clears sidebar rows and calls `_fill_sidebar()`, then restores the previously selected `key`.

Delete presents:

```python
alert = Adw.AlertDialog.new(_("Delete bookmark?"), title)
alert.add_response("cancel", _("_Cancel"))
alert.add_response("delete", _("_Delete"))
alert.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
alert.set_close_response("cancel")
alert.connect("response", self._on_delete_response, bookmark_id)
alert.present(self.dialog)
```

On `"delete"`, `App().bookmarks.remove(bookmark_id)` and `reload()`.

Import button:

```python
from eolie.dialog_import_bookmarks import ImportBookmarksDialog
ImportBookmarksDialog(self._window).show()
```

Connect the import dialog's `Adw.Dialog` `"closed"` to `reload`. `ImportBookmarksDialog.__dialog` is private; either connect inside a one-line method on `ImportBookmarksDialog` named `connect_closed(callback)` that connects `self.__dialog`, or connect from `BookmarksDialog` via the attribute `dialog._ImportBookmarksDialog__dialog`. Prefer adding `connect_closed` so the library does not depend on the mangled name.

`export_to(path)` calls `App().bookmarks.export_html(path)`. The Export button opens `Gtk.FileDialog` with `set_initial_name("bookmarks.html")`, `save`, and on accept calls `export_to` with `file.get_path()`. A failed save logs with `Logger.warning` and leaves the library open.

In `BookmarkEditWidget.__on_unmap`, before `set_uri`:

```python
        if self.__updated:
            App().bookmarks.set_title(self.__bookmark_id,
                                      self.__title_entry.get_text())
            uri = self.__uri_entry.get_text().strip()
            if not App().bookmarks.set_uri(self.__bookmark_id, uri):
                self.__uri_entry.add_css_class("error")
                self.__uri_entry.set_tooltip_text(
                    _("A bookmark with this address already exists"))
            else:
                self.__uri_entry.remove_css_class("error")
                self.__uri_entry.set_tooltip_text("")
            App().bookmarks.clean_tags()
```

Title still saves when the URI is refused. That matches the scenario.

- [ ] **Step 4: Run it**

Run: `python3 tools/exercise.py bookmark_library`

Expected: `bookmark_library_edit` and `bookmark_tags` pass. `bookmark_tags` still constructs `BookmarkEditWidget` directly.

- [ ] **Step 5: Commit**

```bash
git add eolie/dialog_bookmarks.py eolie/widget_bookmark_edit.py \
    eolie/dialog_import_bookmarks.py tools/exercise.py
git commit -m "feat: edit, delete, import, and export in the bookmark library"
```

---

### Task 4: Menu item, Ctrl+B, and Ctrl+L

**Files:**
- Modify: `eolie/menu_application.py` (after the New private page item, about line 39)
- Modify: `eolie/application.py` (accelerators around line 375)
- Modify: `eolie/window.py` (`__on_shortcut_action`, new `show_bookmarks`)
- Modify: `eolie/widget_uri_entry.py` (`focus`, line 186)
- Modify: `tools/exercise.py` (`s_bookmark_shortcuts`, and `s_address_bar_enter`)
- Modify: `README.md` (the bookmarks bullet), `docs/ROADMAP.md` (phase 1 checkbox)

**Interfaces:**
- Consumes: `BookmarksDialog`
- Produces:
  - `Window.show_bookmarks()` presents one `BookmarksDialog` for that window. A second call presents the same `dialog`.
  - `win.shortcut::bookmarks` calls `show_bookmarks`. Accelerator `<Control>b` only.
  - `UriEntry.focus(child=None)` focuses the entry, selects an http/https/file URI, and does not call `popup`. `focus("history")`, `focus("search")`, and `focus("bookmarks")` still popup that page.

- [ ] **Step 1: Write the failing scenario and adjust the address-bar one**

`s_address_bar_enter` calls `uri_entry.focus()` and waits for the popover before typing. After this task that wait is wrong: no-argument `focus` must not open the popover. Change both waits that run before `keys(...)` so they assert the popover is not visible, then type. Keep the later check that suggestions are visible after typing (`__on_entry_changed` still calls `popup` once the text changes). The line is:

```python
        uri_entry.focus()   # Ctrl+L: focus and select, popover stays down
        check(not popover.get_visible(), "Ctrl+L opened the popover")
```

Remove `wait_for(lambda: popover.get_visible(), 3)` that sits between `focus()` and `keys(typed)`. Do the same for the Escape case at the bottom: focus, check the popover is down, `keys("abc", ...)`, then Escape closes the suggestions that typing opened.

New scenario:

```python
def s_bookmark_shortcuts():
    from eolie.dialog_bookmarks import BookmarksDialog
    action = window().lookup_action("shortcut")
    action.activate(GLib.Variant("s", "bookmarks"))
    dialog = wait_for(
        lambda: getattr(window(), "bookmarks_dialog", None), 3)
    check(dialog and dialog.dialog.get_mapped(), "Ctrl+B action did not open")
    again = window().bookmarks_dialog
    action.activate(GLib.Variant("s", "bookmarks"))
    check(window().bookmarks_dialog is again, "second open built another dialog")
    check(window().bookmarks_dialog.dialog.get_mapped(),
          "second open did not present")
    close_dialog(again.dialog)
    # The app menu item uses the same window action.
    from eolie.menu_application import ApplicationMenu
    menu = ApplicationMenu(window())
    labels = []
    for i in range(menu.get_n_items()):
        labels.append(menu.get_item_attribute_value(i, "label"))
    check(any(item is not None and "Bookmarks" in item.get_string()
              for item in labels), "menu has no Bookmarks item: %s" % labels)
```

`Gio.Menu.get_item_attribute_value` returns a `GLib.Variant` or `None`. The Bookmarks item is a top-level item, so it is in this loop. Register the scenario. Accelerators are checked by reading `App().get_accels_for_action`:

```python
    accels = App().get_accels_for_action("win.shortcut::bookmarks")
    check("<Control>b" in accels, "Ctrl+B accel: %s" % accels)
    uri_accels = App().get_accels_for_action("win.shortcut::uri")
    check("<Control>b" not in uri_accels, "Ctrl+B still focuses the address bar")
    check("<Control>l" in uri_accels, "Ctrl+L missing")
```

Headless keyboard check, same scenario, skipped without `--headless` because `keys` raises `Skip`:

```python
    keys((Gdk.KEY_Control_L, Gdk.KEY_b))
    check(wait_for(lambda: window().bookmarks_dialog and
                   window().bookmarks_dialog.dialog.get_mapped(), 3),
          "Ctrl+B did not open the library")
    close_dialog(window().bookmarks_dialog.dialog)
```

Put the `keys` call last. `s_find_keys` is the pattern for a scenario that is skipped when not headless: the runner already turns `Skip` into a skip. Raise `Skip` only from `keys`, which it already does.

- [ ] **Step 2: Run it**

Run: `python3 tools/exercise.py bookmark_shortcuts`

Expected: FAIL, action `"bookmarks"` does nothing and the attribute stays missing.

Run: `python3 tools/exercise.py address_bar_enter` after the scenario edit and before the `focus` change, and confirm it fails on "Ctrl+L opened the popover". That is the red test for the focus change. If you have not changed `focus` yet, the old `focus` still opens the popover, so this failure is expected.

- [ ] **Step 3: Implement**

`application.py`: change the uri accelerator line to only `"<Control>l"`, and add:

```python
        self.set_accels_for_action("win.shortcut::bookmarks", ["<Control>b"])
```

`window.py` inside `__on_shortcut_action`:

```python
        elif string == "bookmarks":
            self.show_bookmarks()
```

```python
    def show_bookmarks(self):
        """
            Present this window's bookmark library
        """
        dialog = getattr(self, "bookmarks_dialog", None)
        if dialog is None:
            from eolie.dialog_bookmarks import BookmarksDialog
            dialog = BookmarksDialog(self)
            self.bookmarks_dialog = dialog
            dialog.dialog.connect("closed", self._on_bookmarks_closed)
        dialog.show()

    def _on_bookmarks_closed(self, dialog):
        self.bookmarks_dialog = None
```

`menu_application.py`, immediately after the New private page item:

```python
        self.append(_("_Bookmarks"), "win.shortcut::bookmarks")
```

The menu is attached to a window (`toolbar_actions.py` builds `ApplicationMenu(self.__window)`), and `win.` actions resolve on the active window. That is the same pattern as other `win.shortcut` accelerators.

`widget_uri_entry.py`:

```python
    def focus(self, child=None):
        """
            Focus the address bar. child opens the popover on that page.
            @param child as str or None
        """
        root = self.get_root()
        if root is not None:
            root.set_focus(self.__entry)
        uri = self.__window.container.webview.uri
        parsed = urlparse(uri)
        if parsed.scheme in ["http", "https", "file"]:
            self.set_text_entry(uri)
            self.__entry.select_region(0, -1)
        if child:
            self.__popover.popup(child)
```

`popover_uri_row.py` calls `entry.focus()` with no argument to keep focus on the entry. That call must not popup. No edit there.

README bullet that says "Bookmarks with tags." becomes: bookmarks can be opened from the app menu and with Ctrl+B, and they still use tags. One sentence, same list.

Roadmap: check phase 1 only.

```markdown
- [x] Bookmark manager, phase 1: ...
```

Leave phase 2 and the toolbar unchecked.

- [ ] **Step 4: Run it**

Run: `python3 tools/exercise.py bookmark_shortcuts`

Run: `python3 tools/exercise.py address_bar_enter`

Run: `python3 tools/exercise.py bookmark`

Expected: the bookmark scenarios and `address_bar_enter` pass. Then the smoke test from `AGENTS.md`:

```bash
python3 -m compileall -q eolie && timeout 20 python3 run_local.py; echo "exit $?"
```

Expected: `exit 124`, no traceback.

- [ ] **Step 5: Commit**

```bash
git add eolie/menu_application.py eolie/application.py eolie/window.py \
    eolie/widget_uri_entry.py tools/exercise.py README.md docs/ROADMAP.md
git commit -m "feat: open the bookmark library from the menu and Ctrl+B"
```

Phase 1 is done here. Do not start task 6 in the same commit.

---

### Task 5: Folder storage

**Files:**
- Modify: `eolie/database_bookmarks.py`
- Modify: `tools/exercise.py` (`s_bookmark_folders_db`)

**Interfaces:**
- Consumes: `add`, `set_parent`, `set_position`, `set_title`, `get_guid`, `get_parent_guid`, `get_children`, `get_id_by_guid`, `remove`, `get_exact_id`
- Produces:
  - `FOLDER_ROOTS = (("menu", "Bookmarks Menu"), ("toolbar", "Bookmarks Toolbar"), ("unfiled", "Other Bookmarks"))` module-level tuple on `database_bookmarks.py`
  - `is_folder(bookmark_id: int) -> bool`
  - `add_folder(title: str, parent_guid: str) -> int` bookmark id. `uri` and `guid` are the same new 12-character id from `get_random_string`. Parent is `parent_guid`. Position is after the current children.
  - `rename_folder(bookmark_id: int, title: str) -> None` updates the row title and every `parents.parent_name` for that folder guid
  - `delete_folder(bookmark_id: int) -> bool` — `False` for root guids `menu`, `toolbar`, `unfiled`, `places` and for non-folders. Otherwise reparents children to this folder's parent (`unfiled` when `get_parent_guid` would be the only answer and the folder itself had no parent row) and `remove`s the folder. Does not delete child links.
  - `can_move(bookmark_id: int, parent_guid: str) -> bool` — `False` when `parent_guid` is this row's guid or a descendant folder's guid
  - `move_bookmark(bookmark_id: int, parent_guid: str, position: int | None = None) -> bool` — `False` when `can_move` is false. Otherwise `set_parent` and `set_position`. `position is None` appends.
  - `list_children(parent_guid: str) -> (folders, links)` each a list of `(rowid, uri, title)` in position order, folders first only as a separate list (caller shows folders then links). For `unfiled`, also include rows with no `parents` row, rows whose `parent_guid` is `places`, and rows whose parent guid is neither a root nor an existing folder guid. Never include the three root guids themselves.

- [ ] **Step 1: Write the failing scenario**

```python
def s_bookmark_folders_db():
    from eolie.database_bookmarks import FOLDER_ROOTS
    check([guid for (guid, title) in FOLDER_ROOTS] ==
          ["menu", "toolbar", "unfiled"], "roots")
    folder_id = App().bookmarks.add_folder("News", "toolbar")
    check(App().bookmarks.is_folder(folder_id), "new folder is a link")
    guid = App().bookmarks.get_guid(folder_id)
    check(App().bookmarks.get_uri(folder_id) == guid, "folder uri != guid")
    check(App().bookmarks.get_parent_guid(folder_id) == "toolbar",
          "folder parent")
    link = App().bookmarks.add("Story", "https://folders.example/story",
                               None, ["reads"])
    check(App().bookmarks.move_bookmark(link, guid) is True, "move failed")
    check(App().bookmarks.get_parent_guid(link) == guid, "link parent")
    folders, links = App().bookmarks.list_children(guid)
    check([row[0] for row in links] == [link], "link not listed in folder")
    check(folders == [], "link listed as a folder")
    # No parent row: shows under Other Bookmarks, and is not a folder.
    loose = App().bookmarks.add("Loose", "https://folders.example/loose",
                                None, [])
    unused, unfiled_links = App().bookmarks.list_children("unfiled")
    check(loose in [row[0] for row in unfiled_links],
          "bookmark with no folder missing from Other Bookmarks")
    check(App().bookmarks.can_move(folder_id, guid) is False,
          "folder can be moved into itself")
    child = App().bookmarks.add_folder("Nested", guid)
    check(App().bookmarks.can_move(folder_id,
                                   App().bookmarks.get_guid(child)) is False,
          "folder can be moved into its child")
    App().bookmarks.rename_folder(folder_id, "Renamed news")
    check(App().bookmarks.get_title(folder_id) == "Renamed news", "title")
    check(App().bookmarks.get_parent_name(link) == "Renamed news",
          "child parent_name not updated")
    check(App().bookmarks.delete_folder(folder_id) is True, "delete failed")
    check(not App().bookmarks.is_folder(folder_id) and
          App().bookmarks.get_uri(folder_id) == "",
          "folder row still present")
    check(App().bookmarks.get_parent_guid(link) == "toolbar",
          "link was deleted with the folder or left behind")
    check(App().bookmarks.get_exact_id("https://folders.example/story") == link,
          "link row gone")
    check(sorted(App().bookmarks.get_tags(link)) == ["reads"],
          "tags dropped when the folder was deleted")
    for row in (link, loose, child):
        if App().bookmarks.get_uri(row):
            App().bookmarks.remove(row)
```

`get_uri` on a removed id returns `""` (the method returns `""` when the row is gone). `delete_folder` of a root is covered by calling it only if a root row exists; add:

```python
    phantom = App().bookmarks.add("Menu root", "menu", "menu", [])
    check(App().bookmarks.delete_folder(phantom) is False,
          "root guid menu was deleted")
    App().bookmarks.remove(phantom)
```

Register the scenario. It must fail before the methods exist.

- [ ] **Step 2: Run it**

Run: `python3 tools/exercise.py bookmark_folders_db`

Expected: FAIL, `add_folder` missing.

- [ ] **Step 3: Implement the methods**

`FOLDER_ROOTS` next to the class.

`is_folder`: `get_uri(bookmark_id) == get_guid(bookmark_id)` and the guid is not empty.

`add_folder`: loop `get_random_string(12)` until `exists_guid` is false. `add(title, guid, guid, [])`. Parent display name is the `FOLDER_ROOTS` name, or `get_title(get_id_by_guid(parent_guid))` for a real folder. `set_parent`. Position is `len(get_children(parent_guid))`.

`rename_folder`: `set_title`, then `UPDATE parents SET parent_name=? WHERE parent_guid=?`.

`can_move`: walk from `parent_guid` upward with `get_id_by_guid` and `get_parent_guid`. Stop on a root or a missing row. `False` if the walked guid equals `get_guid(bookmark_id)`.

`move_bookmark`: respect `can_move`. `set_parent` with the same display-name rule as `add_folder`. Position defaults to `len(get_children(parent_guid))`.

`delete_folder`: if `get_guid` is in `("menu", "toolbar", "unfiled", "places")` or not `is_folder`, return `False`. Parent for the children is `get_parent_guid(bookmark_id)`. Move each child with `move_bookmark` before `remove`, so children are not still parented to a guid that is about to disappear. Tags are on `bookmarks_tags` and `remove` of the folder does not touch other bookmark ids.

`list_children`: `get_children` gives guids in position order. Split with `is_folder`. Special case `parent_guid == "unfiled"` as specified in Interfaces. A row is "unknown parent" when its `get_parent_guid` is not `menu`, `toolbar`, or `unfiled`, and `get_id_by_guid(parent)` is `None`, and the guid is not one of the three roots. `places` is the same bucket. De-duplicate by rowid.

- [ ] **Step 4: Run it**

Run: `python3 tools/exercise.py bookmark_folders_db`

Expected: PASS. `bookmark_export` still passes.

- [ ] **Step 5: Commit**

```bash
git add eolie/database_bookmarks.py tools/exercise.py
git commit -m "feat: store bookmark folders on the existing parent rows"
```

---

### Task 6: Folders in the dialog, and the editor's folder row

**Files:**
- Modify: `eolie/dialog_bookmarks.py`
- Modify: `eolie/widget_bookmark_edit.py`
- Modify: `data/BookmarkEdit.ui` only if a folder row cannot be attached in code. Prefer attaching a `Gtk.DropDown` in `bookmark_grid` from Python, next to the address row, so the `.ui` stays as it is.
- Modify: `tools/exercise.py` (`s_bookmark_folders`)

**Interfaces:**
- Consumes: task 5 methods, `BookmarkEditWidget`
- Produces:
  - Sidebar keys `"all"`, `("folder", guid)` for `menu`, `toolbar`, `unfiled` and nested folders, then `("tag", tag_id)` after a separator row
  - Selecting a folder lists that folder's subfolders first, then its links. A subfolder row has `kind == "folder"` and `bookmark_id`. Activating it selects the sidebar row with that guid.
  - Selecting a tag clears the folder selection's effect and lists every link with that tag. `get_bookmarks(tag_id)` already skips `guid == uri`.
  - Header buttons `new_bookmark_button`, `new_folder_button`. Selected folder is the parent. All bookmarks or a tag uses parent guid `unfiled`.
  - New folder title `"New folder"`, then the editor... Spec says the title is selected for rename. Select the title text in a small rename: after `add_folder`, select that sidebar row and show the folder's title in `BookmarkEditWidget` only for links. For a new folder, set the sidebar label into an inline `Gtk.Entry` on that sidebar row, focused, text selected. On activate, `rename_folder`.
  - `BookmarkEditWidget` builds a `Gtk.DropDown` of folders (indented with `"—" * depth + " " + title`, depth 0 for the three roots). Model strings are parallel to a list of guids on the widget, `self._folder_guids`. Changing it calls `move_bookmark`. Existing bookmark shows `get_parent_guid`. A bookmark with no parent row shows `unfiled`. There is no GSetting.

- [ ] **Step 1: Write the failing scenario**

```python
def s_bookmark_folders():
    from eolie.dialog_bookmarks import BookmarksDialog
    from eolie.widget_bookmark_edit import BookmarkEditWidget
    news = App().bookmarks.add_folder("News", "toolbar")
    news_guid = App().bookmarks.get_guid(news)
    story = App().bookmarks.add("Story", "https://folders-ui.example/story",
                                None, ["reads"])
    App().bookmarks.move_bookmark(story, news_guid)
    loose = App().bookmarks.add("Loose", "https://folders-ui.example/loose",
                                None, [])
    dialog = BookmarksDialog(window())
    dialog.show()
    try:
        check(wait_for(lambda: dialog.dialog.get_mapped(), 5), "no dialog")
        keys = [row.key for row in _rows(dialog.sidebar)]
        for guid in ("menu", "toolbar", "unfiled", news_guid):
            check(("folder", guid) in keys, "sidebar missing %s" % guid)
        toolbar = [row for row in _rows(dialog.sidebar)
                   if row.key == ("folder", "toolbar")][0]
        dialog.sidebar.select_row(toolbar)
        shown = _rows(dialog.bookmark_list)
        check(any(getattr(row, "kind", "") == "folder" and
                  row.bookmark_id == news for row in shown),
              "toolbar list has no News folder")
        check(not any(getattr(row, "uri", "") ==
                      "https://folders-ui.example/story" for row in shown),
              "story is listed in the toolbar instead of inside News")
        news_row = [row for row in shown if row.bookmark_id == news][0]
        dialog.bookmark_list.emit("row-activated", news_row)
        selected = dialog.sidebar.get_selected_row()
        check(selected is not None and selected.key == ("folder", news_guid),
              "activating News did not select it")
        check("https://folders-ui.example/story" in dialog.listed_uris(),
              "News does not list the story")
        tag_id = App().bookmarks.get_tag_id("reads")
        tag_row = [row for row in _rows(dialog.sidebar)
                   if row.key == ("tag", tag_id)][0]
        dialog.sidebar.select_row(tag_row)
        check(dialog.listed_uris() == ["https://folders-ui.example/story"],
              "tag filter: %s" % dialog.listed_uris())
        dialog.search_entry.set_text("loose")
        check(wait_for(lambda: dialog.listed_uris() == [
            "https://folders-ui.example/loose"], 2),
              "search stayed inside the tag")
        dialog.search_entry.set_text("")
        check(wait_for(lambda: dialog.listed_uris() == [
            "https://folders-ui.example/story"], 2),
              "clearing search did not restore the tag")
        menu = [row for row in _rows(dialog.sidebar)
                if row.key == ("folder", "menu")][0]
        dialog.sidebar.select_row(menu)
        check(not dialog.delete_button.get_sensitive(),
              "Bookmarks Menu can be deleted")
        unfiled = [row for row in _rows(dialog.sidebar)
                   if row.key == ("folder", "unfiled")][0]
        dialog.sidebar.select_row(unfiled)
        dialog.new_bookmark_button.emit("clicked")
        editor = wait_for(
            lambda: [w for w in walk_widgets(dialog.dialog)
                     if isinstance(w, BookmarkEditWidget)], 3)
        check(editor, "new bookmark did not open the editor")
        created = editor[0]._BookmarkEditWidget__bookmark_id
        check(App().bookmarks.get_parent_guid(created) == "unfiled",
              "new bookmark folder")
        check(editor[0]._folder_guids[
            editor[0].folder_dropdown.get_selected()] == "unfiled",
              "dropdown does not show Other Bookmarks")
        editor[0].folder_dropdown.set_selected(
            editor[0]._folder_guids.index("toolbar"))
        check(App().bookmarks.get_parent_guid(created) == "toolbar",
              "dropdown did not move the bookmark")
        dialog.sidebar.select_row(
            [row for row in _rows(dialog.sidebar)
             if row.key == ("folder", news_guid)][0])
        dialog.new_folder_button.emit("clicked")
        nested = [row for row in _rows(dialog.sidebar)
                  if getattr(row, "key", None)
                  and row.key[0] == "folder"
                  and row.key[1] not in ("menu", "toolbar", "unfiled",
                                         news_guid)]
        check(nested, "new folder missing")
        check(App().bookmarks.get_parent_guid(
            App().bookmarks.get_id_by_guid(nested[0].key[1])) == news_guid,
              "new folder parent")
        dialog.sidebar.select_row(toolbar)
        news_row = [row for row in _rows(dialog.bookmark_list)
                    if getattr(row, "bookmark_id", None) == news][0]
        dialog.bookmark_list.select_row(news_row)
        dialog.delete_button.emit("clicked")
        alert = wait_for(
            lambda: [w for w in walk_widgets(dialog.dialog)
                     if isinstance(w, Adw.AlertDialog) and w.get_mapped()], 3)
        check(alert, "folder delete did not ask")
        alert[0].emit("response", "delete")
        check(wait_for(lambda: not App().bookmarks.is_folder(news), 3),
              "News folder still stored")
        check(App().bookmarks.get_parent_guid(story) == "toolbar",
              "story was not moved up to the toolbar")
    finally:
        close_dialog(dialog.dialog)
        for uri in ("https://folders-ui.example/story",
                    "https://folders-ui.example/loose", "https://"):
            row = App().bookmarks.get_exact_id(uri)
            if row:
                App().bookmarks.remove(row)
        for guid in list(App().bookmarks.get_guids()):
            row = App().bookmarks.get_id_by_guid(guid)
            if row and App().bookmarks.is_folder(row):
                App().bookmarks.remove(row)
```

`folder_dropdown` and `_folder_guids` are public attributes of `BookmarkEditWidget` from this task. Register the scenario after `s_bookmark_folders_db`. Run it before implementing. The filter `bookmark_folders` also runs `s_bookmark_folders_db`; that one must still pass.

- [ ] **Step 2: Run it**

Run: `python3 tools/exercise.py bookmark_folders`

The filter `bookmark_folders` also matches `bookmark_folders_db`. Expected: the new scenario fails, the db scenario still passes.

- [ ] **Step 3: Implement**

Replace `_fill_sidebar`. First row All bookmarks. Then a depth-first walk: for each root guid, append a folder sidebar row, then `list_children` folders only, recursing. Store `key = ("folder", guid)` and indent the label with `margin_start` of `6 + 12 * depth`. Append a `Gtk.ListBoxRow` with `set_selectable(False)` as the separator, then tag rows from `get_all_tags`.

`_links_for` for a folder key returns folder tuples tagged so `_show_rows` can build rows with `kind`. Extend `LinkRow` with `kind` defaulting to `"link"`. Folder rows display the title and no URI. `listed_uris` stays link-only so task 2's scenario keeps passing: All bookmarks still lists links and not folder rows.

`_on_row_activated`: a folder row selects the matching sidebar row instead of loading a URI. A link row keeps task 2's behaviour.

New bookmark: `add(title, uri, None, [])` is wrong for an empty URI because `get_id` and pages need a real URI. Create with `add(_("New bookmark"), "https://", None, [])` only when `get_exact_id("https://")` is `None`. If `https://` is taken, open that row in the editor and do not insert. Then `move_bookmark` into the selected folder (or `unfiled`) and push the editor.

New folder: show the list page first (`stack.set_visible_child_name("bookmarks")`), `add_folder(_("New folder"), parent_guid)`, select that sidebar row, and focus an entry on the row with the text selected. Sidebar selection and New bookmark do the same stack switch so the editor from a previous bookmark does not stay on screen.

Delete button sensitivity: sensitive for a selected link, and for a selected folder row whose guid is not in `("menu", "toolbar", "unfiled")`. Folder delete uses the spec's alert ("Delete folder?", body says the bookmarks move to the parent, responses `cancel` and `delete`) and calls `delete_folder`.

Editor dropdown: build in `BookmarkEditWidget.__init__` after the URI entry exists. Flat list, depth-first, same walk as the sidebar. `Gtk.DropDown.new_from_strings`. On `notify::selected`, `move_bookmark(self.__bookmark_id, guid)`. Guard a re-entrancy flag while setting the initial selection so construct does not move the bookmark.

Search handler from task 2 already searches the whole library. Do not scope it to the folder.

- [ ] **Step 4: Run it**

Run: `python3 tools/exercise.py bookmark`

Expected: `bookmark_library`, `bookmark_library_edit`, `bookmark_folders_db`, and `bookmark_folders` pass.

- [ ] **Step 5: Commit**

```bash
git add eolie/dialog_bookmarks.py eolie/widget_bookmark_edit.py tools/exercise.py
git commit -m "feat: browse and file bookmarks in folders"
```

---

### Task 7: Drag onto a folder and reorder

**Files:**
- Modify: `eolie/dialog_bookmarks.py`
- Modify: `eolie/database_bookmarks.py` (`reorder_children`)
- Modify: `tools/exercise.py` (`s_bookmark_drag`)

**Interfaces:**
- Consumes: `can_move`, `move_bookmark`, `list_children`
- Produces:
  - `reorder_children(parent_guid: str, ordered_ids: list) -> None` sets `position` to 0..n-1 in that id order. Ids must already be children of `parent_guid`.
  - Each `LinkRow` has a `Gtk.DragSource` (action MOVE) whose `prepare` returns `Gdk.ContentProvider.new_for_value` of the string `"%s"` % bookmark_id.
  - Each folder `LinkRow` and each folder `SidebarRow` has a `Gtk.DropTarget` for `GObject.TYPE_STRING`, action MOVE. Drop calls `move_bookmark(int(text), target_guid)` when `can_move` is true, then `reload()`.
  - Reorder drop on a link row in the same folder: build the child id list, move the dragged id to the target index, `reorder_children`.

- [ ] **Step 1: Write the failing scenario**

Do not synthesize a Wayland drag. Call the dialog method the drop handler uses.

```python
def s_bookmark_drag():
    from eolie.dialog_bookmarks import BookmarksDialog
    folder = App().bookmarks.add_folder("Shelf", "unfiled")
    guid = App().bookmarks.get_guid(folder)
    first = App().bookmarks.add("First", "https://drag.example/1", None, [])
    second = App().bookmarks.add("Second", "https://drag.example/2", None, [])
    App().bookmarks.move_bookmark(first, guid, 0)
    App().bookmarks.move_bookmark(second, guid, 1)
    dialog = BookmarksDialog(window())
    dialog.show()
    try:
        check(wait_for(lambda: dialog.dialog.get_mapped(), 5), "no dialog")
        dialog.reorder_dropped(guid, [second, first])
        unused, links = App().bookmarks.list_children(guid)
        check([row[0] for row in links] == [second, first],
              "reorder: %s" % [row[0] for row in links])
        check(dialog.move_dropped(str(first), "toolbar") is True,
              "drop on a folder did not move")
        check(App().bookmarks.get_parent_guid(first) == "toolbar",
              "parent after drop")
        toolbar_folders, toolbar_links = App().bookmarks.list_children(
            "toolbar")
        check(first in [row[0] for row in toolbar_links],
              "toolbar list missed the dropped bookmark")
        check(dialog.move_dropped(str(folder), guid) is False,
              "dropped a folder onto itself")
        shelf = [row for row in _rows(dialog.sidebar)
                 if row.key == ("folder", guid)][0]
        dialog.sidebar.select_row(shelf)
        row = dialog.bookmark_list.get_row_at_index(0)
        sources = [c for c in row.observe_controllers()
                   if isinstance(c, Gtk.DragSource)]
        check(sources, "bookmark row has no drag source")
    finally:
        close_dialog(dialog.dialog)
        for row_id in (first, second, folder):
            if App().bookmarks.get_uri(row_id):
                App().bookmarks.remove(row_id)
```

`observe_controllers` is GTK 4.10. The target is GTK 4.14. The drag-source check is inside `s_bookmark_drag` above. `move_dropped` calls `reload()`, which rebuilds the sidebar, so the test looks up the Shelf row again after the move.

- [ ] **Step 2: Run it**

Run: `python3 tools/exercise.py bookmark_drag`

Expected: FAIL, `move_dropped` missing.

- [ ] **Step 3: Implement**

`reorder_children` updates position inside one `SqlCursor(self, True)`.

`move_dropped(text, target_guid)` parses the id, calls `can_move` / `move_bookmark`, `reload()`, returns the bool.

`reorder_dropped(parent_guid, ordered_ids)` calls `reorder_children` and `reload()`.

Wire `DragSource` and `DropTarget` in `LinkRow` and folder sidebar rows. `prepare` returns the content provider. `drop` reads `value.get_string()` and calls `move_dropped`. Same controller style as `SitesManagerChild` (`eolie/sites_manager_child.py` lines 72-83): `Gtk.DragSource`, `Gdk.DragAction.MOVE`, `Gtk.DropTarget.new(GObject.TYPE_STRING, Gdk.DragAction.MOVE)`.

Reorder: on a link-row drop whose `get_parent_guid` equals the dragged row's parent, do not change parent; reorder instead. Use the list index of the target row among link rows of that folder.

- [ ] **Step 4: Run it**

Run: `python3 tools/exercise.py bookmark_drag`

Expected: PASS, and `bookmark_folders` still passes.

- [ ] **Step 5: Commit**

```bash
git add eolie/dialog_bookmarks.py eolie/database_bookmarks.py tools/exercise.py
git commit -m "feat: drag bookmarks between folders"
```

---

### Task 8: Importers write the folder tree

**Files:**
- Modify: `eolie/database_bookmarks.py` (`import_chromium`, `import_html`, `import_firefox`)
- Modify: `tools/exercise.py` (`s_bookmark_import_tree`)
- Modify: `docs/ROADMAP.md` (check phase 2 only)

**Interfaces:**
- Consumes: `add_folder`, `move_bookmark`, `add`, `get_exact_id`, `export_html`
- Produces: the three importers write parent links. They do not copy the folder name into tags. `export_html` writes nested `<H3>` / `<DL>` for the three roots. A file with no `<H3>` still imports links into `unfiled`, and `TAGS` still splits on commas.

- [ ] **Step 1: Write the failing scenario**

```python
def s_bookmark_import_tree():
    import json
    path = os.path.join(TMP, "chrome-bookmarks.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump({"roots": {
            "bookmark_bar": {"children": [
                {"type": "folder", "name": "News", "children": [
                    {"type": "url", "name": "Story",
                     "url": "https://tree.example/story"}]}]},
            "other": {"children": []},
            "synced": {"name": "Mobile bookmarks", "children": [
                {"type": "url", "name": "Phone",
                 "url": "https://tree.example/phone"}]},
        }}, handle)
    App().bookmarks.import_chromium(path)
    story = App().bookmarks.get_exact_id("https://tree.example/story")
    check(story, "nested chrome url missing")
    parent = App().bookmarks.get_id_by_guid(
        App().bookmarks.get_parent_guid(story))
    check(parent and App().bookmarks.get_title(parent) == "News",
          "story parent is %s" % App().bookmarks.get_parent_name(story))
    check(App().bookmarks.get_parent_guid(parent) == "toolbar",
          "News is not under the toolbar folder")
    check(App().bookmarks.get_tags(story) == [],
          "folder name imported as a tag: %s" % App().bookmarks.get_tags(story))
    phone = App().bookmarks.get_exact_id("https://tree.example/phone")
    mobile = App().bookmarks.get_id_by_guid(
        App().bookmarks.get_parent_guid(phone))
    check(mobile and App().bookmarks.get_title(mobile) == "Mobile bookmarks",
          "synced root")
    check(App().bookmarks.get_parent_guid(mobile) == "unfiled",
          "synced folder parent")
    html_path = os.path.join(TMP, "nested.html")
    App().bookmarks.export_html(html_path)
    text = open(html_path, encoding="utf-8").read()
    check("<H3>News</H3>" in text, "export has no folder heading")
    check("Bookmarks Toolbar" in text and "Other Bookmarks" in text,
          "export roots: %s" % text)
    # Flat file, no H3, still imports tags into Other Bookmarks.
    flat = os.path.join(TMP, "flat.html")
    with open(flat, "w", encoding="utf-8") as handle:
        handle.write("<!DOCTYPE NETSCAPE-BOOKMARK-FILE-1>\n"
                     "<DL><p><DT><A HREF=\"https://tree.example/flat\" "
                     "TAGS=\"one,two\">Flat</A></DL><p>\n")
    App().bookmarks.import_html(flat)
    flat_id = App().bookmarks.get_exact_id("https://tree.example/flat")
    check(flat_id and sorted(App().bookmarks.get_tags(flat_id)) ==
          ["one", "two"], "flat tags")
    check(App().bookmarks.get_parent_guid(flat_id) == "unfiled",
          "flat import folder")
```

Do not delete the user's real bookmarks: this scenario runs in the throwaway profile. Remove the rows it created at the end (`story`, `phone`, `flat`, and the News and Mobile folders) so later scenarios see an empty-enough database. `s_import_bookmarks` must stay green: it only checks `get_id` of the Brave URL, which still exists after the tree import.

Firefox: the scenario does not need a real `places.sqlite`. Assert the source no longer contains `tags = [parent_name]` by behaviour: that line is the fallback in `import_firefox` when `__get_tags_for_firefox_bookmark` returns empty. Removing it is the change. A comment in the task is not a test. Add a short fixture only if a places file is easy; otherwise the code deletion is verified by reading the function in review and by `s_import_bookmarks` still finding Firefox profiles. Do not skip the code change.

- [ ] **Step 2: Run it**

Run: `python3 tools/exercise.py bookmark_import_tree`

Expected: FAIL. Current `import_chromium` stores `News` as a tag and does not set a parent, so `get_parent_guid(story)` is `unfiled` and `get_tags` is `["News"]`.

- [ ] **Step 3: Implement**

`import_chromium`: walk `roots` with the parent guid, not a flat tag.

- `bookmark_bar` → parent guid `toolbar`
- `other` → `unfiled`
- `synced` → `add_folder(name or "Mobile bookmarks", "unfiled")`, then that folder's guid
- JSON `type == "folder"` → `add_folder(name, parent_guid)`, recurse with the new guid
- JSON `type == "url"` → if `get_exact_id` is `None` and the url starts with `http` and the title is non-empty, `add(title, url, None, [], 0)` then `move_bookmark` to the parent guid with the JSON position

Do not pass the folder name as a tag.

`import_firefox`: delete the fallback

```python
                        if not tags:
                            tags = [parent_name]
```

Leave the real tag lookup and the existing `set_parent` calls.

`import_html`: replace the flat `findAll("dt")` walk with a recursive walk of `<DL>` elements. An `<H3>` directly under a `<DT>` opens `add_folder` under the current parent (start parent guid `unfiled`). Nested `<DL>` is that folder's children. An `<A>` is a link: `TAGS` split on commas as in task 1; when `TAGS` is absent, the current `<H3>` text is a tag and the link's folder is the open folder, or `unfiled` when no `<H3>` is open. Skip non-http URIs. Skip URIs `get_exact_id` already knows.

`export_html`: replace the flat body. For each root in `FOLDER_ROOTS`, write `<DT><H3>translated-or-english name</H3>` and a `<DL>` of `list_children`. A folder child recurses. A link is the same `<A HREF TAGS>` line as task 1. Escape text. Keep the Netscape doctype and `<H1>Bookmarks</H1>`.

Check phase 2 on the roadmap. Leave the toolbar checkbox unchecked.

- [ ] **Step 4: Run it**

Run: `python3 tools/exercise.py bookmark`

Expected: every bookmark scenario passes, including `bookmark_export` (flat round-trip) and `import_bookmarks` (Brave URL still imports).

Then:

```bash
python3 tools/exercise.py --headless bookmark_shortcuts address_bar_enter
```

On a machine without mutter, run without `--headless` and accept the keyboard scenario SKIP. Say which one you ran.

Smoke test:

```bash
python3 -m compileall -q eolie && timeout 20 python3 run_local.py; echo "exit $?"
```

Expected: `exit 124`.

Click the menu item once in `python3 run_local.py` before calling phase 2 done: open the library, search, add a folder, drag a bookmark onto it, export. The scenarios do not move the pointer.

- [ ] **Step 5: Commit**

```bash
git add eolie/database_bookmarks.py tools/exercise.py docs/ROADMAP.md
git commit -m "feat: import and export bookmark folders"
```

---

## Spec coverage

| Spec requirement | Task |
|---|---|
| Netscape export, comma `TAGS`, re-import splits tags | 1 |
| Exact URI, refuse colliding edit, no second row | 1, 3 |
| Dialog, sidebar tags, search, empty state, open in tab | 2 |
| Edit, delete confirm, import, export button | 3 |
| Menu, Ctrl+B, one dialog, Ctrl+L no popover | 4 |
| Popover Bookmarks page stays | 4 (no popover edit) |
| Folder rows, roots, unfiled leftovers, rename, delete moves children | 5 |
| Dialog tree, tag filter, new bookmark/folder, dropdown | 6 |
| Drag and reorder | 7 |
| Chrome, HTML, Firefox import; nested export | 8 |
| Bookmarks toolbar | Not a task. Roadmap checkbox stays open |
| Floccus sync | Not a task |
| Sites sidebar | Not touched |
