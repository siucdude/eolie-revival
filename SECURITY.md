# Security policy

## Reporting a vulnerability

Please **don't** open a public issue for security problems. Email
**hello@eolie.io** with:

- what the problem is and what an attacker could do with it,
- the steps to reproduce it (a test page or URL helps),
- the Eolie version (main menu → About) and your distribution.

You'll get a reply within a few days. Once a fix is released, the report is
credited in the release notes unless you prefer otherwise.

## Supported versions

Only the latest release gets security fixes. Web content is rendered by
**WebKitGTK**, which is updated by your distribution (or by the GNOME runtime for
the Flatpak): keep your system updated to get the engine's security fixes.
Engine bugs belong upstream at https://bugs.webkit.org.
