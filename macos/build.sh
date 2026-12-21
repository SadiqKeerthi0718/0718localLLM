#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
app="build/ATLAS.app"
res="$app/Contents/Resources"
if [[ ! -x "$res/python/bin/python3.11" || ! -e "$res/atlas/.aeg_workspace/python.wasm" ]]; then
  bash macos/stage.sh
fi
swiftc -swift-version 5 -O macos/main.swift -o "$app/Contents/MacOS/ATLAS" -framework Cocoa -framework WebKit
swift macos/icon.swift
iconutil -c icns build/Atlas.iconset -o "$res/Atlas.icns"
cp macos/Info.plist "$app/Contents/Info.plist"
for part in src configs ui; do
  mkdir -p "$res/atlas/$part"
  rsync -a --delete --exclude __pycache__ "$part/" "$res/atlas/$part/"
done
swiftc src/ingestion/recognize.swift -o "$res/atlas/src/ingestion/recognize"
omp="$res/python/lib/python3.11/site-packages/faiss/.dylibs/libomp.dylib"
if [[ -L "$omp" ]]; then ln -sfn ../../torch/lib/libomp.dylib "$omp"; fi
codesign --force --sign - "$app"
codesign --verify --strict "$app"
