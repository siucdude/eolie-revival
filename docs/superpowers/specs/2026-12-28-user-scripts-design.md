# User scripts: small programs for the sites you choose

Status: approved by the owner and built, 2026-12-28.

## Why

Articles about Eolie name missing extensions as a gap. WebKitGTK cannot run them yet: `WebKit.WebExtension`
refuses every package on 2.52.6 and 2.54.4 (checked 2026-12-28), and the next
piece is marked for 2.56 without the part that runs one. User scripts work today
on every system Eolie supports, and people can use the many that others have
already written.

## Goals

- Several scripts and styles, each with its own sites and an on/off switch.
- Add one from a file, by clicking a link to it, or by writing it in Eolie.
- Scripts in the common format (Tampermonkey, Violentmonkey, Greasemonkey) run
  unchanged when they need only what the first version offers.
- Before a script is added, the person sees which sites it can read and change,
  and what will not work.

## Not in this version

- Chrome or Firefox extensions. Eolie never calls these "extensions".
- Scripts that contact other sites (`GM_xmlhttpRequest`, `GM_download`). Step 2.
- Automatic updates, a script store, sync between computers, `GM_cookie`.

It has failed if a page can read a script's saved settings, if a script runs on a
site that was not shown, or if a broken script stops pages from loading.

## Approaches considered

- **A. Own scripts only.** Smallest. Most shared scripts would not work.
- **B. Shared scripts too.** Chosen by the owner, 2026-12-28.
- **C. Close to Tampermonkey.** Adds contact with other sites and updates.
  Largest, and a bad script or update could read accounts on other sites.

What popular scripts need, from the headers of 92 scripts in GitHub repositories
with the `userscript` topic and over 150 stars (2026-12-28):

| The first version offers | Scripts with all they ask for |
|---|---|
| Saved settings, styles, open a tab, clipboard | 30 of 92 (32%) |
| + a script's own menu commands, notifications | 37 of 92 (40%) |
| + extra files, fetched once when it is added | 51 of 92 (55%) |
| + contact with other sites (step 2) | 86 of 92 (93%) |

So this version includes the first three rows. Extra files were listed under C at
first; they move here because a copy that never changes carries little more risk
than the script itself. This counts what headers ask for. It does not prove that
each script works on WebKit.

## What people see

Settings, "User scripts" (replaces the "Custom script" row), opens a page:

    User scripts                                   [ Add… ]
      Wider Wikipedia       wikipedia.org             [on ]
      Hide YouTube Shorts   youtube.com               [off]
      My dark forum         2 sites, style            [on ]

A row opens the script: its sites, "Run in private pages" (off), the text to
edit, and Remove. Add… offers a file, or a new empty script or style.

Clicking a link that ends in `.user.js` or `.user.css`, or choosing a file, asks:

    Add "Wider Wikipedia"?
    By Jane Example, version 1.2
    It can read and change everything on:  *.wikipedia.org
    Also downloads: jquery.min.js from code.jquery.com
    Won't work in Eolie: contacting other sites
                                       [ Cancel ]  [ Add ]

A rule that does not say exactly which site it means (`*.pdf`, a regular
expression) counts as all sites. A script for all sites says "every site you visit, including your bank and mail".
Only a real click on a link opens this question; a page cannot open it by itself.

The main menu gets "Scripts on this page": those that match, their switches, and
the commands they add.

## Behaviour

- Same scripts in every space. Saved settings are shared between spaces too.
- Not in private pages unless allowed for that script. There it can read its
  saved settings, but what it saves is dropped.
- Changes take effect when a page is next loaded.
- Adding a script with the same name and namespace replaces it, after the same
  question, and keeps its settings and its switch.
- No updates by themselves. To update, add the newer file.
- The single script from older versions becomes "Custom script" in the list, for
  all sites, switched on, private pages off. It used to run in private pages:
  the release notes say so.

## How it works

- `eolie/user_scripts.py`: the list, the header parser and the site rules.
  Everything is in one SQLite file, `user_scripts.db`.
- Injected with `WebKit.UserScript` and `WebKit.UserStyleSheet` on each view's
  content manager. It removes only its own sheets: night mode has others there.
- Site rules: `@match`, `@include`, `@exclude`, `@exclude-match`, `@noframes`.
  WebKit's own list takes simple `@match` rules and works, subdomains included.
  A check in the wrapper decides the rest. `WebKit.WebExtensionMatchPattern`
  cannot be used: it refuses every pattern in release builds.
- Scripts run in a world of their own, one each, which the page cannot reach.
- Scripts with `@grant none` or `unsafeWindow` need the page's own world (about
  half of the 92). Their functions stay inside a closure, taken before the page's code runs,
  and each page view has a secret token. The page can see that a message channel
  exists, but a message without the token is dropped. One gap: a page can read
  an object (not a text or a number) that such a script saves. See note 96.
- `GM_getValue` answers at once, so values are part of the injected text and are
  refreshed when they change. The `GM.` forms return promises.
- `GM_addStyle` uses `adoptedStyleSheets`. A `<style>` element is blocked on
  sites with a strict content policy; this is not (both tested).
- Python answers only the functions a script's header asked for.
- Extra files: https only, at most 5 MB each, saved once. If one fails, the
  script is not added.
- A script that throws an error is logged by name. The page carries on.

## After the security review, 2026-12-30

- A script next to the page's own code that can save or ask for something does
  not run in frames, nor again when a page rewrites its document.
- WebKit always gets the list of sites, so code that gets out of Eolie's
  wrapper stays on the sites the person saw. Eolie's own pages are never on it.
- A script from the web gets no file from this computer or its network.
- The question names every site, and Add works after a second.
- Known limit: next to the page's code, a page can see objects (not plain text)
  that a script saves or reads. `@grant` without `unsafeWindow` avoids it.

## Checks

Scenarios in `tools/exercise.py`, against the local test site: runs only on its
sites; start and end timing; frames; private pages; spaces; saved settings after a
restart; a page trying to read or forge a script's messages; strict content
policy; the link question, and that a page cannot open it; extra files that fail;
replacing; moving the old single script; night mode at the same time; a script
with a syntax error. By hand: three popular scripts, chosen with the owner.

## Order

1. List, site rules, on/off, own scripts and styles, the old script moved.
2. The question before adding, links, extra files.
3. Saved settings and the other functions, menu commands.
4. "Scripts on this page", documents, website brief.

Later, on its own approval: contact with other sites, limited to the sites the
script lists (`@connect`), shown before adding, and without the person's logins.
