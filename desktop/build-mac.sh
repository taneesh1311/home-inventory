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
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
py=.venv-desktop/bin/python
"$py" -m pip install --quiet --upgrade pip
"$py" -m pip install --quiet -r requirements-desktop.txt

if [ "${1:-}" != "--skip-tests" ]; then
  INVENTORY_DATA="$scratch/build-tests" "$py" manage.py test --verbosity 1
fi

# cloudflared for Away from home, checked against its published SHA-256.
cf_version=2026.11.2
case "$(uname -m)" in
  arm64) cf_arch=arm64; cf_sha=f6d58eeec91ad1ec5fd1f7e4a587303772929b2625be5d24068033851c36ff55 ;;
  *)     cf_arch=amd64; cf_sha=6153d9ec629174882a3adbff2f7dc5a24b4f3bdd7ccc38eaa84fba26eb890311 ;;
esac
cf_dir=desktop/tools/cloudflared
mkdir -p "$cf_dir"
cf_tgz="$scratch/cloudflared.tgz"
curl -fsSL -o "$cf_tgz" "https://github.com/cloudflare/cloudflared/releases/download/$cf_version/cloudflared-darwin-$cf_arch.tgz"
echo "$cf_sha  $cf_tgz" | shasum -a 256 -c -
tar -xzf "$cf_tgz" -C "$cf_dir" cloudflared
chmod 755 "$cf_dir/cloudflared"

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
stage="$scratch/stage"
mkdir "$stage"
cp -R "$app" "$stage/"
ln -s /Applications "$stage/Applications"
image="$scratch/installer.dmg"
# Hosted Mac runners can briefly hold disk image resources after the bundle is signed.
for attempt in 1 2 3 4 5; do
  if output=$(hdiutil create -volname "Home Inventory" -srcfolder "$stage" -format UDZO -ov "$image" 2>&1); then
    echo "$output"
    break
  fi
  echo "$output" >&2
  if [ "$attempt" -eq 5 ]; then
    exit 1
  fi
  sleep "$((attempt * 3))"
done

if [ -n "${MAC_SIGN_IDENTITY:-}" ]; then
  codesign --force --timestamp --sign "$MAC_SIGN_IDENTITY" "$image"
  if [ -n "${MAC_NOTARY_PROFILE:-}" ]; then
    xcrun notarytool submit "$image" --keychain-profile "$MAC_NOTARY_PROFILE" --wait
    xcrun stapler staple "$image"
  fi
fi
mv -f "$image" "$dmg"
echo "Mac app: $app"
echo "Disk image: $dmg"
