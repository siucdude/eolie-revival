# Installed under the build's app id (org.gnome.Eolie for the .deb,
# io.eolie.Eolie for the Flatpak): the desktop file names the icon by it.
icons_dir = join_paths(get_option('datadir'), 'icons', 'hicolor')
foreach size : ['16x16', '22x22', '32x32', '48x48', '256x256', '512x512']
  install_data(
    join_paths('hicolor', size, 'apps', project_id + '.png'),
    install_dir: join_paths(icons_dir, size, 'apps'),
    rename: base_id + '.png',
  )
endforeach
foreach suffix : ['', '-symbolic']
  install_data(
    join_paths('hicolor', 'scalable', 'apps', project_id + suffix + '.svg'),
    install_dir: join_paths(icons_dir, 'scalable', 'apps'),
    rename: base_id + suffix + '.svg',
  )
endforeach
