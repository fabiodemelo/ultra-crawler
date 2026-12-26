#!/bin/sh
# Build, sign, notarize and package "Ultra - Web Crawler" as a .dmg.
#
# Usage:
#   sh scripts/build_dmg.sh
#
# Notarization (optional but recommended): set the App Store Connect API
# issuer UUID and key path, e.g.
#   ASC_ISSUER=<uuid> sh scripts/build_dmg.sh
# The key defaults to ~/.appstoreconnect/private_keys/AuthKey_L7859JY3J8.p8
# (override with ASC_KEY). When the issuer is missing or notarization fails,
# the DMG is still produced (un-notarized) so you can ship early.
set -eu

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

sign_id="${SIGN_ID:-Developer ID Application: Fabio DeMelo (8V6DT796JV)}"
asc_key="${ASC_KEY:-$HOME/.appstoreconnect/private_keys/AuthKey_L7859JY3J8.p8}"
asc_key_id="${ASC_KEY_ID:-L7859JY3J8}"
asc_issuer="${ASC_ISSUER:-69a6de8e-ff89-47e3-e053-5b8c7c11a4d1}"

version="$(sed -n 's/^version = "\([^"]*\)"/\1/p' pyproject.toml | head -1)"
[ -n "$version" ] || { echo "no version in pyproject.toml"; exit 1; }
app="dist/Ultra - Web Crawler.app"
dmg="dist/Ultra-Web-Crawler-${version}.dmg"

echo "==> version $version"

# Keep the package's __version__ (health endpoint, license headers) in sync
# with pyproject.toml, so it never drifts behind the bundle version.
python3 - "$version" <<'PYEOF'
import pathlib, sys
path = pathlib.Path("crawler/__init__.py")
text = path.read_text(encoding="utf-8")
new = f'__version__ = "{sys.argv[1]}"'
import re
path.write_text(re.sub(r'^__version__ = ".*"$', new, text, flags=re.M), encoding="utf-8")
PYEOF

echo "==> pyinstaller"
.venv/bin/pyinstaller --noconfirm packaging/ultra.spec > /dev/null

echo "==> codesign ($sign_id)"
codesign --deep --force --options runtime \
  --entitlements packaging/entitlements.plist \
  --sign "$sign_id" "$app"
codesign --verify --deep --strict "$app"

echo "==> dmg"
stage="$(mktemp -d)"
cp -R "$app" "$stage/"
ln -s /Applications "$stage/Applications"
rm -f "$dmg"
hdiutil create -volname "Ultra - Web Crawler" \
  -srcfolder "$stage" -ov -format UDZO "$dmg" > /dev/null
rm -rf "$stage"
echo "    $dmg ($(du -h "$dmg" | cut -f1))"

if [ -n "$asc_issuer" ] && [ -f "$asc_key" ]; then
  echo "==> notarize + staple"
  zip_out="$stage/zip"
  ditto -c -k --keepParent "$app" "$zip_out"
  xcrun notarytool submit "$zip_out" \
    --key "$asc_key" --key-id "$asc_key_id" --issuer "$asc_issuer" --wait
  xcrun stapler staple "$app"
  # re-stage with the stapled app so the DMG contains it
  rm -rf "$stage/Ultra - Web Crawler.app"
  cp -R "$app" "$stage/"
  hdiutil create -volname "Ultra - Web Crawler" \
    -srcfolder "$stage" -ov -format UDZO "$dmg" > /dev/null
  rm -rf "$stage"
  echo "    notarized $dmg"
else
  echo "==> skipping notarization (set ASC_ISSUER=<uuid> to notarize)"
fi

echo "==> done: $dmg"