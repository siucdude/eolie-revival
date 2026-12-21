# Eolie is back

**The web, on a lighter breeze.**

In the summer of 2017, Cédric Bellegarde sat down and wrote a web browser.
He already kept a music player alive for the GNOME desktop, Lollypop, and
people who used it knew the shape of his work: one person, a calm interface,
and a name that sounded like a sweet. Three months later there was Eolie.

The name belongs to the Aeolian Islands, the Isole Eolie, seven volcanic
islands north of Sicily. In the Odyssey they are the home of Aeolus, the
keeper of the winds, who hands Odysseus a leather bag and tells him the winds
are in it. LinuxUser, writing about the browser in April 2018, pointed at
those islands and called the piece "Browser-Eruption". The browser was never
as fiery as Stromboli. It was the opposite idea: a small GNOME window, the
address bar in the title, a thin rail of the sites you actually visit, and
the ads already switched off. When you docked a laptop to a larger screen,
Eolie remembered a zoom for each one.

It shipped in the places GNOME software lived. The code sat in GNOME World.
Flathub carried `org.gnome.Eolie`. Arch, FreeBSD, openSUSE, Void and Nix
packaged it. Translators worked on it in Weblate. The last release from
Cédric was 0.9.101, in January 2021. GTK 3 and the old WebKitGTK bindings
aged out from under it. In January 2025 someone asked, kindly, whether it
was time to archive the GNOME project. Cédric answered that he could not
find the button. The repository stayed. Flathub went on offering 0.9.101.
The browser people installed from there is that 2021 release.

This year the same program is being carried on, under the name ExColo, as
Eolie Revival. Cédric stays the original author, on the copyright line he
wrote. The licence is still GPL-3.0. The version numbers start at 0.10,
because 0.9.101 is already taken and a package manager would treat 0.9.0 as
older. The port is GTK 4, libadwaita and WebKitGTK 6, which is what a GNOME
desktop speaks now. Firefox Sync, which the original used and which Mozilla
has since closed to this kind of client, is gone. Passwords stay in the
system keyring.

What you get in 0.12.2 is the browser Cédric sketched, brought up to date,
plus a few things the daily use asked for. Spaces keep two logins to the
same site apart, each with its own cookies. A bookmark library opens with
Ctrl+B. The bookmarks bar sits under the header, and a full bar no longer
pushes the window off the screen: what does not fit waits on a chevron at
the end. A tab can be muted on its own. Pages can be restored after a crash,
if you turn that on. Nothing about which pages you open is sent anywhere
unless you opt in, and even then the report has no addresses, titles or
searches.

It is not on Flathub yet. The install today is a `.deb` for Ubuntu, Debian,
Zorin OS, Linux Mint and Pop!_OS, or a Flatpak file from the GitHub release,
for any distribution that already has Flathub's GNOME runtime.

https://eolie.io
https://github.com/siucdude/eolie-revival/releases/tag/v0.12.2
hello@eolie.io

Eolie was a one-person browser that treated the desktop as a place to be
quiet. The wind in the name was never a storm. It still isn't.
