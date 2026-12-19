#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
mkdir -p build/preview.iconset
swift desktop/icon.swift
for size in 16 32 128 256 512; do
    for scale in 1 2; do
        pixels=$((size * scale))
        suffix=""
        if [ "$scale" = 2 ]; then suffix="@2x"; fi
        sips -z "$pixels" "$pixels" build/icon.png \
            --out "build/preview.iconset/icon_${size}x${size}${suffix}.png" >/dev/null
    done
done
iconutil -c icns build/preview.iconset -o build/preview.icns
.venv/bin/python -m PyInstaller --noconfirm desktop/preview.spec
codesign --verify --deep --strict "dist/LookThrough.app"
