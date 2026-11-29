#!/usr/bin/env bash
# Builds the Mac app:  dist/Home Inventory.app  and  dist/HomeInventory-<version>-<arch>.dmg
#   desktop/build-mac.sh [--skip-tests]
#
# Optional signing (removes the "unidentified developer" warning), with an Apple Developer ID:
#   export MAC_SIGN_IDENTITY="Developer ID Application: Your Name (TEAMID)"
#   export MAC_NOTARY_PROFILE="home-inventory"   # once: xcrun notarytool store-credentials home-inventory
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON=${PYTHON:-python3.13}
if [ ! -x .venv-desktop/bin/python ]; then
  "$PYTHON" -m venv .venv-desktop
fi
py=.venv-desktop/bin/python
"$py" -m pip install --quiet --upgrade pip
"$py" -m pip install --quiet -r requirements-desktop.txt

if [ "${1:-}" != "--skip-tests" ]; then
  INVENTORY_DATA="$(mktemp -d)/build-tests" "$py" manage.py test --verbosity 1
fi

"$py" -m PyInstaller --noconfirm --clean --distpath dist --workpath build desktop/HomeInventory.spec
app="dist/Home Inventory.app"
version=$("$py" -c 'import inventory_hub; print(inventory_hub.VERSION)')
arch=$(uname -m)

if [ -n "${MAC_SIGN_IDENTITY:-}" ]; then
  echo "Signing with $MAC_SIGN_IDENTITY"
  codesign --force --deep --timestamp --options runtime \
    --entitlements desktop/entitlements.plist --sign "$MAC_SIGN_IDENTITY" "$app"
  codesign --verify --deep --strict "$app"
fi

dmg="dist/HomeInventory-$version-$arch.dmg"
stage=$(mktemp -d)
cp -R "$app" "$stage/"
ln -s /Applications "$stage/Applications"
rm -f "$dmg"
hdiutil create -quiet -volname "Home Inventory" -srcfolder "$stage" -format UDZO -ov "$dmg"

if [ -n "${MAC_SIGN_IDENTITY:-}" ]; then
  codesign --force --timestamp --sign "$MAC_SIGN_IDENTITY" "$dmg"
  if [ -n "${MAC_NOTARY_PROFILE:-}" ]; then
    xcrun notarytool submit "$dmg" --keychain-profile "$MAC_NOTARY_PROFILE" --wait
    xcrun stapler staple "$dmg"
  fi
fi
echo "Mac app: $app"
echo "Disk image: $dmg"
