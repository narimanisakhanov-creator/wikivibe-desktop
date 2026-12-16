#!/bin/sh
set -eu

if [ "$#" -ne 1 ]; then
    echo "Usage: $0 path/to/wikivibe-linux_<version>_amd64.deb" >&2
    exit 1
fi
deb=$(realpath -- "$1")
if [ "$(dpkg-deb -f "$deb" Package)" != wikivibe-linux ] || [ "$(dpkg-deb -f "$deb" Architecture)" != amd64 ]; then
    echo 'Expected a wikivibe-linux amd64 Debian package.' >&2
    exit 1
fi
version=$(dpkg-deb -f "$deb" Version)
name="wikivibe-linux_${version}_amd64.AppImage"
cd "$(dirname -- "$deb")"
work=$(mktemp -d .appimage.XXXXXXXX)
trap 'rm -rf "$work"' EXIT

runtime_version=20251108
runtime_sha=2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d
curl --fail --silent --show-error --location --max-time 120 --retry 2 \
    "https://github.com/AppImage/type2-runtime/releases/download/$runtime_version/runtime-x86_64" -o "$work/runtime"
printf '%s  %s\n' "$runtime_sha" "$work/runtime" | sha256sum -c -

appdir="$work/AppDir"
dpkg-deb -x "$deb" "$appdir"
# The Debian launcher points at /usr/lib. Resolve the real launcher through
# the AppRun symlink so both a mount and an extracted AppDir are relocatable.
cat > "$appdir/usr/bin/wikivibe-linux" <<'LAUNCHER'
#!/bin/sh
set -eu
launcher=$(readlink -f -- "$0")
exec /usr/bin/python3 -B "${launcher%/*}/../lib/wikivibe-linux/app.py" "$@"
LAUNCHER
ln -s usr/bin/wikivibe-linux "$appdir/AppRun"
id=dev.wikivibe.Desktop
cp "$appdir/usr/share/applications/$id.desktop" "$appdir/"
cp "$appdir/usr/share/icons/hicolor/256x256/apps/$id.png" "$appdir/"
ln -s "$id.png" "$appdir/.DirIcon"

mksquashfs "$appdir" "$work/payload" -noappend -all-root -no-progress -comp zstd -Xcompression-level 8
cat "$work/runtime" "$work/payload" > "$work/$name"
chmod 755 "$work/$name"
mv "$work/$name" "$name"
sha256sum "$name" > "$name.sha256"
