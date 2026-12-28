# User Scripts Implementation Plan

**Goal:** Several user scripts and styles, each with its own sites, added from a file or a link.

**Architecture:** `user_script.py` reads a script's header and turns its site rules into regular
expressions. `user_scripts.py` stores scripts and their saved settings. `webview_user_scripts.py`
puts them on a page and answers what they ask. `data/javascript/UserScript.js` is the wrapper
that runs one script. The dialogs and the menu only talk to the store.

**Spec:** `docs/superpowers/specs/2026-12-28-user-scripts-design.md` (approved 2026-12-28)

## Global constraints

- Python 3.12, GTK 4.14, libadwaita 1.5, WebKitGTK 2.50 or newer. No new dependencies.
- Never call them "extensions".
- Extra files: https only (this computer itself is allowed), 5 MB each, saved once.
- Python answers only what the header's `@grant` lines name.
- Private pages: only if allowed for that script, and a private page saves nothing.

## Review focus

1. A script that will not parse: other scripts and the page still work.
2. A page that replaces `JSON`, `Promise` or `Object.prototype.toJSON` learns no token.
3. A link that ends in `.user.js` but is a web page (GitHub's file view): it opens as a page.
4. A script name with line breaks or 10,000 letters in the question: cleaned and cut.
5. `GM_setValue` called in a loop: one write to disk, not thousands.

## Task 1: read a script (`eolie/user_script.py`, scenario `user_script_header`)

- [x] `UserScript(text, is_style)`: `name`, `namespace`, `version`, `author`, `grants`, `requires`,
      `resources`, `run_at`, `noframes`, `includes`, `excludes`, `page_world`, `unsupported`,
      `sites()`, `every_site`, `matches(uri)`, `allow_list()`; `with_header(text, name, is_style)`
- [x] `sections()` for a style: its `@-moz-document` blocks with their rules
- [x] Test: match rules, globs, regular expressions, excludes, ports, bad headers

## Task 2: store and run (`user_scripts.py`, `webview_user_scripts.py`, `UserScript.js`)

- [x] `UserScripts`: `add(text, is_style, files)`, `remove(id)`, `set_text`, `set_enabled`,
      `set_private`, `get(id)`, `find(script)`, `version`, `flush()`, signal `changed`
- [x] `WebViewUserScripts.apply_user_scripts()`, called before a page is loaded
- [x] The old `user-script-uri` becomes a script at start
- [x] Tests: `user_scripts_run`, `user_scripts_private`, `user_scripts_old_setting`

## Task 3: settings pages (`dialog_user_scripts.py`)

- [x] List with switches, Add… menu, edit page; test `user_scripts_settings`

## Task 4: adding (`user_script_install.py`)

- [x] `install(window, text, is_style, uri)`: question, extra files, replace
- [x] Links: a click only, GET only, a web page opens as a page; test `user_scripts_link`

## Task 5: functions and menu

- [x] The granted functions; `menu_user_scripts.py`; tests `user_scripts_values`,
      `user_scripts_page_world`, `user_scripts_menu`

## Task 6: documents, whole suite, pull request
