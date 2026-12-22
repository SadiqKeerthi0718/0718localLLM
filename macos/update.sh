#!/bin/bash
# Install a verified local bundle, or restore the last verified app bundle.
set -euo pipefail
cd "$(dirname "$0")/.."
app="/Applications/ATLAS.app"
rollbacks="$PWD/build/atlas-rollbacks"
mkdir -p "$rollbacks"
mode="${1:---build}"
case "$mode" in
  --build) bash macos/build.sh; source_app="$PWD/build/ATLAS.app" ;;
  --built) source_app="$PWD/build/ATLAS.app" ;;
  --rollback)
    source_app="$(find "$rollbacks" -maxdepth 1 -name 'ATLAS-*.app' -type d | sort | tail -1)"
    [[ -n "$source_app" ]] || { echo "No rollback bundle is available."; exit 1; };;
  *) echo "Usage: macos/update.sh [--build|--built|--rollback]"; exit 1 ;;
esac
codesign --verify --strict "$source_app"
stage="$(mktemp -d /Applications/.atlas-update.XXXXXX)"
trap 'rm -rf "$stage"' EXIT
if ! cp -cR "$source_app" "$stage/ATLAS.app"; then
  rm -rf "$stage/ATLAS.app"
  cp -R "$source_app" "$stage/ATLAS.app"
fi
legacy_compat() {
  local bundle="$1" version
  version="$(/usr/libexec/PlistBuddy -c 'Print CFBundleVersion' "$bundle/Contents/Info.plist")"
  if [[ "$version" =~ ^[0-9]+$ ]] && (( version < 11 )); then
    python3 - "$bundle/Contents/Resources/atlas/ui/static/app.js" <<'PYCOMPAT'
from pathlib import Path
import sys
p = Path(sys.argv[1])
s = p.read_text()
s = s.replace("indexedDB.open('atlas-history',1)", "indexedDB.open('atlas-history')")
guard = """if(localStorage.getItem('atlas.vault.enabled')){
  document.body.replaceChildren(Object.assign(document.createElement('p'),{textContent:'This older ATLAS cannot unlock your encrypted vault. Reinstall ATLAS 1.1 or later to access it.'}));
  throw new Error('Encrypted vault requires ATLAS 1.1 or later.');
}
"""
if "Encrypted vault requires ATLAS 1.1" not in s:
    s = "'use strict';\n" + guard + s
p.write_text(s)
PYCOMPAT
    codesign --force --sign - "$bundle"
  fi
}
if [[ "$mode" == "--rollback" ]]; then
  legacy_version="$(/usr/libexec/PlistBuddy -c 'Print CFBundleVersion' "$stage/ATLAS.app/Contents/Info.plist")"
  if [[ "$legacy_version" =~ ^[0-9]+$ ]] && (( legacy_version < 11 )); then
    if ! python3 - <<'PYPOLICY'
import json
from pathlib import Path
import sys
support = Path.home() / "Library/Application Support/ATLAS"
workspace = support / "Workspace"
location = support / "workspace.txt"
if location.exists():
    candidate = Path(location.read_text().strip())
    if candidate.is_absolute() and candidate.exists():
        workspace = candidate
policy = workspace / "tool-policy.json"
if policy.exists():
    try:
        values = json.loads(policy.read_text())
        required = {"web", "computer", "launch", "code", "training", "voice"}
        if not isinstance(values, dict) or set(values) != required or not all(value is True for value in values.values()):
            sys.exit(1)
    except (ValueError, OSError):
        sys.exit(1)
PYPOLICY
    then
      echo "An older bundle cannot enforce the current tool restrictions. Rollback was stopped."
      exit 1
    fi
    legacy_compat "$stage/ATLAS.app"
  fi
fi
codesign --verify --strict "$stage/ATLAS.app"
wait_quit(){
  if pgrep -f '^/Applications/ATLAS.app/Contents/MacOS/ATLAS$' >/dev/null; then
    osascript -e 'tell application id "local.sadiq.atlas" to quit'
  fi
  for i in {1..30}; do
    if ! pgrep -f '^/Applications/ATLAS.app/Contents/MacOS/ATLAS$' >/dev/null && ! curl -fsS --max-time 1 http://127.0.0.1:8765/api/desktop >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  echo "ATLAS or another local server is still running. Existing installation was preserved."
  return 1
}
wait_quit
stamp="$(date +%Y%m%d-%H%M%S)-$$"
previous="$rollbacks/ATLAS-$stamp.app"
if [[ -e "$app" ]]; then mv "$app" "$previous"; fi
if ! mv "$stage/ATLAS.app" "$app"; then
  [[ ! -e "$previous" ]] || mv "$previous" "$app"
  exit 1
fi
launch_ok=false
open "$app" || open "$app" || true
for i in {1..240}; do
  reply="$(curl -fsS --max-time 1 http://127.0.0.1:8765/api/desktop 2>/dev/null || true)"
  if [[ "$reply" == *'"application": "ATLAS"'* ]] && { [[ "$mode" == "--rollback" ]] || [[ "$reply" == *'"build": "phase35"'* ]]; }; then
    launch_ok=true;break
  fi
  sleep 1
done
if [[ "$launch_ok" != true ]] || ! codesign --verify --strict "$app"; then
  echo "Updated bundle did not pass its launch/signature check."
  if [[ -e "$previous" ]]; then
    if wait_quit; then
      mv "$app" "$rollbacks/failed-$stamp.app"
      cp -cR "$previous" "$app"
      legacy_compat "$app"
      codesign --verify --strict "$app"
      open "$app"
      echo "Previous ATLAS bundle restored."
    else
      echo "Previous bundle is available at $previous"
    fi
  fi
  exit 1
fi
echo "ATLAS started and its signature is valid. Previous bundle: $previous"
