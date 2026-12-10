#!/usr/bin/env bash
# Build the apt package maya-auth-vaultkeeper-daemon_<VERSION>_all.deb. Root is not necessary.
#   packaging/build-deb.sh [OUT_DIR]     OUT_DIR: default dist/ of the project
# The staging tree is in .local_assets/deb/. dpkg-deb gives each file to root.
set -euo pipefail
package=maya-auth-vaultkeeper-daemon
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
project="$(dirname "$here")"
version="$(tr -d '[:space:]' < "$here/VERSION")"
if [[ ! "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "error: packaging/VERSION must be X.Y.Z, not '$version'" >&2
    exit 1
fi
out="${1:-$project/dist}"
stage="$project/.local_assets/deb/$package"
opt="$stage/opt/$package"
doc="$stage/usr/share/doc/$package"

umask 022
rm -rf "$stage"
mkdir -p "$stage/DEBIAN" "$opt/src" "$stage/usr/bin" "$stage/usr/lib/systemd/system" "$doc" "$out"

# The code without the bytecode caches, the pinned requirements and the units.
(cd "$project/src" && find . -name '*.py' -not -path '*/__pycache__/*' -print0) \
    | (cd "$project/src" && xargs -0 cp --parents -t "$opt/src")
cp "$project/requirements.txt" "$opt/requirements.txt"
cp "$project/systemd/$package.service" "$project/systemd/$package.socket" "$stage/usr/lib/systemd/system/"
cp "$project/config.example.yaml" "$doc/config.example.yaml"
cp "$project/LICENSE" "$doc/copyright"

# The admin command. -B: the command writes no bytecode cache into /opt.
cat > "$stage/usr/bin/$package" <<EOF
#!/bin/sh
# The admin command of the credential daemon: src/main.py admin with the Python of the package.
exec /opt/$package/.venv/bin/python -B /opt/$package/src/main.py admin "\$@"
EOF

for script in postinst prerm postrm; do
    cp "$here/$script" "$stage/DEBIAN/$script"
done

# The modes do not depend on the checkout: folders and executables 0755, other files 0644.
find "$stage" -type d -exec chmod 0755 {} +
find "$stage" -type f -exec chmod 0644 {} +
chmod 0755 "$stage/usr/bin/$package" "$stage/DEBIAN/postinst" "$stage/DEBIAN/prerm" "$stage/DEBIAN/postrm"

size="$(du -sk --exclude=DEBIAN "$stage" | cut -f1)"
sed -e "s/@VERSION@/$version/" -e "s/@INSTALLED_SIZE@/$size/" "$here/control.in" > "$stage/DEBIAN/control"

dpkg-deb --root-owner-group --build "$stage" "$out/${package}_${version}_all.deb"
