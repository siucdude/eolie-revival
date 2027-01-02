project('eolie',
  version: '0.13.6',
  meson_version: '>= 0.64.0',
)

# Eolie is pure Python: it needs the GObject-introspection typelibs at run
# time, not the -dev packages, so check those instead of dependency().
py_mod = import('python')
py_installation = py_mod.find_installation('python3')

message('Checking GObject introspection typelibs')
run_command(py_installation, '-c', '''
import gi
for ns, ver in [("Gtk", "4.0"), ("Adw", "1"), ("WebKit", "6.0"),
                ("Soup", "3.0"), ("Secret", "1"), ("Graphene", "1.0")]:
    gi.require_version(ns, ver)
    __import__("gi.repository." + ns)
''', check: true)

git = find_program('git', required: false)
revision = ''
if git.found()
  revision = run_command(git, '-C', meson.project_source_root(),
                         'describe', '--tags', '--always', '--dirty',
                         check: false).stdout().strip()
endif
# A build from the release tag (v0.10.0) is just "0.10.0"
if revision == '' or revision == 'v' + meson.project_version()
  revision = meson.project_version()
else
  revision = meson.project_version() + '+' + revision
endif

# base_id names the installed desktop file, metainfo and icons, and is the
# D-Bus name. The default is io.eolie.Eolie (org.gnome. is reserved on Flathub
# for GNOME's own apps). The .deb, RPM and Arch packages set org.gnome.Eolie:
# WebKit keeps site data in a folder with this name, so a change would lose it.
base_id = get_option('app-id')
if get_option('devel').enabled()
  appid = 'None'
else
  appid = base_id
endif

# Source file names and the GSettings schema id stay org.gnome.Eolie
project_id = 'org.gnome.Eolie'
python_dir = join_paths(get_option('prefix'), py_installation.get_install_dir())
LIBEXEC_DIR = join_paths(get_option('prefix'), get_option('libexecdir'))
# Not share/eolie: that is the user's profile dir with a ~/.local prefix
DATA_DIR = join_paths(get_option('prefix'), get_option('datadir'), 'eolie-app')
bindir = join_paths(get_option('prefix'), get_option('bindir'))

conf = configuration_data()
conf.set('DATA_DIR', DATA_DIR)
conf.set('LOCALE_DIR', join_paths(get_option('prefix'), get_option('datadir'), 'locale'))
conf.set('PYTHON_DIR', python_dir)
conf.set('libexecdir', LIBEXEC_DIR)
conf.set('BINDIR', bindir)
conf.set('VERSION', meson.project_version())
conf.set('REVISION', revision)
conf.set('APPID', appid)
conf.set('BASE_ID', base_id)

subdir('data')
subdir('po')
# The GNOME Shell search provider is still GTK3 code: not installed until
# it is ported (see docs/ROADMAP.md).
if get_option('search-provider').enabled()
  subdir('search-provider')
endif

install_subdir(
  'eolie',
  install_dir: python_dir,
  exclude_directories: ['__pycache__'],
)

configure_file(
  input: 'eolie.in',
  output: 'eolie',
  configuration: conf,
  install_dir: bindir,
  install_mode: 'rwxr-xr-x',
)

gnome = import('gnome')
gnome.post_install(
  glib_compile_schemas: true,
  gtk_update_icon_cache: true,
  update_desktop_database: true,
)
