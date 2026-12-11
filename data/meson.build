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
  'Extensions.js',
  'Readability.js',
  'Readability-readerable.js',
  'Readability_check.js',
  'Readability_get.js',
  'BookmarkEdit.ui',
  'BookmarkRatingWidget.ui',
  'DialogClearData.ui',
  'DialogCredentials.ui',
  'DialogImportBookmarks.ui',
  'DialogModifyUA.ui',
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
  'QuitDialog.ui',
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

configure_file(
  input: 'AboutDialog.ui.in',
  output: 'AboutDialog.ui',
  configuration: conf,
  install_dir: DATA_DIR,
)

install_data(
  project_id + '.gschema.xml',
  install_dir: join_paths(get_option('datadir'), 'glib-2.0', 'schemas'),
)

# Not available in GNOME Platform
if get_option('flatpak').enabled()
  install_data(
    'org.gnome.settings-daemon.plugins.color.gschema.xml',
    install_dir: join_paths(get_option('datadir'), 'glib-2.0', 'schemas'),
  )
endif

# Translations are not in this repository yet (po/ was never imported), so
# the desktop and appdata files are installed untranslated.
desktop_file = configure_file(
  input: project_id + '.desktop.in',
  output: project_id + '.desktop',
  configuration: conf,
  install_dir: join_paths(get_option('datadir'), 'applications'),
)

desktop_file_validate = find_program('desktop-file-validate', required: false)
if desktop_file_validate.found()
  test('Validate desktop file', desktop_file_validate, args: [desktop_file])
endif

fs = import('fs')
appdata_file = fs.copyfile(
  project_id + '.appdata.xml.in',
  project_id + '.metainfo.xml',
  install: true,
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
       args: ['--strict', '--dry-run', meson.current_source_dir()])
endif

subdir('icons')
