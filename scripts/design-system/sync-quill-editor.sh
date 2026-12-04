#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
ESBUILD="$ROOT_DIR/node_modules/.bin/esbuild"
ENTRY_JS="$ROOT_DIR/scripts/design-system/quill-editor-entry.js"
SRC_CSS="$ROOT_DIR/node_modules/quill/dist/quill.snow.css"

TARGET_DIR="$ROOT_DIR/gris/public/vendor/quill"

if [ ! -x "$ESBUILD" ]; then
  echo "esbuild not found at $ESBUILD. Run 'npm install' first." >&2
  exit 1
fi

mkdir -p "$TARGET_DIR"

"$ESBUILD" "$ENTRY_JS" --bundle --minify --legal-comments=none \
  --platform=browser --format=iife \
  --outfile="$TARGET_DIR/quill-editor.min.js"

"$ESBUILD" --minify --legal-comments=none "$SRC_CSS" \
  --outfile="$TARGET_DIR/quill.snow.min.css"

cp "$ROOT_DIR/node_modules/quill/LICENSE" "$TARGET_DIR/LICENSE-quill"
cp "$ROOT_DIR/node_modules/marked/LICENSE" "$TARGET_DIR/LICENSE-marked"
cp "$ROOT_DIR/node_modules/turndown/LICENSE" "$TARGET_DIR/LICENSE-turndown"

echo "Quill editor assets synchronized to gris/public/vendor/quill."
