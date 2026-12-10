# AGENTS.md: Eolie Revival

Instructions for any AI coding agent working in this repo (Claude Code, Cursor,
Antigravity/agy, Grok, …) and for humans. Read this file fully before changing code.
If your tool did not load it automatically, read it now.

## What this is

A revival of **Eolie**, an abandoned GNOME web browser by Cédric Bellegarde
(GPL-3.0). It is written in Python with PyGObject. We are porting it from
GTK3/WebKit2 4.x to **GTK4 + libadwaita + WebKitGTK 6.0**. The goal is a
browser the owner can use every day on their Linux desktop.

- Working branch: **`gtk4-migration`**. All current work goes here or on feature
  branches from it. `master` holds the old GTK3/WebKit2 4.1 baseline: don't
  develop on it.
- Repo: `github.com/siucdude/eolie-revival` (private).
- Local path: `~/code/eolie-revival`. Keep it **out of** OneDrive/Insync and other
  cloud-sync folders, because cloud sync corrupts `.git`.

## Docs map

| File | What it holds |
|---|---|
| `AGENTS.md` (this) | How to work in the repo: setup, run, architecture, rules |
| `docs/ROADMAP.md` | What's left to do, feature status checklist. **Update it as you finish work.** |
| `MAINTAINER_NOTES.md` | Technical log of the GTK4 port: every API change made and every runtime bug fixed, with root causes |
| `docs/superpowers/plans/2026-03-28-gtk4-migration.md` | The original GTK4 migration plan |
| `CLAUDE.md`, `GEMINI.md` | Thin pointers to this file for tools that look for those names |

## Environment

Target: Zorin OS 18 / Ubuntu 24.04 base, Python 3.12, GTK 4.14+, libadwaita 1.5+,
WebKitGTK 2.50+ (WebKit 6.0 API), libsoup 3.

```bash
sudo apt install python3-gi python3-gi-cairo python3-cairo python3-dateutil python3-bs4 \
  gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-webkit-6.0 gir1.2-soup-3.0 \
  gir1.2-secret-1 gir1.2-graphene-1.0 libglib2.0-bin
```

No pip installs are needed to run. `requirements.txt` is legacy and only matters
for Firefox Sync, which is disabled and planned for removal.

## Run

```bash
python3 run_local.py
```

- Runs straight from the source tree: no meson/ninja build, no install.
- `run_local.py` sets `XDG_DATA_DIRS` and `GSETTINGS_SCHEMA_DIR`, and compiles
  `data/glib-2.0/schemas/gschemas.compiled` if it's missing or stale (it is git-ignored).
- The app id is `org.gnome.Eolie.Local`. User data lives in `~/.local/share/eolie`
  (bookmarks/history SQLite, favicons, cookies).
- Expected harmless startup lines: `PyFxA missing`, `Hawk missing`, `Cyrpto missing`.

### Smoke test (do this after every change)

```bash
python3 -m compileall -q eolie && timeout 20 python3 run_local.py; echo "exit $?"
```

`exit 124` means it ran for 20 s and was killed by timeout. That's **good**. Any
Python traceback, `AttributeError`, `Gtk-CRITICAL`, or a core dump is a failure.
A launch test is not enough on its own: also exercise the feature you touched in
the real window (open sites, tabs, the dialog you changed). There is no automated
test suite yet.

## Architecture (eolie/, ~110 modules, ~22k lines)

| Area | Files | Notes |
|---|---|---|
| App entry/singleton | `application.py`, `define.py` (`App()`), `settings.py` | `Application(Gtk.Application)`; `App()` returns the global instance everywhere |
| Windows | `window.py`, `window_state.py` | `Window(Adw.ApplicationWindow)` |
| Per-window content | `container*.py` | `Container(Gtk.Paned)`: webview stack, sidebar, overlay, expose (tab overview), reading mode |
| Web views | `webview.py` + `webview_*.py` mixins | `WebViewMeta` combines navigation, signals, JS, menus, artwork, errors, credentials, night mode, state |
| WebKit session | `context.py` | URI schemes (`internal:`, `populars:`, `accept:`), cookies, downloads, favicons |
| Content blocking | `content_blocker*.py` | Ads/phishing/images/media/popups/scripts via WebKit `UserContentFilterStore` |
| Storage | `database_*.py`, `sqlcursor.py`, `helper_passwords.py` | SQLite (bookmarks/history/settings), libsecret for passwords |
| UI | `toolbar*.py`, `popover_*.py`, `dialog_*.py`, `menu_*.py`, `widget_*.py`, `pages_manager_*.py`, `sites_manager*.py` | Many load GtkBuilder `.ui` files from `data/` |
| Night mode CSS | `css_*.py`, `webview_night_mode.py` | A small CSS parser that rewrites page colours |
| Assets | `data/*.ui`, `data/*.css`, `data/javascript/*.js`, `data/Readability*.js` | Loaded **from disk**, not GResource (see below) |

