# Eolie reads its UI files, CSS, HTML and JavaScript from disk
# (eolie/utils.py:get_resource_path), so install them as plain files into
# DATA_DIR rather than compiling eolie.gresource.

install_data(
  'application.css',
  'error.css',
  'start.html',
  'end.html',
  'start_file.html',
  'end_file.html',
  'error.html',
  'phishing.html',
  'Extensions.js',
  'Readability.js',
  'Readability-readerable.js',
  'Readability_check.js',
  'Readability_get.js',
  'BookmarkEdit.ui',
  'BookmarkRatingWidget.ui',
  'DialogClearData.ui',
  'DialogCredentials.ui',
  'DialogNotifications.ui',
  'DialogSearchEngine.ui',
  'LanguagesMenu.ui',
  'PopoverCredentials.ui',
  'PopoverDownloads.ui',
  'PopoverGeolocation.ui',
  'PopoverImages.ui',
  'PopoverJavaScript.ui',
  'PopoverUri.ui',
  'PopoverWebView.ui',
  'RowDownload.ui',
  'ScriptsMenu.ui',
  'SettingsDialog.ui',
  'Shortcuts.ui',
  'SitesManagerChild.ui',
  'ToolbarActions.ui',
  'ToolbarEnd.ui',
  'ToolbarMenu.ui',
  install_dir: DATA_DIR,
)

install_subdir('javascript', install_dir: DATA_DIR)
install_subdir('hunspell', install_dir: DATA_DIR)
install_subdir('jsqr', install_dir: DATA_DIR)

# Used only inside a Flatpak (eolie/utils.py: retry_flatpak_spawn)
install_data(
  'flatpak/flatpak-spawn',
  install_dir: join_paths(DATA_DIR, 'flatpak'),
  install_mode: 'rwxr-xr-x',
)

# The same file as run_local.py uses. There were two until 0.14.0, and a key that
# was only in the other one ended the installed app.
install_data(
  join_paths('glib-2.0', 'schemas', project_id + '.gschema.xml'),
  install_dir: join_paths(get_option('datadir'), 'glib-2.0', 'schemas'),
)

# Not available in GNOME Platform
if get_option('flatpak').enabled()
  install_data(
    'org.gnome.settings-daemon.plugins.color.gschema.xml',
    install_dir: join_paths(get_option('datadir'), 'glib-2.0', 'schemas'),
  )
endif

# Catalogs in po/ translate the running app. This desktop file and the
# metainfo are still installed in English.
desktop_file = configure_file(
  input: project_id + '.desktop.in',
  output: base_id + '.desktop',
  configuration: conf,
  install_dir: join_paths(get_option('datadir'), 'applications'),
)

desktop_file_validate = find_program('desktop-file-validate', required: false)
if desktop_file_validate.found()
  test('Validate desktop file', desktop_file_validate, args: [desktop_file])
endif

# A build under another id (the Flatpak's io.eolie.Eolie) says that it
# replaces org.gnome.Eolie, so software centres treat them as one app.
appdata_conf = configuration_data()
appdata_conf.set('BASE_ID', base_id)
if base_id != project_id
  appdata_conf.set('RENAMED_FROM', '''  <provides>
    <id>@0@</id>
  </provides>
  <replaces>
    <id>@0@</id>
  </replaces>
'''.format(project_id))
else
  appdata_conf.set('RENAMED_FROM', '')
endif
appdata_file = configure_file(
  input: project_id + '.appdata.xml.in',
  output: base_id + '.metainfo.xml',
  configuration: appdata_conf,
  install_dir: join_paths(get_option('datadir'), 'metainfo'),
)

appstreamcli = find_program('appstreamcli', required: false)
if appstreamcli.found()
  test('Validate appdata file', appstreamcli,
       args: ['validate', '--no-net', '--explain', appdata_file])
endif

compile_schemas = find_program('glib-compile-schemas', required: false)
if compile_schemas.found()
  test('Validate schema file', compile_schemas,
       args: ['--strict', '--dry-run',
              join_paths(meson.current_source_dir(), 'glib-2.0', 'schemas')])
endif

subdir('icons')
