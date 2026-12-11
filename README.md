# Eolie Revival

A revival of [Eolie](https://gitlab.gnome.org/World/eolie), the GNOME web browser
by Cédric Bellegarde, ported to **GTK4, libadwaita and WebKitGTK 6.0** so it runs
on current Linux (developed on Zorin OS 18 / Ubuntu 24.04).

Status: work in progress. It launches and browses. See [docs/ROADMAP.md](docs/ROADMAP.md)
for what works and what doesn't.

## Quick start

```bash
sudo apt install python3-gi python3-gi-cairo python3-cairo python3-dateutil python3-bs4 \
  gir1.2-gtk-4.0 gir1.2-adw-1 gir1.2-webkit-6.0 gir1.2-soup-3.0 \
  gir1.2-secret-1 gir1.2-graphene-1.0 libglib2.0-bin

git clone https://github.com/siucdude/eolie-revival.git
cd eolie-revival
git checkout gtk4-migration
python3 run_local.py          # run from source (separate dev profile)
```

### Install as your browser

```bash
sudo apt install meson ninja-build
meson setup _build --prefix=$HOME/.local
meson install -C _build
```

Eolie then shows up in your app menu. To make it the default browser:
`xdg-settings set default-web-browser org.gnome.Eolie.desktop`.

## For contributors (human or AI)

- [AGENTS.md](AGENTS.md): setup, architecture, GTK4/WebKit 6 porting rules, git workflow. **Start here.**
- [docs/ROADMAP.md](docs/ROADMAP.md): feature status and task list
- [MAINTAINER_NOTES.md](MAINTAINER_NOTES.md): technical log of the port and every bug fixed

## License

GPL-3.0-or-later (see `COPYING`). Original author: Cédric Bellegarde.
