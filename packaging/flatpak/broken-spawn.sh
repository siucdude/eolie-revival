#!/bin/sh
# For .github/workflows/sandboxed.yml: a flatpak-spawn that can't start a page
# process. The rest works, because WebKit first tries whether flatpak-spawn is
# usable, and starts its processes without it when it is not.
case "$*" in
*WebKitWebProcess*) exit 1 ;;
esac
exec /usr/bin/flatpak-spawn "$@"
