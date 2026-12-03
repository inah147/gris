#!/usr/bin/env bash

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SRC_DIR="$ROOT_DIR/node_modules/@fontsource-variable/figtree/files"
TARGET_DIR="$ROOT_DIR/gris/public/design_system/fonts/figtree"

mkdir -p "$TARGET_DIR"

cp "$SRC_DIR/figtree-latin-wght-normal.woff2" "$TARGET_DIR/"
cp "$SRC_DIR/figtree-latin-wght-italic.woff2" "$TARGET_DIR/"
cp "$SRC_DIR/figtree-latin-ext-wght-normal.woff2" "$TARGET_DIR/"
cp "$SRC_DIR/figtree-latin-ext-wght-italic.woff2" "$TARGET_DIR/"

echo "Figtree variable fonts synchronized to gris/public/design_system/fonts/figtree."

# Bricolage Grotesque (títulos). O arquivo "opsz" traz os eixos de tamanho óptico
# e peso: o corte de título depende do eixo opsz.
BRICOLAGE_SRC="$ROOT_DIR/node_modules/@fontsource-variable/bricolage-grotesque/files"
BRICOLAGE_TARGET="$ROOT_DIR/gris/public/design_system/fonts/bricolage"

mkdir -p "$BRICOLAGE_TARGET"

cp "$BRICOLAGE_SRC/bricolage-grotesque-latin-opsz-normal.woff2" "$BRICOLAGE_TARGET/"
cp "$BRICOLAGE_SRC/bricolage-grotesque-latin-ext-opsz-normal.woff2" "$BRICOLAGE_TARGET/"

echo "Bricolage Grotesque variable fonts synchronized to gris/public/design_system/fonts/bricolage."
