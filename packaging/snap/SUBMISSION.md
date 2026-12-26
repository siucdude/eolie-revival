# Snap Store: what you submit

The name `eolie` was free on 2026-12-26 (`snap info eolie` said no snap).
Names are permanent, so register it before someone else does. This file
does not register it and does not upload anything.

A listing is possible. The snap has to be strictly confined. Classic
confinement is refused when the only reason is that strict was hard, and
this browser can follow the same shape as the other WebKitGTK 6 snaps:
the `browser-support` plug without `allow-sandbox`, plus the small preload
that lets WebKit use shared memory. Do not ask the store for
`allow-sandbox: true`. That plug is for a few trusted publishers, and a
new request is turned down. WebKit's own inner sandbox then stays off.
The snap's confinement is the boundary. Say that in the review thread if
a reviewer asks.

This is not the package to recommend on the day of 1.0. The `.deb` stays
the one for Ubuntu, Debian, Mint, Pop!_OS and Zorin. The snap is the
store listing and the auto-update, after you have opened a page in it.

## Before you build

Install the tools once:

```bash
sudo snap install snapcraft --classic
sudo snap install lxd
sudo lxd init --auto
```

`python3-bs4` and `python3-sentry-sdk` are in Ubuntu universe. If the
build cannot find them, the archive the builder uses does not have
universe enabled. Stop and fix that before changing the recipe.

## Build and try it

From a checkout of this branch, on a machine that is not in the middle of
something else (the build downloads the GNOME content snap). The recipe
is `snap/snapcraft.yaml`, so run this at the top of the checkout:

```bash
cd ~/code/eolie-revival-snap
sg lxd -c 'cd ~/code/eolie-revival-snap && snapcraft pack'
sudo snap install --dangerous ./eolie_*.snap
snap run eolie
```

The install also pulls `webkitgtk-6-gnome-2404`. That is WebKit built for
the GNOME 46 snap. If the window never appears, check the plug:

```bash
snap connections eolie
sudo snap install webkitgtk-6-gnome-2404
sudo snap connect eolie:webkitgtk-6-gnome-2404 webkitgtk-6-gnome-2404:webkitgtk-6-gnome-2404
```

If it dies at once with `segmentation fault` and no Python traceback, the
GNOME content snap is too old. Revision 153 ships GTK 4.18, which crashes
on a compositor that speaks linux-dmabuf v6. Stable revision 188 ships
GTK 4.20. That snap is shared by every GNOME snap on the machine:

```bash
snap list gnome-46-2404
sudo snap refresh gnome-46-2404
snap run eolie
```

An `IOT instruction (core dumped)` just after "building block-ads filter"
was the ad list being compiled off the main thread. WebKit 2.55 aborts
there. Toolbar buttons with no icon were the Cosmic theme, which the snap
does not ship; the snap uses Adwaita for icons. Both are fixed in the app.
Install a snap built after that fix, then run it again.

Then run the automatic check. It restarts inside the snap and tests that
settings and passwords are kept and that the video decoders are there:

```bash
packaging/snap/check.sh
```

These plugs do not connect by themselves: `camera`, `audio-record` and
`removable-media`. `snap connections eolie` shows a dash next to them. Passwords
need no plug: libsecret keeps them in a file of the snap, locked with a key from
the desktop portal.

A video call needs `sudo snap connect eolie:camera` and
`sudo snap connect eolie:audio-record`. Put those lines in the store
description, or ask for auto-connection in the forum's privileged
interfaces category.

Open a page, play a YouTube video, and save a file. Then remove the trial:

```bash
sudo snap remove eolie
```

If every page stays blank and the journal mentions bubblewrap or a user
namespace, that is WebKit's inner sandbox hitting the snap. Do not switch
the recipe to classic. Note the journal line and we adjust the recipe.
`snapcraft-preload` is already there for the shared-memory denial
(`/dev/shm/WK2SharedMemory`).

Passwords stay inside this snap. They do not appear in the `.deb` or the
Flatpak, and a password saved here does not show up in those.

## Register, then upload to edge

Build the file you upload from the release tag. A build from a branch can
carry the last release's version number and newer code.

A new name is reviewed by hand before it is yours. The store said within 2
working days when it started this (March 2024), so register it ahead of
the day you want to upload.

This needs your Ubuntu One account. The publisher name shown in the store
should be ExColo.

```bash
snapcraft login
snapcraft register eolie
snapcraft upload ./eolie_*.snap --release=edge
```

`grade: devel` in `snapcraft.yaml` is deliberate. The store will not put
that build on stable or candidate, only on edge or beta. Leave the first upload on `edge`.

People try it with:

```bash
sudo snap install eolie --edge
```

## The review you file

Uploading a new dbus name stops in manual review. Open one thread in the
store-requests category on https://forum.snapcraft.io :

- Snap name: `eolie`
- Upstream: https://github.com/siucdude/eolie-revival
- You are the publisher
- Ask for the session dbus name `io.eolie.Eolie` (slot in
  `snapcraft.yaml`), because `Gtk.Application` owns that name
- Say `browser-support` is used without `allow-sandbox`
- Do not ask for classic confinement

`browser-support` without that attribute connects by itself. The dbus
name does not.

## Store page

Filled in on 2026-12-26 at https://snapcraft.io/eolie/listing . The store no
longer reads title, summary, description or license from `snapcraft.yaml`:
change them on that page. What it holds:

- Title: Eolie
- Summary: The web, on a lighter breeze.
- License: GPL-3.0-or-later
- Banner: `docs/screenshots/store-banner.png`
- Links: https://eolie.io , https://github.com/siucdude/eolie-revival/issues ,
  mailto:hello@eolie.io
- Icon: the scalable icon already copied to `meta/gui` by the recipe
- Screenshots: a window on a public page. No personal tabs, bookmarks or
  accounts
- Keep the sentence that the browser is in testing, until you are ready
  to drop it for 1.0

Stable comes later: change `grade: devel` to `grade: stable`, build again,
upload, and release to stable only after the edge build has been used.

```bash
snapcraft upload ./eolie_*.snap --release=stable
```

## What this does not do

- It does not replace the `.deb`, the RPM, the Arch package or the Flatpak.
- It does not go to Flathub. That submission stays yours, by hand, and not
  before about 21 January 2027.
- arm64 is a second build, after amd64 has opened a page.
- Pop!_OS can install it with `snap install` once snapd is installed. The
  graphical store people see first is Ubuntu App Center.
