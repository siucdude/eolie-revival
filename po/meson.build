# Installed catalogs. Compiled by eolie/translations.py so a build machine
# without the gettext package still ships them. `meson test` compiles
# every language in LINGUAS.
py_mod = import('python')
py_installation = py_mod.find_installation('python3')

test('translations', py_installation, args: [
  meson.project_source_root() / 'eolie' / 'translations.py',
  meson.project_source_root() / 'po',
  meson.current_build_dir() / 'locale',
])

meson.add_install_script(
  py_installation.full_path(),
  meson.project_source_root() / 'eolie' / 'translations.py',
  meson.project_source_root() / 'po',
  join_paths(get_option('prefix'), get_option('datadir'), 'locale'),
)
