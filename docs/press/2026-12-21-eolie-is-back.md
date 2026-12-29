# Eolie is back

**The web, on a lighter breeze.**

*Written 21 December 2026. Updated 29 December 2026 for version 0.13.5.*

Cédric Bellegarde wrote the first version of Eolie in the summer of 2017. He
was already the author of Lollypop, the GNOME music player, and he wanted a web
browser that looked and felt like the rest of his desktop.

He named it after the Isole Eolie, the volcanic islands north of Sicily. In
the Odyssey, Aeolus lives there and gives Odysseus the winds tied up in a bag.
When LinuxUser reviewed the browser in April 2018, they went with the volcanoes
and called the piece "Browser-Eruption".

It was a small GNOME window with the address bar in the title and a narrow
column of the sites you had open. Ads were blocked from the start. If you
plugged your laptop into a bigger screen, Eolie remembered a separate zoom
level for it.

People packaged it for Arch, FreeBSD, openSUSE, Void and Nix, and translated it
on Weblate. Cédric's last release was 0.9.101, in January 2021. After that, GTK
and WebKitGTK moved on and Eolie did not. In January 2025 somebody asked him
whether the GNOME project should be archived. He answered that he couldn't find
the button. That April he closed the Flathub listing. His commit message was
"bye bye".

We started the revival in March 2026, under the name ExColo. Most of the work
was moving Eolie to GTK 4, libadwaita and WebKitGTK 6, which current GNOME apps
use. It is still GPL-3.0, and Cédric is still credited as the original author.
Firefox Sync had to go, because Mozilla's login kept changing and the libraries
Eolie used for it were abandoned.

## What it does today

Spaces are the biggest addition. A space has its own cookies, so you can be
signed in to the same site with your work account in one and your own account in
the other. History and bookmarks are shared between them.

Bookmarks have a proper library now (Ctrl+B) and a bar under the header. You can
bring them in from another browser, or save them as an XBEL file, the format the
floccus add-on uses. F9 hides the sidebar when you want the whole width for the
page. You can mute a single tab. If you turn it on, Eolie reopens your pages
after a crash.

Passwords go in your system keyring. That part taught us something: while
testing 0.13.0, we signed in to a site and Eolie never offered to save the
password. It had only changed a small icon in the address bar for a few seconds,
and we had missed it. Since 0.13.1 it asks.

Version 0.13.5 is a security release. Some of Eolie's old defaults trusted web
pages too much: a page could read the clipboard, or open another app without
asking. It can't any more. If you have an older version, please update.

Eolie doesn't send us your history, the addresses you visit or what you search
for. There are usage statistics and crash reports, and both are off unless you
turn them on. Once a day, Eolie asks GitHub whether there is a newer version.

## Getting it

Since 0.13.4 Eolie has its own package repositories, for `apt` and for Flatpak.
You add one once, and new versions arrive with your other updates. The `apt` one
is for Ubuntu 24.04 or newer, Debian 13, Zorin OS 18, Linux Mint 22 and Pop!_OS.
The Flatpak runs on other distributions too, on 64-bit Intel and AMD computers.
There are also packages for Fedora, Enterprise Linux 10 and Arch, but those have
had little testing. Eolie is not on Flathub or in the Snap Store.

We still call it a testing version. It is fine for everyday browsing, but we are
finding and fixing bugs every week, so keep your usual browser as the default for
now. If something breaks, please tell us.

- Website: https://eolie.io
- How to install: https://github.com/siucdude/eolie-revival#-installation
- This release: https://github.com/siucdude/eolie-revival/releases/tag/v0.13.5
- Report a bug: https://github.com/siucdude/eolie-revival/issues
- Contact: hello@eolie.io
