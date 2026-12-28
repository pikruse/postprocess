#!/bin/bash
# packaging/mac/build.sh
# dist/Postprocess.app (from postprocess.spec) → dist/Postprocess-<chip>.pkg. Not signed with an Apple ID.
set -euo pipefail
cd "$(dirname "$0")/../.."
VERSION=$(python -c "from src.app import VERSION; print(VERSION)")
ARCH=$(uname -m)
CHIP=$([ "$ARCH" = arm64 ] && echo apple-silicon || echo intel)
ID=io.github.pikruse.postprocess
MIN_MACOS=${MIN_MACOS:-13.5}
codesign --verify --strict dist/Postprocess.app                     # sealed by pyinstaller, without a certificate

STAGE=$(mktemp -d)
mkdir "$STAGE/root"
cp -R dist/Postprocess.app "$STAGE/root/"
pkgbuild --analyze --root "$STAGE/root" "$STAGE/parts.plist"
plutil -replace 0.BundleIsRelocatable -bool NO "$STAGE/parts.plist"        # always into Applications
plutil -replace 0.BundleIsVersionChecked -bool NO "$STAGE/parts.plist"     # going back a version is fine
pkgbuild --root "$STAGE/root" --component-plist "$STAGE/parts.plist" --identifier "$ID" --version "$VERSION" \
  --install-location /Applications "$STAGE/app.pkg"
cat > "$STAGE/dist.xml" <<XML
<?xml version="1.0" encoding="utf-8"?>
<installer-gui-script minSpecVersion="2">
  <title>Postprocess</title>
  <options customize="never" require-scripts="false" hostArchitectures="$ARCH"/>
  <volume-check><allowed-os-versions><os-version min="$MIN_MACOS"/></allowed-os-versions></volume-check>
  <choices-outline><line choice="app"/></choices-outline>
  <choice id="app" title="Postprocess"><pkg-ref id="$ID"/></choice>
  <pkg-ref id="$ID" version="$VERSION">app.pkg</pkg-ref>
</installer-gui-script>
XML
productbuild --distribution "$STAGE/dist.xml" --package-path "$STAGE" "dist/Postprocess-$CHIP.pkg"
rm -rf "$STAGE"
ls -lh "dist/Postprocess-$CHIP.pkg"
