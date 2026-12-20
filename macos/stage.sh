#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
app="build/ATLAS.app/Contents"
res="$app/Resources"
mkdir -p "$app/MacOS" "$res/atlas/.aeg_workspace/learning"
if [[ ! -f build/python.tar.gz ]]; then
  curl -fLsS --retry 2 'https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.11.18%2B20261215-aarch64-apple-darwin-install_only_stripped.tar.gz' -o build/python.tar.gz
fi
echo '4532afc17efb9c01267f8ff8e691b5cbd7479e5dfa77c8987043c8d6124af2c8  build/python.tar.gz' | shasum -a 256 -c -
tar -xzf build/python.tar.gz -C "$res"
site=lib/python3.11/site-packages
rsync -a --exclude __pycache__ .venv/$site/ "$res/python/$site/"
rsync -a --exclude __pycache__ .aeg_workspace/learning/env/$site/ "$res/mlx/"
rsync -a .aeg_workspace/learning/base "$res/atlas/.aeg_workspace/learning/"
for name in english.sqlite3 wordnet.sqlite3 WordNet-LICENSE.txt ggml-base.en.bin python.wasm lexicon; do
  rsync -a --exclude __pycache__ ".aeg_workspace/$name" "$res/atlas/.aeg_workspace/"
done
"$res/python/bin/python3.11" -B -c 'import sqlite3,torch,faiss,wasmtime,quickjs,psutil,rapidfuzz;print("Runtime import check passed")'
