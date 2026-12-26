#!/bin/sh
# Keep the GStreamer plugins a browser needs, and only the libraries that the
# platform snaps do not have. Called by snap/snapcraft.yaml, part "codecs".
#
#   codecs.sh UNPACKED_PACKAGES
#
# gnome-46-2404 has no H.264, AAC or AV1 decoder and no parser for Opus, VP9
# or H.264, so YouTube and most video sites did not play.
set -eu
root=$1
arch=${CRAFT_ARCH_TRIPLET_BUILD_FOR:-x86_64-linux-gnu}
source=$root/usr/lib/$arch
keep=$(mktemp -d)
mkdir -p "$keep/gstreamer-1.0" "$keep/lib"

have=$(mktemp)
for snap in gnome-46-2404 mesa-2404 webkitgtk-6-gnome-2404 core24; do
    [ -d "/snap/$snap/current" ] || {
        echo "codecs.sh: the $snap snap is not here to compare with" >&2
        exit 1; }
    find -L "/snap/$snap/current/usr/lib" -name '*.so.*' -printf '%f\n' 2>/dev/null || true
done | sort -u >"$have"
# These are there, but in a folder of their own that nothing searches
sed -i -E '/^lib(blas|lapack|gfortran)\.so/d' "$have"

for name in libav videoparsersbad opusparse openh264 va codecalpha subenc \
        mpegtsdemux dtls srtp sctp webrtc rtpmanagerbad; do
    cp "$source/gstreamer-1.0/libgst$name.so" "$keep/gstreamer-1.0/"
done

todo=$(ls "$keep"/gstreamer-1.0/*.so)
while [ -n "$todo" ]; do
    next=
    for file in $todo; do
        for lib in $(readelf -d "$file" | sed -n 's/.*NEEDED.*\[\(.*\)\]/\1/p'); do
            grep -qxF "$lib" "$have" && continue
            [ -e "$keep/lib/$lib" ] && continue
            path=$(find "$source" -name "$lib" | head -n 1)
            [ -n "$path" ] || { echo "codecs.sh: no $lib" >&2; exit 1; }
            cp -L "$path" "$keep/lib/$lib"
            next="$next $keep/lib/$lib"
        done
    done
    todo=$next
done

# Nothing else of the packages goes into the snap, but their licences do
mkdir -p "$keep/doc"
cp -r "$root/usr/share/doc/." "$keep/doc/"
find "$root" -mindepth 1 -delete
mkdir -p "$source" "$root/codecs" "$root/usr/share"
mv "$keep/gstreamer-1.0" "$source/gstreamer-1.0"
mv "$keep/lib" "$root/codecs/lib"
mv "$keep/doc" "$root/usr/share/doc"
chmod -R u+rwX,go+rX "$root"