### Resources load from disk, not GResource

The original app compiled `data/` into a `.gresource`. That step is bypassed:

- `utils.get_resource_path("/org/gnome/Eolie/Foo.ui")` maps to `data/Foo.ui`
- `builder.add_from_file(get_resource_path(...))`, not `add_from_resource`
- `webview.run_javascript_from_gresource()` reads JS from `data/`

New UI or JS files go in `data/` and are referenced the same way.

## GTK4 / WebKit 6 porting rules (the bugs we keep hitting)

When you touch old code, convert these. `MAINTAINER_NOTES.md` has the full list
and the reasoning behind each.

- `widget.destroy()` exists **only on `Gtk.Window`**. Elsewhere use
  `parent.remove(child)` or `widget.unparent()`. For webviews:
  `stop_loading()` then remove.
- `Gtk.Widget.forall()` is gone. Use `utils.widget_forall(widget, cb)`.
- `get_toplevel()` → `get_root()`. `add()` → `append()` / `set_child()`.
- GTK3 event signals (`button-press-event`, `key-press-event`, …) → event
  controllers (`Gtk.GestureClick`, `Gtk.EventControllerKey`, …) via `add_controller()`.
- No blocking `dialog.run()`. Use `present()` plus a response callback.
- `Gtk.Popover.new()` + `set_parent()`. Dispose of popovers with `unparent()`.
- `ScrolledWindow` doesn't auto-wrap in a `Viewport`. Wrap non-scrollable children explicitly.
- `query-tooltip` handlers must set text on the `Gtk.Tooltip` argument and return
  a bool, never call `set_tooltip_*` (that causes infinite recursion).
- `Adw.HeaderBar` is final, so it can't be subclassed. Wrap it (see `toolbar.py`).
- **WebKit 6:** most `WebKit.WebContext` data APIs moved to `WebKit.NetworkSession`:
  website data manager, cookie manager, `download_uri`, TLS policy, proxy.
  `WebContext.get_default()` plus those calls is a bug. Get the session from the
  webview (`webview.get_network_session()`) or `NetworkSession.get_default()`.
- **WebKit 6:** `run_javascript` is gone. `webview.py` provides a compatibility
  `run_javascript()` wrapper over `evaluate_javascript`: use it, don't add new direct calls.
- **WebKit 6:** the `create` signal handler must return `None` and open the tab
  manually (see Bug 1 in `MAINTAINER_NOTES.md`). Returning a WebView aborts the process.
- Guards like `if hasattr(context, "...")` often hide a feature that silently
  does nothing on WebKit 6. Treat them as TODOs, not fixes.
- GTK3-only optional libs (`GtkSpell 3.0`, `Unity 7.0`) can't load next to GTK4.
  They're wrapped in try/except and effectively disabled.

Before writing code against an API, check the current GTK4 / libadwaita /
WebKitGTK 6 docs (docs.gtk.org, gnome.pages.gitlab.gnome.org/libadwaita,
webkitgtk.org/reference/webkitgtk/stable). Don't trust memories of GTK3 or WebKit2.

## Code style

- Follow the existing style: 4 spaces, docstrings with `@param … as type` /
  `@return`, private members as `self.__name`, mixins for webview behaviour.
- Use raw strings for regexes (`r"..."`). Several old ones trigger `SyntaxWarning`.
- Keep changes focused. Don't reformat files you aren't otherwise changing.
- Log with `eolie.logger.Logger`, not `print`.

## Git workflow

- Branch from `gtk4-migration`: `fix/<thing>` or `feat/<thing>`. Merge back when
  the smoke test passes and the feature works by hand.
- Small commits with conventional prefixes (`fix:`, `feat:`, `docs:`, `refactor:`).
  Push often: GitHub is the backup.
- After fixing a runtime bug, add a short entry to `MAINTAINER_NOTES.md` §4
  (symptom, root cause, file, fix). After finishing a roadmap item, tick it in `docs/ROADMAP.md`.

## Working with several AI tools

- **One agent edits a working tree at a time.** Two agents writing the same files
  at once (for example Cursor and Claude Code both in `~/code/eolie-revival`)
  overwrite each other. To run in parallel, give each agent its own git worktree
  and branch:
  `git worktree add ../eolie-revival-<task> -b fix/<task> gtk4-migration`.
- Commit or stash before handing the repo to another tool, so each tool starts from a clean tree.
- Research-only tools (web search, docs lookup) can run any time. Paste their
  conclusions into an issue, `docs/ROADMAP.md`, or the prompt, not into code directly.
- Every tool follows this file. If you learn something every agent should know,
  add it **here**, not in a tool-specific file.
- Never commit secrets, `~/.local/share/eolie` data, or `.claude/settings.local.json`.
