# Fedora and Enterprise Linux 10. Build it on the release it is for: Fedora
# installs Python modules under a versioned directory and Meson writes that
# path into the launcher, so one RPM fits one Python version.
# packaging/build-package.sh builds, installs and starts it in a container.

Name:           eolie
Version:        0.14.0
Release:        1%{?dist}
Summary:        Web browser for GNOME

# data/hunspell (en_US word list) is under the SCOWL licence, see its COPYING
# data/jsqr (jsQR) is under the Apache-2.0 licence, see its LICENSE.
# Both files are installed with the rest of %{_datadir}/eolie-app.
License:        GPL-3.0-or-later AND LicenseRef-SCOWL AND Apache-2.0
URL:            https://eolie.io
Source0:        https://github.com/siucdude/eolie-revival/archive/refs/tags/v%{version}/eolie-revival-%{version}.tar.gz

BuildArch:      noarch

BuildRequires:  meson >= 0.64
BuildRequires:  python3-devel
BuildRequires:  desktop-file-utils
BuildRequires:  appstream
BuildRequires:  gettext
# Meson's configure step loads the typelibs
BuildRequires:  python3-gobject
BuildRequires:  gtk4 >= 4.14
BuildRequires:  gtk-update-icon-cache
BuildRequires:  libadwaita >= 1.5
BuildRequires:  webkitgtk6.0 >= 2.50
BuildRequires:  libsoup3
BuildRequires:  libsecret
BuildRequires:  graphene

Requires:       python3-gobject
Requires:       python3-cairo
Requires:       python3-beautifulsoup4
Requires:       gtk4 >= 4.14
Requires:       libadwaita >= 1.5
Requires:       webkitgtk6.0 >= 2.50
Requires:       libsoup3
Requires:       libsecret
Requires:       graphene
Requires:       hicolor-icon-theme
# Crash reports. Without it Eolie runs and reports stay off
Recommends:     python3-sentry-sdk
Recommends:     gstreamer1-plugins-good

%description
Eolie is a web browser built on WebKitGTK. This revival, maintained by
ExColo, ports it to GTK 4, libadwaita and WebKitGTK 6.0.

%prep
%autosetup -n eolie-revival-%{version}

%build
%meson -Dapp-id=org.gnome.Eolie
%meson_build

%install
%meson_install
%find_lang %{name}

%check
%meson_test

%files -f %{name}.lang
%license COPYING
%doc README.md AUTHORS
%{_bindir}/eolie
%{python3_sitelib}/eolie/
%{_datadir}/eolie-app/
%{_datadir}/applications/org.gnome.Eolie.desktop
%{_datadir}/metainfo/org.gnome.Eolie.metainfo.xml
%{_datadir}/glib-2.0/schemas/org.gnome.Eolie.gschema.xml
%{_datadir}/icons/hicolor/*/apps/org.gnome.Eolie*

%changelog
* Thu Dec 31 2026 ExColo <hello@eolie.io> - 0.14.0-1
- Phishing warnings, 2FA codes, user scripts, links without tracking
- Updates from the repository on packages.eolie.io

* Tue Dec 29 2026 ExColo <hello@eolie.io> - 0.13.5-1
- Security fixes: clipboard, certificates, downloads, other apps, saved logins

* Sun Dec 27 2026 ExColo <hello@eolie.io> - 0.13.4-1
- The sidebar says when a new version is out; a sent crash report is not asked about again

* Sun Dec 27 2026 ExColo <hello@eolie.io> - 0.13.3-1
- www.wikipedia.org opens without a long wait; crash fix for the Flatpak

* Sun Dec 27 2026 ExColo <hello@eolie.io> - 0.13.2-1
- No empty strip over the page, tidier bookmark library, new store pictures

* Sat Dec 26 2026 ExColo <hello@eolie.io> - 0.13.1-1
- Eolie asks to save a password again, on every kind of login form

* Sat Dec 26 2026 ExColo <hello@eolie.io> - 0.13.0-1
- Sidebar button, XBEL bookmark import and export, working feature switches

* Thu Dec 24 2026 ExColo <hello@eolie.io> - 0.12.6-1
- User agent follows the WebKitGTK this package is built against

* Thu Dec 24 2026 ExColo <hello@eolie.io> - 0.12.5-1
- First RPM
